"""Pure ASGI middleware for propagating per-request UI language across HTTP and WebSocket scopes."""

from __future__ import annotations

from typing import Optional
from urllib.parse import parse_qs

from starlette.types import ASGIApp, Receive, Scope, Send

from app.i18n.registry import lang_context, normalize_lang, parse_accept_language


def resolve_lang_from_scope(scope: Scope) -> Optional[str]:
    """Resolve UI language in priority order: x-utatan-lang -> ?lang= -> accept-language -> None."""
    accept_language: Optional[str] = None
    for raw_name, raw_value in scope.get("headers") or ():
        name = raw_name.lower()
        if name == b"x-utatan-lang":
            norm = normalize_lang(raw_value.decode("latin-1", errors="ignore"))
            if norm is not None:
                return norm
        elif name == b"accept-language" and accept_language is None:
            accept_language = raw_value.decode("latin-1", errors="ignore")

    raw_qs = scope.get("query_string") or b""
    if raw_qs:
        qs_text = raw_qs.decode("utf-8", errors="ignore") if isinstance(raw_qs, (bytes, bytearray)) else str(raw_qs)
        parsed_qs = parse_qs(qs_text, keep_blank_values=False)
        for raw_lang in parsed_qs.get("lang", ()):
            norm = normalize_lang(raw_lang)
            if norm is not None:
                return norm

    if accept_language:
        return parse_accept_language(accept_language)

    return None


class I18nMiddleware:
    """Pure ASGI middleware supporting HTTP streaming and WebSocket without BaseHTTPMiddleware overhead."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        resolved = resolve_lang_from_scope(scope)
        with lang_context(resolved):
            await self.app(scope, receive, send)
