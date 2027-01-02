"""Comprehensive regression test suite for Utatan full-stack i18n (zh / ja / en)."""

from __future__ import annotations

import ast
import asyncio
import ctypes
import importlib.util
import json
import locale
import os
import re
import sys
import threading
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.adapters.format_hub import create_empty_project
from app.ai import curve_macros
from app.ai.drivers.base import UTATAN_SYSTEM_PROMPT, get_utatan_system_prompt
from app.ai.schemas import ToolExecutionContext
from app.ai.tools import (
    TOOL_REGISTRY,
    execute_tool,
    get_anthropic_tools_schema,
    get_gemini_tools_schema,
    get_mcp_tools_schema,
    get_openai_tools_schema,
    get_tool_description,
    get_tool_title,
)
from app.ai.workspace_store import live_workspace
from app.api import routes as api_routes
from app.audio import diffsinger_catalog
from app.audio.diffsinger_catalog import (
    BUILTIN_SINGER_CATALOG,
    VOCODER_CATALOG,
    VoicebankManager,
    _BUILTIN_SINGER_LICENSE_KEYS,
    _BUILTIN_SINGER_STYLE_KEYS,
    _BUILTIN_VOCODER_LICENSE_KEYS,
    _localize_license_summary,
    _localize_voice_style,
    validate_bank_id,
)
from app.core import runtime_paths, updater
from app.core.models import NoteItem, TrackParams
from app.core.security import SESSION_TOKEN
from app.i18n import (
    DEFAULT_FALLBACK_LANG,
    SUPPORTED_LANGS,
    detect_system_lang,
    get_all_messages,
    get_current_lang,
    lang_context,
    normalize_lang,
    parse_accept_language,
    set_runtime_lang,
    t,
)
from app.i18n import registry as i18n_registry
from app.i18n.middleware import I18nMiddleware, resolve_lang_from_scope
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_I18N_MODULES_DIR = REPO_ROOT / "backend" / "app" / "i18n" / "modules"
FRONTEND_I18N_MODULES_DIR = REPO_ROOT / "frontend" / "src" / "i18n" / "modules"
DESKTOP_MAIN_PATH = REPO_ROOT / "desktop" / "main.py"

BACKEND_MODULES: tuple[str, ...] = (
    "common",
    "formats",
    "updater",
    "desktop",
    "audio",
    "voicebanks",
    "ai_core",
    "ai_tools",
)
FRONTEND_MODULES: tuple[str, ...] = (
    "common",
    "chrome",
    "editor",
    "windows",
)

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?::([^{}]+))?\}")
_FE_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef]")
_HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_EMOJI_RE = re.compile(
    "["
    "\U0001F1E6-\U0001F1FF"
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F700-\U0001F7FF"
    "\U0001F800-\U0001F8FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\u2600-\u26FF"
    "\u2700-\u27BF"
    "\u231A-\u231B\u23E9-\u23F3\u23F8-\u23FA"
    "\u25AA-\u25AB\u25B6\u25C0\u25FB-\u25FE"
    "\u2934-\u2935\u2B05-\u2B07\u2B1B-\u2B1C\u2B50\u2B55"
    "\u3030\u303D\u3297\u3299"
    "\uFE0F\u200D"
    "]"
)

# Legitimate non-UI CJK literals exempted from hardcoded-Chinese scanning:
# lyric/phoneme symbols, default singer name, PE version description, legacy title prefixes,
# warmup samples, and diffsinger_catalog baseline tables (serialized dynamically via i18n).
_EXEMPT_CJK_FILES: frozenset[str] = frozenset(
    {
        "backend/app/audio/diffsinger_catalog.py",
        "backend/app/audio/embedded_singer.py",
    }
)
_EXEMPT_CJK_LITERALS_BY_FILE: dict[str, frozenset[str]] = {
    "backend/app/adapters/format_hub.py": frozenset({"あ", "啊", "ー", "っ", "ッ", "ん", "ン", "さとうささら"}),
    "backend/app/adapters/in_place_patcher.py": frozenset({"あ", "ー"}),
    "backend/app/ai/session_manager.py": frozenset({"新对话", "对话 ", "新しいチャット", "チャット "}),
    "backend/app/ai/tools.py": frozenset({"ー"}),
    "backend/app/audio/diffsinger_engine.py": frozenset({"ー", "～"}),
    "backend/app/audio/utau_voicebank.py": frozenset({"あ", "ー"}),
    "backend/app/audio/voicevox_client.py": frozenset({"あ", "ー"}),
    "backend/app/core/updater.py": frozenset({"Utatan 安装程序", r"^## (?:下载|验证|SHA-256)"}),
    "desktop/main.py": frozenset({"桜が咲く", "星河闪烁", "星河", "さ", "く", "ら"}),
}

client = TestClient(app)
AUTH_HEADERS = {"X-Utatan-Token": SESSION_TOKEN}


@pytest.fixture(autouse=True)
def _restore_i18n_runtime_state():
    """Preserve global i18n runtime language state across tests."""
    with i18n_registry._RUNTIME_LANG_LOCK:
        prev_lang = i18n_registry._RUNTIME_LANG
        prev_checked = i18n_registry._PREFS_LANG_CHECKED
    try:
        yield
    finally:
        with i18n_registry._RUNTIME_LANG_LOCK:
            i18n_registry._RUNTIME_LANG = prev_lang
            i18n_registry._PREFS_LANG_CHECKED = prev_checked


def _parse_backend_module_ast(path: Path) -> list[tuple[str, dict[str, str]]]:
    """Extract literal (key, {lang: text}) entries from a backend i18n module preserving duplicates."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        target_name = None
        value_node = None
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target_name = node.target.id
            value_node = node.value
        elif (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        ):
            target_name = node.targets[0].id
            value_node = node.value
        if target_name != "MESSAGES":
            continue
        assert isinstance(value_node, ast.Dict), f"{path.name}: MESSAGES must be a dict literal"
        entries: list[tuple[str, dict[str, str]]] = []
        for key_node, val_node in zip(value_node.keys, value_node.values):
            key = ast.literal_eval(key_node)
            assert isinstance(key, str), f"{path.name}: key must be str"
            assert isinstance(val_node, ast.Dict), f"{path.name}:{key}: value must be dict literal"
            langs: dict[str, str] = {}
            for lk_node, lv_node in zip(val_node.keys, val_node.values):
                lang_code = ast.literal_eval(lk_node)
                text_val = ast.literal_eval(lv_node)
                assert lang_code not in langs, f"{path.name}:{key}: duplicate lang '{lang_code}'"
                langs[lang_code] = text_val
            entries.append((key, langs))
        return entries
    raise AssertionError(f"{path.name}: MESSAGES dict not found")


def _parse_frontend_ts_messages(path: Path) -> list[tuple[str, dict[str, str]]]:
    """Zero-dependency parser for frontend TypeScript `defineMessages({ ... })` modules."""
    src = path.read_text(encoding="utf-8")
    match = re.search(r"defineMessages\s*\(\s*\{", src)
    assert match is not None, f"defineMessages({{ not found in {path.name}"
    i = match.end()
    n = len(src)

    def skip_ws_and_comments(pos: int) -> int:
        while pos < n:
            if src[pos] in " \t\r\n":
                pos += 1
            elif src.startswith("//", pos):
                nl = src.find("\n", pos)
                pos = n if nl == -1 else nl + 1
            elif src.startswith("/*", pos):
                end = src.find("*/", pos + 2)
                pos = n if end == -1 else end + 2
            else:
                break
        return pos

    def read_js_string(pos: int) -> tuple[str, int]:
        quote = src[pos]
        assert quote in ('"', "'", "`"), f"{path.name}: expected string at offset {pos}"
        pos += 1
        out: list[str] = []
        while pos < n:
            ch = src[pos]
            if ch == "\\":
                pos += 1
                if pos >= n:
                    break
                esc = src[pos]
                if esc == "n":
                    out.append("\n")
                elif esc == "r":
                    out.append("\r")
                elif esc == "t":
                    out.append("\t")
                elif esc == "u":
                    if pos + 1 < n and src[pos + 1] == "{":
                        end_brace = src.index("}", pos + 2)
                        out.append(chr(int(src[pos + 2 : end_brace], 16)))
                        pos = end_brace
                    else:
                        out.append(chr(int(src[pos + 1 : pos + 5], 16)))
                        pos += 4
                elif esc == "x":
                    out.append(chr(int(src[pos + 1 : pos + 3], 16)))
                    pos += 2
                else:
                    out.append(esc)
                pos += 1
            elif ch == quote:
                return "".join(out), pos + 1
            else:
                out.append(ch)
                pos += 1
        raise AssertionError(f"{path.name}: unterminated string literal")

    def read_string_expr(pos: int) -> tuple[str, int]:
        parts: list[str] = []
        while True:
            pos = skip_ws_and_comments(pos)
            chunk, pos = read_js_string(pos)
            parts.append(chunk)
            pos = skip_ws_and_comments(pos)
            if pos < n and src[pos] == "+":
                pos += 1
                continue
            break
        return "".join(parts), pos

    def read_key(pos: int) -> tuple[str, int]:
        pos = skip_ws_and_comments(pos)
        if src[pos] in ('"', "'"):
            return read_js_string(pos)
        m_id = re.match(r"[A-Za-z_$][A-Za-z0-9_$]*", src[pos:])
        assert m_id is not None, f"{path.name}: expected property key at offset {pos}"
        return m_id.group(0), pos + len(m_id.group(0))

    entries: list[tuple[str, dict[str, str]]] = []
    while True:
        i = skip_ws_and_comments(i)
        assert i < n, f"{path.name}: unexpected EOF"
        if src[i] == "}":
            break
        key, i = read_key(i)
        i = skip_ws_and_comments(i)
        assert src[i] == ":", f"{path.name}:{key}: expected ':'"
        i = skip_ws_and_comments(i + 1)
        assert src[i] == "{", f"{path.name}:{key}: expected '{{'"
        i += 1
        langs: dict[str, str] = {}
        while True:
            i = skip_ws_and_comments(i)
            if src[i] == "}":
                i += 1
                break
            lang_key, i = read_key(i)
            i = skip_ws_and_comments(i)
            assert src[i] == ":", f"{path.name}:{key}.{lang_key}: expected ':'"
            val, i = read_string_expr(i + 1)
            assert lang_key not in langs, f"{path.name}:{key}: duplicate lang '{lang_key}'"
            langs[lang_key] = val
            i = skip_ws_and_comments(i)
            if i < n and src[i] == ",":
                i += 1
        entries.append((key, langs))
        i = skip_ws_and_comments(i)
        if i < n and src[i] == ",":
            i += 1
    return entries


# ======================================================================
# 1. Backend 8-module dictionary integrity & AST static audit
# ======================================================================


def test_backend_i18n_modules_integrity_placeholders_no_duplicates_no_emoji():
    expected_langs = set(SUPPORTED_LANGS)
    owners: dict[str, str] = {}
    parsed_all: dict[str, dict[str, str]] = {}

    for mod_name in BACKEND_MODULES:
        mod_path = BACKEND_I18N_MODULES_DIR / f"{mod_name}.py"
        assert mod_path.is_file(), f"Missing backend i18n module: {mod_path}"
        entries = _parse_backend_module_ast(mod_path)
        assert entries, f"Backend i18n module {mod_name}.py is empty"

        seen_local: set[str] = set()
        for key, translations in entries:
            assert key not in seen_local, f"Duplicate key '{key}' within {mod_name}.py"
            seen_local.add(key)
            assert key not in owners, (
                f"Cross-module duplicate key '{key}' in {mod_name}.py (already in {owners[key]}.py)"
            )
            owners[key] = mod_name
            parsed_all[key] = translations

            assert set(translations.keys()) == expected_langs, (
                f"{mod_name}.py:{key}: languages mismatch {sorted(translations.keys())}"
            )
            for lang, text in translations.items():
                assert isinstance(text, str) and text.strip(), (
                    f"{mod_name}.py:{key}[{lang}] must be a non-empty string"
                )
                assert not _EMOJI_RE.search(text), (
                    f"{mod_name}.py:{key}[{lang}] contains forbidden emoji: {_EMOJI_RE.findall(text)}"
                )
            assert not _CJK_RE.search(translations["en"]), (
                f"{mod_name}.py:{key}[en] unexpectedly contains CJK characters: {translations['en']!r}"
            )

            name_sets = {
                lang: {m.group(1) for m in _PLACEHOLDER_RE.finditer(text)}
                for lang, text in translations.items()
            }
            assert len({frozenset(s) for s in name_sets.values()}) == 1, (
                f"{mod_name}.py:{key}: placeholder variable mismatch {name_sets}"
            )
            spec_sets = {
                lang: {(m.group(1), m.group(2) or "") for m in _PLACEHOLDER_RE.finditer(text)}
                for lang, text in translations.items()
            }
            assert len({frozenset(s) for s in spec_sets.values()}) == 1, (
                f"{mod_name}.py:{key}: placeholder format-spec mismatch {spec_sets}"
            )

    runtime_all = get_all_messages()
    assert set(runtime_all.keys()) == set(parsed_all.keys()), (
        "Registered backend i18n keys do not match AST-parsed module keys"
    )
    assert len(runtime_all) >= 900


def test_backend_literal_t_calls_match_registered_keys_and_placeholders():
    all_messages = get_all_messages()
    source_files = [
        p for p in (REPO_ROOT / "backend" / "app").rglob("*.py") if "__pycache__" not in p.parts
    ] + [DESKTOP_MAIN_PATH]

    literal_calls = 0
    errors: list[str] = []

    for py_file in source_files:
        rel = py_file.relative_to(REPO_ROOT).as_posix()
        if rel.startswith("backend/app/i18n/"):
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))

        t_aliases: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and "i18n" in node.module:
                for alias in node.names:
                    if alias.name == "t":
                        t_aliases.add(alias.asname or "t")
        if not t_aliases:
            continue

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            if not (isinstance(fn, ast.Name) and fn.id in t_aliases):
                continue
            if not node.args:
                continue

            key_nodes: list[ast.Constant] = []
            arg0 = node.args[0]
            if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                key_nodes.append(arg0)
            elif isinstance(arg0, ast.IfExp):
                for branch in (arg0.body, arg0.orelse):
                    if isinstance(branch, ast.Constant) and isinstance(branch.value, str):
                        key_nodes.append(branch)

            has_var_kw = any(kw.arg is None for kw in node.keywords)
            provided_kws = {kw.arg for kw in node.keywords if kw.arg and kw.arg != "lang"}

            for kn in key_nodes:
                literal_calls += 1
                key = str(kn.value)
                if key not in all_messages:
                    errors.append(f"{rel}:{node.lineno} unknown i18n key '{key}'")
                    continue
                expected_phs = {m.group(1) for m in _PLACEHOLDER_RE.finditer(all_messages[key]["zh"])}
                if has_var_kw:
                    if not provided_kws <= expected_phs:
                        errors.append(
                            f"{rel}:{node.lineno} key '{key}' unexpected kwargs {provided_kws - expected_phs}"
                        )
                elif provided_kws != expected_phs:
                    errors.append(
                        f"{rel}:{node.lineno} key '{key}' kwargs {sorted(provided_kws)} != placeholders {sorted(expected_phs)}"
                    )

    assert literal_calls > 500
    assert not errors, "Invalid t() calls found:\n" + "\n".join(errors)


def test_backend_no_leaked_hardcoded_chinese_dynamic_text():
    source_files = [
        p for p in (REPO_ROOT / "backend" / "app").rglob("*.py") if "__pycache__" not in p.parts
    ] + [DESKTOP_MAIN_PATH]
    leaks: list[str] = []

    for py_file in source_files:
        rel = py_file.relative_to(REPO_ROOT).as_posix()
        if (
            rel.startswith("backend/app/i18n/")
            or rel.startswith("backend/app/japanese/")
            or rel in _EXEMPT_CJK_FILES
        ):
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        docstring_ids: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if (
                    node.body
                    and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)
                ):
                    docstring_ids.add(id(node.body[0].value))

        allowed = _EXEMPT_CJK_LITERALS_BY_FILE.get(rel, frozenset())
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docstring_ids
                and _CJK_RE.search(node.value)
                and node.value not in allowed
            ):
                leaks.append(f"{rel}:{node.lineno}: {node.value!r}")

    assert not leaks, "Leaked hardcoded CJK strings found:\n" + "\n".join(leaks)


# ======================================================================
# 2. Frontend TS i18n dictionary integrity static validation
# ======================================================================


def test_frontend_ts_i18n_modules_integrity_placeholders_no_duplicates_no_emoji():
    expected_langs = set(SUPPORTED_LANGS)
    owners: dict[str, str] = {}
    total_keys = 0

    for mod_name in FRONTEND_MODULES:
        ts_path = FRONTEND_I18N_MODULES_DIR / f"{mod_name}.ts"
        assert ts_path.is_file(), f"Missing frontend i18n module: {ts_path}"
        entries = _parse_frontend_ts_messages(ts_path)
        assert entries, f"Frontend i18n module {mod_name}.ts is empty"

        seen_local: set[str] = set()
        for key, translations in entries:
            assert key not in seen_local, f"Duplicate key '{key}' within {mod_name}.ts"
            seen_local.add(key)
            assert key not in owners, (
                f"Cross-module duplicate key '{key}' in {mod_name}.ts (already in {owners[key]}.ts)"
            )
            owners[key] = mod_name
            total_keys += 1

            assert set(translations.keys()) == expected_langs, (
                f"{mod_name}.ts:{key}: languages mismatch {sorted(translations.keys())}"
            )
            for lang, text in translations.items():
                assert isinstance(text, str) and text.strip(), (
                    f"{mod_name}.ts:{key}[{lang}] must be a non-empty string"
                )
                assert not _EMOJI_RE.search(text), (
                    f"{mod_name}.ts:{key}[{lang}] contains forbidden emoji: {_EMOJI_RE.findall(text)}"
                )

            ph_sets = {
                lang: set(_FE_PLACEHOLDER_RE.findall(text))
                for lang, text in translations.items()
            }
            assert len({frozenset(s) for s in ph_sets.values()}) == 1, (
                f"{mod_name}.ts:{key}: placeholder mismatch {ph_sets}"
            )

    assert total_keys >= 1000


# ======================================================================
# 3. Core registry: normalize_lang, parse_accept_language, detect_system_lang,
#    lang_context, set_runtime_lang, and t() fallback chain
# ======================================================================


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("zh", "zh"),
        ("zh-CN", "zh"),
        ("zh_TW", "zh"),
        ("ZH-HANS-CN", "zh"),
        ("zho", "zh"),
        ("chi", "zh"),
        ("zh_CN.UTF-8", "zh"),
        ("ja", "ja"),
        ("ja-JP", "ja"),
        ("jp", "ja"),
        ("jpn", "ja"),
        ("ja_JP.UTF-8@euro", "ja"),
        ("en", "en"),
        ("en-US", "en"),
        ("en_GB", "en"),
        ("eng", "en"),
        ("  EN-au  ", "en"),
        ("", None),
        ("   ", None),
        (None, None),
        (123, None),
        ("fr-FR", None),
        ("ko-KR", None),
        ("zh;q=0.9", None),
        ("../en", None),
        ("english", None),
    ],
)
def test_normalize_lang(raw: Any, expected: str | None):
    assert normalize_lang(raw) == expected


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("ja-JP,ja;q=0.9,en;q=0.8", "ja"),
        ("fr-FR,fr;q=0.9,en-US;q=0.8,zh-CN;q=0.7", "en"),
        ("en;q=0.5,ja;q=0.9,zh;q=0.8", "ja"),
        ("en;q=0.8,ja;q=0.8", "en"),
        ("ja;q=0,en;q=0.5", "en"),
        ("ja;q=1.5,zh;q=0.6", "zh"),
        ("ja;q=nan,en;q=0.4", "en"),
        ("*,fr;q=0.9", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_accept_language(header: str | None, expected: str | None):
    assert parse_accept_language(header) == expected


def test_detect_system_lang_win32_and_locale_fallbacks(monkeypatch: pytest.MonkeyPatch):
    # Case 1: Win32 GetUserDefaultUILanguage maps primary language IDs accurately
    if os.name == "nt":
        for lang_id, expected in ((0x0804, "zh"), (0x0411, "ja"), (0x0409, "en")):
            fake_kernel32 = SimpleNamespace(GetUserDefaultUILanguage=lambda lid=lang_id: lid)
            fake_windll = SimpleNamespace(kernel32=fake_kernel32)
            monkeypatch.setattr(ctypes, "windll", fake_windll, raising=False)
            assert detect_system_lang() == expected

    # Case 2: Unsupported Win32 lang falls back to locale.getlocale()
    fake_kernel32_other = SimpleNamespace(GetUserDefaultUILanguage=lambda: 0x040C)  # French
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(kernel32=fake_kernel32_other), raising=False)
    for loc_value, expected in (
        ("ja_JP", "ja"),
        ("en_US", "en"),
        ("Japanese_Japan", "ja"),
        ("English_United States", "en"),
        ("Chinese (Simplified)_China", "zh"),
        ("fr_FR", DEFAULT_FALLBACK_LANG),
        (None, DEFAULT_FALLBACK_LANG),
    ):
        monkeypatch.setattr(locale, "getlocale", lambda lv=loc_value: (lv, "UTF-8"))
        assert detect_system_lang() == expected


def test_lang_context_and_set_runtime_lang_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    prefs_file = tmp_path / "settings.json"
    prefs_file.write_text(json.dumps({"uiLanguage": "ja"}), encoding="utf-8")
    monkeypatch.setattr(runtime_paths, "get_session_data_dir", lambda: tmp_path)

    # Reset runtime lang -> lazy loads settings.json ("ja")
    assert set_runtime_lang(None) == "ja"
    assert get_current_lang() == "ja"

    # set_runtime_lang overrides saved preferences
    assert set_runtime_lang("en-US") == "en"
    assert get_current_lang() == "en"

    # Invalid runtime lang is ignored and preserves current runtime lang
    assert set_runtime_lang("xx-INVALID") == "en"
    assert get_current_lang() == "en"

    # Nested lang_context overrides runtime lang and restores cleanly on exit
    with lang_context("zh-CN") as outer:
        assert outer == "zh"
        assert get_current_lang() == "zh"
        with lang_context("ja-JP") as inner:
            assert inner == "ja"
            assert get_current_lang() == "ja"
        assert get_current_lang() == "zh"
    assert get_current_lang() == "en"


def test_t_fallback_chain_and_safe_formatting(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(
        i18n_registry._MESSAGES,
        "_test.full",
        {"zh": "你好 {name} ({val:.1f})", "ja": "こんにちは {name} ({val:.1f})", "en": "Hello {name} ({val:.1f})"},
    )
    monkeypatch.setitem(
        i18n_registry._MESSAGES,
        "_test.zh_fallback",
        {"zh": "仅中文 {x}", "ja": "", "en": ""},
    )
    monkeypatch.setitem(
        i18n_registry._MESSAGES,
        "_test.en_fallback",
        {"zh": "", "ja": "", "en": "English only {x}"},
    )
    monkeypatch.setitem(
        i18n_registry._MESSAGES,
        "_test.empty_all",
        {"zh": "", "ja": "", "en": ""},
    )

    with lang_context("ja"):
        assert t("_test.full", name="Miku", val=3.56) == "こんにちは Miku (3.6)"
        assert t("_test.full", lang="en", name="Miku", val=3.56) == "Hello Miku (3.6)"
        # Fallback chain: target -> zh -> en -> key
        assert t("_test.zh_fallback", x=1) == "仅中文 1"
        assert t("_test.en_fallback", x=2) == "English only 2"
        assert t("_test.empty_all") == "_test.empty_all"
        assert t("_test.nonexistent.key") == "_test.nonexistent.key"

    # Safe formatting: missing placeholders stay intact, None -> "", invalid spec degrades to str, single-pass
    assert t("_test.full", lang="en", name="Rin") == "Hello Rin ({val:.1f})"
    assert t("_test.full", lang="en", name=None, val="bad_float") == "Hello  (bad_float)"
    assert t("_test.full", lang="en", name="{val}", val=2.0) == "Hello {val} (2.0)"


# ======================================================================
# 4. I18nMiddleware priority & FastAPI end-to-end tests
# ======================================================================


def test_middleware_scope_resolution_and_websocket_propagation():
    # Priority: X-Utatan-Lang > ?lang= > Accept-Language > None
    assert (
        resolve_lang_from_scope(
            {
                "type": "http",
                "headers": [
                    (b"x-utatan-lang", b"ja"),
                    (b"accept-language", b"en-US,en;q=0.9"),
                ],
                "query_string": b"lang=zh",
            }
        )
        == "ja"
    )
    # Invalid X-Utatan-Lang falls through to ?lang=
    assert (
        resolve_lang_from_scope(
            {
                "type": "http",
                "headers": [
                    (b"x-utatan-lang", b"fr"),
                    (b"accept-language", b"en-US"),
                ],
                "query_string": b"lang=ja",
            }
        )
        == "ja"
    )
    # Invalid ?lang= falls through to Accept-Language
    assert (
        resolve_lang_from_scope(
            {
                "type": "http",
                "headers": [(b"accept-language", b"fr;q=0.9,en-GB;q=0.8")],
                "query_string": b"lang=de",
            }
        )
        == "en"
    )
    assert resolve_lang_from_scope({"type": "http", "headers": [], "query_string": b""}) is None

    # WebSocket scope propagation
    observed: list[str] = []

    async def _fake_ws_app(scope, receive, send):
        observed.append(get_current_lang())

    mw = I18nMiddleware(_fake_ws_app)
    asyncio.run(
        mw(
            {"type": "websocket", "headers": [], "query_string": b"token=abc&lang=ja"},
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
        )
    )
    assert observed == ["ja"]


def test_middleware_e2e_priority_auth_preferences_and_format_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(api_routes, "get_session_data_dir", lambda: tmp_path)
    monkeypatch.setattr(runtime_paths, "get_session_data_dir", lambda: tmp_path)
    set_runtime_lang("zh")

    # 1. Auth 403 error obeys strict priority: X-Utatan-Lang > ?lang= > Accept-Language > runtime
    r_header = client.get(
        "/api/formats?lang=en",
        headers={"X-Utatan-Lang": "ja", "Accept-Language": "zh-CN"},
    )
    assert r_header.status_code == 403
    assert r_header.json()["detail"] == t("common.auth.invalid_session_token", lang="ja")

    r_query = client.get(
        "/api/formats?lang=en",
        headers={"Accept-Language": "ja-JP"},
    )
    assert r_query.status_code == 403
    assert r_query.json()["detail"] == t("common.auth.invalid_session_token", lang="en")

    r_accept = client.get(
        "/api/formats",
        headers={"Accept-Language": "ja-JP,ja;q=0.9"},
    )
    assert r_accept.status_code == 403
    assert r_accept.json()["detail"] == t("common.auth.invalid_session_token", lang="ja")

    r_runtime = client.get("/api/formats")
    assert r_runtime.status_code == 403
    assert r_runtime.json()["detail"] == t("common.auth.invalid_session_token", lang="zh")

    # Forbidden Origin & Cross-Site & MCP auth in zh / ja / en
    for lang in SUPPORTED_LANGS:
        r_origin = client.get(
            "/api/formats",
            headers={**AUTH_HEADERS, "X-Utatan-Lang": lang, "Origin": "https://evil.example"},
        )
        assert r_origin.status_code == 403
        assert r_origin.json()["detail"] == t("common.auth.forbidden_origin", lang=lang)

        r_cross = client.get(
            "/api/formats",
            headers={**AUTH_HEADERS, "X-Utatan-Lang": lang, "Sec-Fetch-Site": "cross-site"},
        )
        assert r_cross.status_code == 403
        assert r_cross.json()["detail"] == t("common.auth.cross_site_blocked", lang=lang)

        r_mcp = client.post(
            "/api/ai/mcp",
            headers={"X-Utatan-Lang": lang, "Authorization": "Bearer wrong-token"},
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        )
        assert r_mcp.status_code == 401
        assert r_mcp.json()["detail"] == t("common.auth.invalid_mcp_token", lang=lang)

    # 2. POST /api/preferences syncs uiLanguage into process runtime language
    r_save_ja = client.post(
        "/api/preferences",
        headers=AUTH_HEADERS,
        json={"preferences": {"uiLanguage": "ja"}},
    )
    assert r_save_ja.status_code == 200
    assert get_current_lang() == "ja"
    # Subsequent request without any language header/query inherits runtime "ja"
    r_after_ja = client.get("/api/formats")
    assert r_after_ja.status_code == 403
    assert r_after_ja.json()["detail"] == t("common.auth.invalid_session_token", lang="ja")

    # Save English and verify GET /api/preferences re-syncs runtime lang after reset
    r_save_en = client.post(
        "/api/preferences",
        headers=AUTH_HEADERS,
        json={"preferences": {"uiLanguage": "en"}},
    )
    assert r_save_en.status_code == 200
    set_runtime_lang("zh")
    r_get_prefs = client.get("/api/preferences", headers=AUTH_HEADERS)
    assert r_get_prefs.status_code == 200
    assert r_get_prefs.json()["preferences"]["uiLanguage"] == "en"
    assert get_current_lang() == "en"

    # 3. Format import & path security errors across zh / ja / en
    for lang in SUPPORTED_LANGS:
        r_empty = client.post(
            "/api/project/import",
            headers={**AUTH_HEADERS, "X-Utatan-Lang": lang},
            files={"file": ("empty.ustx", b"", "application/octet-stream")},
        )
        assert r_empty.status_code == 400
        assert r_empty.json()["detail"] == t("formats.import.empty_file", lang=lang)

        r_bad_ext = client.post(
            "/api/project/import",
            headers={**AUTH_HEADERS, "X-Utatan-Lang": lang},
            files={"file": ("song.unknownext", b"dummy", "application/octet-stream")},
        )
        assert r_bad_ext.status_code == 400
        assert r_bad_ext.json()["detail"] == t(
            "formats.import.unsupported_file_format", lang=lang, ext=".unknownext"
        )

        r_unauth_path = client.post(
            "/api/project/open-path",
            headers={**AUTH_HEADERS, "X-Utatan-Lang": lang},
            json={"file_path": str(tmp_path / "not_authorized.ustx")},
        )
        assert r_unauth_path.status_code == 403
        assert r_unauth_path.json()["detail"] == t("common.security.path_unauthorized", lang=lang)


# ======================================================================
# 5. diffsinger_catalog built-in singers & vocoders tri-lingual output
# ======================================================================


def test_diffsinger_catalog_all_builtins_localized_in_zh_ja_en(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(diffsinger_catalog, "get_voicebanks_dir", lambda create=False: tmp_path)
    monkeypatch.setattr(
        diffsinger_catalog, "_get_onnx_runtime_status", lambda: (True, ["CPUExecutionProvider"])
    )
    mgr = VoicebankManager()

    assert len(BUILTIN_SINGER_CATALOG) == 39
    assert len(VOCODER_CATALOG) == 2

    states_by_lang: dict[str, dict[str, Any]] = {}
    for lang in SUPPORTED_LANGS:
        with lang_context(lang):
            state = mgr.get_catalog_state()
        states_by_lang[lang] = state

        singers = {entry["id"]: entry for entry in state["catalog"]}
        assert set(singers.keys()) == {item["id"] for item in BUILTIN_SINGER_CATALOG}
        for item in BUILTIN_SINGER_CATALOG:
            bid = item["id"]
            entry = singers[bid]
            expected_style = t(_BUILTIN_SINGER_STYLE_KEYS[bid], lang=lang)
            expected_license = t(_BUILTIN_SINGER_LICENSE_KEYS[bid], lang=lang)
            assert entry["voice_style"] == expected_style
            assert entry["license_summary"] == expected_license
            assert entry["voice_style"] and not entry["voice_style"].startswith("vb.")
            assert entry["license_summary"] and not entry["license_summary"].startswith("vb.")
            if lang == "en":
                assert not _HAN_RE.search(entry["voice_style"]), f"EN Han in style of {bid}"
                assert not _HAN_RE.search(entry["license_summary"]), f"EN Han in license of {bid}"

        vocoders = {v["id"]: v for v in state["vocoders"]}
        assert set(vocoders.keys()) == {v["id"] for v in VOCODER_CATALOG}
        for v in VOCODER_CATALOG:
            vid = v["id"]
            expected_vlic = t(_BUILTIN_VOCODER_LICENSE_KEYS[vid], lang=lang)
            assert vocoders[vid]["license_summary"] == expected_vlic
            if lang == "en":
                assert not _HAN_RE.search(vocoders[vid]["license_summary"])

    # Verify zh / ja / en produce distinct localized strings for built-ins
    zh_qixuan = next(e for e in states_by_lang["zh"]["catalog"] if e["id"] == "qixuan")
    ja_qixuan = next(e for e in states_by_lang["ja"]["catalog"] if e["id"] == "qixuan")
    en_qixuan = next(e for e in states_by_lang["en"]["catalog"] if e["id"] == "qixuan")
    assert len({zh_qixuan["voice_style"], ja_qixuan["voice_style"], en_qixuan["voice_style"]}) == 3
    assert len({zh_qixuan["license_summary"], ja_qixuan["license_summary"], en_qixuan["license_summary"]}) == 3

    # Verify inline *_i18n override, local fallback defaults, and localized validation errors
    inline_map = {"zh": "自定义中文", "ja": "カスタム日本語", "en": "Custom English"}
    for lang in SUPPORTED_LANGS:
        with lang_context(lang):
            assert _localize_voice_style("custom_x", "", is_local=True) == t("vb.local.voice_style", lang=lang)
            assert _localize_license_summary("custom_x", "", is_local=True) == t("vb.local.license_summary", lang=lang)
            assert _localize_voice_style("custom_x", "", i18n_map=inline_map) == inline_map[lang]
            with pytest.raises(ValueError) as exc_info:
                validate_bank_id("../escape")
            assert str(exc_info.value) == t("vb.error.invalid_bank_id", lang=lang)


# ======================================================================
# 6. backend/app/ai: tools, 4 schema exporters, system prompt, curve macros & errors
# ======================================================================


def test_ai_tool_titles_descriptions_and_four_schema_exporters_in_zh_ja_en():
    assert len(TOOL_REGISTRY) == 31

    def _collect_descriptions(node: Any, out: list[str]) -> None:
        if isinstance(node, dict):
            if "description" in node and isinstance(node["description"], str):
                out.append(node["description"])
            for v in node.values():
                _collect_descriptions(v, out)
        elif isinstance(node, list):
            for item in node:
                _collect_descriptions(item, out)

    schemas_by_lang: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for lang in SUPPORTED_LANGS:
        with lang_context(lang):
            for name in TOOL_REGISTRY:
                title = get_tool_title(name)
                desc = get_tool_description(name)
                assert title.strip() and not title.startswith("ai_tools.")
                assert desc.strip() and not desc.startswith("ai_tools.")
                if lang == "en":
                    assert not _HAN_RE.search(title), f"EN tool title has Han: {name} -> {title}"
                    assert not _HAN_RE.search(desc), f"EN tool desc has Han: {name} -> {desc}"

            exporters = {
                "openai": get_openai_tools_schema(),
                "anthropic": get_anthropic_tools_schema(),
                "gemini": get_gemini_tools_schema(),
                "mcp": get_mcp_tools_schema(),
            }
            schemas_by_lang[lang] = exporters

            for exp_name, payload in exporters.items():
                assert len(payload) == len(TOOL_REGISTRY), f"{exp_name} tool count mismatch"
                descs: list[str] = []
                _collect_descriptions(payload, descs)
                assert len(descs) >= len(TOOL_REGISTRY)
                for text in descs:
                    assert text.strip(), f"Empty description in {exp_name}[{lang}]"
                    assert not text.startswith("ai_tools."), (
                        f"Untranslated key in {exp_name}[{lang}]: {text}"
                    )
                    if lang == "en":
                        assert not _HAN_RE.search(text), (
                            f"EN Han leak in {exp_name}: {text}"
                        )

    # Tool names stay invariant across languages while descriptions differ cleanly
    zh_names = [item["name"] for item in schemas_by_lang["zh"]["mcp"]]
    ja_names = [item["name"] for item in schemas_by_lang["ja"]["mcp"]]
    en_names = [item["name"] for item in schemas_by_lang["en"]["mcp"]]
    assert zh_names == ja_names == en_names
    assert (
        len(
            {
                schemas_by_lang["zh"]["mcp"][0]["description"],
                schemas_by_lang["ja"]["mcp"][0]["description"],
                schemas_by_lang["en"]["mcp"][0]["description"],
            }
        )
        == 3
    )


def test_ai_system_prompt_language_guidance_in_zh_ja_en():
    prompts = {lang: get_utatan_system_prompt(lang) for lang in SUPPORTED_LANGS}
    assert len(set(prompts.values())) == 3
    assert UTATAN_SYSTEM_PROMPT == prompts["zh"]
    assert "简体中文" in prompts["zh"]
    assert "日本語" in prompts["ja"]
    assert "English" in prompts["en"]
    assert not _HAN_RE.search(prompts["en"])


def test_ai_curve_macros_tool_execution_and_exceptions_in_zh_ja_en():
    # 1. Curve macro ValueError messages localized across zh / ja / en
    for lang in SUPPORTED_LANGS:
        with lang_context(lang):
            with pytest.raises(ValueError) as exc_ch:
                curve_macros.draw_curve_keyframes(TrackParams(), "invalid_channel", [{"tick": 0, "value": 0.0}])
            assert "invalid_channel" in str(exc_ch.value)
            assert not _HAN_RE.search(str(exc_ch.value)) if lang == "en" else True

            with pytest.raises(ValueError) as exc_empty:
                curve_macros.draw_curve_keyframes(TrackParams(), "breathiness", [])
            assert str(exc_empty.value) == t("ai_tools.curve.empty_keyframes", lang=lang)

            with pytest.raises(ValueError) as exc_smooth:
                curve_macros.smooth_curve_range(TrackParams(), "breathiness", 480, 480)
            assert str(exc_smooth.value) == t("ai_tools.curve.smooth_invalid_range", lang=lang)

            with pytest.raises(ValueError) as exc_erase:
                curve_macros.erase_curve_range(TrackParams(), "breathiness", 960, 480)
            assert str(exc_erase.value) == t("ai_tools.curve.erase_invalid_range", lang=lang)

    # 2. Unknown tool error & live apply_vocal_gesture execution in zh / ja / en
    summaries: dict[str, str] = {}
    tx_titles: dict[str, str] = {}
    try:
        for lang in SUPPORTED_LANGS:
            live_workspace.reset()
            proj = create_empty_project()
            proj.tracks[0].notes = [
                NoteItem(id="n1", start_pos=480, length=480, original_length=480, key_number=64, lyric="a"),
                NoteItem(id="n2", start_pos=960, length=480, original_length=480, key_number=67, lyric="i"),
            ]
            live_workspace.sync_from_frontend(proj)

            with lang_context(lang):
                unknown_res = asyncio.run(execute_tool("nonexistent_tool_xyz", {}))
                assert unknown_res["ok"] is False
                assert unknown_res["error"] == t(
                    "ai_tools.exec.unknown_tool", lang=lang, name="nonexistent_tool_xyz"
                )

                res = asyncio.run(
                    execute_tool(
                        "apply_vocal_gesture",
                        {"gesture": "scoop", "note_ids": ["n1", "n2"]},
                        ToolExecutionContext(session_id="s1", turn_id="t1"),
                    )
                )
                assert res["ok"] is True
                summaries[lang] = res["summary"]
                txs = live_workspace.list_transactions()
                assert len(txs) == 1
                tx_titles[lang] = txs[0]["title"]
    finally:
        live_workspace.reset()

    assert len(set(summaries.values())) == 3
    assert len(set(tx_titles.values())) == 3
    assert not _HAN_RE.search(summaries["en"])
    assert not _HAN_RE.search(tx_titles["en"])


# ======================================================================
# 7. updater & desktop/main.py tri-lingual tests
# ======================================================================


def test_updater_localized_errors_and_startup_failure_rerendering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # Direct localized error helpers
    for lang in SUPPORTED_LANGS:
        with lang_context(lang):
            with pytest.raises(ValueError) as exc_ver:
                updater.version_key("not-a-semver")
            assert str(exc_ver.value) == t("updater.invalid_version_format", lang=lang)

            with pytest.raises(ValueError) as exc_rel:
                updater.select_release([{"tag_name": "invalid-tag"}], "1.0.0", "portable")
            assert str(exc_rel.value) == t("updater.invalid_release_tag", lang=lang)

            with pytest.raises(ValueError) as exc_info:
                updater.select_release("not-a-dict", "1.0.0", "portable")
            assert str(exc_info.value) == t("updater.invalid_release_info", lang=lang)

    # Startup prior failure spec dynamically re-renders across zh / ja / en on get_status()
    updates_dir = tmp_path / ".updates"
    updates_dir.mkdir(parents=True, exist_ok=True)
    (updates_dir / "failed").write_text("SHA256 mismatch", encoding="utf-8")

    mgr = updater.UpdateManager()
    monkeypatch.setattr(updater, "detect_distribution", lambda: ("portable", tmp_path, True))

    with lang_context("zh"):
        prior_msg = mgr.inspect_and_cleanup_startup(tmp_path)
    assert prior_msg == t("updater.prior_update_failed", lang="zh", reason="SHA256 mismatch")

    for lang in ("ja", "en", "zh"):
        with lang_context(lang):
            status = mgr.get_status()
        assert status["error"] == t("updater.prior_update_failed", lang=lang, reason="SHA256 mismatch")

    # start_download_and_apply captures request_lang and propagates it into background thread
    seen_thread_lang: list[str] = []
    done_evt = threading.Event()

    def _fake_worker_impl(self_mgr, release, mode, storage, use_mirrors, job_id, cancel_ev):
        seen_thread_lang.append(get_current_lang())
        with self_mgr._lock:
            self_mgr._phase = "idle"
            self_mgr._active_job_id = None
        done_evt.set()

    monkeypatch.setattr(updater.UpdateManager, "_download_verify_and_handoff_impl", _fake_worker_impl)
    set_runtime_lang("zh")
    with lang_context("ja"):
        with pytest.raises(ValueError) as exc_norel:
            mgr.start_download_and_apply(use_mirrors=False)
        assert str(exc_norel.value) == t("updater.no_release_available", lang="ja")

    mgr._release = {
        "version": "9.9.9",
        "tag": "v9.9.9",
        "package_name": "Utatan-9.9.9-portable.zip",
        "size": 1024,
    }
    with lang_context("ja"):
        mgr.start_download_and_apply(use_mirrors=False)
    assert done_evt.wait(timeout=5.0), "Background updater worker did not run in time"
    assert seen_thread_lang == ["ja"]


def _load_desktop_main_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("utatan_desktop_main_i18n", DESKTOP_MAIN_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_desktop_bridge_set_ui_language_window_titles_and_dialog_labels(
    monkeypatch: pytest.MonkeyPatch,
):
    desktop_main = _load_desktop_main_module()
    bridge = desktop_main.DesktopBridge()

    # Fake secondary windows: notepad uses set_title(), AI uses WinForms native.Text fallback
    class _FakeTitleWindow:
        def __init__(self) -> None:
            self.title = ""

        def set_title(self, new_title: str) -> None:
            self.title = new_title

    class _FakeNativeWindow:
        def __init__(self) -> None:
            self.native = SimpleNamespace(
                IsDisposed=False,
                InvokeRequired=False,
                Text="",
            )

    np_win = _FakeTitleWindow()
    ai_win = _FakeNativeWindow()
    bridge._notepad_window = np_win
    bridge._ai_window = ai_win

    for lang in ("ja", "en", "zh"):
        assert bridge.set_ui_language(lang) is True
        assert get_current_lang() == lang
        assert np_win.title == t("desktop.window.notepad_title", lang=lang)
        assert ai_win.native.Text == t("desktop.window.ai_title", lang=lang)

    # Invalid language returns False without changing state or window titles
    assert bridge.set_ui_language("xx-bad") is False
    assert get_current_lang() == "zh"
    assert np_win.title == t("desktop.window.notepad_title", lang="zh")

    # Verify native file dialog filter tuples across zh / ja / en
    recorded_file_types: list[tuple[str, ...]] = []

    class _FakeMainWindow:
        def create_file_dialog(self, _dialog_type, **kwargs):
            recorded_file_types.append(tuple(kwargs.get("file_types") or ()))
            return None

    fake_webview = SimpleNamespace(
        FileDialog=SimpleNamespace(OPEN="open", SAVE="save", FOLDER="folder"),
    )
    monkeypatch.setitem(sys.modules, "webview", fake_webview)
    bridge._window = _FakeMainWindow()

    for lang in SUPPORTED_LANGS:
        bridge.set_ui_language(lang)
        recorded_file_types.clear()

        bridge.pick_open_file()
        bridge.pick_save_file("demo", ".ustx")
        bridge.pick_diffsinger_archive()

        assert len(recorded_file_types) == 3
        open_ft, save_ft, ds_ft = recorded_file_types

        assert open_ft[1] == t("desktop.dialog.utatan_projects", lang=lang)
        assert open_ft[2] == t("desktop.dialog.all_files", lang=lang)
        assert open_ft[0].startswith(
            t("desktop.dialog.all_vocal_projects", lang=lang, patterns="").split("(", 1)[0]
        )

        assert save_ft == (
            t("desktop.dialog.project_file", lang=lang, ext=".ustx"),
            t("desktop.dialog.all_files", lang=lang),
        )
        assert ds_ft == (
            t("desktop.dialog.diffsinger_archive", lang=lang),
            t("desktop.dialog.zip_archives", lang=lang),
            t("desktop.dialog.openutau_packages", lang=lang),
        )
