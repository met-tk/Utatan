"""Abstract driver interface, shared runtime config, and Utatan vocal tuning system prompt."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Literal, Optional

from app.i18n import t

ApiProtocol = Literal["openai_compat", "anthropic", "gemini"]


def get_utatan_system_prompt(lang: Optional[str] = None) -> str:
    """Return the localized Utatan vocal tuning system prompt with UI language guidance."""
    return t("ai_core.prompt.system", lang=lang)


# Backward-compatible constant referencing the default Chinese prompt
UTATAN_SYSTEM_PROMPT = t("ai_core.prompt.system", lang="zh")

EventCallback = Callable[[str, dict[str, Any]], Awaitable[None]]
ApprovalCallback = Callable[[str, str, str], Awaitable[bool]]


@dataclass
class DriverConfig:
    """Normalized runtime configuration passed to drivers (never persisted with raw secrets)."""

    driver: Literal["api", "antigravity", "codex", "acp"] = "api"
    # Direct API settings
    api_protocol: ApiProtocol = "openai_compat"
    api_base_url: str = "https://api.openai.com/v1"
    api_model: str = "gpt-4o-mini"
    api_key: str = ""
    api_temperature: float = 0.4
    api_max_tokens: int = 4096
    # Harness CLI settings
    antigravity_path: str = ""
    antigravity_model: str = ""
    codex_path: str = ""
    codex_model: str = ""
    acp_command: str = ""
    acp_args: list[str] = field(default_factory=list)
    acp_model: str = ""
    # Protection & MCP
    read_only_mode: bool = False
    mcp_http_url: str = ""
    mcp_token: str = ""


@dataclass
class DriverTurnContext:
    """Execution context for a single user prompt turn."""

    session_id: str
    turn_id: str
    user_message: str
    history: list[dict[str, str]]
    context_summary: str
    config: DriverConfig
    emit: EventCallback
    request_approval: ApprovalCallback
    cancel_event: asyncio.Event
    execute_tool: Optional[Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]] = None
    tool_schemas_openai: list[dict[str, Any]] = field(default_factory=list)
    tool_schemas_mcp: list[dict[str, Any]] = field(default_factory=list)
    lang: Optional[str] = None


class BaseAiDriver(ABC):
    """Unified interface implemented by Direct API, ACP (Antigravity/Custom), and Codex drivers."""

    driver_id: str = "base"

    @abstractmethod
    async def run_turn(self, ctx: DriverTurnContext) -> str:
        """Execute a single conversational/tool turn and return the final assistant text."""

    async def cancel_session(self, session_id: str) -> None:
        """Best-effort cancellation for an in-flight turn in the given session."""
        return None

    async def close_session(self, session_id: str) -> None:
        """Release any persistent subprocess or remote session bound to session_id."""
        return None

    async def close_all(self) -> None:
        """Shutdown all persistent driver resources."""
        return None
