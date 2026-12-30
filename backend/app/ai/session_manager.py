"""Unified AI session manager, configuration store, SSE hub, approval queue, and turn coordinator."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shlex
import stat
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from app.adapters.in_place_patcher import atomic_write_bytes
from app.ai.drivers.acp_driver import AcpDriver
from app.ai.drivers.api_driver import ApiDriver
from app.ai.drivers.base import BaseAiDriver, DriverConfig, DriverTurnContext
from app.ai.drivers.codex_driver import CodexDriver
from app.ai.process_guard import (
    build_safe_subprocess_argv,
    detect_local_harnesses,
    get_stdio_mcp_bridge_command,
    terminate_all_managed_processes,
)
from app.ai.schemas import (
    AiEvent,
    DriverId,
    INTERNAL_MCP_TOKEN,
    MCP_SESSION_TOKEN,
    PendingApproval,
    ToolExecutionContext,
    ToolExecutionRecord,
    get_mcp_http_url,
    get_server_port,
)
from app.ai.secret_store import delete_secret, get_secret_status, load_secret, mask_secret, save_secret
from app.ai.workspace_store import live_workspace
from app.core.runtime_paths import get_session_data_dir
from app.core.security import (
    assert_safe_llm_base_url,
    is_reparse_or_symlink,
    reject_network_or_device_path,
)

logger = logging.getLogger("utatan.ai.session_manager")

_CONFIG_FILENAME = "ai_config.json"
_MAX_CONFIG_BYTES = 128 * 1024
_MAX_SESSIONS = 32
_MAX_MESSAGES_PER_SESSION = 200
_MAX_SSE_QUEUE_SIZE = 512
_APPROVAL_TIMEOUT_SEC = 180.0

_VALID_DRIVERS: frozenset[str] = frozenset({"api", "antigravity", "codex", "acp"})
_VALID_PROTOCOLS: frozenset[str] = frozenset({"openai_compat", "anthropic", "gemini"})


def _default_config_dict() -> dict[str, Any]:
    return {
        "active_driver": "api",
        "api": {
            "protocol": "openai_compat",
            "base_url": "https://api.openai.com/v1",
            "model": "gpt-4o-mini",
            "temperature": 0.4,
            "max_tokens": 4096,
        },
        "antigravity_path": "",
        "antigravity_model": "",
        "codex_path": "",
        "codex_model": "",
        "acp": {
            "command": "",
            "args": [],
        },
        "external_mcp_enabled": True,
        "read_only_mode": False,
    }


def _is_safe_dir(path: Path) -> bool:
    if not os.path.lexists(path):
        return False
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and not is_reparse_or_symlink(path)


def _is_safe_regular_or_absent(path: Path) -> bool:
    if not os.path.lexists(path):
        return True
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and not is_reparse_or_symlink(path) and info.st_nlink == 1


def _has_safe_ancestors(path: Path) -> bool:
    cur = path.parent
    while cur != cur.parent:
        if os.path.lexists(cur) and not _is_safe_dir(cur):
            return False
        cur = cur.parent
    return True


def _resolve_config_path(*, create_dir: bool = False) -> Optional[Path]:
    session_dir = get_session_data_dir()
    if session_dir is None or not _has_safe_ancestors(session_dir):
        return None
    if os.path.lexists(session_dir):
        if not _is_safe_dir(session_dir):
            return None
    else:
        if not create_dir:
            return None
        try:
            session_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        if not _is_safe_dir(session_dir):
            return None
    target = session_dir / _CONFIG_FILENAME
    if not _is_safe_regular_or_absent(target):
        return None
    return target


def _sync_bridge_discovery_file(enabled: bool) -> None:
    """Keep local stdio MCP bridge discovery file synchronized with external_mcp_enabled."""
    try:
        from app.ai import mcp_stdio_bridge

        if enabled:
            fn = getattr(mcp_stdio_bridge, "write_bridge_discovery_file", None)
            if callable(fn):
                fn(port=get_server_port(), token=MCP_SESSION_TOKEN)
        else:
            fn = getattr(mcp_stdio_bridge, "remove_bridge_discovery_file", None)
            if callable(fn):
                fn()
    except Exception as exc:
        logger.debug("Skipping bridge discovery sync: %s", exc)


def _get_tool_schemas() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load OpenAI and MCP tool schemas from app.ai.tools if available."""
    try:
        from app.ai import tools as ai_tools

        openai_fn = (
            getattr(ai_tools, "get_openai_tools_schema", None)
            or getattr(ai_tools, "get_openai_tool_schemas", None)
        )
        mcp_fn = (
            getattr(ai_tools, "get_mcp_tools_schema", None)
            or getattr(ai_tools, "get_mcp_tool_schemas", None)
        )
        openai_schemas = openai_fn() if callable(openai_fn) else []
        mcp_schemas = mcp_fn() if callable(mcp_fn) else []
        return list(openai_schemas), list(mcp_schemas)
    except Exception as exc:
        logger.warning("Could not load AI tool schemas: %s", exc)
        return [], []


async def _invoke_domain_tool(
    name: str,
    arguments: dict[str, Any],
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    from app.ai.tools import execute_tool

    res = execute_tool(name, arguments, ctx)
    if asyncio.iscoroutine(res):
        return await res
    return res


@dataclass
class _SseSubscriber:
    sub_id: str
    session_id: Optional[str]
    queue: asyncio.Queue[dict[str, Any]]
    loop: asyncio.AbstractEventLoop


@dataclass
class _ChatSession:
    id: str
    title: str
    driver: DriverId
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    messages: list[dict[str, Any]] = field(default_factory=list)
    pending_approvals: dict[str, PendingApproval] = field(default_factory=dict)
    approval_futures: dict[str, asyncio.Future[bool]] = field(default_factory=dict)
    running: bool = False
    active_turn_id: Optional[str] = None
    cancel_event: Optional[asyncio.Event] = None
    task: Optional[asyncio.Task[None]] = None

    def to_summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "driver": self.driver,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "message_count": len(self.messages),
            "running": self.running,
        }

    def to_detail(self) -> dict[str, Any]:
        return {
            **self.to_summary(),
            "messages": [dict(m) for m in self.messages],
            "pending_approvals": [
                a.model_dump() for a in self.pending_approvals.values() if not a.resolved
            ],
        }


class AiSessionManager:
    """Central manager for AI sessions, drivers, config, approvals, and SSE broadcasting."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._config: dict[str, Any] = _default_config_dict()
        self._sessions: dict[str, _ChatSession] = {}
        self._sse_subscribers: dict[str, _SseSubscriber] = {}
        self._drivers: dict[str, BaseAiDriver] = {
            "api": ApiDriver(),
            "antigravity": AcpDriver(mode="antigravity"),
            "acp": AcpDriver(mode="acp"),
            "codex": CodexDriver(),
        }
        self._load_config_from_disk()
        live_workspace.set_readonly_mode(bool(self._config.get("read_only_mode", False)))
        live_workspace.set_external_mcp_enabled(bool(self._config.get("external_mcp_enabled", True)))
        live_workspace.set_activity_callback(self._on_workspace_activity)

    def reset_for_tests(self) -> None:
        """Reset transient session state (useful in automated tests)."""
        with self._lock:
            self._sessions.clear()
            self._sse_subscribers.clear()
            self._config = _default_config_dict()
        live_workspace.set_readonly_mode(False)
        live_workspace.set_external_mcp_enabled(True)
        live_workspace.set_activity_callback(self._on_workspace_activity)

    def set_driver_instance(self, driver_id: DriverId, driver: BaseAiDriver) -> None:
        """Replace a driver implementation (primarily for dependency injection in tests)."""
        with self._lock:
            self._drivers[driver_id] = driver

    # ------------------------------------------------------------------
    # Configuration persistence (never stores plaintext API keys)
    # ------------------------------------------------------------------

    def _load_config_from_disk(self) -> None:
        target = _resolve_config_path(create_dir=False)
        if target is None or not os.path.lexists(target):
            return
        try:
            info = target.lstat()
            if (
                not stat.S_ISREG(info.st_mode)
                or is_reparse_or_symlink(target)
                or info.st_nlink != 1
                or info.st_size > _MAX_CONFIG_BYTES
            ):
                return
            raw = json.loads(target.read_bytes().decode("utf-8"))
            if not isinstance(raw, dict):
                return
            merged = _default_config_dict()
            if raw.get("active_driver") in _VALID_DRIVERS:
                merged["active_driver"] = raw["active_driver"]
            api_raw = raw.get("api")
            if isinstance(api_raw, dict):
                if api_raw.get("protocol") in _VALID_PROTOCOLS:
                    merged["api"]["protocol"] = api_raw["protocol"]
                if isinstance(api_raw.get("base_url"), str) and api_raw["base_url"].strip():
                    merged["api"]["base_url"] = api_raw["base_url"].strip()
                if isinstance(api_raw.get("model"), str):
                    merged["api"]["model"] = api_raw["model"].strip()
                if isinstance(api_raw.get("temperature"), (int, float)):
                    merged["api"]["temperature"] = max(0.0, min(2.0, float(api_raw["temperature"])))
                if isinstance(api_raw.get("max_tokens"), int):
                    merged["api"]["max_tokens"] = max(128, min(65536, int(api_raw["max_tokens"])))
            for k in ("antigravity_path", "antigravity_model", "codex_path", "codex_model"):
                if isinstance(raw.get(k), str):
                    merged[k] = raw[k].strip()
            acp_raw = raw.get("acp")
            if isinstance(acp_raw, dict):
                if isinstance(acp_raw.get("command"), str):
                    merged["acp"]["command"] = acp_raw["command"].strip()
                if isinstance(acp_raw.get("args"), list):
                    merged["acp"]["args"] = [str(a) for a in acp_raw["args"][:32]]
            if isinstance(raw.get("external_mcp_enabled"), bool):
                merged["external_mcp_enabled"] = raw["external_mcp_enabled"]
            if isinstance(raw.get("read_only_mode"), bool):
                merged["read_only_mode"] = raw["read_only_mode"]
            self._config = merged
        except Exception as exc:
            logger.warning("Ignoring unreadable ai_config.json: %s", exc)

    def _save_config_to_disk(self) -> None:
        target = _resolve_config_path(create_dir=True)
        if target is None:
            return
        with self._lock:
            payload = json.loads(json.dumps(self._config))
        # Ensure no raw key ever enters ai_config.json
        payload.get("api", {}).pop("api_key", None)
        raw = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
        if len(raw) <= _MAX_CONFIG_BYTES:
            try:
                atomic_write_bytes(target, raw)
            except OSError as exc:
                logger.warning("Failed to save ai_config.json: %s", exc)

    def _secret_key_for_protocol(self, protocol: str) -> str:
        return f"api_key_{protocol}"

    def _get_api_key_status(self, protocol: str) -> dict[str, Any]:
        st = get_secret_status(self._secret_key_for_protocol(protocol))
        if st.get("has_key"):
            return st
        return get_secret_status("api_key")

    def _load_api_key(self, protocol: str) -> str:
        val = load_secret(self._secret_key_for_protocol(protocol))
        if val:
            return val
        return load_secret("api_key") or ""

    def get_public_config(self) -> dict[str, Any]:
        with self._lock:
            cfg = json.loads(json.dumps(self._config))
        proto = cfg["api"]["protocol"]
        key_st = self._get_api_key_status(proto)
        cfg["api"]["has_api_key"] = bool(key_st.get("has_key"))
        cfg["api"]["api_key_masked"] = str(key_st.get("masked") or "")
        return cfg

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            raise ValueError("配置数据格式无效")

        with self._lock:
            next_cfg = json.loads(json.dumps(self._config))

        if "active_driver" in patch and patch["active_driver"] is not None:
            drv = str(patch["active_driver"]).strip()
            if drv not in _VALID_DRIVERS:
                raise ValueError(f"不支持的 AI 驱动类型: {drv}")
            next_cfg["active_driver"] = drv

        api_patch = patch.get("api") if isinstance(patch.get("api"), dict) else {}
        # Also support flat aliases if provided
        proto_val = api_patch.get("protocol", patch.get("api_protocol"))
        if proto_val is not None:
            proto_str = str(proto_val).strip()
            if proto_str not in _VALID_PROTOCOLS:
                raise ValueError(f"不支持的 API 协议类型: {proto_str}")
            next_cfg["api"]["protocol"] = proto_str

        base_url_val = api_patch.get("base_url", patch.get("api_base_url"))
        if base_url_val is not None:
            raw_url = str(base_url_val).strip()
            if raw_url:
                next_cfg["api"]["base_url"] = assert_safe_llm_base_url(raw_url)
            else:
                next_cfg["api"]["base_url"] = ""

        model_val = api_patch.get("model", patch.get("api_model"))
        if model_val is not None:
            next_cfg["api"]["model"] = str(model_val).strip()[:200]

        temp_val = api_patch.get("temperature")
        if temp_val is not None:
            next_cfg["api"]["temperature"] = max(0.0, min(2.0, float(temp_val)))

        max_tok_val = api_patch.get("max_tokens")
        if max_tok_val is not None:
            next_cfg["api"]["max_tokens"] = max(128, min(65536, int(max_tok_val)))

        # API Key encrypted storage via DPAPI (never persisted to ai_config.json)
        target_proto = next_cfg["api"]["protocol"]
        clear_key = bool(api_patch.get("clear_api_key") or patch.get("clear_api_key"))
        if clear_key:
            delete_secret(self._secret_key_for_protocol(target_proto))
            delete_secret("api_key")
        else:
            raw_key = api_patch.get("api_key", patch.get("api_key"))
            if isinstance(raw_key, str) and raw_key.strip():
                save_secret(self._secret_key_for_protocol(target_proto), raw_key.strip())

        for path_field in ("antigravity_path", "codex_path"):
            if path_field in patch and patch[path_field] is not None:
                val = str(patch[path_field]).strip()
                if val:
                    reject_network_or_device_path(val)
                next_cfg[path_field] = val

        for model_field in ("antigravity_model", "codex_model"):
            if model_field in patch and patch[model_field] is not None:
                next_cfg[model_field] = str(patch[model_field]).strip()[:200]

        acp_patch = patch.get("acp") if isinstance(patch.get("acp"), dict) else {}
        acp_cmd = acp_patch.get("command", patch.get("acp_command"))
        acp_args = acp_patch.get("args", patch.get("acp_args"))
        if isinstance(acp_args, list):
            next_cfg["acp"]["args"] = [str(a)[:512] for a in acp_args[:32]]
        if acp_cmd is not None:
            cmd_str = str(acp_cmd).strip()
            if cmd_str:
                reject_network_or_device_path(cmd_str)
                effective_args = next_cfg["acp"].get("args") or []
                if effective_args:
                    clean_exe = cmd_str.strip().strip('"').strip("'").strip()
                    build_safe_subprocess_argv(clean_exe, effective_args)
                else:
                    tokens = shlex.split(cmd_str, posix=(os.name != "nt"))
                    if not tokens:
                        raise ValueError("自定义 ACP 启动命令为空")
                    first_tok = tokens[0].strip().strip('"').strip("'")
                    build_safe_subprocess_argv(first_tok, [t.strip().strip('"').strip("'") for t in tokens[1:]])
            next_cfg["acp"]["command"] = cmd_str
        elif next_cfg["acp"].get("command") and isinstance(acp_args, list):
            clean_exe = str(next_cfg["acp"]["command"]).strip().strip('"').strip("'").strip()
            build_safe_subprocess_argv(clean_exe, next_cfg["acp"]["args"])

        if "external_mcp_enabled" in patch and patch["external_mcp_enabled"] is not None:
            next_cfg["external_mcp_enabled"] = bool(patch["external_mcp_enabled"])

        if "read_only_mode" in patch and patch["read_only_mode"] is not None:
            next_cfg["read_only_mode"] = bool(patch["read_only_mode"])

        with self._lock:
            self._config = next_cfg

        live_workspace.set_readonly_mode(bool(next_cfg["read_only_mode"]))
        live_workspace.set_external_mcp_enabled(bool(next_cfg["external_mcp_enabled"]))
        self._save_config_to_disk()
        _sync_bridge_discovery_file(bool(next_cfg["external_mcp_enabled"]))
        self.publish_event("workspace_status", payload={"config_updated": True})
        return self.get_public_config()

    def is_external_mcp_enabled(self) -> bool:
        with self._lock:
            return bool(self._config.get("external_mcp_enabled", True))

    def _build_driver_config(self, driver_override: Optional[DriverId] = None) -> DriverConfig:
        with self._lock:
            cfg = json.loads(json.dumps(self._config))
        drv: DriverId = driver_override if driver_override in _VALID_DRIVERS else cfg["active_driver"]
        proto = cfg["api"]["protocol"]
        return DriverConfig(
            driver=drv,
            api_protocol=proto,
            api_base_url=cfg["api"]["base_url"],
            api_model=cfg["api"]["model"],
            api_key=self._load_api_key(proto) if drv == "api" else "",
            api_temperature=float(cfg["api"].get("temperature", 0.4)),
            api_max_tokens=int(cfg["api"].get("max_tokens", 4096)),
            antigravity_path=cfg.get("antigravity_path", ""),
            antigravity_model=cfg.get("antigravity_model", ""),
            codex_path=cfg.get("codex_path", ""),
            codex_model=cfg.get("codex_model", ""),
            acp_command=cfg["acp"].get("command", ""),
            acp_args=list(cfg["acp"].get("args") or []),
            read_only_mode=bool(cfg.get("read_only_mode", False)),
            mcp_http_url=get_mcp_http_url(),
            mcp_token=INTERNAL_MCP_TOKEN,
        )

    # ------------------------------------------------------------------
    # Status & MCP Snippets
    # ------------------------------------------------------------------

    def get_status(self, *, force_refresh_harnesses: bool = False) -> dict[str, Any]:
        ws = live_workspace.get_state_snapshot(include_project=False)
        with self._lock:
            cfg = json.loads(json.dumps(self._config))
            running_sid = next((s.id for s in self._sessions.values() if s.running), None)

        overrides: dict[str, str] = {}
        if cfg.get("antigravity_path"):
            overrides["antigravity"] = cfg["antigravity_path"]
        if cfg.get("codex_path"):
            overrides["codex"] = cfg["codex_path"]
        if cfg["acp"].get("command"):
            overrides["acp"] = cfg["acp"]["command"]

        detected = detect_local_harnesses(overrides or None, force_refresh=force_refresh_harnesses)
        harnesses: dict[str, dict[str, Any]] = {}
        for hid, info in detected.items():
            harnesses[hid] = {
                "id": hid,
                "name": info.get("name") or hid,
                "available": bool(info.get("ready")),
                "ready": bool(info.get("ready")),
                "installed": bool(info.get("installed")),
                "path": info.get("path") or None,
                "version": info.get("version") or None,
                "candidates": info.get("candidates") or [],
                "error": info.get("error") or None,
            }

        return {
            "ws_connected": bool(ws.get("main_ws_connected") or ws.get("connected")),
            "connected": bool(ws.get("connected")),
            "project_id": ws.get("project_id"),
            "project_name": ws.get("project_name") or "",
            "active_track_id": ws.get("active_track_id"),
            "active_track_name": ws.get("active_track_name") or "",
            "active_driver": cfg["active_driver"],
            "external_mcp_enabled": bool(cfg["external_mcp_enabled"]),
            "read_only_mode": bool(cfg["read_only_mode"]),
            "mcp_url": get_mcp_http_url(),
            "harnesses": harnesses,
            "theme": ws.get("theme"),
            "selection": ws.get("selection"),
            "running_session_id": running_sid,
            "workspace": ws,
        }

    def build_mcp_snippets(self) -> dict[str, Any]:
        mcp_url = get_mcp_http_url()
        bridge_cmd = get_stdio_mcp_bridge_command()
        stdio_cmd_str = " ".join(f'"{p}"' if " " in p else p for p in bridge_cmd)

        antigravity_snippet = json.dumps(
            {
                "mcpServers": {
                    "utatan": {
                        "serverUrl": mcp_url,
                        "headers": {
                            "Authorization": f"Bearer {MCP_SESSION_TOKEN}",
                        },
                    }
                }
            },
            ensure_ascii=False,
            indent=2,
        )

        # Codex TOML snippet prefers auto-discovery stdio bridge so it works across Utatan restarts
        args_toml = ", ".join(json.dumps(a, ensure_ascii=False) for a in bridge_cmd[1:])
        codex_snippet = (
            "[mcp_servers.utatan]\n"
            f"command = {json.dumps(bridge_cmd[0], ensure_ascii=False)}\n"
            f"args = [{args_toml}]\n"
            "\n"
            "# 如需直连当前运行中实例的 Streamable HTTP 端点（重启后端口与令牌会更新）：\n"
            f"# url = {json.dumps(mcp_url, ensure_ascii=False)}\n"
            '# bearer_token_env_var = "UTATAN_MCP_TOKEN"\n'
        )

        generic_snippet = json.dumps(
            {
                "mcpServers": {
                    "utatan": {
                        "command": bridge_cmd[0],
                        "args": bridge_cmd[1:],
                    },
                    "utatan-http": {
                        "type": "http",
                        "url": mcp_url,
                        "headers": {
                            "Authorization": f"Bearer {MCP_SESSION_TOKEN}",
                        },
                    },
                }
            },
            ensure_ascii=False,
            indent=2,
        )

        if self.is_external_mcp_enabled():
            _sync_bridge_discovery_file(True)

        return {
            "mcp_url": mcp_url,
            "token_masked": mask_secret(MCP_SESSION_TOKEN),
            "stdio_command": stdio_cmd_str,
            "snippets": {
                "antigravity": antigravity_snippet,
                "codex": codex_snippet,
                "generic": generic_snippet,
            },
        }

    # ------------------------------------------------------------------
    # SSE event pub/sub & workspace activity forwarding
    # ------------------------------------------------------------------

    def register_event_stream(
        self,
        session_id: Optional[str] = None,
    ) -> tuple[str, asyncio.Queue[dict[str, Any]]]:
        loop = asyncio.get_running_loop()
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=_MAX_SSE_QUEUE_SIZE)
        sub_id = f"sse_{uuid.uuid4().hex[:10]}"
        sub = _SseSubscriber(
            sub_id=sub_id,
            session_id=session_id.strip() if isinstance(session_id, str) and session_id.strip() else None,
            queue=q,
            loop=loop,
        )
        with self._lock:
            self._sse_subscribers[sub_id] = sub
        return sub_id, q

    def unregister_event_stream(self, sub_id: str) -> None:
        with self._lock:
            self._sse_subscribers.pop(sub_id, None)

    def publish_event(
        self,
        event_type: str,
        *,
        session_id: str = "",
        turn_id: str = "",
        payload: Optional[dict[str, Any]] = None,
    ) -> None:
        envelope = {
            "type": event_type,
            "session_id": session_id or None,
            "turn_id": turn_id or None,
            "payload": dict(payload or {}),
            "timestamp": time.time(),
        }
        with self._lock:
            subscribers = list(self._sse_subscribers.values())

        for sub in subscribers:
            if sub.session_id and session_id and sub.session_id != session_id:
                continue
            if sub.loop.is_closed():
                continue

            def _put(q: asyncio.Queue[dict[str, Any]] = sub.queue, msg: dict[str, Any] = envelope) -> None:
                if q.full():
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    q.put_nowait(msg)
                except asyncio.QueueFull:
                    pass

            try:
                sub.loop.call_soon_threadsafe(_put)
            except RuntimeError:
                continue

    def _attach_tool_record_to_turn(
        self,
        session_id: str,
        turn_id: str,
        record: dict[str, Any],
    ) -> None:
        if not session_id or not turn_id:
            return
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None:
                return
            for msg in reversed(sess.messages):
                if msg.get("role") == "assistant" and msg.get("turn_id") == turn_id:
                    tools = msg.setdefault("tools", [])
                    rid = record.get("id")
                    for idx, existing in enumerate(tools):
                        if rid and existing.get("id") == rid:
                            tools[idx] = {**existing, **record}
                            return
                    tools.append(record)
                    return

    def _attach_tx_id_to_turn(self, session_id: str, turn_id: str, tx_id: str) -> None:
        if not session_id or not turn_id or not tx_id:
            return
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None:
                return
            for msg in reversed(sess.messages):
                if msg.get("role") == "assistant" and msg.get("turn_id") == turn_id:
                    ids = msg.setdefault("transaction_ids", [])
                    if tx_id not in ids:
                        ids.append(tx_id)
                    return

    def _on_workspace_activity(self, event: AiEvent) -> None:
        etype = event.type
        payload = dict(event.payload or {})

        if etype == "tool_step_recorded":
            step = payload.get("step")
            if isinstance(step, dict):
                # Direct API turns already emit tool_start/tool_end with call_id; avoid duplicates
                sess_driver: Optional[str] = None
                if event.session_id:
                    with self._lock:
                        s_obj = self._sessions.get(event.session_id)
                        sess_driver = s_obj.driver if s_obj is not None else None
                if sess_driver != "api":
                    self._attach_tool_record_to_turn(event.session_id, event.turn_id, step)
                    self.publish_event(
                        "tool_end",
                        session_id=event.session_id,
                        turn_id=event.turn_id,
                        payload={"record": step},
                    )
            return

        if etype == "transaction_committed":
            tx = payload.get("transaction")
            if isinstance(tx, dict) and tx.get("id"):
                self._attach_tx_id_to_turn(event.session_id, event.turn_id, str(tx["id"]))
            self.publish_event(
                "transaction_committed",
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload=payload,
            )
            return

        if etype == "transaction_redone":
            tx = payload.get("transaction")
            tx_id = str(tx.get("id") or "") if isinstance(tx, dict) else ""
            self.publish_event(
                "transaction_restored",
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload={
                    "tx_id": tx_id,
                    "restored_tx_ids": [tx_id] if tx_id else [],
                    "transaction": tx,
                    "transactions": live_workspace.list_transactions(),
                },
            )
            return

        if etype == "transaction_reverted":
            self.publish_event(
                "transaction_reverted",
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload={
                    **payload,
                    "transactions": live_workspace.list_transactions(),
                },
            )
            return

        if etype == "external_mcp_activity":
            tx = payload.get("transaction")
            summary = tx.get("title") if isinstance(tx, dict) else payload.get("summary", "")
            self.publish_event(
                "external_mcp_activity",
                session_id="",
                turn_id="",
                payload={**payload, "summary": summary},
            )
            return

        self.publish_event(
            etype,
            session_id=event.session_id,
            turn_id=event.turn_id,
            payload=payload,
        )

    # ------------------------------------------------------------------
    # Session CRUD
    # ------------------------------------------------------------------

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._lock:
            items = sorted(self._sessions.values(), key=lambda s: s.updated_at, reverse=True)
            return [s.to_summary() for s in items]

    def create_session(
        self,
        *,
        title: Optional[str] = None,
        driver: Optional[DriverId] = None,
    ) -> dict[str, Any]:
        with self._lock:
            active_drv = driver if driver in _VALID_DRIVERS else self._config["active_driver"]
            sid = f"sess_{uuid.uuid4().hex[:10]}"
            clean_title = (title or "").strip()[:60] or f"对话 {len(self._sessions) + 1}"
            sess = _ChatSession(id=sid, title=clean_title, driver=active_drv)
            self._sessions[sid] = sess
            if len(self._sessions) > _MAX_SESSIONS:
                # Evict oldest non-running session
                evictable = [s for s in self._sessions.values() if not s.running and s.id != sid]
                if evictable:
                    oldest = min(evictable, key=lambda s: s.updated_at)
                    self._sessions.pop(oldest.id, None)
            return sess.to_detail()

    def get_session(self, session_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            sess = self._sessions.get(session_id)
            return sess.to_detail() if sess is not None else None

    async def delete_session(self, session_id: str) -> bool:
        await self.cancel_turn(session_id)
        with self._lock:
            sess = self._sessions.pop(session_id, None)
            drivers = list(self._drivers.values())
        if sess is None:
            return False
        for fut in list(sess.approval_futures.values()):
            if not fut.done():
                fut.set_result(False)
        for drv in drivers:
            try:
                await drv.close_session(session_id)
            except Exception:
                pass
        return True

    # ------------------------------------------------------------------
    # Context Builder
    # ------------------------------------------------------------------

    def _build_context_summary(
        self,
        *,
        include_selection_context: bool = True,
        context_note: Optional[str] = None,
    ) -> str:
        ws = live_workspace.get_state_snapshot(include_project=False)
        if not ws.get("connected"):
            return "当前尚未连接或加载 Utatan 工程，请提示用户在主工作台打开或新建工程。"

        lines = [
            f"工程：{ws.get('project_name') or '未命名'}（共 {ws.get('track_count', 0)} 条音轨）",
            f"当前活跃音轨：{ws.get('active_track_name') or 'Track 1'}（ID: {ws.get('active_track_id') or '-'}）",
        ]
        if include_selection_context:
            sel = ws.get("selection") or {}
            selected_ids = sel.get("selected_note_ids") or []
            if selected_ids:
                shown = ", ".join(str(x) for x in selected_ids[:16])
                suffix = f" 等共 {len(selected_ids)} 个" if len(selected_ids) > 16 else ""
                lines.append(f"当前选中音符 ID：{shown}{suffix}")
            if sel.get("active_slot_id"):
                lines.append(f"当前聚焦乐句槽位 ID：{sel['active_slot_id']}")
            if sel.get("play_range_enabled"):
                lines.append(
                    f"当前选区播放范围：{sel.get('play_range_start', 0)} ~ {sel.get('play_range_end', 0)} ticks"
                )
            lines.append(f"当前播放头位置：{sel.get('playhead_tick', 0)} ticks")
        if context_note and context_note.strip():
            lines.append(f"用户附加选区提示：{context_note.strip()}")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Turn execution, cancellation, and approvals
    # ------------------------------------------------------------------

    async def send_message(
        self,
        session_id: str,
        content: str,
        *,
        driver: Optional[DriverId] = None,
        include_selection_context: bool = True,
        context_note: Optional[str] = None,
    ) -> dict[str, Any]:
        clean_text = (content or "").strip()
        if not clean_text:
            raise ValueError("消息内容不能为空")
        if len(clean_text) > 32_000:
            raise ValueError("消息内容超出长度上限")

        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None:
                raise KeyError(f"会话不存在: {session_id}")
            if sess.running:
                raise ValueError("当前会话正在处理上一轮请求，请先等待完成或点击中断")

            driver_cfg = self._build_driver_config(driver_override=driver)
            turn_id = f"turn_{uuid.uuid4().hex[:10]}"
            user_msg_id = f"u_{uuid.uuid4().hex[:10]}"
            asst_msg_id = f"a_{turn_id}"
            now = time.time()

            # Auto-name default sessions using first user prompt
            if not sess.messages and (sess.title.startswith("新对话") or sess.title.startswith("对话 ")):
                sess.title = clean_text[:20]

            history_snapshot = [
                {"role": str(m.get("role", "")), "content": str(m.get("content", ""))}
                for m in sess.messages[-20:]
                if m.get("role") in ("user", "assistant") and m.get("content")
            ]

            user_msg = {
                "id": user_msg_id,
                "role": "user",
                "content": clean_text,
                "turn_id": turn_id,
                "created_at": now,
                "context_hint": context_note,
            }
            asst_msg = {
                "id": asst_msg_id,
                "role": "assistant",
                "content": "",
                "thinking": "",
                "turn_id": turn_id,
                "created_at": now,
                "status": "streaming",
                "error": None,
                "tools": [],
                "transaction_ids": [],
            }
            sess.messages.append(user_msg)
            sess.messages.append(asst_msg)
            if len(sess.messages) > _MAX_MESSAGES_PER_SESSION:
                sess.messages = sess.messages[-_MAX_MESSAGES_PER_SESSION:]

            sess.driver = driver_cfg.driver
            sess.running = True
            sess.active_turn_id = turn_id
            sess.updated_at = now
            sess.cancel_event = asyncio.Event()

        context_summary = self._build_context_summary(
            include_selection_context=include_selection_context,
            context_note=context_note,
        )
        task = asyncio.create_task(
            self._run_turn_background(
                sess=sess,
                turn_id=turn_id,
                asst_msg=asst_msg,
                user_text=clean_text,
                history=history_snapshot,
                context_summary=context_summary,
                driver_cfg=driver_cfg,
            )
        )
        with self._lock:
            sess.task = task

        return {
            "accepted": True,
            "session_id": session_id,
            "turn_id": turn_id,
            "message_id": asst_msg_id,
            "driver": driver_cfg.driver,
        }

    async def _run_turn_background(
        self,
        *,
        sess: _ChatSession,
        turn_id: str,
        asst_msg: dict[str, Any],
        user_text: str,
        history: list[dict[str, str]],
        context_summary: str,
        driver_cfg: DriverConfig,
    ) -> None:
        session_id = sess.id
        cancel_event = sess.cancel_event or asyncio.Event()
        driver_obj = self._drivers.get(driver_cfg.driver)
        if driver_obj is None:
            asst_msg["status"] = "error"
            asst_msg["error"] = f"未注册的驱动类型: {driver_cfg.driver}"
            self.publish_event(
                "turn_error",
                session_id=session_id,
                turn_id=turn_id,
                payload={"error": asst_msg["error"]},
            )
            with self._lock:
                sess.running = False
                sess.active_turn_id = None
            return

        self.publish_event(
            "turn_start",
            session_id=session_id,
            turn_id=turn_id,
            payload={"driver": driver_cfg.driver},
        )
        live_workspace.begin_turn_transaction(
            session_id=session_id,
            turn_id=turn_id,
            source=driver_cfg.driver,
        )

        async def _emit(event_name: str, data: dict[str, Any]) -> None:
            if event_name == "assistant_delta":
                delta = str(data.get("delta") or "")
                if delta:
                    asst_msg["content"] += delta
                    self.publish_event(
                        "text_delta",
                        session_id=session_id,
                        turn_id=turn_id,
                        payload={"delta": delta},
                    )
            elif event_name == "thought_delta":
                delta = str(data.get("delta") or "")
                if delta:
                    asst_msg["thinking"] += delta
                    self.publish_event(
                        "thinking_delta",
                        session_id=session_id,
                        turn_id=turn_id,
                        payload={"delta": delta},
                    )
            elif event_name == "harness_tool_update":
                tid = str(data.get("tool_call_id") or f"h_{uuid.uuid4().hex[:8]}")
                rec = {
                    "id": tid,
                    "tool_name": str(data.get("title") or "mcp_tool"),
                    "title": str(data.get("title") or "MCP 工具调用"),
                    "summary": "",
                    "category": str(data.get("kind") or "mcp"),
                    "status": str(data.get("status") or "running"),
                    "args_preview": "",
                    "result_preview": "",
                    "affected_track_ids": [],
                    "affected_range_ticks": None,
                    "started_at": time.time(),
                    "finished_at": None,
                    "error": None,
                }
                self._attach_tool_record_to_turn(session_id, turn_id, rec)
                self.publish_event(
                    "tool_update",
                    session_id=session_id,
                    turn_id=turn_id,
                    payload={"record": rec},
                )

        async def _request_approval(tool_name: str, reason: str, args_preview: str) -> bool:
            loop = asyncio.get_running_loop()
            approval = PendingApproval(
                session_id=session_id,
                tool_name=tool_name,
                reason=reason,
                args_preview=args_preview[:400],
            )
            fut: asyncio.Future[bool] = loop.create_future()
            with self._lock:
                sess.pending_approvals[approval.id] = approval
                sess.approval_futures[approval.id] = fut

            self.publish_event(
                "approval_requested",
                session_id=session_id,
                turn_id=turn_id,
                payload={"approval": approval.model_dump()},
            )

            cancel_task = asyncio.create_task(cancel_event.wait())
            approved = False
            try:
                done, _ = await asyncio.wait(
                    {fut, cancel_task},
                    timeout=_APPROVAL_TIMEOUT_SEC,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if fut in done and not fut.cancelled():
                    approved = bool(fut.result())
                else:
                    approved = False
            finally:
                if not cancel_task.done():
                    cancel_task.cancel()
                    try:
                        await cancel_task
                    except asyncio.CancelledError:
                        pass
                with self._lock:
                    approval.resolved = True
                    approval.approved = approved
                    sess.approval_futures.pop(approval.id, None)
                self.publish_event(
                    "approval_resolved",
                    session_id=session_id,
                    turn_id=turn_id,
                    payload={"approval_id": approval.id, "approval": approval.model_dump()},
                )
            return approved

        async def _execute_tool_for_api(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            call_id = f"call_{uuid.uuid4().hex[:10]}"
            try:
                args_preview = json.dumps(arguments, ensure_ascii=False)[:280]
            except Exception:
                args_preview = str(arguments)[:280]

            start_rec = ToolExecutionRecord(
                id=call_id,
                tool_name=tool_name,
                title=tool_name,
                status="running",
                args_preview=args_preview,
            ).model_dump()
            self._attach_tool_record_to_turn(session_id, turn_id, start_rec)
            self.publish_event(
                "tool_start",
                session_id=session_id,
                turn_id=turn_id,
                payload={"record": start_rec},
            )

            tool_ctx = ToolExecutionContext(
                session_id=session_id,
                turn_id=turn_id,
                source=driver_cfg.driver,
                readonly=driver_cfg.read_only_mode,
            )
            try:
                result = await _invoke_domain_tool(tool_name, arguments, tool_ctx)
                ok = not bool(isinstance(result, dict) and result.get("ok") is False)
                err_text = (
                    str(result.get("error") or "") if isinstance(result, dict) and not ok else None
                )
                try:
                    res_preview = json.dumps(result, ensure_ascii=False)[:280]
                except Exception:
                    res_preview = str(result)[:280]
                done_rec = {
                    **start_rec,
                    "status": "completed" if ok else "error",
                    "summary": str(result.get("summary") or "") if isinstance(result, dict) else "",
                    "result_preview": res_preview,
                    "finished_at": time.time(),
                    "error": err_text or None,
                }
                self._attach_tool_record_to_turn(session_id, turn_id, done_rec)
                self.publish_event(
                    "tool_end",
                    session_id=session_id,
                    turn_id=turn_id,
                    payload={"record": done_rec},
                )
                return result
            except Exception as exc:
                err_rec = {
                    **start_rec,
                    "status": "error",
                    "finished_at": time.time(),
                    "error": str(exc),
                }
                self._attach_tool_record_to_turn(session_id, turn_id, err_rec)
                self.publish_event(
                    "tool_end",
                    session_id=session_id,
                    turn_id=turn_id,
                    payload={"record": err_rec},
                )
                return {"ok": False, "error": str(exc)}

        openai_tools, mcp_tools = _get_tool_schemas()
        turn_ctx = DriverTurnContext(
            session_id=session_id,
            turn_id=turn_id,
            user_message=user_text,
            history=history,
            context_summary=context_summary,
            config=driver_cfg,
            emit=_emit,
            request_approval=_request_approval,
            cancel_event=cancel_event,
            execute_tool=_execute_tool_for_api,
            tool_schemas_openai=openai_tools,
            tool_schemas_mcp=mcp_tools,
        )

        final_text = ""
        cancelled = False
        err_msg: Optional[str] = None
        try:
            final_text = await driver_obj.run_turn(turn_ctx)
            if final_text and not asst_msg["content"]:
                asst_msg["content"] = final_text
        except asyncio.CancelledError:
            cancelled = True
        except Exception as exc:
            logger.exception("AI turn failed (driver=%s, session=%s)", driver_cfg.driver, session_id)
            err_msg = str(exc)
        finally:
            try:
                live_workspace.commit_turn_transaction(session_id=session_id, turn_id=turn_id)
            except Exception as commit_exc:
                logger.warning("Failed to commit turn transaction: %s", commit_exc)

            with self._lock:
                if err_msg:
                    asst_msg["status"] = "error"
                    asst_msg["error"] = err_msg
                elif cancelled or cancel_event.is_set():
                    cancelled = True
                    asst_msg["status"] = "cancelled"
                else:
                    asst_msg["status"] = "done"
                sess.running = False
                sess.active_turn_id = None
                sess.cancel_event = None
                sess.task = None
                sess.updated_at = time.time()

            if err_msg:
                self.publish_event(
                    "turn_error",
                    session_id=session_id,
                    turn_id=turn_id,
                    payload={"error": err_msg},
                )
            elif cancelled:
                self.publish_event(
                    "turn_cancelled",
                    session_id=session_id,
                    turn_id=turn_id,
                    payload={"cancelled": True, "text": asst_msg["content"]},
                )
            else:
                self.publish_event(
                    "turn_completed",
                    session_id=session_id,
                    turn_id=turn_id,
                    payload={"text": asst_msg["content"]},
                )

    async def cancel_turn(self, session_id: str) -> bool:
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None or not sess.running:
                return False
            ev = sess.cancel_event
            drv = self._drivers.get(sess.driver)
            futs = list(sess.approval_futures.values())

        if ev is not None:
            ev.set()
        for fut in futs:
            if not fut.done():
                fut.set_result(False)
        if drv is not None:
            try:
                await drv.cancel_session(session_id)
            except Exception:
                pass
        return True

    def resolve_approval(self, session_id: str, approval_id: str, approved: bool) -> dict[str, Any]:
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None:
                raise KeyError(f"会话不存在: {session_id}")
            apr = sess.pending_approvals.get(approval_id)
            if apr is None:
                raise KeyError(f"审批请求不存在: {approval_id}")
            fut = sess.approval_futures.get(approval_id)
            apr.resolved = True
            apr.approved = bool(approved)

        if fut is not None and not fut.done():
            def _resolve_fut(target_fut: asyncio.Future[bool], decision: bool) -> None:
                if not target_fut.done():
                    target_fut.set_result(decision)

            try:
                fut.get_loop().call_soon_threadsafe(_resolve_fut, fut, bool(approved))
            except RuntimeError:
                pass
        return {"resolved": True, "approval": apr.model_dump()}

    async def shutdown(self) -> None:
        """Gracefully cancel in-flight turns and shut down all persistent driver subprocesses."""
        with self._lock:
            sids = list(self._sessions.keys())
            drivers = list(self._drivers.values())

        for sid in sids:
            try:
                await self.cancel_turn(sid)
            except Exception:
                pass
        for drv in drivers:
            try:
                await drv.close_all()
            except Exception:
                pass
        terminate_all_managed_processes()


ai_session_manager = AiSessionManager()
