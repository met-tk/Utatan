"""Utatan frameless native desktop launcher powered by pywebview (Windows WebView2) + local FastAPI engine."""

from __future__ import annotations

import json
import os
import socket
import stat
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path
from typing import Optional

import uvicorn

if not getattr(sys, "frozen", False):
    ROOT_DIR = Path(__file__).resolve().parents[1]
    BACKEND_DIR = ROOT_DIR / "backend"
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))

from app.adapters.format_hub import IN_PLACE_PATCHABLE_EXTS, get_allowed_open_exts  # noqa: E402
from app.core.runtime_paths import (  # noqa: E402
    ensure_owned_user_data_dir,
    get_app_root,
    get_bundle_root,
    is_frozen,
)
from app.core.security import (  # noqa: E402
    INSTANCE_ID,
    SESSION_TOKEN,
    authorize_open_path,
    authorize_save_path,
    authorize_voicebank_dir,
)
from app.core.updater import detect_distribution, update_manager  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402


def _bind_ephemeral_socket() -> tuple[socket.socket, int]:
    """Bind an OS-assigned exclusive loopback socket immediately to eliminate port TOCTOU races."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.listen(64)
    return sock, port


def _wait_for_verified_server(url: str, expected_instance_id: str, timeout: float = 12.0) -> bool:
    """Wait until our exact Utatan backend instance responds with its matching instance_id."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with opener.open(url, timeout=0.5) as resp:
                if resp.status == 200:
                    payload = json.loads(resp.read().decode("utf-8"))
                    if payload.get("instance_id") == expected_instance_id:
                        return True
        except Exception:
            time.sleep(0.12)
    return False


class DesktopBridge:
    """JS <-> Python native file dialog & frameless window control bridge."""

    def __init__(self) -> None:
        self._window = None
        self._is_maximized = False

    def attach(self, window) -> None:
        self._window = window

    def get_session_token(self) -> str:
        return SESSION_TOKEN

    def minimize_window(self) -> None:
        if self._window is not None:
            self._window.minimize()

    def toggle_maximize(self) -> bool:
        if self._window is None:
            return False
        is_max = self._is_maximized
        try:
            native = getattr(self._window, "native", None)
            if native is not None and hasattr(native, "WindowState"):
                is_max = str(native.WindowState).lower() == "maximized"
        except Exception:
            pass
        if is_max:
            self._window.restore()
            self._is_maximized = False
        else:
            self._window.maximize()
            self._is_maximized = True
        return self._is_maximized

    def close_window(self) -> None:
        if self._window is not None:
            self._window.destroy()

    def pick_open_file(self) -> Optional[str]:
        import webview

        if self._window is None:
            return None
        patterns = ";".join(f"*{ext}" for ext in sorted(get_allowed_open_exts()))
        file_types = (
            f"All Vocal Projects ({patterns})",
            "Utatan Projects (*.utatan;*.kroll)",
            "All Files (*.*)",
        )
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=file_types,
        )
        selected: Optional[str] = None
        if isinstance(result, (list, tuple)):
            selected = str(result[0]) if result else None
        elif result:
            selected = str(result)
        if selected:
            ext = Path(selected).suffix.lower()
            authorize_open_path(
                selected,
                allow_in_place_save=(ext in IN_PLACE_PATCHABLE_EXTS or ext in {".utatan", ".kroll"}),
            )
            return selected
        return None

    def pick_save_file(self, default_name: str, ext: str) -> Optional[str]:
        import webview

        if self._window is None:
            return None
        clean_ext = ext if ext.startswith(".") else f".{ext}"
        file_types = (f"Project (*{clean_ext})", "All Files (*.*)")
        result = self._window.create_file_dialog(
            webview.FileDialog.SAVE if hasattr(webview, "FileDialog") else webview.SAVE_DIALOG,
            save_filename=default_name,
            file_types=file_types,
        )
        chosen: Optional[str] = None
        if isinstance(result, (list, tuple)):
            chosen = str(result[0]) if result else None
        elif result:
            chosen = str(result)
        if chosen:
            authorize_save_path(chosen)
        return chosen

    def pick_voicebank_dir(self) -> Optional[str]:
        import webview

        if self._window is None:
            return None
        dialog_type = (
            webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
        )
        result = self._window.create_file_dialog(dialog_type, allow_multiple=False)
        selected: Optional[str] = None
        if isinstance(result, (list, tuple)):
            selected = str(result[0]) if result else None
        elif result:
            selected = str(result)
        if selected:
            authorize_voicebank_dir(selected)
            return selected
        return None


def main() -> None:
    # Support clean CLI self-check smoke test for packaged builds: Utatan.exe --self-check
    if "--self-check" in sys.argv:
        out_path: Optional[Path] = None
        if "--self-check-out" in sys.argv:
            idx = sys.argv.index("--self-check-out")
            if idx + 1 < len(sys.argv):
                out_path = Path(sys.argv[idx + 1])
        try:
            from app.adapters.format_hub import (
                create_empty_project,
                export_project_to_bytes,
                import_project_from_bytes,
                list_extended_formats,
                list_supported_formats,
            )
            from app.audio.embedded_singer import embedded_singer
            from app.core.models import EngineType, NoteItem, VocalRulesConfig
            from app.core.runtime_paths import get_frontend_dist, get_version, get_voicevox_runtime_dir
            from app.japanese.analyzer import analyze_japanese_lyrics

            dist_dir = get_frontend_dist()
            vv_dir = get_voicevox_runtime_dir()
            if not (dist_dir / "index.html").is_file():
                raise RuntimeError("Self-check failed: missing frontend dist/index.html")
            if not (vv_dir / "models" / "s0.vvm").is_file():
                raise RuntimeError("Self-check failed: missing embedded s0.vvm singing model")
            analyzed = analyze_japanese_lyrics("桜が咲く", VocalRulesConfig())
            if len(analyzed.morae) < 4:
                raise RuntimeError("Self-check failed: SudachiPy Japanese engine returned invalid morae")

            primary_fmts = list_supported_formats()
            missing_primary = [f["plugin"] for f in primary_fmts if not f["available"]]
            if missing_primary:
                raise RuntimeError(f"Self-check failed: unavailable primary LibreSVIP plugins: {missing_primary}")
            extended_fmts = list_extended_formats()
            if len(extended_fmts) < 15:
                raise RuntimeError(f"Self-check failed: expected >=15 extended plugins, got {len(extended_fmts)}")

            # Verify live multi-engine export + round-trip import inside frozen bundle (catches missing xsdata/yaml/construct)
            probe_proj = create_empty_project()
            probe_proj.tracks[0].notes = [
                NoteItem(id="sc_0", start_pos=480, length=240, original_length=240, key_number=64, lyric="さ"),
                NoteItem(id="sc_1", start_pos=720, length=240, original_length=240, key_number=67, lyric="く"),
                NoteItem(id="sc_2", start_pos=960, length=240, original_length=240, key_number=69, lyric="ら"),
                NoteItem(id="sc_3", start_pos=1200, length=480, original_length=480, key_number=72, lyric="-", is_slur=True),
            ]
            for eng in (
                EngineType.V4,
                EngineType.V6,
                EngineType.CEVIO,
                EngineType.SYNTHV,
                EngineType.OPENUTAU,
                EngineType.UTAU,
                EngineType.DIFFSINGER,
                EngineType.MIDI,
            ):
                blob, fname = export_project_to_bytes(probe_proj, eng)
                reimported = import_project_from_bytes(fname, blob)
                if not reimported.tracks or not reimported.tracks[0].notes:
                    raise RuntimeError(f"Self-check failed: round-trip empty for {eng.value}")

            status = embedded_singer.get_status()
            if not status.get("ready"):
                raise RuntimeError(f"Self-check failed: embedded AI singer not ready: {status}")
            singers_count = len(status.get("singers", []))
            msg = (
                f"Utatan {get_version()} self-check OK "
                f"(morae={len(analyzed.morae)}, singers={singers_count}, "
                f"primary_formats={len(primary_fmts)}, extended_formats={len(extended_fmts)})"
            )
            if out_path is not None:
                out_path.write_text(msg, encoding="utf-8")
            if sys.stdout is not None:
                print(msg)
            return
        except BaseException:
            tb = traceback.format_exc()
            if out_path is not None:
                try:
                    out_path.write_text(tb, encoding="utf-8")
                except OSError:
                    pass
            if sys.stderr is not None:
                print(tb, file=sys.stderr)
            os._exit(1)

    import webview

    storage_path: Optional[str] = None
    private_mode = True
    if is_frozen():
        try:
            mode, storage_root, _ = detect_distribution()
        except ValueError:
            mode, storage_root = "portable", get_app_root()

        if mode == "installed":
            data_dir = ensure_owned_user_data_dir()
            if data_dir is not None:
                wv_dir = data_dir / "webview"
                wv_dir.mkdir(parents=True, exist_ok=True)
                storage_path = str(wv_dir)
                private_mode = False
                # Clean stale installer payloads left behind by previous auto-updates
                updates_dir = data_dir / ".updates"
                if os.path.lexists(updates_dir) and not os.path.lexists(updates_dir / "worker.lock"):
                    try:
                        u_info = updates_dir.lstat()
                        u_reparse = bool(
                            getattr(u_info, "st_file_attributes", 0)
                            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
                        )
                        if stat.S_ISDIR(u_info.st_mode) and not stat.S_ISLNK(u_info.st_mode) and not u_reparse:
                            for leftover in updates_dir.glob("Utatan-*-setup-win-x64.exe"):
                                l_info = leftover.lstat()
                                if stat.S_ISREG(l_info.st_mode) and not stat.S_ISLNK(l_info.st_mode):
                                    leftover.unlink(missing_ok=True)
                    except OSError:
                        pass
        elif mode == "portable":
            wv_dir = storage_root / "data" / "webview"
            wv_dir.mkdir(parents=True, exist_ok=True)
            storage_path = str(wv_dir)
            private_mode = False

    icon_path: Optional[str] = None
    for cand in (
        get_bundle_root() / "installer" / "icon.ico",
        get_app_root() / "installer" / "icon.ico",
    ):
        if cand.is_file():
            icon_path = str(cand)
            break

    sock, port = _bind_ephemeral_socket()
    config = uvicorn.Config(
        fastapi_app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    ready = _wait_for_verified_server(f"{base_url}/api/health", INSTANCE_ID, timeout=12.0)
    if not ready:
        server.should_exit = True
        sock.close()
        raise RuntimeError("Utatan local backend failed identity verification during startup")

    # Only direct clicks on .pywebview-drag-region blank header elements initiate window drag
    webview.settings["DRAG_REGION_DIRECT_TARGET_ONLY"] = True

    bridge = DesktopBridge()
    window = webview.create_window(
        title="Utatan",
        url=base_url,
        width=1440,
        height=880,
        min_size=(1024, 660),
        background_color="#080a0e",
        frameless=True,
        easy_drag=False,
        resizable=True,
        js_api=bridge,
    )
    bridge.attach(window)

    def _shutdown_for_update() -> None:
        # Arm process-exit watchdog FIRST so a blocked cross-thread WinForms/WebView2 destroy can never stall the update
        watchdog = threading.Timer(2.0, lambda: os._exit(0))
        watchdog.daemon = True
        watchdog.start()
        server.should_exit = True
        try:
            bridge.close_window()
        except Exception:
            pass

    update_manager.set_shutdown_callback(_shutdown_for_update)
    try:
        webview.start(
            debug=False,
            private_mode=private_mode,
            storage_path=storage_path,
            icon=icon_path,
        )
    finally:
        server.should_exit = True
        try:
            sock.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
