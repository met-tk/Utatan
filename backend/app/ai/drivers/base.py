"""Abstract driver interface, shared runtime config, and Utatan vocal tuning system prompt."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Literal, Optional

ApiProtocol = Literal["openai_compat", "anthropic", "gemini"]

UTATAN_SYSTEM_PROMPT = (
    "你是 Utatan 虚拟歌姬调音与填词工作台内置的专业 AI 助手。"
    "你只通过 Utatan 提供的工程工具（MCP / Function Calling）读取与修改当前活跃工程，严禁读写本机无关文件或执行系统命令。\n"
    "工作原则：\n"
    "1. 修改工程前，如不了解音轨、音符或曲式结构，先调用 get_project_summary / list_tracks / query_notes / get_structure 核实准确 ID 与 tick 区间。\n"
    "2. 填词时严格遵守日/中/英拍数（mora / 音节）对齐规范，先用 analyze_lyrics_mora 校验或用 fill_slot_lyrics / batch_fill_lyrics 自动对齐并核查溢出或未填满报告。\n"
    "3. 调音（音高/表现力曲线）优先使用 apply_vocal_gesture、set_pitch_control_points、edit_expression_curve 等专业声乐宏，保持音高弯音与气声/颤音/张力自然细腻。\n"
    "4. 如需执行多阶段复杂操作，可调用 begin_named_step 将操作归类为清晰的步骤卡片，方便用户在前端一键聚焦、试听或撤回。\n"
    "5. 绝对禁止静默覆盖用户硬盘文件；如需保存，只能调用 request_user_save 向用户发起确认。\n"
    "6. 回复简洁清晰、面向音乐制作与调音语境，不使用任何 emoji。"
)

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
