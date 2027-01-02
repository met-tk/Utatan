"""FastAPI router for Utatan AI Gateway: Chat Sessions, SSE, WebSocket sync, Transactions, and MCP."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
from typing import Any, Literal, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.ai.schemas import DriverId, INTERNAL_MCP_TOKEN, MCP_SESSION_TOKEN, RevertMode, get_mcp_http_url
from app.ai.session_manager import SessionBusyError, ai_session_manager
from app.ai.workspace_store import ALLOWED_UI_COMMANDS, CheckpointRequiredError, live_workspace
from app.core.security import SESSION_TOKEN
from app.i18n import t as _t

logger = logging.getLogger("utatan.ai.routes")

ai_router = APIRouter(prefix="/api/ai", tags=["ai"])

_IS_DEV_MODE = os.environ.get("UTATAN_DEV", "").strip() in ("1", "true", "yes")


def _is_allowed_ws_origin(origin: Optional[str]) -> bool:
    if not origin:
        return True
    try:
        parsed = urlparse(origin)
        port = parsed.port
    except Exception:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    if parsed.hostname not in ("127.0.0.1", "localhost"):
        return False
    if not _IS_DEV_MODE and port == 5173:
        return False
    return True


def _verify_mcp_bearer(request: Request) -> bool:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return False
    provided = auth[7:].strip()
    if not provided:
        return False
    is_internal = secrets.compare_digest(provided, INTERNAL_MCP_TOKEN)
    is_external = secrets.compare_digest(provided, MCP_SESSION_TOKEN)
    return is_internal or is_external


# ----------------------------------------------------------------------
# Request schemas
# ----------------------------------------------------------------------


class CreateSessionRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=120)
    driver: Optional[DriverId] = None


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=32000)
    driver: Optional[DriverId] = None
    include_selection_context: bool = True
    context_note: Optional[str] = Field(default=None, max_length=400)


class ApprovalDecisionRequest(BaseModel):
    approved: bool


class RevertTransactionRequest(BaseModel):
    mode: RevertMode = "checkpoint"


# ----------------------------------------------------------------------
# Status, Config, MCP Snippets
# ----------------------------------------------------------------------


@ai_router.get("/status")
def get_ai_status(refresh: bool = False) -> dict[str, Any]:
    return ai_session_manager.get_status(force_refresh_harnesses=refresh)


@ai_router.get("/config")
def get_ai_config() -> dict[str, Any]:
    return ai_session_manager.get_public_config()


@ai_router.post("/config")
@ai_router.put("/config")
async def update_ai_config(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=422, detail=_t("ai_core.route.invalid_config_json")) from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail=_t("ai_core.route.config_must_be_object"))
    try:
        return ai_session_manager.update_config(body)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@ai_router.get("/models")
async def list_ai_models(
    driver: Optional[DriverId] = None,
    refresh: bool = False,
) -> dict[str, Any]:
    try:
        return await ai_session_manager.list_models(driver=driver, force_refresh=refresh)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@ai_router.get("/mcp/snippet")
def get_mcp_snippets() -> dict[str, Any]:
    return ai_session_manager.build_mcp_snippets()


# ----------------------------------------------------------------------
# Chat Sessions, Turns, Cancellation, Approvals
# ----------------------------------------------------------------------


@ai_router.get("/sessions")
def list_ai_sessions() -> dict[str, Any]:
    return {"sessions": ai_session_manager.list_sessions()}


@ai_router.post("/sessions")
def create_ai_session(req: Optional[CreateSessionRequest] = None) -> dict[str, Any]:
    payload = req or CreateSessionRequest()
    return ai_session_manager.create_session(title=payload.title, driver=payload.driver)


@ai_router.get("/sessions/{session_id}")
def get_ai_session(session_id: str) -> dict[str, Any]:
    detail = ai_session_manager.get_session(session_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=_t("ai_core.route.session_not_found"))
    return detail


@ai_router.delete("/sessions/{session_id}")
async def delete_ai_session(session_id: str) -> dict[str, bool]:
    deleted = await ai_session_manager.delete_session(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=_t("ai_core.route.session_not_found"))
    return {"deleted": True}


@ai_router.post("/sessions/{session_id}/messages")
async def send_ai_message(session_id: str, req: SendMessageRequest) -> dict[str, Any]:
    try:
        return await ai_session_manager.send_message(
            session_id=session_id,
            content=req.content,
            driver=req.driver,
            include_selection_context=req.include_selection_context,
            context_note=req.context_note,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SessionBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@ai_router.post("/sessions/{session_id}/cancel")
async def cancel_ai_turn(session_id: str) -> dict[str, bool]:
    cancelled = await ai_session_manager.cancel_turn(session_id)
    return {"cancelled": cancelled}


@ai_router.post("/sessions/{session_id}/approvals/{approval_id}")
def resolve_ai_approval(
    session_id: str,
    approval_id: str,
    req: ApprovalDecisionRequest,
) -> dict[str, Any]:
    try:
        return ai_session_manager.resolve_approval(session_id, approval_id, req.approved)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ----------------------------------------------------------------------
# SSE Streaming Event Feed
# ----------------------------------------------------------------------


@ai_router.get("/events")
async def stream_ai_events(request: Request, session_id: Optional[str] = None) -> StreamingResponse:
    sub_id, queue = ai_session_manager.register_event_stream(session_id=session_id)

    async def _generator():
        try:
            yield ": connected\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                    ev_type = str(event.get("type") or "message")
                    data_str = json.dumps(event, ensure_ascii=False)
                    yield f"event: {ev_type}\ndata: {data_str}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            ai_session_manager.unregister_event_stream(sub_id)

    return StreamingResponse(
        _generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ----------------------------------------------------------------------
# Transactions & Revert / Redo & UI Command Relay
# ----------------------------------------------------------------------


@ai_router.get("/transactions")
def list_ai_transactions(limit: int = 50, include_reverted: bool = True) -> dict[str, Any]:
    return {
        "transactions": live_workspace.list_transactions(
            limit=limit,
            include_reverted=include_reverted,
        )
    }


@ai_router.post("/transactions/{tx_id}/revert")
def revert_ai_transaction(
    tx_id: str,
    req: Optional[RevertTransactionRequest] = None,
) -> dict[str, Any]:
    mode: RevertMode = req.mode if req is not None else "checkpoint"
    try:
        res = live_workspace.revert_transaction(tx_id, mode=mode)
        return {
            **res,
            "reverted": True,
            "transactions": live_workspace.list_transactions(),
        }
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except CheckpointRequiredError as exc:
        return {
            "ok": False,
            "reverted": False,
            "tx_id": tx_id,
            "requires_checkpoint": True,
            "error": str(exc),
            "transactions": live_workspace.list_transactions(),
        }
    except ValueError as exc:
        msg = str(exc)
        if mode == "single" and "checkpoint" in msg.lower():
            return {
                "ok": False,
                "reverted": False,
                "tx_id": tx_id,
                "requires_checkpoint": True,
                "error": msg,
                "transactions": live_workspace.list_transactions(),
            }
        raise HTTPException(status_code=400, detail=msg) from exc


@ai_router.post("/transactions/{tx_id}/redo")
def redo_ai_transaction(tx_id: str) -> dict[str, Any]:
    try:
        res = live_workspace.redo_transaction(tx_id)
        return {
            **res,
            "restored": True,
            "transactions": live_workspace.list_transactions(),
        }
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@ai_router.post("/ui-command")
async def dispatch_ui_command(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=422, detail=_t("ai_core.route.invalid_ui_cmd_json")) from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail=_t("ai_core.route.ui_cmd_must_be_object"))

    command = str(body.get("command") or "").strip()
    if command not in ALLOWED_UI_COMMANDS:
        raise HTTPException(status_code=400, detail=_t("ai_core.route.unsupported_ui_cmd", command=command))

    if isinstance(body.get("payload"), dict):
        payload = dict(body["payload"])
    else:
        payload = {k: v for k, v in body.items() if k != "command"}

    try:
        res = live_workspace.broadcast_ui_command(command, payload)
        return {"ok": True, "dispatched": True, **res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ----------------------------------------------------------------------
# Bidirectional WebSocket Sync with Main Workbench
# ----------------------------------------------------------------------


@ai_router.websocket("/ws")
async def ai_workspace_ws(websocket: WebSocket) -> None:
    origin = websocket.headers.get("origin")
    if not _is_allowed_ws_origin(origin):
        await websocket.close(code=1008, reason="Forbidden origin")
        return

    token = websocket.query_params.get("token", "") or websocket.headers.get("x-utatan-token", "")
    if not token or not secrets.compare_digest(token, SESSION_TOKEN):
        await websocket.close(code=1008, reason="Invalid session token")
        return

    role = websocket.query_params.get("role", "main") or "main"
    await websocket.accept()
    client_id, outbound_q = live_workspace.register_ws(role=role)
    ai_session_manager.publish_event("workspace_status", payload={"ws_connected": True})

    async def _sender() -> None:
        while True:
            msg = await outbound_q.get()
            await websocket.send_json(msg)

    sender_task = asyncio.create_task(_sender())
    try:
        while True:
            raw_msg = await websocket.receive_json()
            if not isinstance(raw_msg, dict):
                continue
            mtype = str(raw_msg.get("type") or "")
            if mtype == "ping":
                await websocket.send_json({"type": "pong"})
            elif mtype == "sync_state":
                try:
                    ack = live_workspace.sync_from_frontend(
                        project=raw_msg.get("project"),
                        selection=raw_msg.get("selection"),
                        theme=raw_msg.get("theme"),
                        load_epoch=int(raw_msg.get("load_epoch") or 0),
                        revision=int(raw_msg.get("revision") or 0),
                        force=bool(raw_msg.get("force", False)),
                    )
                    await websocket.send_json({"type": "state_ack", **ack})
                    ai_session_manager.publish_event(
                        "workspace_status",
                        payload={
                            "ws_connected": True,
                            "project_id": ack.get("project_id"),
                            "revision": ack.get("revision"),
                        },
                    )
                except Exception as exc:
                    await websocket.send_json({"type": "state_ack", "accepted": False, "error": str(exc)})
            elif mtype == "selection_update":
                if isinstance(raw_msg.get("selection"), dict):
                    try:
                        live_workspace.update_selection(raw_msg["selection"])
                    except Exception:
                        pass
            elif mtype == "theme_update":
                if isinstance(raw_msg.get("theme"), dict):
                    try:
                        live_workspace.update_theme(raw_msg["theme"])
                        ai_session_manager.publish_event("workspace_status", payload={"theme_updated": True})
                    except Exception:
                        pass
            elif mtype == "command_ack":
                continue
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("AI WebSocket closed with error (%s): %s", client_id, exc)
    finally:
        sender_task.cancel()
        try:
            await sender_task
        except (asyncio.CancelledError, Exception):
            pass
        live_workspace.unregister_ws(client_id)
        ai_session_manager.publish_event(
            "workspace_status",
            payload={"ws_connected": live_workspace.has_main_ws()},
        )


# ----------------------------------------------------------------------
# Local Streamable HTTP MCP Endpoint (/api/ai/mcp)
# ----------------------------------------------------------------------


@ai_router.post("/mcp")
async def mcp_streamable_http_post(request: Request) -> Response:
    if not _verify_mcp_bearer(request):
        return JSONResponse(
            status_code=401,
            content={"detail": _t("ai_core.route.mcp_invalid_bearer")},
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        from app.ai.mcp_server import handle_mcp_http_post
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=_t("ai_core.route.mcp_unavailable")) from exc
    return await handle_mcp_http_post(request)


@ai_router.get("/mcp")
async def mcp_streamable_http_get(request: Request) -> Response:
    if not _verify_mcp_bearer(request):
        return JSONResponse(
            status_code=401,
            content={"detail": _t("ai_core.route.mcp_invalid_bearer")},
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        from app.ai.mcp_server import handle_mcp_http_get
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=_t("ai_core.route.mcp_unavailable")) from exc
    return await handle_mcp_http_get(request)


@ai_router.delete("/mcp")
async def mcp_streamable_http_delete(request: Request) -> Response:
    if not _verify_mcp_bearer(request):
        return JSONResponse(
            status_code=401,
            content={"detail": _t("ai_core.route.mcp_invalid_bearer")},
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        from app.ai.mcp_server import handle_mcp_http_delete
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=_t("ai_core.route.mcp_unavailable")) from exc
    return await handle_mcp_http_delete(request)
