import datetime as dt
import secrets

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .db import ApiKey, UsageEvent, utcnow
from .errors import GatewayError
from .security import generate_key, hash_key


def admin_auth(request: Request):
    token = request.headers.get("x-admin-token", "")
    auth = request.headers.get("authorization", "")
    if not token and auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    if not token or not secrets.compare_digest(token, request.app.state.settings.admin_token):
        raise GatewayError(401, "authentication_error", "Invalid admin token")


router = APIRouter(prefix="/admin", dependencies=[Depends(admin_auth)])


class KeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    team: str = "default"
    rpm: int | None = None
    monthly_token_limit: int | None = None
    allowed_models: list[str] | None = None


class KeyUpdate(BaseModel):
    name: str | None = None
    team: str | None = None
    rpm: int | None = None
    monthly_token_limit: int | None = None
    allowed_models: list[str] | None = None
    active: bool | None = None


def _out(k: ApiKey) -> dict:
    return {
        "id": k.id, "name": k.name, "team": k.team, "key_prefix": k.key_prefix, "rpm": k.rpm,
        "monthly_token_limit": k.monthly_token_limit, "allowed_models": k.allowed_models,
        "active": k.active, "created_at": k.created_at.isoformat(),
    }


@router.post("/keys")
async def create_key(body: KeyCreate, request: Request):
    st = request.app.state
    raw = generate_key()
    row = ApiKey(
        name=body.name, team=body.team, key_hash=hash_key(raw), key_prefix=raw[:8],
        rpm=body.rpm if body.rpm is not None else st.settings.default_rpm,
        monthly_token_limit=body.monthly_token_limit, allowed_models=body.allowed_models,
    )
    async with st.db.session() as s:
        s.add(row)
        await s.commit()
    return {**_out(row), "key": raw, "note": "Ключ показывается один раз, сохраните его."}


@router.get("/keys")
async def list_keys(request: Request):
    async with request.app.state.db.session() as s:
        rows = (await s.execute(select(ApiKey).order_by(ApiKey.id))).scalars().all()
    return [_out(r) for r in rows]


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
