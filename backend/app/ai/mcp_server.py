"""Standard JSON-RPC 2.0 Streamable HTTP MCP server for Utatan local AI & external agents."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import threading
import time
import uuid
from typing import Any, Literal, Optional
from urllib.parse import urlparse

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from app.ai.schemas import (
    INTERNAL_MCP_TOKEN,
    MCP_SESSION_TOKEN,
    ToolExecutionContext,
    TransactionSource,
)
from app.ai.tools import TOOL_REGISTRY, execute_tool, get_mcp_tools_schema
from app.ai.workspace_store import live_workspace
from app.core.runtime_paths import get_version
from app.i18n import lang_context, t

logger = logging.getLogger("utatan.ai.mcp")

SUPPORTED_PROTOCOL_VERSIONS: tuple[str, ...] = ("2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION: str = "2025-03-26"
MAX_MCP_REQUEST_BYTES: int = 2 * 1024 * 1024  # 2 MiB ceiling
MAX_MCP_SESSIONS: int = 64

_INTERNAL_SOURCES: frozenset[str] = frozenset({"api", "antigravity", "codex", "acp"})

_SESSIONS_LOCK = threading.Lock()
_ACTIVE_MCP_SESSIONS: dict[str, float] = {}

def _get_server_instructions() -> str:
    return t("ai_core.mcp.instructions")


def _get_readonly_resources() -> list[dict[str, str]]:
    return [
        {
            "uri": "utatan://project/summary",
            "name": t("ai_core.mcp.res.summary.name"),
            "description": t("ai_core.mcp.res.summary.desc"),
            "mimeType": "application/json",
        },
        {
            "uri": "utatan://project/tracks",
            "name": t("ai_core.mcp.res.tracks.name"),
            "description": t("ai_core.mcp.res.tracks.desc"),
            "mimeType": "application/json",
        },
        {
            "uri": "utatan://project/structure",
            "name": t("ai_core.mcp.res.structure.name"),
            "description": t("ai_core.mcp.res.structure.desc"),
            "mimeType": "application/json",
        },
        {
            "uri": "utatan://voicebanks/available",
            "name": t("ai_core.mcp.res.voicebanks.name"),
            "description": t("ai_core.mcp.res.voicebanks.desc"),
            "mimeType": "application/json",
        },
    ]


_RESOURCE_URI_TO_TOOL: dict[str, str] = {
    "utatan://project/summary": "get_project_summary",
    "utatan://project/tracks": "list_tracks",
    "utatan://project/structure": "get_structure",
    "utatan://voicebanks/available": "list_available_voicebanks",
}


def _reject_json_constant(val: str) -> Any:
    raise ValueError(t("ai_core.mcp.unsupported_json_constant", val=val))


def _is_loopback_origin(origin: str) -> bool:
    try:
        parsed = urlparse(origin.strip())
    except Exception:
        return False
    return parsed.scheme in ("http", "https") and parsed.hostname in ("127.0.0.1", "localhost")


def _extract_bearer_token(authorization_header: Optional[str]) -> str:
    if not authorization_header or not isinstance(authorization_header, str):
        return ""
    parts = authorization_header.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return ""
    return parts[1].strip()


def classify_mcp_bearer_token(
    authorization_header: Optional[str],
) -> Optional[Literal["internal", "external"]]:
    """Constant-time classification of Bearer token into 'internal', 'external', or None."""
    candidate = _extract_bearer_token(authorization_header)
    if not candidate:
        return None
    is_internal = secrets.compare_digest(candidate, INTERNAL_MCP_TOKEN)
    is_external = secrets.compare_digest(candidate, MCP_SESSION_TOKEN)
    if is_internal:
        return "internal"
    if is_external:
        return "external"
    return None


def verify_mcp_bearer_token(
    authorization_header: Optional[str],
    *,
    allow_internal: bool = True,
) -> bool:
    """Constant-time validation against INTERNAL_MCP_TOKEN and/or external MCP_SESSION_TOKEN."""
    kind = classify_mcp_bearer_token(authorization_header)
    if kind == "internal":
        return allow_internal
    return kind == "external"


def _authenticate_mcp_request(request: Request) -> tuple[TransactionSource, bool]:
    """Validate Origin + Bearer token and enforce strict internal vs external isolation.

    Returns (source, is_internal_trusted). External clients can never spoof internal sources,
    bypass external_mcp_enabled, or inject internal session/turn headers.
    """
    origin = request.headers.get("origin")
    if origin and not _is_loopback_origin(origin):
        raise HTTPException(status_code=403, detail=t("ai_core.mcp.origin_forbidden"))

    token_kind = classify_mcp_bearer_token(request.headers.get("authorization"))
    if token_kind is None:
        raise HTTPException(
            status_code=401,
            detail=t("ai_core.mcp.auth_failed"),
            headers={"WWW-Authenticate": "Bearer"},
        )

    if token_kind == "internal":
        raw_source = (request.headers.get("x-utatan-mcp-source") or "").strip().lower()
        if raw_source in _INTERNAL_SOURCES:
            return raw_source, True  # type: ignore[return-value]
        active_internal = live_workspace.get_active_turn_context()
        if active_internal is not None and active_internal[2] in _INTERNAL_SOURCES:
            return active_internal[2], True
        return "acp", True

    # External token: strictly enforce external_mcp_enabled and force source="external_mcp"
    if not live_workspace.is_external_mcp_enabled():
        raise HTTPException(status_code=403, detail=t("ai_core.mcp.external_disabled"))
    return "external_mcp", False


def require_mcp_auth(request: Request) -> TransactionSource:
    """Validate MCP Bearer token, loopback origin guard, and external bridge toggle."""
    source, _is_internal = _authenticate_mcp_request(request)
    return source


def _register_mcp_session() -> str:
    sid = f"mcp_{uuid.uuid4().hex[:16]}"
    now = time.time()
    with _SESSIONS_LOCK:
        _ACTIVE_MCP_SESSIONS[sid] = now
        if len(_ACTIVE_MCP_SESSIONS) > MAX_MCP_SESSIONS:
            oldest = min(_ACTIVE_MCP_SESSIONS.items(), key=lambda kv: kv[1])[0]
            _ACTIVE_MCP_SESSIONS.pop(oldest, None)
    return sid


def _jsonrpc_result(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


async def _dispatch_single_jsonrpc(
    msg: Any,
    *,
    source: TransactionSource = "external_mcp",
    session_id: str = "",
    turn_id: str = "",
    is_internal: bool = False,
) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    """Process one JSON-RPC 2.0 object. Returns (response_dict_or_None, new_mcp_session_id)."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return _jsonrpc_error(None, -32600, t("ai_core.mcp.invalid_jsonrpc")), None

    method = msg.get("method")
    req_id = msg.get("id")
    is_notification = "id" not in msg or req_id is None
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

    if not isinstance(method, str) or not method:
        if is_notification:
            return None, None
        return _jsonrpc_error(req_id, -32600, t("ai_core.mcp.missing_method")), None

    if method == "notifications/initialized" or method.startswith("notifications/"):
        return None, None

    if method == "ping":
        return _jsonrpc_result(req_id, {}), None

    if method == "initialize":
        req_ver = str(params.get("protocolVersion") or "").strip()
        negotiated = (
            req_ver if req_ver in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
        )
        new_sid = _register_mcp_session()
        result = {
            "protocolVersion": negotiated,
            "capabilities": {
                "tools": {"listChanged": False},
                "resources": {"subscribe": False, "listChanged": False},
            },
            "serverInfo": {
                "name": "utatan-mcp",
                "version": get_version(),
            },
            "instructions": _get_server_instructions(),
        }
        return _jsonrpc_result(req_id, result), new_sid

    if method == "tools/list":
        return _jsonrpc_result(req_id, {"tools": get_mcp_tools_schema()}), None

    if method == "tools/call":
        tool_name = params.get("name")
        raw_args = params.get("arguments")
        if not isinstance(tool_name, str) or not tool_name:
            return _jsonrpc_error(req_id, -32602, t("ai_core.mcp.missing_tool_name")), None
        if tool_name not in TOOL_REGISTRY:
            return _jsonrpc_error(req_id, -32602, t("ai_core.mcp.unknown_tool", tool_name=tool_name)), None
        if raw_args is not None and not isinstance(raw_args, dict):
            return _jsonrpc_error(req_id, -32602, t("ai_core.mcp.args_must_be_object")), None

        # Only trusted internal harness calls may bind to an active internal turn transaction.
        # External MCP calls are always isolated as source="external_mcp" with empty session/turn IDs.
        turn_lang: Optional[str] = None
        if is_internal and source != "external_mcp":
            eff_sid = session_id
            eff_tid = turn_id
            eff_src = source
            if not eff_sid or not eff_tid:
                active = live_workspace.get_active_turn_context(preferred_source=source)
                if active is None:
                    active = live_workspace.get_active_turn_context()
                if active is not None and active[2] in _INTERNAL_SOURCES:
                    eff_sid, eff_tid, eff_src = active
            if eff_sid and eff_tid:
                turn_lang = live_workspace.get_active_turn_lang(eff_sid, eff_tid)
        else:
            eff_sid = ""
            eff_tid = ""
            eff_src = "external_mcp"

        ctx = ToolExecutionContext(
            session_id=eff_sid,
            turn_id=eff_tid,
            source=eff_src,
        )
        if turn_lang:
            with lang_context(turn_lang):
                outcome = await execute_tool(tool_name, raw_args or {}, ctx)
        else:
            outcome = await execute_tool(tool_name, raw_args or {}, ctx)
        text_payload = json.dumps(outcome, ensure_ascii=False)
        call_result = {
            "content": [{"type": "text", "text": text_payload}],
            "isError": not bool(outcome.get("ok")),
        }
        return _jsonrpc_result(req_id, call_result), None

    if method == "resources/list":
        return _jsonrpc_result(req_id, {"resources": _get_readonly_resources()}), None

    if method == "resources/read":
        uri = params.get("uri")
        if not isinstance(uri, str) or uri not in _RESOURCE_URI_TO_TOOL:
            return (
                _jsonrpc_error(
                    req_id,
                    -32602,
                    t("ai_core.mcp.unauthorized_resource"),
                ),
                None,
            )
        target_tool = _RESOURCE_URI_TO_TOOL[uri]
        ctx = ToolExecutionContext(
            session_id=session_id,
            turn_id=turn_id,
            source=source,
            readonly=True,
        )
        outcome = await execute_tool(target_tool, {}, ctx)
        text_payload = json.dumps(outcome, ensure_ascii=False)
        return (
            _jsonrpc_result(
                req_id,
                {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": "application/json",
                            "text": text_payload,
                        }
                    ]
                },
            ),
            None,
        )

    if is_notification:
        return None, None
    return _jsonrpc_error(req_id, -32601, t("ai_core.mcp.unsupported_method", method=method)), None


async def handle_mcp_jsonrpc_message(
    payload: Any,
    *,
    source: TransactionSource = "external_mcp",
    session_id: str = "",
    turn_id: str = "",
    is_internal: bool = False,
) -> tuple[Optional[dict[str, Any] | list[dict[str, Any]]], Optional[str]]:
    """Handle either a single JSON-RPC 2.0 request or a JSON-RPC batch array."""
    if isinstance(payload, list):
        if not payload:
            return _jsonrpc_error(None, -32600, t("ai_core.mcp.empty_batch")), None
        responses: list[dict[str, Any]] = []
        created_sid: Optional[str] = None
        for item in payload[:64]:
            resp, new_sid = await _dispatch_single_jsonrpc(
                item,
                source=source,
                session_id=session_id,
                turn_id=turn_id,
                is_internal=is_internal,
            )
            if new_sid:
                created_sid = new_sid
            if resp is not None:
                responses.append(resp)
        return (responses if responses else None), created_sid

    return await _dispatch_single_jsonrpc(
        payload,
        source=source,
        session_id=session_id,
        turn_id=turn_id,
        is_internal=is_internal,
    )


async def handle_mcp_http_post(request: Request) -> Response:
    """FastAPI handler for Streamable HTTP POST /api/ai/mcp."""
    source, is_internal = _authenticate_mcp_request(request)

    buf = bytearray()
    async for chunk in request.stream():
        if not chunk:
            continue
        buf.extend(chunk)
        if len(buf) > MAX_MCP_REQUEST_BYTES:
            raise HTTPException(status_code=413, detail=t("ai_core.mcp.body_too_large"))

    try:
        parsed = json.loads(buf.decode("utf-8"), parse_constant=_reject_json_constant)
    except Exception:
        return JSONResponse(
            status_code=400,
            content=_jsonrpc_error(None, -32700, t("ai_core.mcp.json_parse_failed")),
        )

    # Ignore X-Utatan-Session-Id / X-Utatan-Turn-Id completely for external MCP tokens
    hdr_session_id = (request.headers.get("x-utatan-session-id") or "").strip() if is_internal else ""
    hdr_turn_id = (request.headers.get("x-utatan-turn-id") or "").strip() if is_internal else ""

    resp_obj, new_mcp_sid = await handle_mcp_jsonrpc_message(
        parsed,
        source=source,
        session_id=hdr_session_id,
        turn_id=hdr_turn_id,
        is_internal=is_internal,
    )

    headers: dict[str, str] = {"Cache-Control": "no-store"}
    if new_mcp_sid:
        headers["Mcp-Session-Id"] = new_mcp_sid
    elif request.headers.get("mcp-session-id"):
        headers["Mcp-Session-Id"] = request.headers["mcp-session-id"].strip()

    if resp_obj is None:
        return Response(status_code=202, headers=headers)

    return JSONResponse(status_code=200, content=resp_obj, headers=headers)


async def handle_mcp_http_get(request: Request) -> Response:
    """Optional Streamable HTTP GET /api/ai/mcp SSE keepalive stream."""
    require_mcp_auth(request)

    async def _sse_stream():
        yield ": utatan-mcp-ready\n\n"
        try:
            while True:
                if await request.is_disconnected():
                    break
                await asyncio.sleep(15.0)
                if await request.is_disconnected():
                    break
                yield ": keepalive\n\n"
        except asyncio.CancelledError:
            return

    return StreamingResponse(
        _sse_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def handle_mcp_http_delete(request: Request) -> Response:
    """Optional Streamable HTTP DELETE /api/ai/mcp to terminate an MCP session."""
    require_mcp_auth(request)
    mcp_sid = (request.headers.get("mcp-session-id") or "").strip()
    if mcp_sid:
        with _SESSIONS_LOCK:
            _ACTIVE_MCP_SESSIONS.pop(mcp_sid, None)
    return Response(status_code=204)
