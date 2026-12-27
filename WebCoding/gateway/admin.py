import datetime as dt
import secrets
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .db import ApiKey, UsageEvent, utcnow
from .errors import GatewayError
from .limits import BudgetTracker
from .security import generate_key, hash_key

SESSION_COOKIE = "cloud_session"


def _same_origin(request: Request) -> bool:
    """Защита cookie-входа от CSRF: чужие сайты не могут дёргать админку от имени вошедшего."""
    site = request.headers.get("sec-fetch-site")
    if site is not None:
        return site in ("same-origin", "none")
    origin = request.headers.get("origin")
    if not origin:
        return True
    # nginx передаёт Host без порта ($host), поэтому сравниваем имена без портов
    return urlsplit(origin).hostname == request.headers.get("host", "").split(":")[0]


async def admin_session(request: Request) -> str | None:
    """Email администратора, если запрос несёт сессию портала админа."""
    from .portal import Session, User  # локальный импорт: portal импортирует admin

    raw = request.cookies.get(SESSION_COOKIE, "")
    if not raw or not _same_origin(request):
        return None
    async with request.app.state.db.session() as s:
        row = (
            await s.execute(
                select(User.email, User.is_admin)
                .join(Session, Session.uid == User.id)
                .where(Session.token == hash_key(raw), Session.expires > utcnow())
            )
        ).first()
    if not row:
        return None
    return row[0] if row[1] else None


async def _token_ok(request: Request) -> bool:
    token = request.headers.get("x-admin-token", "")
    auth = request.headers.get("authorization", "")
    if not token and auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    if not token:
        return False
    sec = getattr(request.app.state, "secrets", None)
    if sec is not None:
        return await sec.admin_token_matches(token)
    return secrets.compare_digest(token, request.app.state.settings.admin_token)


async def admin_auth(request: Request):
    """Доступ к админке: по ADMIN_TOKEN или по сессии пользователя с ролью админа."""
    if await _token_ok(request):
        return
    if await admin_session(request):
        return
    raise GatewayError(401, "authentication_error", "Invalid admin token")


router = APIRouter(prefix="/admin", dependencies=[Depends(admin_auth)])


@router.get("/session")
async def admin_whoami(request: Request):
    """Кто вошёл в админку: email сессии портала или признак входа по токену."""
    if await _token_ok(request):
        email = await admin_session(request)
        return {"token": True, "email": email}
    return {"token": False, "email": await admin_session(request)}


class KeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    team: str = "default"
    rpm: int | None = None
    monthly_token_limit: int | None = None
    window_token_limit: int | None = None   # токенов за скользящее окно (WINDOW_HOURS, по умолчанию 6 ч)
    allowed_models: list[str] | None = None


class KeyUpdate(BaseModel):
    name: str | None = None
    team: str | None = None
    rpm: int | None = None
    monthly_token_limit: int | None = None
    window_token_limit: int | None = None
    allowed_models: list[str] | None = None
    active: bool | None = None


def _out(k: ApiKey, used: int | None = None, win_used: int | None = None, hours: int | None = None) -> dict:
    out = {
        "id": k.id, "name": k.name, "team": k.team, "key_prefix": k.key_prefix, "rpm": k.rpm,
        "monthly_token_limit": k.monthly_token_limit, "window_token_limit": k.window_token_limit, "allowed_models": k.allowed_models,
        "active": k.active, "created_at": k.created_at.isoformat(),
    }
    if used is not None:
        lim = k.monthly_token_limit
        out["used_this_month"] = used
        out["remaining_tokens"] = None if lim is None else max(lim - used, 0)  # None = без лимита
    if win_used is not None:
        wl = k.window_token_limit
        out["window_hours"] = hours
        out["window_used"] = win_used
        out["window_remaining"] = None if wl is None else max(wl - win_used, 0)
    return out


async def _window_used(s, hours: int, key_id: int | None = None) -> dict[int, int]:
    """Расход токенов за последние `hours` часов, по ключам."""
    q = (
        select(UsageEvent.key_id, func.sum(UsageEvent.input_tokens + UsageEvent.output_tokens))
        .where(UsageEvent.ts >= utcnow() - dt.timedelta(hours=hours))
        .group_by(UsageEvent.key_id)
    )
    if key_id is not None:
        q = q.where(UsageEvent.key_id == key_id)
    return {r[0]: int(r[1] or 0) for r in (await s.execute(q)).all()}


async def _month_used(s, key_id: int | None = None) -> dict[int, int]:
    """Расход input+output токенов с начала текущего календарного месяца (UTC), по ключам."""
    q = (
        select(UsageEvent.key_id, func.sum(UsageEvent.input_tokens + UsageEvent.output_tokens))
        .where(UsageEvent.ts >= BudgetTracker.month_start())
        .group_by(UsageEvent.key_id)
    )
    if key_id is not None:
        q = q.where(UsageEvent.key_id == key_id)
    return {r[0]: int(r[1] or 0) for r in (await s.execute(q)).all()}


@router.post("/keys")
async def create_key(body: KeyCreate, request: Request):
    st = request.app.state
    raw = generate_key()
    row = ApiKey(
        name=body.name, team=body.team, key_hash=hash_key(raw), key_prefix=raw[:8],
        rpm=body.rpm if body.rpm is not None else st.settings.default_rpm,
        monthly_token_limit=body.monthly_token_limit,
        window_token_limit=body.window_token_limit, allowed_models=body.allowed_models,
    )
    async with st.db.session() as s:
        s.add(row)
        await s.commit()
    return {**_out(row), "key": raw, "note": "Ключ показывается один раз, сохраните его."}


@router.get("/keys")
async def list_keys(request: Request):
    async with request.app.state.db.session() as s:
        rows = (await s.execute(select(ApiKey).order_by(ApiKey.id))).scalars().all()
        used = await _month_used(s)
        hrs = request.app.state.settings.window_hours
        wused = await _window_used(s, hrs)
    return [_out(r, used.get(r.id, 0), wused.get(r.id, 0), hrs) for r in rows]


async def key_status(st, key_id: int) -> dict | None:
    """Ключ со статистикой месяца и окна (для /admin/keys/{id} и /me)."""
    hrs = st.settings.window_hours
    async with st.db.session() as s:
        row = await s.get(ApiKey, key_id)
        if row is None:
            return None
        used = (await _month_used(s, key_id)).get(key_id, 0)
        w = (await _window_used(s, hrs, key_id)).get(key_id, 0)
    out = _out(row, used, w, hrs)
    out["window_available_at"] = None  # UTC; только если окно исчерпано
    if row.window_token_limit is not None and w >= row.window_token_limit:
        ra = await st.budget.window_retry_after(key_id, hrs, row.window_token_limit)
        out["window_available_at"] = (utcnow() + dt.timedelta(seconds=ra)).isoformat() + "Z"
    return out


@router.get("/keys/{key_id}")
async def get_key(key_id: int, request: Request):
    out = await key_status(request.app.state, key_id)
    if out is None:
        raise GatewayError(404, "not_found_error", "Key not found")
    return out


@router.get("/info")
async def info(request: Request):
    st = request.app.state
    cfg = st.settings
    async with st.db.session() as s:
        total = (await s.execute(select(func.count()).select_from(ApiKey))).scalar_one()
        active = (await s.execute(select(func.count()).select_from(ApiKey).where(ApiKey.active.is_(True)))).scalar_one()
    return {
        "upstream": await st.secrets.base_url(), "database": st.db.engine.dialect.name, "redis": cfg.redis_url is not None,
        "window_hours": cfg.window_hours, "max_tokens_cap": cfg.max_tokens_cap, "default_rpm": cfg.default_rpm,
        "max_retries": cfg.max_retries, "keys_total": total, "keys_active": active, "usage_queue": st.recorder.q.qsize(),
    }


@router.patch("/keys/{key_id}")
async def update_key(key_id: int, body: KeyUpdate, request: Request):
    st = request.app.state
    async with st.db.session() as s:
        row = await s.get(ApiKey, key_id)
        if row is None:
            raise GatewayError(404, "not_found_error", "Key not found")
        for field, value in body.model_dump(exclude_unset=True).items():
            if field in ("name", "team", "rpm", "active") and value is None:
                continue
            setattr(row, field, value)
        await s.commit()
        out = _out(row)
    st.keys.invalidate()
    return out


@router.delete("/keys/{key_id}")
async def revoke_key(key_id: int, request: Request):
    st = request.app.state
    async with st.db.session() as s:
        row = await s.get(ApiKey, key_id)
        if row is None:
            raise GatewayError(404, "not_found_error", "Key not found")
        row.active = False
        await s.commit()
    st.keys.invalidate()
    return {"id": key_id, "active": False}


@router.get("/usage")
async def usage(request: Request, days: int = 30, key_id: int | None = None):
    since = utcnow() - dt.timedelta(days=days)
    q = (
        select(
            UsageEvent.key_id, UsageEvent.model, func.count(),
            func.sum(UsageEvent.input_tokens), func.sum(UsageEvent.output_tokens),
        )
        .where(UsageEvent.ts >= since)
        .group_by(UsageEvent.key_id, UsageEvent.model)
    )
    if key_id is not None:
        q = q.where(UsageEvent.key_id == key_id)
    async with request.app.state.db.session() as s:
        rows = (await s.execute(q)).all()
        names = {k.id: (k.name, k.team) for k in (await s.execute(select(ApiKey))).scalars()}
    return [
        {
            "key_id": r[0], "key_name": names.get(r[0], ("?", "?"))[0], "team": names.get(r[0], ("?", "?"))[1],
            "model": r[1], "requests": r[2], "input_tokens": int(r[3] or 0), "output_tokens": int(r[4] or 0),
        }
        for r in rows
    ]


@router.get("/check-upstream")
async def check_upstream(request: Request):
    """Check provider credentials without creating a message or returning raw upstream errors."""
    import httpx
    st = request.app.state
    if st.sandbox:
        return {"ok": False, "reason": "local_simulation"}
    cfg = st.settings
    base = (await st.secrets.base_url()).rstrip("/")
    try:
        key = await st.secrets.provider_key()
        res = await st.client.get(
            base + "/v1/models?limit=100",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            timeout=12, follow_redirects=False,
        )
        if res.status_code != 200:
            return {"ok": False, "provider_status": res.status_code, "upstream": base}
        data = res.json()
        ids = [row["id"] for row in data["data"] if isinstance(row.get("id"), str)]
        return {"ok": bool(ids), "provider_status": 200, "upstream": base, "models": ids,
                "more": bool(data.get("has_more")), "test_model_listed": cfg.portal_test_model in ids}
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return {"ok": False, "reason": "connection_or_format_error", "upstream": base}


class SecretIn(BaseModel):
    value: str = Field(min_length=1, max_length=512)


@router.get("/settings")
async def get_settings(request: Request):
    """Состояние ключей, управляемых из админки (сами значения не отдаются)."""
    return await request.app.state.secrets.describe()


@router.post("/settings/provider")
async def set_provider(request: Request, body: SecretIn):
    """Сохранить ключ провайдера (ANTHROPIC_API_KEY) в базе."""
    value = body.value.strip()
    if len(value) < 20 or any(c.isspace() for c in value):
        raise GatewayError(400, "invalid_request_error", "Ключ провайдера выглядит некорректно")
    await request.app.state.secrets.set("anthropic_api_key", value)
    return await request.app.state.secrets.describe()


@router.delete("/settings/provider")
async def clear_provider(request: Request):
    """Вернуть ключ провайдера из файла окружения."""
    await request.app.state.secrets.clear("anthropic_api_key")
    return await request.app.state.secrets.describe()


@router.post("/settings/admin-token")
async def set_admin_token(request: Request, body: SecretIn):
    """Задать новый ADMIN_TOKEN (хранится в базе только как SHA-256)."""
    value = body.value.strip()
    if len(value) < 16 or any(c.isspace() for c in value):
        raise GatewayError(400, "invalid_request_error", "Токен должен быть не короче 16 символов без пробелов")
    from .security import hash_key
    await request.app.state.secrets.set("admin_token_sha256", hash_key(value))
    return await request.app.state.secrets.describe()


@router.delete("/settings/admin-token")
async def clear_admin_token(request: Request):
    """Вернуть ADMIN_TOKEN из файла окружения."""
    await request.app.state.secrets.clear("admin_token_sha256")
    return await request.app.state.secrets.describe()


@router.post("/settings/base-url")
async def set_base_url(request: Request, body: SecretIn):
    """Сохранить адрес API провайдера/прокси (ANTHROPIC_BASE_URL) в базе."""
    from .secrets import clean_base_url
    try:
        value = clean_base_url(body.value)
    except ValueError as exc:
        raise GatewayError(400, "invalid_request_error", str(exc))
    await request.app.state.secrets.set("anthropic_base_url", value)
    return await request.app.state.secrets.describe()


@router.delete("/settings/base-url")
async def clear_base_url(request: Request):
    """Вернуть адрес API из файла окружения (по умолчанию https://api.anthropic.com)."""
    await request.app.state.secrets.clear("anthropic_base_url")
    return await request.app.state.secrets.describe()
