"""Desktop shell (pywebview) window titles and native file dialog filter i18n messages."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "desktop.window.notepad_title": {
        "zh": "Utatan 歌词本",
        "ja": "Utatan 歌詞ノート",
        "en": "Utatan Notepad",
    },
    "desktop.window.ai_title": {
        "zh": "Utatan AI",
        "ja": "Utatan AI アシスタント",
        "en": "Utatan AI Assistant",
    },
    "desktop.dialog.all_vocal_projects": {
        "zh": "所有歌声工程 ({patterns})",
        "ja": "すべての歌声プロジェクト ({patterns})",
        "en": "All Vocal Projects ({patterns})",
    },
    "desktop.dialog.utatan_projects": {
        "zh": "Utatan 工程 (*.utatan;*.kroll)",
        "ja": "Utatan プロジェクト (*.utatan;*.kroll)",
        "en": "Utatan Projects (*.utatan;*.kroll)",
    },
    "desktop.dialog.project_file": {
        "zh": "工程文件 (*{ext})",
        "ja": "プロジェクトファイル (*{ext})",
        "en": "Project (*{ext})",
    },
    "desktop.dialog.all_files": {
        "zh": "所有文件 (*.*)",
        "ja": "すべてのファイル (*.*)",
        "en": "All Files (*.*)",
    },
    "desktop.dialog.diffsinger_archive": {
        "zh": "DiffSinger 声库压缩包 (*.zip;*.oudep)",
        "ja": "DiffSinger 音源アーカイブ (*.zip;*.oudep)",
        "en": "DiffSinger Voicebank Archive (*.zip;*.oudep)",
    },
    "desktop.dialog.zip_archives": {
        "zh": "ZIP 压缩包 (*.zip)",
        "ja": "ZIP アーカイブ (*.zip)",
        "en": "ZIP Archives (*.zip)",
    },
    "desktop.dialog.openutau_packages": {
        "zh": "OpenUtau 声库包 (*.oudep)",
        "ja": "OpenUtau パッケージ (*.oudep)",
        "en": "OpenUtau Packages (*.oudep)",
    },
}
