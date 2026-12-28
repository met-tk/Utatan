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

    msg_ref_type = clr.GetClrType(WinForms.Message).MakeByRefType()
    observed_msgs: list[tuple[int, int]] = []

    class _ResizeProbeNativeWindow(WinForms.NativeWindow):
        __namespace__ = "Utatan.Desktop.Tests.ResizeProbe"

        @clr.clrmethod(None, [msg_ref_type])
        def WndProc(self, m):
            msg_id = int(m.Msg)
            wparam = int(m.WParam.ToInt64())
            if msg_id in (desktop_main.WM_NCLBUTTONDOWN, WM_SYSCOMMAND, WM_ENTERSIZEMOVE, WM_EXITSIZEMOVE):
                observed_msgs.append((msg_id, wparam))
                if msg_id == WM_ENTERSIZEMOVE:
                    user32.PostMessageW(int(m.HWnd.ToInt64()), WM_CANCELMODE, 0, 0)
            return self.DefWndProc(m)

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
    probe_nw = _ResizeProbeNativeWindow()

    try:
        adapter.events.before_show.fire()
        form.Show()
        WinForms.Application.DoEvents()
        probe_nw.AssignHandle(form.Handle)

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
        if probe_nw.Handle != IntPtr.Zero:
            probe_nw.ReleaseHandle()
        hook_ref = bridge._native_hook
        form.Close()
        WinForms.Application.DoEvents()
        adapter.events.closed.fire()
        form.Dispose()
        if hook_ref is not None:
            assert hook_ref.Handle == IntPtr.Zero
        assert bridge._native_hook is None
