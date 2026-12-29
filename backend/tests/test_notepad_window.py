"""Tests for independent native OS floating Notepad window lifecycle, clamping, and WinForms bridge."""

from __future__ import annotations

import importlib.util
import math
import os
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DESKTOP_MAIN_PATH = REPO_ROOT / "desktop" / "main.py"


def _load_desktop_main():
    spec = importlib.util.spec_from_file_location("utatan_desktop_main_np", DESKTOP_MAIN_PATH)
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

    def fire(self, *args):
        results = []
        for fn in list(self._handlers):
            results.append(fn(*args))
        return results


class _FakeNativeForm:
    def __init__(self, left=100, top=100, width=340, height=420, scale=1.0) -> None:
        self.Left = left
        self.Top = top
        self.Width = width
        self.Height = height
        self._scale = scale
        self.TopMost = True
        self.Opacity = 1.0
        self.MinimumSize = (240, 180)
        self.WindowState = "Normal"
        self.IsDisposed = False
        self.InvokeRequired = False
        self.IsHandleCreated = True
        self.Handle = SimpleNamespace(ToInt64=lambda: 0x123456)
        self.actions: list[str] = []

    def Show(self) -> None:
        self.actions.append("Show")

    def Activate(self) -> None:
        self.actions.append("Activate")

    def Hide(self) -> None:
        self.actions.append("Hide")

    def Close(self) -> None:
        self.actions.append("Close")
        self.IsDisposed = True

    def BeginInvoke(self, action) -> None:
        self.actions.append("BeginInvoke")
        action()


class _FakeWindow:
    def __init__(self, native=None, min_size=(1024, 660)) -> None:
        self.native = native
        self.min_size = min_size
        self.events = SimpleNamespace(
            before_show=_SimpleEvent(),
            shown=_SimpleEvent(),
            maximized=_SimpleEvent(),
            restored=_SimpleEvent(),
            closing=_SimpleEvent(),
            closed=_SimpleEvent(),
            moved=_SimpleEvent(),
            resized=_SimpleEvent(),
        )
        self.calls: list[str] = []
        self.js_scripts: list[str] = []

    def destroy(self) -> None:
        self.calls.append("destroy")

    def hide(self) -> None:
        self.calls.append("hide")

    def show(self) -> None:
        self.calls.append("show")

    def evaluate_js(self, script: str) -> None:
        self.js_scripts.append(script)


def test_clamp_notepad_bounds_default_multimonitor_and_disconnected_screen():
    primary = (0, 0, 1920, 1040)
    left_mon = (-1920, 0, 0, 1040)

    # Default placement near main window anchor
    b1 = desktop_main.clamp_notepad_bounds(
        None, None, None, None, [primary], anchor_rect=(100, 80, 1440, 880)
    )
    assert b1["width"] == desktop_main.NOTEPAD_DEFAULT_WIDTH
    assert b1["height"] == desktop_main.NOTEPAD_DEFAULT_HEIGHT
    assert b1["visible_height"] == desktop_main.NOTEPAD_DEFAULT_HEIGHT
    assert 0 <= b1["x"] <= 1920 - b1["width"]
    assert 0 <= b1["y"] <= 1040 - b1["height"]

    # Saved coordinates on a connected left secondary monitor remain preserved
    b2 = desktop_main.clamp_notepad_bounds(-800, 140, 360, 440, [primary, left_mon])
    assert (b2["x"], b2["y"], b2["width"], b2["height"]) == (-800, 140, 360, 440)

    # Saved coordinates on a disconnected monitor clamp cleanly back to primary screen
    b3 = desktop_main.clamp_notepad_bounds(3200, 200, 360, 440, [primary])
    assert 12 <= b3["x"] <= 1920 - 360 - 12
    assert b3["y"] == 200

    # Collapsed mode computes exact header visible height while preserving expanded height
    b4 = desktop_main.clamp_notepad_bounds(200, 180, 320, 460, [primary], collapsed=True)
    assert b4["height"] == 460
    assert b4["visible_height"] == desktop_main.NOTEPAD_COLLAPSED_HEIGHT


def test_notepad_window_bridge_controls_and_validation(monkeypatch):
    closed_calls: list[bool] = []
    handler_id = desktop_main._register_notepad_close_handler(
        lambda: (closed_calls.append(True) or True)
    )
    bridge = desktop_main.NotepadWindowBridge(close_handler_id=handler_id)
    native = _FakeNativeForm(left=300, top=225, width=510, height=630, scale=1.5)
    win = _FakeWindow(native=native, min_size=(240, 180))
    bridge.attach(
        win,
        initial_bounds={"x": 200, "y": 150, "width": 340, "height": 420, "visible_height": 420},
        on_top=True,
        collapsed=False,
        expanded_height=420,
    )
    # One-time attach & hidden from pywebview JS injection
    assert getattr(desktop_main.NotepadWindowBridge.attach, "_serializable", True) is False
    with pytest.raises(RuntimeError):
        bridge.attach(win)

    assert bridge.get_session_token() == desktop_main.SESSION_TOKEN

    # Opacity clamping & NaN/Inf/bool rejection
    assert bridge.set_opacity(0.1) is True
    assert math.isclose(native.Opacity, desktop_main.NOTEPAD_MIN_OPACITY)
    assert bridge.set_opacity(1.8) is True
    assert math.isclose(native.Opacity, desktop_main.NOTEPAD_MAX_OPACITY)
    assert bridge.set_opacity(0.65) is True
    assert math.isclose(native.Opacity, 0.65)
    assert bridge.set_opacity(float("nan")) is False
    assert bridge.set_opacity(float("inf")) is False
    assert bridge.set_opacity(True) is False  # type: ignore[arg-type]

    # Always-on-top toggle
    assert bridge.set_on_top(False) is True
    assert native.TopMost is False
    assert bridge.set_on_top(True) is True
    assert native.TopMost is True

    # Resize edges work when expanded; vertical resize blocked when collapsed
    resized_calls: list[tuple[int, str]] = []
    monkeypatch.setattr(
        desktop_main,
        "start_native_window_resize",
        lambda hwnd, edge: resized_calls.append((hwnd, edge)) or True,
    )
    monkeypatch.setattr(desktop_main, "_make_winforms_action", lambda fn: fn)

    assert bridge.start_resize("bottom-right") is True
    assert resized_calls[-1][1] == "bottom-right"
    assert bridge.start_resize("invalid") is False

    # Collapse shrinks OS height to 40 * scale and blocks vertical edges
    assert bridge.set_collapsed(True) is True
    assert native.Height == int(round(desktop_main.NOTEPAD_COLLAPSED_HEIGHT * 1.5))
    assert bridge.start_resize("bottom") is False
    assert bridge.start_resize("bottom-right") is False
    assert bridge.start_resize("right") is True
    assert resized_calls[-1][1] == "right"

    # Expand restores previous expanded_height (420 * 1.5 = 630)
    assert bridge.set_collapsed(False) is True
    assert native.Height == 630

    # Logical DPI-scaled get_bounds
    bounds = bridge.get_bounds()
    assert bounds["x"] == 200
    assert bounds["y"] == 150
    assert bounds["width"] == 340
    assert bounds["height"] == 420
    assert bounds["on_top"] is True
    assert bounds["collapsed"] is False

    # Close delegates to hide callback via decoupled token registry
    assert bridge.close_window() is True
    assert closed_calls == [True]
    desktop_main._unregister_notepad_close_handler(handler_id)
    assert bridge.close_window() is False


def test_desktop_bridge_standalone_notepad_lifecycle_and_shutdown():
    created_kwargs: list[dict] = []
    created_windows: list[_FakeWindow] = []

    def fake_factory(**kwargs):
        created_kwargs.append(kwargs)
        native = _FakeNativeForm(
            left=kwargs["x"],
            top=kwargs["y"],
            width=kwargs["width"],
            height=kwargs["height"],
        )
        w = _FakeWindow(native=native, min_size=kwargs["min_size"])
        created_windows.append(w)
        return w

    main_native = _FakeNativeForm(left=40, top=40, width=1440, height=880)
    main_win = _FakeWindow(native=main_native)
    bridge = desktop_main.DesktopBridge(window_factory=fake_factory)
    assert getattr(desktop_main.DesktopBridge.attach, "_serializable", True) is False
    with pytest.raises(ValueError):
        bridge.attach(main_win, base_url="https://attacker.example")
    bridge.attach(main_win, base_url="http://127.0.0.1:54321")
    with pytest.raises(RuntimeError):
        bridge.attach(main_win, base_url="http://127.0.0.1:54321")

    assert bridge.is_notepad_open() is False

    # First toggle opens a true independent frameless window
    assert bridge.toggle_notepad_window({"onTop": True, "backgroundColor": "#111216"}) is True
    assert bridge.is_notepad_open() is True
    assert len(created_windows) == 1
    kw = created_kwargs[0]
    assert kw["url"] == "http://127.0.0.1:54321/?window=notepad"
    assert kw["frameless"] is True
    assert kw["easy_drag"] is False
    assert kw["resizable"] is True
    assert kw["on_top"] is True
    assert kw["background_color"] == "#111216"
    # Isolated NotepadWindowBridge must NOT expose file dialogs, main maximize, or any DesktopBridge reference
    np_api = kw["js_api"]
    assert isinstance(np_api, desktop_main.NotepadWindowBridge)
    assert not hasattr(np_api, "pick_open_file")
    assert not hasattr(np_api, "toggle_maximize")
    for attr_val in vars(np_api).values():
        assert not isinstance(attr_val, desktop_main.DesktopBridge)
        assert getattr(attr_val, "__self__", None) is not bridge
    handler_token = np_api._close_handler_id
    assert handler_token in desktop_main._NOTEPAD_CLOSE_HANDLERS

    # External Alt+F4 closing event cancels disposal and hides window instead
    np_win = created_windows[0]
    results = np_win.events.closing.fire()
    assert results == [False]
    assert bridge.is_notepad_open() is False
    assert "Hide" in np_win.native.actions
    assert np_win.native.IsDisposed is False

    # Re-opening reuses existing hidden window without creating a duplicate
    np_win.native.WindowState = "Minimized"
    assert bridge.toggle_notepad_window() is True
    assert len(created_windows) == 1
    assert bridge.is_notepad_open() is True
    assert np_win.native.WindowState == "Normal"
    assert "Show" in np_win.native.actions
    assert "Activate" in np_win.native.actions

    # Toggle again hides cleanly
    assert bridge.toggle_notepad_window() is False
    assert bridge.is_notepad_open() is False

    # Closing the main Utatan window destroys the standalone Notepad window and unregisters its token
    bridge.close_window()
    assert handler_token not in desktop_main._NOTEPAD_CLOSE_HANDLERS
    assert "Close" in np_win.native.actions
    assert np_win.native.IsDisposed is True
    assert "destroy" in main_win.calls
    # Once shutting down, open_notepad_window refuses to spawn new windows
    assert bridge.open_notepad_window() is False


@pytest.mark.skipif(os.name != "nt", reason="Windows-only WinForms standalone window integration test")
def test_winforms_standalone_notepad_real_opacity_topmost_and_collapse():
    """Verify real WinForms Form TopMost, Opacity, and collapsed height transitions on an STA thread."""
    import clr

    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    import System.Windows.Forms as WinForms
    from System.Drawing import Point, Size
    from System.Threading import ApartmentState, Thread, ThreadStart

    outcome: dict[str, object] = {}
    done = threading.Event()

    def sta_worker() -> None:
        form = None
        try:
            form = WinForms.Form()
            form.FormBorderStyle = getattr(WinForms.FormBorderStyle, "None")
            form.StartPosition = WinForms.FormStartPosition.Manual
            form.ShowInTaskbar = False
            form.Location = Point(140, 140)
            form.Size = Size(340, 400)
            form.MinimumSize = Size(240, 180)
            form.TopMost = True
            form.Show()
            WinForms.Application.DoEvents()

            win = _FakeWindow(native=form, min_size=(240, 180))
            bridge = desktop_main.NotepadWindowBridge()
            bridge.attach(
                win,
                initial_bounds={"x": 140, "y": 140, "width": 340, "height": 400, "visible_height": 400},
                on_top=True,
                collapsed=False,
                expanded_height=400,
            )

            assert bridge.set_opacity(0.62) is True
            WinForms.Application.DoEvents()
            outcome["opacity_translucent"] = round(float(form.Opacity), 2)

            assert bridge.set_on_top(False) is True
            WinForms.Application.DoEvents()
            outcome["topmost_off"] = bool(form.TopMost)

            assert bridge.set_collapsed(True) is True
            WinForms.Application.DoEvents()
            outcome["collapsed_height"] = int(form.Height)

            assert bridge.set_collapsed(False, 360) is True
            WinForms.Application.DoEvents()
            outcome["expanded_height"] = int(form.Height)

            outcome["bounds"] = bridge.get_bounds()
        except BaseException as exc:
            outcome["error"] = exc
        finally:
            if form is not None:
                try:
                    form.Close()
                    form.Dispose()
                except Exception:
                    pass
            done.set()

    t = Thread(ThreadStart(sta_worker))
    t.SetApartmentState(ApartmentState.STA)
    t.Start()
    assert done.wait(timeout=15.0), "WinForms STA test timed out"

    if "error" in outcome:
        raise outcome["error"]  # type: ignore[misc]

    assert outcome["opacity_translucent"] == pytest.approx(0.62, abs=0.02)
    assert outcome["topmost_off"] is False
    assert outcome["collapsed_height"] == desktop_main.NOTEPAD_COLLAPSED_HEIGHT
    assert outcome["expanded_height"] == 360
    bounds = outcome["bounds"]
    assert isinstance(bounds, dict)
    assert bounds["width"] == 340
    assert bounds["height"] == 360


def test_start_native_window_drag_unit():
    class _FakeDragUser32:
        def __init__(self) -> None:
            self.calls: list[tuple] = []

        def ReleaseCapture(self) -> int:
            self.calls.append(("ReleaseCapture",))
            return 1

        def SendMessageW(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            self.calls.append(("SendMessageW", hwnd, msg, wparam, lparam))
            return 0

    assert desktop_main.HTCAPTION == 2

    u32 = _FakeDragUser32()
    assert desktop_main.start_native_window_drag(0x789A, user32=u32) is True
    assert u32.calls == [
        ("ReleaseCapture",),
        ("SendMessageW", 0x789A, desktop_main.WM_NCLBUTTONDOWN, desktop_main.HTCAPTION, 0),
    ]

    for bad_hwnd in (0, -1, None, "0x1234", True, False):
        u32_bad = _FakeDragUser32()
        assert desktop_main.start_native_window_drag(bad_hwnd, user32=u32_bad) is False
        assert u32_bad.calls == []


def test_notepad_window_bridge_start_drag_validation_and_async_dispatch(monkeypatch):
    # Detached bridge rejects start_drag
    bridge_detached = desktop_main.NotepadWindowBridge()
    assert bridge_detached.start_drag() is False

    # Missing native rejects start_drag
    bridge_no_native = desktop_main.NotepadWindowBridge()
    bridge_no_native.attach(_FakeWindow(native=None))
    assert bridge_no_native.start_drag() is False

    # Deferred BeginInvoke mock mirrors real pywebview JS->WinForms UI thread dispatch
    class _DeferredNativeForm(_FakeNativeForm):
        def __init__(self) -> None:
            super().__init__(left=200, top=150, width=340, height=420, scale=1.0)
            self.InvokeRequired = True
            self.queue: list = []

        def BeginInvoke(self, action) -> None:
            self.actions.append("BeginInvoke")
            self.queue.append(action)

        def pump_one(self) -> None:
            fn = self.queue.pop(0)
            fn()

    drag_calls: list[int] = []

    def _fake_drag(hwnd: int) -> bool:
        drag_calls.append(hwnd)
        # Simulate OS modal drag moving window to new coordinates
        native.Left = 520
        native.Top = 310
        return True

    monkeypatch.setattr(desktop_main, "start_native_window_drag", _fake_drag)
    monkeypatch.setattr(desktop_main, "_make_winforms_action", lambda fn: fn)

    native = _DeferredNativeForm()
    win = _FakeWindow(native=native, min_size=(240, 180))
    bridge = desktop_main.NotepadWindowBridge()
    bridge.attach(
        win,
        initial_bounds={"x": 200, "y": 150, "width": 340, "height": 420, "visible_height": 420},
    )

    # Dispatch from background worker thread (non-blocking)
    res_box: list[bool] = []
    done = threading.Event()

    def _worker() -> None:
        res_box.append(bridge.start_drag())
        done.set()

    th = threading.Thread(target=_worker)
    th.start()
    assert done.wait(timeout=2.0) is True
    th.join(timeout=2.0)

    assert res_box == [True]
    assert drag_calls == []
    assert len(native.queue) == 1

    # Pumping UI thread executes ReleaseCapture + WM_NCLBUTTONDOWN(HTCAPTION) and refreshes bounds
    native.pump_one()
    assert drag_calls == [0x123456]
    assert bridge._bounds["x"] == 520
    assert bridge._bounds["y"] == 310

    # Collapsed notepad window must still allow dragging
    assert bridge.set_collapsed(True) is True
    native.pump_one()
    assert bridge.start_drag() is True
    native.pump_one()
    assert len(drag_calls) == 2

    # Unready / disposed / missing BeginInvoke forms are rejected cleanly
    native.IsHandleCreated = False
    assert bridge.start_drag() is False
    native.IsHandleCreated = True
    native.IsDisposed = True
    assert bridge.start_drag() is False

    no_begin_native = SimpleNamespace(
        Handle=0x9999,
        IsDisposed=False,
        IsHandleCreated=True,
    )
    bridge_no_begin = desktop_main.NotepadWindowBridge()
    bridge_no_begin.attach(_FakeWindow(native=no_begin_native))
    assert bridge_no_begin.start_drag() is False


@pytest.mark.skipif(os.name != "nt", reason="Windows-only WinForms standalone notepad drag test")
def test_winforms_standalone_notepad_start_drag_triggers_native_move():
    """Verify NotepadWindowBridge.start_drag dispatches real WM_NCLBUTTONDOWN(HTCAPTION) -> SC_MOVE."""
    import ctypes
    import clr

    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    import System.Windows.Forms as WinForms
    from System.Drawing import Point, Size
    from System.Threading import ApartmentState, Thread, ThreadStart

    WM_CANCELMODE = 0x001F
    WM_SYSCOMMAND = 0x0112
    WM_ENTERSIZEMOVE = 0x0231
    SC_MOVE_CAPTION = 0xF012

    outcome: dict[str, object] = {}
    done = threading.Event()

    def sta_worker() -> None:
        form = None
        probe_hwnd = 0
        probe_sub_id = 0x7A002001
        comctl32 = desktop_main._get_comctl32()
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_ssize_t]
        user32.PostMessageW.restype = ctypes.c_int
        observed: list[tuple[int, int]] = []

        def _probe_proc(hwnd_ptr, msg_id, wparam, lparam, _sid, _ref):
            try:
                mid = int(msg_id)
                wp = int(wparam)
                if mid in (desktop_main.WM_NCLBUTTONDOWN, WM_SYSCOMMAND, WM_ENTERSIZEMOVE):
                    observed.append((mid, wp))
                    if mid == WM_ENTERSIZEMOVE:
                        user32.PostMessageW(int(hwnd_ptr), WM_CANCELMODE, 0, 0)
            except BaseException:
                pass
            return int(comctl32.DefSubclassProc(hwnd_ptr, msg_id, wparam, lparam))

        probe_cb = desktop_main._SUBCLASSPROC(_probe_proc)
        try:
            form = WinForms.Form()
            form.FormBorderStyle = getattr(WinForms.FormBorderStyle, "None")
            form.StartPosition = WinForms.FormStartPosition.Manual
            form.ShowInTaskbar = False
            form.Opacity = 0.0
            form.Location = Point(160, 140)
            form.Size = Size(340, 400)
            form.MinimumSize = Size(240, 180)
            form.Show()
            WinForms.Application.DoEvents()

            probe_hwnd = int(form.Handle.ToInt64())
            assert bool(comctl32.SetWindowSubclass(probe_hwnd, probe_cb, probe_sub_id, 0)) is True

            win = _FakeWindow(native=form, min_size=(240, 180))
            bridge = desktop_main.NotepadWindowBridge()
            bridge.attach(
                win,
                initial_bounds={"x": 160, "y": 140, "width": 340, "height": 400, "visible_height": 400},
            )

            # Trigger start_drag from a background thread (mirroring pywebview JS bridge)
            bg_res: list[bool] = []
            bg_done = threading.Event()

            def _call_bg() -> None:
                bg_res.append(bridge.start_drag())
                bg_done.set()

            bg = threading.Thread(target=_call_bg)
            bg.start()
            assert bg_done.wait(timeout=2.0) is True
            bg.join(timeout=2.0)

            WinForms.Application.DoEvents()
            outcome["bg_res"] = bg_res
            outcome["observed_expanded"] = list(observed)

            # Collapsed mode also triggers native HTCAPTION drag
            observed.clear()
            assert bridge.set_collapsed(True) is True
            WinForms.Application.DoEvents()
            assert bridge.start_drag() is True
            WinForms.Application.DoEvents()
            outcome["observed_collapsed"] = list(observed)
        except BaseException as exc:
            outcome["error"] = exc
        finally:
            if probe_hwnd > 0 and comctl32 is not None:
                comctl32.RemoveWindowSubclass(probe_hwnd, probe_cb, probe_sub_id)
            if form is not None:
                try:
                    form.Close()
                    form.Dispose()
                except Exception:
                    pass
            done.set()

    t = Thread(ThreadStart(sta_worker))
    t.SetApartmentState(ApartmentState.STA)
    t.Start()
    assert done.wait(timeout=15.0), "WinForms notepad drag STA test timed out"

    if "error" in outcome:
        raise outcome["error"]  # type: ignore[misc]

    assert outcome["bg_res"] == [True]
    obs_exp = outcome["observed_expanded"]
    obs_col = outcome["observed_collapsed"]
    assert isinstance(obs_exp, list) and isinstance(obs_col, list)
    assert (desktop_main.WM_NCLBUTTONDOWN, desktop_main.HTCAPTION) in obs_exp
    assert (WM_SYSCOMMAND, SC_MOVE_CAPTION) in obs_exp
    assert (desktop_main.WM_NCLBUTTONDOWN, desktop_main.HTCAPTION) in obs_col
    assert (WM_SYSCOMMAND, SC_MOVE_CAPTION) in obs_col
