import time
import httpx
import pytest
from fastapi.testclient import TestClient
from gateway.config import Settings
from gateway.main import create_app


@pytest.fixture
def client(tmp_path):
    def answer(req):
        if b"unavailable" in req.content:
            return httpx.Response(400, json={"error": "invalid"})
        return httpx.Response(
            200,
            json={
                "usage": {"input_tokens": 5, "output_tokens": 2},
                "content": [{"type": "text", "text": "OK"}],
            },
        )

    cfg = Settings(
        _env_file=None,
        admin_token="test",
        anthropic_api_key="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path}/test.db",
        redis_url=None,
        usage_flush_interval=0.03,
        portal_models=[],
    )
    with TestClient(
        create_app(cfg, transport=httpx.MockTransport(answer)),
        headers={"x-cloud-client": "portal"},
    ) as c:
        yield c


admin = {"x-admin-token": "test"}


def login(c, email, register=True):
    r = c.post(
        "/portal/auth",
        json={"email": email, "pass": "testpass123", "register": register},
    )
    assert r.status_code == 200, r.text


def activate(c, plan):
    assert c.post("/portal/checkout", json={"plan": plan}).json() == {"pending": True}
    assert c.get("/admin/requests").status_code == 401
    ticket = c.get("/admin/requests", headers=admin).json()[0]["ticket"]
    path = "/admin/requests/" + ticket + "/approve"
    assert c.post(path, headers=admin).status_code == 200
    assert c.post(path, headers=admin).status_code == 404


def test_portal(client):
    c = client
    assert c.post("/portal/me").status_code == 401
    assert (
        c.post(
            "/portal/auth", headers={"sec-fetch-site": "cross-site"}, json={}
        ).status_code
        == 403
    )
    login(c, "one@example.test")
    assert c.post("/portal/key", json={}).status_code == 403
    activate(c, 1)
    raw = c.post("/portal/key", json={"name": "Test", "client": "API"}).json()["key"]
    assert c.post("/portal/key", json={}).status_code == 409
    h = {"x-api-key": raw}
    assert (
        c.post("/v1/messages", json={"model": "unavailable"}, headers=h).status_code
        == 400
    )
    assert c.post("/v1/messages", json={"model": "ok"}, headers=h).status_code == 200
    for _ in range(50):
        time.sleep(0.025)
        a = c.post("/portal/me").json()
        if a["requests"]:
            break
    assert a["tokens"] == 7 and a["f"] == a["w"] == 1 and raw not in str(a)
    kid = a["keys"][0]["id"]
    assert c.get("/me", headers=h).status_code == 200
    assert len(c.post("/portal/history", json={}).json()["rows"]) == 1
    assert c.post("/portal/logout").status_code == 200
    login(c, "two@example.test")
    assert c.post("/portal/history", json={}).json()["rows"] == []
    assert c.post("/portal/remove", json={"id": kid}).status_code == 404
    login(c, "one@example.test", False)
    assert c.post("/portal/remove", json={"id": kid}).status_code == 200
    assert c.post("/v1/messages", json={"model": "ok"}, headers=h).status_code == 401
    assert c.post("/portal/me").json()["requests"] == 1


def test_trial(client):
    c = client
    login(c, "trial@example.test")
    activate(c, 0)
    key = c.post("/portal/key", json={}).json()["key"]
    for i in range(41):
        r = c.post("/v1/messages", json={"model": "ok"}, headers={"x-api-key": key})
        assert r.status_code == (200 if i < 40 else 429)
    assert c.post("/portal/checkout", json={"plan": 0}).status_code == 409


def test_provider_check(tmp_path):
    seen=[]
    def handler(req):
        seen.append((req.method,req.url.path))
        assert req.headers["x-api-key"]=="upstream-test-only"
        if len(seen)==1:
            return httpx.Response(200,json={"data":[{"id":"sample-model"}]})
        return httpx.Response(401,text="sensitive raw data")
    cfg=Settings(_env_file=None,admin_token="test",anthropic_api_key="upstream-test-only",
        anthropic_base_url="https://api.anthropic.com",portal_test_model="sample-model",
        database_url=f"sqlite+aiosqlite:///{tmp_path}/check.db",redis_url=None)
    with TestClient(create_app(cfg,transport=httpx.MockTransport(handler))) as c:
        path="/admin/check-upstream"
        assert c.get(path).status_code==401 and not seen
        result=c.get(path,headers=admin).json()
        assert result["ok"] and result["test_model_listed"]
        failed=c.get(path,headers=admin).json()
        assert failed["ok"] is False and failed["provider_status"]==401
        assert failed["upstream"]=="https://api.anthropic.com"
        assert seen==[("GET","/v1/models")]*2


def test_webcoding_cross_origin(client):
    headers = {
        "Origin": "https://webcoding.live",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,x-api-key",
    }
    path = "https://api.webcoding.live/v1/messages"
    preflight = client.options(path, headers=headers)
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == headers["Origin"]
    assert "access-control-allow-credentials" not in preflight.headers
    invalid = client.post(path, headers={"Origin": headers["Origin"]}, json={})
    assert invalid.status_code == 401
    assert invalid.headers["access-control-allow-origin"] == headers["Origin"]
    headers["Origin"] = "https://other.invalid"
    denied = client.options(path, headers=headers)
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers


def test_webcoding_portal(client):
    for path in ["/", "/api/account/", "/api/docs/", "/api/register"]:
        page = client.get("https://webcoding.live" + path)
        assert page.status_code == 200 and "WebCoding" in page.text
    result = client.post("https://webcoding.live/portal/auth",
                         json={"email":"domain@example.test","pass":"local-qa-22","register":True})
    assert result.status_code == 200
    cookie = result.headers["set-cookie"].lower()
    assert "domain=" not in cookie and "secure" in cookie and "httponly" in cookie
