"""Static registration of all backend i18n message modules (PyInstaller-compatible)."""

from __future__ import annotations

from app.i18n.modules import (
    ai_core,
    ai_tools,
    audio,
    common,
    desktop,
    formats,
    updater,
    voicebanks,
)
from app.i18n.registry import register_messages

register_messages("common", common.MESSAGES)
register_messages("formats", formats.MESSAGES)
register_messages("updater", updater.MESSAGES)
register_messages("desktop", desktop.MESSAGES)
register_messages("audio", audio.MESSAGES)
register_messages("voicebanks", voicebanks.MESSAGES)
register_messages("ai_core", ai_core.MESSAGES)
register_messages("ai_tools", ai_tools.MESSAGES)
