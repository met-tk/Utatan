"""Utatan frameless native desktop launcher powered by pywebview (Windows WebView2) + local FastAPI engine."""

from __future__ import annotations

import ctypes
import json
import os
import socket
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path
from typing import Callable, Optional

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


WM_GETMINMAXINFO = 0x0024
WM_NCDESTROY = 0x0082
WM_NCLBUTTONDOWN = 0x00A1
MONITOR_DEFAULTTONEAREST = 0x00000002
MONITORINFOF_PRIMARY = 0x00000001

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


_USER32 = None
_SHELL32 = None
_WINFORMS_WORKAREA_HOOK_CLS = None
_WINFORMS_WORKAREA_HOOK_LOCK = threading.Lock()
_WINFORMS_ACTION_CLS = None


def _get_user32():
    global _USER32
    if _USER32 is None and os.name == "nt":
        dll = ctypes.WinDLL("user32", use_last_error=True)
        dll.MonitorFromWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        dll.MonitorFromWindow.restype = ctypes.c_void_p
        dll.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MONITORINFO)]
        dll.GetMonitorInfoW.restype = ctypes.c_int
        dll.IsZoomed.argtypes = [ctypes.c_void_p]
        dll.IsZoomed.restype = ctypes.c_int
        dll.ReleaseCapture.argtypes = []
        dll.ReleaseCapture.restype = ctypes.c_int
        dll.SendMessageW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_size_t,
            ctypes.c_ssize_t,
        ]
        dll.SendMessageW.restype = ctypes.c_ssize_t
        if hasattr(dll, "GetDpiForWindow"):
            dll.GetDpiForWindow.argtypes = [ctypes.c_void_p]
            dll.GetDpiForWindow.restype = ctypes.c_uint32
        _USER32 = dll
    return _USER32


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


def start_native_window_resize(hwnd: int, edge: str, *, user32=None) -> bool:
    """Trigger native Win32 modal edge/corner resize on hwnd for a whitelisted 8-direction edge."""
    if not isinstance(edge, str):
        return False
    ht_code = RESIZE_EDGE_TO_HT.get(edge)
    if ht_code is None:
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


def _get_winforms_workarea_hook_cls():
    """Lazily build and cache the CLR WinForms NativeWindow subclass that handles WM_GETMINMAXINFO."""
    global _WINFORMS_WORKAREA_HOOK_CLS
    if _WINFORMS_WORKAREA_HOOK_CLS is not None:
        return _WINFORMS_WORKAREA_HOOK_CLS
    if os.name != "nt":
        return None
    with _WINFORMS_WORKAREA_HOOK_LOCK:
        if _WINFORMS_WORKAREA_HOOK_CLS is not None:
            return _WINFORMS_WORKAREA_HOOK_CLS
        import clr

        clr.AddReference("System.Windows.Forms")
        import System.Windows.Forms as WinForms
        from System import IntPtr

        msg_ref_type = clr.GetClrType(WinForms.Message).MakeByRefType()

        class _FramelessWorkAreaNativeWindow(WinForms.NativeWindow):
            __namespace__ = "Utatan.Desktop.WinForms"

            def __init__(self, form, min_logical_size: tuple[int, int] = DEFAULT_MIN_SIZE) -> None:
                super().__init__()
                self._form = form
                self._min_logical_size = min_logical_size
                self._events_bound = False

            def _assign_if_needed(self, handle) -> None:
                if handle is None or handle == IntPtr.Zero:
                    return
                if self.Handle == handle:
                    return
                if self.Handle != IntPtr.Zero:
                    self.ReleaseHandle()
                self.AssignHandle(handle)

            def _on_handle_created(self, sender, _args) -> None:
                try:
                    self._assign_if_needed(sender.Handle)
                except Exception:
                    pass

            def _on_handle_destroyed(self, _sender, _args) -> None:
                try:
                    if self.Handle != IntPtr.Zero:
                        self.ReleaseHandle()
                except Exception:
                    pass

            def attach(self) -> None:
                if self._form is None:
                    return
                if not self._events_bound:
                    self._form.HandleCreated += self._on_handle_created
                    self._form.HandleDestroyed += self._on_handle_destroyed
                    self._events_bound = True
                if not getattr(self._form, "IsDisposed", False):
                    self._assign_if_needed(self._form.Handle)

            def detach(self) -> None:
                if self._form is not None and self._events_bound:
                    try:
                        self._form.HandleCreated -= self._on_handle_created
                        self._form.HandleDestroyed -= self._on_handle_destroyed
                    except Exception:
                        pass
                    self._events_bound = False
                try:
                    if self.Handle != IntPtr.Zero:
                        self.ReleaseHandle()
                except Exception:
                    pass
                self._form = None

            @clr.clrmethod(None, [msg_ref_type])
            def WndProc(self, m):
                msg_id = int(m.Msg)
                m = self.DefWndProc(m)
                if msg_id == WM_GETMINMAXINFO:
                    try:
                        form = self._form
                        if form is None or not getattr(form, "is_fullscreen", False):
                            hwnd = int(m.HWnd.ToInt64())
                            lparam = int(m.LParam.ToInt64())
                            if apply_workarea_to_minmaxinfo(
                                hwnd,
                                lparam,
                                min_logical_size=self._min_logical_size,
                            ):
                                m.Result = IntPtr.Zero
                    except Exception:
                        pass
                elif msg_id == WM_NCDESTROY:
                    try:
                        if self.Handle != IntPtr.Zero:
                            self.ReleaseHandle()
                    except Exception:
                        pass
                return m

        _WINFORMS_WORKAREA_HOOK_CLS = _FramelessWorkAreaNativeWindow
        return _WINFORMS_WORKAREA_HOOK_CLS


class DesktopBridge:
    """JS <-> Python native file dialog & frameless window control bridge."""

    def __init__(self) -> None:
        self._window = None
        self._is_maximized = False
        self._min_logical_size: tuple[int, int] = DEFAULT_MIN_SIZE
        self._native_hook = None
        self._hook_lock = threading.Lock()

    def attach(self, window) -> None:
        self._window = window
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

    def _on_before_show(self, *_args) -> None:
        self._ensure_native_workarea_hook()

    def _on_shown(self, *_args) -> None:
        self._ensure_native_workarea_hook()

    def _on_maximized(self, *_args) -> None:
        self._is_maximized = True

    def _on_restored(self, *_args) -> None:
        self._is_maximized = False

    def _on_closed(self, *_args) -> None:
        with self._hook_lock:
            hook = self._native_hook
            self._native_hook = None
        if hook is not None:
            try:
                form = getattr(hook, "_form", None)
                if form is None or not getattr(form, "InvokeRequired", False):
                    hook.detach()
            except Exception:
                pass

    def _ensure_native_workarea_hook(self) -> bool:
        """Attach the WinForms NativeWindow WM_GETMINMAXINFO hook to window.native.Handle once."""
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

        with self._hook_lock:
            if self._native_hook is not None and getattr(self._native_hook, "_form", None) is native:
                return True

        def _install_on_ui_thread() -> bool:
            if getattr(native, "IsDisposed", False):
                return False
            with self._hook_lock:
                if self._native_hook is not None and getattr(self._native_hook, "_form", None) is native:
                    return True
                hook_cls = _get_winforms_workarea_hook_cls()
                if hook_cls is None:
                    return False
                if self._native_hook is not None:
                    try:
                        self._native_hook.detach()
                    except Exception:
                        pass
                    self._native_hook = None
                hook = hook_cls(native, self._min_logical_size)
                hook.attach()
                self._native_hook = hook
                return True

        try:
            if getattr(native, "InvokeRequired", False):
                if not getattr(native, "IsHandleCreated", False):
                    return False
                from System import Action

                attached = [False]

                def _run() -> None:
                    attached[0] = _install_on_ui_thread()

                native.Invoke(Action(_run))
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

    def minimize_window(self) -> None:
        if self._window is not None:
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
