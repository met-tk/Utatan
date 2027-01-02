"""Direct HTTP LLM API driver with streaming SSE and multi-round tool-calling loop."""

from __future__ import annotations

import asyncio
import functools
import hashlib
import json
import logging
import re
import time
from typing import Any, Callable, Optional

import anyio
import httpx

from app.ai.drivers.base import (
    BaseAiDriver,
    DriverConfig,
    DriverTurnContext,
    get_utatan_system_prompt,
)
from app.core.security import assert_safe_llm_base_url
from app.i18n import t as _t

logger = logging.getLogger("utatan.ai.api_driver")

MAX_TOOL_ROUNDS = 16
MAX_TOOL_RESULT_CHARS = 32_000
_MODELS_TIMEOUT_SEC = 8.0
_MODELS_CACHE_TTL_SEC = 60.0
_MAX_MODELS_RESPONSE_BYTES = 4 * 1024 * 1024
_MAX_ERROR_RESPONSE_BYTES = 64 * 1024
_SAFE_GEMINI_MODEL_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def redact_api_key(text: str, api_key: str) -> str:
    """Replace any non-empty API key occurrence with [REDACTED] to prevent credential leakage."""
    if not text:
        return ""
    cleaned_key = (api_key or "").strip()
    if cleaned_key and len(cleaned_key) >= 4:
        return text.replace(cleaned_key, "[REDACTED]")
    return text


def _truncate_json_result(payload: Any, max_chars: int = MAX_TOOL_RESULT_CHARS) -> str:
    try:
        text = json.dumps(payload, ensure_ascii=False)
    except Exception:
        text = str(payload)
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 64] + f'... {_t("ai_core.api.result_truncated_marker")}"}}'


def _safe_parse_json_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {"value": parsed}
    except json.JSONDecodeError:
        return {}


def _sanitize_gemini_schema(schema: Any) -> Any:
    """Strip JSON Schema fields rejected by Gemini REST functionDeclarations."""
    if isinstance(schema, list):
        return [_sanitize_gemini_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    cleaned: dict[str, Any] = {}
    for k, v in schema.items():
        if k in ("$schema", "additionalProperties", "default", "title", "examples", "$defs", "definitions"):
            continue
        if k == "anyOf" and isinstance(v, list):
            # Pick first non-null branch for Gemini schema compatibility
            non_null = [b for b in v if not (isinstance(b, dict) and b.get("type") == "null")]
            if non_null:
                branch = _sanitize_gemini_schema(non_null[0])
                if isinstance(branch, dict):
                    cleaned.update(branch)
                continue
        if k == "type" and isinstance(v, list):
            non_null_types = [t for t in v if t != "null"]
            cleaned[k] = non_null_types[0] if non_null_types else "string"
            continue
        cleaned[k] = _sanitize_gemini_schema(v)
    if "type" not in cleaned and "properties" in cleaned:
        cleaned["type"] = "object"
    return cleaned


def _openai_tools_to_anthropic(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for item in tools:
        fn = item.get("function") if item.get("type") == "function" else item
        if not isinstance(fn, dict) or not fn.get("name"):
            continue
        converted.append({
            "name": str(fn["name"]),
            "description": str(fn.get("description") or ""),
            "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
        })
    return converted


def _openai_tools_to_gemini(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    decls: list[dict[str, Any]] = []
    for item in tools:
        fn = item.get("function") if item.get("type") == "function" else item
        if not isinstance(fn, dict) or not fn.get("name"):
            continue
        params = _sanitize_gemini_schema(fn.get("parameters") or {"type": "object", "properties": {}})
        decl: dict[str, Any] = {
            "name": str(fn["name"]),
            "description": str(fn.get("description") or ""),
        }
        if isinstance(params, dict) and params.get("properties"):
            decl["parameters"] = params
        decls.append(decl)
    return [{"functionDeclarations": decls}] if decls else []


def _format_http_error(status_code: int, body_text: str, *, api_key: str = "") -> str:
    redacted = redact_api_key(body_text or "", api_key)
    snippet = redacted.strip().replace("\r", " ").replace("\n", " ")[:300]
    if 300 <= status_code < 400:
        return _t("ai_core.api.http_redirect_blocked", status_code=status_code)
    if status_code == 401:
        return _t("ai_core.api.http_401", snippet=snippet).rstrip()
    if status_code == 403:
        return _t("ai_core.api.http_403", snippet=snippet).rstrip()
    if status_code == 404:
        return _t("ai_core.api.http_404", snippet=snippet).rstrip()
    if status_code == 429:
        return _t("ai_core.api.http_429", snippet=snippet).rstrip()
    return _t(
        "ai_core.api.http_error",
        status_code=status_code,
        snippet=snippet or _t("ai_core.api.no_detail"),
    )


async def _aiter_lines_cancellable(
    response: httpx.Response,
    cancel_event: asyncio.Event,
):
    """Iterate response lines while immediately waking up on cancellation."""
    aiter = response.aiter_lines()
    cancel_task = asyncio.create_task(cancel_event.wait())
    try:
        while True:
            if cancel_event.is_set():
                raise asyncio.CancelledError(_t("ai_core.api.cancelled"))
            next_task = asyncio.create_task(aiter.__anext__())
            done, _ = await asyncio.wait(
                {next_task, cancel_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if cancel_task in done:
                next_task.cancel()
                try:
                    await next_task
                except (asyncio.CancelledError, StopAsyncIteration):
                    pass
                raise asyncio.CancelledError(_t("ai_core.api.cancelled"))
            try:
                line = next_task.result()
            except StopAsyncIteration:
                break
            yield line
    finally:
        if not cancel_task.done():
            cancel_task.cancel()
            try:
                await cancel_task
            except asyncio.CancelledError:
                pass


class ApiDriver(BaseAiDriver):
    """Direct API driver supporting OpenAI-compatible, Anthropic Messages, and Gemini REST SSE."""

    driver_id = "api"

    def __init__(
        self,
        http_client_factory: Optional[Callable[[], httpx.AsyncClient]] = None,
    ) -> None:
        self._http_client_factory = http_client_factory
        self._models_cache: dict[tuple[str, str, str], tuple[float, list[dict[str, Any]]]] = {}

    def _build_client(self) -> httpx.AsyncClient:
        if self._http_client_factory is not None:
            return self._http_client_factory()
        timeout = httpx.Timeout(connect=20.0, read=180.0, write=30.0, pool=10.0)
        return httpx.AsyncClient(timeout=timeout, follow_redirects=False)

    def _build_models_client(self) -> httpx.AsyncClient:
        if self._http_client_factory is not None:
            return self._http_client_factory()
        timeout = httpx.Timeout(
            connect=5.0,
            read=_MODELS_TIMEOUT_SEC,
            write=5.0,
            pool=5.0,
        )
        return httpx.AsyncClient(timeout=timeout, follow_redirects=False)

    def _build_models_request(
        self,
        cfg: DriverConfig,
        safe_base_url: str,
    ) -> tuple[str, dict[str, str]]:
        protocol = cfg.api_protocol
        if protocol == "anthropic":
            if safe_base_url.endswith("/messages"):
                endpoint = safe_base_url[: -len("/messages")] + "/models"
            elif safe_base_url.endswith("/models"):
                endpoint = safe_base_url
            elif safe_base_url.endswith("/v1"):
                endpoint = f"{safe_base_url}/models"
            else:
                endpoint = f"{safe_base_url}/v1/models"
            headers: dict[str, str] = {
                "Accept": "application/json",
                "anthropic-version": "2023-06-01",
            }
            if cfg.api_key:
                headers["x-api-key"] = cfg.api_key
            return endpoint, headers

        if protocol == "gemini":
            if safe_base_url.endswith("/models"):
                endpoint = safe_base_url
            elif safe_base_url.endswith("/v1beta") or safe_base_url.endswith("/v1"):
                endpoint = f"{safe_base_url}/models"
            else:
                endpoint = f"{safe_base_url}/v1beta/models"
            headers = {"Accept": "application/json"}
            if cfg.api_key:
                headers["x-goog-api-key"] = cfg.api_key
            return endpoint, headers

        # OpenAI-compatible default
        if safe_base_url.endswith("/chat/completions"):
            endpoint = safe_base_url[: -len("/chat/completions")] + "/models"
        elif safe_base_url.endswith("/models"):
            endpoint = safe_base_url
        else:
            endpoint = f"{safe_base_url}/models"
        headers = {"Accept": "application/json"}
        if cfg.api_key:
            headers["Authorization"] = f"Bearer {cfg.api_key}"
        return endpoint, headers

    def _parse_models_payload(
        self,
        protocol: str,
        payload: Any,
        configured_model: str,
    ) -> list[dict[str, Any]]:
        if protocol == "gemini":
            raw_items = payload.get("models") if isinstance(payload, dict) else (payload if isinstance(payload, list) else [])
            if not isinstance(raw_items, list):
                return []
            gen_items = [
                item
                for item in raw_items
                if isinstance(item, dict)
                and (
                    not isinstance(item.get("supportedGenerationMethods"), list)
                    or "generateContent" in item.get("supportedGenerationMethods", [])
                )
            ]
            source_items = gen_items if gen_items else [i for i in raw_items if isinstance(i, dict)]
            models: list[dict[str, Any]] = []
            seen: set[str] = set()
            for item in source_items:
                raw_name = str(item.get("name") or item.get("id") or "").strip()
                mid = raw_name[7:] if raw_name.startswith("models/") else raw_name
                if not mid or mid in seen:
                    continue
                seen.add(mid)
                models.append(
                    {
                        "id": mid,
                        "name": str(item.get("displayName") or item.get("display_name") or mid).strip(),
                        "description": str(item.get("description") or "").strip(),
                        "is_default": bool(configured_model and mid == configured_model),
                    }
                )
            return models

        if protocol == "anthropic":
            raw_items = payload.get("data") if isinstance(payload, dict) else (payload if isinstance(payload, list) else [])
            if not isinstance(raw_items, list):
                return []
            models = []
            seen = set()
            for item in raw_items:
                if not isinstance(item, dict):
                    continue
                mid = str(item.get("id") or item.get("name") or "").strip()
                if not mid or mid in seen:
                    continue
                seen.add(mid)
                models.append(
                    {
                        "id": mid,
                        "name": str(item.get("display_name") or item.get("displayName") or item.get("name") or mid).strip(),
                        "description": str(item.get("description") or "").strip(),
                        "is_default": bool(configured_model and mid == configured_model),
                    }
                )
            return models

        # OpenAI-compatible
        if isinstance(payload, dict):
            raw_items = payload.get("data")
            if not isinstance(raw_items, list):
                raw_items = payload.get("models")
        elif isinstance(payload, list):
            raw_items = payload
        else:
            raw_items = []
        if not isinstance(raw_items, list):
            return []

        models = []
        seen = set()
        for item in raw_items:
            if isinstance(item, str):
                mid = item.strip()
                if not mid or mid in seen:
                    continue
                seen.add(mid)
                models.append(
                    {
                        "id": mid,
                        "name": mid,
                        "description": "",
                        "is_default": bool(configured_model and mid == configured_model),
                    }
                )
                continue
            if not isinstance(item, dict):
                continue
            mid = str(item.get("id") or item.get("model") or item.get("name") or "").strip()
            if not mid or mid in seen:
                continue
            seen.add(mid)
            owner = str(item.get("owned_by") or "").strip()
            desc = str(item.get("description") or "").strip() or (f"owned by {owner}" if owner else "")
            models.append(
                {
                    "id": mid,
                    "name": str(item.get("display_name") or item.get("name") or mid).strip(),
                    "description": desc,
                    "is_default": bool(configured_model and mid == configured_model),
                }
            )
        return models

    async def list_models(
        self,
        cfg: DriverConfig,
        *,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Fetch live models from OpenAI-compat / Anthropic / Gemini /models endpoint with SSRF protection."""
        configured_raw = (cfg.api_model or "").strip()
        configured_model = (
            configured_raw[7:]
            if cfg.api_protocol == "gemini" and configured_raw.startswith("models/")
            else configured_raw
        )

        def _fallback(source: str, error: Optional[str]) -> dict[str, Any]:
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
                "driver": "api",
                "current_model": configured_model,
                "default_model": configured_model,
                "models": models,
                "source": source,
                "error": redact_api_key(error, cfg.api_key) if error else None,
            }

        if not (cfg.api_base_url or "").strip():
            return _fallback("config", _t("ai_core.api.missing_base_url"))

        try:
            safe_base_url = await anyio.to_thread.run_sync(
                functools.partial(
                    assert_safe_llm_base_url,
                    cfg.api_base_url,
                    resolve_dns=(self._http_client_factory is None),
                )
            )
        except ValueError as exc:
            return _fallback("fallback", str(exc))

        key_fp = hashlib.sha256((cfg.api_key or "").encode("utf-8")).hexdigest()[:16]
        cache_key = (cfg.api_protocol, safe_base_url, key_fp)
        now = time.monotonic()
        if self._http_client_factory is None and not force_refresh:
            cached = self._models_cache.get(cache_key)
            if cached is not None and (now - cached[0]) < _MODELS_CACHE_TTL_SEC:
                cached_models = [
                    {**m, "is_default": bool(configured_model and m["id"] == configured_model)}
                    for m in cached[1]
                ]
                default_m = configured_model or (cached_models[0]["id"] if cached_models else "")
                return {
                    "driver": "api",
                    "current_model": configured_model or default_m,
                    "default_model": default_m,
                    "models": cached_models,
                    "source": "live",
                    "error": None,
                }

        endpoint, headers = self._build_models_request(cfg, safe_base_url)
        try:
            async with self._build_models_client() as client:
                async with client.stream(
                    "GET",
                    endpoint,
                    headers=headers,
                    timeout=_MODELS_TIMEOUT_SEC,
                    follow_redirects=False,
                ) as resp:
                    if 300 <= resp.status_code < 400:
                        raise RuntimeError(_format_http_error(resp.status_code, "", api_key=cfg.api_key))
                    if resp.status_code >= 400:
                        err_buf = bytearray()
                        async for chunk in resp.aiter_bytes():
                            if not chunk:
                                continue
                            remaining = _MAX_ERROR_RESPONSE_BYTES - len(err_buf)
                            if remaining <= 0:
                                break
                            err_buf.extend(chunk[:remaining])
                            if len(err_buf) >= _MAX_ERROR_RESPONSE_BYTES:
                                break
                        body_text = err_buf.decode("utf-8", errors="replace")
                        raise RuntimeError(
                            _format_http_error(resp.status_code, body_text, api_key=cfg.api_key)
                        )

                    content_len = resp.headers.get("content-length")
                    if content_len:
                        try:
                            if int(content_len.strip()) > _MAX_MODELS_RESPONSE_BYTES:
                                raise RuntimeError(_t("ai_core.api.models_response_too_large"))
                        except ValueError:
                            pass

                    body_buf = bytearray()
                    total_bytes = 0
                    async for chunk in resp.aiter_bytes():
                        if not chunk:
                            continue
                        total_bytes += len(chunk)
                        if total_bytes > _MAX_MODELS_RESPONSE_BYTES:
                            raise RuntimeError(_t("ai_core.api.models_response_too_large"))
                        body_buf.extend(chunk)
                    payload = json.loads(body_buf.decode("utf-8", errors="replace"))
        except Exception as exc:
            logger.debug("API list_models failed (%s): %s", cfg.api_protocol, redact_api_key(str(exc), cfg.api_key))
            return _fallback("fallback", str(exc) or _t("ai_core.api.models_fetch_failed"))

        models = self._parse_models_payload(cfg.api_protocol, payload, configured_model)
        if self._http_client_factory is None:
            self._models_cache[cache_key] = (now, [dict(m) for m in models])
        default_m = configured_model or (models[0]["id"] if models else "")
        return {
            "driver": "api",
            "current_model": configured_model or default_m,
            "default_model": default_m,
            "models": models,
            "source": "live",
            "error": None,
        }

    async def run_turn(self, ctx: DriverTurnContext) -> str:
        cfg = ctx.config
        safe_base_url = await anyio.to_thread.run_sync(
            functools.partial(
                assert_safe_llm_base_url,
                cfg.api_base_url,
                resolve_dns=(self._http_client_factory is None),
            )
        )
        model = (cfg.api_model or "").strip()
        if not model:
            raise ValueError(_t("ai_core.api.missing_model"))
        if ctx.execute_tool is None:
            raise RuntimeError(_t("ai_core.api.tool_executor_uninitialized"))

        protocol = cfg.api_protocol
        try:
            if protocol == "anthropic":
                return await self._run_anthropic(ctx, safe_base_url, model)
            if protocol == "gemini":
                return await self._run_gemini(ctx, safe_base_url, model)
            return await self._run_openai_compat(ctx, safe_base_url, model)
        except httpx.HTTPError as exc:
            raise RuntimeError(
                _t("ai_core.api.network_error", detail=redact_api_key(str(exc), cfg.api_key))
            ) from exc

    def _compose_system_prompt(self, ctx: DriverTurnContext) -> str:
        parts = [get_utatan_system_prompt(ctx.lang)]
        if ctx.config.read_only_mode:
            parts.append(_t("ai_core.prompt.readonly_notice", lang=ctx.lang))
        if ctx.context_summary:
            parts.append(f"{_t('ai_core.prompt.context_header', lang=ctx.lang)}\n{ctx.context_summary}")
        return "\n\n".join(parts)

    async def _run_openai_compat(
        self,
        ctx: DriverTurnContext,
        base_url: str,
        model: str,
    ) -> str:
        cfg = ctx.config
        if base_url.endswith("/chat/completions"):
            endpoint = base_url
        else:
            endpoint = f"{base_url}/chat/completions"

        headers: dict[str, str] = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        if cfg.api_key:
            headers["Authorization"] = f"Bearer {cfg.api_key}"

        messages: list[dict[str, Any]] = [{"role": "system", "content": self._compose_system_prompt(ctx)}]
        for item in ctx.history[-20:]:
            role = item.get("role", "")
            content = item.get("content", "")
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": ctx.user_message})

        accumulated_reply: list[str] = []

        async with self._build_client() as client:
            for round_idx in range(MAX_TOOL_ROUNDS):
                if ctx.cancel_event.is_set():
                    raise asyncio.CancelledError(_t("ai_core.api.cancelled"))

                body: dict[str, Any] = {
                    "model": model,
                    "messages": messages,
                    "stream": True,
                    "temperature": cfg.api_temperature,
                    "max_tokens": cfg.api_max_tokens,
                }
                if ctx.tool_schemas_openai:
                    body["tools"] = ctx.tool_schemas_openai
                    body["tool_choice"] = "auto"

                round_text_parts: list[str] = []
                tool_calls_by_idx: dict[int, dict[str, Any]] = {}

                async with client.stream("POST", endpoint, headers=headers, json=body) as resp:
                    if 300 <= resp.status_code < 400:
                        raise RuntimeError(_format_http_error(resp.status_code, "", api_key=cfg.api_key))
                    if resp.status_code >= 400:
                        raw_err = await resp.aread()
                        raise RuntimeError(
                            _format_http_error(
                                resp.status_code,
                                raw_err.decode("utf-8", errors="replace"),
                                api_key=cfg.api_key,
                            )
                        )

                    content_type = (resp.headers.get("content-type") or "").lower()
                    if "application/json" in content_type and "text/event-stream" not in content_type:
                        raw_json = await resp.aread()
                        data = json.loads(raw_json.decode("utf-8", errors="replace"))
                        choice = (data.get("choices") or [{}])[0]
                        msg = choice.get("message") or {}
                        reasoning = msg.get("reasoning_content") or msg.get("reasoning")
                        if isinstance(reasoning, str) and reasoning:
                            await ctx.emit("thought_delta", {"delta": reasoning})
                        text = msg.get("content")
                        if isinstance(text, str) and text:
                            round_text_parts.append(text)
                            accumulated_reply.append(text)
                            await ctx.emit("assistant_delta", {"delta": text})
                        for idx, tc in enumerate(msg.get("tool_calls") or []):
                            fn = tc.get("function") or {}
                            tool_calls_by_idx[idx] = {
                                "id": tc.get("id") or f"call_{round_idx}_{idx}",
                                "name": fn.get("name") or "",
                                "arguments": fn.get("arguments") or "",
                            }
                    else:
                        async for line in _aiter_lines_cancellable(resp, ctx.cancel_event):
                            stripped = line.strip()
                            if not stripped or stripped.startswith(":"):
                                continue
                            if not stripped.startswith("data:"):
                                continue
                            payload_str = stripped[5:].strip()
                            if payload_str == "[DONE]":
                                break
                            try:
                                chunk = json.loads(payload_str)
                            except json.JSONDecodeError:
                                continue
                            choices = chunk.get("choices")
                            if not isinstance(choices, list) or not choices:
                                continue
                            delta = choices[0].get("delta") or {}
                            reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                            if isinstance(reasoning, str) and reasoning:
                                await ctx.emit("thought_delta", {"delta": reasoning})
                            content_delta = delta.get("content")
                            if isinstance(content_delta, str) and content_delta:
                                round_text_parts.append(content_delta)
                                accumulated_reply.append(content_delta)
                                await ctx.emit("assistant_delta", {"delta": content_delta})
                            tc_deltas = delta.get("tool_calls")
                            if isinstance(tc_deltas, list):
                                for tc in tc_deltas:
                                    if not isinstance(tc, dict):
                                        continue
                                    idx = int(tc.get("index", 0))
                                    slot = tool_calls_by_idx.setdefault(
                                        idx,
                                        {"id": "", "name": "", "arguments": ""},
                                    )
                                    if tc.get("id"):
                                        slot["id"] = str(tc["id"])
                                    fn = tc.get("function")
                                    if isinstance(fn, dict):
                                        if fn.get("name"):
                                            slot["name"] += str(fn["name"])
                                        if fn.get("arguments"):
                                            slot["arguments"] += str(fn["arguments"])

                ordered_calls = [tool_calls_by_idx[i] for i in sorted(tool_calls_by_idx.keys()) if tool_calls_by_idx[i]["name"]]
                if not ordered_calls:
                    return "".join(accumulated_reply)

                assistant_msg: dict[str, Any] = {
                    "role": "assistant",
                    "content": "".join(round_text_parts) or None,
                    "tool_calls": [
                        {
                            "id": tc["id"] or f"call_{round_idx}_{idx}",
                            "type": "function",
                            "function": {
                                "name": tc["name"],
                                "arguments": tc["arguments"] or "{}",
                            },
                        }
                        for idx, tc in enumerate(ordered_calls)
                    ],
                }
                messages.append(assistant_msg)

                for idx, tc in enumerate(ordered_calls):
                    if ctx.cancel_event.is_set():
                        raise asyncio.CancelledError(_t("ai_core.api.cancelled"))
                    call_id = tc["id"] or f"call_{round_idx}_{idx}"
                    args = _safe_parse_json_args(tc["arguments"])
                    result = await ctx.execute_tool(tc["name"], args)
                    messages.append({
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": _truncate_json_result(result),
                    })

        return "".join(accumulated_reply) + "\n" + _t("ai_core.api.max_tool_rounds", max_rounds=MAX_TOOL_ROUNDS)

    async def _run_anthropic(
        self,
        ctx: DriverTurnContext,
        base_url: str,
        model: str,
    ) -> str:
        cfg = ctx.config
        if base_url.endswith("/messages"):
            endpoint = base_url
        elif base_url.endswith("/v1"):
            endpoint = f"{base_url}/messages"
        else:
            endpoint = f"{base_url}/v1/messages"

        headers: dict[str, str] = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "anthropic-version": "2023-06-01",
        }
        if cfg.api_key:
            headers["x-api-key"] = cfg.api_key

        messages: list[dict[str, Any]] = []
        for item in ctx.history[-20:]:
            role = item.get("role", "")
            content = item.get("content", "")
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": ctx.user_message})

        anthropic_tools = _openai_tools_to_anthropic(ctx.tool_schemas_openai)
        system_prompt = self._compose_system_prompt(ctx)
        accumulated_reply: list[str] = []

        async with self._build_client() as client:
            for round_idx in range(MAX_TOOL_ROUNDS):
                if ctx.cancel_event.is_set():
                    raise asyncio.CancelledError(_t("ai_core.api.cancelled"))

                body: dict[str, Any] = {
                    "model": model,
                    "system": system_prompt,
                    "messages": messages,
                    "max_tokens": cfg.api_max_tokens,
                    "temperature": cfg.api_temperature,
                    "stream": True,
                }
                if anthropic_tools:
                    body["tools"] = anthropic_tools

                blocks: dict[int, dict[str, Any]] = {}
                current_event = ""

                async with client.stream("POST", endpoint, headers=headers, json=body) as resp:
                    if 300 <= resp.status_code < 400:
                        raise RuntimeError(_format_http_error(resp.status_code, "", api_key=cfg.api_key))
                    if resp.status_code >= 400:
                        raw_err = await resp.aread()
                        raise RuntimeError(
                            _format_http_error(
                                resp.status_code,
                                raw_err.decode("utf-8", errors="replace"),
                                api_key=cfg.api_key,
                            )
                        )

                    async for line in _aiter_lines_cancellable(resp, ctx.cancel_event):
                        stripped = line.strip()
                        if not stripped:
                            continue
                        if stripped.startswith("event:"):
                            current_event = stripped[6:].strip()
                            continue
                        if not stripped.startswith("data:"):
                            continue
                        payload_str = stripped[5:].strip()
                        try:
                            event_data = json.loads(payload_str)
                        except json.JSONDecodeError:
                            continue
                        ev_type = event_data.get("type") or current_event

                        if ev_type == "content_block_start":
                            idx = int(event_data.get("index", len(blocks)))
                            cb = event_data.get("content_block") or {}
                            btype = cb.get("type", "text")
                            blocks[idx] = {
                                "type": btype,
                                "id": cb.get("id") or f"toolu_{round_idx}_{idx}",
                                "name": cb.get("name") or "",
                                "text": cb.get("text") or "",
                                "thinking": cb.get("thinking") or "",
                                "input_json": "",
                            }
                        elif ev_type == "content_block_delta":
                            idx = int(event_data.get("index", 0))
                            delta = event_data.get("delta") or {}
                            dtype = delta.get("type", "")
                            slot = blocks.setdefault(
                                idx,
                                {"type": "text", "id": "", "name": "", "text": "", "thinking": "", "input_json": ""},
                            )
                            if dtype == "text_delta":
                                txt = str(delta.get("text") or "")
                                if txt:
                                    slot["text"] += txt
                                    accumulated_reply.append(txt)
                                    await ctx.emit("assistant_delta", {"delta": txt})
                            elif dtype == "thinking_delta":
                                th = str(delta.get("thinking") or "")
                                if th:
                                    slot["thinking"] += th
                                    await ctx.emit("thought_delta", {"delta": th})
                            elif dtype == "input_json_delta":
                                slot["input_json"] += str(delta.get("partial_json") or "")
                        elif ev_type == "error":
                            err_obj = event_data.get("error") or {}
                            err_raw = str(err_obj.get("message") or event_data)
                            raise RuntimeError(
                                _t(
                                    "ai_core.api.anthropic_stream_error",
                                    detail=redact_api_key(err_raw, cfg.api_key),
                                )
                            )

                ordered_blocks = [blocks[i] for i in sorted(blocks.keys())]
                tool_uses = [b for b in ordered_blocks if b["type"] == "tool_use" and b["name"]]
                if not tool_uses:
                    return "".join(accumulated_reply)

                assistant_content: list[dict[str, Any]] = []
                for b in ordered_blocks:
                    if b["type"] == "text" and b["text"]:
                        assistant_content.append({"type": "text", "text": b["text"]})
                    elif b["type"] == "tool_use" and b["name"]:
                        assistant_content.append({
                            "type": "tool_use",
                            "id": b["id"],
                            "name": b["name"],
                            "input": _safe_parse_json_args(b["input_json"]),
                        })
                messages.append({"role": "assistant", "content": assistant_content})

                tool_results: list[dict[str, Any]] = []
                for tu in tool_uses:
                    if ctx.cancel_event.is_set():
                        raise asyncio.CancelledError(_t("ai_core.api.cancelled"))
                    args = _safe_parse_json_args(tu["input_json"])
                    result = await ctx.execute_tool(tu["name"], args)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": tu["id"],
                        "content": _truncate_json_result(result),
                    })
                messages.append({"role": "user", "content": tool_results})

        return "".join(accumulated_reply) + "\n" + _t("ai_core.api.max_tool_rounds", max_rounds=MAX_TOOL_ROUNDS)

    async def _run_gemini(
        self,
        ctx: DriverTurnContext,
        base_url: str,
        model: str,
    ) -> str:
        cfg = ctx.config
        clean_model = model[7:] if model.startswith("models/") else model
        if not _SAFE_GEMINI_MODEL_RE.fullmatch(clean_model):
            raise ValueError(_t("ai_core.api.invalid_gemini_model"))
        if base_url.endswith("/v1beta") or base_url.endswith("/v1"):
            endpoint = f"{base_url}/models/{clean_model}:streamGenerateContent?alt=sse"
        else:
            endpoint = f"{base_url}/v1beta/models/{clean_model}:streamGenerateContent?alt=sse"

        headers: dict[str, str] = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        if cfg.api_key:
            headers["x-goog-api-key"] = cfg.api_key

        contents: list[dict[str, Any]] = []
        for item in ctx.history[-20:]:
            role = item.get("role", "")
            text = item.get("content", "")
            if role == "user" and text:
                contents.append({"role": "user", "parts": [{"text": text}]})
            elif role == "assistant" and text:
                contents.append({"role": "model", "parts": [{"text": text}]})
        contents.append({"role": "user", "parts": [{"text": ctx.user_message}]})

        gemini_tools = _openai_tools_to_gemini(ctx.tool_schemas_openai)
        system_prompt = self._compose_system_prompt(ctx)
        accumulated_reply: list[str] = []

        async with self._build_client() as client:
            for _round_idx in range(MAX_TOOL_ROUNDS):
                if ctx.cancel_event.is_set():
                    raise asyncio.CancelledError(_t("ai_core.api.cancelled"))

                body: dict[str, Any] = {
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": contents,
                    "generationConfig": {
                        "temperature": cfg.api_temperature,
                        "maxOutputTokens": cfg.api_max_tokens,
                    },
                }
                if gemini_tools:
                    body["tools"] = gemini_tools

                round_model_parts: list[dict[str, Any]] = []
                function_calls: list[dict[str, Any]] = []

                async with client.stream("POST", endpoint, headers=headers, json=body) as resp:
                    if 300 <= resp.status_code < 400:
                        raise RuntimeError(_format_http_error(resp.status_code, "", api_key=cfg.api_key))
                    if resp.status_code >= 400:
                        raw_err = await resp.aread()
                        raise RuntimeError(
                            _format_http_error(
                                resp.status_code,
                                raw_err.decode("utf-8", errors="replace"),
                                api_key=cfg.api_key,
                            )
                        )

                    async for line in _aiter_lines_cancellable(resp, ctx.cancel_event):
                        stripped = line.strip()
                        if not stripped or not stripped.startswith("data:"):
                            continue
                        payload_str = stripped[5:].strip()
                        if payload_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(payload_str)
                        except json.JSONDecodeError:
                            continue
                        candidates = chunk.get("candidates")
                        if not isinstance(candidates, list) or not candidates:
                            continue
                        parts = ((candidates[0].get("content") or {}).get("parts")) or []
                        for part in parts:
                            if not isinstance(part, dict):
                                continue
                            if part.get("thought") is True and isinstance(part.get("text"), str):
                                await ctx.emit("thought_delta", {"delta": part["text"]})
                                continue
                            if isinstance(part.get("text"), str) and part["text"]:
                                txt = part["text"]
                                accumulated_reply.append(txt)
                                round_model_parts.append({"text": txt})
                                await ctx.emit("assistant_delta", {"delta": txt})
                            if isinstance(part.get("functionCall"), dict):
                                fc = part["functionCall"]
                                fc_part: dict[str, Any] = {"functionCall": fc}
                                if "thoughtSignature" in part:
                                    fc_part["thoughtSignature"] = part["thoughtSignature"]
                                round_model_parts.append(fc_part)
                                function_calls.append({
                                    "name": str(fc.get("name") or ""),
                                    "args": fc.get("args") if isinstance(fc.get("args"), dict) else {},
                                })

                if not function_calls:
                    return "".join(accumulated_reply)

                contents.append({"role": "model", "parts": round_model_parts})
                response_parts: list[dict[str, Any]] = []
                for fc in function_calls:
                    if ctx.cancel_event.is_set():
                        raise asyncio.CancelledError(_t("ai_core.api.cancelled"))
                    result = await ctx.execute_tool(fc["name"], fc["args"])
                    resp_obj = result if isinstance(result, dict) else {"result": result}
                    response_parts.append({
                        "functionResponse": {
                            "name": fc["name"],
                            "response": resp_obj,
                        }
                    })
                contents.append({"role": "user", "parts": response_parts})

        return "".join(accumulated_reply) + "\n" + _t("ai_core.api.max_tool_rounds", max_rounds=MAX_TOOL_ROUNDS)
