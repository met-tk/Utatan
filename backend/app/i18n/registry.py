"""Backend i18n registry, language detection, context propagation, and safe formatting."""

from __future__ import annotations

import ctypes
import json
import locale
import logging
import math
import os
import re
import stat
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Iterator, Mapping, Optional

logger = logging.getLogger("utatan.i18n")

SUPPORTED_LANGS: tuple[str, ...] = ("zh", "ja", "en")
DEFAULT_FALLBACK_LANG: str = "zh"

_LANG_TAG_RE = re.compile(r"^[a-z]{2,3}(?:-[a-z0-9]{1,8})*$")
_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?::([^{}]+))?\}")
_MAX_LANG_INPUT_LEN = 64
_MAX_ACCEPT_LANGUAGE_LEN = 1024
_MAX_ACCEPT_LANGUAGE_ITEMS = 32
_MAX_PREFERENCES_BYTES = 256 * 1024

_CURRENT_LANG: ContextVar[Optional[str]] = ContextVar("utatan_i18n_lang", default=None)
_RUNTIME_LANG_LOCK = threading.Lock()
_RUNTIME_LANG: Optional[str] = None
_PREFS_LANG_CHECKED: bool = False

_MESSAGES_LOCK = threading.Lock()
_MESSAGES: dict[str, dict[str, str]] = {}
_KEY_OWNERS: dict[str, str] = {}


def normalize_lang(raw: Optional[str]) -> Optional[str]:
    """Normalize language codes (e.g. zh-CN, ja-JP, jp, en-US) into 'zh' | 'ja' | 'en'."""
    if not isinstance(raw, str) or len(raw) > _MAX_LANG_INPUT_LEN:
        return None
    cleaned = raw.strip().lower().replace("_", "-")
    if not cleaned:
        return None
    # Strip POSIX locale encoding/modifier suffixes such as .UTF-8 or @euro
    tag = cleaned.split(".", 1)[0].split("@", 1)[0].strip()
    if not tag or not _LANG_TAG_RE.fullmatch(tag):
        return None
    primary = tag.split("-", 1)[0]
    if primary in ("zh", "zho", "chi"):
        return "zh"
    if primary in ("ja", "jp", "jpn"):
        return "ja"
    if primary in ("en", "eng"):
        return "en"
    return None


def parse_accept_language(header_value: Optional[str]) -> Optional[str]:
    """Parse an HTTP Accept-Language header by q-weight and return the first supported language."""
    if not isinstance(header_value, str) or not header_value.strip():
        return None

    bounded = header_value[:_MAX_ACCEPT_LANGUAGE_LEN]
    candidates: list[tuple[float, int, str]] = []
    for idx, raw_item in enumerate(bounded.split(",", _MAX_ACCEPT_LANGUAGE_ITEMS)[:_MAX_ACCEPT_LANGUAGE_ITEMS]):
        item = raw_item.strip()
        if not item:
            continue
        parts = [p.strip() for p in item.split(";")]
        lang_token = parts[0]
        if not lang_token or lang_token == "*":
            continue

        q_val = 1.0
        valid_q = True
        for param in parts[1:]:
            key, sep, val = param.partition("=")
            if sep and key.strip().lower() == "q":
                try:
                    parsed = float(val.strip())
                except ValueError:
                    valid_q = False
                    break
                if not math.isfinite(parsed) or parsed < 0.0 or parsed > 1.0:
                    valid_q = False
                    break
                q_val = parsed
        if not valid_q or q_val <= 0.0:
            continue

        norm = normalize_lang(lang_token)
        if norm is not None:
            candidates.append((q_val, idx, norm))

    if not candidates:
        return None
    candidates.sort(key=lambda entry: (-entry[0], entry[1]))
    return candidates[0][2]


def detect_system_lang() -> str:
    """Detect OS UI language (Windows GetUserDefaultUILanguage -> locale.getlocale -> 'zh')."""
    if os.name == "nt":
        try:
            lang_id = int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
            primary_id = lang_id & 0x3FF
            if primary_id == 0x04:
                return "zh"
            if primary_id == 0x11:
                return "ja"
            if primary_id == 0x09:
                return "en"
        except Exception:
            pass

    try:
        loc, _ = locale.getlocale()
        if isinstance(loc, str) and loc.strip():
            norm = normalize_lang(loc)
            if norm is not None:
                return norm
            low = loc.strip().lower()
            if low.startswith("chinese"):
                return "zh"
            if low.startswith("japanese"):
                return "ja"
            if low.startswith("english"):
                return "en"
    except Exception:
        pass

    return DEFAULT_FALLBACK_LANG


def _is_reparse_point(info: os.stat_result) -> bool:
    return bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _load_saved_preferences_lang_safe() -> Optional[str]:
    """Lazily read uiLanguage from saved settings.json without blocking or raising."""
    try:
        from app.core.runtime_paths import get_session_data_dir

        session_dir = get_session_data_dir()
        if session_dir is None or not os.path.lexists(session_dir):
            return None
        dir_info = session_dir.lstat()
        if (
            not stat.S_ISDIR(dir_info.st_mode)
            or stat.S_ISLNK(dir_info.st_mode)
            or _is_reparse_point(dir_info)
        ):
            return None
        target: Path = session_dir / "settings.json"
        if not os.path.lexists(target):
            return None
        info = target.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or stat.S_ISLNK(info.st_mode)
            or _is_reparse_point(info)
            or info.st_nlink != 1
            or info.st_size > _MAX_PREFERENCES_BYTES
        ):
            return None
        with target.open("rb") as fp:
            raw_bytes = fp.read(_MAX_PREFERENCES_BYTES + 1)
        if len(raw_bytes) > _MAX_PREFERENCES_BYTES:
            return None
        parsed = json.loads(raw_bytes.decode("utf-8"))
        if not isinstance(parsed, dict):
            return None
        return normalize_lang(parsed.get("uiLanguage"))
    except Exception:
        return None


def set_runtime_lang(lang: Optional[str]) -> str:
    """Set (or reset when None) the process-wide runtime UI language and return the active language."""
    global _RUNTIME_LANG, _PREFS_LANG_CHECKED
    if lang is None:
        with _RUNTIME_LANG_LOCK:
            _RUNTIME_LANG = None
            _PREFS_LANG_CHECKED = False
        return get_current_lang()

    norm = normalize_lang(lang)
    if norm is None:
        return get_current_lang()

    with _RUNTIME_LANG_LOCK:
        _RUNTIME_LANG = norm
        _PREFS_LANG_CHECKED = True
    return norm


def get_current_lang() -> str:
    """Return active UI language: request ContextVar -> runtime lang -> saved preferences -> system lang."""
    global _RUNTIME_LANG, _PREFS_LANG_CHECKED
    ctx_lang = _CURRENT_LANG.get()
    if ctx_lang is not None:
        return ctx_lang

    with _RUNTIME_LANG_LOCK:
        if _RUNTIME_LANG is not None:
            return _RUNTIME_LANG
        need_check = not _PREFS_LANG_CHECKED

    if need_check:
        saved_lang = _load_saved_preferences_lang_safe()
        with _RUNTIME_LANG_LOCK:
            if _RUNTIME_LANG is not None:
                return _RUNTIME_LANG
            _PREFS_LANG_CHECKED = True
            if saved_lang is not None:
                _RUNTIME_LANG = saved_lang
                return saved_lang

    return detect_system_lang()


@contextmanager
def lang_context(lang: Optional[str]) -> Iterator[Optional[str]]:
    """Temporarily bind a normalized language (or None to fall through) to the current async/thread context."""
    norm = normalize_lang(lang) if lang is not None else None
    token = _CURRENT_LANG.set(norm)
    try:
        yield norm
    finally:
        _CURRENT_LANG.reset(token)


def register_messages(module_name: str, messages: Mapping[str, Mapping[str, str]]) -> None:
    """Register localized message mappings from a domain module, warning on cross-module duplicate keys."""
    with _MESSAGES_LOCK:
        for key, translations in messages.items():
            prev_owner = _KEY_OWNERS.get(key)
            if prev_owner is not None and prev_owner != module_name:
                logger.warning(
                    "Duplicate i18n key '%s' registered by module '%s' (already owned by '%s')",
                    key,
                    module_name,
                    prev_owner,
                )
            _MESSAGES[key] = {str(lang_code): str(text) for lang_code, text in translations.items()}
            _KEY_OWNERS[key] = module_name


def get_all_messages() -> dict[str, dict[str, str]]:
    """Return a deep copy of all registered i18n messages for testing and integrity validation."""
    with _MESSAGES_LOCK:
        return {key: dict(entry) for key, entry in _MESSAGES.items()}


def _format_safe(template: str, kwargs: Mapping[str, Any]) -> str:
    """Single-pass safe placeholder substitution preserving missing variables without raising."""
    if not kwargs or "{" not in template:
        return template

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        spec = match.group(2)
        if name not in kwargs:
            return match.group(0)
        val = kwargs[name]
        if val is None:
            return ""
        if spec:
            try:
                return format(val, spec)
            except Exception:
                return str(val)
        return str(val)

    return _PLACEHOLDER_RE.sub(_replace, template)


def t(key: str, lang: Optional[str] = None, **kwargs: Any) -> str:
    """Translate message key using fallback chain target -> zh -> en -> key and safe formatting."""
    target = normalize_lang(lang) if lang is not None else None
    if target is None:
        target = get_current_lang()

    with _MESSAGES_LOCK:
        entry = _MESSAGES.get(key)

    if not entry:
        return key

    template = (
        entry.get(target)
        or entry.get(DEFAULT_FALLBACK_LANG)
        or entry.get("en")
    )
    if not template:
        return key

    return _format_safe(template, kwargs)
