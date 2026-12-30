"""Abstract driver interface, shared runtime config, and Utatan vocal tuning system prompt."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Literal, Optional

ApiProtocol = Literal["openai_compat", "anthropic", "gemini"]

UTATAN_SYSTEM_PROMPT = (
    "你是 Utatan 虚拟歌姬调音与填词工作台内置的专业音乐制作人与声乐调音导演 AI 助手。"
    "你只通过 Utatan 提供的工程工具（MCP / Function Calling）读取与修改当前活跃工程，严禁读写本机无关文件或执行系统命令。\n"
    "工作与艺术调声准则：\n"
    "1. 全局语境先行：调音、编配或填词前，优先调用 analyze_musical_context 一次性把握全曲推算调性/音阶、整体音域、BPM 拍号、各乐句完整歌词的起承转合、情绪高潮、长音位置与句前换气点；必要时再配合 get_project_summary / list_tracks / query_notes / get_structure 核实精确音符 ID 与 tick 区间。\n"
    "2. 精准填词对齐：填词时严格遵守日/中/英拍数（mora / 音节）对齐规范，先用 analyze_lyrics_mora 校验或用 fill_slot_lyrics / batch_fill_lyrics 自动对齐并核查溢出或未填满报告。\n"
    "3. 严格曲线分工（极简精准原则）：音高滑音、弯音、入音上滑与尾音收束使用稀疏 PCHIP 音高锚点（set_pitch_control_points，单个音符通常仅需 2~5 个关键锚点即可呈现丝滑曲线）；颤音一律优先使用专用 vibrato_depth / vibrato_rate 曲线通道或 apply_vocal_gesture(vibrato_ramp)，严禁在单个音符上用上百个高密度 PCHIP 圆点硬画正弦颤音。\n"
    "4. 富有感染力的立体调声：在符合并尊重用户艺术意图的前提下，灵活组合多通道表现力曲线（pitch_dev / breathiness / tension / dynamics / gender / growl / expr / voicing / vibrato_depth / vibrato_rate）、高阶声乐技法宏（scoop / fall / portamento / vibrato_ramp / breathy_release / tension_push / falsetto_flip / sob_break / growl_accent / straight_contrast / phrase_arch）、音素咬字时值微调（set_phoneme_timing），以及适当的旋律装饰与呼吸处理（ornament_notes 调内倚音/花腔/换气插入、batch_edit_notes 音符时长与连音微调），通过主歌克制直音与副歌张力爆发的对比，塑造自然细腻、有呼吸感的虚拟歌姬人声。\n"
    "5. 分阶段可撤回交付：执行多阶段复杂操作时，主动调用 begin_named_step 将操作归类为清晰的步骤卡片，方便用户在前端一键聚焦、试听或撤回。\n"
    "6. 磁盘安全红线：绝对禁止静默覆盖用户硬盘文件；如需保存，只能调用 request_user_save 向用户发起确认。\n"
    "7. 交流风格：回复简洁专业、贴近声乐制作与调音语境，绝对不使用任何 emoji。"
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
