import hashlib
import secrets
import time
from dataclasses import dataclass

from sqlalchemy import select

from .db import ApiKey, Database


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def generate_key() -> str:
    return "gw-" + secrets.token_urlsafe(32)


@dataclass(frozen=True)
class KeyInfo:
    id: int
    name: str
    team: str
    rpm: int
    monthly_token_limit: int | None
    allowed_models: tuple | None
    window_token_limit: int | None = None


class KeyStore:
    """Поиск ключа по хэшу с коротким TTL-кэшем, чтобы не ходить в БД на каждый запрос."""

    def __init__(self, db: Database, ttl: float = 30.0):
        self.db, self.ttl = db, ttl
        self._cache: dict[str, tuple[float, KeyInfo]] = {}

    async def lookup(self, raw: str) -> KeyInfo | None:
        h = hash_key(raw)
        hit = self._cache.get(h)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        async with self.db.session() as s:
            row = (await s.execute(select(ApiKey).where(ApiKey.key_hash == h))).scalar_one_or_none()
        if row is None or not row.active:
            self._cache.pop(h, None)
            return None  # негативный результат не кэшируем (защита от разрастания кэша)
        info = KeyInfo(
            row.id, row.name, row.team, row.rpm, row.monthly_token_limit,
            tuple(row.allowed_models) if row.allowed_models else None,
            window_token_limit=row.window_token_limit,
        )
        self._cache[h] = (time.monotonic() + self.ttl, info)
        return info

    def invalidate(self):
        self._cache.clear()
