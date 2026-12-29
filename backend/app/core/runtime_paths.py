"""Unified runtime path resolution for both development and frozen PyInstaller distributions."""

from __future__ import annotations

import ctypes
import os
import stat
import sys
from pathlib import Path

APP_ID = "io.github.met-tk.Utatan"
APP_NAME = "Utatan"
OWNED_MARKER = ".utatan-owned"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_app_root() -> Path:
    """Return directory containing Utatan.exe (frozen) or repository root (development)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


def get_bundle_root() -> Path:
    """Return PyInstaller _MEIPASS data root (frozen) or repository root (development)."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass).resolve()
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


def get_frontend_dist() -> Path:
    for cand in (
        get_bundle_root() / "frontend" / "dist",
        get_app_root() / "frontend" / "dist",
    ):
        if (cand / "index.html").is_file():
            return cand
    return get_app_root() / "frontend" / "dist"


def get_voicevox_runtime_dir() -> Path:
    for cand in (
        get_app_root() / "runtime" / "voicevox",
        get_bundle_root() / "runtime" / "voicevox",
        get_app_root() / "backend" / "runtime" / "voicevox",
        get_bundle_root() / "backend" / "runtime" / "voicevox",
    ):
        if cand.is_dir():
            return cand
    return get_app_root() / "backend" / "runtime" / "voicevox"


def get_version() -> str:
    for base in (get_app_root(), get_bundle_root()):
        vf = base / "VERSION"
        if vf.is_file():
            try:
                text = vf.read_text(encoding="ascii").strip()
                if text:
                    return text
            except OSError:
                continue
    return "1.0.0"


def get_local_appdata() -> Path | None:
    if os.name != "nt":
        return None
    buf = ctypes.create_unicode_buffer(260)
    # CSIDL_LOCAL_APPDATA = 0x001c
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x1C, None, 0, buf) != 0 or not buf.value:
        env_val = os.environ.get("LOCALAPPDATA")
        return Path(env_val) if env_val else None
    return Path(buf.value)


def get_install_paths() -> tuple[Path | None, Path | None]:
    """Return (expected_install_dir, user_data_dir) under %LOCALAPPDATA% on Windows."""
    base = get_local_appdata()
    if base is None:
        return None, None
    return base / "Programs" / APP_NAME, base / APP_NAME


def _is_reparse_or_symlink(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    is_reparse = bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )
    return stat.S_ISLNK(info.st_mode) or is_reparse


def ensure_owned_user_data_dir() -> Path | None:
    """Create %LOCALAPPDATA%\\Utatan with ownership marker for clean verified uninstallation."""
    _, data_dir = get_install_paths()
    if data_dir is None:
        return None
    try:
        for anc in (data_dir.parent, data_dir):
            if os.path.lexists(anc) and _is_reparse_or_symlink(anc):
                return None
        data_dir.mkdir(parents=True, exist_ok=True)
        if _is_reparse_or_symlink(data_dir):
            return None
        marker = data_dir / OWNED_MARKER
        if os.path.lexists(marker):
            if _is_reparse_or_symlink(marker):
                return None
        else:
            marker.write_text(APP_ID, encoding="ascii")
        return data_dir
    except OSError:
        return None


def get_session_data_dir() -> Path | None:
    """Return safe, private directory for session autosave (installed, portable, or dev)."""
    if is_frozen():
        app_root = get_app_root()
        if os.path.lexists(app_root / "installed.json"):
            return ensure_owned_user_data_dir()
        data_dir = app_root / "data"
        try:
            if os.path.lexists(app_root) and _is_reparse_or_symlink(app_root):
                return None
            if os.path.lexists(data_dir) and _is_reparse_or_symlink(data_dir):
                return None
            data_dir.mkdir(parents=True, exist_ok=True)
            if _is_reparse_or_symlink(data_dir):
                return None
            return data_dir
        except OSError:
            return None

    dev_dir = get_app_root() / ".cache" / "session"
    try:
        dev_dir.mkdir(parents=True, exist_ok=True)
        return dev_dir
    except OSError:
        return None


def get_voicebanks_dir(*, create: bool = False) -> Path | None:
    """Return safe voicebanks storage directory (installed, portable, or development)."""
    app_root = get_app_root()
    if is_frozen():
        if os.path.lexists(app_root / "installed.json"):
            if create:
                base = ensure_owned_user_data_dir()
            else:
                _, base = get_install_paths()
                if base is not None:
                    for anc in (base.parent, base):
                        if os.path.lexists(anc) and _is_reparse_or_symlink(anc):
                            return None
            if base is None:
                return None
            vb_dir = base / "voicebanks"
            try:
                if os.path.lexists(vb_dir):
                    if _is_reparse_or_symlink(vb_dir) or not vb_dir.is_dir():
                        return None
                elif create:
                    vb_dir.mkdir(parents=True, exist_ok=True)
                    if _is_reparse_or_symlink(vb_dir):
                        return None
                return vb_dir
            except OSError:
                return None

        data_dir = app_root / "data"
        vb_dir = data_dir / "voicebanks"
        try:
            for anc in (app_root, data_dir, vb_dir):
                if os.path.lexists(anc) and _is_reparse_or_symlink(anc):
                    return None
            if os.path.lexists(vb_dir) and not vb_dir.is_dir():
                return None
            if create:
                vb_dir.mkdir(parents=True, exist_ok=True)
                if _is_reparse_or_symlink(data_dir) or _is_reparse_or_symlink(vb_dir):
                    return None
            return vb_dir
        except OSError:
            return None

    data_dir = app_root / "data"
    vb_dir = data_dir / "voicebanks"
    try:
        for anc in (data_dir, vb_dir):
            if os.path.lexists(anc) and _is_reparse_or_symlink(anc):
                return None
        if os.path.lexists(vb_dir) and not vb_dir.is_dir():
            return None
        if create:
            vb_dir.mkdir(parents=True, exist_ok=True)
            if _is_reparse_or_symlink(data_dir) or _is_reparse_or_symlink(vb_dir):
                return None
        return vb_dir
    except OSError:
        return None
