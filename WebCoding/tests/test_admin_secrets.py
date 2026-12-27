"""Ключи, управляемые из админки: ключ провайдера и ADMIN_TOKEN."""
import httpx
import pytest
from fastapi.testclient import TestClient

from gateway.config import Settings
from gateway.main import create_app


def upstream(req: httpx.Request) -> httpx.Response:
    # отдаём статус 200 только если ключ провайдера правильный
    key = req.headers.get("x-api-key", "")
    if key != "sk-ant-NEWKEY1234567890":
        return httpx.Response(401, json={"error": "invalid"})
    if req.method == "GET" and req.url.path == "/v1/models":
        return httpx.Response(200, json={"data": [{"id": "claude-x"}]})
    return httpx.Response(
        200,
        json={"usage": {"input_tokens": 1, "output_tokens": 1},
              "content": [{"type": "text", "text": "OK"}]},
    )


@pytest.fixture
def ctx(tmp_path):
    cfg = Settings(
        _env_file=None,
        admin_token="env-admin-token",
        anthropic_api_key="sk-ant-OLDENV1234567890",
        anthropic_base_url="https://api.anthropic.com",
        database_url=f"sqlite+aiosqlite:///{tmp_path}/secrets.db",
        redis_url=None,
        admin_emails=["owner@example.test"],
        portal_models=[],
    )
    with TestClient(create_app(cfg, transport=httpx.MockTransport(upstream)),
                    headers={"x-cloud-client": "portal"}) as c:
        yield c, cfg


def login_admin(c):
    c.post("/portal/auth", json={"email": "owner@example.test", "pass": "testpass123", "register": True})
    r = c.post("/portal/auth", json={"email": "owner@example.test", "pass": "testpass123", "admin": True})
    assert r.status_code == 200, r.text


def test_provider_key_stored_in_db_and_used_by_proxy(ctx):
    c, _ = ctx
    login_admin(c)
    s = c.get("/admin/settings").json()
    assert s["provider"]["source"] == "env"
    assert s["provider"]["preview"].startswith("sk-ant")
    assert "sk-ant-OLDENV1234567890" not in str(s)

    r = c.post("/admin/settings/provider", json={"value": "sk-ant-NEWKEY1234567890"})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["provider"]["source"] == "db" and s["provider"]["set"] is True
    assert "sk-ant-NEWKEY1234567890" not in str(s)
    # до истечения кэша ключ уже подхвачен
    assert c.get("/admin/check-upstream").json()["ok"] is True

    # очистка возвращает env-ключ
    r = c.delete("/admin/settings/provider")
    assert r.json()["provider"]["source"] == "env"
    assert c.get("/admin/check-upstream").json()["provider_status"] == 401


def test_admin_token_rotation_from_admin_panel(ctx):
    c, _ = ctx
    login_admin(c)
    old = {"x-admin-token": "env-admin-token"}
    assert c.get("/admin/info", headers=old).status_code == 200
    r = c.post("/admin/settings/admin-token", json={"value": "new-rotated-admin-token-123"})
    assert r.status_code == 200, r.text
    # токены проверяем без сессионной cookie
    saved = dict(c.cookies)
    c.cookies.clear()
    # старый токен больше не работает, новый работает
    assert c.get("/admin/info", headers=old).status_code == 401
    assert c.get("/admin/info", headers={"x-admin-token": "new-rotated-admin-token-123"}).status_code == 200
    # метрики тоже по новому токену
    assert c.get("/metrics", headers=old).status_code == 401
    assert c.get("/metrics", headers={"x-admin-token": "new-rotated-admin-token-123"}).status_code == 200
    # сессия админа продолжает работать
    c.cookies.update(saved)
    assert c.get("/admin/info").status_code == 200
    c.cookies.clear()
    # очистка возвращает env-токен (делаем её с новым токеном)
    new_h = {"x-admin-token": "new-rotated-admin-token-123"}
    assert c.delete("/admin/settings/admin-token", headers=new_h).json()["admin_token"]["source"] == "env"
    assert c.get("/admin/info", headers=old).status_code == 200
    assert c.get("/admin/info", headers=new_h).status_code == 401


def test_secrets_validation_and_access(ctx):
    c, _ = ctx
    # без прав — 401
    assert c.get("/admin/settings").status_code == 401
    assert c.post("/admin/settings/provider", json={"value": "sk-ant-NEWKEY1234567890"}).status_code == 401
    login_admin(c)
    assert c.post("/admin/settings/provider", json={"value": "short"}).status_code == 400
    assert c.post("/admin/settings/provider", json={"value": "sk-ant-api03-abcdefghijklmnop qrst"}).status_code == 400
    assert c.post("/admin/settings/admin-token", json={"value": "short"}).status_code == 400
