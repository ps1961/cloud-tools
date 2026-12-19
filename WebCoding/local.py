"""Loopback-only test server with an isolated database and no paid network calls."""

import secrets
import httpx
import uvicorn
from gateway.main import create_app
from gateway.config import Settings


def mock(req):
    if req.url.path == "/v1/models":
        return httpx.Response(
            200, json={"data": [{"id": "cloud-local", "type": "model"}]}
        )
    if req.url.path.endswith("count_tokens"):
        return httpx.Response(200, json={"input_tokens": 4})
    return httpx.Response(
        200,
        json={
            "type": "message",
            "role": "assistant",
            "model": "cloud-local",
            "content": [
                {
                    "type": "text",
                    "text": "Шлюз принял запрос. Локальная проверка прошла успешно.",
                }
            ],
            "usage": {"input_tokens": 4, "output_tokens": 12},
        },
    )


def local_app():
    cfg = Settings(
        _env_file=None,
        anthropic_api_key="local",
        admin_token=secrets.token_urlsafe(),
        anthropic_base_url="https://local.invalid",
        database_url="sqlite+aiosqlite:///./local-only.db",
        redis_url=None,
        usage_flush_interval=0.1,
        portal_models=["cloud-local"],
    )
    app = create_app(cfg, transport=httpx.MockTransport(mock))
    app.state.sandbox = True
    return app


if __name__ == "__main__":
    uvicorn.run(local_app(), host="127.0.0.1", port=8080)
