"""User accounts and subscriptions. Existing admin-issued keys stay independent."""

import datetime as dt
import hashlib
import secrets
import re
from pathlib import Path
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update, delete, func, Index, ForeignKey, Boolean, false
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column
from starlette.concurrency import run_in_threadpool
from .admin import admin_auth
from .db import Base, ApiKey, UsageEvent, utcnow
from .security import hash_key, generate_key
from .errors import GatewayError

ROOT = Path(__file__).resolve().parents[1] / "frontend"
PLANS = [
    ["Пробный", 10, 40, 40],
    ["PRO", 1990, 500, 2000],
    ["MAX", 7490, 2000, 8000],
    ["ULTRA", 19450, 6000, 30000],
]
router = APIRouter()
COOKIE = "cloud_session"


class User(Base):
    __tablename__ = "portal_users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password: Mapped[str]
    plan: Mapped[int] = mapped_column(default=-1)
    expires: Mapped[dt.datetime | None]
    pending: Mapped[int | None]
    ticket: Mapped[str | None] = mapped_column(unique=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class Session(Base):
    __tablename__ = "portal_sessions"
    token: Mapped[str] = mapped_column(primary_key=True)
    uid: Mapped[int] = mapped_column(ForeignKey("portal_users.id"))
    expires: Mapped[dt.datetime] = mapped_column(index=True)


class Owner(Base):
    __tablename__ = "portal_owners"
    key_id: Mapped[int] = mapped_column(ForeignKey("api_keys.id"), primary_key=True)
    uid: Mapped[int] = mapped_column(ForeignKey("portal_users.id"), index=True)
    client: Mapped[str]


class Slot(Base):
    __tablename__ = "portal_slots"
    __table_args__ = (Index("ix_portal_slot", "uid", "ts"),)
    id: Mapped[str] = mapped_column(primary_key=True)
    uid: Mapped[int]
    ts: Mapped[dt.datetime] = mapped_column(default=utcnow)


def fail(status, message):
    raise GatewayError(
        status, "rate_limit_error" if status == 429 else "account_error", message
    )


def millis(t):
    return int(t.replace(tzinfo=dt.timezone.utc).timestamp() * 1000) if t else None


def active(u):
    return u.plan >= 0 and u.expires and u.expires > utcnow()


async def lock(s, uid):
    # First write serializes issuance and quota reservations on SQLite and PostgreSQL.
    await s.execute(update(User).where(User.id == uid).values(plan=User.plan))
    return await s.get(User, uid, populate_existing=True)


async def counts(s, u):
    now = utcnow()

    async def window(hours):
        start = (
            dt.datetime(1970, 1, 1) if u.plan == 0 else now - dt.timedelta(hours=hours)
        )
        return (
            await s.execute(
                select(func.count(), func.min(Slot.ts)).where(
                    Slot.uid == u.id, Slot.ts > start
                )
            )
        ).one()

    f, x = await window(5)
    w, y = await window(168)
    return dict(f=f, w=w, next5=millis(x), next7=millis(y))


async def check_key(st, kid, reserve=False):
    async with st.db.session() as s:
        uid = await s.scalar(select(Owner.uid).where(Owner.key_id == kid))
        if uid is None:
            return
        if reserve:
            await s.rollback()
        u = await lock(s, uid) if reserve else await s.get(User, uid)
        if not (await s.get(ApiKey, kid)).active:
            fail(401, "Ключ отозван")
        if not active(u):
            fail(403, "Подписка неактивна")
        if reserve:
            c = await counts(s, u)
            p = PLANS[u.plan]
            if c["f"] >= p[2] or c["w"] >= p[3]:
                fail(429, "Лимит подписки исчерпан")
            sid = secrets.token_hex(16)
            s.add(Slot(uid=uid, id=sid))
            await s.commit()
            return sid


async def release(st, sid):
    if sid:
        async with st.db.session.begin() as s:
            await s.execute(delete(Slot).where(Slot.id == sid))


async def guard(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if request.headers.get("x-cloud-client") != "portal" or request.headers.get(
        "sec-fetch-site", "same-origin"
    ) not in ("same-origin", "none"):
        fail(403, "Требуется запрос с сайта")


web = APIRouter(prefix="/portal", dependencies=[Depends(guard)])


async def current(request: Request):
    token = hash_key(request.cookies.get(COOKIE, ""))
    async with request.app.state.db.session() as s:
        uid = await s.scalar(
            select(Session.uid).where(
                Session.token == token, Session.expires > utcnow()
            )
        )
        if not uid:
            fail(401, "Войдите в аккаунт")
        return uid


def derive(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 600000).hex()


@web.post("/auth")
async def auth(request: Request, response: Response, body: dict):
    st = request.app.state
    ip = request.client.host if request.client else "unknown"
    # Лимит входа — отдельно для обычного входа и для входа в админку,
    # чтобы подбор пароля админа не тратил общий лимит пользователя.
    scope = "admin-login:" if body.get("admin") is True else "portal:"
    if not (await st.limiter.check(scope + hash_key(ip), 15))[0]:
        fail(429, "Слишком много попыток. Повторите через минуту")
    email = str(body.get("email", "")).lower().strip()
    password = body.get("pass")
    if (
        len(email) > 254
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
        or not isinstance(password, str)
        or not 8 <= len(password) <= 128
    ):
        fail(400, "Проверьте email и пароль (8–128 символов)")
    async with st.db.session() as s:
        user = await s.scalar(select(User).where(User.email == email))
        salt = user.password.split(":")[0] if user else secrets.token_hex(16)
        digest = salt + ":" + await run_in_threadpool(derive, password, salt)
        if body.get("register") is True:
            if user:
                fail(409, "Этот адрес уже зарегистрирован")
            user = User(email=email, password=digest)
            s.add(user)
            try:
                await s.flush()
            except IntegrityError:
                fail(409, "Адрес занят")
        elif not user or not secrets.compare_digest(user.password, digest):
            fail(401, "Проверьте email и пароль")
        else:
            # первичный администратор из ADMIN_EMAILS назначается, только пока
            # администраторов нет вовсе; дальше админов добавляют в панели
            if not user.is_admin and email in {e.lower().strip() for e in st.settings.admin_emails}:
                admins = await s.scalar(select(func.count()).select_from(User).where(User.is_admin.is_(True)))
                if not admins:
                    user.is_admin = True
            if body.get("admin") is True and not user.is_admin:
                fail(403, "Нет доступа к админке")
        raw = secrets.token_urlsafe(32)
        await s.execute(
            delete(Session).where(
                (Session.expires <= utcnow())
                | (Session.token == hash_key(request.cookies.get(COOKIE, "")))
            )
        )
        s.add(
            Session(
                uid=user.id,
                token=hash_key(raw),
                expires=utcnow() + dt.timedelta(days=7),
            )
        )
        await s.commit()
    response.set_cookie(
        COOKIE,
        raw,
        httponly=True,
        secure=request.url.scheme == "https"
        or request.url.hostname not in ("127.0.0.1", "localhost", "testserver"),
        samesite="lax",
        max_age=604800,
    )
    return {}


@web.post("/logout")
async def logout(request: Request, response: Response):
    async with request.app.state.db.session.begin() as s:
        await s.execute(
            delete(Session).where(
                Session.token == hash_key(request.cookies.get(COOKIE, ""))
            )
        )
    response.delete_cookie(COOKIE)
    return {}


def owned(uid):
    return (
        select(ApiKey, Owner.client)
        .join(Owner, Owner.key_id == ApiKey.id)
        .where(Owner.uid == uid, ApiKey.active.is_(True))
        .order_by(ApiKey.id)
    )


@web.post("/me")
async def me(request: Request, uid: int = Depends(current)):
    async with request.app.state.db.session() as s:
        u = await s.get(User, uid)
        keys = [
            dict(
                id=k.id,
                label=k.key_prefix + "…",
                name=k.name,
                client=c,
                created=millis(k.created_at),
            )
            for k, c in await s.execute(owned(uid))
        ]
        n, t = (
            await s.execute(
                select(
                    func.count(),
                    func.sum(UsageEvent.input_tokens + UsageEvent.output_tokens),
                )
                .join_from(UsageEvent, Owner, Owner.key_id == UsageEvent.key_id)
                .where(Owner.uid == uid)
            )
        ).one()
        return dict(
            email=u.email,
            is_admin=bool(u.is_admin),
            active=bool(active(u)),
            plan=u.plan,
            trial=u.plan >= 0,
            expires=millis(u.expires),
            pending=u.pending,
            keys=keys,
            requests=n,
            tokens=int(t or 0),
            **await counts(s, u),
        )


class KeyInput(BaseModel):
    name: str = Field(default="default", min_length=1, max_length=40)
    client: str = Field(default="Claude Code", min_length=1, max_length=32)


@web.post("/key")
async def issue(request: Request, body: KeyInput, uid: int = Depends(current)):
    st = request.app.state
    async with st.db.session.begin() as s:
        u = await lock(s, uid)
        if not active(u):
            fail(403, "Нет активной подписки")
        if len((await s.execute(owned(uid))).all()) >= (10 if u.plan == 3 else 1):
            fail(409, "Лимит ключей исчерпан")
        raw = generate_key()
        key = ApiKey(
            name=" ".join(body.name.split()) or "default",
            team="portal",
            key_hash=hash_key(raw),
            key_prefix=raw[:12],
            rpm=st.settings.default_rpm,
            allowed_models=st.settings.portal_models or None,
        )
        s.add(key)
        await s.flush()
        s.add(Owner(uid=uid, key_id=key.id, client=body.client))
    return {"key": raw}


class Removal(BaseModel):
    id: int


@web.post("/remove")
async def remove(request: Request, body: Removal, uid: int = Depends(current)):
    st = request.app.state
    async with st.db.session.begin() as s:
        k = await s.scalar(owned(uid).where(ApiKey.id == body.id))
        if not k:
            fail(404, "Ключ не найден")
        k.active = False
    st.keys.invalidate()
    return {}


class Page(BaseModel):
    offset: int = Field(default=0, ge=0, le=100000000)
    model: str = Field(default="", max_length=100)


@web.post("/history")
async def history(request: Request, body: Page, uid: int = Depends(current)):
    async with request.app.state.db.session() as s:
        q = (
            select(UsageEvent, ApiKey.key_prefix)
            .join_from(UsageEvent, Owner, Owner.key_id == UsageEvent.key_id)
            .join(ApiKey, ApiKey.id == Owner.key_id)
            .where(Owner.uid == uid)
        )
        models = (
            await s.scalars(q.with_only_columns(UsageEvent.model).distinct())
        ).all()
        if body.model:
            q = q.where(UsageEvent.model == body.model)
        items = (
            await s.execute(
                q.order_by(UsageEvent.ts.desc(), UsageEvent.id.desc())
                .offset(body.offset)
                .limit(26)
            )
        ).all()
        return dict(
            models=models,
            more=len(items) > 25,
            rows=[
                dict(
                    stamp=millis(e.ts),
                    model=e.model,
                    key_label=k + "…",
                    input_tokens=e.input_tokens,
                    output_tokens=e.output_tokens,
                    latency=e.latency_ms,
                )
                for e, k in items[:25]
            ],
        )


class Choice(BaseModel):
    agreement: str = ""
    plan: int = Field(ge=0, le=3)


async def activate(s, u):
    plan = u.pending
    if plan is None or (plan == 0 and u.plan >= 0):
        fail(409, "Недоступная заявка")
    start = u.expires if active(u) and plan == u.plan else utcnow()
    u.plan, u.expires = plan, start + dt.timedelta(days=30)
    u.pending = u.ticket = None
    if plan != 3:
        for key, _ in (await s.execute(owned(u.id))).all()[1:]:
            key.active = False


@web.post("/checkout")
async def checkout(request: Request, body: Choice, uid: int = Depends(current)):
    st = request.app.state
    async with st.db.session.begin() as s:
        u = await lock(s, uid)
        if body.plan == 0 and u.plan >= 0:
            fail(409, "Пробная подписка доступна только один раз до первой активации")
        if not st.sandbox and st.settings.rk_mode != "off":
            from .billing import begin
            return await begin(s,u,body,st.settings)
        u.pending, u.ticket = body.plan, secrets.token_hex(16)
        if st.sandbox:
            await activate(s, u)
    st.keys.invalidate()
    return {"pending": not st.sandbox}


@router.get("/portal/admin/requests", dependencies=[Depends(guard), Depends(admin_auth)])
@router.get("/admin/requests", dependencies=[Depends(admin_auth)])
async def requests_list(request: Request):
    async with request.app.state.db.session() as s:
        users = await s.scalars(select(User).where(User.ticket.is_not(None)))
        return [
            dict(
                email=u.email,
                ticket=u.ticket,
                plan=u.pending,
                tariff=PLANS[u.pending][0],
            )
            for u in users
        ]


@router.get("/portal/admin/users", dependencies=[Depends(guard), Depends(admin_auth)])
@router.get("/admin/users", dependencies=[Depends(admin_auth)])
async def admin_users(request: Request):
    """Пользователи портала для управления администраторами."""
    async with request.app.state.db.session() as s:
        users = (await s.scalars(select(User).order_by(User.id))).all()
    return [
        dict(
            id=u.id,
            email=u.email,
            plan=u.plan,
            active=bool(active(u)),
            is_admin=bool(u.is_admin),
        )
        for u in users
    ]


class AdminGrant(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    admin: bool = True


@router.post("/portal/admin/admins", dependencies=[Depends(guard), Depends(admin_auth)])
@router.post("/admin/admins", dependencies=[Depends(admin_auth)])
async def set_admin(request: Request, body: AdminGrant):
    """Назначить или снять администратора среди зарегистрированных пользователей."""
    email = body.email.lower().strip()
    async with request.app.state.db.session.begin() as s:
        u = await s.scalar(select(User).where(User.email == email))
        if not u:
            fail(404, "Пользователь не найден")
        if not body.admin and u.is_admin:
            left = await s.scalar(
                select(func.count()).select_from(User).where(User.is_admin.is_(True), User.id != u.id)
            )
            if not left:
                fail(409, "Последнего администратора нельзя снять")
        u.is_admin = body.admin
    return {"email": email, "admin": body.admin}


@router.post("/portal/admin/requests/{ticket}/{decision}", dependencies=[Depends(guard), Depends(admin_auth)])
@router.post("/admin/requests/{ticket}/{decision}", dependencies=[Depends(admin_auth)])
async def decide(ticket: str, decision: str, request: Request):
    st = request.app.state
    async with st.db.session() as s:
        uid = await s.scalar(select(User.id).where(User.ticket == ticket))
        if not uid or decision not in ("approve", "reject"):
            fail(404, "Заявка не найдена")
        await s.rollback()
    async with st.db.session.begin() as s:
        u = await lock(s, uid)
        if u.ticket != ticket:
            fail(409, "Заявка изменилась")
        if decision == "approve":
            await activate(s, u)
        else:
            u.pending = u.ticket = None
    st.keys.invalidate()
    return {"ok": True}


@router.get("/portal/config")
async def config(request: Request, response: Response):
    st = request.app.state
    response.headers["Cache-Control"] = "no-store"
    return dict(
        plans=PLANS,
        demo=st.sandbox,
        model="cloud-local" if st.sandbox else st.settings.portal_test_model,
    )


@router.get("/")
@router.get("/api")
@router.get("/api/{page:path}")
async def site(request: Request):
    from .legal import footer
    from fastapi.responses import HTMLResponse
    markup=(ROOT / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(markup.replace("<!--SELLER-->",footer(request.app.state.settings)), headers={"cache-control":"no-cache"})


router.include_router(web)


@router.get("/portal/runtime.js")
async def runtime(request: Request):
    import json

    settings = request.app.state.settings
    sandbox = request.app.state.sandbox
    from .legal import VERSION
    data = dict(
        plans=PLANS,
        demo=sandbox,
        payment="off" if sandbox else settings.rk_mode, agreement=VERSION,
        testModel="cloud-local" if sandbox else settings.portal_test_model,
    )
    return Response(
        "window.RUNTIME=" + json.dumps(data) + ";",
        media_type="text/javascript",
        headers={"Cache-Control": "no-store"},
    )
