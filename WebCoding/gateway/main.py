import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from . import admin, proxy, ui, portal, billing, legal, cleanup, secrets
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from .admin import admin_auth
from .config import Settings
from .db import Database
from .errors import GatewayError, gateway_error_handler
from .limits import BudgetTracker, RateLimiter
from .security import KeyStore
from .usage import UsageRecorder


def create_app(settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(settings.database_url)
        await db.init()
        redis = None
        if settings.redis_url:
            import redis.asyncio as aioredis
            redis = aioredis.from_url(settings.redis_url, decode_responses=True)
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.upstream_timeout, connect=10.0),
            limits=httpx.Limits(max_connections=settings.max_upstream_connections, max_keepalive_connections=200),
            transport=transport,
        )
        budget = BudgetTracker(db)
        recorder = UsageRecorder(db, budget, settings.usage_flush_interval)
        cleaner = cleanup.Cleaner(db)
        app.state.settings, app.state.db, app.state.client = settings, db, client
        app.state.secrets = secrets.Secrets(db, settings)
        app.state.keys, app.state.limiter = KeyStore(db), RateLimiter(redis)
        app.state.budget, app.state.recorder = budget, recorder
        recorder.start()
        cleaner.start()
        yield
        await cleaner.stop()
        await recorder.stop()
        await client.aclose()
        if redis is not None:
            await redis.aclose()
        await db.close()

    app = FastAPI(title="WebCoding Gateway", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        CORSMiddleware, allow_origins=["https://webcoding.live"],
        allow_methods=["GET", "POST"],
        allow_headers=["content-type", "x-api-key", "authorization", "anthropic-version", "anthropic-beta"],
        expose_headers=["request-id", "retry-after"],
    )
    app.add_exception_handler(GatewayError, gateway_error_handler)
    app.include_router(proxy.router)
    app.include_router(admin.router)
    # тот же admin-API для панели внутри кабинета: /portal/admin/* с guard портала
    app.include_router(admin.router, prefix="/portal", dependencies=[Depends(portal.guard)])
    app.include_router(ui.router)
    app.state.sandbox = False
    app.include_router(portal.router)
    app.include_router(billing.router)
    app.include_router(legal.router)
    app.mount("/assets", StaticFiles(directory=portal.ROOT / "assets"))

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    @app.get("/metrics")
    async def metrics(request: Request):
        await admin_auth(request)
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app
