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

logger = logging.getLogger("utatan.ai.mcp")

SUPPORTED_PROTOCOL_VERSIONS: tuple[str, ...] = ("2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION: str = "2025-03-26"
MAX_MCP_REQUEST_BYTES: int = 2 * 1024 * 1024  # 2 MiB ceiling
MAX_MCP_SESSIONS: int = 64

_INTERNAL_SOURCES: frozenset[str] = frozenset({"api", "antigravity", "codex", "acp"})

_SESSIONS_LOCK = threading.Lock()
_ACTIVE_MCP_SESSIONS: dict[str, float] = {}

_SERVER_INSTRUCTIONS = (
    "Utatan 虚拟歌姬多引擎填词与 AI 调音工作台 MCP 服务。"
    "填词前可先调用 get_project_summary、get_structure 与 analyze_lyrics_mora 核对拍数，"
    "再使用 fill_slot_lyrics 或 batch_fill_lyrics 对齐；调音优先使用 apply_vocal_gesture、"
    "set_pitch_control_points、edit_expression_curve 与 set_phoneme_timing。"
    "严禁绕过接口直接写盘，保存请调用 request_user_save。"
)

_READONLY_RESOURCES: tuple[dict[str, str], ...] = (
    {
        "uri": "utatan://project/summary",
        "name": "当前工程摘要",
        "description": "当前 Utatan 工程概览、BPM、拍号、规则与音轨摘要（只读）",
        "mimeType": "application/json",
    },
    {
        "uri": "utatan://project/tracks",
        "name": "工程音轨列表",
        "description": "当前工程全部音轨的声库绑定、混音状态与音符统计（只读）",
        "mimeType": "application/json",
    },
    {
        "uri": "utatan://project/structure",
        "name": "曲式段落与乐句槽位",
        "description": "当前激活音轨的曲式段落与乐句槽位结构（只读）",
        "mimeType": "application/json",
    },
    {
        "uri": "utatan://voicebanks/available",
        "name": "本机可用歌姬声库",
        "description": "本机内置 VOICEVOX 与已安装 DiffSinger 声库及算力信息（只读）",
        "mimeType": "application/json",
    },
)
_RESOURCE_URI_TO_TOOL: dict[str, str] = {
    "utatan://project/summary": "get_project_summary",
    "utatan://project/tracks": "list_tracks",
    "utatan://project/structure": "get_structure",
    "utatan://voicebanks/available": "list_available_voicebanks",
}


def _reject_json_constant(val: str) -> Any:
    raise ValueError(f"不支持的 JSON 数值常量: {val}")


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
        raise HTTPException(status_code=403, detail="禁止来自非本机 Origin 的 MCP 请求")

    token_kind = classify_mcp_bearer_token(request.headers.get("authorization"))
    if token_kind is None:
        raise HTTPException(
            status_code=401,
            detail="MCP 鉴权失败：缺少或无效的 Bearer Token",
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
        raise HTTPException(status_code=403, detail="外部 MCP 桥接当前已关闭")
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
        return _jsonrpc_error(None, -32600, "无效的 JSON-RPC 2.0 请求对象"), None

    method = msg.get("method")
    req_id = msg.get("id")
    is_notification = "id" not in msg or req_id is None
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

    if not isinstance(method, str) or not method:
        if is_notification:
            return None, None
        return _jsonrpc_error(req_id, -32600, "缺少合法的 method 字段"), None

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
            "instructions": _SERVER_INSTRUCTIONS,
        }
        return _jsonrpc_result(req_id, result), new_sid

    if method == "tools/list":
        return _jsonrpc_result(req_id, {"tools": get_mcp_tools_schema()}), None

    if method == "tools/call":
        tool_name = params.get("name")
        raw_args = params.get("arguments")
        if not isinstance(tool_name, str) or not tool_name:
            return _jsonrpc_error(req_id, -32602, "tools/call 缺少工具名称 name"), None
        if tool_name not in TOOL_REGISTRY:
            return _jsonrpc_error(req_id, -32602, f"未知工具: {tool_name}"), None
        if raw_args is not None and not isinstance(raw_args, dict):
            return _jsonrpc_error(req_id, -32602, "tools/call 的 arguments 必须是 JSON 对象"), None

        # Only trusted internal harness calls may bind to an active internal turn transaction.
        # External MCP calls are always isolated as source="external_mcp" with empty session/turn IDs.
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
        else:
            eff_sid = ""
            eff_tid = ""
            eff_src = "external_mcp"

        ctx = ToolExecutionContext(
            session_id=eff_sid,
            turn_id=eff_tid,
            source=eff_src,
        )
        outcome = await execute_tool(tool_name, raw_args or {}, ctx)
        text_payload = json.dumps(outcome, ensure_ascii=False)
        call_result = {
            "content": [{"type": "text", "text": text_payload}],
            "isError": not bool(outcome.get("ok")),
        }
        return _jsonrpc_result(req_id, call_result), None

    if method == "resources/list":
        return _jsonrpc_result(req_id, {"resources": list(_READONLY_RESOURCES)}), None

    if method == "resources/read":
        uri = params.get("uri")
        if not isinstance(uri, str) or uri not in _RESOURCE_URI_TO_TOOL:
            return (
                _jsonrpc_error(
                    req_id,
                    -32602,
                    "拒绝访问未授权或不存在的资源 URI（仅允许 utatan:// 只读工程资源）",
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
    return _jsonrpc_error(req_id, -32601, f"不支持的 MCP 方法: {method}"), None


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
            return _jsonrpc_error(None, -32600, "JSON-RPC 批处理数组不能为空"), None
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
            raise HTTPException(status_code=413, detail="MCP 请求体超过 2 MiB 上限")

    try:
        parsed = json.loads(buf.decode("utf-8"), parse_constant=_reject_json_constant)
    except Exception:
        return JSONResponse(
            status_code=400,
            content=_jsonrpc_error(None, -32700, "MCP 请求 JSON 解析失败"),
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
