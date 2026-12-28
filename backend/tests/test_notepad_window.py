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
