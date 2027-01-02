"""Utatan backend internationalization package."""

from __future__ import annotations

import app.i18n.modules  # noqa: F401 - register all domain message modules statically
from app.i18n.registry import (
    DEFAULT_FALLBACK_LANG,
    SUPPORTED_LANGS,
    detect_system_lang,
    get_all_messages,
    get_current_lang,
    lang_context,
    normalize_lang,
    parse_accept_language,
    register_messages,
    set_runtime_lang,
    t,
)

__all__ = [
    "SUPPORTED_LANGS",
    "DEFAULT_FALLBACK_LANG",
    "normalize_lang",
    "parse_accept_language",
    "detect_system_lang",
    "get_current_lang",
    "set_runtime_lang",
    "lang_context",
    "register_messages",
    "get_all_messages",
    "t",
]
