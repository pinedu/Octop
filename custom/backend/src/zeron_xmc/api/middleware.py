"""Post-auth ASGI middleware injecting the ``X-Platform: ZERON-XMC`` header.

Implemented as raw ASGI middleware (rather than ``BaseHTTPMiddleware``) so
WebSockets, SSE streams, and ``jwt_auth`` sliding-token renewal pass through
untouched with zero body buffering.
"""

from __future__ import annotations

from fastapi import FastAPI
from starlette.middleware import Middleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

PLATFORM_HEADER = "X-Platform"
PLATFORM_VALUE = "ZERON-XMC"
_HEADER_NAME_BYTES = b"x-platform"
_HEADER_VALUE_BYTES = PLATFORM_VALUE.encode("ascii")


class PlatformHeaderMiddleware:
    """Append ``X-Platform: ZERON-XMC`` to HTTP responses when absent."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def _send_with_platform(message: Message) -> None:
            if message["type"] == "http.response.start":
                raw_headers = list(message.get("headers", []))
                has_header = any(name.lower() == _HEADER_NAME_BYTES for name, _ in raw_headers)
                if not has_header:
                    raw_headers.append((_HEADER_NAME_BYTES, _HEADER_VALUE_BYTES))
                    message = {**message, "headers": raw_headers}
            await send(message)

        await self.app(scope, receive, _send_with_platform)


def install_platform_header_middleware(app: FastAPI) -> None:
    """Attach :class:`PlatformHeaderMiddleware` post-auth (inside ``jwt_auth``)."""
    if app.middleware_stack is not None:
        raise RuntimeError(
            "install_platform_header_middleware must run before middleware_stack builds"
        )
    app.user_middleware.append(Middleware(PlatformHeaderMiddleware))
