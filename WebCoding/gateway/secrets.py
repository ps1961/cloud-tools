"""Ключи, которыми можно управлять из админки, хранятся в базе.

Порядок приоритета: значение из админки (таблица gateway_settings) → значение
из файла окружения. Если в админке значение очищено, снова действует env.
Кэш короткий (TTL), поэтому при нескольких воркерах смена подхватывается
всеми процессами через несколько секунд.
"""
import datetime as dt
import secrets
import time
from urllib.parse import urlsplit

from sqlalchemy import DateTime, String, delete, select
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, utcnow
from .security import hash_key

PROVIDER_KEY = "anthropic_api_key"
ADMIN_TOKEN = "admin_token_sha256"
BASE_URL = "anthropic_base_url"
DEFAULT_BASE_URL = "https://api.anthropic.com"


def clean_base_url(value: str) -> str:
    """Проверяет адрес прокси/провайдера и возвращает его без хвостового «/».

    Разрешены только http/https с хостом, без логина/пароля и без пробелов.
    Путь разрешён (например, https://proxy.example.com/anthropic), запрос и
    фрагмент — нет: к адресу дописывается /v1/....
    """
    raw = value.strip()
    if not raw or len(raw) > 300 or any(c.isspace() for c in raw):
        raise ValueError("Адрес должен быть одной строкой без пробелов, до 300 символов")
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Адрес должен начинаться с https:// (или http://) и содержать хост")
    if parts.username or parts.password:
        raise ValueError("Логин и пароль в адресе не указывайте — ключ задаётся отдельным полем")
    if parts.query or parts.fragment:
        raise ValueError("Уберите ? и # из адреса — он указывает только базу API")
    return raw.rstrip("/")


class SecretSetting(Base):
    __tablename__ = "gateway_settings"
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(512))
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


def mask(value: str) -> str:
    """Безопасный для показа фрагмент: начало и последние 4 символа."""
    if not value:
        return ""
    if len(value) <= 12:
        return "…" + value[-2:]
    return value[:7] + "…" + value[-4:]


class Secrets:
    def __init__(self, db, settings, ttl: float = 5.0):
        self.db, self.settings, self.ttl = db, settings, ttl
        self._cache: dict[str, tuple[float, tuple[str, dt.datetime | None] | None]] = {}

    async def _row(self, name: str) -> tuple[str, dt.datetime | None] | None:
        hit = self._cache.get(name)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        async with self.db.session() as s:
            row = await s.get(SecretSetting, name)
        value = (row.value, row.updated_at) if row else None
        self._cache[name] = (time.monotonic() + self.ttl, value)
        return value

    async def provider_key(self) -> str:
        """Ключ провайдера: из админки, если задан, иначе из окружения."""
        row = await self._row(PROVIDER_KEY)
        return row[0] if row else self.settings.anthropic_api_key

    async def base_url(self) -> str:
        """Адрес API (ANTHROPIC_BASE_URL): из админки, если задан, иначе из окружения."""
        row = await self._row(BASE_URL)
        return (row[0] if row else self.settings.anthropic_base_url) or DEFAULT_BASE_URL

    async def admin_token_matches(self, token: str) -> bool:
        """ADMIN_TOKEN: из админки (хранится хэш), иначе из окружения."""
        row = await self._row(ADMIN_TOKEN)
        expected = row[0] if row else hash_key(self.settings.admin_token)
        return bool(token) and secrets.compare_digest(hash_key(token), expected)

    async def describe(self) -> dict:
        provider = await self._row(PROVIDER_KEY)
        admin = await self._row(ADMIN_TOKEN)
        base = await self._row(BASE_URL)
        env_provider = bool(self.settings.anthropic_api_key)
        env_base = self.settings.anthropic_base_url or DEFAULT_BASE_URL
        return {
            "base_url": {
                "value": base[0] if base else env_base,
                "source": "db" if base else "env",
                "is_default": (base[0] if base else env_base).rstrip("/") == DEFAULT_BASE_URL,
                "updated_at": base[1].isoformat() + "Z" if base and base[1] else None,
            },
            "provider": {
                "set": bool(provider) or env_provider,
                "source": "db" if provider else ("env" if env_provider else "none"),
                "preview": mask(provider[0] if provider else self.settings.anthropic_api_key),
                "updated_at": provider[1].isoformat() + "Z" if provider and provider[1] else None,
            },
            "admin_token": {
                "set": True,
                "source": "db" if admin else "env",
                "updated_at": admin[1].isoformat() + "Z" if admin and admin[1] else None,
            },
        }

    async def set(self, name: str, value: str) -> None:
        async with self.db.session.begin() as s:
            row = await s.get(SecretSetting, name)
            if row is None:
                s.add(SecretSetting(name=name, value=value, updated_at=utcnow()))
            else:
                row.value, row.updated_at = value, utcnow()
        self._cache[name] = (time.monotonic() + self.ttl, (value, utcnow()))

    async def clear(self, name: str) -> None:
        async with self.db.session.begin() as s:
            await s.execute(delete(SecretSetting).where(SecretSetting.name == name))
        self._cache[name] = (time.monotonic() + self.ttl, None)
