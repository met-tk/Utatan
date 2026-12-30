"""Agent Client Protocol (ACP) JSON-RPC 2.0 over stdio driver (Antigravity `agy acp` & custom ACP)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shlex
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
                raise ValueError(f"ACP JSON-RPC 单行响应超过安全上限 ({max_bytes} 字节)")
            chunks.append(part)
            return b"".join(chunks)
        except asyncio.IncompleteReadError as exc:
            if exc.partial:
                total += len(exc.partial)
                if total > max_bytes:
                    raise ValueError(f"ACP JSON-RPC 单行响应超过安全上限 ({max_bytes} 字节)") from exc
                chunks.append(exc.partial)
            return b"".join(chunks)
        except asyncio.LimitOverrunError as exc:
            if total + exc.consumed > max_bytes:
                raise ValueError(f"ACP JSON-RPC 单行响应超过安全上限 ({max_bytes} 字节)") from exc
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


class AcpDriver(BaseAiDriver):
    """Persistent Agent Client Protocol (ACP) driver for Antigravity (`agy`) and generic ACP CLIs."""

    def __init__(self, *, mode: str = "antigravity") -> None:
        self.mode = mode
        self.driver_id = mode
        self._sessions: dict[str, _AcpSessionHandle] = {}
        self._session_epoch: dict[str, int] = {}
        self._closing_all: bool = False
        self._lock = asyncio.Lock()

    def _resolve_command(self, ctx: DriverTurnContext) -> list[str]:
        cfg = ctx.config
        if self.mode == "antigravity":
            override = (cfg.antigravity_path or "").strip()
            if override:
                reject_network_or_device_path(override)
            detected = detect_local_harnesses({"antigravity": override} if override else None)
            info = detected.get("antigravity") or {}
            exe = info.get("path") or override
            clean_exe = exe.strip().strip('"').strip("'").strip() if exe else ""
            if not clean_exe or not Path(clean_exe).is_file():
                raise RuntimeError("未检测到本机 Antigravity CLI (agy)，请在设置中安装或指定 agy.exe 路径")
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
                raise RuntimeError("未配置自定义 ACP 启动命令，请在设置中填写可执行文件与参数")
            raw_cmd = exe

        if cfg.acp_args:
            reject_network_or_device_path(raw_cmd)
            clean_exe = raw_cmd.strip().strip('"').strip("'").strip()
            reject_network_or_device_path(clean_exe)
            return build_safe_subprocess_argv(clean_exe, [str(a) for a in cfg.acp_args])

        raw_tokens = shlex.split(raw_cmd, posix=(os.name != "nt"))
        if not raw_tokens:
            raise RuntimeError("自定义 ACP 启动命令为空")
        cleaned_tokens = [tok.strip().strip('"').strip("'") for tok in raw_tokens]
        first_exe = cleaned_tokens[0].strip()
        reject_network_or_device_path(first_exe)
        return build_safe_subprocess_argv(first_exe, cleaned_tokens[1:])

    async def _send_json(self, handle: _AcpSessionHandle, obj: dict[str, Any]) -> None:
        proc = handle.managed.process
        if proc is None or proc.stdin is None or proc.returncode is not None:
            raise RuntimeError("ACP 子进程已退出，无法发送消息")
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
        cancel_event: Optional[asyncio.Event] = None,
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
            if cancel_event is None:
                return await asyncio.wait_for(fut, timeout=timeout)

            cancel_task = asyncio.create_task(cancel_event.wait())
            try:
                done, _ = await asyncio.wait(
                    {fut, cancel_task},
                    timeout=timeout,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if cancel_task in done:
                    if handle.acp_session_id:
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
                    raise asyncio.CancelledError("ACP 对话已被用户中断")
                if fut in done:
                    return fut.result()
                raise asyncio.TimeoutError(f"ACP 请求 {method} 超时 ({timeout}s)")
            finally:
                if not cancel_task.done():
                    cancel_task.cancel()
                    try:
                        await cancel_task
                    except asyncio.CancelledError:
                        pass
        finally:
            handle.pending.pop(rpc_id, None)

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
            reason = (
                f"ACP Agent 请求执行受限操作（{raw_title or raw_name}，类型：{tool_kind or '未分类'}）。"
                f"{(' ' + description) if description else ''}"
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
            await ctx.emit(
                "harness_tool_update",
                {
                    "tool_call_id": str(update.get("toolCallId") or ""),
                    "title": str(update.get("title") or ""),
                    "status": str(update.get("status") or ("running" if kind == "tool_call" else "")),
                    "kind": str(update.get("kind") or ""),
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

                if "id" in msg and "method" not in msg:
                    rpc_id = msg.get("id")
                    fut = handle.pending.get(rpc_id)
                    if fut is not None and not fut.done():
                        if "error" in msg and msg["error"] is not None:
                            err = msg["error"]
                            detail = err.get("message") if isinstance(err, dict) else str(err)
                            fut.set_exception(RuntimeError(f"ACP 错误：{detail}"))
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
                        await self._send_json(
                            handle,
                            {
                                "jsonrpc": "2.0",
                                "id": rpc_id,
                                "error": {
                                    "code": -32601,
                                    "message": f"Utatan ACP 客户端出于沙盒安全策略未开放 {method} 回调",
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
            err_msg = f"ACP 子进程连接已断开{('：' + stderr_hint[:240]) if stderr_hint else ''}"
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

    async def _ensure_session(self, ctx: DriverTurnContext) -> _AcpSessionHandle:
        argv = self._resolve_command(ctx)
        internal_token = ctx.config.mcp_token or INTERNAL_MCP_TOKEN
        signature = (
            self.mode,
            tuple(argv),
            ctx.config.mcp_http_url,
            internal_token,
            ctx.config.antigravity_model,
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
                raise RuntimeError("ACP session/new 未返回有效的 sessionId")
            handle.acp_session_id = acp_sid

            wanted_model = (ctx.config.antigravity_model or "").strip() if self.mode == "antigravity" else ""
            if wanted_model:
                try:
                    await self._rpc_call(
                        handle,
                        "session/set_model",
                        {"sessionId": acp_sid, "modelId": wanted_model},
                        timeout=10.0,
                    )
                except Exception as exc:
                    logger.debug("Optional ACP session/set_model skipped: %s", exc)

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
            raise asyncio.CancelledError("ACP 会话在握手期间已被关闭")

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
        parts: list[str] = []
        if handle.prompt_count == 0:
            parts.append(f"[Utatan 系统规则]\n{UTATAN_SYSTEM_PROMPT}")
            if ctx.config.read_only_mode:
                parts.append("[只读保护模式已开启：仅允许只读查询类 MCP 工具，禁止修改工程。]")
        if ctx.context_summary:
            parts.append(f"[当前活跃工程状态]\n{ctx.context_summary}")
        parts.append(f"[用户指令]\n{ctx.user_message}")
        return "\n\n".join(parts)

    async def run_turn(self, ctx: DriverTurnContext) -> str:
        handle = await self._ensure_session(ctx)
        handle.active_ctx = ctx
        handle.turn_text_chunks = []
        prompt_text = self._build_prompt_text(handle, ctx)

        try:
            await self._rpc_call(
                handle,
                "session/prompt",
                {
                    "sessionId": handle.acp_session_id,
                    "prompt": [{"type": "text", "text": prompt_text}],
                },
                timeout=300.0,
                cancel_event=ctx.cancel_event,
            )
            handle.prompt_count += 1
            return "".join(handle.turn_text_chunks)
        finally:
            handle.active_ctx = None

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
        async with self._lock:
            self._closing_all = True
            for sid in list(self._session_epoch.keys()):
                self._session_epoch[sid] = self._session_epoch.get(sid, 0) + 1
            handles = list(self._sessions.values())
            self._sessions.clear()
        for h in handles:
            await self._dispose_handle(h)
