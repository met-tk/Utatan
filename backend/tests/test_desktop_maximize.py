"""Tests for Windows frameless window maximize work-area clamping, 8-way resize, and DesktopBridge."""

from __future__ import annotations

import ctypes
import importlib.util
import os
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DESKTOP_MAIN_PATH = REPO_ROOT / "desktop" / "main.py"


def _load_desktop_main():
    spec = importlib.util.spec_from_file_location("utatan_desktop_main", DESKTOP_MAIN_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


desktop_main = _load_desktop_main()


class _SimpleEvent:
    def __init__(self) -> None:
        self._handlers = []

    def __iadd__(self, fn):
        self._handlers.append(fn)
        return self

    def fire(self, *args) -> None:
        for fn in list(self._handlers):
            fn(*args)


class _FakeWindow:
    def __init__(self, native=None, min_size=(1024, 660)) -> None:
        self.native = native
        self.min_size = min_size
        self.events = SimpleNamespace(
            before_show=_SimpleEvent(),
            shown=_SimpleEvent(),
            maximized=_SimpleEvent(),
            restored=_SimpleEvent(),
            closed=_SimpleEvent(),
        )
        self.calls: list[str] = []

    def maximize(self) -> None:
        self.calls.append("maximize")
        if self.native is not None and hasattr(self.native, "WindowState"):
            self.native.WindowState = "Maximized"

    def restore(self) -> None:
        self.calls.append("restore")
        if self.native is not None and hasattr(self.native, "WindowState"):
            self.native.WindowState = "Normal"

    def minimize(self) -> None:
        self.calls.append("minimize")

    def destroy(self) -> None:
        self.calls.append("destroy")


def test_compute_workarea_minmax_all_docked_taskbar_edges():
    # Bottom taskbar (40px)
    res_bottom = desktop_main.compute_workarea_minmax(
        (0, 0, 1920, 1080),
        (0, 0, 1920, 1040),
        min_logical_size=(1024, 660),
        dpi_scale=1.0,
    )
    assert res_bottom["max_position"] == (0, 0)
    assert res_bottom["max_size"] == (1920, 1040)
    assert res_bottom["min_track_size"] == (1024, 660)

    # Top taskbar (48px)
    res_top = desktop_main.compute_workarea_minmax(
        (0, 0, 1920, 1080),
        (0, 48, 1920, 1080),
        min_logical_size=(1024, 660),
        dpi_scale=1.0,
    )
    assert res_top["max_position"] == (0, 48)
    assert res_top["max_size"] == (1920, 1032)

    # Left taskbar (72px)
    res_left = desktop_main.compute_workarea_minmax(
        (0, 0, 1920, 1080),
        (72, 0, 1920, 1080),
        min_logical_size=(1024, 660),
        dpi_scale=1.0,
    )
    assert res_left["max_position"] == (72, 0)
    assert res_left["max_size"] == (1848, 1080)

    # Right taskbar (72px)
    res_right = desktop_main.compute_workarea_minmax(
        (0, 0, 1920, 1080),
        (0, 0, 1848, 1080),
        min_logical_size=(1024, 660),
        dpi_scale=1.0,
    )
    assert res_right["max_position"] == (0, 0)
    assert res_right["max_size"] == (1848, 1080)


def test_compute_workarea_minmax_multimonitor_and_high_dpi():
    # Secondary monitor placed to the LEFT of primary (negative coordinates) with top taskbar
    res_left_mon = desktop_main.compute_workarea_minmax(
        (-2560, 0, 0, 1440),
        (-2560, 60, 0, 1440),
        min_logical_size=(1024, 660),
        dpi_scale=1.25,
    )
    assert res_left_mon["max_position"] == (0, 60)
    assert res_left_mon["max_size"] == (2560, 1380)
    assert res_left_mon["min_track_size"] == (1280, 825)

    # Secondary 4K monitor (200% DPI) larger than primary 1080p: ptMaxTrackSize must not clip
    res_4k_secondary = desktop_main.compute_workarea_minmax(
        (1920, 0, 5760, 2160),
        (1920, 0, 5760, 2080),
        min_logical_size=(1024, 660),
        dpi_scale=2.0,
        current_max_track=(1940, 1100),
    )
    assert res_4k_secondary["max_position"] == (0, 0)
    assert res_4k_secondary["max_size"] == (3840, 2080)
    assert res_4k_secondary["min_track_size"] == (2048, 1320)
    assert res_4k_secondary["max_track_size"] == (3840, 2080)

    # Small screen must clamp ptMinTrackSize so it never exceeds ptMaxSize
    res_small = desktop_main.compute_workarea_minmax(
        (0, 0, 800, 600),
        (0, 0, 800, 560),
        min_logical_size=(1024, 660),
        dpi_scale=1.0,
    )
    assert res_small["max_size"] == (800, 560)
    assert res_small["min_track_size"] == (800, 560)


@pytest.mark.parametrize(
    ("edge", "expected_pos", "expected_size"),
    [
        (desktop_main.ABE_BOTTOM, (0, 0), (1920, 1078)),
        (desktop_main.ABE_TOP, (0, 2), (1920, 1078)),
        (desktop_main.ABE_LEFT, (2, 0), (1918, 1080)),
        (desktop_main.ABE_RIGHT, (0, 0), (1918, 1080)),
    ],
)
def test_compute_workarea_minmax_autohide_taskbar_edges(edge, expected_pos, expected_size):
    # When taskbar is auto-hidden, rcWork == rcMonitor and the hosting edge gets a 2px reveal inset
    res = desktop_main.compute_workarea_minmax(
        (0, 0, 1920, 1080),
        (0, 0, 1920, 1080),
        autohide_edges=(edge,),
        min_logical_size=(1024, 660),
        dpi_scale=1.0,
    )
    assert res["max_position"] == expected_pos
    assert res["max_size"] == expected_size


def test_compute_workarea_minmax_does_not_double_inset_docked_edge():
    # If rcWork already excludes a docked bottom taskbar, passing ABE_BOTTOM must not shrink further
    res = desktop_main.compute_workarea_minmax(
        (0, 0, 1920, 1080),
        (0, 0, 1920, 1040),
        autohide_edges=(desktop_main.ABE_BOTTOM,),
    )
    assert res["max_position"] == (0, 0)
    assert res["max_size"] == (1920, 1040)


def test_apply_workarea_to_minmaxinfo_mutates_struct_in_place():
    mmi = desktop_main._MINMAXINFO()
    mmi.ptMaxPosition.x = 0
    mmi.ptMaxPosition.y = 0
    mmi.ptMaxSize.x = 2560
    mmi.ptMaxSize.y = 1440
    mmi.ptMinTrackSize.x = 300
    mmi.ptMinTrackSize.y = 200
    mmi.ptMaxTrackSize.x = 1920
    mmi.ptMaxTrackSize.y = 1080

    ok = desktop_main.apply_workarea_to_minmaxinfo(
        hwnd=0x1234,
        lparam=ctypes.addressof(mmi),
        min_logical_size=(1024, 660),
        monitor_info_provider=lambda _h: ((-2560, 0, 0, 1440), (-2560, 0, 0, 1392), False),
        autohide_edges_provider=lambda _rc, _p: (),
        dpi_scale_provider=lambda _h: 1.5,
    )
    assert ok is True
    assert (mmi.ptMaxPosition.x, mmi.ptMaxPosition.y) == (0, 0)
    assert (mmi.ptMaxSize.x, mmi.ptMaxSize.y) == (2560, 1392)
    assert (mmi.ptMinTrackSize.x, mmi.ptMinTrackSize.y) == (1536, 990)
    assert (mmi.ptMaxTrackSize.x, mmi.ptMaxTrackSize.y) == (2560, 1392)

    # Zero hwnd or lparam safely returns False without altering struct
    assert desktop_main.apply_workarea_to_minmaxinfo(0, ctypes.addressof(mmi)) is False
    assert desktop_main.apply_workarea_to_minmaxinfo(0x1234, 0) is False


def test_desktop_bridge_toggle_maximize_and_external_state_sync():
    bridge = desktop_main.DesktopBridge()
    assert bridge.toggle_maximize() is False

    # Window without native attribute uses fallback boolean toggle
    win_no_native = _FakeWindow(native=None)
    bridge.attach(win_no_native)
    assert bridge.toggle_maximize() is True
    assert bridge.toggle_maximize() is False
    assert win_no_native.calls == ["maximize", "restore"]

    # Window with native.WindowState reflects external Win+Up / Win+Down transitions
    fake_native = SimpleNamespace(WindowState="Normal")
    win_with_native = _FakeWindow(native=fake_native)
    bridge2 = desktop_main.DesktopBridge()
    bridge2.attach(win_with_native)

    # External system maximize (e.g. Win+Up) before button click -> toggle_maximize must restore
    fake_native.WindowState = "Maximized"
    assert bridge2.toggle_maximize() is False
    assert win_with_native.calls == ["restore"]
    assert fake_native.WindowState == "Normal"

    # Next click maximizes
    assert bridge2.toggle_maximize() is True
    assert win_with_native.calls == ["restore", "maximize"]
    assert fake_native.WindowState == "Maximized"

    # External system restore -> event updates state and next click maximizes
    fake_native.WindowState = "Normal"
    win_with_native.events.restored.fire()
    assert bridge2.toggle_maximize() is True
    assert win_with_native.calls == ["restore", "maximize", "maximize"]


@pytest.mark.skipif(os.name != "nt", reason="Windows-only WinForms NativeWindow integration test")
def test_winforms_frameless_maximize_respects_workarea_and_restores():
    import clr

    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    import System.Windows.Forms as WinForms
    from System import IntPtr
    from System.Drawing import Point, Size

    WM_SYSCOMMAND = 0x0112
    SC_MAXIMIZE = 0xF030
    SC_RESTORE = 0xF120

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.SetProcessDPIAware()

    form = WinForms.Form()
    form.StartPosition = WinForms.FormStartPosition.Manual
    hwnd_init = int(form.Handle.ToInt64())
    scale = desktop_main._get_window_dpi_scale(hwnd_init)
    form.Location = Point(140, 100)
    form.Size = Size(int(1000 * scale), int(640 * scale))
    form.MinimumSize = Size(int(640 * scale), int(480 * scale))
    form.FormBorderStyle = getattr(WinForms.FormBorderStyle, "None")
    form.ShowInTaskbar = False
    form.Opacity = 0.0

    class _WinFormsWindowAdapter:
        def __init__(self, native_form) -> None:
            self.native = native_form
            self.min_size = (640, 480)
            self.events = SimpleNamespace(
                before_show=_SimpleEvent(),
                shown=_SimpleEvent(),
                maximized=_SimpleEvent(),
                restored=_SimpleEvent(),
                closed=_SimpleEvent(),
            )

        def maximize(self) -> None:
            self.native.WindowState = WinForms.FormWindowState.Maximized
            WinForms.Application.DoEvents()

        def restore(self) -> None:
            self.native.WindowState = WinForms.FormWindowState.Normal
            WinForms.Application.DoEvents()

    adapter = _WinFormsWindowAdapter(form)
    bridge = desktop_main.DesktopBridge()
    bridge.attach(adapter)

    try:
        adapter.events.before_show.fire()
        form.Show()
        WinForms.Application.DoEvents()

        assert bridge._native_hook is not None
        assert bridge._native_hook.Handle == form.Handle

        initial_bounds = (form.Bounds.X, form.Bounds.Y, form.Bounds.Width, form.Bounds.Height)
        scr = WinForms.Screen.FromControl(form)
        expected_work = (
            scr.WorkingArea.X,
            scr.WorkingArea.Y,
            scr.WorkingArea.Width,
            scr.WorkingArea.Height,
        )
        # Allow 2px auto-hide inset if current host machine happens to have auto-hide taskbar enabled
        screen_bounds = (scr.Bounds.X, scr.Bounds.Y, scr.Bounds.Width, scr.Bounds.Height)
        autohide_edges = (
            desktop_main._detect_autohide_taskbar_edges(
                (scr.Bounds.Left, scr.Bounds.Top, scr.Bounds.Right, scr.Bounds.Bottom),
                bool(scr.Primary),
            )
            if expected_work == screen_bounds
            else ()
        )
        expected_calc = desktop_main.compute_workarea_minmax(
            (scr.Bounds.Left, scr.Bounds.Top, scr.Bounds.Right, scr.Bounds.Bottom),
            (scr.WorkingArea.Left, scr.WorkingArea.Top, scr.WorkingArea.Right, scr.WorkingArea.Bottom),
            autohide_edges=autohide_edges,
            min_logical_size=adapter.min_size,
        )
        expected_rect = (
            scr.Bounds.Left + expected_calc["max_position"][0],
            scr.Bounds.Top + expected_calc["max_position"][1],
            expected_calc["max_size"][0],
            expected_calc["max_size"][1],
        )

        # Path 1 & 2: DesktopBridge.toggle_maximize (maximize button & titlebar double-click)
        assert bridge.toggle_maximize() is True
        max_bounds = (form.Bounds.X, form.Bounds.Y, form.Bounds.Width, form.Bounds.Height)
        assert max_bounds == expected_rect
        assert str(form.WindowState).lower() == "maximized"

        assert bridge.toggle_maximize() is False
        restored_bounds = (form.Bounds.X, form.Bounds.Y, form.Bounds.Width, form.Bounds.Height)
        assert restored_bounds == initial_bounds
        assert str(form.WindowState).lower() == "normal"

        # Path 3: System WM_SYSCOMMAND SC_MAXIMIZE / SC_RESTORE (Win+Up / Aero Snap / system)
        hwnd = int(form.Handle.ToInt64())
        user32.SendMessageW(hwnd, WM_SYSCOMMAND, SC_MAXIMIZE, 0)
        WinForms.Application.DoEvents()
        sys_max_bounds = (form.Bounds.X, form.Bounds.Y, form.Bounds.Width, form.Bounds.Height)
        assert sys_max_bounds == expected_rect
        assert str(form.WindowState).lower() == "maximized"

        # Toggle via DesktopBridge after system maximize must accurately restore
        assert bridge.toggle_maximize() is False
        sys_restored_bounds = (form.Bounds.X, form.Bounds.Y, form.Bounds.Width, form.Bounds.Height)
        assert sys_restored_bounds == initial_bounds

        # Also confirm SC_RESTORE restores cleanly after SC_MAXIMIZE
        user32.SendMessageW(hwnd, WM_SYSCOMMAND, SC_MAXIMIZE, 0)
        WinForms.Application.DoEvents()
        user32.SendMessageW(hwnd, WM_SYSCOMMAND, SC_RESTORE, 0)
        WinForms.Application.DoEvents()
        assert (form.Bounds.X, form.Bounds.Y, form.Bounds.Width, form.Bounds.Height) == initial_bounds

        # Direct WM_GETMINMAXINFO probe verifies live ptMaxPosition / ptMaxSize / ptMinTrackSize
        probe = desktop_main._MINMAXINFO()
        user32.SendMessageW(hwnd, desktop_main.WM_GETMINMAXINFO, 0, ctypes.addressof(probe))
        assert (probe.ptMaxPosition.x, probe.ptMaxPosition.y) == expected_calc["max_position"]
        assert (probe.ptMaxSize.x, probe.ptMaxSize.y) == expected_calc["max_size"]
        assert 0 < probe.ptMinTrackSize.x <= expected_calc["max_size"][0]
        assert 0 < probe.ptMinTrackSize.y <= expected_calc["max_size"][1]
    finally:
        hook_ref = bridge._native_hook
        form.Close()
        WinForms.Application.DoEvents()
        adapter.events.closed.fire()
        form.Dispose()
        if hook_ref is not None:
            assert hook_ref.Handle == IntPtr.Zero
        assert bridge._native_hook is None


class _FakeUser32:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def ReleaseCapture(self) -> int:
        self.calls.append(("ReleaseCapture",))
        return 1

    def SendMessageW(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        self.calls.append(("SendMessageW", hwnd, msg, wparam, lparam))
        return 0


class _FakeResizeNative:
    def __init__(
        self,
        *,
        handle: int = 0x2468,
        window_state: str = "Normal",
        is_fullscreen: bool = False,
        is_disposed: bool = False,
        is_handle_created: bool = True,
        invoke_required: bool = True,
    ) -> None:
        self.Handle = handle
        self.WindowState = window_state
        self.is_fullscreen = is_fullscreen
        self.IsDisposed = is_disposed
        self.IsHandleCreated = is_handle_created
        self.InvokeRequired = invoke_required
        self.begin_invoke_queue: list = []
        self.sync_invoke_calls = 0

    def BeginInvoke(self, action) -> None:
        self.begin_invoke_queue.append(action)

    def Invoke(self, action) -> None:
        self.sync_invoke_calls += 1
        action()

    def pump_one(self) -> None:
        action = self.begin_invoke_queue.pop(0)
        action()


def test_resize_edge_whitelist_and_start_native_window_resize():
    expected_map = {
        "left": 10,
        "right": 11,
        "top": 12,
        "top-left": 13,
        "top-right": 14,
        "bottom": 15,
        "bottom-left": 16,
        "bottom-right": 17,
    }
    assert desktop_main.WM_NCLBUTTONDOWN == 0x00A1
    assert desktop_main.RESIZE_EDGE_TO_HT == expected_map

    for edge, expected_ht in expected_map.items():
        fake_u32 = _FakeUser32()
        assert desktop_main.start_native_window_resize(0x5678, edge, user32=fake_u32) is True
        assert fake_u32.calls == [
            ("ReleaseCapture",),
            ("SendMessageW", 0x5678, desktop_main.WM_NCLBUTTONDOWN, expected_ht, 0),
        ]

    for bad_edge in ("", "center", "caption", "LEFT", "top_left", "right ", None, 123):
        fake_u32 = _FakeUser32()
        assert desktop_main.start_native_window_resize(0x5678, bad_edge, user32=fake_u32) is False
        assert fake_u32.calls == []

    for bad_hwnd in (0, -1):
        fake_u32 = _FakeUser32()
        assert desktop_main.start_native_window_resize(bad_hwnd, "bottom-right", user32=fake_u32) is False
        assert fake_u32.calls == []


def test_desktop_bridge_start_resize_rejects_invalid_maximized_fullscreen_and_unready():
    bridge_detached = desktop_main.DesktopBridge()
    assert bridge_detached.start_resize("right") is False

    bridge_no_native = desktop_main.DesktopBridge()
    bridge_no_native.attach(_FakeWindow(native=None))
    assert bridge_no_native.start_resize("right") is False

    # Invalid edges rejected before touching BeginInvoke
    native = _FakeResizeNative()
    bridge = desktop_main.DesktopBridge()
    bridge.attach(_FakeWindow(native=native))
    for bad_edge in ("", "center", "TOP", "bottom_right", None, 42):
        assert bridge.start_resize(bad_edge) is False
    assert native.begin_invoke_queue == []

    # Maximized state rejected
    native.WindowState = "Maximized"
    assert bridge.start_resize("bottom-right") is False
    assert native.begin_invoke_queue == []

    # Fullscreen state rejected even if WindowState appears Normal
    native.WindowState = "Normal"
    native.is_fullscreen = True
    assert bridge.start_resize("bottom-right") is False
    assert native.begin_invoke_queue == []

    # Disposed / uncreated handle / zero handle / missing BeginInvoke rejected
    native.is_fullscreen = False
    native.IsDisposed = True
    assert bridge.start_resize("left") is False

    native.IsDisposed = False
    native.IsHandleCreated = False
    assert bridge.start_resize("left") is False

    native_zero_hwnd = _FakeResizeNative(handle=0, invoke_required=False)
    bridge_zero = desktop_main.DesktopBridge()
    bridge_zero.attach(_FakeWindow(native=native_zero_hwnd))
    assert bridge_zero.start_resize("left") is False

    native_no_begin = SimpleNamespace(Handle=0x2468, WindowState="Normal", is_fullscreen=False)
    bridge_no_begin = desktop_main.DesktopBridge()
    bridge_no_begin.attach(_FakeWindow(native=native_no_begin))
    assert bridge_no_begin.start_resize("left") is False


def test_desktop_bridge_start_resize_dispatches_async_via_begin_invoke_non_blocking(monkeypatch):
    fake_u32 = _FakeUser32()
    monkeypatch.setattr(desktop_main, "_get_user32", lambda: fake_u32)

    native = _FakeResizeNative(handle=0x2468, window_state="Normal", invoke_required=True)
    bridge = desktop_main.DesktopBridge()
    bridge.attach(_FakeWindow(native=native))

    # Dispatch all 8 directions from a background worker thread (mirroring pywebview JS bridge)
    for edge, expected_ht in desktop_main.RESIZE_EDGE_TO_HT.items():
        fake_u32.calls.clear()
        result_box: list[bool] = []
        done = threading.Event()

        def _invoke_from_bridge_thread(target_edge=edge) -> None:
            result_box.append(bridge.start_resize(target_edge))
            done.set()

        worker = threading.Thread(target=_invoke_from_bridge_thread)
        worker.start()
        assert done.wait(timeout=2.0) is True
        worker.join(timeout=2.0)

        # Must return True immediately without running ReleaseCapture / SendMessageW synchronously
        assert result_box == [True]
        assert fake_u32.calls == []
        assert native.sync_invoke_calls == 0
        assert len(native.begin_invoke_queue) == 1

        # Pumping BeginInvoke queue on UI thread performs ReleaseCapture + SendMessageW
        native.pump_one()
        assert fake_u32.calls == [
            ("ReleaseCapture",),
            ("SendMessageW", 0x2468, desktop_main.WM_NCLBUTTONDOWN, expected_ht, 0),
        ]

    # Race guard: if window becomes maximized before UI thread pumps BeginInvoke, skip resize safely
    fake_u32.calls.clear()
    assert bridge.start_resize("top-left") is True
    assert len(native.begin_invoke_queue) == 1
    native.WindowState = "Maximized"
    native.pump_one()
    assert fake_u32.calls == []


def test_desktop_bridge_is_maximized_reflects_window_state(monkeypatch):
    bridge_detached = desktop_main.DesktopBridge()
    assert bridge_detached.is_maximized() is False

    # Fallback mode without native object
    win_no_native = _FakeWindow(native=None)
    bridge_fallback = desktop_main.DesktopBridge()
    bridge_fallback.attach(win_no_native)
    assert bridge_fallback.is_maximized() is False
    assert bridge_fallback.toggle_maximize() is True
    assert bridge_fallback.is_maximized() is True
    win_no_native.events.restored.fire()
    assert bridge_fallback.is_maximized() is False
    win_no_native.events.maximized.fire()
    assert bridge_fallback.is_maximized() is True

    # Native WindowState mode reflects external transitions directly
    native = _FakeResizeNative(window_state="Normal")
    bridge_native = desktop_main.DesktopBridge()
    bridge_native.attach(_FakeWindow(native=native))
    assert bridge_native.is_maximized() is False
    native.WindowState = "Maximized"
    assert bridge_native.is_maximized() is True
    native.WindowState = "Minimized"
    assert bridge_native.is_maximized() is False
    native.IsDisposed = True
    assert bridge_native.is_maximized() is False

    # HWND-only native falls back to Win32 IsZoomed
    zoomed_state = {"value": True}
    monkeypatch.setattr(desktop_main, "_win32_is_zoomed", lambda _hwnd: zoomed_state["value"])
    hwnd_only_native = SimpleNamespace(Handle=0x4321)
    bridge_hwnd = desktop_main.DesktopBridge()
    bridge_hwnd.attach(_FakeWindow(native=hwnd_only_native))
    if os.name == "nt":
        assert bridge_hwnd.is_maximized() is True
        zoomed_state["value"] = False
        assert bridge_hwnd.is_maximized() is False


@pytest.mark.skipif(os.name != "nt", reason="Windows-only WinForms frameless resize integration test")
def test_winforms_frameless_start_resize_and_min_track_size():
    import clr

    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    import System.Windows.Forms as WinForms
    from System import IntPtr
    from System.Drawing import Point, Size

    WM_CANCELMODE = 0x001F
    WM_SYSCOMMAND = 0x0112
    WM_ENTERSIZEMOVE = 0x0231
    WM_EXITSIZEMOVE = 0x0232
    SWP_NOMOVE = 0x0002
    SWP_NOZORDER = 0x0004

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.PostMessageW.restype = ctypes.c_int
    user32.SetWindowPos.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    user32.SetWindowPos.restype = ctypes.c_int
    user32.SetProcessDPIAware()

    comctl32 = desktop_main._get_comctl32()
    assert comctl32 is not None
    observed_msgs: list[tuple[int, int]] = []
    probe_subclass_id = 0x7A001001

    def _probe_wnd_proc(hwnd_ptr, msg_id, wparam, lparam, _sub_id, _ref_data):
        try:
            mid = int(msg_id)
            wp = int(wparam)
            if mid in (desktop_main.WM_NCLBUTTONDOWN, WM_SYSCOMMAND, WM_ENTERSIZEMOVE, WM_EXITSIZEMOVE):
                observed_msgs.append((mid, wp))
                if mid == WM_ENTERSIZEMOVE:
                    user32.PostMessageW(int(hwnd_ptr), WM_CANCELMODE, 0, 0)
        except BaseException:
            pass
        return int(comctl32.DefSubclassProc(hwnd_ptr, msg_id, wparam, lparam))

    probe_cb = desktop_main._SUBCLASSPROC(_probe_wnd_proc)
    probe_hwnd = 0

    form = WinForms.Form()
    form.StartPosition = WinForms.FormStartPosition.Manual
    form.FormBorderStyle = getattr(WinForms.FormBorderStyle, "None")
    form.ShowInTaskbar = False
    form.Opacity = 0.0
    hwnd_init = int(form.Handle.ToInt64())
    scale = desktop_main._get_window_dpi_scale(hwnd_init)
    form.Location = Point(80, 60)
    form.Size = Size(int(1200 * scale), int(760 * scale))
    # Leave MinimumSize at default (0, 0) so WM_GETMINMAXINFO hook alone proves 1024x660 clamping
    form.MinimumSize = Size(0, 0)

    class _WinFormsWindowAdapter:
        def __init__(self, native_form) -> None:
            self.native = native_form
            self.min_size = (1024, 660)
            self.events = SimpleNamespace(
                before_show=_SimpleEvent(),
                shown=_SimpleEvent(),
                maximized=_SimpleEvent(),
                restored=_SimpleEvent(),
                closed=_SimpleEvent(),
            )

        def maximize(self) -> None:
            self.native.WindowState = WinForms.FormWindowState.Maximized
            WinForms.Application.DoEvents()

        def restore(self) -> None:
            self.native.WindowState = WinForms.FormWindowState.Normal
            WinForms.Application.DoEvents()

    adapter = _WinFormsWindowAdapter(form)
    bridge = desktop_main.DesktopBridge()
    bridge.attach(adapter)

    try:
        adapter.events.before_show.fire()
        form.Show()
        WinForms.Application.DoEvents()
        probe_hwnd = int(form.Handle.ToInt64())
        assert bool(comctl32.SetWindowSubclass(probe_hwnd, probe_cb, probe_subclass_id, 0)) is True

        assert bridge.is_maximized() is False
        assert bridge.toggle_maximize() is True
        assert bridge.is_maximized() is True
        assert bridge.start_resize("bottom-right") is False
        assert bridge.toggle_maximize() is False
        assert bridge.is_maximized() is False

        # Trigger start_resize from a background thread (like pywebview js_bridge_call)
        observed_msgs.clear()
        bg_result: list[bool] = []
        bg_done = threading.Event()

        def _call_from_bg() -> None:
            bg_result.append(bridge.start_resize("bottom-right"))
            bg_done.set()

        th = threading.Thread(target=_call_from_bg)
        th.start()
        assert bg_done.wait(timeout=2.0) is True
        th.join(timeout=2.0)
        assert bg_result == [True]
        assert observed_msgs == []

        WinForms.Application.DoEvents()
        assert (desktop_main.WM_NCLBUTTONDOWN, desktop_main.HTBOTTOMRIGHT) in observed_msgs
        assert (WM_SYSCOMMAND, 0xF008) in observed_msgs
        assert any(mid == WM_ENTERSIZEMOVE for mid, _ in observed_msgs)
        assert any(mid == WM_EXITSIZEMOVE for mid, _ in observed_msgs)

        # Verify WM_GETMINMAXINFO ptMinTrackSize clamps non-maximized resize to min_size=(1024, 660)
        hwnd = int(form.Handle.ToInt64())
        scr = WinForms.Screen.FromControl(form)
        expected_calc = desktop_main.compute_workarea_minmax(
            (scr.Bounds.Left, scr.Bounds.Top, scr.Bounds.Right, scr.Bounds.Bottom),
            (scr.WorkingArea.Left, scr.WorkingArea.Top, scr.WorkingArea.Right, scr.WorkingArea.Bottom),
            min_logical_size=adapter.min_size,
            dpi_scale=desktop_main._get_window_dpi_scale(hwnd),
        )
        user32.SetWindowPos(hwnd, None, 0, 0, 400, 300, SWP_NOMOVE | SWP_NOZORDER)
        WinForms.Application.DoEvents()
        assert (form.Width, form.Height) == expected_calc["min_track_size"]
    finally:
        if probe_hwnd > 0:
            comctl32.RemoveWindowSubclass(probe_hwnd, probe_cb, probe_subclass_id)
        hook_ref = bridge._native_hook
        form.Close()
        WinForms.Application.DoEvents()
        adapter.events.closed.fire()
        form.Dispose()
        if hook_ref is not None:
            assert hook_ref.hwnd == 0
            assert hook_ref.Handle == IntPtr.Zero
            assert hook_ref._callback is None
        assert bridge._native_hook is None
        assert len(desktop_main._WORKAREA_SUBCLASS_REGISTRY) == 0


class _FakeStyleUser32:
    def __init__(self, initial_style: int, *, valid_window: bool = True, swp_ok: int = 1) -> None:
        self.style = initial_style
        self.valid_window = valid_window
        self.swp_ok = swp_ok
        self.calls: list[tuple] = []

    def IsWindow(self, hwnd: int) -> int:
        self.calls.append(("IsWindow", hwnd))
        return 1 if self.valid_window else 0

    def GetWindowLongW(self, hwnd: int, index: int) -> int:
        self.calls.append(("GetWindowLongW", hwnd, index))
        return self.style

    def SetWindowLongW(self, hwnd: int, index: int, new_style: int) -> int:
        self.calls.append(("SetWindowLongW", hwnd, index, new_style))
        prev = self.style
        self.style = new_style
        return prev

    def SetWindowPos(
        self,
        hwnd: int,
        insert_after,
        x: int,
        y: int,
        cx: int,
        cy: int,
        flags: int,
    ) -> int:
        self.calls.append(("SetWindowPos", hwnd, insert_after, x, y, cx, cy, flags))
        return self.swp_ok


def test_ensure_frameless_taskbar_styles_idempotent_high_bits_and_invalid_hwnd():
    expected_swp_flags = (
        desktop_main.SWP_NOMOVE
        | desktop_main.SWP_NOSIZE
        | desktop_main.SWP_NOZORDER
        | desktop_main.SWP_NOACTIVATE
        | desktop_main.SWP_FRAMECHANGED
    )

    # High-bit signed 32-bit style (WS_POPUP | WS_VISIBLE | WS_CLIPSIBLINGS | WS_CLIPCHILDREN = 0x96000000)
    high_bit_signed = ctypes.c_int32(0x96000000).value
    assert high_bit_signed < 0
    u32 = _FakeStyleUser32(high_bit_signed)

    assert desktop_main.ensure_frameless_taskbar_styles(0x1234, user32=u32) is True
    assert (u32.style & 0xFFFFFFFF) == 0x960A0000
    # Preserves WS_POPUP (bit 31) and WS_VISIBLE (bit 28) while remaining signed 32-bit LONG safe
    assert (u32.style & 0xFFFFFFFF) & 0x80000000 == 0x80000000
    assert (u32.style & 0xFFFFFFFF) & 0x10000000 == 0x10000000
    assert -(2**31) <= u32.style <= (2**31 - 1)
    assert any(c[0] == "SetWindowLongW" and c[2] == desktop_main.GWL_STYLE for c in u32.calls)
    assert any(c[0] == "SetWindowPos" and c[-1] == expected_swp_flags for c in u32.calls)

    # Second call is strictly idempotent: no SetWindowLongW or SetWindowPos
    u32.calls.clear()
    assert desktop_main.ensure_frameless_taskbar_styles(0x1234, user32=u32) is True
    assert not any(c[0] in ("SetWindowLongW", "SetWindowPos") for c in u32.calls)

    # Partial style (only WS_SYSMENU set) adds missing WS_MINIMIZEBOX without losing other bits
    u32_partial = _FakeStyleUser32(0x16090000)
    assert desktop_main.ensure_frameless_taskbar_styles(0x5555, user32=u32_partial) is True
    assert (u32_partial.style & 0xFFFFFFFF) == 0x160B0000

    # Invalid hwnd values are rejected before touching Win32 APIs
    for bad_hwnd in (0, -1, -42, None, "0x1234", True, False):
        u32_bad = _FakeStyleUser32(0x16010000)
        assert desktop_main.ensure_frameless_taskbar_styles(bad_hwnd, user32=u32_bad) is False
        assert u32_bad.calls == []

    # Non-existent window handle rejected via IsWindow
    u32_dead = _FakeStyleUser32(0x16010000, valid_window=False)
    assert desktop_main.ensure_frameless_taskbar_styles(0xDEAD, user32=u32_dead) is False
    assert u32_dead.calls == [("IsWindow", 0xDEAD)]


def test_desktop_bridge_minimize_window_ensures_hook_before_minimize(monkeypatch):
    win = _FakeWindow(native=None)
    bridge = desktop_main.DesktopBridge()
    bridge.attach(win)

    order: list[str] = []
    monkeypatch.setattr(
        bridge,
        "_ensure_native_workarea_hook",
        lambda: (order.append("ensure_hook") or True),
    )
    orig_min = win.minimize

    def _tracked_min() -> None:
        order.append("minimize")
        orig_min()

    win.minimize = _tracked_min  # type: ignore[method-assign]
    bridge.minimize_window()
    assert order == ["ensure_hook", "minimize"]
    assert win.calls == ["minimize"]


def test_win32_workarea_subclass_hook_forwards_queryopen_and_cleans_up_on_ncdestroy(monkeypatch):
    class _FakeComctl32:
        def __init__(self) -> None:
            self.set_calls: list[tuple] = []
            self.remove_calls: list[tuple] = []
            self.def_returns: dict[int, int] = {desktop_main.WM_QUERYOPEN: 1}

        def SetWindowSubclass(self, hwnd, cb, sub_id, ref_data) -> int:
            self.set_calls.append((hwnd, cb, sub_id, ref_data))
            return 1

        def RemoveWindowSubclass(self, hwnd, cb, sub_id) -> int:
            self.remove_calls.append((hwnd, cb, sub_id))
            return 1

        def DefSubclassProc(self, hwnd, msg, wparam, lparam) -> int:
            return self.def_returns.get(int(msg), 0)

    class _FakeForm:
        def __init__(self, handle: int) -> None:
            self.Handle = handle
            self.IsDisposed = False
            self.IsHandleCreated = True
            self.is_fullscreen = False
            self.HandleCreated = _SimpleEvent()
            self.HandleDestroyed = _SimpleEvent()

        def __isub_noop(self):
            pass

    fake_comctl = _FakeComctl32()
    fake_u32 = _FakeStyleUser32(ctypes.c_int32(0x96000000).value)
    form = _FakeForm(0xABCD)
    hook = desktop_main._Win32WorkAreaSubclassHook(
        form,
        (1024, 660),
        comctl32=fake_comctl,
        user32=fake_u32,
    )
    if desktop_main._SUBCLASSPROC is None:
        monkeypatch.setattr(desktop_main, "_SUBCLASSPROC", lambda fn: fn)

    try:
        hook.attach()
        assert hook.hwnd == 0xABCD
        assert (0xABCD, hook._subclass_id) in desktop_main._WORKAREA_SUBCLASS_REGISTRY
        assert (fake_u32.style & 0xFFFFFFFF) == 0x960A0000

        # WM_QUERYOPEN must return DefSubclassProc's exact LRESULT (1), never 0
        assert hook._wnd_proc(0xABCD, desktop_main.WM_QUERYOPEN, 0, 0, hook._subclass_id, 0) == 1

        # Exceptions inside apply_workarea_to_minmaxinfo must never cross the C ABI callback boundary
        monkeypatch.setattr(
            desktop_main,
            "apply_workarea_to_minmaxinfo",
            lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("boom")),
        )
        fake_comctl.def_returns[desktop_main.WM_GETMINMAXINFO] = 7
        assert hook._wnd_proc(0xABCD, desktop_main.WM_GETMINMAXINFO, 0, 12345, hook._subclass_id, 0) == 7

        # WM_NCDESTROY removes subclass and clears active registry entry safely
        assert hook._wnd_proc(0xABCD, desktop_main.WM_NCDESTROY, 0, 0, hook._subclass_id, 0) == 0
        assert hook.hwnd == 0
        assert (0xABCD, hook._subclass_id) not in desktop_main._WORKAREA_SUBCLASS_REGISTRY
        assert len(fake_comctl.remove_calls) == 1
    finally:
        hook.detach()
        assert hook._callback is None
        assert hook._retired_callbacks == []
        assert (0xABCD, hook._subclass_id) not in desktop_main._WORKAREA_SUBCLASS_REGISTRY


def test_win32_workarea_subclass_hook_off_thread_detach_defers_to_owner_thread(monkeypatch):
    class _TrackedComctl32:
        def __init__(self) -> None:
            self.remove_calls: list[tuple[int, int, int]] = []

        def SetWindowSubclass(self, hwnd, cb, sub_id, ref_data) -> int:
            return 1

        def RemoveWindowSubclass(self, hwnd, cb, sub_id) -> int:
            self.remove_calls.append((hwnd, sub_id, threading.get_ident()))
            return 1

        def DefSubclassProc(self, hwnd, msg, wparam, lparam) -> int:
            return 0

    class _FakeForm:
        def __init__(self, handle: int) -> None:
            self.Handle = handle
            self.IsDisposed = False
            self.IsHandleCreated = True
            self.is_fullscreen = False
            self.HandleCreated = _SimpleEvent()
            self.HandleDestroyed = _SimpleEvent()

    if desktop_main._SUBCLASSPROC is None:
        monkeypatch.setattr(desktop_main, "_SUBCLASSPROC", lambda fn: fn)

    owner_tid = threading.get_ident()

    # Case 1: Live window (IsWindow == 1) when background thread calls detach()
    comctl_live = _TrackedComctl32()
    u32_live = _FakeStyleUser32(0x16010000, valid_window=True)
    hook_live = desktop_main._Win32WorkAreaSubclassHook(
        _FakeForm(0xBEEF),
        (1024, 660),
        comctl32=comctl_live,
        user32=u32_live,
    )
    try:
        hook_live.attach()
        sub_id = hook_live._subclass_id
        assert hook_live._owner_thread_id == owner_tid
        assert (0xBEEF, sub_id) in desktop_main._WORKAREA_SUBCLASS_REGISTRY

        bg = threading.Thread(target=hook_live.detach)
        bg.start()
        bg.join(timeout=2.0)
        assert not bg.is_alive()

        # Off-thread detach must NOT call RemoveWindowSubclass, prune live registry, or release _callback
        assert comctl_live.remove_calls == []
        assert hook_live._callback is not None
        assert hook_live._form is None
        assert (0xBEEF, sub_id) in desktop_main._WORKAREA_SUBCLASS_REGISTRY

        # Owner-thread WM_NCDESTROY safely removes subclass and clears registry on UI thread
        assert hook_live._wnd_proc(0xBEEF, desktop_main.WM_NCDESTROY, 0, 0, sub_id, 0) == 0
        assert comctl_live.remove_calls == [(0xBEEF, sub_id, owner_tid)]
        assert hook_live.hwnd == 0
        assert (0xBEEF, sub_id) not in desktop_main._WORKAREA_SUBCLASS_REGISTRY
    finally:
        hook_live.detach()
        assert hook_live._callback is None
        assert hook_live._retired_callbacks == []
        assert hook_live._owner_thread_id is None
        assert (0xBEEF, hook_live._subclass_id) not in desktop_main._WORKAREA_SUBCLASS_REGISTRY

    # Case 2: Destroyed window (IsWindow == 0) when background thread calls detach()
    comctl_dead = _TrackedComctl32()
    u32_dead = _FakeStyleUser32(0x16010000, valid_window=True)
    hook_dead = desktop_main._Win32WorkAreaSubclassHook(
        _FakeForm(0xCAFE),
        (1024, 660),
        comctl32=comctl_dead,
        user32=u32_dead,
    )
    try:
        hook_dead.attach()
        sub_id2 = hook_dead._subclass_id
        assert (0xCAFE, sub_id2) in desktop_main._WORKAREA_SUBCLASS_REGISTRY
        u32_dead.valid_window = False

        bg2 = threading.Thread(target=hook_dead.detach)
        bg2.start()
        bg2.join(timeout=2.0)
        assert not bg2.is_alive()

        # Still never calls RemoveWindowSubclass off-thread, prunes dead key, keeps callback retained
        assert comctl_dead.remove_calls == []
        assert (0xCAFE, sub_id2) not in desktop_main._WORKAREA_SUBCLASS_REGISTRY
        assert hook_dead.hwnd == 0
        assert hook_dead._callback is not None
        assert len(hook_dead._retired_callbacks) >= 1
    finally:
        hook_dead.detach()
        assert hook_dead._callback is None
        assert hook_dead._retired_callbacks == []
        assert hook_dead._owner_thread_id is None


@pytest.mark.skipif(os.name != "nt", reason="Windows-only WinForms minimize/restore integration test")
def test_winforms_frameless_minimize_and_taskbar_restore_all_paths():
    import time
    import clr

    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    import System.Windows.Forms as WinForms
    from System import IntPtr
    from System.Drawing import Point, Size
    from System.Reflection import BindingFlags

    SW_RESTORE = 9
    WM_SYSCOMMAND = 0x0112
    SC_RESTORE = 0xF120

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.IsIconic.argtypes = [ctypes.c_void_p]
    user32.IsIconic.restype = ctypes.c_int
    user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.ShowWindow.restype = ctypes.c_int
    user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.SwitchToThisWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.SwitchToThisWindow.restype = None
    user32.SetProcessDPIAware()

    def _pump_until(predicate, timeout: float = 1.5) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            WinForms.Application.DoEvents()
            if predicate():
                return True
            time.sleep(0.015)
        WinForms.Application.DoEvents()
        return bool(predicate())

    form = WinForms.Form()
    form.StartPosition = WinForms.FormStartPosition.Manual
    hwnd_init = int(form.Handle.ToInt64())
    scale = desktop_main._get_window_dpi_scale(hwnd_init)
    form.Location = Point(140, 100)
    form.Size = Size(int(1000 * scale), int(640 * scale))
    form.MinimumSize = Size(int(640 * scale), int(480 * scale))
    form.FormBorderStyle = getattr(WinForms.FormBorderStyle, "None")
    form.ShowInTaskbar = False
    form.Opacity = 0.0

    class _WinFormsWindowAdapter:
        def __init__(self, native_form) -> None:
            self.native = native_form
            self.min_size = (640, 480)
            self.events = SimpleNamespace(
                before_show=_SimpleEvent(),
                shown=_SimpleEvent(),
                maximized=_SimpleEvent(),
                restored=_SimpleEvent(),
                closed=_SimpleEvent(),
            )

        def minimize(self) -> None:
            self.native.WindowState = WinForms.FormWindowState.Minimized
            WinForms.Application.DoEvents()

        def maximize(self) -> None:
            self.native.WindowState = WinForms.FormWindowState.Maximized
            WinForms.Application.DoEvents()

        def restore(self) -> None:
            self.native.WindowState = WinForms.FormWindowState.Normal
            WinForms.Application.DoEvents()

    form.Show()
    WinForms.Application.DoEvents()
    client_size_before = (form.ClientSize.Width, form.ClientSize.Height)
    bounds_before = (form.Bounds.X, form.Bounds.Y, form.Bounds.Width, form.Bounds.Height)

    adapter = _WinFormsWindowAdapter(form)
    bridge = desktop_main.DesktopBridge()
    bridge.attach(adapter)

    try:
        adapter.events.before_show.fire()
        adapter.events.shown.fire()
        WinForms.Application.DoEvents()

        assert bridge._native_hook is not None
        hwnd = int(form.Handle.ToInt64())
        assert bridge._native_hook.hwnd == hwnd
        assert bridge._native_hook.Handle == form.Handle
        assert (hwnd, bridge._native_hook._subclass_id) in desktop_main._WORKAREA_SUBCLASS_REGISTRY

        # 1. Taskbar styles attached without altering ClientSize or introducing any frame/border drift
        style_u32 = int(user32.GetWindowLongW(hwnd, desktop_main.GWL_STYLE)) & 0xFFFFFFFF
        assert (style_u32 & desktop_main.FRAMELESS_TASKBAR_STYLES) == desktop_main.FRAMELESS_TASKBAR_STYLES
        assert (form.ClientSize.Width, form.ClientSize.Height) == client_size_before
        assert (form.Bounds.Width, form.Bounds.Height) == client_size_before
        assert (form.Bounds.X, form.Bounds.Y, form.Bounds.Width, form.Bounds.Height) == bounds_before

        scr = WinForms.Screen.FromControl(form)
        expected_work = (
            scr.WorkingArea.X,
            scr.WorkingArea.Y,
            scr.WorkingArea.Width,
            scr.WorkingArea.Height,
        )
        screen_bounds = (scr.Bounds.X, scr.Bounds.Y, scr.Bounds.Width, scr.Bounds.Height)
        autohide_edges = (
            desktop_main._detect_autohide_taskbar_edges(
                (scr.Bounds.Left, scr.Bounds.Top, scr.Bounds.Right, scr.Bounds.Bottom),
                bool(scr.Primary),
            )
            if expected_work == screen_bounds
            else ()
        )
        expected_calc = desktop_main.compute_workarea_minmax(
            (scr.Bounds.Left, scr.Bounds.Top, scr.Bounds.Right, scr.Bounds.Bottom),
            (scr.WorkingArea.Left, scr.WorkingArea.Top, scr.WorkingArea.Right, scr.WorkingArea.Bottom),
            autohide_edges=autohide_edges,
            min_logical_size=adapter.min_size,
        )
        expected_max_rect = (
            scr.Bounds.Left + expected_calc["max_position"][0],
            scr.Bounds.Top + expected_calc["max_position"][1],
            expected_calc["max_size"][0],
            expected_calc["max_size"][1],
        )

        restore_paths = (
            ("SW_RESTORE", lambda h: user32.ShowWindow(h, SW_RESTORE)),
            ("SC_RESTORE", lambda h: user32.SendMessageW(h, WM_SYSCOMMAND, SC_RESTORE, 0)),
            ("SwitchToThisWindow", lambda h: user32.SwitchToThisWindow(h, 1)),
        )

        # 2. Normal -> Minimize -> Restore via SW_RESTORE, SC_RESTORE, SwitchToThisWindow
        for path_name, trigger_restore in restore_paths:
            bridge.minimize_window()
            assert _pump_until(lambda: bool(user32.IsIconic(hwnd))), f"{path_name}: failed to minimize"
            assert str(form.WindowState).lower() == "minimized"
            assert user32.SendMessageW(hwnd, desktop_main.WM_QUERYOPEN, 0, 0) == 1

            trigger_restore(hwnd)
            assert _pump_until(
                lambda: not bool(user32.IsIconic(hwnd)) and str(form.WindowState).lower() == "normal"
            ), f"{path_name}: failed to restore from Normal"
            assert bool(user32.IsIconic(hwnd)) is False
            assert str(form.WindowState).lower() == "normal"
            assert form.Bounds.X > -10000 and form.Bounds.Y > -10000
            assert (form.Bounds.X, form.Bounds.Y, form.Bounds.Width, form.Bounds.Height) == bounds_before

        # 3. Maximized (fitting rcWork) -> Minimize -> Restore via SW_RESTORE, SC_RESTORE, SwitchToThisWindow
        assert bridge.toggle_maximize() is True
        assert _pump_until(
            lambda: str(form.WindowState).lower() == "maximized"
            and (form.Bounds.X, form.Bounds.Y, form.Bounds.Width, form.Bounds.Height) == expected_max_rect
        )

        for path_name, trigger_restore in restore_paths:
            bridge.minimize_window()
            assert _pump_until(lambda: bool(user32.IsIconic(hwnd))), f"{path_name}: failed to minimize maximized"
            assert user32.SendMessageW(hwnd, desktop_main.WM_QUERYOPEN, 0, 0) == 1

            trigger_restore(hwnd)
            assert _pump_until(
                lambda: not bool(user32.IsIconic(hwnd)) and str(form.WindowState).lower() == "maximized"
            ), f"{path_name}: failed to restore Maximized"
            assert bool(user32.IsIconic(hwnd)) is False
            assert str(form.WindowState).lower() == "maximized"
            assert form.Bounds.X > -10000 and form.Bounds.Y > -10000
            assert (form.Bounds.X, form.Bounds.Y, form.Bounds.Width, form.Bounds.Height) == expected_max_rect

        # 4. Handle recreation (HandleDestroyed -> HandleCreated) rebinds subclass & taskbar styles cleanly
        old_hwnd = hwnd
        sub_id = bridge._native_hook._subclass_id
        recreate_method = form.GetType().GetMethod(
            "RecreateHandle",
            BindingFlags.Instance | BindingFlags.NonPublic,
        )
        assert recreate_method is not None
        recreate_method.Invoke(form, None)
        WinForms.Application.DoEvents()

        new_hwnd = int(form.Handle.ToInt64())
        assert new_hwnd > 0 and new_hwnd != old_hwnd
        assert bridge._native_hook.hwnd == new_hwnd
        assert (old_hwnd, sub_id) not in desktop_main._WORKAREA_SUBCLASS_REGISTRY
        assert (new_hwnd, sub_id) in desktop_main._WORKAREA_SUBCLASS_REGISTRY
        new_style_u32 = int(user32.GetWindowLongW(new_hwnd, desktop_main.GWL_STYLE)) & 0xFFFFFFFF
        assert (new_style_u32 & desktop_main.FRAMELESS_TASKBAR_STYLES) == desktop_main.FRAMELESS_TASKBAR_STYLES
        assert user32.SendMessageW(new_hwnd, desktop_main.WM_QUERYOPEN, 0, 0) == 1
    finally:
        hook_ref = bridge._native_hook
        form.Close()
        WinForms.Application.DoEvents()
        adapter.events.closed.fire()
        form.Dispose()
        if hook_ref is not None:
            assert hook_ref.hwnd == 0
            assert hook_ref.Handle == IntPtr.Zero
            assert hook_ref._callback is None
            assert hook_ref._retired_callbacks == []
        assert bridge._native_hook is None
        assert len(desktop_main._WORKAREA_SUBCLASS_REGISTRY) == 0
