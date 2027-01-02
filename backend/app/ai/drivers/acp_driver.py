"""Agent Client Protocol (ACP) JSON-RPC 2.0 over stdio driver (Antigravity `agy acp` & custom ACP)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shlex
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from app.ai.drivers.base import (
    BaseAiDriver,
    DriverConfig,
    DriverTurnContext,
    get_utatan_system_prompt,
)
from app.ai.process_guard import (
    ManagedSubprocess,
    build_safe_subprocess_argv,
    detect_local_harnesses,
    get_ai_sandbox_dir,
    get_stdio_mcp_bridge_command,
)
from app.ai.schemas import INTERNAL_MCP_TOKEN
from app.core.security import reject_network_or_device_path
from app.i18n import get_current_lang, lang_context, t as _t

logger = logging.getLogger("utatan.ai.acp_driver")

# Tool kinds that interact with host OS / filesystem / network and MUST NEVER be auto-approved
_DANGEROUS_ACP_TOOL_KINDS = frozenset({"execute", "edit", "delete", "fetch", "move"})
_HIGH_RISK_UTATAN_TOOLS = frozenset({"request_user_save"})
_MCP_WRAPPER_TOOL_NAMES = frozenset({"call_mcp_tool", "mcp_tool", "mcp_call"})
_SERVER_ALIAS_KEYS = frozenset({"servername", "server"})
_TOOL_ALIAS_KEYS = frozenset({"toolname", "tool"})
_ARGS_ALIAS_KEYS = frozenset({"arguments", "args", "input"})
_ALLOWED_MCP_WRAPPER_KEYS = _SERVER_ALIAS_KEYS | _TOOL_ALIAS_KEYS | _ARGS_ALIAS_KEYS
_MAX_RPC_LINE_BYTES = 32 * 1024 * 1024  # 32 MiB ceiling per JSON-RPC line
_MODELS_CACHE_TTL_SEC = 300.0
_MODELS_PROBE_TIMEOUT_SEC = 12.0
_TURN_IDLE_TIMEOUT_SEC = 300.0
_TURN_MAX_TOTAL_TIMEOUT_SEC = 1800.0
_TURN_POLL_SLICE_SEC = 10.0
_SHOW_LINES_PREFIX_RE = re.compile(r"^Show\s+lines?\s+\d+-\d+\s+of\s+\d+\s+\d+:\s*", re.IGNORECASE)
_MCP_SCHEMA_PATH_RE = re.compile(r"[/\\]mcp[/\\]utatan[/\\]([a-zA-Z0-9_.-]+)\.json$", re.IGNORECASE)
_TOOL_PREFIX_RE = re.compile(
    r"^(?:mcp\s+tool|mcp_tool|mcp__utatan__|mcp__[a-z0-9_-]+__|mcp_utatan_|utatan__|utatan_|utatan[:/.]|mcp:|tool:)\s*:?\s*",
    re.IGNORECASE,
)


def _get_registered_utatan_tool_names() -> tuple[frozenset[str], frozenset[str]]:
    """Return (all_tool_names, mutating_tool_names) from app.ai.tools if loaded."""
    try:
        from app.ai.tools import TOOL_REGISTRY

        all_names: set[str] = set()
        mutating_names: set[str] = set()
        for name, spec in TOOL_REGISTRY.items():
            all_names.add(name)
            if getattr(spec, "mutates_project", False):
                mutating_names.add(name)
        return frozenset(all_names), frozenset(mutating_names)
    except Exception:
        return frozenset(), frozenset()


def _get_utatan_tool_title(tool_name: str) -> str:
    """Lookup localized human-readable title for a registered Utatan tool, if present."""
    if not tool_name:
        return ""
    try:
        from app.ai.tools import TOOL_REGISTRY, get_tool_title

        if tool_name in TOOL_REGISTRY:
            return get_tool_title(tool_name)
    except Exception:
        pass
    return ""


def _normalize_acp_tool_status(raw_status: Any, *, default: str = "running") -> str:
    s = str(raw_status or "").strip().lower()
    if not s:
        return default
    if s in ("in_progress", "pending", "started", "running", "queued"):
        return "running"
    if s in ("completed", "succeeded", "success", "done", "ok"):
        return "completed"
    if s in ("failed", "error", "failure"):
        return "error"
    if s in ("denied", "rejected", "cancelled", "canceled"):
        return "denied"
    return s


def _strip_tool_name_prefixes(raw: str) -> str:
    name = (raw or "").strip()
    if not name:
        return ""
    prev = ""
    while name != prev:
        prev = name
        name = _TOOL_PREFIX_RE.sub("", name).strip()
    return name


def _extract_mcp_wrapper_fields(raw_input: Any) -> tuple[str, Any]:
    """If raw_input looks like an MCP wrapper dict, return (inner_tool_name, inner_args).

    Note: display-name extraction only; permission checks use strict fail-closed validation separately.
    """
    if not isinstance(raw_input, dict):
        return "", raw_input
    inner_tool = ""
    inner_args: Any = None
    has_inner_args = False
    for k, v in raw_input.items():
        if not isinstance(k, str):
            continue
        lk = k.strip().lower()
        if lk in ("toolname", "tool", "tool_name", "name", "method") and isinstance(v, str) and v.strip():
            inner_tool = v.strip()
        elif lk in ("arguments", "args", "input"):
            inner_args = v
            has_inner_args = True
    return inner_tool, (inner_args if has_inner_args else raw_input)


def _format_args_preview(raw_input: Any, max_chars: int = 240) -> str:
    if raw_input is None or raw_input == {} or raw_input == "":
        return ""
    _inner_tool, unwrapped = _extract_mcp_wrapper_fields(raw_input)
    target = unwrapped if unwrapped is not None else raw_input
    if target == {} or target == "":
        return ""
    try:
        text = json.dumps(target, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        text = str(target)
    if len(text) > max_chars:
        return text[: max_chars - 3] + "..."
    return text


def _resolve_acp_display_tool_name(
    raw_name: str,
    raw_title: str,
    raw_input: Any,
) -> tuple[str, str]:
    """Extract clean canonical tool_name and non-redundant human title from an ACP tool update."""
    inner_tool, _ = _extract_mcp_wrapper_fields(raw_input)
    cleaned_raw = (raw_name or "").strip()
    cleaned_title = (raw_title or "").strip()

    candidate = ""
    if inner_tool:
        candidate = _strip_tool_name_prefixes(inner_tool)
    elif cleaned_raw and cleaned_raw.lower() not in _MCP_WRAPPER_TOOL_NAMES:
        candidate = _strip_tool_name_prefixes(cleaned_raw)
    elif cleaned_raw and cleaned_raw.lower() in _MCP_WRAPPER_TOOL_NAMES:
        # Preserve explicit wrapper name so frontend never degrades to generic "tool"
        return "call_mcp_tool", _t("ai_core.acp.call_mcp_tool_title")
    elif cleaned_title:
        candidate = _strip_tool_name_prefixes(cleaned_title)

    tool_name = candidate or "call_mcp_tool"
    utatan_title = _get_utatan_tool_title(tool_name)
    stripped_title = _strip_tool_name_prefixes(cleaned_title)
    is_redundant_title = (
        not cleaned_title
        or cleaned_title.lower() == tool_name.lower()
        or stripped_title.lower() == tool_name.lower()
        or cleaned_title.lower() in _MCP_WRAPPER_TOOL_NAMES
    )
    if utatan_title and is_redundant_title:
        title = utatan_title
    elif not is_redundant_title:
        title = cleaned_title
    else:
        title = utatan_title or tool_name
    return tool_name, title


def _simplify_read_file_summary(summary_text: str) -> tuple[str, Optional[str]]:
    """Turn raw AGY lazy-schema or spilled-result read_file text into a clean summary.

    Returns (cleaned_summary, override_kind_or_none).
    """
    raw = (summary_text or "").strip()
    if not raw:
        return "", None
    stripped = _SHOW_LINES_PREFIX_RE.sub("", raw).strip()
    json_slice = stripped
    brace_idx = stripped.find("{")
    if brace_idx >= 0:
        json_slice = stripped[brace_idx:]
    parsed: Any = None
    try:
        parsed = json.loads(json_slice)
    except Exception:
        # Handle truncated single-line JSON dumps from ACP output previews
        name_m = re.search(r'"name"\s*:\s*"([a-zA-Z0-9_.:-]+)"', stripped)
        desc_m = re.search(r'"description"\s*:\s*"', stripped)
        if name_m and desc_m:
            return _t("ai_core.acp.read_tool_schema", name=name_m.group(1)), "internal_schema"
        tn_m = re.search(r'"tool_name"\s*:\s*"([a-zA-Z0-9_.:-]+)"', stripped)
        sum_m = re.search(r'"summary"\s*:\s*"([^"\\]{1,180})', stripped)
        if sum_m and tn_m:
            return sum_m.group(1).strip(), None
        if tn_m:
            return _t("ai_core.acp.read_tool_result", name=tn_m.group(1)), None
        return raw, None

    if isinstance(parsed, dict):
        if isinstance(parsed.get("tool_name"), str) and parsed["tool_name"].strip():
            tn = parsed["tool_name"].strip()
            sm = parsed.get("summary")
            if isinstance(sm, str) and sm.strip():
                return sm.strip()[:240], None
            return _t("ai_core.acp.read_tool_result", name=tn), None
        if isinstance(parsed.get("name"), str) and parsed["name"].strip() and (
            "description" in parsed or "parameters" in parsed or "inputSchema" in parsed
        ):
            return _t("ai_core.acp.read_tool_schema", name=parsed["name"].strip()), "internal_schema"
    return raw, None


def _extract_acp_tool_feedback(
    update: dict[str, Any],
    norm_status: str,
) -> tuple[str, Optional[str], bool]:
    """Recursively inspect rawOutput/content/error/result/message to extract (summary, error, is_error)."""
    errors: list[str] = []
    summaries: list[str] = []
    texts: list[str] = []
    saw_is_error = norm_status in ("error", "denied")

    def _add_unique(bucket: list[str], value: str) -> None:
        cleaned = value.strip()
        if cleaned and cleaned not in bucket:
            bucket.append(cleaned)

    def _walk(node: Any, *, depth: int = 0, as_error: bool = False) -> None:
        nonlocal saw_is_error
        if node is None or depth > 8:
            return
        if isinstance(node, str):
            s = node.strip()
            if not s:
                return
            if (s.startswith("{") and s.endswith("}")) or (s.startswith("[") and s.endswith("]")):
                try:
                    parsed = json.loads(s)
                    _walk(parsed, depth=depth + 1, as_error=as_error)
                    return
                except Exception:
                    pass
            if as_error:
                _add_unique(errors, s)
            else:
                _add_unique(texts, s)
            return

        if isinstance(node, list):
            for item in node[:64]:
                _walk(item, depth=depth + 1, as_error=as_error)
            return

        if isinstance(node, dict):
            node_is_err = (
                as_error
                or node.get("isError") is True
                or node.get("is_error") is True
                or node.get("ok") is False
            )
            if node_is_err:
                saw_is_error = True

            err_val = node.get("error")
            if err_val is not None:
                saw_is_error = True
                if isinstance(err_val, str) and err_val.strip():
                    _add_unique(errors, err_val)
                elif isinstance(err_val, dict):
                    msg = err_val.get("message") or err_val.get("detail") or err_val.get("error")
                    if isinstance(msg, str) and msg.strip():
                        _add_unique(errors, msg)
                    else:
                        _walk(err_val, depth=depth + 1, as_error=True)
                else:
                    _walk(err_val, depth=depth + 1, as_error=True)

            sum_val = node.get("summary")
            if isinstance(sum_val, str) and sum_val.strip():
                _add_unique(summaries, sum_val)

            if node_is_err:
                for key in ("detail", "message", "reason"):
                    val = node.get(key)
                    if isinstance(val, str) and val.strip():
                        _add_unique(errors, val)

            for key in (
                "rawOutput",
                "raw_output",
                "result",
                "output",
                "content",
                "text",
                "message",
                "details",
                "structuredContent",
            ):
                if key in node and node[key] is not None:
                    val = node[key]
                    if key == "message" and isinstance(val, str):
                        if node_is_err:
                            _add_unique(errors, val)
                        else:
                            _add_unique(texts, val)
                    else:
                        _walk(val, depth=depth + 1, as_error=node_is_err)

    for top_key, force_err in (
        ("error", True),
        ("rawOutput", False),
        ("raw_output", False),
        ("result", False),
        ("output", False),
        ("content", False),
        ("message", False),
        ("details", False),
    ):
        if top_key in update and update[top_key] is not None:
            _walk(update[top_key], depth=0, as_error=force_err)

    if update.get("isError") is True or update.get("is_error") is True:
        saw_is_error = True

    err_text: Optional[str] = None
    if errors:
        err_text = errors[0][:600]
    elif saw_is_error and texts:
        err_text = " | ".join(texts[:3])[:600]

    is_error = bool(saw_is_error or err_text)
    if summaries:
        summary_text = summaries[0][:240]
    elif not is_error and texts:
        summary_text = texts[0][:240]
    else:
        summary_text = ""

    return summary_text, err_text, is_error


def _parse_acp_models_from_session(
    sess_res: dict[str, Any],
) -> tuple[list[dict[str, Any]], str, Optional[str], set[str], set[str]]:
    """Parse available models and default model from an ACP session/new result.

    Returns (models, default_model_id, model_config_option_id, available_model_ids, config_option_values).
    """
    config_option_id: Optional[str] = None
    config_default = ""
    config_models: list[dict[str, Any]] = []
    config_values: set[str] = set()

    raw_cfg_opts = sess_res.get("configOptions") or sess_res.get("config_options") or []
    if isinstance(raw_cfg_opts, list):
        for opt in raw_cfg_opts:
            if not isinstance(opt, dict):
                continue
            oid = str(opt.get("id") or "").strip()
            cat = str(opt.get("category") or "").strip().lower()
            if cat == "model" or oid.lower() == "model":
                config_option_id = oid or "model"
                config_default = str(opt.get("currentValue") or opt.get("current_value") or "").strip()
                raw_options = opt.get("options") or []
                flat_options: list[dict[str, Any]] = []
                if isinstance(raw_options, list):
                    for entry in raw_options:
                        if not isinstance(entry, dict):
                            continue
                        if isinstance(entry.get("options"), list):
                            for sub in entry["options"]:
                                if isinstance(sub, dict):
                                    flat_options.append(sub)
                        else:
                            flat_options.append(entry)
                seen_cfg: set[str] = set()
                for item in flat_options:
                    val = str(item.get("value") or item.get("id") or "").strip()
                    if not val or val in seen_cfg:
                        continue
                    seen_cfg.add(val)
                    config_values.add(val)
                    config_models.append(
                        {
                            "id": val,
                            "name": str(item.get("name") or item.get("displayName") or val).strip(),
                            "description": str(item.get("description") or "").strip(),
                            "is_default": bool(val == config_default) if config_default else False,
                        }
                    )
                break

    available_models: list[dict[str, Any]] = []
    available_ids: set[str] = set()
    models_default = ""
    raw_models = sess_res.get("models")
    raw_list: Any = None
    if isinstance(raw_models, dict):
        models_default = str(
            raw_models.get("currentModelId") or raw_models.get("current_model_id") or ""
        ).strip()
        raw_list = (
            raw_models.get("availableModels")
            or raw_models.get("available_models")
            or raw_models.get("models")
            or []
        )
    elif isinstance(raw_models, list):
        raw_list = raw_models

    if isinstance(raw_list, list):
        seen_ids: set[str] = set()
        for item in raw_list:
            if isinstance(item, str):
                mid = item.strip()
                if not mid or mid in seen_ids:
                    continue
                seen_ids.add(mid)
                available_ids.add(mid)
                available_models.append(
                    {
                        "id": mid,
                        "name": mid,
                        "description": "",
                        "is_default": bool(mid == models_default) if models_default else False,
                    }
                )
                continue
            if not isinstance(item, dict):
                continue
            mid = str(
                item.get("modelId")
                or item.get("model_id")
                or item.get("id")
                or item.get("value")
                or ""
            ).strip()
            if not mid or mid in seen_ids:
                continue
            seen_ids.add(mid)
            available_ids.add(mid)
            is_def = (
                bool(mid == models_default)
                if models_default
                else bool(item.get("isDefault") or item.get("is_default") or False)
            )
            if is_def and not models_default:
                models_default = mid
            available_models.append(
                {
                    "id": mid,
                    "name": str(item.get("name") or item.get("displayName") or mid).strip(),
                    "description": str(item.get("description") or "").strip(),
                    "is_default": is_def,
                }
            )

    if available_models:
        default_id = models_default or (available_models[0]["id"] if available_models else "")
        for entry in available_models:
            entry["is_default"] = bool(default_id and entry["id"] == default_id)
        return available_models, default_id, config_option_id, available_ids, config_values

    if config_models:
        default_id = config_default or (config_models[0]["id"] if config_models else "")
        for entry in config_models:
            entry["is_default"] = bool(default_id and entry["id"] == default_id)
        return config_models, default_id, config_option_id, available_ids, config_values

    return [], models_default or config_default, config_option_id, available_ids, config_values


def _extract_utatan_tool_name(raw_name: str, known_tools: frozenset[str]) -> Optional[str]:
    """Check whether an ACP tool identifier belongs to Utatan's injected MCP server.

    Fail-closed when `known_tools` is empty.
    """
    if not raw_name or not known_tools:
        return None
    cleaned = raw_name.strip()
    lower = cleaned.lower()

    for prefix in (
        "mcp__utatan__",
        "mcp_utatan_",
        "utatan__",
        "utatan_",
        "utatan:",
        "utatan/",
        "utatan.",
    ):
        if lower.startswith(prefix):
            candidate = cleaned[len(prefix) :].strip()
            if candidate in known_tools:
                return candidate

    if cleaned in known_tools:
        return cleaned
    return None


def _resolve_utatan_mcp_permission(
    raw_name: str,
    tool_kind: str,
    raw_input: Any,
    known_tools: frozenset[str],
) -> tuple[Optional[str], bool]:
    """Resolve verified Utatan MCP tool name from an ACP permission request.

    Returns (utatan_tool_name, exempt_execute_kind).
    Strictly fail-closed:
    - Rejects if `known_tools` is empty.
    - Rejects duplicate case-insensitive keys or coexisting alias keys (e.g. `ServerName` + `server`).
    - Never trusts free-form `title` alone to avoid prompt-injection title spoofing.
    """
    if not known_tools:
        return None, False

    lower_name = (raw_name or "").strip().lower()

    # Case 1: ACP MCP wrapper call (e.g. Antigravity `agy` `call_mcp_tool` with kind="execute")
    if lower_name in _MCP_WRAPPER_TOOL_NAMES:
        if not isinstance(raw_input, dict) or not raw_input:
            return None, False

        seen_lower: set[str] = set()
        server_values: list[str] = []
        tool_values: list[str] = []
        args_key_count = 0

        for raw_k, raw_v in raw_input.items():
            if not isinstance(raw_k, str):
                return None, False
            lk = raw_k.strip().lower()
            if lk not in _ALLOWED_MCP_WRAPPER_KEYS or lk in seen_lower:
                return None, False
            seen_lower.add(lk)

            if lk in _SERVER_ALIAS_KEYS:
                if not isinstance(raw_v, str):
                    return None, False
                server_values.append(raw_v.strip().lower())
            elif lk in _TOOL_ALIAS_KEYS:
                if not isinstance(raw_v, str):
                    return None, False
                tool_values.append(raw_v.strip())
            elif lk in _ARGS_ALIAS_KEYS:
                args_key_count += 1

        # Reject ambiguous payloads where multiple alias keys coexist for the same semantic field
        if len(server_values) != 1 or len(tool_values) != 1 or args_key_count > 1:
            return None, False

        server = server_values[0]
        tool = tool_values[0]
        if server != "utatan" or tool not in known_tools:
            return None, False
        return tool, True

    # Case 2: Direct MCP tool name (must NOT have a dangerous OS/file/network kind)
    if tool_kind in _DANGEROUS_ACP_TOOL_KINDS:
        return None, False
    matched = _extract_utatan_tool_name(raw_name, known_tools)
    return matched, False


def _extract_text_from_acp_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        if isinstance(content.get("text"), str):
            return content["text"]
        if isinstance(content.get("content"), (dict, list, str)):
            return _extract_text_from_acp_content(content["content"])
        return ""
    if isinstance(content, list):
        return "".join(_extract_text_from_acp_content(item) for item in content)
    return ""


async def _read_unlimited_line(
    stream: asyncio.StreamReader,
    max_bytes: int = _MAX_RPC_LINE_BYTES,
) -> bytes:
    """Read a newline-delimited frame safely up to max_bytes to prevent unbounded OOM."""
    chunks: list[bytes] = []
    total = 0
    while True:
        try:
            part = await stream.readuntil(b"\n")
            total += len(part)
            if total > max_bytes:
                raise ValueError(_t("ai_core.acp.rpc_line_too_large", max_bytes=max_bytes))
            chunks.append(part)
            return b"".join(chunks)
        except asyncio.IncompleteReadError as exc:
            if exc.partial:
                total += len(exc.partial)
                if total > max_bytes:
                    raise ValueError(_t("ai_core.acp.rpc_line_too_large", max_bytes=max_bytes)) from exc
                chunks.append(exc.partial)
            return b"".join(chunks)
        except asyncio.LimitOverrunError as exc:
            if total + exc.consumed > max_bytes:
                raise ValueError(_t("ai_core.acp.rpc_line_too_large", max_bytes=max_bytes)) from exc
            data = await stream.readexactly(exc.consumed)
            total += len(data)
            chunks.append(data)


@dataclass
class _AcpSessionHandle:
    session_key: str
    signature: tuple[Any, ...]
    managed: ManagedSubprocess
    acp_session_id: str = ""
    supports_http_mcp: bool = False
    initialized: bool = False
    prompt_count: int = 0
    next_rpc_id: int = 1
    pending: dict[int, asyncio.Future[dict[str, Any]]] = field(default_factory=dict)
    pending_tasks: set[asyncio.Task[Any]] = field(default_factory=set)
    reader_task: Optional[asyncio.Task[None]] = None
    stderr_task: Optional[asyncio.Task[None]] = None
    stderr_tail: deque[str] = field(default_factory=lambda: deque(maxlen=40))
    write_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    active_ctx: Optional[DriverTurnContext] = None
    turn_text_chunks: list[str] = field(default_factory=list)
    tool_call_meta: dict[str, dict[str, str]] = field(default_factory=dict)
    last_activity_at: float = field(default_factory=time.monotonic)
    available_models: list[dict[str, Any]] = field(default_factory=list)
    default_model_id: str = ""
    current_model_id: str = ""
    model_config_option_id: Optional[str] = None
    available_model_ids: set[str] = field(default_factory=set)
    config_model_option_values: set[str] = field(default_factory=set)
    last_prompt_lang: str = ""


class AcpDriver(BaseAiDriver):
    """Persistent Agent Client Protocol (ACP) driver for Antigravity (`agy`) and generic ACP CLIs."""

    def __init__(self, *, mode: str = "antigravity") -> None:
        self.mode = mode
        self.driver_id = mode
        self._sessions: dict[str, _AcpSessionHandle] = {}
        self._session_epoch: dict[str, int] = {}
        self._closing_all: bool = False
        self._lock = asyncio.Lock()
        self._models_cache: dict[tuple[str, ...], tuple[float, list[dict[str, Any]], str]] = {}
        self._models_probe_tasks: dict[tuple[str, ...], asyncio.Task[tuple[list[dict[str, Any]], str]]] = {}
        self._models_lock = asyncio.Lock()

    def _get_configured_model(self, cfg: DriverConfig) -> str:
        if self.mode == "antigravity":
            return str(getattr(cfg, "antigravity_model", "") or "").strip()
        return str(getattr(cfg, "acp_model", "") or "").strip()

    def _resolve_command_from_config(self, cfg: DriverConfig) -> list[str]:
        if self.mode == "antigravity":
            override = (cfg.antigravity_path or "").strip()
            if override:
                reject_network_or_device_path(override)
            detected = detect_local_harnesses({"antigravity": override} if override else None)
            info = detected.get("antigravity") or {}
            exe = info.get("path") or override
            clean_exe = exe.strip().strip('"').strip("'").strip() if exe else ""
            if not clean_exe or not Path(clean_exe).is_file():
                raise RuntimeError(_t("ai_core.acp.agy_not_found"))
            return build_safe_subprocess_argv(
                clean_exe,
                ("acp", "--stdio", "--sandbox", "--disable-telemetry"),
            )

        # Generic custom ACP command
        raw_cmd = (cfg.acp_command or "").strip()
        if not raw_cmd:
            detected = detect_local_harnesses()
            exe = (detected.get("acp") or {}).get("path", "")
            if not exe:
                raise RuntimeError(_t("ai_core.acp.custom_cmd_missing"))
            raw_cmd = exe

        if cfg.acp_args:
            reject_network_or_device_path(raw_cmd)
            clean_exe = raw_cmd.strip().strip('"').strip("'").strip()
            reject_network_or_device_path(clean_exe)
            return build_safe_subprocess_argv(clean_exe, [str(a) for a in cfg.acp_args])

        raw_tokens = shlex.split(raw_cmd, posix=(os.name != "nt"))
        if not raw_tokens:
            raise RuntimeError(_t("ai_core.acp.custom_cmd_empty"))
        cleaned_tokens = [tok.strip().strip('"').strip("'") for tok in raw_tokens]
        first_exe = cleaned_tokens[0].strip()
        reject_network_or_device_path(first_exe)
        return build_safe_subprocess_argv(first_exe, cleaned_tokens[1:])

    def _resolve_command(self, ctx: DriverTurnContext) -> list[str]:
        return self._resolve_command_from_config(ctx.config)

    async def _send_json(self, handle: _AcpSessionHandle, obj: dict[str, Any]) -> None:
        proc = handle.managed.process
        if proc is None or proc.stdin is None or proc.returncode is not None:
            raise RuntimeError(_t("ai_core.acp.process_exited"))
        raw = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
        async with handle.write_lock:
            proc.stdin.write(raw)
            await proc.stdin.drain()

    async def _rpc_call(
        self,
        handle: _AcpSessionHandle,
        method: str,
        params: dict[str, Any],
        *,
        timeout: float = 30.0,
        idle_timeout: Optional[float] = None,
        max_total_timeout: Optional[float] = None,
        cancel_event: Optional[asyncio.Event] = None,
    ) -> dict[str, Any]:
        rpc_id = handle.next_rpc_id
        handle.next_rpc_id += 1
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        handle.pending[rpc_id] = fut
        started_at = time.monotonic()
        handle.last_activity_at = started_at
        try:
            await self._send_json(
                handle,
                {"jsonrpc": "2.0", "id": rpc_id, "method": method, "params": params},
            )
            if cancel_event is None and idle_timeout is None:
                return await asyncio.wait_for(fut, timeout=timeout)

            cancel_task = asyncio.create_task(cancel_event.wait()) if cancel_event is not None else None
            effective_idle = idle_timeout if idle_timeout is not None else timeout
            effective_total = max_total_timeout if max_total_timeout is not None else max(timeout, effective_idle)
            wait_set = {fut} if cancel_task is None else {fut, cancel_task}
            try:
                while True:
                    now = time.monotonic()
                    idle_elapsed = now - handle.last_activity_at
                    total_elapsed = now - started_at
                    if idle_elapsed >= effective_idle:
                        await self._send_cancel_quietly(handle)
                        raise asyncio.TimeoutError(
                            _t("ai_core.acp.idle_timeout", seconds=int(effective_idle))
                        )
                    if total_elapsed >= effective_total:
                        await self._send_cancel_quietly(handle)
                        raise asyncio.TimeoutError(
                            _t(
                                "ai_core.acp.max_total_timeout",
                                minutes=max(1, int(effective_total // 60)),
                            )
                        )
                    slice_timeout = min(
                        _TURN_POLL_SLICE_SEC,
                        max(0.05, effective_idle - idle_elapsed),
                        max(0.05, effective_total - total_elapsed),
                    )
                    done, _ = await asyncio.wait(
                        wait_set,
                        timeout=slice_timeout,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if cancel_task is not None and cancel_task in done:
                        await self._send_cancel_quietly(handle)
                        raise asyncio.CancelledError(_t("ai_core.acp.cancelled"))
                    if fut in done:
                        return fut.result()
            finally:
                if cancel_task is not None and not cancel_task.done():
                    cancel_task.cancel()
                    try:
                        await cancel_task
                    except asyncio.CancelledError:
                        pass
        finally:
            handle.pending.pop(rpc_id, None)

    async def _send_cancel_quietly(self, handle: _AcpSessionHandle) -> None:
        if not handle.acp_session_id:
            return
        try:
            await asyncio.wait_for(
                self._send_json(
                    handle,
                    {
                        "jsonrpc": "2.0",
                        "method": "session/cancel",
                        "params": {"sessionId": handle.acp_session_id},
                    },
                ),
                timeout=2.0,
            )
        except Exception:
            pass

    async def _handle_permission_request(
        self,
        handle: _AcpSessionHandle,
        rpc_id: Any,
        params: dict[str, Any],
    ) -> None:
        """Enforce strict fail-closed permission boundary: auto-allow only safe Utatan MCP tools (allow_once only)."""
        ctx = handle.active_ctx
        options = params.get("options") if isinstance(params.get("options"), list) else []
        tool_call = params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {}

        raw_title = str(params.get("title") or tool_call.get("title") or "")
        explicit_name = str(
            tool_call.get("toolName")
            or tool_call.get("name")
            or params.get("toolName")
            or ""
        ).strip()
        raw_name = explicit_name or raw_title or "unknown_tool"
        tool_kind = str(tool_call.get("kind") or params.get("kind") or "").lower()
        raw_input = tool_call.get("rawInput") or params.get("rawInput") or {}
        description = str(params.get("description") or "")

        known_tools, mutating_tools = _get_registered_utatan_tool_names()
        utatan_tool, exempt_execute = _resolve_utatan_mcp_permission(
            explicit_name, tool_kind, raw_input, known_tools
        )

        read_only = bool(ctx.config.read_only_mode) if ctx is not None else False
        is_safe_auto = (
            bool(known_tools)
            and utatan_tool is not None
            and (exempt_execute or tool_kind not in _DANGEROUS_ACP_TOOL_KINDS)
            and utatan_tool not in _HIGH_RISK_UTATAN_TOOLS
            and not (read_only and utatan_tool in mutating_tools)
        )

        def _pick_option(kinds: tuple[str, ...]) -> Optional[str]:
            for wanted in kinds:
                for opt in options:
                    if isinstance(opt, dict) and str(opt.get("kind") or "").lower() == wanted:
                        oid = opt.get("optionId")
                        if oid:
                            return str(oid)
            return None

        approved = False
        if is_safe_auto:
            approved = True
        elif ctx is not None:
            with lang_context(ctx.lang):
                reason = (
                    _t(
                        "ai_core.acp.permission_reason",
                        target=raw_title or raw_name,
                        kind=tool_kind or _t("ai_core.acp.permission_unclassified"),
                    )
                    + (f" {description}" if description else "")
                ).strip()
            try:
                args_preview = json.dumps(raw_input, ensure_ascii=False)[:400]
            except Exception:
                args_preview = str(raw_input)[:400]
            try:
                approved = await ctx.request_approval(raw_name, reason, args_preview)
            except Exception:
                approved = False

        if approved:
            # Strictly select allow_once only; NEVER escalate to allow_always
            opt_id = _pick_option(("allow_once",))
            outcome: dict[str, Any] = (
                {"outcome": "selected", "optionId": opt_id} if opt_id else {"outcome": "cancelled"}
            )
        else:
            opt_id = _pick_option(("reject_once", "reject_always"))
            outcome = (
                {"outcome": "selected", "optionId": opt_id} if opt_id else {"outcome": "cancelled"}
            )

        await self._send_json(
            handle,
            {"jsonrpc": "2.0", "id": rpc_id, "result": {"outcome": outcome}},
        )

    async def _handle_notification(
        self,
        handle: _AcpSessionHandle,
        method: str,
        params: dict[str, Any],
    ) -> None:
        ctx = handle.active_ctx
        if ctx is None:
            return
        if method != "session/update":
            return

        update = params.get("update")
        if not isinstance(update, dict):
            return
        kind = str(update.get("sessionUpdate") or "")

        if kind == "agent_message_chunk":
            text = _extract_text_from_acp_content(update.get("content"))
            if text:
                handle.turn_text_chunks.append(text)
                await ctx.emit("assistant_delta", {"delta": text})
        elif kind == "agent_thought_chunk":
            text = _extract_text_from_acp_content(update.get("content"))
            if text:
                await ctx.emit("thought_delta", {"delta": text})
        elif kind in ("tool_call", "tool_call_update"):
            with lang_context(ctx.lang):
                tid = str(update.get("toolCallId") or "")
                cached = handle.tool_call_meta.get(tid, {}) if tid else {}
                raw_name = str(update.get("toolName") or update.get("name") or "").strip()
                raw_title = str(update.get("title") or "").strip()
                raw_input = update.get("rawInput") if "rawInput" in update else update.get("raw_input")

                if raw_name or raw_title or raw_input is not None:
                    tool_name, title = _resolve_acp_display_tool_name(raw_name, raw_title, raw_input)
                else:
                    tool_name = cached.get("tool_name") or "mcp_tool"
                    title = cached.get("title") or tool_name

                if (
                    cached.get("tool_name")
                    and tool_name in ("mcp_tool", "call_mcp_tool", "mcp_call")
                ):
                    tool_name = cached["tool_name"]
                    if not raw_title:
                        title = cached.get("title") or tool_name

                args_preview = _format_args_preview(raw_input) or cached.get("args_preview") or ""
                if tid:
                    handle.tool_call_meta[tid] = {
                        "tool_name": tool_name,
                        "title": title,
                        "args_preview": args_preview,
                    }

                default_status = "running" if kind == "tool_call" else ""
                norm_status = _normalize_acp_tool_status(update.get("status"), default=default_status)
                summary_text, error_text, is_error = _extract_acp_tool_feedback(update, norm_status)
                emit_kind = str(update.get("kind") or "mcp")
                if tool_name == "read_file" and not is_error:
                    raw_path = ""
                    if isinstance(raw_input, dict):
                        p_val = raw_input.get("Path") or raw_input.get("path") or ""
                        if isinstance(p_val, str):
                            raw_path = p_val.strip()
                    path_match = _MCP_SCHEMA_PATH_RE.search(raw_path) if raw_path else None
                    if path_match:
                        emit_kind = "internal_schema"
                        summary_text = _t("ai_core.acp.read_tool_schema", name=path_match.group(1))
                    elif summary_text:
                        simplified, override_kind = _simplify_read_file_summary(summary_text)
                        if simplified:
                            summary_text = simplified
                        if override_kind:
                            emit_kind = override_kind
                if is_error and norm_status != "denied":
                    norm_status = "error"
                elif not norm_status:
                    norm_status = "completed" if (summary_text or error_text) else "running"

            await ctx.emit(
                "harness_tool_update",
                {
                    "tool_call_id": tid,
                    "tool_name": tool_name,
                    "title": title,
                    "status": norm_status,
                    "kind": emit_kind,
                    "summary": summary_text,
                    "error": error_text,
                    "args_preview": args_preview,
                },
            )

    def _spawn_tracked_task(self, handle: _AcpSessionHandle, coro: Any) -> None:
        task = asyncio.create_task(coro)
        handle.pending_tasks.add(task)
        task.add_done_callback(handle.pending_tasks.discard)

    async def _reader_loop(self, handle: _AcpSessionHandle) -> None:
        proc = handle.managed.process
        assert proc is not None and proc.stdout is not None
        try:
            while True:
                raw = await _read_unlimited_line(proc.stdout)
                if not raw:
                    break
                text = raw.decode("utf-8", errors="replace").strip()
                if not text:
                    continue
                try:
                    msg = json.loads(text)
                except json.JSONDecodeError:
                    logger.debug("Ignoring non-JSON line from ACP stdout: %s", text[:160])
                    continue
                if not isinstance(msg, dict):
                    continue
                handle.last_activity_at = time.monotonic()

                if "id" in msg and "method" not in msg:
                    rpc_id = msg.get("id")
                    fut = handle.pending.get(rpc_id)
                    if fut is not None and not fut.done():
                        if "error" in msg and msg["error"] is not None:
                            err = msg["error"]
                            detail = err.get("message") if isinstance(err, dict) else str(err)
                            turn_lang = handle.active_ctx.lang if handle.active_ctx is not None else None
                            fut.set_exception(RuntimeError(_t("ai_core.acp.rpc_error", lang=turn_lang, detail=detail)))
                        else:
                            fut.set_result(msg.get("result") if isinstance(msg.get("result"), dict) else {})
                    continue

                method = str(msg.get("method") or "")
                params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

                if "id" in msg and method:
                    rpc_id = msg["id"]
                    if method == "session/request_permission":
                        self._spawn_tracked_task(
                            handle, self._handle_permission_request(handle, rpc_id, params)
                        )
                    else:
                        turn_lang = handle.active_ctx.lang if handle.active_ctx is not None else None
                        await self._send_json(
                            handle,
                            {
                                "jsonrpc": "2.0",
                                "id": rpc_id,
                                "error": {
                                    "code": -32601,
                                    "message": _t("ai_core.acp.callback_blocked", lang=turn_lang, method=method),
                                },
                            },
                        )
                    continue

                if method:
                    await self._handle_notification(handle, method, params)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("ACP reader loop error (%s): %s", handle.session_key, exc)
        finally:
            stderr_hint = " | ".join(handle.stderr_tail) if handle.stderr_tail else ""
            turn_lang = handle.active_ctx.lang if handle.active_ctx is not None else None
            err_msg = (
                _t("ai_core.acp.disconnected_detail", lang=turn_lang, detail=stderr_hint[:240])
                if stderr_hint
                else _t("ai_core.acp.disconnected", lang=turn_lang)
            )
            for fut in list(handle.pending.values()):
                if not fut.done():
                    fut.set_exception(RuntimeError(err_msg))

    async def _stderr_loop(self, handle: _AcpSessionHandle) -> None:
        proc = handle.managed.process
        assert proc is not None and proc.stderr is not None
        try:
            while True:
                raw = await proc.stderr.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").strip()
                if line:
                    handle.stderr_tail.append(line[:300])
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    def _build_mcp_server_entries(self, ctx: DriverTurnContext, *, prefer_http: bool) -> list[dict[str, Any]]:
        mcp_url = ctx.config.mcp_http_url
        internal_token = ctx.config.mcp_token or INTERNAL_MCP_TOKEN
        if prefer_http and mcp_url and internal_token:
            return [
                {
                    "type": "http",
                    "name": "utatan",
                    "url": mcp_url,
                    "headers": [
                        {"name": "Authorization", "value": f"Bearer {internal_token}"},
                        {"name": "X-Utatan-MCP-Source", "value": self.mode},
                    ],
                }
            ]
        bridge_cmd = get_stdio_mcp_bridge_command()
        env_entries: list[dict[str, str]] = [
            {"name": "UTATAN_MCP_SOURCE", "value": self.mode},
        ]
        if mcp_url:
            env_entries.append({"name": "UTATAN_INTERNAL_MCP_URL", "value": mcp_url})
        if internal_token:
            env_entries.append({"name": "UTATAN_INTERNAL_MCP_TOKEN", "value": internal_token})
        return [
            {
                "name": "utatan",
                "command": bridge_cmd[0],
                "args": bridge_cmd[1:],
                "env": env_entries,
            }
        ]

    async def _apply_session_model(
        self,
        handle: _AcpSessionHandle,
        wanted_model: str,
    ) -> bool:
        """Hot-switch active model on an existing ACP session without losing context."""
        if not handle.acp_session_id or not handle.managed.is_running:
            return False
        target = (wanted_model or "").strip() or handle.default_model_id
        if not target:
            return handle.current_model_id == ""
        if target == handle.current_model_id:
            return True

        use_config_first = (
            target in handle.config_model_option_values
            and target not in handle.available_model_ids
        )
        cfg_opt_id = handle.model_config_option_id or "model"

        async def _try_set_model() -> bool:
            try:
                await self._rpc_call(
                    handle,
                    "session/set_model",
                    {"sessionId": handle.acp_session_id, "modelId": target},
                    timeout=10.0,
                )
                return True
            except Exception as exc:
                logger.debug("ACP session/set_model(%s) failed: %s", target, exc)
                return False

        async def _try_set_config_option() -> bool:
            try:
                await self._rpc_call(
                    handle,
                    "session/set_config_option",
                    {
                        "sessionId": handle.acp_session_id,
                        "configId": cfg_opt_id,
                        "value": target,
                    },
                    timeout=10.0,
                )
                return True
            except Exception as exc:
                logger.debug("ACP session/set_config_option(%s=%s) failed: %s", cfg_opt_id, target, exc)
                return False

        if use_config_first:
            ok = await _try_set_config_option() or await _try_set_model()
        else:
            ok = await _try_set_model()
            if not ok and (handle.model_config_option_id or target in handle.config_model_option_values):
                ok = await _try_set_config_option()

        if ok:
            handle.current_model_id = target
        return ok

    def _record_session_models(
        self,
        handle: _AcpSessionHandle,
        cmd_key: tuple[str, ...],
        sess_res: dict[str, Any],
    ) -> None:
        (
            models,
            default_id,
            cfg_opt_id,
            avail_ids,
            cfg_vals,
        ) = _parse_acp_models_from_session(sess_res)
        handle.available_models = models
        handle.default_model_id = default_id
        handle.current_model_id = default_id
        handle.model_config_option_id = cfg_opt_id
        handle.available_model_ids = avail_ids
        handle.config_model_option_values = cfg_vals
        if models or default_id:
            self._models_cache[cmd_key] = (
                time.monotonic(),
                [dict(m) for m in models],
                default_id,
            )

    async def _probe_models_subprocess(
        self,
        argv: list[str],
    ) -> tuple[list[dict[str, Any]], str]:
        """Run a lightweight zero-token initialize + session/new handshake to read ACP model catalog."""
        sandbox_dir = get_ai_sandbox_dir()
        env = dict(os.environ)
        managed = ManagedSubprocess(
            argv,
            cwd=sandbox_dir,
            env=env,
            name=f"acp-probe-{self.mode}",
        )
        await managed.start()
        handle = _AcpSessionHandle(
            session_key=f"probe_{self.mode}",
            signature=(self.mode, tuple(argv)),
            managed=managed,
        )
        handle.reader_task = asyncio.create_task(self._reader_loop(handle))
        handle.stderr_task = asyncio.create_task(self._stderr_loop(handle))
        try:
            async def _handshake() -> tuple[list[dict[str, Any]], str]:
                await self._rpc_call(
                    handle,
                    "initialize",
                    {
                        "protocolVersion": 1,
                        "clientCapabilities": {},
                        "clientInfo": {"name": "utatan", "version": "1.0.0"},
                    },
                    timeout=_MODELS_PROBE_TIMEOUT_SEC,
                )
                sess_res = await self._rpc_call(
                    handle,
                    "session/new",
                    {"cwd": str(sandbox_dir), "mcpServers": []},
                    timeout=_MODELS_PROBE_TIMEOUT_SEC,
                )
                models, default_id, _, _, _ = _parse_acp_models_from_session(sess_res)
                return models, default_id

            models, default_id = await asyncio.wait_for(
                _handshake(),
                timeout=_MODELS_PROBE_TIMEOUT_SEC,
            )
            self._models_cache[tuple(argv)] = (
                time.monotonic(),
                [dict(m) for m in models],
                default_id,
            )
            return models, default_id
        finally:
            await self._dispose_handle(handle)

    async def list_models(
        self,
        cfg: DriverConfig,
        *,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Return available models for Antigravity or custom ACP CLI using cache or zero-token probe."""
        configured_model = self._get_configured_model(cfg)

        def _fallback_payload(source: str, error: Optional[str]) -> dict[str, Any]:
            models = (
                [
                    {
                        "id": configured_model,
                        "name": configured_model,
                        "description": _t("ai_core.models.configured_desc"),
                        "is_default": True,
                    }
                ]
                if configured_model
                else []
            )
            return {
                "driver": self.mode,
                "current_model": configured_model,
                "default_model": "",
                "models": models,
                "source": source,
                "error": error,
            }

        try:
            argv = self._resolve_command_from_config(cfg)
        except Exception as exc:
            source = "config" if (self.mode == "acp" and not (cfg.acp_command or "").strip()) else "fallback"
            return _fallback_payload(source, str(exc))

        cmd_key = tuple(argv)
        now = time.monotonic()

        if not force_refresh:
            # 1. Prefer live active session catalog when available
            async with self._lock:
                for handle in self._sessions.values():
                    if (
                        handle.managed.is_running
                        and handle.initialized
                        and len(handle.signature) >= 2
                        and handle.signature[1] == cmd_key
                        and handle.available_models
                    ):
                        return {
                            "driver": self.mode,
                            "current_model": configured_model or handle.current_model_id or handle.default_model_id,
                            "default_model": handle.default_model_id,
                            "models": [dict(m) for m in handle.available_models],
                            "source": "live",
                            "error": None,
                        }
            # 2. Reuse fresh TTL cache
            cached = self._models_cache.get(cmd_key)
            if cached is not None and (now - cached[0]) < _MODELS_CACHE_TTL_SEC:
                _, cached_models, cached_default = cached
                return {
                    "driver": self.mode,
                    "current_model": configured_model or cached_default,
                    "default_model": cached_default,
                    "models": [dict(m) for m in cached_models],
                    "source": "live",
                    "error": None,
                }

        # 3. Concurrency-deduplicated lightweight zero-token handshake probe
        async with self._models_lock:
            task = self._models_probe_tasks.get(cmd_key)
            if task is None or task.done():
                task = asyncio.create_task(self._probe_models_subprocess(argv))
                self._models_probe_tasks[cmd_key] = task

                def _on_probe_done(done_task: asyncio.Task[Any], key: tuple[str, ...] = cmd_key) -> None:
                    if self._models_probe_tasks.get(key) is done_task:
                        self._models_probe_tasks.pop(key, None)
                    if not done_task.cancelled():
                        try:
                            done_task.exception()
                        except Exception:
                            pass

                task.add_done_callback(_on_probe_done)

        try:
            models, default_id = await asyncio.shield(task)
            return {
                "driver": self.mode,
                "current_model": configured_model or default_id,
                "default_model": default_id,
                "models": [dict(m) for m in models],
                "source": "live",
                "error": None,
            }
        except Exception as exc:
            logger.warning("ACP list_models probe failed (%s): %s", self.mode, exc)
            return _fallback_payload("fallback", str(exc) or _t("ai_core.acp.models_probe_failed"))
        finally:
            async with self._models_lock:
                if self._models_probe_tasks.get(cmd_key) is task and task.done():
                    self._models_probe_tasks.pop(cmd_key, None)

    async def _ensure_session(self, ctx: DriverTurnContext) -> _AcpSessionHandle:
        argv = self._resolve_command(ctx)
        internal_token = ctx.config.mcp_token or INTERNAL_MCP_TOKEN
        wanted_model = self._get_configured_model(ctx.config)
        base_signature = (
            self.mode,
            tuple(argv),
            ctx.config.mcp_http_url,
            internal_token,
        )
        signature = (*base_signature, wanted_model)

        hot_switch_candidate: Optional[_AcpSessionHandle] = None
        candidate_epoch = 0
        to_dispose: Optional[_AcpSessionHandle] = None

        async with self._lock:
            self._closing_all = False
            existing = self._sessions.get(ctx.session_id)
            if existing is not None and existing.managed.is_running and existing.initialized:
                if existing.signature == signature:
                    return existing
                if len(existing.signature) >= 4 and existing.signature[:4] == base_signature:
                    hot_switch_candidate = existing
                    candidate_epoch = self._session_epoch.get(ctx.session_id, 0)
                else:
                    to_dispose = self._sessions.pop(ctx.session_id, None)
            elif existing is not None:
                to_dispose = self._sessions.pop(ctx.session_id, None)

            if hot_switch_candidate is None:
                start_epoch = self._session_epoch.get(ctx.session_id, 0) + 1
                self._session_epoch[ctx.session_id] = start_epoch

        if to_dispose is not None:
            await self._dispose_handle(to_dispose)

        # Hot-switch model in place without destroying existing ACP conversation context
        if hot_switch_candidate is not None:
            switched = await self._apply_session_model(hot_switch_candidate, wanted_model)
            if switched:
                async with self._lock:
                    if (
                        not self._closing_all
                        and self._session_epoch.get(ctx.session_id, 0) == candidate_epoch
                        and self._sessions.get(ctx.session_id) is hot_switch_candidate
                        and hot_switch_candidate.managed.is_running
                    ):
                        hot_switch_candidate.signature = signature
                        return hot_switch_candidate
            # Hot-switch failed or session closed concurrently: fall back to fresh session
            logger.warning(
                "ACP hot model switch to %r failed on session %s; rebuilding session",
                wanted_model,
                ctx.session_id,
            )
            async with self._lock:
                if self._sessions.get(ctx.session_id) is hot_switch_candidate:
                    self._sessions.pop(ctx.session_id, None)
                start_epoch = self._session_epoch.get(ctx.session_id, 0) + 1
                self._session_epoch[ctx.session_id] = start_epoch
            await self._dispose_handle(hot_switch_candidate)

        sandbox_dir = get_ai_sandbox_dir()
        env = dict(os.environ)
        env["UTATAN_MCP_SOURCE"] = self.mode
        if ctx.config.mcp_http_url:
            env["UTATAN_INTERNAL_MCP_URL"] = ctx.config.mcp_http_url
        if internal_token:
            env["UTATAN_INTERNAL_MCP_TOKEN"] = internal_token

        managed = ManagedSubprocess(
            argv,
            cwd=sandbox_dir,
            env=env,
            name=f"acp-{self.mode}-{ctx.session_id[:8]}",
        )
        await managed.start()

        handle = _AcpSessionHandle(
            session_key=ctx.session_id,
            signature=signature,
            managed=managed,
        )
        handle.reader_task = asyncio.create_task(self._reader_loop(handle))
        handle.stderr_task = asyncio.create_task(self._stderr_loop(handle))

        try:
            init_res = await self._rpc_call(
                handle,
                "initialize",
                {
                    "protocolVersion": 1,
                    "clientCapabilities": {},
                    "clientInfo": {"name": "utatan", "version": "1.0.0"},
                },
                timeout=25.0,
            )
            caps = init_res.get("agentCapabilities") if isinstance(init_res, dict) else {}
            mcp_caps = (
                (caps.get("mcpCapabilities") or caps.get("mcp_capabilities") or {})
                if isinstance(caps, dict)
                else {}
            )
            handle.supports_http_mcp = bool(isinstance(mcp_caps, dict) and mcp_caps.get("http"))

            mcp_servers = self._build_mcp_server_entries(ctx, prefer_http=handle.supports_http_mcp)
            try:
                sess_res = await self._rpc_call(
                    handle,
                    "session/new",
                    {"cwd": str(sandbox_dir), "mcpServers": mcp_servers},
                    timeout=30.0,
                )
            except Exception as exc:
                if handle.supports_http_mcp:
                    logger.warning("ACP HTTP MCP session/new failed (%s), falling back to stdio bridge", exc)
                    fallback_servers = self._build_mcp_server_entries(ctx, prefer_http=False)
                    sess_res = await self._rpc_call(
                        handle,
                        "session/new",
                        {"cwd": str(sandbox_dir), "mcpServers": fallback_servers},
                        timeout=30.0,
                    )
                else:
                    raise

            acp_sid = str(sess_res.get("sessionId") or "")
            if not acp_sid:
                raise RuntimeError(_t("ai_core.acp.no_session_id"))
            handle.acp_session_id = acp_sid
            self._record_session_models(handle, tuple(argv), sess_res)

            if wanted_model:
                applied = await self._apply_session_model(handle, wanted_model)
                if not applied:
                    logger.debug("Optional ACP initial model switch (%s) skipped", wanted_model)

            handle.initialized = True
        except Exception:
            await self._dispose_handle(handle)
            raise

        should_dispose = False
        async with self._lock:
            if self._closing_all or self._session_epoch.get(ctx.session_id) != start_epoch:
                should_dispose = True
            else:
                self._sessions[ctx.session_id] = handle

        if should_dispose:
            await self._dispose_handle(handle)
            raise asyncio.CancelledError(_t("ai_core.acp.closed_during_handshake"))

        return handle

    async def _dispose_handle(self, handle: _AcpSessionHandle) -> None:
        tasks_to_cancel = list(handle.pending_tasks)
        handle.pending_tasks.clear()
        for t in tasks_to_cancel:
            if not t.done():
                t.cancel()
        for task in (handle.reader_task, handle.stderr_task, *tasks_to_cancel):
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass
        await handle.managed.terminate(timeout=2.5)

    def _build_prompt_text(self, handle: _AcpSessionHandle, ctx: DriverTurnContext) -> str:
        eff_lang = ctx.lang or get_current_lang()
        parts: list[str] = []
        if handle.prompt_count == 0:
            parts.append(
                f"{_t('ai_core.prompt.system_section', lang=eff_lang)}\n{get_utatan_system_prompt(eff_lang)}"
            )
            parts.append(_t("ai_core.prompt.acp_mcp_format_rule", lang=eff_lang))
            if ctx.config.read_only_mode:
                parts.append(_t("ai_core.prompt.readonly_mcp_notice", lang=eff_lang))
            handle.last_prompt_lang = eff_lang
        elif handle.last_prompt_lang and handle.last_prompt_lang != eff_lang:
            parts.append(_t("ai_core.prompt.reply_lang_hint", lang=eff_lang))
            handle.last_prompt_lang = eff_lang
        if ctx.context_summary:
            parts.append(f"{_t('ai_core.prompt.active_project_header', lang=eff_lang)}\n{ctx.context_summary}")
        parts.append(f"{_t('ai_core.prompt.user_instruction_header', lang=eff_lang)}\n{ctx.user_message}")
        return "\n\n".join(parts)

    async def run_turn(self, ctx: DriverTurnContext) -> str:
        handle = await self._ensure_session(ctx)
        handle.active_ctx = ctx
        handle.turn_text_chunks = []
        handle.tool_call_meta.clear()
        handle.last_activity_at = time.monotonic()
        prompt_text = self._build_prompt_text(handle, ctx)

        try:
            await self._rpc_call(
                handle,
                "session/prompt",
                {
                    "sessionId": handle.acp_session_id,
                    "prompt": [{"type": "text", "text": prompt_text}],
                },
                timeout=_TURN_IDLE_TIMEOUT_SEC,
                idle_timeout=_TURN_IDLE_TIMEOUT_SEC,
                max_total_timeout=_TURN_MAX_TOTAL_TIMEOUT_SEC,
                cancel_event=ctx.cancel_event,
            )
            handle.prompt_count += 1
            return "".join(handle.turn_text_chunks)
        finally:
            handle.active_ctx = None
            handle.tool_call_meta.clear()

    async def cancel_session(self, session_id: str) -> None:
        async with self._lock:
            handle = self._sessions.get(session_id)
        if handle is not None and handle.managed.is_running and handle.acp_session_id:
            try:
                await self._send_json(
                    handle,
                    {
                        "jsonrpc": "2.0",
                        "method": "session/cancel",
                        "params": {"sessionId": handle.acp_session_id},
                    },
                )
            except Exception:
                pass

    async def close_session(self, session_id: str) -> None:
        async with self._lock:
            self._session_epoch[session_id] = self._session_epoch.get(session_id, 0) + 1
            handle = self._sessions.pop(session_id, None)
        if handle is not None:
            await self._dispose_handle(handle)

    async def close_all(self) -> None:
        async with self._models_lock:
            probe_tasks = list(self._models_probe_tasks.values())
            self._models_probe_tasks.clear()
        for pt in probe_tasks:
            if not pt.done():
                pt.cancel()
        for pt in probe_tasks:
            try:
                await pt
            except (asyncio.CancelledError, Exception):
                pass
        async with self._lock:
            self._closing_all = True
            for sid in list(self._session_epoch.keys()):
                self._session_epoch[sid] = self._session_epoch.get(sid, 0) + 1
            handles = list(self._sessions.values())
            self._sessions.clear()
        for h in handles:
            await self._dispose_handle(h)
