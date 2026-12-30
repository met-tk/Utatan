"""Native Codex CLI (`codex app-server`) JSON-RPC 2.0 over stdio driver."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from app.ai.drivers.base import BaseAiDriver, DriverTurnContext, UTATAN_SYSTEM_PROMPT
from app.ai.process_guard import (
    ManagedSubprocess,
    build_safe_subprocess_argv,
    detect_local_harnesses,
    get_ai_sandbox_dir,
    get_stdio_mcp_bridge_command,
)
from app.ai.schemas import INTERNAL_MCP_TOKEN
from app.core.security import reject_network_or_device_path

logger = logging.getLogger("utatan.ai.codex_driver")

_HIGH_RISK_UTATAN_TOOLS = frozenset({"request_user_save"})
_MAX_RPC_LINE_BYTES = 32 * 1024 * 1024  # 32 MiB ceiling per JSON-RPC line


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
                raise ValueError(f"Codex JSON-RPC 单行响应超过安全上限 ({max_bytes} 字节)")
            chunks.append(part)
            return b"".join(chunks)
        except asyncio.IncompleteReadError as exc:
            if exc.partial:
                total += len(exc.partial)
                if total > max_bytes:
                    raise ValueError(f"Codex JSON-RPC 单行响应超过安全上限 ({max_bytes} 字节)") from exc
                chunks.append(exc.partial)
            return b"".join(chunks)
        except asyncio.LimitOverrunError as exc:
            if total + exc.consumed > max_bytes:
                raise ValueError(f"Codex JSON-RPC 单行响应超过安全上限 ({max_bytes} 字节)") from exc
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


class CodexDriver(BaseAiDriver):
    """Persistent Codex App-Server driver with isolated sandbox and session-scoped Utatan MCP injection."""

    driver_id = "codex"

    def __init__(self) -> None:
        self._sessions: dict[str, _CodexSessionHandle] = {}
        self._session_epoch: dict[str, int] = {}
        self._closing_all: bool = False
        self._lock = asyncio.Lock()

    def _resolve_codex_exe(self, ctx: DriverTurnContext) -> str:
        override = (ctx.config.codex_path or "").strip()
        if override:
            reject_network_or_device_path(override)
        detected = detect_local_harnesses({"codex": override} if override else None)
        info = detected.get("codex") or {}
        exe = info.get("path") or override
        clean_exe = exe.strip().strip('"').strip("'").strip() if exe else ""
        if not clean_exe or not Path(clean_exe).is_file():
            raise RuntimeError("未检测到本机 Codex CLI (codex.exe)，请在设置中安装或指定路径")
        reject_network_or_device_path(clean_exe)
        return clean_exe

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
            raise RuntimeError("Codex App-Server 子进程已退出，无法发送消息")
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
            reason = f"Codex 请求在沙盒中执行系统命令：{cmd_str or '(未知命令)'}"
            approved = await _ask("codex.commandExecution", reason, {"command": cmd_str, "cwd": params.get("cwd")})
            decision = "accept" if approved else "decline"
            await self._send_json(handle, {"jsonrpc": "2.0", "id": rpc_id, "result": {"decision": decision}})
            return

        if method == "execCommandApproval":
            cmd_list = params.get("command") or []
            cmd_str = " ".join(str(x) for x in cmd_list) if isinstance(cmd_list, list) else str(cmd_list)
            reason = f"Codex 请求执行系统命令：{cmd_str or '(未知命令)'}"
            approved = await _ask("codex.execCommand", reason, {"command": cmd_str, "cwd": params.get("cwd")})
            result = (
                {"decision": "approved"}
                if approved
                else {"decision": {"denied": {"rejection": "用户拒绝在 Utatan 沙盒外执行系统命令"}}}
            )
            await self._send_json(handle, {"jsonrpc": "2.0", "id": rpc_id, "result": result})
            return

        if method == "item/fileChange/requestApproval":
            reason = str(params.get("reason") or "Codex 请求直接修改磁盘文件")
            approved = await _ask("codex.fileChange", reason, params)
            decision = "accept" if approved else "decline"
            await self._send_json(handle, {"jsonrpc": "2.0", "id": rpc_id, "result": {"decision": decision}})
            return

        if method == "applyPatchApproval":
            reason = str(params.get("reason") or "Codex 请求直接应用磁盘文件补丁")
            approved = await _ask("codex.applyPatch", reason, {"files": list((params.get("fileChanges") or {}).keys())})
            result = (
                {"decision": "approved"}
                if approved
                else {"decision": {"denied": {"rejection": "用户拒绝直接修改磁盘文件"}}}
            )
            await self._send_json(handle, {"jsonrpc": "2.0", "id": rpc_id, "result": result})
            return

        if method == "item/permissions/requestApproval":
            reason = str(params.get("reason") or "Codex 请求提升文件系统或网络权限")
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
            message = str(params.get("message") or f"MCP 服务 {server_name or 'unknown'} 请求确认")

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
                "error": {"code": -32601, "message": f"Utatan Codex 客户端拒绝未授权的回调请求: {method}"},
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
            item = params.get("item") if isinstance(params.get("item"), dict) else {}
            itype = item.get("type")
            if itype == "mcpToolCall":
                cid = str(item.get("id") or "")
                srv = str(item.get("server") or "").strip()
                tname = str(item.get("tool") or "").strip()
                if cid and srv and tname:
                    handle.active_mcp_calls[cid] = (srv, tname)
                if ctx is not None:
                    await ctx.emit(
                        "harness_tool_update",
                        {
                            "tool_call_id": cid,
                            "title": f"{srv or 'mcp'}:{tname}",
                            "status": str(item.get("status") or "running"),
                            "kind": "mcp",
                        },
                    )
            elif itype == "dynamicToolCall" and ctx is not None:
                await ctx.emit(
                    "harness_tool_update",
                    {
                        "tool_call_id": str(item.get("id") or ""),
                        "title": f"{item.get('namespace') or 'tool'}:{item.get('tool') or ''}",
                        "status": str(item.get("status") or "running"),
                        "kind": "tool",
                    },
                )
            return

        if method == "item/completed":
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
                err_obj = item.get("error")
                err_msg = err_obj.get("message") if isinstance(err_obj, dict) else (str(err_obj) if err_obj else "")
                if err_msg:
                    logger.warning(
                        "Codex mcpToolCall %s:%s failed: %s",
                        item.get("server"),
                        item.get("tool"),
                        err_msg,
                    )
                if ctx is not None:
                    await ctx.emit(
                        "harness_tool_update",
                        {
                            "tool_call_id": cid,
                            "title": f"{item.get('server') or 'mcp'}:{item.get('tool') or ''}",
                            "status": "error" if err_msg else str(item.get("status") or "completed"),
                            "kind": "mcp",
                            "error": err_msg or None,
                        },
                    )
            elif itype in ("dynamicToolCall", "functionCallOutput") and ctx is not None:
                tool_label = (
                    f"{item.get('namespace') or 'tool'}:{item.get('tool') or item.get('name') or ''}"
                )
                await ctx.emit(
                    "harness_tool_update",
                    {
                        "tool_call_id": str(item.get("id") or ""),
                        "title": tool_label,
                        "status": str(item.get("status") or "completed"),
                        "kind": "tool",
                    },
                )
            return

        if method == "item/mcpToolCall/progress" and ctx is not None:
            await ctx.emit(
                "harness_tool_update",
                {
                    "tool_call_id": str(params.get("itemId") or ""),
                    "title": str(params.get("message") or ""),
                    "status": "running",
                    "kind": "mcp",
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
            err_msg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj or "Codex 执行异常")
            if not will_retry:
                fut = handle.turn_done_future
                if fut is not None and not fut.done():
                    fut.set_exception(RuntimeError(f"Codex 错误：{err_msg}"))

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

                if "id" in msg and "method" not in msg:
                    rpc_id = msg.get("id")
                    fut = handle.pending.get(rpc_id)
                    if fut is not None and not fut.done():
                        if "error" in msg and msg["error"] is not None:
                            err = msg["error"]
                            detail = err.get("message") if isinstance(err, dict) else str(err)
                            fut.set_exception(RuntimeError(f"Codex RPC 错误：{detail}"))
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
            err_msg = f"Codex App-Server 进程已断开{('：' + stderr_hint[:240]) if stderr_hint else ''}"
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
                            raise RuntimeError("Codex 未加载 utatan HTTP MCP 配置")
                        if utatan_srv.get("toolsError"):
                            raise RuntimeError(f"Codex HTTP MCP 加载失败: {utatan_srv.get('toolsError')}")
                except Exception as exc:
                    logger.warning("Codex HTTP MCP probe failed (%s), switching to stdio bridge", exc)
                    raise

            dev_instructions = UTATAN_SYSTEM_PROMPT
            if ctx.config.read_only_mode:
                dev_instructions += "\n【只读保护模式已开启】：仅允许调用只读查询类 MCP 工具，禁止修改工程。"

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
                raise RuntimeError("Codex thread/start 未返回有效 thread.id")
            handle.thread_id = thread_id

            try:
                await asyncio.wait_for(handle.mcp_ready_event.wait(), timeout=8.0)
            except asyncio.TimeoutError:
                logger.debug("Timed out waiting for Codex utatan mcpServer/startupStatus/updated")
            if handle.mcp_startup_error:
                raise RuntimeError(f"Codex 线程内 utatan MCP 启动失败: {handle.mcp_startup_error}")

            handle.initialized = True
            return handle
        except Exception:
            await self._dispose_handle(handle)
            raise

    async def _ensure_session(self, ctx: DriverTurnContext) -> _CodexSessionHandle:
        exe = self._resolve_codex_exe(ctx)
        internal_token = ctx.config.mcp_token or INTERNAL_MCP_TOKEN
        signature = (
            exe,
            ctx.config.mcp_http_url,
            internal_token,
            ctx.config.codex_model,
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

        should_dispose = False
        async with self._lock:
            if self._closing_all or self._session_epoch.get(ctx.session_id) != start_epoch:
                should_dispose = True
            else:
                self._sessions[ctx.session_id] = handle

        if should_dispose:
            await self._dispose_handle(handle)
            raise asyncio.CancelledError("Codex 会话在握手期间已被关闭")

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
        handle.turn_done_future = loop.create_future()

        prompt_parts: list[str] = []
        if ctx.context_summary:
            prompt_parts.append(f"[当前活跃工程状态]\n{ctx.context_summary}")
        prompt_parts.append(ctx.user_message)
        full_input = "\n\n".join(prompt_parts)

        turn_params: dict[str, Any] = {
            "threadId": handle.thread_id,
            "input": [{"type": "text", "text": full_input}],
            "approvalPolicy": "on-request",
            "approvalsReviewer": "user",
            "sandboxPolicy": {"type": "readOnly", "networkAccess": False},
        }
        if ctx.config.codex_model and ctx.config.codex_model.strip():
            turn_params["model"] = ctx.config.codex_model.strip()

        try:
            start_res = await self._rpc_call(handle, "turn/start", turn_params, timeout=30.0)
            turn_obj = start_res.get("turn") if isinstance(start_res, dict) else {}
            handle.active_turn_id = str(turn_obj.get("id") or "") if isinstance(turn_obj, dict) else ""

            cancel_task = asyncio.create_task(ctx.cancel_event.wait())
            try:
                done, _ = await asyncio.wait(
                    {handle.turn_done_future, cancel_task},
                    timeout=300.0,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if cancel_task in done:
                    await self.cancel_session(ctx.session_id)
                    raise asyncio.CancelledError("Codex 对话已被用户中断")
                if handle.turn_done_future not in done:
                    await self.cancel_session(ctx.session_id)
                    raise asyncio.TimeoutError("Codex 响应超时 (300s)")
                turn_result = handle.turn_done_future.result()
            finally:
                if not cancel_task.done():
                    cancel_task.cancel()
                    try:
                        await cancel_task
                    except asyncio.CancelledError:
                        pass

            status = str(turn_result.get("status") or "") if isinstance(turn_result, dict) else ""
            if status == "interrupted":
                raise asyncio.CancelledError("Codex 轮次已中断")
            if status == "failed":
                err_obj = turn_result.get("error") if isinstance(turn_result, dict) else None
                msg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj or "执行失败")
                raise RuntimeError(f"Codex 轮次失败：{msg}")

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
                await self._rpc_call(
                    handle,
                    "turn/interrupt",
                    {"threadId": handle.thread_id, "turnId": handle.active_turn_id},
                    timeout=5.0,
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
        async with self._lock:
            self._closing_all = True
            for sid in list(self._session_epoch.keys()):
                self._session_epoch[sid] = self._session_epoch.get(sid, 0) + 1
            handles = list(self._sessions.values())
            self._sessions.clear()
        for h in handles:
            await self._dispose_handle(h)
