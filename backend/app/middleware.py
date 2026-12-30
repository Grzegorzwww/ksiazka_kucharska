"""Middleware ASGI: nagłówki bezpieczeństwa i limit rozmiaru treści żądania."""

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "img-src 'self' data: blob:; "
    "style-src 'self'; "
    "script-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)
DOCS_PREFIX = "/api/docs"


# Pliki pod /v/<wersja>/ nigdy się nie zmieniają (nowa treść = nowa wersja w adresie).
IMMUTABLE_ASSETS = "public, max-age=31536000, immutable"
# HTML i stare adresy bez wersji: przeglądarka i proxy muszą je zawsze rewalidować.
REVALIDATE = "private, no-cache"


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp, production: bool, assets_prefix: str | None = None) -> None:
        self.app = app
        self.production = production
        self.assets_prefix = assets_prefix

    def _cache_control(self, path: str, status: int) -> str | None:
        if path.startswith("/api/"):
            return "no-store"
        if path.startswith("/media/"):
            return None  # ustawia router zdjęć
        if path.startswith("/v/"):
            if status not in (200, 304) or not self.assets_prefix or not path.startswith(self.assets_prefix):
                return "no-store"  # nieznana wersja: nie zapisuj 404 w cache
            # Poza produkcją pliki mogą się zmieniać bez restartu serwera.
            return IMMUTABLE_ASSETS if self.production else REVALIDATE
        return REVALIDATE

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "same-origin"
                headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
                # Swagger UI (tylko w trybie deweloperskim) ładuje skrypty z CDN.
                if not path.startswith(DOCS_PREFIX):
                    headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
                cache_control = self._cache_control(path, message["status"])
                if cache_control:
                    headers["Cache-Control"] = cache_control
                if self.production:
                    headers["Strict-Transport-Security"] = "max-age=31536000"
            await send(message)

        await self.app(scope, receive, send_with_headers)


class BodySizeLimitMiddleware:
    """Odrzuca żądania większe niż limit zdjęcia + zapas na nagłówki multipart.

    Sprawdza Content-Length od razu, a przy transferze chunked liczy bajty w locie.
    """

    MULTIPART_OVERHEAD = 256 * 1024
    MESSAGE = "Przesłane dane są za duże."

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = get_settings().max_upload_bytes + self.MULTIPART_OVERHEAD
        content_length = Headers(scope=scope).get("content-length")
        if content_length is not None and content_length.isdigit() and int(content_length) > limit:
            response = JSONResponse({"detail": self.MESSAGE}, status_code=413)
            await response(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise HTTPException(status_code=413, detail=self.MESSAGE)
            return message

        await self.app(scope, limited_receive, send)
