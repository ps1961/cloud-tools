import asyncio
import json
import logging
import random
import time

import anyio
import httpx
from fastapi import APIRouter, Request
from fastapi.responses import Response, StreamingResponse

from .errors import GatewayError
from .metrics import LATENCY, REQUESTS, TOKENS
from .security import KeyInfo
from .portal import check_key, release
from .usage import Event, SSEUsageTap

log = logging.getLogger("gateway.proxy")
router = APIRouter()

RETRYABLE = {429, 500, 502, 503, 529}
KEEP_RESP_HEADERS = {"request-id", "retry-after"}  # остальное (в т.ч. org-id и лимиты Anthropic) не раскрываем


def _backoff(attempt: int) -> float:
    return min(0.5 * 2**attempt, 8.0) + random.uniform(0, 0.25)


def _retry_delay(resp: httpx.Response, attempt: int) -> float | None:
    ra = resp.headers.get("retry-after")
    if ra:
        try:
            v = float(ra)
            return v if v <= 30 else None  # слишком долго ждать: отдаём ошибку клиенту
        except ValueError:
            pass
    return _backoff(attempt)


def _resp_headers(resp: httpx.Response) -> dict:
    return {k: v for k, v in resp.headers.items() if k.lower() in KEEP_RESP_HEADERS}


async def identify(request: Request) -> KeyInfo:
    """Находит ключ без списания лимита rpm (для /me)."""
    st = request.app.state
    raw = request.headers.get("x-api-key", "")
    if not raw:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            raw = auth[7:].strip()
    if not raw:
        raise GatewayError(401, "authentication_error", "Missing API key")
    info = await st.keys.lookup(raw)
    if info is None:
        raise GatewayError(401, "authentication_error", "Invalid API key")
    return info


async def authorize(request: Request) -> KeyInfo:
    info = await identify(request)
    await check_key(request.app.state, info.id)
    st = request.app.state
    ok, retry = await st.limiter.check(info.id, info.rpm)
    if not ok:
        raise GatewayError(429, "rate_limit_error", "Rate limit exceeded", {"retry-after": str(retry)})
    return info


async def read_body(request: Request) -> bytes:
    limit = request.app.state.settings.max_body_bytes
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > limit:
        raise GatewayError(413, "request_too_large", "Request body too large")
    raw = await request.body()
    if len(raw) > limit:
        raise GatewayError(413, "request_too_large", "Request body too large")
    return raw


async def send_upstream(request: Request, method: str, path: str, content: bytes | None, stream: bool):
    st = request.app.state
    s = st.settings
    headers = {
        "x-api-key": await st.secrets.provider_key(),
        "anthropic-version": request.headers.get("anthropic-version", "2023-06-01"),
    }
    if content is not None:
        headers["content-type"] = "application/json"
    if beta := request.headers.get("anthropic-beta"):
        headers["anthropic-beta"] = beta
    url = (await st.secrets.base_url()).rstrip("/") + path

    attempt = 0
    while True:
        req = st.client.build_request(method, url, headers=headers, content=content)
        try:
            resp = await st.client.send(req, stream=stream)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            if attempt >= s.max_retries:
                raise GatewayError(502, "api_error", "Upstream unreachable")
            await asyncio.sleep(_backoff(attempt))
            attempt += 1
            continue
        except httpx.HTTPError:
            raise GatewayError(502, "api_error", "Upstream request failed")
        # ретраим только до начала отдачи тела клиенту
        if resp.status_code in RETRYABLE and attempt < s.max_retries:
            delay = _retry_delay(resp, attempt)
            if delay is not None:
                await resp.aclose()
                await asyncio.sleep(delay)
                attempt += 1
                continue
        return resp


def _finish(request: Request, info: KeyInfo, model: str, resp: httpx.Response, usage: dict, started: float):
    st = request.app.state
    status = resp.status_code
    latency = time.monotonic() - started
    ok = 200 <= status < 300
    label_model = model if ok else "n/a"  # защита метрик от мусорных значений model
    REQUESTS.labels(info.team, label_model, str(status)).inc()
    LATENCY.labels(label_model).observe(latency)
    if not ok:
        log.info("key=%s model=%s status=%s latency_ms=%d", info.name, model, status, latency * 1000)
        return
    inp, out = usage.get("input_tokens", 0) or 0, usage.get("output_tokens", 0) or 0
    TOKENS.labels(info.team, model, "input").inc(inp)
    TOKENS.labels(info.team, model, "output").inc(out)
    rid = resp.headers.get("request-id")
    st.recorder.record(Event(
        key_id=info.id, model=model, input_tokens=inp, output_tokens=out,
        cache_read=usage.get("cache_read_input_tokens", 0) or 0,
        cache_creation=usage.get("cache_creation_input_tokens", 0) or 0,
        status=status, latency_ms=int(latency * 1000), request_id=rid,
    ))
    log.info("key=%s model=%s status=%s in=%d out=%d latency_ms=%d req=%s",
             info.name, model, status, inp, out, latency * 1000, rid)


@router.post("/v1/messages")
async def create_message(request: Request):
    st = request.app.state
    s = st.settings
    info = await authorize(request)
    raw = await read_body(request)
    try:
        body = json.loads(raw)
    except ValueError:
        raise GatewayError(400, "invalid_request_error", "Body must be valid JSON")
    if not isinstance(body, dict) or not isinstance(body.get("model"), str):
        raise GatewayError(400, "invalid_request_error", "Field 'model' is required")
    model = body["model"]

    if info.allowed_models and model not in info.allowed_models:
        raise GatewayError(403, "permission_error", f"Model '{model}' is not allowed for this key")
    if info.monthly_token_limit is not None and await st.budget.used(info.id) >= info.monthly_token_limit:
        raise GatewayError(429, "rate_limit_error", "Monthly token budget exceeded")
    if info.window_token_limit is not None and \
            await st.budget.window_used(info.id, s.window_hours) >= info.window_token_limit:
        ra = await st.budget.window_retry_after(info.id, s.window_hours, info.window_token_limit)
        raise GatewayError(
            429, "rate_limit_error",
            f"Token limit for the {s.window_hours}h window exceeded. Try again in about {max(ra // 60, 1)} min",
            {"retry-after": str(ra)},
        )

    mt = body.get("max_tokens")
    if isinstance(mt, int) and mt > s.max_tokens_cap:
        body["max_tokens"] = s.max_tokens_cap
    payload = json.dumps(body).encode()
    stream = bool(body.get("stream"))
    started = time.monotonic()

    slot = await check_key(st, info.id, reserve=True)
    try:
        resp = await send_upstream(request, "POST", "/v1/messages", payload, stream)
    except BaseException:
        with anyio.CancelScope(shield=True):
            await release(st, slot)
        raise
    if not resp.is_success:
        await release(st, slot)

    if not stream:
        data = resp.content
        usage = {}
        try:
            usage = json.loads(data).get("usage", {}) or {}
        except (ValueError, AttributeError):
            pass
        _finish(request, info, model, resp, usage, started)
        return Response(data, status_code=resp.status_code, media_type="application/json",
                        headers=_resp_headers(resp))

    tap = SSEUsageTap()

    async def gen():
        try:
            async for chunk in resp.aiter_bytes():
                tap.feed(chunk)
                yield chunk
        finally:
            # выполняется и при отключении клиента: закрываем апстрим и фиксируем то, что успели
            with anyio.CancelScope(shield=True):
                await resp.aclose()
            _finish(request, info, model, resp, tap.usage, started)

    headers = _resp_headers(resp)
    headers.update({"cache-control": "no-cache", "x-accel-buffering": "no"})
    return StreamingResponse(
        gen(), status_code=resp.status_code,
        media_type=resp.headers.get("content-type", "text/event-stream"), headers=headers,
    )


@router.post("/v1/messages/count_tokens")
async def count_tokens(request: Request):
    await authorize(request)
    raw = await read_body(request)
    resp = await send_upstream(request, "POST", "/v1/messages/count_tokens", raw, False)
    return Response(resp.content, status_code=resp.status_code, media_type="application/json",
                    headers=_resp_headers(resp))


@router.get("/v1/models")
async def list_models(request: Request):
    await authorize(request)
    path = "/v1/models" + (("?" + request.url.query) if request.url.query else "")
    resp = await send_upstream(request, "GET", path, None, False)
    return Response(resp.content, status_code=resp.status_code, media_type="application/json",
                    headers=_resp_headers(resp))
