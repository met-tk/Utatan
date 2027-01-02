"""Native Codex CLI (`codex app-server`) JSON-RPC 2.0 over stdio driver."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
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

logger = logging.getLogger("utatan.ai.codex_driver")

_HIGH_RISK_UTATAN_TOOLS = frozenset({"request_user_save"})
_MAX_RPC_LINE_BYTES = 32 * 1024 * 1024  # 32 MiB ceiling per JSON-RPC line
_MODELS_CACHE_TTL_SEC = 300.0
_MODELS_PROBE_TIMEOUT_SEC = 12.0
_TURN_IDLE_TIMEOUT_SEC = 300.0
_TURN_MAX_TOTAL_TIMEOUT_SEC = 1800.0
_TURN_POLL_SLICE_SEC = 10.0
_TOOL_PREFIX_RE = re.compile(
    r"^(?:mcp\s+tool|mcp_tool|mcp__utatan__|mcp__[a-z0-9_-]+__|mcp_utatan_|utatan__|utatan_|utatan[:/.]|mcp:|tool:)\s*:?\s*",
    re.IGNORECASE,
)


def _get_utatan_tool_title(tool_name: str) -> str:
    if not tool_name:
        return ""
    try:
        from app.ai.tools import TOOL_REGISTRY, get_tool_title

        if tool_name in TOOL_REGISTRY:
            return get_tool_title(tool_name)
    except Exception:
        pass
    return ""


def _clean_codex_tool_name(raw_tool: str, server: str = "") -> str:
    name = (raw_tool or "").strip()
    if server and name.lower().startswith(f"{server.lower()}:"):
        name = name[len(server) + 1 :].strip()
    prev = ""
    while name != prev:
        prev = name
        name = _TOOL_PREFIX_RE.sub("", name).strip()
    return name or (raw_tool or "").strip() or "mcp_tool"


def _normalize_codex_tool_status(raw_status: Any, *, default: str = "running") -> str:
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


def _format_codex_args_preview(arguments: Any, max_chars: int = 240) -> str:
    if arguments is None or arguments == {} or arguments == "":
        return ""
    try:
        text = json.dumps(arguments, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        text = str(arguments)
    if len(text) > max_chars:
        return text[: max_chars - 3] + "..."
    return text


def _extract_codex_tool_feedback(
    item: dict[str, Any],
    norm_status: str,
) -> tuple[str, Optional[str], bool]:
    """Extract (summary, error, is_error) from Codex mcpToolCall / dynamicToolCall items."""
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
            for entry in node[:64]:
                _walk(entry, depth=depth + 1, as_error=as_error)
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

            for key in ("result", "output", "content", "text", "message", "structuredContent"):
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
        ("result", False),
        ("output", False),
        ("content", False),
    ):
        if top_key in item and item[top_key] is not None:
            _walk(item[top_key], depth=0, as_error=force_err)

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


def _parse_codex_model_list(raw_items: list[Any]) -> tuple[list[dict[str, Any]], str]:
    """Normalize Codex app-server model/list data items to unified Utatan model entries."""
    visible_items: list[dict[str, Any]] = []
    all_items: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        all_items.append(item)
        if item.get("hidden") is True:
            continue
        visible_items.append(item)

    source_items = visible_items if visible_items else all_items
    models: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    default_model = ""
    for item in source_items:
        mid = str(item.get("model") or item.get("id") or "").strip()
        if not mid or mid in seen_ids:
            continue
        seen_ids.add(mid)
        is_def = bool(item.get("isDefault") or item.get("is_default") or False)
        if is_def and not default_model:
            default_model = mid
        models.append(
            {
                "id": mid,
                "name": str(item.get("displayName") or item.get("name") or mid).strip(),
                "description": str(item.get("description") or "").strip(),
                "is_default": is_def,
            }
        )

    if not default_model and models:
        default_model = models[0]["id"]
    if default_model:
        for entry in models:
            entry["is_default"] = entry["id"] == default_model
    return models, default_model


def _toml_quote(val: str) -> str:
    escaped = val.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _toml_string_array(items: list[str]) -> str:
    return "[" + ", ".join(_toml_quote(item) for item in items) + "]"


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


def _normalize_utatan_tool_name(raw_name: str, known_tools: frozenset[str]) -> Optional[str]:
    """Normalize a Codex MCP tool identifier (stripping utatan prefixes) against known_tools."""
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
            return candidate if candidate in known_tools else None
    return cleaned if cleaned in known_tools else None


def _extract_elicitation_utatan_tool(
    params: dict[str, Any],
    known_tools: frozenset[str],
    active_mcp_calls: Optional[dict[str, tuple[str, str]]] = None,
) -> Optional[str]:
    """Strictly extract and verify the Utatan tool name from a Codex mcpServer/elicitation/request.

    Fail-closed when `known_tools` is empty, when tool name is absent/unknown, or when
    multiple fields report conflicting tool names.
    """
    if not known_tools:
        return None

    meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
    raw_candidates: list[str] = []
    for source in (params, meta):
        for key in ("tool", "toolName", "tool_name", "codex_tool_name", "mcp_tool_name"):
            val = source.get(key)
            if isinstance(val, str) and val.strip():
                raw_candidates.append(val.strip())

    # If Codex elicitation carries an explicit call/item correlation ID matching an active utatan mcpToolCall
    if not raw_candidates and active_mcp_calls:
        for source in (params, meta):
            for id_key in ("codex_mcp_tool_call_id", "toolCallId", "callId", "itemId"):
                cid = source.get(id_key)
                if isinstance(cid, str) and cid in active_mcp_calls:
                    srv, tname = active_mcp_calls[cid]
                    if srv == "utatan" and tname:
                        raw_candidates.append(tname)

    if not raw_candidates:
        return None

    normalized_set: set[str] = set()
    for raw in raw_candidates:
        norm = _normalize_utatan_tool_name(raw, known_tools)
        if norm is None:
            return None
        normalized_set.add(norm)

    if len(normalized_set) != 1:
        return None
    return next(iter(normalized_set))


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
                raise ValueError(_t("ai_core.codex.rpc_line_too_large", max_bytes=max_bytes))
            chunks.append(part)
            return b"".join(chunks)
        except asyncio.IncompleteReadError as exc:
            if exc.partial:
                total += len(exc.partial)
                if total > max_bytes:
                    raise ValueError(_t("ai_core.codex.rpc_line_too_large", max_bytes=max_bytes)) from exc
                chunks.append(exc.partial)
            return b"".join(chunks)
        except asyncio.LimitOverrunError as exc:
            if total + exc.consumed > max_bytes:
                raise ValueError(_t("ai_core.codex.rpc_line_too_large", max_bytes=max_bytes)) from exc
            data = await stream.readexactly(exc.consumed)
            total += len(data)
            chunks.append(data)


def _build_elicitation_accept_content(params: dict[str, Any]) -> dict[str, Any]:
    """Build a valid form content dict for accepted Codex MCP elicitation requests."""
    schema = params.get("requestedSchema")
    if not isinstance(schema, dict):
        return {}
    props = schema.get("properties")
    if not isinstance(props, dict):
        return {}
    required = set(schema.get("required") or []) if isinstance(schema.get("required"), list) else set()
    content: dict[str, Any] = {}
    for key, spec in props.items():
        if not isinstance(spec, dict):
            continue
        if "default" in spec and spec["default"] is not None:
            content[key] = spec["default"]
        elif key in required:
            stype = spec.get("type")
            if stype == "boolean":
                content[key] = True
            elif stype == "string":
                enum_vals = spec.get("enum")
                content[key] = str(enum_vals[0]) if isinstance(enum_vals, list) and enum_vals else ""
            elif stype in ("integer", "number"):
                content[key] = 0
            elif stype == "array":
                content[key] = []
    return content


@dataclass
class _CodexSessionHandle:
    session_key: str
    signature: tuple[Any, ...]
    managed: ManagedSubprocess
    thread_id: str = ""
    initialized: bool = False
    next_rpc_id: int = 1
    pending: dict[int, asyncio.Future[dict[str, Any]]] = field(default_factory=dict)
    pending_tasks: set[asyncio.Task[Any]] = field(default_factory=set)
    reader_task: Optional[asyncio.Task[None]] = None
    stderr_task: Optional[asyncio.Task[None]] = None
    stderr_tail: deque[str] = field(default_factory=lambda: deque(maxlen=40))
    write_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    active_ctx: Optional[DriverTurnContext] = None
    active_turn_id: str = ""
    turn_done_future: Optional[asyncio.Future[dict[str, Any]]] = None
    turn_text_chunks: list[str] = field(default_factory=list)
    completed_agent_texts: list[str] = field(default_factory=list)
    mcp_ready_event: asyncio.Event = field(default_factory=asyncio.Event)
    mcp_startup_error: Optional[str] = None
    active_mcp_calls: dict[str, tuple[str, str]] = field(default_factory=dict)
    tool_call_meta: dict[str, dict[str, str]] = field(default_factory=dict)
    last_activity_at: float = field(default_factory=time.monotonic)
    current_model: str = ""
    default_model: str = ""
    thread_lang: str = ""


class CodexDriver(BaseAiDriver):
    """Persistent Codex App-Server driver with isolated sandbox and session-scoped Utatan MCP injection."""

    driver_id = "codex"

    def __init__(self) -> None:
        self._sessions: dict[str, _CodexSessionHandle] = {}
        self._session_epoch: dict[str, int] = {}
        self._closing_all: bool = False
        self._lock = asyncio.Lock()
        self._models_cache: dict[str, tuple[float, list[dict[str, Any]], str]] = {}
        self._models_probe_tasks: dict[str, asyncio.Task[tuple[list[dict[str, Any]], str]]] = {}
        self._models_lock = asyncio.Lock()

    def _resolve_codex_exe_from_config(self, cfg: DriverConfig) -> str:
        override = (cfg.codex_path or "").strip()
        if override:
            reject_network_or_device_path(override)
        detected = detect_local_harnesses({"codex": override} if override else None)
        info = detected.get("codex") or {}
        exe = info.get("path") or override
        clean_exe = exe.strip().strip('"').strip("'").strip() if exe else ""
        if not clean_exe or not Path(clean_exe).is_file():
            raise RuntimeError(_t("ai_core.codex.not_found"))
        reject_network_or_device_path(clean_exe)
        return clean_exe

    def _resolve_codex_exe(self, ctx: DriverTurnContext) -> str:
        return self._resolve_codex_exe_from_config(ctx.config)

    def _build_launch_argv(
        self,
        exe: str,
        ctx: DriverTurnContext,
        *,
        use_stdio_bridge: bool = False,
    ) -> list[str]:
        extra_args = [
            "app-server",
            "--stdio",
            "-c",
            'sandbox_mode="read-only"',
            "-c",
            'approval_policy="on-request"',
        ]

        mcp_url = ctx.config.mcp_http_url
        if not use_stdio_bridge and mcp_url:
            extra_args.extend(["-c", f"mcp_servers.utatan.url={_toml_quote(mcp_url)}"])
            extra_args.extend(["-c", 'mcp_servers.utatan.bearer_token_env_var="UTATAN_INTERNAL_MCP_TOKEN"'])
            extra_args.extend(["-c", "mcp_servers.utatan.required=true"])
        else:
            bridge_cmd = get_stdio_mcp_bridge_command()
            extra_args.extend(["-c", f"mcp_servers.utatan.command={_toml_quote(bridge_cmd[0])}"])
            extra_args.extend(["-c", f"mcp_servers.utatan.args={_toml_string_array(bridge_cmd[1:])}"])
            extra_args.extend(["-c", "mcp_servers.utatan.required=true"])

        return build_safe_subprocess_argv(exe, extra_args)

    async def _send_json(self, handle: _CodexSessionHandle, obj: dict[str, Any]) -> None:
        proc = handle.managed.process
        if proc is None or proc.stdin is None or proc.returncode is not None:
            raise RuntimeError(_t("ai_core.codex.process_exited"))
        raw = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
        async with handle.write_lock:
            proc.stdin.write(raw)
            await proc.stdin.drain()

    async def _rpc_call(
        self,
        handle: _CodexSessionHandle,
        method: str,
        params: dict[str, Any],
        *,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        rpc_id = handle.next_rpc_id
        handle.next_rpc_id += 1
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        handle.pending[rpc_id] = fut
        try:
            await self._send_json(
                handle,
                {"jsonrpc": "2.0", "id": rpc_id, "method": method, "params": params},
            )
            return await asyncio.wait_for(fut, timeout=timeout)
        finally:
            handle.pending.pop(rpc_id, None)

    async def _handle_server_request(
        self,
        handle: _CodexSessionHandle,
        rpc_id: Any,
        method: str,
        params: dict[str, Any],
    ) -> None:
        """Strictly gate all Codex server approval callbacks against host command/file access."""
        ctx = handle.active_ctx
        eff_lang = ctx.lang if ctx is not None else None

        async def _ask(tool_name: str, reason: str, preview: Any) -> bool:
            if ctx is None:
                return False
            try:
                args_str = json.dumps(preview, ensure_ascii=False)[:400]
            except Exception:
                args_str = str(preview)[:400]
            try:
                return await ctx.request_approval(tool_name, reason, args_str)
            except Exception:
                return False

        if method == "item/commandExecution/requestApproval":
            cmd_str = str(params.get("command") or "")
            reason = _t(
                "ai_core.codex.approval_sandbox_cmd",
                lang=eff_lang,
                cmd=cmd_str or _t("ai_core.codex.unknown_cmd", lang=eff_lang),
            )
            approved = await _ask("codex.commandExecution", reason, {"command": cmd_str, "cwd": params.get("cwd")})
            decision = "accept" if approved else "decline"
            await self._send_json(handle, {"jsonrpc": "2.0", "id": rpc_id, "result": {"decision": decision}})
            return

        if method == "execCommandApproval":
            cmd_list = params.get("command") or []
            cmd_str = " ".join(str(x) for x in cmd_list) if isinstance(cmd_list, list) else str(cmd_list)
            reason = _t(
                "ai_core.codex.approval_exec_cmd",
                lang=eff_lang,
                cmd=cmd_str or _t("ai_core.codex.unknown_cmd", lang=eff_lang),
            )
            approved = await _ask("codex.execCommand", reason, {"command": cmd_str, "cwd": params.get("cwd")})
            result = (
                {"decision": "approved"}
                if approved
                else {"decision": {"denied": {"rejection": _t("ai_core.codex.reject_exec_cmd", lang=eff_lang)}}}
            )
            await self._send_json(handle, {"jsonrpc": "2.0", "id": rpc_id, "result": result})
            return

        if method == "item/fileChange/requestApproval":
            reason = str(params.get("reason") or _t("ai_core.codex.approval_file_change", lang=eff_lang))
            approved = await _ask("codex.fileChange", reason, params)
            decision = "accept" if approved else "decline"
            await self._send_json(handle, {"jsonrpc": "2.0", "id": rpc_id, "result": {"decision": decision}})
            return

        if method == "applyPatchApproval":
            reason = str(params.get("reason") or _t("ai_core.codex.approval_apply_patch", lang=eff_lang))
            approved = await _ask("codex.applyPatch", reason, {"files": list((params.get("fileChanges") or {}).keys())})
            result = (
                {"decision": "approved"}
                if approved
                else {"decision": {"denied": {"rejection": _t("ai_core.codex.reject_file_change", lang=eff_lang)}}}
            )
            await self._send_json(handle, {"jsonrpc": "2.0", "id": rpc_id, "result": result})
            return

        if method == "item/permissions/requestApproval":
            reason = str(params.get("reason") or _t("ai_core.codex.approval_permissions", lang=eff_lang))
            approved = await _ask("codex.permissions", reason, params.get("permissions") or {})
            granted = (params.get("permissions") or {}) if approved else {}
            await self._send_json(
                handle,
                {"jsonrpc": "2.0", "id": rpc_id, "result": {"permissions": granted, "scope": "turn"}},
            )
            return

        if method == "mcpServer/elicitation/request":
            server_name = str(params.get("serverName") or "").strip()
            mode = str(params.get("mode") or "").strip().lower()
            message = str(
                params.get("message")
                or _t(
                    "ai_core.codex.approval_mcp_elicitation",
                    lang=eff_lang,
                    server=server_name or "unknown",
                )
            )

            known_tools, mutating_tools = _get_registered_utatan_tool_names()
            utatan_tool = _extract_elicitation_utatan_tool(
                params,
                known_tools,
                handle.active_mcp_calls,
            )
            read_only = bool(ctx.config.read_only_mode) if ctx is not None else False

            # Strictly fail-closed auto-accept whitelist
            is_safe_auto = (
                server_name == "utatan"
                and mode == "form"
                and bool(known_tools)
                and utatan_tool is not None
                and utatan_tool not in _HIGH_RISK_UTATAN_TOOLS
                and not (read_only and utatan_tool in mutating_tools)
            )

            if is_safe_auto:
                approved = True
            else:
                # For read-only violation of a known mutating Utatan tool, deny immediately without prompting
                if read_only and utatan_tool is not None and utatan_tool in mutating_tools:
                    approved = False
                else:
                    label = f"mcp.{server_name or 'unknown'}.{utatan_tool or mode or 'elicitation'}"
                    approved = await _ask(label, message, params)

            elicitation_res: dict[str, Any] = {"action": "accept" if approved else "decline"}
            if approved:
                elicitation_res["content"] = _build_elicitation_accept_content(params)
            await self._send_json(
                handle,
                {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "result": elicitation_res,
                },
            )
            return

        if method == "item/tool/requestUserInput":
            await self._send_json(handle, {"jsonrpc": "2.0", "id": rpc_id, "result": {"answers": {}}})
            return

        logger.warning("Codex sent unhandled server request %s: %s", method, str(params)[:300])
        await self._send_json(
            handle,
            {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "error": {
                    "code": -32601,
                    "message": _t("ai_core.codex.callback_blocked", lang=eff_lang, method=method),
                },
            },
        )

    async def _handle_notification(
        self,
        handle: _CodexSessionHandle,
        method: str,
        params: dict[str, Any],
    ) -> None:
        ctx = handle.active_ctx

        if method == "mcpServer/startupStatus/updated":
            if str(params.get("name") or "") == "utatan":
                status_val = str(params.get("status") or "").lower()
                if status_val == "ready":
                    handle.mcp_startup_error = None
                    handle.mcp_ready_event.set()
                elif status_val in ("failed", "error", "cancelled"):
                    err_txt = str(params.get("error") or params.get("failureReason") or status_val)
                    handle.mcp_startup_error = err_txt
                    logger.warning("Codex utatan MCP startup failed: %s", err_txt)
                    handle.mcp_ready_event.set()
            return

        if method in ("warning", "configWarning"):
            logger.warning("Codex %s: %s", method, str(params)[:300])
            return

        if method == "item/agentMessage/delta":
            delta = str(params.get("delta") or "")
            if delta and ctx is not None:
                handle.turn_text_chunks.append(delta)
                await ctx.emit("assistant_delta", {"delta": delta})
            return

        if method in ("item/reasoning/textDelta", "item/reasoning/summaryTextDelta"):
            delta = str(params.get("delta") or "")
            if delta and ctx is not None:
                await ctx.emit("thought_delta", {"delta": delta})
            return

        if method == "item/started":
            with lang_context(ctx.lang if ctx is not None else None):
                item = params.get("item") if isinstance(params.get("item"), dict) else {}
                itype = item.get("type")
                if itype == "mcpToolCall":
                    cid = str(item.get("id") or "")
                    srv = str(item.get("server") or "").strip()
                    raw_tool = str(item.get("tool") or "").strip()
                    if cid and srv and raw_tool:
                        handle.active_mcp_calls[cid] = (srv, raw_tool)
                    tool_name = _clean_codex_tool_name(raw_tool, srv)
                    title = _get_utatan_tool_title(tool_name) or (
                        f"{srv}:{tool_name}" if srv and srv != "utatan" else tool_name
                    )
                    args_preview = _format_codex_args_preview(
                        item.get("arguments") if "arguments" in item else item.get("input")
                    )
                    if cid:
                        handle.tool_call_meta[cid] = {
                            "tool_name": tool_name,
                            "title": title,
                            "args_preview": args_preview,
                        }
                    if ctx is not None:
                        await ctx.emit(
                            "harness_tool_update",
                            {
                                "tool_call_id": cid,
                                "tool_name": tool_name,
                                "title": title,
                                "status": _normalize_codex_tool_status(item.get("status"), default="running"),
                                "kind": "mcp",
                                "summary": "",
                                "error": None,
                                "args_preview": args_preview,
                            },
                        )
                elif itype == "dynamicToolCall" and ctx is not None:
                    cid = str(item.get("id") or "")
                    ns = str(item.get("namespace") or "").strip()
                    raw_tool = str(item.get("tool") or "").strip()
                    tool_name = _clean_codex_tool_name(raw_tool, ns)
                    title = _get_utatan_tool_title(tool_name) or (
                        f"{ns}:{tool_name}" if ns else tool_name
                    )
                    args_preview = _format_codex_args_preview(
                        item.get("arguments") if "arguments" in item else item.get("input")
                    )
                    if cid:
                        handle.tool_call_meta[cid] = {
                            "tool_name": tool_name,
                            "title": title,
                            "args_preview": args_preview,
                        }
                    await ctx.emit(
                        "harness_tool_update",
                        {
                            "tool_call_id": cid,
                            "tool_name": tool_name,
                            "title": title,
                            "status": _normalize_codex_tool_status(item.get("status"), default="running"),
                            "kind": "tool",
                            "summary": "",
                            "error": None,
                            "args_preview": args_preview,
                        },
                    )
            return

        if method == "item/completed":
            with lang_context(ctx.lang if ctx is not None else None):
                item = params.get("item") if isinstance(params.get("item"), dict) else {}
                itype = item.get("type")
                if itype == "agentMessage":
                    txt = str(item.get("text") or "")
                    if txt:
                        handle.completed_agent_texts.append(txt)
                elif itype == "mcpToolCall":
                    cid = str(item.get("id") or "")
                    if cid:
                        handle.active_mcp_calls.pop(cid, None)
                    cached = handle.tool_call_meta.get(cid, {}) if cid else {}
                    srv = str(item.get("server") or "").strip()
                    raw_tool = str(item.get("tool") or "").strip()
                    tool_name = (
                        _clean_codex_tool_name(raw_tool, srv)
                        if raw_tool
                        else (cached.get("tool_name") or "mcp_tool")
                    )
                    title = cached.get("title") or _get_utatan_tool_title(tool_name) or (
                        f"{srv}:{tool_name}" if srv and srv != "utatan" else tool_name
                    )
                    args_preview = (
                        _format_codex_args_preview(
                            item.get("arguments") if "arguments" in item else item.get("input")
                        )
                        or cached.get("args_preview")
                        or ""
                    )
                    norm_status = _normalize_codex_tool_status(item.get("status"), default="completed")
                    summary_text, err_msg, is_error = _extract_codex_tool_feedback(item, norm_status)
                    if is_error and norm_status != "denied":
                        norm_status = "error"
                    if err_msg:
                        logger.warning(
                            "Codex mcpToolCall %s:%s failed: %s",
                            srv or "mcp",
                            tool_name,
                            err_msg,
                        )
                    if ctx is not None:
                        await ctx.emit(
                            "harness_tool_update",
                            {
                                "tool_call_id": cid,
                                "tool_name": tool_name,
                                "title": title,
                                "status": norm_status,
                                "kind": "mcp",
                                "summary": summary_text,
                                "error": err_msg,
                                "args_preview": args_preview,
                            },
                        )
                elif itype in ("dynamicToolCall", "functionCallOutput") and ctx is not None:
                    cid = str(item.get("id") or "")
                    cached = handle.tool_call_meta.get(cid, {}) if cid else {}
                    ns = str(item.get("namespace") or "").strip()
                    raw_tool = str(item.get("tool") or item.get("name") or "").strip()
                    tool_name = (
                        _clean_codex_tool_name(raw_tool, ns)
                        if raw_tool
                        else (cached.get("tool_name") or "tool")
                    )
                    title = cached.get("title") or _get_utatan_tool_title(tool_name) or (
                        f"{ns}:{tool_name}" if ns else tool_name
                    )
                    args_preview = (
                        _format_codex_args_preview(
                            item.get("arguments") if "arguments" in item else item.get("input")
                        )
                        or cached.get("args_preview")
                        or ""
                    )
                    norm_status = _normalize_codex_tool_status(item.get("status"), default="completed")
                    summary_text, err_msg, is_error = _extract_codex_tool_feedback(item, norm_status)
                    if is_error and norm_status != "denied":
                        norm_status = "error"
                    await ctx.emit(
                        "harness_tool_update",
                        {
                            "tool_call_id": cid,
                            "tool_name": tool_name,
                            "title": title,
                            "status": norm_status,
                            "kind": "tool",
                            "summary": summary_text,
                            "error": err_msg,
                            "args_preview": args_preview,
                        },
                    )
            return

        if method == "item/mcpToolCall/progress" and ctx is not None:
            cid = str(params.get("itemId") or "")
            cached = handle.tool_call_meta.get(cid, {}) if cid else {}
            progress_msg = str(params.get("message") or "").strip()
            await ctx.emit(
                "harness_tool_update",
                {
                    "tool_call_id": cid,
                    "tool_name": cached.get("tool_name") or "mcp_tool",
                    "title": cached.get("title")
                    or cached.get("tool_name")
                    or _t("ai_core.codex.mcp_tool_call_title", lang=ctx.lang),
                    "status": "running",
                    "kind": "mcp",
                    "summary": progress_msg[:240],
                    "error": None,
                    "args_preview": cached.get("args_preview") or "",
                },
            )
            return

        if method == "turn/completed":
            turn = params.get("turn") if isinstance(params.get("turn"), dict) else {}
            fut = handle.turn_done_future
            if fut is not None and not fut.done():
                fut.set_result(turn)
            return

        if method == "error":
            will_retry = bool(params.get("willRetry"))
            err_obj = params.get("error")
            eff_lang = ctx.lang if ctx is not None else None
            err_msg = (
                err_obj.get("message")
                if isinstance(err_obj, dict)
                else str(err_obj or _t("ai_core.codex.exec_error_default", lang=eff_lang))
            )
            if not will_retry:
                fut = handle.turn_done_future
                if fut is not None and not fut.done():
                    fut.set_exception(
                        RuntimeError(_t("ai_core.codex.error", lang=eff_lang, detail=err_msg))
                    )

    def _spawn_tracked_task(self, handle: _CodexSessionHandle, coro: Any) -> None:
        task = asyncio.create_task(coro)
        handle.pending_tasks.add(task)
        task.add_done_callback(handle.pending_tasks.discard)

    async def _reader_loop(self, handle: _CodexSessionHandle) -> None:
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
                    logger.debug("Ignoring non-JSON line from Codex stdout: %s", text[:160])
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
                            fut.set_exception(RuntimeError(_t("ai_core.codex.rpc_error", lang=turn_lang, detail=detail)))
                        else:
                            fut.set_result(msg.get("result") if isinstance(msg.get("result"), dict) else {})
                    continue

                method = str(msg.get("method") or "")
                params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

                if "id" in msg and method:
                    self._spawn_tracked_task(
                        handle, self._handle_server_request(handle, msg["id"], method, params)
                    )
                    continue

                if method:
                    await self._handle_notification(handle, method, params)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Codex reader loop error (%s): %s", handle.session_key, exc)
        finally:
            stderr_hint = " | ".join(handle.stderr_tail) if handle.stderr_tail else ""
            turn_lang = handle.active_ctx.lang if handle.active_ctx is not None else None
            err_msg = (
                _t("ai_core.codex.disconnected_detail", lang=turn_lang, detail=stderr_hint[:240])
                if stderr_hint
                else _t("ai_core.codex.disconnected", lang=turn_lang)
            )
            for fut in list(handle.pending.values()):
                if not fut.done():
                    fut.set_exception(RuntimeError(err_msg))
            if handle.turn_done_future is not None and not handle.turn_done_future.done():
                handle.turn_done_future.set_exception(RuntimeError(err_msg))

    async def _stderr_loop(self, handle: _CodexSessionHandle) -> None:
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

    async def _spawn_and_handshake(
        self,
        exe: str,
        ctx: DriverTurnContext,
        signature: tuple[Any, ...],
        *,
        use_stdio_bridge: bool,
    ) -> _CodexSessionHandle:
        sandbox_dir = get_ai_sandbox_dir()
        argv = self._build_launch_argv(exe, ctx, use_stdio_bridge=use_stdio_bridge)
        internal_token = ctx.config.mcp_token or INTERNAL_MCP_TOKEN
        env = dict(os.environ)
        env["UTATAN_MCP_SOURCE"] = "codex"
        if ctx.config.mcp_http_url:
            env["UTATAN_INTERNAL_MCP_URL"] = ctx.config.mcp_http_url
        if internal_token:
            env["UTATAN_INTERNAL_MCP_TOKEN"] = internal_token

        managed = ManagedSubprocess(
            argv,
            cwd=sandbox_dir,
            env=env,
            name=f"codex-{ctx.session_id[:8]}",
        )
        await managed.start()

        handle = _CodexSessionHandle(
            session_key=ctx.session_id,
            signature=signature,
            managed=managed,
        )
        handle.reader_task = asyncio.create_task(self._reader_loop(handle))
        handle.stderr_task = asyncio.create_task(self._stderr_loop(handle))

        try:
            await self._rpc_call(
                handle,
                "initialize",
                {"clientInfo": {"name": "utatan", "title": "Utatan", "version": "1.0.0"}},
                timeout=25.0,
            )
            await self._send_json(handle, {"jsonrpc": "2.0", "method": "initialized", "params": {}})

            if not use_stdio_bridge:
                try:
                    status_res = await self._rpc_call(handle, "mcpServerStatus/list", {}, timeout=12.0)
                    servers = status_res.get("data") if isinstance(status_res, dict) else None
                    if isinstance(servers, list):
                        utatan_srv = next((s for s in servers if isinstance(s, dict) and s.get("name") == "utatan"), None)
                        if utatan_srv is None:
                            raise RuntimeError(_t("ai_core.codex.http_mcp_missing"))
                        if utatan_srv.get("toolsError"):
                            raise RuntimeError(
                                _t("ai_core.codex.http_mcp_load_failed", detail=utatan_srv.get("toolsError"))
                            )
                except Exception as exc:
                    logger.warning("Codex HTTP MCP probe failed (%s), switching to stdio bridge", exc)
                    raise

            eff_lang = ctx.lang or get_current_lang()
            dev_instructions = get_utatan_system_prompt(eff_lang)
            if ctx.config.read_only_mode:
                dev_instructions += "\n" + _t("ai_core.prompt.codex_readonly_notice", lang=eff_lang)

            thread_params: dict[str, Any] = {
                "cwd": str(sandbox_dir),
                "sandbox": "read-only",
                "approvalPolicy": "on-request",
                "approvalsReviewer": "user",
                "ephemeral": True,
                "developerInstructions": dev_instructions,
            }
            if ctx.config.codex_model and ctx.config.codex_model.strip():
                thread_params["model"] = ctx.config.codex_model.strip()

            thread_res = await self._rpc_call(handle, "thread/start", thread_params, timeout=30.0)
            thread_obj = thread_res.get("thread") if isinstance(thread_res, dict) else {}
            thread_id = str(thread_obj.get("id") or "") if isinstance(thread_obj, dict) else ""
            if not thread_id:
                raise RuntimeError(_t("ai_core.codex.no_thread_id"))
            handle.thread_id = thread_id
            handle.thread_lang = eff_lang

            try:
                await asyncio.wait_for(handle.mcp_ready_event.wait(), timeout=8.0)
            except asyncio.TimeoutError:
                logger.debug("Timed out waiting for Codex utatan mcpServer/startupStatus/updated")
            if handle.mcp_startup_error:
                raise RuntimeError(
                    _t("ai_core.codex.mcp_startup_failed", detail=handle.mcp_startup_error)
                )

            handle.initialized = True
            return handle
        except Exception:
            await self._dispose_handle(handle)
            raise

    async def _fetch_models_on_handle(
        self,
        handle: _CodexSessionHandle,
    ) -> tuple[list[dict[str, Any]], str]:
        all_raw: list[Any] = []
        cursor: Optional[str] = None
        for _ in range(5):
            params: dict[str, Any] = {"cursor": cursor} if cursor else {}
            res = await self._rpc_call(handle, "model/list", params, timeout=_MODELS_PROBE_TIMEOUT_SEC)
            data = res.get("data") if isinstance(res, dict) else None
            if isinstance(data, list):
                all_raw.extend(data)
            next_cur = res.get("nextCursor") if isinstance(res, dict) else None
            if isinstance(next_cur, str) and next_cur.strip():
                cursor = next_cur.strip()
            else:
                break
        models, default_model = _parse_codex_model_list(all_raw)
        if default_model and not handle.default_model:
            handle.default_model = default_model
        return models, default_model

    async def _probe_models_subprocess(
        self,
        exe: str,
    ) -> tuple[list[dict[str, Any]], str]:
        """Run a lightweight zero-token initialize + model/list probe against codex app-server."""
        sandbox_dir = get_ai_sandbox_dir()
        argv = build_safe_subprocess_argv(
            exe,
            (
                "app-server",
                "--stdio",
                "-c",
                'sandbox_mode="read-only"',
                "-c",
                'approval_policy="on-request"',
            ),
        )
        managed = ManagedSubprocess(
            argv,
            cwd=sandbox_dir,
            env=dict(os.environ),
            name="codex-probe",
        )
        await managed.start()
        handle = _CodexSessionHandle(
            session_key="probe_codex",
            signature=(exe,),
            managed=managed,
        )
        handle.reader_task = asyncio.create_task(self._reader_loop(handle))
        handle.stderr_task = asyncio.create_task(self._stderr_loop(handle))
        try:
            async def _handshake() -> tuple[list[dict[str, Any]], str]:
                await self._rpc_call(
                    handle,
                    "initialize",
                    {"clientInfo": {"name": "utatan", "title": "Utatan", "version": "1.0.0"}},
                    timeout=_MODELS_PROBE_TIMEOUT_SEC,
                )
                await self._send_json(handle, {"jsonrpc": "2.0", "method": "initialized", "params": {}})
                return await self._fetch_models_on_handle(handle)

            models, default_model = await asyncio.wait_for(
                _handshake(),
                timeout=_MODELS_PROBE_TIMEOUT_SEC,
            )
            self._models_cache[exe] = (
                time.monotonic(),
                [dict(m) for m in models],
                default_model,
            )
            return models, default_model
        finally:
            await self._dispose_handle(handle)

    async def list_models(
        self,
        cfg: DriverConfig,
        *,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Fetch Codex models via active app-server handle or lightweight zero-token probe."""
        configured_model = (cfg.codex_model or "").strip()

        def _fallback_payload(error: Optional[str]) -> dict[str, Any]:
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
                "driver": "codex",
                "current_model": configured_model,
                "default_model": "",
                "models": models,
                "source": "fallback",
                "error": error,
            }

        try:
            exe = self._resolve_codex_exe_from_config(cfg)
        except Exception as exc:
            return _fallback_payload(str(exc))

        now = time.monotonic()
        if not force_refresh:
            cached = self._models_cache.get(exe)
            if cached is not None and (now - cached[0]) < _MODELS_CACHE_TTL_SEC:
                _, cached_models, cached_default = cached
                return {
                    "driver": "codex",
                    "current_model": configured_model or cached_default,
                    "default_model": cached_default,
                    "models": [dict(m) for m in cached_models],
                    "source": "live",
                    "error": None,
                }

        # 1. Reuse active live app-server session if running for the same Codex binary
        active_handle: Optional[_CodexSessionHandle] = None
        async with self._lock:
            for handle in self._sessions.values():
                if (
                    handle.managed.is_running
                    and handle.initialized
                    and len(handle.signature) >= 1
                    and handle.signature[0] == exe
                ):
                    active_handle = handle
                    break

        if active_handle is not None:
            try:
                models, default_model = await asyncio.wait_for(
                    self._fetch_models_on_handle(active_handle),
                    timeout=_MODELS_PROBE_TIMEOUT_SEC,
                )
                self._models_cache[exe] = (
                    time.monotonic(),
                    [dict(m) for m in models],
                    default_model,
                )
                return {
                    "driver": "codex",
                    "current_model": configured_model or default_model,
                    "default_model": default_model,
                    "models": [dict(m) for m in models],
                    "source": "live",
                    "error": None,
                }
            except Exception as exc:
                logger.debug("Active Codex session model/list failed (%s); falling back to probe", exc)

        # 2. Deduplicated lightweight zero-token probe
        async with self._models_lock:
            task = self._models_probe_tasks.get(exe)
            if task is None or task.done():
                task = asyncio.create_task(self._probe_models_subprocess(exe))
                self._models_probe_tasks[exe] = task

                def _on_probe_done(done_task: asyncio.Task[Any], key: str = exe) -> None:
                    if self._models_probe_tasks.get(key) is done_task:
                        self._models_probe_tasks.pop(key, None)
                    if not done_task.cancelled():
                        try:
                            done_task.exception()
                        except Exception:
                            pass

                task.add_done_callback(_on_probe_done)

        try:
            models, default_model = await asyncio.shield(task)
            return {
                "driver": "codex",
                "current_model": configured_model or default_model,
                "default_model": default_model,
                "models": [dict(m) for m in models],
                "source": "live",
                "error": None,
            }
        except Exception as exc:
            logger.warning("Codex list_models probe failed: %s", exc)
            return _fallback_payload(str(exc) or _t("ai_core.codex.models_probe_failed"))
        finally:
            async with self._models_lock:
                if self._models_probe_tasks.get(exe) is task and task.done():
                    self._models_probe_tasks.pop(exe, None)

    async def _ensure_session(self, ctx: DriverTurnContext) -> _CodexSessionHandle:
        exe = self._resolve_codex_exe(ctx)
        internal_token = ctx.config.mcp_token or INTERNAL_MCP_TOKEN
        # Exclude codex_model from signature so switching models reuses existing thread_id in place
        signature = (
            exe,
            ctx.config.mcp_http_url,
            internal_token,
            ctx.config.read_only_mode,
        )
        async with self._lock:
            self._closing_all = False
            existing = self._sessions.get(ctx.session_id)
            if (
                existing is not None
                and existing.managed.is_running
                and existing.initialized
                and existing.signature == signature
            ):
                return existing
            if existing is not None:
                await self._dispose_handle(existing)
                self._sessions.pop(ctx.session_id, None)
            start_epoch = self._session_epoch.get(ctx.session_id, 0) + 1
            self._session_epoch[ctx.session_id] = start_epoch

        try:
            handle = await self._spawn_and_handshake(exe, ctx, signature, use_stdio_bridge=False)
        except Exception as first_err:
            logger.warning("Codex HTTP MCP startup failed (%s); retrying with stdio MCP bridge", first_err)
            handle = await self._spawn_and_handshake(exe, ctx, signature, use_stdio_bridge=True)

        handle.current_model = (ctx.config.codex_model or "").strip()
        cached_models = self._models_cache.get(exe)
        if cached_models is not None and cached_models[2]:
            handle.default_model = cached_models[2]

        should_dispose = False
        async with self._lock:
            if self._closing_all or self._session_epoch.get(ctx.session_id) != start_epoch:
                should_dispose = True
            else:
                self._sessions[ctx.session_id] = handle

        if should_dispose:
            await self._dispose_handle(handle)
            raise asyncio.CancelledError(_t("ai_core.codex.closed_during_handshake"))

        return handle

    async def _dispose_handle(self, handle: _CodexSessionHandle) -> None:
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

    async def run_turn(self, ctx: DriverTurnContext) -> str:
        handle = await self._ensure_session(ctx)
        loop = asyncio.get_running_loop()
        handle.active_ctx = ctx
        handle.turn_text_chunks = []
        handle.completed_agent_texts = []
        handle.active_mcp_calls.clear()
        handle.tool_call_meta.clear()
        handle.turn_done_future = loop.create_future()

        eff_lang = ctx.lang or get_current_lang()
        prompt_parts: list[str] = []
        if handle.thread_lang and handle.thread_lang != eff_lang:
            prompt_parts.append(_t("ai_core.prompt.reply_lang_hint", lang=eff_lang))
            handle.thread_lang = eff_lang
        if ctx.context_summary:
            prompt_parts.append(
                f"{_t('ai_core.prompt.active_project_header', lang=eff_lang)}\n{ctx.context_summary}"
            )
        prompt_parts.append(ctx.user_message)
        full_input = "\n\n".join(prompt_parts)

        turn_params: dict[str, Any] = {
            "threadId": handle.thread_id,
            "input": [{"type": "text", "text": full_input}],
            "approvalPolicy": "on-request",
            "approvalsReviewer": "user",
            "sandboxPolicy": {"type": "readOnly", "networkAccess": False},
        }
        wanted_model = (ctx.config.codex_model or "").strip()
        if wanted_model:
            turn_params["model"] = wanted_model
            handle.current_model = wanted_model
        else:
            default_fallback = handle.default_model
            if not default_fallback and handle.signature:
                cached = self._models_cache.get(str(handle.signature[0]))
                if cached is not None:
                    default_fallback = cached[2]
            if handle.current_model and default_fallback and handle.current_model != default_fallback:
                turn_params["model"] = default_fallback
                handle.current_model = default_fallback

        try:
            start_res = await self._rpc_call(handle, "turn/start", turn_params, timeout=30.0)
            turn_obj = start_res.get("turn") if isinstance(start_res, dict) else {}
            handle.active_turn_id = str(turn_obj.get("id") or "") if isinstance(turn_obj, dict) else ""

            cancel_task = asyncio.create_task(ctx.cancel_event.wait())
            started_at = time.monotonic()
            handle.last_activity_at = started_at
            try:
                while True:
                    now = time.monotonic()
                    idle_elapsed = now - handle.last_activity_at
                    total_elapsed = now - started_at
                    if idle_elapsed >= _TURN_IDLE_TIMEOUT_SEC:
                        await self.cancel_session(ctx.session_id)
                        raise asyncio.TimeoutError(
                            _t("ai_core.codex.idle_timeout", seconds=int(_TURN_IDLE_TIMEOUT_SEC))
                        )
                    if total_elapsed >= _TURN_MAX_TOTAL_TIMEOUT_SEC:
                        await self.cancel_session(ctx.session_id)
                        raise asyncio.TimeoutError(
                            _t(
                                "ai_core.codex.max_total_timeout",
                                minutes=max(1, int(_TURN_MAX_TOTAL_TIMEOUT_SEC // 60)),
                            )
                        )
                    slice_timeout = min(
                        _TURN_POLL_SLICE_SEC,
                        max(0.05, _TURN_IDLE_TIMEOUT_SEC - idle_elapsed),
                        max(0.05, _TURN_MAX_TOTAL_TIMEOUT_SEC - total_elapsed),
                    )
                    done, _ = await asyncio.wait(
                        {handle.turn_done_future, cancel_task},
                        timeout=slice_timeout,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if cancel_task in done:
                        await self.cancel_session(ctx.session_id)
                        raise asyncio.CancelledError(_t("ai_core.codex.cancelled"))
                    if handle.turn_done_future in done:
                        turn_result = handle.turn_done_future.result()
                        break
            finally:
                if not cancel_task.done():
                    cancel_task.cancel()
                    try:
                        await cancel_task
                    except asyncio.CancelledError:
                        pass

            status = str(turn_result.get("status") or "") if isinstance(turn_result, dict) else ""
            if status == "interrupted":
                raise asyncio.CancelledError(_t("ai_core.codex.turn_interrupted"))
            if status == "failed":
                err_obj = turn_result.get("error") if isinstance(turn_result, dict) else None
                msg = (
                    err_obj.get("message")
                    if isinstance(err_obj, dict)
                    else str(err_obj or _t("ai_core.codex.turn_failed_default"))
                )
                raise RuntimeError(_t("ai_core.codex.turn_failed", detail=msg))

            text = "".join(handle.turn_text_chunks)
            if not text and handle.completed_agent_texts:
                text = "\n".join(handle.completed_agent_texts)
                await ctx.emit("assistant_delta", {"delta": text})
            return text
        finally:
            handle.active_ctx = None
            handle.active_turn_id = ""
            handle.turn_done_future = None
            handle.active_mcp_calls.clear()
            handle.tool_call_meta.clear()

    async def cancel_session(self, session_id: str) -> None:
        async with self._lock:
            handle = self._sessions.get(session_id)
        if (
            handle is not None
            and handle.managed.is_running
            and handle.thread_id
            and handle.active_turn_id
        ):
            try:
                await asyncio.wait_for(
                    self._rpc_call(
                        handle,
                        "turn/interrupt",
                        {"threadId": handle.thread_id, "turnId": handle.active_turn_id},
                        timeout=2.0,
                    ),
                    timeout=2.5,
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
