import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from gateway.config import Settings
from gateway.main import create_app

SSE = (
    b'event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":11,"output_tokens":1}}}\n\n'
    b'event: message_delta\ndata: {"type":"message_delta","usage":{"output_tokens":7}}\n\n'
    b'event: message_stop\ndata: {"type":"message_stop"}\n\n'
)


@pytest.fixture
def env(tmp_path):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content) if req.content else {}
        seen.append((req.headers.get("x-api-key"), body))
        if body.get("stream"):
            return httpx.Response(200, content=SSE, headers={"content-type": "text/event-stream", "request-id": "req_s"})
        return httpx.Response(
            200, headers={"request-id": "req_1"},
            json={"id": "msg_1", "type": "message", "content": [{"type": "text", "text": "hi"}],
                  "usage": {"input_tokens": 5, "output_tokens": 3}},
        )

    settings = Settings(
        anthropic_api_key="sk-ant-REAL", admin_token="adm",
        database_url=f"sqlite+aiosqlite:///{tmp_path}/t.db", usage_flush_interval=0.1,
    )
    app = create_app(settings, transport=httpx.MockTransport(handler))
    with TestClient(app) as c:
        yield c, seen


def mk_key(c, **kw):
    r = c.post("/admin/keys", json={"name": "t", **kw}, headers={"x-admin-token": "adm"})
    assert r.status_code == 200, r.text
    return r.json()["key"]


MSG = {"model": "claude-x", "max_tokens": 10, "messages": [{"role": "user", "content": "hi"}]}


def test_auth_required(env):
    c, _ = env
    assert c.post("/v1/messages", json=MSG).status_code == 401
    assert c.post("/v1/messages", json=MSG, headers={"x-api-key": "bad"}).status_code == 401
    assert c.post("/admin/keys", json={"name": "x"}, headers={"x-admin-token": "no"}).status_code == 401


def test_proxy_swaps_key_and_caps_tokens(env):
    c, seen = env
    key = mk_key(c)
    r = c.post("/v1/messages", json={**MSG, "max_tokens": 999999}, headers={"x-api-key": key})
    assert r.status_code == 200 and r.json()["usage"]["output_tokens"] == 3
    assert seen[-1][0] == "sk-ant-REAL"
    assert seen[-1][1]["max_tokens"] == 8192
    assert r.headers["request-id"] == "req_1"


def test_stream_and_usage_accounting(env):
    c, _ = env
    key = mk_key(c)
    with c.stream("POST", "/v1/messages", json={**MSG, "stream": True}, headers={"x-api-key": key}) as r:
        assert r.status_code == 200
        assert r.read() == SSE
    c.post("/v1/messages", json=MSG, headers={"x-api-key": key})
    time.sleep(0.6)
    rows = c.get("/admin/usage", headers={"x-admin-token": "adm"}).json()
    assert rows[0]["requests"] == 2
    assert rows[0]["input_tokens"] == 11 + 5 and rows[0]["output_tokens"] == 7 + 3


def test_model_allowlist_and_rpm(env):
    c, _ = env
    key = mk_key(c, allowed_models=["claude-ok"], rpm=2)
    h = {"x-api-key": key}
    assert c.post("/v1/messages", json=MSG, headers=h).status_code == 403
    assert c.post("/v1/messages", json={**MSG, "model": "claude-ok"}, headers=h).status_code == 200
    r = c.post("/v1/messages", json={**MSG, "model": "claude-ok"}, headers=h)
    assert r.status_code == 429 and "retry-after" in r.headers
    assert r.json()["error"]["type"] == "rate_limit_error"


def test_budget_and_revoke(env):
    c, _ = env
    key = mk_key(c, monthly_token_limit=5)
    h = {"x-api-key": key}
    assert c.post("/v1/messages", json=MSG, headers=h).status_code == 200  # 8 токенов > 5
    assert c.post("/v1/messages", json=MSG, headers=h).status_code == 429
    kid = c.get("/admin/keys", headers={"x-admin-token": "adm"}).json()[0]["id"]
    c.delete(f"/admin/keys/{kid}", headers={"x-admin-token": "adm"})
    assert c.post("/v1/messages", json=MSG, headers=h).status_code == 401
