import datetime as dt
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from sqlalchemy import func, select

from .admin import key_status
from .db import UsageEvent, utcnow
from .proxy import identify

router = APIRouter()
HTML = Path(__file__).with_name("ui.html")


@router.get("/ui")
async def ui():
    return FileResponse(HTML, media_type="text/html; charset=utf-8", headers={"cache-control": "no-store"})


@router.get("/me")
async def me(request: Request):
    """Всё о своём ключе: лимиты, остаток, расход по моделям за 30 дней. Не списывает rpm."""
    info = await identify(request)
    st = request.app.state
    out = await key_status(st, info.id)
    q = (
        select(UsageEvent.model, func.count(), func.sum(UsageEvent.input_tokens), func.sum(UsageEvent.output_tokens))
        .where(UsageEvent.key_id == info.id, UsageEvent.ts >= utcnow() - dt.timedelta(days=30))
        .group_by(UsageEvent.model)
    )
    async with st.db.session() as s:
        rows = (await s.execute(q)).all()
    out["usage_30d"] = [
        {"model": r[0], "requests": r[1], "input_tokens": int(r[2] or 0), "output_tokens": int(r[3] or 0)} for r in rows
    ]
    return out
