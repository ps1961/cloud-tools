from fastapi import Request
from fastapi.responses import JSONResponse


class GatewayError(Exception):
    """Ошибка в формате Anthropic API, чтобы SDK клиентов понимали её."""

    def __init__(self, status: int, etype: str, message: str, headers: dict | None = None):
        self.status, self.etype, self.message = status, etype, message
        self.headers = headers or {}


async def gateway_error_handler(request: Request, exc: GatewayError):
    return JSONResponse(
        {"type": "error", "error": {"type": exc.etype, "message": exc.message}},
        status_code=exc.status,
        headers=exc.headers,
    )
