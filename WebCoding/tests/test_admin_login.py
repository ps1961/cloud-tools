"""Вход в админку по сессии пользователя и управление администраторами."""
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from gateway.config import Settings
from gateway.db import Database
from gateway.main import create_app


@pytest.fixture
def ctx(tmp_path):
    cfg = Settings(
        _env_file=None,
        admin_token="tok",
        anthropic_api_key="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path}/admin.db",
        redis_url=None,
        admin_emails=["owner@example.test"],
    )
    with TestClient(
        create_app(cfg, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={}))),
        headers={"x-cloud-client": "portal"},
    ) as c:
        yield c, cfg


def register(c, email):
    r = c.post("/portal/auth", json={"email": email, "pass": "testpass123", "register": True})
    assert r.status_code == 200, r.text


def login(c, email, admin=False):
    return c.post("/portal/auth", json={"email": email, "pass": "testpass123", "admin": admin})


def test_owner_gets_admin_by_login(ctx):
    c, _ = ctx
    register(c, "owner@example.test")
    # после регистрации роли ещё нет: обычная сессия админку не открывает
    assert c.get("/admin/info").status_code == 401
    assert login(c, "owner@example.test", admin=True).status_code == 200
    assert c.get("/admin/info").status_code == 200
    assert c.get("/admin/session").json()["email"] == "owner@example.test"
    # и после обычного входа тоже
    assert login(c, "owner@example.test").status_code == 200
    assert c.get("/admin/requests").status_code == 200


def test_regular_user_is_not_admin(ctx):
    c, _ = ctx
    register(c, "user@example.test")
    r = login(c, "user@example.test", admin=True)
    assert r.status_code == 403
    assert "Нет доступа" in r.text
    assert login(c, "user@example.test").status_code == 200
    assert c.post("/portal/me").status_code == 200
    assert c.get("/admin/info").status_code == 401
    assert c.get("/admin/requests").status_code == 401
    assert c.get("/metrics").status_code == 401


def test_admin_token_still_works(ctx):
    c, _ = ctx
    assert c.get("/admin/info", headers={"x-admin-token": "tok"}).status_code == 200
    assert c.get("/admin/info", headers={"authorization": "Bearer tok"}).status_code == 200
    assert c.get("/admin/session", headers={"x-admin-token": "tok"}).json() == {"token": True, "email": None}


def test_grant_and_revoke_admin_from_users(ctx):
    c, _ = ctx
    token = {"x-admin-token": "tok"}
    register(c, "owner@example.test")
    register(c, "second@example.test")
    login(c, "owner@example.test", admin=True)

    users = c.get("/admin/users").json()
    assert {u["email"] for u in users} == {"owner@example.test", "second@example.test"}
    assert [u["email"] for u in users if u["is_admin"]] == ["owner@example.test"]

    # администратор по сессии может назначать админов (а не только по токену)
    r = c.post("/admin/admins", json={"email": "second@example.test", "admin": True})
    assert r.status_code == 200, r.text
    assert c.post("/admin/admins", json={"email": "nobody@example.test", "admin": True}).status_code == 404

    login(c, "second@example.test", admin=True)
    assert c.get("/admin/info").status_code == 200

    # снять второго можно, последнего — нельзя
    assert c.post("/admin/admins", json={"email": "second@example.test", "admin": False}).status_code == 200
    login(c, "second@example.test")
    assert c.get("/admin/info").status_code == 401
    # owner снова администратор; снять последнего администратора нельзя ни токеном, ни сессией
    assert login(c, "owner@example.test", admin=True).status_code == 200
    assert c.post("/admin/admins", json={"email": "owner@example.test", "admin": False}).status_code == 409
    assert c.post("/admin/admins", json={"email": "owner@example.test", "admin": False},
                  headers={"x-admin-token": "tok"}).status_code == 409


def test_admin_cookie_cross_site_is_rejected(ctx):
    c, _ = ctx
    register(c, "owner@example.test")
    login(c, "owner@example.test", admin=True)
    assert c.get("/admin/info", headers={"sec-fetch-site": "cross-site"}).status_code == 401
    assert c.get("/admin/info", headers={"sec-fetch-site": "same-origin"}).status_code == 200
    # чужой Origin с cookie тоже не проходит
    assert c.get("/admin/info", headers={"origin": "https://evil.invalid"}).status_code == 401


def test_admin_role_survives_normal_user_routes(ctx):
    c, _ = ctx
    register(c, "owner@example.test")
    login(c, "owner@example.test", admin=True)
    # админ остаётся обычным пользователем портала: кабинет и ключи работают
    assert c.post("/portal/checkout", json={"plan": 1}).json() == {"pending": True}
    ticket = c.get("/admin/requests").json()[0]["ticket"]
    assert c.post(f"/admin/requests/{ticket}/approve").status_code == 200
    assert c.post("/portal/key", json={"name": "k"}).status_code == 200


def test_migration_adds_is_admin(tmp_path):
    import asyncio
    from sqlalchemy import text as sql

    url = f"sqlite+aiosqlite:///{tmp_path}/old.db"

    async def run():
        db = Database(url)
        async with db.engine.begin() as conn:
            await conn.execute(sql(
                "CREATE TABLE portal_users (id INTEGER PRIMARY KEY, email TEXT UNIQUE, "
                "password TEXT NOT NULL, plan INTEGER NOT NULL DEFAULT -1, expires DATETIME, "
                "pending INTEGER, ticket TEXT UNIQUE)"))
            await conn.execute(sql("CREATE TABLE api_keys (id INTEGER PRIMARY KEY, name TEXT, team TEXT, "
                                   "key_hash TEXT, key_prefix TEXT, rpm INTEGER, monthly_token_limit BIGINT, "
                                   "allowed_models JSON, active BOOLEAN, created_at DATETIME)"))
        await db.init()
        async with db.engine.connect() as conn:
            cols = [r[1] for r in await conn.execute(sql("PRAGMA table_info(portal_users)"))]
            cols_k = [r[1] for r in await conn.execute(sql("PRAGMA table_info(api_keys)"))]
        await db.close()
        return cols, cols_k

    cols, cols_k = asyncio.run(run())
    assert "is_admin" in cols and "window_token_limit" in cols_k


def test_portal_me_exposes_is_admin(ctx):
    c, _ = ctx
    register(c, "owner@example.test")
    register(c, "user@example.test")
    assert c.post("/portal/me").json()["is_admin"] is False
    login(c, "owner@example.test", admin=True)
    assert c.post("/portal/me").json()["is_admin"] is True
    login(c, "user@example.test")
    assert c.post("/portal/me").json()["is_admin"] is False


def test_portal_admin_api_requires_admin_and_guard(ctx):
    c, _ = ctx
    register(c, "owner@example.test")
    register(c, "user@example.test")
    login(c, "user@example.test")
    for path in ["/portal/admin/info", "/portal/admin/keys", "/portal/admin/users",
                 "/portal/admin/requests", "/portal/admin/payments"]:
        assert c.get(path).status_code == 401, path
    login(c, "owner@example.test", admin=True)
    assert c.get("/portal/admin/info").status_code == 200
    assert c.get("/portal/admin/users").status_code == 200
    assert c.get("/portal/admin/keys").status_code == 200
    assert c.get("/portal/admin/payments").status_code == 200
    # без заголовка x-cloud-client (guard) запрос отклоняется, даже у админа
    r = c.get("/portal/admin/info", headers={"x-cloud-client": ""})
    assert r.status_code == 403
    # и с чужого сайта тоже
    r = c.get("/portal/admin/info", headers={"sec-fetch-site": "cross-site"})
    assert r.status_code in (401, 403)
