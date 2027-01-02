"""Shared runtime state and Pydantic schemas for Utatan AI subsystem."""

from __future__ import annotations

import os
import secrets
import threading
import time
import uuid
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.i18n import t

DriverId = Literal["api", "antigravity", "codex", "acp"]
TransactionSource = Literal["api", "antigravity", "codex", "acp", "external_mcp"]
ToolStatus = Literal["running", "completed", "error", "denied"]
RevertMode = Literal["checkpoint", "single"]

# Process-level bearer token exclusively for external local Streamable HTTP MCP access.
MCP_SESSION_TOKEN: str = os.environ.get("UTATAN_MCP_TOKEN") or secrets.token_urlsafe(32)

# Strictly process-internal bearer token for Utatan-managed harnesses (AcpDriver / CodexDriver).
# Never written to bridge.json or exposed via /api/ai/mcp/snippet.
INTERNAL_MCP_TOKEN: str = secrets.token_urlsafe(32)

_PORT_LOCK = threading.Lock()


def _initial_server_port() -> int:
    raw = os.environ.get("UTATAN_SERVER_PORT", "").strip()
    if raw:
        try:
            val = int(raw)
            if 1 <= val <= 65535:
                return val
        except ValueError:
            pass
    return 8000


_server_port: int = _initial_server_port()


def set_server_port(port: int) -> int:
    """Record the active loopback HTTP server port and refresh own bridge.json if present."""
    global _server_port
    if isinstance(port, bool):
        raise ValueError(t("ai_core.schema.port_must_be_int"))
    port_int = int(port)
    if not (1 <= port_int <= 65535):
        raise ValueError(t("ai_core.schema.port_out_of_range", port=port_int))
    with _PORT_LOCK:
        _server_port = port_int
    # Keep live bridge.json synchronized if this process already published one during lifespan startup.
    try:
        from app.ai.mcp_stdio_bridge import (
            read_bridge_discovery_file,
            write_bridge_discovery_file,
        )

        existing = read_bridge_discovery_file()
        if existing is not None and int(existing.get("pid") or 0) == os.getpid():
            write_bridge_discovery_file(port=port_int, token=MCP_SESSION_TOKEN)
    except Exception:
        pass
    return port_int


def get_server_port() -> int:
    """Return the active loopback HTTP server port."""
    with _PORT_LOCK:
        return _server_port


def get_mcp_http_url(port: Optional[int] = None) -> str:
    """Return the local Streamable HTTP MCP endpoint URL."""
    active_port = get_server_port() if port is None else int(port)
    if not (1 <= active_port <= 65535):
        raise ValueError(t("ai_core.schema.port_out_of_range", port=active_port))
    return f"http://127.0.0.1:{active_port}/api/ai/mcp"


class WorkspaceSelection(BaseModel):
    """Live frontend selection, playhead, loop range, and backing track state."""

    selected_note_ids: list[str] = Field(default_factory=list)
    active_slot_id: Optional[str] = None
    playhead_tick: int = Field(default=0, ge=0)
    play_range_enabled: bool = False
    play_range_start: int = Field(default=0, ge=0)
    play_range_end: int = Field(default=0, ge=0)
    loop_enabled: bool = False
    metronome_enabled: bool = False
    backing_muted: bool = False
    backing_offset_ms: float = Field(default=0.0, ge=-600000.0, le=600000.0)


class UiThemeSnapshot(BaseModel):
    """Current workbench theme tokens synchronized to floating AI windows."""

    theme: str = Field(default="obsidian", max_length=32)
    accent: str = Field(default="#2DD4BF", max_length=64)
    accent_soft: str = Field(default="rgba(45, 212, 191, 0.14)", max_length=64)
    accent_glow: str = Field(default="rgba(45, 212, 191, 0.42)", max_length=64)
    is_light: bool = False
    show_tooltips: bool = True


class ToolExecutionRecord(BaseModel):
    """Execution record for a single domain tool call inside a transaction."""

    id: str = Field(default_factory=lambda: f"step_{uuid.uuid4().hex[:10]}")
    tool_name: str
    title: str = ""
    summary: str = ""
    category: str = "project"
    status: ToolStatus = "completed"
    args_preview: str = ""
    result_preview: str = ""
    affected_track_ids: list[str] = Field(default_factory=list)
    affected_range_ticks: Optional[tuple[int, int]] = None
    started_at: float = Field(default_factory=time.time)
    finished_at: Optional[float] = None
    error: Optional[str] = None


class AiTransactionRecord(BaseModel):
    """Revertible workspace transaction aggregating one or more tool steps."""

    id: str = Field(default_factory=lambda: f"tx_{uuid.uuid4().hex[:10]}")
    session_id: str = ""
    turn_id: str = ""
    source: TransactionSource = "api"
    title: str = ""
    summary: str = ""
    steps: list[ToolExecutionRecord] = Field(default_factory=list)
    affected_track_ids: list[str] = Field(default_factory=list)
    affected_range_ticks: Optional[tuple[int, int]] = None
    created_at: float = Field(default_factory=time.time)
    reverted: bool = False
    before_snapshot: dict[str, Any] = Field(default_factory=dict)
    after_snapshot: dict[str, Any] = Field(default_factory=dict)

    def to_public_dict(self) -> dict[str, Any]:
        """Return compact summary dict without heavy full project snapshots."""
        return {
            "id": self.id,
            "session_id": self.session_id,
            "turn_id": self.turn_id,
            "source": self.source,
            "title": self.title,
            "summary": self.summary,
            "steps": [s.model_dump() for s in self.steps],
            "step_count": len(self.steps),
            "affected_track_ids": list(self.affected_track_ids),
            "affected_range_ticks": (
                list(self.affected_range_ticks) if self.affected_range_ticks is not None else None
            ),
            "created_at": self.created_at,
            "reverted": self.reverted,
        }


class AiEvent(BaseModel):
    """Streaming event pushed to chat UI SSE subscribers."""

    type: str
    session_id: str = ""
    turn_id: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp: float = Field(default_factory=time.time)


class PendingApproval(BaseModel):
    """Pending user confirmation request for restricted actions."""

    id: str = Field(default_factory=lambda: f"apr_{uuid.uuid4().hex[:10]}")
    session_id: str = ""
    tool_name: str
    reason: str = ""
    args_preview: str = ""
    created_at: float = Field(default_factory=time.time)
    resolved: bool = False
    approved: Optional[bool] = None


class ToolExecutionContext(BaseModel):
    """Execution metadata passed to domain tools."""

    session_id: str = ""
    turn_id: str = ""
    source: TransactionSource = "api"
    readonly: bool = False
    step_label: Optional[str] = None
