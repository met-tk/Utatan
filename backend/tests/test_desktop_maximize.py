"""Tests for Windows frameless window maximize work-area clamping and DesktopBridge."""

from __future__ import annotations

import ctypes
import importlib.util
import os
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
