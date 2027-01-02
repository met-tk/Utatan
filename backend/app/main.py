"""FastAPI application entrypoint for Utatan with Host/Origin/Session-Token security."""

from __future__ import annotations

import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.ai.process_guard import terminate_all_managed_processes
from app.ai.schemas import INTERNAL_MCP_TOKEN, MCP_SESSION_TOKEN, get_server_port
from app.ai.session_manager import ai_session_manager
from app.api.ai_routes import ai_router
from app.api.routes import load_saved_preferences_dict, router
from app.audio.compute_config import apply_preferences_compute_config
from app.audio.embedded_singer import embedded_singer
from app.core.runtime_paths import ensure_owned_user_data_dir, get_frontend_dist, get_version, is_frozen
from app.core.security import SESSION_TOKEN
from app.i18n import normalize_lang, set_runtime_lang, t
from app.i18n.middleware import I18nMiddleware

FRONTEND_DIST = get_frontend_dist()
IS_DEV_MODE = os.environ.get("UTATAN_DEV", "").strip() in ("1", "true", "yes")


def _is_allowed_origin(origin: str) -> bool:
    try:
        parsed = urlparse(origin)
        port = parsed.port
    except Exception:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    if parsed.hostname not in ("127.0.0.1", "localhost"):
        return False
    if not IS_DEV_MODE and port == 5173:
        return False
    return True


def _write_bridge_discovery_safe() -> None:
    try:
        from app.ai.mcp_stdio_bridge import write_bridge_discovery_file

        if ai_session_manager.is_external_mcp_enabled():
            write_bridge_discovery_file(port=get_server_port(), token=MCP_SESSION_TOKEN)
    except Exception:
        pass


def _remove_bridge_discovery_safe() -> None:
    try:
        from app.ai.mcp_stdio_bridge import remove_bridge_discovery_file

        remove_bridge_discovery_file(only_if_pid=os.getpid())
    except Exception:
        pass


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    if is_frozen():
        ensure_owned_user_data_dir()
    saved_prefs = load_saved_preferences_dict()
    saved_lang = normalize_lang(saved_prefs.get("uiLanguage"))
    if saved_lang is not None:
        set_runtime_lang(saved_lang)
    apply_preferences_compute_config(saved_prefs)
    if os.environ.get("UTATAN_SKIP_SINGER_WARMUP", "").strip() != "1":
        embedded_singer.warmup_async()
    _write_bridge_discovery_safe()
    try:
        yield
    finally:
        try:
            await ai_session_manager.shutdown()
        except Exception:
            pass
        terminate_all_managed_processes()
        _remove_bridge_discovery_safe()


def create_app() -> FastAPI:
    app = FastAPI(title="Utatan Workbench API", version=get_version(), lifespan=_lifespan)

    # Defend against DNS Rebinding attacks targeting 127.0.0.1
    allowed_hosts = ["127.0.0.1", "localhost"]
    if not is_frozen():
        allowed_hosts.append("testserver")
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=allowed_hosts,
    )

    if IS_DEV_MODE:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "DELETE"],
            allow_headers=["Content-Type", "X-Utatan-Token", "X-Utatan-Lang", "Authorization"],
            expose_headers=["X-Utatan-Lead-In-Sec", "X-Utatan-Filename"],
        )

    @app.middleware("http")
    async def session_security_middleware(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/") and path != "/api/health" and request.method != "OPTIONS":
            # Reject cross-origin requests from untrusted origins (blocks simple-CORS multipart DoS)
            origin = request.headers.get("origin")
            if origin and not _is_allowed_origin(origin):
                return JSONResponse(status_code=403, content={"detail": t("common.auth.forbidden_origin")})

            sec_fetch_site = request.headers.get("sec-fetch-site", "").lower()
            if sec_fetch_site and sec_fetch_site not in ("same-origin", "same-site", "none"):
                return JSONResponse(status_code=403, content={"detail": t("common.auth.cross_site_blocked")})

            if path == "/api/ai/mcp":
                auth = request.headers.get("authorization", "")
                bearer = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
                is_internal = bool(bearer) and secrets.compare_digest(bearer, INTERNAL_MCP_TOKEN)
                is_external = bool(bearer) and secrets.compare_digest(bearer, MCP_SESSION_TOKEN)
                if not (is_internal or is_external):
                    return JSONResponse(
                        status_code=401,
                        content={"detail": t("common.auth.invalid_mcp_token")},
                        headers={"WWW-Authenticate": "Bearer"},
                    )
            elif path != "/api/ai/ws":
                provided = request.headers.get("x-utatan-token", "")
                if not provided or not secrets.compare_digest(provided, SESSION_TOKEN):
                    return JSONResponse(status_code=403, content={"detail": t("common.auth.invalid_session_token")})

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    # Mount outermost so HTTP security responses, routes, exception handlers, and WebSockets share lang_context
    app.add_middleware(I18nMiddleware)

    app.include_router(router)
    app.include_router(ai_router)

    if FRONTEND_DIST.exists() and (FRONTEND_DIST / "index.html").exists():
        # Serve index.html dynamically with per-session token injected (non-cacheable)
        @app.get("/", include_in_schema=False)
        def serve_index() -> HTMLResponse:
            html = (FRONTEND_DIST / "index.html").read_text(encoding="utf-8")
            html = html.replace("__UTATAN_SESSION_TOKEN__", SESSION_TOKEN)
            return HTMLResponse(
                content=html,
                headers={"Cache-Control": "no-store, max-age=0"},
            )

        assets_dir = FRONTEND_DIST / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        favicon_file = FRONTEND_DIST / "favicon.svg"
        if favicon_file.is_file():
            @app.get("/favicon.svg", include_in_schema=False)
            def serve_favicon() -> FileResponse:
                return FileResponse(path=str(favicon_file), media_type="image/svg+xml")

    return app


app = create_app()
