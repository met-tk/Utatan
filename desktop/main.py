"""Utatan frameless native desktop launcher powered by pywebview (Windows WebView2) + local FastAPI engine."""

from __future__ import annotations

import asyncio
import ctypes
import importlib
import inspect
import json
import math
import os
import re
import secrets
import socket
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

if not getattr(sys, "frozen", False):
    ROOT_DIR = Path(__file__).resolve().parents[1]
    BACKEND_DIR = ROOT_DIR / "backend"
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))


def _run_mcp_stdio_cli() -> int:
    """Run the standalone JSON-RPC MCP stdio bridge without loading GUI or polluting stdout."""
    try:
        mod = importlib.import_module("app.ai.mcp_stdio_bridge")
        run_fn = getattr(mod, "run_stdio_bridge", None)
        if not callable(run_fn):
            raise RuntimeError("app.ai.mcp_stdio_bridge.run_stdio_bridge is unavailable")
        result = run_fn()
        if inspect.iscoroutine(result):
            result = asyncio.run(result)
        if isinstance(result, int) and not isinstance(result, bool):
            return int(result)
        return 0
    except KeyboardInterrupt:
        return 0
    except SystemExit as exc:
        code = exc.code
        if code is None:
            return 0
        return int(code) if isinstance(code, int) and not isinstance(code, bool) else 1
    except BaseException:
        if sys.stderr is not None:
            print(traceback.format_exc(), file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__" and "--mcp-stdio" in sys.argv:
    sys.exit(_run_mcp_stdio_cli())

import uvicorn  # noqa: E402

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
    authorize_diffsinger_archive,
    authorize_open_path,
    authorize_save_path,
    authorize_voicebank_dir,
)
from app.core.updater import detect_distribution, update_manager  # noqa: E402
from app.i18n import normalize_lang, set_runtime_lang, t  # noqa: E402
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


WM_QUERYOPEN = 0x0013
WM_GETMINMAXINFO = 0x0024
WM_NCDESTROY = 0x0082
WM_NCLBUTTONDOWN = 0x00A1
WM_SYSCOMMAND = 0x0112
SC_SIZE = 0xF000
MONITOR_DEFAULTTONEAREST = 0x00000002
MONITORINFOF_PRIMARY = 0x00000001

GWL_STYLE = -16
WS_MINIMIZEBOX = 0x00020000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
FRAMELESS_TASKBAR_STYLES = WS_MINIMIZEBOX | WS_SYSMENU

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

HTCAPTION = 2
HTLEFT = 10
HTRIGHT = 11
HTTOP = 12
HTTOPLEFT = 13
HTTOPRIGHT = 14
HTBOTTOM = 15
HTBOTTOMLEFT = 16
HTBOTTOMRIGHT = 17

RESIZE_EDGE_TO_HT: dict[str, int] = {
    "left": HTLEFT,
    "right": HTRIGHT,
    "top": HTTOP,
    "top-left": HTTOPLEFT,
    "top-right": HTTOPRIGHT,
    "bottom": HTBOTTOM,
    "bottom-left": HTBOTTOMLEFT,
    "bottom-right": HTBOTTOMRIGHT,
}

ABM_GETSTATE = 0x00000004
ABM_GETTASKBARPOS = 0x00000005
ABM_GETAUTOHIDEBAR = 0x00000007
ABM_GETAUTOHIDEBAREX = 0x0000000B
ABS_AUTOHIDE = 0x00000001
ABE_LEFT = 0
ABE_TOP = 1
ABE_RIGHT = 2
ABE_BOTTOM = 3

AUTO_HIDE_TASKBAR_INSET_PX = 2
DEFAULT_MIN_SIZE = (1024, 660)
NOTEPAD_MIN_WIDTH = 240
NOTEPAD_MAX_WIDTH = 960
NOTEPAD_MIN_HEIGHT = 180
NOTEPAD_MAX_HEIGHT = 960
NOTEPAD_DEFAULT_WIDTH = 340
NOTEPAD_DEFAULT_HEIGHT = 420
NOTEPAD_COLLAPSED_HEIGHT = 40
NOTEPAD_MIN_OPACITY = 0.35
NOTEPAD_MAX_OPACITY = 1.0
AI_WINDOW_MIN_WIDTH = 320
AI_WINDOW_MAX_WIDTH = 960
AI_WINDOW_MIN_HEIGHT = 260
AI_WINDOW_MAX_HEIGHT = 1100
AI_WINDOW_DEFAULT_WIDTH = 410
AI_WINDOW_DEFAULT_HEIGHT = 620
AI_WINDOW_COLLAPSED_HEIGHT = 44
AI_WINDOW_MIN_OPACITY = 0.35
AI_WINDOW_MAX_OPACITY = 1.0
_HEX_BG_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_LOOPBACK_BASE_URL_RE = re.compile(r"^http://127\.0\.0\.1:\d{1,5}$")
_NOTEPAD_CLOSE_HANDLERS_LOCK = threading.Lock()
_NOTEPAD_CLOSE_HANDLERS: dict[str, Callable[[], bool]] = {}
_AI_CLOSE_HANDLERS_LOCK = threading.Lock()
_AI_CLOSE_HANDLERS: dict[str, Callable[[], bool]] = {}


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _MINMAXINFO(ctypes.Structure):
    _fields_ = [
        ("ptReserved", _POINT),
        ("ptMaxSize", _POINT),
        ("ptMaxPosition", _POINT),
        ("ptMinTrackSize", _POINT),
        ("ptMaxTrackSize", _POINT),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", ctypes.c_uint32),
    ]


class _APPBARDATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("hWnd", ctypes.c_void_p),
        ("uCallbackMessage", ctypes.c_uint32),
        ("uEdge", ctypes.c_uint32),
        ("rc", _RECT),
        ("lParam", ctypes.c_ssize_t),
    ]


_HWND = ctypes.c_void_p
_UINT = ctypes.c_uint32
_WPARAM = ctypes.c_size_t
_LPARAM = ctypes.c_ssize_t
_LRESULT = ctypes.c_ssize_t
_UINT_PTR = ctypes.c_size_t
_DWORD_PTR = ctypes.c_size_t

if os.name == "nt":
    _SUBCLASSPROC = ctypes.WINFUNCTYPE(
        _LRESULT,
        _HWND,
        _UINT,
        _WPARAM,
        _LPARAM,
        _UINT_PTR,
        _DWORD_PTR,
    )
else:
    _SUBCLASSPROC = None


_USER32 = None
_SHELL32 = None
_COMCTL32 = None
_WINFORMS_ACTION_CLS = None
_WORKAREA_SUBCLASS_REGISTRY_LOCK = threading.Lock()
_WORKAREA_SUBCLASS_REGISTRY: dict[tuple[int, int], tuple[Any, Any]] = {}
_WORKAREA_SUBCLASS_ID_SEQ = 0


def _get_user32():
    global _USER32
    if _USER32 is None and os.name == "nt":
        dll = ctypes.WinDLL("user32", use_last_error=True)
        dll.MonitorFromWindow.argtypes = [_HWND, ctypes.c_uint32]
        dll.MonitorFromWindow.restype = ctypes.c_void_p
        dll.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MONITORINFO)]
        dll.GetMonitorInfoW.restype = ctypes.c_int
        dll.IsWindow.argtypes = [_HWND]
        dll.IsWindow.restype = ctypes.c_int
        dll.IsZoomed.argtypes = [_HWND]
        dll.IsZoomed.restype = ctypes.c_int
        dll.IsIconic.argtypes = [_HWND]
        dll.IsIconic.restype = ctypes.c_int
        dll.GetWindowLongW.argtypes = [_HWND, ctypes.c_int]
        dll.GetWindowLongW.restype = ctypes.c_long
        dll.SetWindowLongW.argtypes = [_HWND, ctypes.c_int, ctypes.c_long]
        dll.SetWindowLongW.restype = ctypes.c_long
        dll.SetWindowPos.argtypes = [
            _HWND,
            _HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint32,
        ]
        dll.SetWindowPos.restype = ctypes.c_int
        dll.ReleaseCapture.argtypes = []
        dll.ReleaseCapture.restype = ctypes.c_int
        dll.SendMessageW.argtypes = [
            _HWND,
            _UINT,
            _WPARAM,
            _LPARAM,
        ]
        dll.SendMessageW.restype = _LRESULT
        if hasattr(dll, "GetDpiForWindow"):
            dll.GetDpiForWindow.argtypes = [_HWND]
            dll.GetDpiForWindow.restype = ctypes.c_uint32
        _USER32 = dll
    return _USER32


def _get_comctl32():
    global _COMCTL32
    if _COMCTL32 is None and os.name == "nt":
        dll = ctypes.WinDLL("comctl32", use_last_error=True)
        dll.SetWindowSubclass.argtypes = [_HWND, _SUBCLASSPROC, _UINT_PTR, _DWORD_PTR]
        dll.SetWindowSubclass.restype = ctypes.c_int
        dll.RemoveWindowSubclass.argtypes = [_HWND, _SUBCLASSPROC, _UINT_PTR]
        dll.RemoveWindowSubclass.restype = ctypes.c_int
        dll.DefSubclassProc.argtypes = [_HWND, _UINT, _WPARAM, _LPARAM]
        dll.DefSubclassProc.restype = _LRESULT
        _COMCTL32 = dll
    return _COMCTL32


def _get_winforms_action_cls():
    global _WINFORMS_ACTION_CLS
    if _WINFORMS_ACTION_CLS is not None:
        return _WINFORMS_ACTION_CLS
    if os.name != "nt":
        return None
    try:
        import clr  # noqa: F401
        from System import Action

        _WINFORMS_ACTION_CLS = Action
        return _WINFORMS_ACTION_CLS
    except Exception:
        return None


def _make_winforms_action(fn: Callable[[], None]):
    action_cls = _get_winforms_action_cls()
    if action_cls is not None:
        try:
            return action_cls(fn)
        except Exception:
            pass
    return fn


def _get_shell32():
    global _SHELL32
    if _SHELL32 is None and os.name == "nt":
        dll = ctypes.WinDLL("shell32", use_last_error=True)
        dll.SHAppBarMessage.argtypes = [ctypes.c_uint32, ctypes.POINTER(_APPBARDATA)]
        dll.SHAppBarMessage.restype = ctypes.c_size_t
        _SHELL32 = dll
    return _SHELL32


def _extract_hwnd(native) -> int:
    """Extract a 64-bit safe integer HWND from a WinForms Form or mock native object."""
    if native is None:
        return 0
    try:
        if getattr(native, "IsDisposed", False):
            return 0
        if hasattr(native, "IsHandleCreated") and not native.IsHandleCreated:
            return 0
        handle = getattr(native, "Handle", None)
        if handle is None:
            return 0
        if hasattr(handle, "ToInt64"):
            return int(handle.ToInt64())
        return int(handle)
    except Exception:
        return 0


def start_native_window_drag(hwnd: int, *, user32=None) -> bool:
    """Trigger native Win32 modal caption drag (WM_NCLBUTTONDOWN + HTCAPTION) on hwnd."""
    if isinstance(hwnd, bool):
        return False
    try:
        hwnd_int = int(hwnd)
    except Exception:
        return False
    if hwnd_int <= 0:
        return False

    dll = user32
    if dll is None:
        if os.name != "nt":
            return False
        dll = _get_user32()
    if dll is None:
        return False

    try:
        dll.ReleaseCapture()
        dll.SendMessageW(hwnd_int, WM_NCLBUTTONDOWN, HTCAPTION, 0)
        return True
    except Exception:
        return False


def start_native_window_resize(hwnd: int, edge: str, *, user32=None) -> bool:
    """Trigger native Win32 modal edge/corner resize on hwnd for a whitelisted 8-direction edge."""
    if not isinstance(edge, str):
        return False
    ht_code = RESIZE_EDGE_TO_HT.get(edge)
    if ht_code is None:
        return False
    if isinstance(hwnd, bool):
        return False
    try:
        hwnd_int = int(hwnd)
    except Exception:
        return False
    if hwnd_int <= 0:
        return False

    dll = user32
    if dll is None:
        if os.name != "nt":
            return False
        dll = _get_user32()
    if dll is None:
        return False

    try:
        dll.ReleaseCapture()
        dll.SendMessageW(hwnd_int, WM_NCLBUTTONDOWN, ht_code, 0)
        return True
    except Exception:
        return False


def _win32_is_zoomed(hwnd: int) -> bool:
    if not hwnd or os.name != "nt":
        return False
    user32 = _get_user32()
    if user32 is None:
        return False
    return bool(user32.IsZoomed(hwnd))


def _query_monitor_info(hwnd: int) -> Optional[tuple[tuple[int, int, int, int], tuple[int, int, int, int], bool]]:
    """Query (rcMonitor, rcWork, is_primary) for the monitor containing hwnd."""
    if not hwnd or os.name != "nt":
        return None
    user32 = _get_user32()
    if user32 is None:
        return None
    hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not hmon:
        return None
    mi = _MONITORINFO()
    mi.cbSize = ctypes.sizeof(_MONITORINFO)
    if not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
        return None
    rc_monitor = (
        int(mi.rcMonitor.left),
        int(mi.rcMonitor.top),
        int(mi.rcMonitor.right),
        int(mi.rcMonitor.bottom),
    )
    rc_work = (
        int(mi.rcWork.left),
        int(mi.rcWork.top),
        int(mi.rcWork.right),
        int(mi.rcWork.bottom),
    )
    is_primary = bool(mi.dwFlags & MONITORINFOF_PRIMARY)
    return rc_monitor, rc_work, is_primary


def _detect_autohide_taskbar_edges(
    rc_monitor: tuple[int, int, int, int], is_primary: bool
) -> tuple[int, ...]:
    """Detect monitor edges hosting an auto-hide taskbar so maximized frameless windows never block reveal."""
    if os.name != "nt":
        return ()
    shell32 = _get_shell32()
    if shell32 is None:
        return ()
    try:
        state_data = _APPBARDATA()
        state_data.cbSize = ctypes.sizeof(_APPBARDATA)
        state = shell32.SHAppBarMessage(ABM_GETSTATE, ctypes.byref(state_data))
        if (state & ABS_AUTOHIDE) == 0:
            return ()

        edges: list[int] = []
        for edge in (ABE_LEFT, ABE_TOP, ABE_RIGHT, ABE_BOTTOM):
            abd = _APPBARDATA()
            abd.cbSize = ctypes.sizeof(_APPBARDATA)
            abd.uEdge = edge
            abd.rc = _RECT(*rc_monitor)
            if shell32.SHAppBarMessage(ABM_GETAUTOHIDEBAREX, ctypes.byref(abd)):
                edges.append(edge)

        if not edges and is_primary:
            for edge in (ABE_LEFT, ABE_TOP, ABE_RIGHT, ABE_BOTTOM):
                abd = _APPBARDATA()
                abd.cbSize = ctypes.sizeof(_APPBARDATA)
                abd.uEdge = edge
                if shell32.SHAppBarMessage(ABM_GETAUTOHIDEBAR, ctypes.byref(abd)):
                    edges.append(edge)

        if not edges and is_primary:
            pos_data = _APPBARDATA()
            pos_data.cbSize = ctypes.sizeof(_APPBARDATA)
            if shell32.SHAppBarMessage(ABM_GETTASKBARPOS, ctypes.byref(pos_data)):
                if pos_data.uEdge in (ABE_LEFT, ABE_TOP, ABE_RIGHT, ABE_BOTTOM):
                    edges.append(int(pos_data.uEdge))

        return tuple(edges)
    except Exception:
        return ()


def _get_window_dpi_scale(hwnd: int) -> float:
    if not hwnd or os.name != "nt":
        return 1.0
    user32 = _get_user32()
    if user32 is None:
        return 1.0
    get_dpi = getattr(user32, "GetDpiForWindow", None)
    if get_dpi is None:
        return 1.0
    try:
        dpi = int(get_dpi(hwnd))
        if dpi > 0:
            return dpi / 96.0
    except Exception:
        pass
    return 1.0


def compute_workarea_minmax(
    rc_monitor: tuple[int, int, int, int],
    rc_work: tuple[int, int, int, int],
    *,
    autohide_edges: tuple[int, ...] = (),
    min_logical_size: tuple[int, int] = DEFAULT_MIN_SIZE,
    dpi_scale: float = 1.0,
    current_min_track: tuple[int, int] = (0, 0),
    current_max_track: tuple[int, int] = (0, 0),
    autohide_inset: int = AUTO_HIDE_TASKBAR_INSET_PX,
) -> dict[str, tuple[int, int]]:
    """Compute Win32 MINMAXINFO fields that strictly fit a frameless window into monitor rcWork."""
    mon_left, mon_top, mon_right, mon_bottom = rc_monitor
    work_left, work_top, work_right, work_bottom = rc_work

    if work_right <= work_left or work_bottom <= work_top:
        work_left, work_top, work_right, work_bottom = mon_left, mon_top, mon_right, mon_bottom

    # Only inset an edge that still touches rcMonitor (auto-hide taskbar active) so docked taskbars stay seamless.
    if autohide_edges and autohide_inset > 0:
        inset = int(autohide_inset)
        if ABE_LEFT in autohide_edges and work_left == mon_left and (work_right - (work_left + inset)) >= 1:
            work_left += inset
        if ABE_TOP in autohide_edges and work_top == mon_top and (work_bottom - (work_top + inset)) >= 1:
            work_top += inset
        if ABE_RIGHT in autohide_edges and work_right == mon_right and ((work_right - inset) - work_left) >= 1:
            work_right -= inset
        if ABE_BOTTOM in autohide_edges and work_bottom == mon_bottom and ((work_bottom - inset) - work_top) >= 1:
            work_bottom -= inset

    max_pos_x = work_left - mon_left
    max_pos_y = work_top - mon_top
    max_w = max(1, work_right - work_left)
    max_h = max(1, work_bottom - work_top)

    scale = float(dpi_scale) if dpi_scale and dpi_scale > 0 else 1.0
    if min_logical_size and min_logical_size[0] > 0 and min_logical_size[1] > 0:
        desired_min_w = max(1, int(round(min_logical_size[0] * scale)))
        desired_min_h = max(1, int(round(min_logical_size[1] * scale)))
    else:
        desired_min_w = max(0, int(current_min_track[0]))
        desired_min_h = max(0, int(current_min_track[1]))

    min_track_w = min(desired_min_w, max_w) if desired_min_w > 0 else 0
    min_track_h = min(desired_min_h, max_h) if desired_min_h > 0 else 0

    cur_max_track_w, cur_max_track_h = int(current_max_track[0]), int(current_max_track[1])
    max_track_w = max(cur_max_track_w, max_w) if cur_max_track_w > 0 else cur_max_track_w
    max_track_h = max(cur_max_track_h, max_h) if cur_max_track_h > 0 else cur_max_track_h

    return {
        "max_position": (max_pos_x, max_pos_y),
        "max_size": (max_w, max_h),
        "min_track_size": (min_track_w, min_track_h),
        "max_track_size": (max_track_w, max_track_h),
    }


def apply_workarea_to_minmaxinfo(
    hwnd: int,
    lparam: int,
    *,
    min_logical_size: tuple[int, int] = DEFAULT_MIN_SIZE,
    monitor_info_provider: Optional[
        Callable[[int], Optional[tuple[tuple[int, int, int, int], tuple[int, int, int, int], bool]]]
    ] = None,
    autohide_edges_provider: Optional[
        Callable[[tuple[int, int, int, int], bool], tuple[int, ...]]
    ] = None,
    dpi_scale_provider: Optional[Callable[[int], float]] = None,
) -> bool:
    """Populate a live Win32 MINMAXINFO structure at lparam using the current monitor's WorkingArea."""
    if hwnd <= 0 or lparam <= 0:
        return False

    query_monitor = monitor_info_provider or _query_monitor_info
    info = query_monitor(hwnd)
    if info is None:
        return False
    rc_monitor, rc_work, is_primary = info

    autohide_edges: tuple[int, ...] = ()
    if any(rc_work[i] == rc_monitor[i] for i in range(4)):
        detect_autohide = autohide_edges_provider or _detect_autohide_taskbar_edges
        autohide_edges = detect_autohide(rc_monitor, is_primary)

    query_dpi = dpi_scale_provider or _get_window_dpi_scale
    dpi_scale = query_dpi(hwnd)

    mmi = _MINMAXINFO.from_address(lparam)
    computed = compute_workarea_minmax(
        rc_monitor,
        rc_work,
        autohide_edges=autohide_edges,
        min_logical_size=min_logical_size,
        dpi_scale=dpi_scale,
        current_min_track=(int(mmi.ptMinTrackSize.x), int(mmi.ptMinTrackSize.y)),
        current_max_track=(int(mmi.ptMaxTrackSize.x), int(mmi.ptMaxTrackSize.y)),
    )

    mmi.ptMaxPosition.x, mmi.ptMaxPosition.y = computed["max_position"]
    mmi.ptMaxSize.x, mmi.ptMaxSize.y = computed["max_size"]
    if computed["min_track_size"][0] > 0:
        mmi.ptMinTrackSize.x = computed["min_track_size"][0]
    if computed["min_track_size"][1] > 0:
        mmi.ptMinTrackSize.y = computed["min_track_size"][1]
    if computed["max_track_size"][0] > 0:
        mmi.ptMaxTrackSize.x = computed["max_track_size"][0]
    if computed["max_track_size"][1] > 0:
        mmi.ptMaxTrackSize.y = computed["max_track_size"][1]
    return True


def ensure_frameless_taskbar_styles(hwnd: int, *, user32=None) -> bool:
    """Ensure WS_MINIMIZEBOX | WS_SYSMENU exist on a frameless HWND for native taskbar restore."""
    if isinstance(hwnd, bool):
        return False
    try:
        hwnd_int = int(hwnd)
    except Exception:
        return False
    if hwnd_int <= 0:
        return False

    use_native_last_error = user32 is None
    dll = user32
    if dll is None:
        if os.name != "nt":
            return False
        dll = _get_user32()
    if dll is None:
        return False

    try:
        is_window = getattr(dll, "IsWindow", None)
        if callable(is_window) and not is_window(hwnd_int):
            return False

        if use_native_last_error:
            ctypes.set_last_error(0)
        raw_style = dll.GetWindowLongW(hwnd_int, GWL_STYLE)
        if raw_style == 0 and use_native_last_error and ctypes.get_last_error() != 0:
            return False

        current_style_u32 = int(raw_style) & 0xFFFFFFFF
        required = FRAMELESS_TASKBAR_STYLES
        if (current_style_u32 & required) == required:
            return True

        updated_style_u32 = (current_style_u32 | required) & 0xFFFFFFFF
        updated_style_i32 = ctypes.c_int32(updated_style_u32).value

        if use_native_last_error:
            ctypes.set_last_error(0)
        prev_style = dll.SetWindowLongW(hwnd_int, GWL_STYLE, updated_style_i32)
        if prev_style == 0 and use_native_last_error and ctypes.get_last_error() != 0:
            return False

        swp_flags = (
            SWP_NOMOVE
            | SWP_NOSIZE
            | SWP_NOZORDER
            | SWP_NOACTIVATE
            | SWP_FRAMECHANGED
        )
        return bool(dll.SetWindowPos(hwnd_int, None, 0, 0, 0, 0, swp_flags))
    except Exception:
        return False


def _next_workarea_subclass_id() -> int:
    global _WORKAREA_SUBCLASS_ID_SEQ
    with _WORKAREA_SUBCLASS_REGISTRY_LOCK:
        _WORKAREA_SUBCLASS_ID_SEQ += 1
        return _WORKAREA_SUBCLASS_ID_SEQ


class _Win32WorkAreaSubclassHook:
    """Win32 comctl32 window subclass hook for frameless work-area clamping and taskbar styles."""

    def __init__(
        self,
        form: Any,
        min_logical_size: tuple[int, int] = DEFAULT_MIN_SIZE,
        *,
        comctl32=None,
        user32=None,
    ) -> None:
        self._form = form
        self._min_logical_size = min_logical_size
        self._comctl32 = comctl32
        self._user32 = user32
        self._hwnd: int = 0
        self._owner_thread_id: Optional[int] = None
        self._subclass_id: int = _next_workarea_subclass_id()
        self._callback = None
        self._retired_callbacks: list[Any] = []
        self._in_callback_depth: int = 0
        self._events_bound: bool = False
        self._state_lock = threading.Lock()

    @property
    def hwnd(self) -> int:
        with self._state_lock:
            return self._hwnd

    @property
    def Handle(self):
        """Return a WinForms-compatible IntPtr handle (IntPtr.Zero when detached)."""
        cur_hwnd = self.hwnd
        if os.name == "nt":
            try:
                from System import Int64, IntPtr

                return IntPtr(Int64(cur_hwnd)) if cur_hwnd else IntPtr.Zero
            except Exception:
                pass
        return cur_hwnd

    def _get_comctl32_dll(self):
        return self._comctl32 if self._comctl32 is not None else _get_comctl32()

    def _get_form_hwnd(self, form: Any) -> int:
        if form is None or getattr(form, "IsDisposed", False):
            return 0
        try:
            handle = getattr(form, "Handle", None)
            if handle is None:
                return 0
            if hasattr(handle, "ToInt64"):
                return int(handle.ToInt64())
            return int(handle)
        except Exception:
            return 0

    def _wnd_proc(
        self,
        hwnd: Any,
        msg: int,
        wparam: int,
        lparam: int,
        _subclass_id: int,
        _ref_data: int,
    ) -> int:
        comctl32 = None
        entered = False
        try:
            comctl32 = self._get_comctl32_dll()
            if comctl32 is None:
                return 0
            hwnd_int = int(hwnd or 0)
            msg_int = int(msg)
            with self._state_lock:
                self._in_callback_depth += 1
            entered = True

            if msg_int == WM_NCDESTROY:
                try:
                    self._remove_subclass_for_hwnd(hwnd_int, in_callback=True)
                except BaseException:
                    pass
                try:
                    return int(comctl32.DefSubclassProc(hwnd, msg, wparam, lparam))
                except BaseException:
                    return 0

            if msg_int == WM_NCLBUTTONDOWN:
                try:
                    wparam_int = int(wparam)
                    if HTLEFT <= wparam_int <= HTBOTTOMRIGHT and hwnd_int > 0:
                        form = self._form
                        is_full = bool(getattr(form, "is_fullscreen", False)) if form is not None else False
                        user32 = self._user32 if self._user32 is not None else _get_user32()
                        if not is_full and user32 is not None and not bool(user32.IsZoomed(hwnd_int)):
                            style_u32 = int(user32.GetWindowLongW(hwnd_int, GWL_STYLE)) & 0xFFFFFFFF
                            # When WS_SYSMENU is present without WS_THICKFRAME on a frameless form,
                            # DefWindowProc drops WM_NCLBUTTONDOWN resize edges; forward SC_SIZE directly.
                            if (style_u32 & WS_SYSMENU) and not (style_u32 & WS_THICKFRAME):
                                wmsz = wparam_int - HTLEFT + 1
                                user32.SendMessageW(hwnd_int, WM_SYSCOMMAND, SC_SIZE + wmsz, int(lparam))
                                return 0
                except BaseException:
                    pass

            try:
                result = int(comctl32.DefSubclassProc(hwnd, msg, wparam, lparam))
            except BaseException:
                return 0

            if msg_int == WM_GETMINMAXINFO:
                try:
                    form = self._form
                    if form is None or not bool(getattr(form, "is_fullscreen", False)):
                        lparam_int = int(lparam)
                        if hwnd_int > 0 and lparam_int > 0:
                            if apply_workarea_to_minmaxinfo(
                                hwnd_int,
                                lparam_int,
                                min_logical_size=self._min_logical_size,
                            ):
                                return 0
                except BaseException:
                    pass

            return result
        except BaseException:
            try:
                if comctl32 is not None:
                    return int(comctl32.DefSubclassProc(hwnd, msg, wparam, lparam))
            except BaseException:
                pass
            return 0
        finally:
            if entered:
                with self._state_lock:
                    self._in_callback_depth = max(0, self._in_callback_depth - 1)

    def _ensure_callback(self):
        with self._state_lock:
            cb = self._callback
        if cb is not None:
            return cb
        if _SUBCLASSPROC is None:
            return None
        new_cb = _SUBCLASSPROC(self._wnd_proc)
        with self._state_lock:
            if self._callback is None:
                self._callback = new_cb
            return self._callback

    def _remove_subclass_for_hwnd(self, target_hwnd: int, *, in_callback: bool = False) -> None:
        if target_hwnd <= 0:
            return
        with self._state_lock:
            sub_id = self._subclass_id
            cb = self._callback
            if self._hwnd == target_hwnd:
                self._hwnd = 0
            if in_callback and cb is not None and cb not in self._retired_callbacks:
                self._retired_callbacks.append(cb)

        key = (target_hwnd, sub_id)
        with _WORKAREA_SUBCLASS_REGISTRY_LOCK:
            reg_entry = _WORKAREA_SUBCLASS_REGISTRY.get(key)

        if reg_entry is not None and cb is None:
            cb = reg_entry[0]
            if in_callback and cb is not None:
                with self._state_lock:
                    if cb not in self._retired_callbacks:
                        self._retired_callbacks.append(cb)

        if cb is not None and reg_entry is not None:
            comctl32 = self._get_comctl32_dll()
            if comctl32 is not None:
                try:
                    comctl32.RemoveWindowSubclass(target_hwnd, cb, sub_id)
                except Exception:
                    pass

        with _WORKAREA_SUBCLASS_REGISTRY_LOCK:
            _WORKAREA_SUBCLASS_REGISTRY.pop(key, None)

    def _attach_hwnd(self, target_hwnd: int) -> bool:
        if target_hwnd <= 0:
            return False
        comctl32 = self._get_comctl32_dll()
        if comctl32 is None:
            return False

        with self._state_lock:
            prev_hwnd = self._hwnd
            in_cb = self._in_callback_depth > 0
            if not in_cb and self._retired_callbacks:
                self._retired_callbacks.clear()

        if prev_hwnd == target_hwnd:
            ensure_frameless_taskbar_styles(target_hwnd, user32=self._user32)
            return True

        if prev_hwnd > 0:
            self._remove_subclass_for_hwnd(prev_hwnd, in_callback=in_cb)

        cb = self._ensure_callback()
        if cb is None:
            return False

        sub_id = self._subclass_id
        key = (target_hwnd, sub_id)
        with _WORKAREA_SUBCLASS_REGISTRY_LOCK:
            _WORKAREA_SUBCLASS_REGISTRY[key] = (cb, self)

        ok = False
        try:
            ok = bool(comctl32.SetWindowSubclass(target_hwnd, cb, sub_id, 0))
        except Exception:
            ok = False

        if not ok:
            with _WORKAREA_SUBCLASS_REGISTRY_LOCK:
                _WORKAREA_SUBCLASS_REGISTRY.pop(key, None)
            return False

        with self._state_lock:
            self._hwnd = target_hwnd
            self._owner_thread_id = threading.get_ident()

        ensure_frameless_taskbar_styles(target_hwnd, user32=self._user32)
        return True

    def _on_handle_created(self, sender, _args) -> None:
        try:
            if self._form is None:
                return
            hwnd = _extract_hwnd(sender)
            if hwnd > 0:
                self._attach_hwnd(hwnd)
                # WinForms Form.OnHandleCreated may reset GWL_STYLE right after HandleCreated fires;
                # schedule an idempotent UI-thread re-check so WS_MINIMIZEBOX | WS_SYSMENU always persist.
                begin_invoke = getattr(sender, "BeginInvoke", None)
                if callable(begin_invoke):
                    def _reapply_styles() -> None:
                        try:
                            if self._form is None or getattr(sender, "IsDisposed", False):
                                return
                            live_hwnd = _extract_hwnd(sender)
                            if live_hwnd > 0 and self.hwnd == live_hwnd:
                                ensure_frameless_taskbar_styles(live_hwnd, user32=self._user32)
                        except Exception:
                            pass

                    try:
                        begin_invoke(_make_winforms_action(_reapply_styles))
                    except Exception:
                        pass
        except Exception:
            pass

    def _on_handle_destroyed(self, _sender, _args) -> None:
        try:
            with self._state_lock:
                hwnd = self._hwnd
                in_cb = self._in_callback_depth > 0
            if hwnd > 0:
                self._remove_subclass_for_hwnd(hwnd, in_callback=in_cb)
        except Exception:
            pass

    def attach(self) -> None:
        form = self._form
        if form is None:
            return
        if not self._events_bound:
            form.HandleCreated += self._on_handle_created
            form.HandleDestroyed += self._on_handle_destroyed
            self._events_bound = True
        if not getattr(form, "IsDisposed", False):
            hwnd = self._get_form_hwnd(form)
            if hwnd > 0:
                self._attach_hwnd(hwnd)

    def ensure_attached(self) -> None:
        form = self._form
        if form is None or getattr(form, "IsDisposed", False):
            return
        if not self._events_bound:
            self.attach()
            return
        hwnd = self._get_form_hwnd(form)
        if hwnd > 0:
            self._attach_hwnd(hwnd)

    def detach(self) -> None:
        with self._state_lock:
            owner_tid = self._owner_thread_id
            sub_id = self._subclass_id
        on_owner_thread = (owner_tid is None) or (threading.get_ident() == owner_tid)

        if not on_owner_thread:
            with self._state_lock:
                self._form = None
                tracked_hwnd = self._hwnd
                cur_cb = self._callback
                if cur_cb is not None and cur_cb not in self._retired_callbacks:
                    self._retired_callbacks.append(cur_cb)

            # Never call RemoveWindowSubclass or release _callback/_retired_callbacks off the UI thread.
            # Keep live registry entries intact for WM_NCDESTROY; only prune keys whose HWND is already gone.
            user32 = self._user32 if self._user32 is not None else _get_user32()
            is_window_fn = getattr(user32, "IsWindow", None) if user32 is not None else None
            if callable(is_window_fn):
                with _WORKAREA_SUBCLASS_REGISTRY_LOCK:
                    candidates = [
                        (k[0], v[0])
                        for k, v in _WORKAREA_SUBCLASS_REGISTRY.items()
                        if k[1] == sub_id
                    ]
                dead_keys: list[tuple[int, int]] = []
                dead_cbs: list[Any] = []
                for cand_hwnd, cand_cb in candidates:
                    try:
                        still_alive = bool(is_window_fn(cand_hwnd))
                    except Exception:
                        still_alive = True
                    if not still_alive:
                        dead_keys.append((cand_hwnd, sub_id))
                        if cand_cb is not None:
                            dead_cbs.append(cand_cb)
                if dead_cbs:
                    with self._state_lock:
                        for cb_obj in dead_cbs:
                            if cb_obj not in self._retired_callbacks:
                                self._retired_callbacks.append(cb_obj)
                if dead_keys:
                    with _WORKAREA_SUBCLASS_REGISTRY_LOCK:
                        for key in dead_keys:
                            _WORKAREA_SUBCLASS_REGISTRY.pop(key, None)
                    dead_hwnds = {k[0] for k in dead_keys}
                    with self._state_lock:
                        if self._hwnd in dead_hwnds:
                            self._hwnd = 0
                elif tracked_hwnd > 0:
                    try:
                        if not bool(is_window_fn(tracked_hwnd)):
                            with self._state_lock:
                                if self._hwnd == tracked_hwnd:
                                    self._hwnd = 0
                    except Exception:
                        pass
            return

        form = self._form
        if form is not None and self._events_bound:
            try:
                form.HandleCreated -= self._on_handle_created
                form.HandleDestroyed -= self._on_handle_destroyed
            except Exception:
                pass
            self._events_bound = False

        with self._state_lock:
            cur_hwnd = self._hwnd
            in_cb = self._in_callback_depth > 0

        if cur_hwnd > 0:
            self._remove_subclass_for_hwnd(cur_hwnd, in_callback=in_cb)

        stale_entries: list[tuple[int, Any]] = []
        with _WORKAREA_SUBCLASS_REGISTRY_LOCK:
            for key in [k for k in _WORKAREA_SUBCLASS_REGISTRY if k[1] == sub_id]:
                entry = _WORKAREA_SUBCLASS_REGISTRY.get(key)
                if entry is not None:
                    stale_entries.append((key[0], entry[0]))

        comctl32 = self._get_comctl32_dll()
        if comctl32 is not None:
            for stale_hwnd, stale_cb in stale_entries:
                try:
                    comctl32.RemoveWindowSubclass(stale_hwnd, stale_cb, sub_id)
                except Exception:
                    pass

        if stale_entries:
            with _WORKAREA_SUBCLASS_REGISTRY_LOCK:
                for stale_hwnd, _ in stale_entries:
                    _WORKAREA_SUBCLASS_REGISTRY.pop((stale_hwnd, sub_id), None)

        with self._state_lock:
            self._hwnd = 0
            self._form = None
            if self._in_callback_depth == 0:
                self._callback = None
                self._retired_callbacks.clear()
                self._owner_thread_id = None


def clamp_notepad_bounds(
    x: Optional[int],
    y: Optional[int],
    width: Optional[int],
    height: Optional[int],
    work_areas: Sequence[tuple[int, int, int, int]],
    *,
    collapsed: bool = False,
    anchor_rect: Optional[tuple[int, int, int, int]] = None,
) -> dict[str, int]:
    """Clamp standalone notepad window bounds into visible desktop monitor work areas (logical px)."""
    areas = [a for a in work_areas if len(a) == 4 and a[2] > a[0] and a[3] > a[1]]
    if not areas:
        areas = [(0, 0, 1920, 1040)]

    primary = areas[0]
    p_left, p_top, p_right, p_bottom = primary
    p_w = max(NOTEPAD_MIN_WIDTH, p_right - p_left)
    p_h = max(NOTEPAD_MIN_HEIGHT, p_bottom - p_top)

    max_w = max(NOTEPAD_MIN_WIDTH, min(NOTEPAD_MAX_WIDTH, p_w - 24))
    max_h = max(NOTEPAD_MIN_HEIGHT, min(NOTEPAD_MAX_HEIGHT, p_h - 24))

    raw_w = NOTEPAD_DEFAULT_WIDTH if width is None else int(width)
    raw_h = NOTEPAD_DEFAULT_HEIGHT if height is None else int(height)
    clamped_w = max(NOTEPAD_MIN_WIDTH, min(max_w, raw_w))
    clamped_h = max(NOTEPAD_MIN_HEIGHT, min(max_h, raw_h))
    visible_h = NOTEPAD_COLLAPSED_HEIGHT if collapsed else clamped_h

    if x is None or y is None:
        if anchor_rect is not None and len(anchor_rect) == 4:
            ax, ay, aw, ah = anchor_rect
            cx = ax + aw // 2
            cy = ay + ah // 2
            host = primary
            for area in areas:
                if area[0] <= cx < area[2] and area[1] <= cy < area[3]:
                    host = area
                    break
            cand_x = ax + aw - clamped_w - 36
            cand_y = ay + ah - visible_h - 44
            h_left, h_top, h_right, h_bottom = host
            out_x = max(h_left + 12, min(h_right - clamped_w - 12, cand_x))
            out_y = max(h_top + 12, min(h_bottom - visible_h - 12, cand_y))
        else:
            out_x = max(p_left + 12, p_right - clamped_w - 40)
            out_y = max(p_top + 12, p_bottom - visible_h - 48)
    else:
        out_x = int(x)
        out_y = int(y)
        grab_h = min(NOTEPAD_COLLAPSED_HEIGHT, visible_h)
        reachable = False
        for a_left, a_top, a_right, a_bottom in areas:
            inter_w = min(out_x + clamped_w, a_right) - max(out_x, a_left)
            inter_h = min(out_y + grab_h, a_bottom) - max(out_y, a_top)
            if inter_w >= 80 and inter_h >= 24:
                reachable = True
                break
        if not reachable:
            out_x = max(p_left + 12, min(p_right - clamped_w - 12, out_x))
            out_y = max(p_top + 12, min(p_bottom - visible_h - 12, out_y))

    return {
        "x": int(out_x),
        "y": int(out_y),
        "width": int(clamped_w),
        "height": int(clamped_h),
        "visible_height": int(visible_h),
    }


def clamp_ai_window_bounds(
    x: Optional[int],
    y: Optional[int],
    width: Optional[int],
    height: Optional[int],
    work_areas: Sequence[tuple[int, int, int, int]],
    *,
    collapsed: bool = False,
    anchor_rect: Optional[tuple[int, int, int, int]] = None,
) -> dict[str, int]:
    """Clamp standalone AI window bounds into visible desktop monitor work areas (logical px)."""
    areas = [a for a in work_areas if len(a) == 4 and a[2] > a[0] and a[3] > a[1]]
    if not areas:
        areas = [(0, 0, 1920, 1040)]

    primary = areas[0]
    p_left, p_top, p_right, p_bottom = primary

    host = primary
    if x is None or y is None:
        if anchor_rect is not None and len(anchor_rect) == 4:
            ax, ay, aw, ah = anchor_rect
            cx = ax + aw // 2
            cy = ay + ah // 2
            for area in areas:
                if area[0] <= cx < area[2] and area[1] <= cy < area[3]:
                    host = area
                    break
    else:
        raw_x, raw_y = int(x), int(y)
        for area in areas:
            if area[0] <= raw_x < area[2] and area[1] <= raw_y < area[3]:
                host = area
                break

    h_left, h_top, h_right, h_bottom = host
    h_w = max(AI_WINDOW_MIN_WIDTH, h_right - h_left)
    h_h = max(AI_WINDOW_MIN_HEIGHT, h_bottom - h_top)

    max_w = max(AI_WINDOW_MIN_WIDTH, min(AI_WINDOW_MAX_WIDTH, h_w - 24))
    max_h = max(AI_WINDOW_MIN_HEIGHT, min(AI_WINDOW_MAX_HEIGHT, h_h - 24))

    raw_w = AI_WINDOW_DEFAULT_WIDTH if width is None else int(width)
    raw_h = AI_WINDOW_DEFAULT_HEIGHT if height is None else int(height)
    clamped_w = max(AI_WINDOW_MIN_WIDTH, min(max_w, raw_w))
    clamped_h = max(AI_WINDOW_MIN_HEIGHT, min(max_h, raw_h))
    visible_h = AI_WINDOW_COLLAPSED_HEIGHT if collapsed else clamped_h

    if x is None or y is None:
        if anchor_rect is not None and len(anchor_rect) == 4:
            ax, ay, aw, ah = anchor_rect
            right_outer_x = ax + aw + 12
            if right_outer_x + clamped_w <= h_right - 12:
                cand_x = right_outer_x
            else:
                cand_x = ax + aw - clamped_w - 20
            cand_y = ay + 56
            hi_x = max(h_left, h_right - clamped_w - 12)
            lo_x = min(h_left + 12, hi_x)
            hi_y = max(h_top, h_bottom - visible_h - 12)
            lo_y = min(h_top + 12, hi_y)
            out_x = max(lo_x, min(hi_x, cand_x))
            out_y = max(lo_y, min(hi_y, cand_y))
        else:
            hi_x = max(p_left, p_right - clamped_w - 12)
            lo_x = min(p_left + 12, hi_x)
            hi_y = max(p_top, p_bottom - visible_h - 12)
            lo_y = min(p_top + 12, hi_y)
            out_x = max(lo_x, min(hi_x, p_right - clamped_w - 28))
            out_y = max(lo_y, min(hi_y, p_top + 72))
    else:
        out_x = int(x)
        out_y = int(y)
        grab_h = min(AI_WINDOW_COLLAPSED_HEIGHT, visible_h)
        reachable = False
        for a_left, a_top, a_right, a_bottom in areas:
            inter_w = min(out_x + clamped_w, a_right) - max(out_x, a_left)
            inter_h = min(out_y + grab_h, a_bottom) - max(out_y, a_top)
            if inter_w >= 80 and inter_h >= 24:
                reachable = True
                break
        if not reachable:
            p_w = max(AI_WINDOW_MIN_WIDTH, p_right - p_left)
            p_h = max(AI_WINDOW_MIN_HEIGHT, p_bottom - p_top)
            p_max_w = max(AI_WINDOW_MIN_WIDTH, min(AI_WINDOW_MAX_WIDTH, p_w - 24))
            p_max_h = max(AI_WINDOW_MIN_HEIGHT, min(AI_WINDOW_MAX_HEIGHT, p_h - 24))
            clamped_w = max(AI_WINDOW_MIN_WIDTH, min(p_max_w, clamped_w))
            clamped_h = max(AI_WINDOW_MIN_HEIGHT, min(p_max_h, clamped_h))
            visible_h = AI_WINDOW_COLLAPSED_HEIGHT if collapsed else clamped_h
            hi_x = max(p_left, p_right - clamped_w - 12)
            lo_x = min(p_left + 12, hi_x)
            hi_y = max(p_top, p_bottom - visible_h - 12)
            lo_y = min(p_top + 12, hi_y)
            out_x = max(lo_x, min(hi_x, out_x))
            out_y = max(lo_y, min(hi_y, out_y))

    return {
        "x": int(out_x),
        "y": int(out_y),
        "width": int(clamped_w),
        "height": int(clamped_h),
        "visible_height": int(visible_h),
    }


def _get_logical_work_areas(dpi_scale: float = 1.0) -> list[tuple[int, int, int, int]]:
    """Query all connected monitor working areas converted to pywebview logical pixels."""
    if os.name != "nt":
        return [(0, 0, 1920, 1040)]
    scale = float(dpi_scale) if dpi_scale and dpi_scale > 0 else 1.0
    try:
        import clr

        clr.AddReference("System.Windows.Forms")
        import System.Windows.Forms as WinForms

        primary_areas: list[tuple[int, int, int, int]] = []
        other_areas: list[tuple[int, int, int, int]] = []
        for scr in WinForms.Screen.AllScreens:
            wa = scr.WorkingArea
            rect = (
                int(round(wa.Left / scale)),
                int(round(wa.Top / scale)),
                int(round(wa.Right / scale)),
                int(round(wa.Bottom / scale)),
            )
            if getattr(scr, "Primary", False):
                primary_areas.append(rect)
            else:
                other_areas.append(rect)
        return primary_areas + other_areas or [(0, 0, 1920, 1040)]
    except Exception:
        return [(0, 0, 1920, 1040)]


def _invoke_on_native_ui(native: Any, fn: Callable[[], None], *, sync: bool = False) -> bool:
    """Safely run a WinForms mutation on the owning UI thread without deadlocking or throwing."""
    if native is None or getattr(native, "IsDisposed", False):
        return False
    try:
        if getattr(native, "InvokeRequired", False):
            if hasattr(native, "IsHandleCreated") and not native.IsHandleCreated:
                return False
            action = _make_winforms_action(fn)
            if sync:
                inv = getattr(native, "Invoke", None)
                if callable(inv):
                    inv(action)
                    return True
            else:
                begin_inv = getattr(native, "BeginInvoke", None)
                if callable(begin_inv):
                    begin_inv(action)
                    return True
                inv = getattr(native, "Invoke", None)
                if callable(inv):
                    inv(action)
                    return True
            return False
        fn()
        return True
    except Exception:
        return False


def _sanitize_int_opt(val: Any) -> Optional[int]:
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)) and math.isfinite(float(val)):
        return int(round(float(val)))
    return None


def _sanitize_opacity(
    val: Any,
    *,
    min_opacity: float = NOTEPAD_MIN_OPACITY,
    max_opacity: float = NOTEPAD_MAX_OPACITY,
) -> Optional[float]:
    if isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return max(min_opacity, min(max_opacity, num))


def _register_notepad_close_handler(callback: Callable[[], bool]) -> str:
    token = secrets.token_hex(16)
    with _NOTEPAD_CLOSE_HANDLERS_LOCK:
        _NOTEPAD_CLOSE_HANDLERS[token] = callback
    return token


def _unregister_notepad_close_handler(token: Optional[str]) -> None:
    if not token:
        return
    with _NOTEPAD_CLOSE_HANDLERS_LOCK:
        _NOTEPAD_CLOSE_HANDLERS.pop(token, None)


def _invoke_notepad_close_handler(token: Optional[str]) -> bool:
    if not token:
        return False
    with _NOTEPAD_CLOSE_HANDLERS_LOCK:
        cb = _NOTEPAD_CLOSE_HANDLERS.get(token)
    if cb is None:
        return False
    return bool(cb())


def _register_ai_close_handler(callback: Callable[[], bool]) -> str:
    token = secrets.token_hex(16)
    with _AI_CLOSE_HANDLERS_LOCK:
        _AI_CLOSE_HANDLERS[token] = callback
    return token


def _unregister_ai_close_handler(token: Optional[str]) -> None:
    if not token:
        return
    with _AI_CLOSE_HANDLERS_LOCK:
        _AI_CLOSE_HANDLERS.pop(token, None)


def _invoke_ai_close_handler(token: Optional[str]) -> bool:
    if not token:
        return False
    with _AI_CLOSE_HANDLERS_LOCK:
        cb = _AI_CLOSE_HANDLERS.get(token)
    if cb is None:
        return False
    return bool(cb())


class _FloatingToolWindowBridge:
    """Shared isolated JS <-> Python bridge base for standalone floating tool windows."""

    _MIN_WIDTH: int = NOTEPAD_MIN_WIDTH
    _MAX_WIDTH: int = NOTEPAD_MAX_WIDTH
    _MIN_HEIGHT: int = NOTEPAD_MIN_HEIGHT
    _MAX_HEIGHT: int = NOTEPAD_MAX_HEIGHT
    _DEFAULT_WIDTH: int = NOTEPAD_DEFAULT_WIDTH
    _DEFAULT_HEIGHT: int = NOTEPAD_DEFAULT_HEIGHT
    _COLLAPSED_HEIGHT: int = NOTEPAD_COLLAPSED_HEIGHT
    _MIN_OPACITY: float = NOTEPAD_MIN_OPACITY
    _MAX_OPACITY: float = NOTEPAD_MAX_OPACITY

    def __init__(self, close_handler_id: Optional[str] = None) -> None:
        self._window = None
        self._close_handler_id: Optional[str] = close_handler_id
        self._lock = threading.Lock()
        self._on_top: bool = True
        self._collapsed: bool = False
        self._opacity: float = 1.0
        self._expanded_height: int = self._DEFAULT_HEIGHT
        self._bounds: dict[str, int] = {
            "x": 120,
            "y": 120,
            "width": self._DEFAULT_WIDTH,
            "height": self._DEFAULT_HEIGHT,
        }

    @classmethod
    def _invoke_close_token(cls, token: Optional[str]) -> bool:
        return False

    def attach(
        self,
        window: Any,
        *,
        initial_bounds: Optional[dict[str, int]] = None,
        on_top: bool = True,
        collapsed: bool = False,
        expanded_height: Optional[int] = None,
    ) -> None:
        if window is None or not hasattr(window, "events"):
            raise RuntimeError("Invalid pywebview window instance")
        eff_expanded = self._DEFAULT_HEIGHT if expanded_height is None else int(expanded_height)
        with self._lock:
            if self._window is not None:
                raise RuntimeError(f"{type(self).__name__} is already attached")
            self._window = window
            self._on_top = bool(on_top)
            self._collapsed = bool(collapsed)
            self._expanded_height = max(
                self._MIN_HEIGHT, min(self._MAX_HEIGHT, eff_expanded)
            )
            if initial_bounds:
                self._bounds = {
                    "x": int(initial_bounds["x"]),
                    "y": int(initial_bounds["y"]),
                    "width": int(initial_bounds["width"]),
                    "height": int(initial_bounds.get("visible_height", initial_bounds["height"])),
                }

        events = getattr(window, "events", None)
        if events is not None:
            for ev_name, handler in (("moved", self._on_moved), ("resized", self._on_resized)):
                ev = getattr(events, ev_name, None)
                if ev is not None:
                    try:
                        ev += handler
                    except Exception:
                        pass

    attach._serializable = False  # type: ignore[attr-defined]

    def _on_moved(self, x: int, y: int) -> None:
        try:
            ix, iy = int(x), int(y)
        except Exception:
            return
        with self._lock:
            self._bounds["x"] = ix
            self._bounds["y"] = iy

    def _on_resized(self, width: int, height: int) -> None:
        try:
            iw, ih = int(width), int(height)
        except Exception:
            return
        with self._lock:
            if iw >= self._MIN_WIDTH:
                self._bounds["width"] = iw
            if ih > 0:
                self._bounds["height"] = ih
                if not self._collapsed and ih >= self._MIN_HEIGHT:
                    self._expanded_height = min(self._MAX_HEIGHT, ih)

    def get_session_token(self) -> str:
        return SESSION_TOKEN

    def start_drag(self) -> bool:
        """Start an OS-level Win32 native caption drag on this standalone tool window."""
        with self._lock:
            win = self._window
        if win is None:
            return False
        native = getattr(win, "native", None)
        if native is None or getattr(native, "IsDisposed", False):
            return False
        if hasattr(native, "IsHandleCreated") and not native.IsHandleCreated:
            return False
        hwnd = _extract_hwnd(native)
        if hwnd <= 0 and not (
            getattr(native, "InvokeRequired", False) and getattr(native, "IsHandleCreated", False)
        ):
            return False
        begin_invoke = getattr(native, "BeginInvoke", None)
        if not callable(begin_invoke):
            return False

        def _do_drag() -> None:
            try:
                if getattr(native, "IsDisposed", False):
                    return
                live_hwnd = _extract_hwnd(native)
                if live_hwnd <= 0:
                    return
                if start_native_window_drag(live_hwnd) and not getattr(native, "IsDisposed", False):
                    scale = float(getattr(native, "_scale", 1.0) or 1.0)
                    if scale <= 0:
                        scale = 1.0
                    if hasattr(native, "Left") and hasattr(native, "Top"):
                        nx = int(round(native.Left / scale))
                        ny = int(round(native.Top / scale))
                        with self._lock:
                            self._bounds["x"] = nx
                            self._bounds["y"] = ny
            except Exception:
                pass

        try:
            begin_invoke(_make_winforms_action(_do_drag))
            return True
        except Exception:
            return False

    def start_resize(self, edge: str) -> bool:
        """Start an OS-level Win32 edge/corner resize on this standalone tool window."""
        if not isinstance(edge, str) or edge not in RESIZE_EDGE_TO_HT:
            return False
        with self._lock:
            win = self._window
            collapsed = self._collapsed
        if win is None:
            return False
        if collapsed and edge not in ("left", "right"):
            return False
        native = getattr(win, "native", None)
        if native is None or getattr(native, "IsDisposed", False):
            return False
        if hasattr(native, "IsHandleCreated") and not native.IsHandleCreated:
            return False
        hwnd = _extract_hwnd(native)
        if hwnd <= 0 and not (
            getattr(native, "InvokeRequired", False) and getattr(native, "IsHandleCreated", False)
        ):
            return False
        begin_invoke = getattr(native, "BeginInvoke", None)
        if not callable(begin_invoke):
            return False

        def _do_resize() -> None:
            try:
                if getattr(native, "IsDisposed", False):
                    return
                live_hwnd = _extract_hwnd(native)
                if live_hwnd <= 0:
                    return
                start_native_window_resize(live_hwnd, edge)
            except Exception:
                pass

        try:
            begin_invoke(_make_winforms_action(_do_resize))
            return True
        except Exception:
            return False

    def set_on_top(self, enabled: bool) -> bool:
        """Toggle native OS always-on-top (TopMost) for this standalone tool window."""
        flag = bool(enabled)
        with self._lock:
            self._on_top = flag
            win = self._window
        if win is None:
            return False
        native = getattr(win, "native", None)
        if native is not None:
            def _apply() -> None:
                if not getattr(native, "IsDisposed", False):
                    native.TopMost = flag

            return _invoke_on_native_ui(native, _apply, sync=False)
        try:
            win.on_top = flag
            return True
        except Exception:
            return False

    def set_opacity(self, opacity: float) -> bool:
        """Set native OS window alpha opacity in [min_opacity, max_opacity] for true translucency."""
        clamped = _sanitize_opacity(
            opacity,
            min_opacity=self._MIN_OPACITY,
            max_opacity=self._MAX_OPACITY,
        )
        if clamped is None:
            return False
        with self._lock:
            self._opacity = clamped
            win = self._window
        if win is None:
            return False
        native = getattr(win, "native", None)
        if native is None:
            return False

        def _apply() -> None:
            if not getattr(native, "IsDisposed", False):
                native.Opacity = clamped

        return _invoke_on_native_ui(native, _apply, sync=False)

    def set_collapsed(self, collapsed: bool, expanded_height: Optional[int] = None) -> bool:
        """Roll this native OS tool window up to its header bar or restore expanded height."""
        flag = bool(collapsed)
        explicit_h = _sanitize_int_opt(expanded_height)
        with self._lock:
            if explicit_h is not None:
                self._expanded_height = max(self._MIN_HEIGHT, min(self._MAX_HEIGHT, explicit_h))
            elif flag and not self._collapsed and self._bounds["height"] >= self._MIN_HEIGHT:
                self._expanded_height = min(self._MAX_HEIGHT, self._bounds["height"])
            self._collapsed = flag
            target_h = self._COLLAPSED_HEIGHT if flag else self._expanded_height
            min_h = self._COLLAPSED_HEIGHT if flag else self._MIN_HEIGHT
            self._bounds["height"] = target_h
            win = self._window

        if win is None:
            return False
        native = getattr(win, "native", None)
        if native is None:
            return True

        min_w = self._MIN_WIDTH

        def _apply() -> None:
            if getattr(native, "IsDisposed", False):
                return
            scale = float(getattr(native, "_scale", 1.0) or 1.0)
            phys_min_w = int(round(min_w * scale))
            phys_min_h = int(round(min_h * scale))
            phys_h = int(round(target_h * scale))
            try:
                from System.Drawing import Size as DrawingSize

                native.MinimumSize = DrawingSize(phys_min_w, phys_min_h)
            except Exception:
                if hasattr(native, "MinimumSize"):
                    native.MinimumSize = (phys_min_w, phys_min_h)
            if hasattr(native, "Height"):
                native.Height = phys_h

        return _invoke_on_native_ui(native, _apply, sync=False)

    def get_bounds(self) -> dict[str, Any]:
        """Return current logical screen bounds & state of this standalone tool window."""
        with self._lock:
            win = self._window
            snap = dict(self._bounds)
            expanded_h = self._expanded_height
            on_top = self._on_top
            collapsed = self._collapsed

        native = getattr(win, "native", None) if win is not None else None
        if native is not None and not getattr(native, "IsDisposed", False):
            live: dict[str, int] = {}

            def _read() -> None:
                if getattr(native, "IsDisposed", False):
                    return
                scale = float(getattr(native, "_scale", 1.0) or 1.0)
                if scale <= 0:
                    scale = 1.0
                if hasattr(native, "Left") and hasattr(native, "Top"):
                    live["x"] = int(round(native.Left / scale))
                    live["y"] = int(round(native.Top / scale))
                if hasattr(native, "Width") and hasattr(native, "Height"):
                    live["width"] = int(round(native.Width / scale))
                    live["height"] = int(round(native.Height / scale))

            if _invoke_on_native_ui(native, _read, sync=True) and live:
                snap.update(live)
                with self._lock:
                    self._bounds.update(live)
                    if not self._collapsed and live.get("height", 0) >= self._MIN_HEIGHT:
                        self._expanded_height = min(self._MAX_HEIGHT, live["height"])
                        expanded_h = self._expanded_height

        return {
            "x": snap["x"],
            "y": snap["y"],
            "width": snap["width"],
            "height": expanded_h,
            "visible_height": snap["height"],
            "on_top": on_top,
            "collapsed": collapsed,
        }

    def close_window(self) -> bool:
        """Hide this standalone tool window without terminating the main Utatan workbench."""
        return self._invoke_close_token(self._close_handler_id)


class NotepadWindowBridge(_FloatingToolWindowBridge):
    """Isolated JS <-> Python bridge for the standalone native OS floating Notepad window."""

    _MIN_WIDTH = NOTEPAD_MIN_WIDTH
    _MAX_WIDTH = NOTEPAD_MAX_WIDTH
    _MIN_HEIGHT = NOTEPAD_MIN_HEIGHT
    _MAX_HEIGHT = NOTEPAD_MAX_HEIGHT
    _DEFAULT_WIDTH = NOTEPAD_DEFAULT_WIDTH
    _DEFAULT_HEIGHT = NOTEPAD_DEFAULT_HEIGHT
    _COLLAPSED_HEIGHT = NOTEPAD_COLLAPSED_HEIGHT
    _MIN_OPACITY = NOTEPAD_MIN_OPACITY
    _MAX_OPACITY = NOTEPAD_MAX_OPACITY

    @classmethod
    def _invoke_close_token(cls, token: Optional[str]) -> bool:
        return _invoke_notepad_close_handler(token)


class AiWindowBridge(_FloatingToolWindowBridge):
    """Isolated JS <-> Python bridge for the standalone native OS floating AI chat window."""

    _MIN_WIDTH = AI_WINDOW_MIN_WIDTH
    _MAX_WIDTH = AI_WINDOW_MAX_WIDTH
    _MIN_HEIGHT = AI_WINDOW_MIN_HEIGHT
    _MAX_HEIGHT = AI_WINDOW_MAX_HEIGHT
    _DEFAULT_WIDTH = AI_WINDOW_DEFAULT_WIDTH
    _DEFAULT_HEIGHT = AI_WINDOW_DEFAULT_HEIGHT
    _COLLAPSED_HEIGHT = AI_WINDOW_COLLAPSED_HEIGHT
    _MIN_OPACITY = AI_WINDOW_MIN_OPACITY
    _MAX_OPACITY = AI_WINDOW_MAX_OPACITY

    @classmethod
    def _invoke_close_token(cls, token: Optional[str]) -> bool:
        return _invoke_ai_close_handler(token)


class DesktopBridge:
    """JS <-> Python native file dialog, frameless window & standalone tool window control bridge."""

    def __init__(self, *, window_factory: Optional[Callable[..., Any]] = None) -> None:
        self._window = None
        self._base_url: str = ""
        self._is_maximized = False
        self._min_logical_size: tuple[int, int] = DEFAULT_MIN_SIZE
        self._native_hook = None
        self._hook_lock = threading.Lock()
        self._notepad_lock = threading.Lock()
        self._notepad_window = None
        self._notepad_bridge: Optional[NotepadWindowBridge] = None
        self._notepad_close_handler_id: Optional[str] = None
        self._notepad_visible = False
        self._notepad_creating = False
        self._ai_lock = threading.Lock()
        self._ai_window = None
        self._ai_bridge: Optional[AiWindowBridge] = None
        self._ai_close_handler_id: Optional[str] = None
        self._ai_visible = False
        self._ai_creating = False
        self._shutting_down = False
        self._window_factory = window_factory

    def attach(self, window, base_url: str = "") -> None:
        if window is None or not hasattr(window, "events"):
            raise RuntimeError("Invalid pywebview window instance")
        if self._window is not None:
            raise RuntimeError("DesktopBridge is already attached")
        clean_base = base_url.rstrip("/") if isinstance(base_url, str) else ""
        if clean_base and not _LOOPBACK_BASE_URL_RE.match(clean_base):
            raise ValueError("Invalid loopback base_url")
        self._window = window
        if clean_base:
            self._base_url = clean_base
        min_size = getattr(window, "min_size", None)
        if isinstance(min_size, (tuple, list)) and len(min_size) == 2:
            try:
                w, h = int(min_size[0]), int(min_size[1])
                if w > 0 and h > 0:
                    self._min_logical_size = (w, h)
            except Exception:
                pass

        events = getattr(window, "events", None)
        if events is not None:
            for ev_name, handler in (
                ("before_show", self._on_before_show),
                ("shown", self._on_shown),
                ("maximized", self._on_maximized),
                ("restored", self._on_restored),
                ("closing", self._on_main_closing),
                ("closed", self._on_closed),
            ):
                ev = getattr(events, ev_name, None)
                if ev is not None:
                    try:
                        ev += handler
                    except Exception:
                        pass

        if getattr(window, "native", None) is not None:
            self._ensure_native_workarea_hook()

    attach._serializable = False  # type: ignore[attr-defined]

    def _on_before_show(self, *_args) -> None:
        self._ensure_native_workarea_hook()

    def _on_shown(self, *_args) -> None:
        self._ensure_native_workarea_hook()

    def _on_maximized(self, *_args) -> None:
        self._is_maximized = True

    def _on_restored(self, *_args) -> None:
        self._is_maximized = False

    def _on_main_closing(self, *_args) -> None:
        self._destroy_notepad_for_shutdown()
        self._destroy_ai_for_shutdown()

    def _on_closed(self, *_args) -> None:
        self._destroy_notepad_for_shutdown()
        self._destroy_ai_for_shutdown()
        with self._hook_lock:
            hook = self._native_hook
            self._native_hook = None
        if hook is not None:
            try:
                form = getattr(hook, "_form", None)
                if (
                    form is not None
                    and getattr(form, "InvokeRequired", False)
                    and not getattr(form, "IsDisposed", False)
                ):
                    if not _invoke_on_native_ui(form, hook.detach, sync=False):
                        hook.detach()
                else:
                    hook.detach()
            except Exception:
                pass

    def _destroy_notepad_for_shutdown(self) -> None:
        with self._notepad_lock:
            self._shutting_down = True
            self._notepad_visible = False
            np_win = self._notepad_window
            close_handler_id = self._notepad_close_handler_id
            self._notepad_window = None
            self._notepad_bridge = None
            self._notepad_close_handler_id = None
        _unregister_notepad_close_handler(close_handler_id)
        if np_win is None:
            return
        native = getattr(np_win, "native", None)
        if native is not None and not getattr(native, "IsDisposed", False):
            def _close_native() -> None:
                try:
                    if not getattr(native, "IsDisposed", False):
                        native.Close()
                except Exception:
                    pass

            if _invoke_on_native_ui(native, _close_native, sync=False):
                return
        try:
            np_win.destroy()
        except Exception:
            pass

    def _notify_main_notepad_visibility(self, is_open: bool) -> None:
        win = self._window
        if win is None or self._shutting_down:
            return
        eval_js = getattr(win, "evaluate_js", None)
        if not callable(eval_js):
            return
        flag_js = "true" if is_open else "false"
        script = (
            f"window.dispatchEvent(new CustomEvent('utatan:notepad-visibility', {{ detail: {flag_js} }}));"
        )

        def _dispatch() -> None:
            try:
                eval_js(script)
            except Exception:
                pass

        t = threading.Thread(target=_dispatch, daemon=True)
        t.start()

    def _on_notepad_closing(self, *_args) -> bool:
        with self._notepad_lock:
            if self._shutting_down:
                return True
            self._notepad_visible = False
            np_win = self._notepad_window
        if np_win is not None:
            self._hide_notepad_native(np_win)
        self._notify_main_notepad_visibility(False)
        # Returning False cancels WinForms FormClosing so closing hides the standalone Notepad cleanly
        return False

    def _on_notepad_closed(self, *_args) -> None:
        with self._notepad_lock:
            close_handler_id = self._notepad_close_handler_id
            self._notepad_window = None
            self._notepad_bridge = None
            self._notepad_close_handler_id = None
            self._notepad_visible = False
        _unregister_notepad_close_handler(close_handler_id)
        self._notify_main_notepad_visibility(False)

    def _hide_tool_window_native(self, tool_win: Any) -> bool:
        native = getattr(tool_win, "native", None)
        if native is not None:
            def _do_hide() -> None:
                if not getattr(native, "IsDisposed", False):
                    native.Hide()

            return _invoke_on_native_ui(native, _do_hide, sync=False)
        hide_fn = getattr(tool_win, "hide", None)
        if callable(hide_fn):
            try:
                hide_fn()
                return True
            except Exception:
                return False
        return False

    def _hide_notepad_native(self, np_win: Any) -> bool:
        return self._hide_tool_window_native(np_win)

    def _show_tool_window_native(
        self,
        tool_win: Any,
        *,
        on_top: Optional[bool] = None,
        opacity: Optional[float] = None,
    ) -> bool:
        native = getattr(tool_win, "native", None)
        if native is not None:
            def _do_show() -> None:
                if getattr(native, "IsDisposed", False):
                    return
                cur_ws = getattr(native, "WindowState", None)
                if str(cur_ws).lower() == "minimized":
                    if isinstance(cur_ws, str):
                        native.WindowState = "Normal"
                    else:
                        try:
                            import System.Windows.Forms as WinForms

                            native.WindowState = WinForms.FormWindowState.Normal
                        except Exception:
                            native.WindowState = "Normal"
                if on_top is not None and hasattr(native, "TopMost"):
                    native.TopMost = bool(on_top)
                if opacity is not None and hasattr(native, "Opacity"):
                    native.Opacity = opacity
                if hasattr(native, "Show"):
                    native.Show()
                if hasattr(native, "Activate"):
                    native.Activate()

            return _invoke_on_native_ui(native, _do_show, sync=False)
        show_fn = getattr(tool_win, "show", None)
        if callable(show_fn):
            try:
                show_fn()
                return True
            except Exception:
                return False
        return False

    def _show_notepad_native(
        self,
        np_win: Any,
        *,
        on_top: Optional[bool] = None,
        opacity: Optional[float] = None,
    ) -> bool:
        return self._show_tool_window_native(np_win, on_top=on_top, opacity=opacity)

    def _read_main_anchor_and_scale(self) -> tuple[Optional[tuple[int, int, int, int]], float]:
        win = self._window
        if win is None:
            return None, 1.0
        native = getattr(win, "native", None)
        if native is None or getattr(native, "IsDisposed", False):
            return None, 1.0
        result: dict[str, Any] = {"rect": None, "scale": 1.0}

        def _read() -> None:
            if getattr(native, "IsDisposed", False):
                return
            scale = float(getattr(native, "_scale", 1.0) or 1.0)
            if scale <= 0:
                scale = 1.0
            result["scale"] = scale
            if (
                hasattr(native, "Left")
                and hasattr(native, "Top")
                and hasattr(native, "Width")
                and hasattr(native, "Height")
            ):
                result["rect"] = (
                    int(round(native.Left / scale)),
                    int(round(native.Top / scale)),
                    int(round(native.Width / scale)),
                    int(round(native.Height / scale)),
                )

        _invoke_on_native_ui(native, _read, sync=True)
        return result["rect"], float(result["scale"])

    def is_notepad_open(self) -> bool:
        """Return whether the standalone native OS Notepad window is currently visible."""
        with self._notepad_lock:
            np_win = self._notepad_window
            visible = self._notepad_visible
        if np_win is None or not visible:
            return False
        native = getattr(np_win, "native", None)
        if native is not None and getattr(native, "IsDisposed", False):
            with self._notepad_lock:
                self._notepad_window = None
                self._notepad_bridge = None
                self._notepad_visible = False
            return False
        return True

    def open_notepad_window(self, opts: Optional[dict[str, Any]] = None) -> bool:
        """Open (or reveal & focus) the independent native OS floating Notepad window."""
        safe_opts = opts if isinstance(opts, dict) else {}
        has_on_top = "on_top" in safe_opts or "onTop" in safe_opts
        has_translucent = "translucent" in safe_opts
        on_top = bool(safe_opts.get("on_top", safe_opts.get("onTop", True)))
        collapsed = bool(safe_opts.get("collapsed", False))
        translucent = bool(safe_opts.get("translucent", False))
        initial_opacity = 0.68 if translucent else 1.0
        raw_bg = safe_opts.get("background_color", safe_opts.get("backgroundColor", "#0d0e11"))
        bg_color = str(raw_bg).strip() if isinstance(raw_bg, str) and _HEX_BG_RE.match(raw_bg.strip()) else "#0d0e11"

        with self._notepad_lock:
            if self._shutting_down:
                return False
            existing = self._notepad_window
            existing_bridge = self._notepad_bridge
            if existing is None:
                if self._notepad_creating:
                    return True
                self._notepad_creating = True

        if existing is not None:
            native = getattr(existing, "native", None)
            if native is None or not getattr(native, "IsDisposed", False):
                eff_on_top = on_top if has_on_top else None
                eff_opacity = initial_opacity if has_translucent else None
                if existing_bridge is not None:
                    if eff_on_top is not None:
                        existing_bridge.set_on_top(eff_on_top)
                    if eff_opacity is not None:
                        existing_bridge.set_opacity(eff_opacity)
                shown = self._show_notepad_native(existing, on_top=eff_on_top, opacity=eff_opacity)
                if shown:
                    with self._notepad_lock:
                        self._notepad_visible = True
                    self._notify_main_notepad_visibility(True)
                    return True
                return False
            with self._notepad_lock:
                if self._notepad_window is existing:
                    self._notepad_window = None
                    self._notepad_bridge = None
                    self._notepad_visible = False
                if self._notepad_creating:
                    return True
                self._notepad_creating = True

        try:
            if not self._base_url and self._window_factory is None:
                return False
            if self._base_url and not _LOOPBACK_BASE_URL_RE.match(self._base_url):
                return False

            anchor_rect, dpi_scale = self._read_main_anchor_and_scale()
            work_areas = _get_logical_work_areas(dpi_scale)
            bounds = clamp_notepad_bounds(
                _sanitize_int_opt(safe_opts.get("x")),
                _sanitize_int_opt(safe_opts.get("y")),
                _sanitize_int_opt(safe_opts.get("width")),
                _sanitize_int_opt(safe_opts.get("height")),
                work_areas,
                collapsed=collapsed,
                anchor_rect=anchor_rect,
            )

            close_handler_id = _register_notepad_close_handler(self.close_notepad_window)
            notepad_bridge = NotepadWindowBridge(close_handler_id=close_handler_id)
            notepad_url = (
                f"{self._base_url}/?window=notepad"
                if self._base_url
                else "http://127.0.0.1/?window=notepad"
            )
            min_h = NOTEPAD_COLLAPSED_HEIGHT if collapsed else NOTEPAD_MIN_HEIGHT

            if self._window_factory is not None:
                factory = self._window_factory
            else:
                import webview

                factory = webview.create_window

            try:
                np_win = factory(
                    title=t("desktop.window.notepad_title"),
                    url=notepad_url,
                    width=bounds["width"],
                    height=bounds["visible_height"],
                    x=bounds["x"],
                    y=bounds["y"],
                    min_size=(NOTEPAD_MIN_WIDTH, min_h),
                    background_color=bg_color,
                    frameless=True,
                    easy_drag=False,
                    resizable=True,
                    shadow=True,
                    on_top=on_top,
                    focus=True,
                    text_select=True,
                    js_api=notepad_bridge,
                )
            except Exception:
                _unregister_notepad_close_handler(close_handler_id)
                return False

            if np_win is None:
                _unregister_notepad_close_handler(close_handler_id)
                return False

            notepad_bridge.attach(
                np_win,
                initial_bounds=bounds,
                on_top=on_top,
                collapsed=collapsed,
                expanded_height=bounds["height"],
            )

            events = getattr(np_win, "events", None)
            if events is not None:
                for ev_name, handler in (
                    ("closing", self._on_notepad_closing),
                    ("closed", self._on_notepad_closed),
                ):
                    ev = getattr(events, ev_name, None)
                    if ev is not None:
                        try:
                            ev += handler
                        except Exception:
                            pass

            if translucent:
                notepad_bridge.set_opacity(initial_opacity)

            with self._notepad_lock:
                if self._shutting_down:
                    should_discard = True
                else:
                    should_discard = False
                    old_handler_id = self._notepad_close_handler_id
                    self._notepad_window = np_win
                    self._notepad_bridge = notepad_bridge
                    self._notepad_close_handler_id = close_handler_id
                    self._notepad_visible = True
            if should_discard:
                _unregister_notepad_close_handler(close_handler_id)
                try:
                    np_win.destroy()
                except Exception:
                    pass
                return False
            if old_handler_id and old_handler_id != close_handler_id:
                _unregister_notepad_close_handler(old_handler_id)
            self._notify_main_notepad_visibility(True)
            return True
        finally:
            with self._notepad_lock:
                self._notepad_creating = False

    def close_notepad_window(self) -> bool:
        """Hide the standalone native OS Notepad window without closing the main window."""
        with self._notepad_lock:
            np_win = self._notepad_window
            self._notepad_visible = False
        if np_win is not None:
            self._hide_notepad_native(np_win)
        self._notify_main_notepad_visibility(False)
        return True

    def toggle_notepad_window(self, opts: Optional[dict[str, Any]] = None) -> bool:
        """Toggle standalone Notepad window visibility; returns True when now open, False when hidden."""
        if self.is_notepad_open():
            self.close_notepad_window()
            return False
        return self.open_notepad_window(opts)

    def _destroy_ai_for_shutdown(self) -> None:
        with self._ai_lock:
            self._shutting_down = True
            self._ai_visible = False
            ai_win = self._ai_window
            close_handler_id = self._ai_close_handler_id
            self._ai_window = None
            self._ai_bridge = None
            self._ai_close_handler_id = None
        _unregister_ai_close_handler(close_handler_id)
        if ai_win is None:
            return
        native = getattr(ai_win, "native", None)
        if native is not None and not getattr(native, "IsDisposed", False):
            def _close_native() -> None:
                try:
                    if not getattr(native, "IsDisposed", False):
                        native.Close()
                except Exception:
                    pass

            if _invoke_on_native_ui(native, _close_native, sync=False):
                return
        try:
            ai_win.destroy()
        except Exception:
            pass

    def _notify_main_ai_visibility(self, is_open: bool) -> None:
        win = self._window
        if win is None or self._shutting_down:
            return
        eval_js = getattr(win, "evaluate_js", None)
        if not callable(eval_js):
            return
        flag_js = "true" if is_open else "false"
        script = (
            f"window.dispatchEvent(new CustomEvent('utatan-ai-window-visibility', {{ detail: {flag_js} }}));"
        )

        def _dispatch() -> None:
            try:
                eval_js(script)
            except Exception:
                pass

        t = threading.Thread(target=_dispatch, daemon=True)
        t.start()

    def _on_ai_closing(self, *_args) -> bool:
        with self._ai_lock:
            if self._shutting_down:
                return True
            self._ai_visible = False
            ai_win = self._ai_window
        if ai_win is not None:
            self._hide_tool_window_native(ai_win)
        self._notify_main_ai_visibility(False)
        # Returning False cancels WinForms FormClosing so closing hides the standalone AI window cleanly
        return False

    def _on_ai_closed(self, *_args) -> None:
        with self._ai_lock:
            close_handler_id = self._ai_close_handler_id
            self._ai_window = None
            self._ai_bridge = None
            self._ai_close_handler_id = None
            self._ai_visible = False
        _unregister_ai_close_handler(close_handler_id)
        self._notify_main_ai_visibility(False)

    def is_ai_open(self) -> bool:
        """Return whether the standalone native OS AI chat window is currently visible."""
        with self._ai_lock:
            ai_win = self._ai_window
            visible = self._ai_visible
        if ai_win is None or not visible:
            return False
        native = getattr(ai_win, "native", None)
        if native is not None and getattr(native, "IsDisposed", False):
            stale_handler_id: Optional[str] = None
            with self._ai_lock:
                if self._ai_window is ai_win:
                    stale_handler_id = self._ai_close_handler_id
                    self._ai_window = None
                    self._ai_bridge = None
                    self._ai_close_handler_id = None
                    self._ai_visible = False
            _unregister_ai_close_handler(stale_handler_id)
            return False
        return True

    def open_ai_window(self, opts: Optional[dict[str, Any]] = None) -> bool:
        """Open (or reveal & focus) the independent native OS floating AI chat window."""
        safe_opts = opts if isinstance(opts, dict) else {}
        has_on_top = "on_top" in safe_opts or "onTop" in safe_opts
        has_translucent = "translucent" in safe_opts
        has_collapsed = "collapsed" in safe_opts
        explicit_opacity = _sanitize_opacity(
            safe_opts.get("opacity"),
            min_opacity=AI_WINDOW_MIN_OPACITY,
            max_opacity=AI_WINDOW_MAX_OPACITY,
        )
        on_top = bool(safe_opts.get("on_top", safe_opts.get("onTop", True)))
        collapsed = bool(safe_opts.get("collapsed", False))
        translucent = bool(safe_opts.get("translucent", False))
        if explicit_opacity is not None:
            initial_opacity = explicit_opacity
        else:
            initial_opacity = 0.68 if translucent else 1.0
        has_opacity = explicit_opacity is not None or has_translucent
        raw_bg = safe_opts.get("background_color", safe_opts.get("backgroundColor", "#0d0e11"))
        bg_color = (
            str(raw_bg).strip()
            if isinstance(raw_bg, str) and _HEX_BG_RE.match(raw_bg.strip())
            else "#0d0e11"
        )

        with self._ai_lock:
            if self._shutting_down:
                return False
            existing = self._ai_window
            existing_bridge = self._ai_bridge
            if existing is None:
                if self._ai_creating:
                    return True
                self._ai_creating = True

        if existing is not None:
            native = getattr(existing, "native", None)
            if native is None or not getattr(native, "IsDisposed", False):
                eff_on_top = on_top if has_on_top else None
                eff_opacity = initial_opacity if has_opacity else None
                if existing_bridge is not None:
                    if eff_on_top is not None:
                        existing_bridge.set_on_top(eff_on_top)
                    if eff_opacity is not None:
                        existing_bridge.set_opacity(eff_opacity)
                    if has_collapsed:
                        existing_bridge.set_collapsed(collapsed)
                shown = self._show_tool_window_native(
                    existing, on_top=eff_on_top, opacity=eff_opacity
                )
                if shown:
                    with self._ai_lock:
                        self._ai_visible = True
                    self._notify_main_ai_visibility(True)
                    return True
                return False

            stale_handler_id: Optional[str] = None
            with self._ai_lock:
                if self._ai_window is existing:
                    stale_handler_id = self._ai_close_handler_id
                    self._ai_window = None
                    self._ai_bridge = None
                    self._ai_close_handler_id = None
                    self._ai_visible = False
                if self._ai_creating:
                    should_return = True
                else:
                    should_return = False
                    self._ai_creating = True
            _unregister_ai_close_handler(stale_handler_id)
            if should_return:
                return True

        try:
            if not self._base_url and self._window_factory is None:
                return False
            if self._base_url and not _LOOPBACK_BASE_URL_RE.match(self._base_url):
                return False

            anchor_rect, dpi_scale = self._read_main_anchor_and_scale()
            work_areas = _get_logical_work_areas(dpi_scale)
            bounds = clamp_ai_window_bounds(
                _sanitize_int_opt(safe_opts.get("x")),
                _sanitize_int_opt(safe_opts.get("y")),
                _sanitize_int_opt(safe_opts.get("width")),
                _sanitize_int_opt(safe_opts.get("height")),
                work_areas,
                collapsed=collapsed,
                anchor_rect=anchor_rect,
            )

            close_handler_id = _register_ai_close_handler(self.close_ai_window)
            ai_bridge = AiWindowBridge(close_handler_id=close_handler_id)
            ai_url = (
                f"{self._base_url}/?window=ai"
                if self._base_url
                else "http://127.0.0.1/?window=ai"
            )
            min_h = AI_WINDOW_COLLAPSED_HEIGHT if collapsed else AI_WINDOW_MIN_HEIGHT

            if self._window_factory is not None:
                factory = self._window_factory
            else:
                import webview

                factory = webview.create_window

            try:
                ai_win = factory(
                    title=t("desktop.window.ai_title"),
                    url=ai_url,
                    width=bounds["width"],
                    height=bounds["visible_height"],
                    x=bounds["x"],
                    y=bounds["y"],
                    min_size=(AI_WINDOW_MIN_WIDTH, min_h),
                    background_color=bg_color,
                    frameless=True,
                    easy_drag=False,
                    resizable=True,
                    shadow=True,
                    on_top=on_top,
                    focus=True,
                    text_select=True,
                    js_api=ai_bridge,
                )
            except Exception:
                _unregister_ai_close_handler(close_handler_id)
                return False

            if ai_win is None:
                _unregister_ai_close_handler(close_handler_id)
                return False

            ai_bridge.attach(
                ai_win,
                initial_bounds=bounds,
                on_top=on_top,
                collapsed=collapsed,
                expanded_height=bounds["height"],
            )

            events = getattr(ai_win, "events", None)
            if events is not None:
                for ev_name, handler in (
                    ("closing", self._on_ai_closing),
                    ("closed", self._on_ai_closed),
                ):
                    ev = getattr(events, ev_name, None)
                    if ev is not None:
                        try:
                            ev += handler
                        except Exception:
                            pass

            if translucent or (explicit_opacity is not None and initial_opacity < AI_WINDOW_MAX_OPACITY):
                ai_bridge.set_opacity(initial_opacity)

            old_handler_id: Optional[str] = None
            with self._ai_lock:
                if self._shutting_down:
                    should_discard = True
                else:
                    should_discard = False
                    old_handler_id = self._ai_close_handler_id
                    self._ai_window = ai_win
                    self._ai_bridge = ai_bridge
                    self._ai_close_handler_id = close_handler_id
                    self._ai_visible = True
            if should_discard:
                _unregister_ai_close_handler(close_handler_id)
                try:
                    ai_win.destroy()
                except Exception:
                    pass
                return False
            if old_handler_id and old_handler_id != close_handler_id:
                _unregister_ai_close_handler(old_handler_id)
            self._notify_main_ai_visibility(True)
            return True
        finally:
            with self._ai_lock:
                self._ai_creating = False

    def close_ai_window(self) -> bool:
        """Hide the standalone native OS AI chat window without closing the main window."""
        with self._ai_lock:
            ai_win = self._ai_window
            self._ai_visible = False
        if ai_win is not None:
            self._hide_tool_window_native(ai_win)
        self._notify_main_ai_visibility(False)
        return True

    def toggle_ai_window(self, opts: Optional[dict[str, Any]] = None) -> bool:
        """Toggle standalone AI chat window visibility; returns True when now open, False when hidden."""
        if self.is_ai_open():
            self.close_ai_window()
            return False
        return self.open_ai_window(opts)

    def _ensure_native_workarea_hook(self) -> bool:
        """Attach the Win32 comctl32 WM_GETMINMAXINFO hook and taskbar styles on the UI thread."""
        if os.name != "nt" or self._window is None:
            return False
        native = getattr(self._window, "native", None)
        if native is None:
            return False
        if getattr(native, "IsDisposed", False):
            return False
        # Inspect WinForms Form surface on type first to avoid triggering Control.get_Handle() off UI thread.
        native_cls = type(native)
        has_surface = (
            hasattr(native_cls, "Handle")
            and hasattr(native_cls, "HandleCreated")
            and hasattr(native_cls, "HandleDestroyed")
        ) or (
            hasattr(native, "HandleCreated")
            and hasattr(native, "HandleDestroyed")
            and hasattr(native, "Handle")
        )
        if not has_surface:
            return False

        def _install_on_ui_thread() -> bool:
            if getattr(native, "IsDisposed", False):
                return False

            with self._hook_lock:
                existing = self._native_hook

            if existing is not None and getattr(existing, "_form", None) is native:
                existing.ensure_attached()
                return True

            new_hook = _Win32WorkAreaSubclassHook(native, self._min_logical_size)
            old_hook = None
            with self._hook_lock:
                cur = self._native_hook
                if cur is not None and getattr(cur, "_form", None) is native:
                    existing = cur
                else:
                    old_hook = cur
                    self._native_hook = new_hook
                    existing = None

            if existing is not None:
                existing.ensure_attached()
                return True

            if old_hook is not None:
                try:
                    old_hook.detach()
                except Exception:
                    pass

            try:
                new_hook.attach()
                return True
            except Exception:
                with self._hook_lock:
                    if self._native_hook is new_hook:
                        self._native_hook = None
                try:
                    new_hook.detach()
                except Exception:
                    pass
                return False

        try:
            if getattr(native, "InvokeRequired", False):
                if not getattr(native, "IsHandleCreated", False):
                    return False

                attached = [False]

                def _run() -> None:
                    attached[0] = _install_on_ui_thread()

                native.Invoke(_make_winforms_action(_run))
                return attached[0]
            return _install_on_ui_thread()
        except Exception:
            return False

    def _is_window_maximized(self) -> bool:
        if self._window is None:
            return False
        native = getattr(self._window, "native", None)
        if native is not None:
            if getattr(native, "IsDisposed", False):
                return False
            try:
                if hasattr(native, "WindowState"):
                    return str(native.WindowState).lower() == "maximized"
            except Exception:
                pass
            hwnd = _extract_hwnd(native)
            if hwnd and os.name == "nt":
                try:
                    return _win32_is_zoomed(hwnd)
                except Exception:
                    pass
        return self._is_maximized

    def is_maximized(self) -> bool:
        """Return whether the attached desktop window is currently maximized."""
        maximized = bool(self._is_window_maximized())
        self._is_maximized = maximized
        return maximized

    def start_resize(self, edge: str) -> bool:
        """Schedule a non-blocking Win32 8-direction edge/corner resize on the WinForms UI thread."""
        if not isinstance(edge, str) or edge not in RESIZE_EDGE_TO_HT:
            return False
        if self._window is None:
            return False
        native = getattr(self._window, "native", None)
        if native is None or getattr(native, "IsDisposed", False):
            return False
        if self._is_window_maximized() or bool(getattr(native, "is_fullscreen", False)):
            return False
        if hasattr(native, "IsHandleCreated") and not native.IsHandleCreated:
            return False
        hwnd = _extract_hwnd(native)
        if hwnd <= 0 and not (
            getattr(native, "InvokeRequired", False) and getattr(native, "IsHandleCreated", False)
        ):
            return False
        begin_invoke = getattr(native, "BeginInvoke", None)
        if not callable(begin_invoke):
            return False

        def _do_resize() -> None:
            try:
                if getattr(native, "IsDisposed", False):
                    return
                if self._is_window_maximized() or bool(getattr(native, "is_fullscreen", False)):
                    return
                self._ensure_native_workarea_hook()
                live_hwnd = _extract_hwnd(native)
                if live_hwnd <= 0:
                    return
                start_native_window_resize(live_hwnd, edge)
            except Exception:
                pass

        try:
            begin_invoke(_make_winforms_action(_do_resize))
            return True
        except Exception:
            return False

    def get_session_token(self) -> str:
        return SESSION_TOKEN

    def _update_window_title(self, win: Any, title: str) -> None:
        if win is None:
            return
        set_title = getattr(win, "set_title", None)
        if callable(set_title):
            try:
                set_title(title)
                return
            except Exception:
                pass
        native = getattr(win, "native", None)
        if native is not None and not getattr(native, "IsDisposed", False):
            def _apply() -> None:
                if not getattr(native, "IsDisposed", False) and hasattr(native, "Text"):
                    native.Text = title

            _invoke_on_native_ui(native, _apply, sync=False)

    def set_ui_language(self, lang: str) -> bool:
        """Validate UI language, update backend runtime language, and refresh open secondary window titles."""
        norm = normalize_lang(lang)
        if norm is None:
            return False
        set_runtime_lang(norm)
        with self._notepad_lock:
            np_win = self._notepad_window
        if np_win is not None:
            self._update_window_title(np_win, t("desktop.window.notepad_title", lang=norm))
        with self._ai_lock:
            ai_win = self._ai_window
        if ai_win is not None:
            self._update_window_title(ai_win, t("desktop.window.ai_title", lang=norm))
        return True

    def minimize_window(self) -> None:
        if self._window is None:
            return
        self._ensure_native_workarea_hook()
        self._window.minimize()

    def toggle_maximize(self) -> bool:
        if self._window is None:
            return False
        self._ensure_native_workarea_hook()
        is_max = self._is_window_maximized()
        if is_max:
            self._window.restore()
            self._is_maximized = False
        else:
            self._window.maximize()
            self._is_maximized = True
        return self._is_maximized

    def close_window(self) -> None:
        self._destroy_notepad_for_shutdown()
        self._destroy_ai_for_shutdown()
        if self._window is not None:
            self._window.destroy()

    def pick_open_file(self) -> Optional[str]:
        import webview

        if self._window is None:
            return None
        patterns = ";".join(f"*{ext}" for ext in sorted(get_allowed_open_exts()))
        file_types = (
            t("desktop.dialog.all_vocal_projects", patterns=patterns),
            t("desktop.dialog.utatan_projects"),
            t("desktop.dialog.all_files"),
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
        file_types = (
            t("desktop.dialog.project_file", ext=clean_ext),
            t("desktop.dialog.all_files"),
        )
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

    def pick_diffsinger_archive(self) -> Optional[str]:
        import webview

        if self._window is None:
            return None
        dialog_type = (
            webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
        )
        file_types = (
            t("desktop.dialog.diffsinger_archive"),
            t("desktop.dialog.zip_archives"),
            t("desktop.dialog.openutau_packages"),
        )
        result = self._window.create_file_dialog(
            dialog_type,
            allow_multiple=False,
            file_types=file_types,
        )
        selected: Optional[str] = None
        if isinstance(result, (list, tuple)):
            selected = str(result[0]) if result else None
        elif result:
            selected = str(result)
        if selected:
            authorize_diffsinger_archive(selected)
            return selected
        return None


def _notify_ai_backend_port(port: int) -> bool:
    """Safely publish the bound loopback HTTP port to app.ai.schemas if available."""
    try:
        schemas_mod = importlib.import_module("app.ai.schemas")
        set_port_fn = getattr(schemas_mod, "set_server_port", None)
        if callable(set_port_fn):
            set_port_fn(int(port))
            return True
    except Exception:
        pass
    return False


def _cleanup_ai_runtime() -> None:
    """Safely terminate managed AI harness subprocesses and remove MCP discovery metadata."""
    try:
        guard_mod = importlib.import_module("app.ai.process_guard")
        terminate_fn = getattr(guard_mod, "terminate_all_managed_processes", None)
        if callable(terminate_fn):
            terminate_fn()
    except Exception:
        pass
    try:
        bridge_mod = importlib.import_module("app.ai.mcp_stdio_bridge")
        remove_fn = getattr(bridge_mod, "remove_bridge_discovery_file", None)
        if callable(remove_fn):
            try:
                sig = inspect.signature(remove_fn)
                accepts_pid = "only_if_pid" in sig.parameters or any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                )
            except (TypeError, ValueError):
                accepts_pid = True
            if accepts_pid:
                remove_fn(only_if_pid=os.getpid())
            else:
                remove_fn()
    except Exception:
        pass


def main() -> None:
    # Support standalone JSON-RPC MCP stdio bridge before importing pywebview or starting GUI
    if "--mcp-stdio" in sys.argv:
        rc = _run_mcp_stdio_cli()
        if rc != 0:
            raise SystemExit(rc)
        return

    # Support clean CLI self-check smoke test for packaged builds: Utatan.exe --self-check
    if "--self-check" in sys.argv:
        out_path: Optional[Path] = None
        if "--self-check-out" in sys.argv:
            idx = sys.argv.index("--self-check-out")
            if idx + 1 < len(sys.argv):
                out_path = Path(sys.argv[idx + 1])
        try:
            import numpy as np
            import onnxruntime as ort
            import pypinyin

            from app.adapters.format_hub import (
                create_empty_project,
                export_project_to_bytes,
                import_project_from_bytes,
                list_extended_formats,
                list_supported_formats,
            )
            from app.audio.diffsinger_catalog import voicebank_manager
            from app.audio.diffsinger_engine import get_onnx_runtime_info
            from app.audio.embedded_singer import embedded_singer
            from app.core.models import EngineType, NoteItem, VocalRulesConfig
            from app.core.runtime_paths import get_frontend_dist, get_version, get_voicevox_runtime_dir
            from app.japanese.analyzer import analyze_lyrics_by_language

            dist_dir = get_frontend_dist()
            vv_dir = get_voicevox_runtime_dir()
            if not (dist_dir / "index.html").is_file():
                raise RuntimeError("Self-check failed: missing frontend dist/index.html")
            if not (vv_dir / "models" / "s0.vvm").is_file():
                raise RuntimeError("Self-check failed: missing embedded s0.vvm singing model")

            # Verify ONNX Runtime, NumPy, pypinyin, and DiffSinger catalog manager
            if not ort.get_available_providers():
                raise RuntimeError("Self-check failed: onnxruntime reported zero execution providers")
            if int(np.asarray([1.0], dtype=np.float32).size) != 1:
                raise RuntimeError("Self-check failed: numpy array initialization failed")
            if not pypinyin.lazy_pinyin("星河"):
                raise RuntimeError("Self-check failed: pypinyin returned empty pinyin")
            catalog_state = voicebank_manager.get_catalog_state()
            runtime_info = get_onnx_runtime_info()
            onnx_providers = list(catalog_state.get("onnx_providers") or [])
            engine_providers = list(runtime_info.get("onnx_providers") or [])
            if (
                not catalog_state.get("onnx_ready")
                or not runtime_info.get("onnx_ready")
                or len(catalog_state.get("catalog", [])) < 10
            ):
                raise RuntimeError(f"Self-check failed: DiffSinger catalog state invalid: {catalog_state}")
            if not onnx_providers or not engine_providers:
                raise RuntimeError("Self-check failed: no local ONNX execution providers available")
            if any("azure" in p.lower() for p in (*onnx_providers, *engine_providers)):
                raise RuntimeError(
                    f"Self-check failed: filtered onnx_providers unexpectedly contained Azure: {onnx_providers} / {engine_providers}"
                )

            analyzed = analyze_lyrics_by_language("桜が咲く", VocalRulesConfig(lyric_language="ja"))
            if len(analyzed.morae) < 4:
                raise RuntimeError("Self-check failed: SudachiPy Japanese engine returned invalid morae")
            analyzed_zh = analyze_lyrics_by_language("星河闪烁", VocalRulesConfig(lyric_language="zh"))
            if len(analyzed_zh.morae) < 4:
                raise RuntimeError("Self-check failed: Chinese lyric analyzer returned invalid morae")
            analyzed_en = analyze_lyrics_by_language("melody starlight", VocalRulesConfig(lyric_language="en"))
            if len(analyzed_en.morae) < 4:
                raise RuntimeError("Self-check failed: English lyric analyzer returned invalid morae")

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
                f"(morae={len(analyzed.morae)}, morae_zh={len(analyzed_zh.morae)}, morae_en={len(analyzed_en.morae)}, "
                f"singers={singers_count}, diffsinger_catalog={len(catalog_state.get('catalog', []))}, "
                f"onnx_providers={','.join(onnx_providers)}, "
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
                # Detect prior failed/interrupted updates and safely clean stale .updates payloads
                update_manager.inspect_and_cleanup_startup(data_dir)
        elif mode == "portable":
            wv_dir = storage_root / "data" / "webview"
            wv_dir.mkdir(parents=True, exist_ok=True)
            storage_path = str(wv_dir)
            private_mode = False
            update_manager.inspect_and_cleanup_startup(storage_root)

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

    _notify_ai_backend_port(port)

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
        text_select=True,
        js_api=bridge,
    )
    bridge.attach(window, base_url=base_url)

    def _shutdown_for_update() -> None:
        # Arm process-exit watchdog FIRST so a blocked cross-thread WinForms/WebView2 destroy can never stall the update
        watchdog = threading.Timer(2.0, lambda: os._exit(0))
        watchdog.daemon = True
        watchdog.start()
        server.should_exit = True
        _cleanup_ai_runtime()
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
        _cleanup_ai_runtime()
        server.should_exit = True
        try:
            sock.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
