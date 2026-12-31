"""Tests for standalone floating AI chat window lifecycle, clamping, bridge, and --mcp-stdio CLI routing."""

from __future__ import annotations

import importlib.util
import math
import os
import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DESKTOP_MAIN_PATH = REPO_ROOT / "desktop" / "main.py"


def _load_desktop_main():
    spec = importlib.util.spec_from_file_location("utatan_desktop_main_ai", DESKTOP_MAIN_PATH)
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
    def __init__(self, left=100, top=100, width=410, height=620, scale=1.0) -> None:
        self.Left = left
        self.Top = top
        self.Width = width
        self.Height = height
        self._scale = scale
        self.TopMost = True
        self.Opacity = 1.0
        self.MinimumSize = (320, 260)
        self.WindowState = "Normal"
        self.IsDisposed = False
        self.InvokeRequired = False
        self.IsHandleCreated = True
        self.Handle = SimpleNamespace(ToInt64=lambda: 0x2468AC)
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


def _wait_for_js_event(win: _FakeWindow, expected_substring: str, timeout: float = 1.5) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if any(expected_substring in s for s in list(win.js_scripts)):
            return True
        time.sleep(0.01)
    return False


def test_ai_window_constants():
    assert desktop_main.AI_WINDOW_DEFAULT_WIDTH == 410
    assert desktop_main.AI_WINDOW_DEFAULT_HEIGHT == 620
    assert desktop_main.AI_WINDOW_MIN_WIDTH == 320
    assert desktop_main.AI_WINDOW_MIN_HEIGHT == 260
    assert desktop_main.AI_WINDOW_MAX_WIDTH == 960
    assert desktop_main.AI_WINDOW_MAX_HEIGHT == 1100
    assert desktop_main.AI_WINDOW_COLLAPSED_HEIGHT == 44


def test_clamp_ai_window_bounds_right_dock_multimonitor_and_disconnected_screen():
    primary = (0, 0, 1920, 1040)
    left_mon = (-1920, 0, 0, 1040)
    tall_right_mon = (1920, 0, 4480, 1400)

    # Default placement docks neatly to the right of the main window when room allows
    b_outer = desktop_main.clamp_ai_window_bounds(
        None, None, None, None, [primary], anchor_rect=(40, 40, 1440, 880)
    )
    assert b_outer["width"] == 410
    assert b_outer["height"] == 620
    assert b_outer["visible_height"] == 620
    assert b_outer["x"] == 40 + 1440 + 12
    assert b_outer["y"] == 40 + 56
    assert 0 <= b_outer["x"] <= 1920 - b_outer["width"]
    assert 0 <= b_outer["y"] <= 1040 - b_outer["height"]

    # Maximized main window docks inside right edge cleanly within screen margins
    b_max = desktop_main.clamp_ai_window_bounds(
        None, None, None, None, [primary], anchor_rect=(0, 0, 1920, 1040)
    )
    assert 12 <= b_max["x"] <= 1920 - 410 - 12
    assert b_max["x"] >= 1480
    assert 12 <= b_max["y"] <= 1040 - 620 - 12

    # Fallback placement without anchor sits on right side of primary screen
    b_no_anchor = desktop_main.clamp_ai_window_bounds(None, None, None, None, [primary])
    assert b_no_anchor["width"] == 410
    assert b_no_anchor["height"] == 620
    assert 12 <= b_no_anchor["x"] <= 1920 - 410 - 12
    assert 12 <= b_no_anchor["y"] <= 1040 - 620 - 12

    # Saved coordinates on connected left secondary monitor remain preserved
    b_left = desktop_main.clamp_ai_window_bounds(-820, 120, 440, 680, [primary, left_mon])
    assert (b_left["x"], b_left["y"], b_left["width"], b_left["height"]) == (-820, 120, 440, 680)

    # Tall secondary monitor permits up to AI_WINDOW_MAX_HEIGHT (1100)
    b_tall = desktop_main.clamp_ai_window_bounds(
        2100, 100, 1200, 1300, [primary, tall_right_mon]
    )
    assert b_tall["x"] == 2100
    assert b_tall["y"] == 100
    assert b_tall["width"] == desktop_main.AI_WINDOW_MAX_WIDTH
    assert b_tall["height"] == desktop_main.AI_WINDOW_MAX_HEIGHT

    # Disconnected monitor coordinates clamp safely back onto primary work area
    b_off = desktop_main.clamp_ai_window_bounds(3600, 220, 420, 660, [primary])
    assert 12 <= b_off["x"] <= 1920 - 420 - 12
    assert b_off["y"] == 220

    # Undersized dimensions clamp to minimum 320x260; oversized on 1080p caps height to work_h - 24
    b_min = desktop_main.clamp_ai_window_bounds(100, 100, 150, 100, [primary])
    assert (b_min["width"], b_min["height"]) == (320, 260)

    b_cap = desktop_main.clamp_ai_window_bounds(100, 100, 1200, 1500, [primary])
    assert b_cap["width"] == 960
    assert b_cap["height"] == 1040 - 24

    # Collapsed mode reports 44px visible_height while preserving expanded height
    b_col = desktop_main.clamp_ai_window_bounds(
        200, 180, 410, 680, [primary], collapsed=True
    )
    assert b_col["height"] == 680
    assert b_col["visible_height"] == 44


def test_ai_window_bridge_controls_and_validation(monkeypatch):
    closed_calls: list[bool] = []
    handler_id = desktop_main._register_ai_close_handler(
        lambda: (closed_calls.append(True) or True)
    )
    bridge = desktop_main.AiWindowBridge(close_handler_id=handler_id)
    native = _FakeNativeForm(left=300, top=225, width=615, height=930, scale=1.5)
    win = _FakeWindow(native=native, min_size=(320, 260))
    bridge.attach(
        win,
        initial_bounds={"x": 200, "y": 150, "width": 410, "height": 620, "visible_height": 620},
        on_top=True,
        collapsed=False,
        expanded_height=620,
    )

    # One-time attach & hidden from pywebview JS reflection
    assert getattr(desktop_main.AiWindowBridge.attach, "_serializable", True) is False
    with pytest.raises(RuntimeError):
        bridge.attach(win)

    assert bridge.get_session_token() == desktop_main.SESSION_TOKEN

    # Opacity clamping & NaN/Inf/bool rejection
    assert bridge.set_opacity(0.1) is True
    assert math.isclose(native.Opacity, desktop_main.AI_WINDOW_MIN_OPACITY)
    assert bridge.set_opacity(1.9) is True
    assert math.isclose(native.Opacity, desktop_main.AI_WINDOW_MAX_OPACITY)
    assert bridge.set_opacity(0.72) is True
    assert math.isclose(native.Opacity, 0.72)
    assert bridge.set_opacity(float("nan")) is False
    assert bridge.set_opacity(float("inf")) is False
    assert bridge.set_opacity(True) is False  # type: ignore[arg-type]

    # Always-on-top toggle
    assert bridge.set_on_top(False) is True
    assert native.TopMost is False
    assert bridge.set_on_top(True) is True
    assert native.TopMost is True

    # 8-way resize when expanded; vertical/corner edges blocked when collapsed
    resized_calls: list[tuple[int, str]] = []
    monkeypatch.setattr(
        desktop_main,
        "start_native_window_resize",
        lambda hwnd, edge: resized_calls.append((hwnd, edge)) or True,
    )
    monkeypatch.setattr(desktop_main, "_make_winforms_action", lambda fn: fn)

    assert bridge.start_resize("bottom-left") is True
    assert resized_calls[-1] == (0x2468AC, "bottom-left")
    assert bridge.start_resize("diagonal") is False

    # Collapse shrinks OS height to 44 * scale (66) and blocks vertical resize
    assert bridge.set_collapsed(True) is True
    assert native.Height == int(round(desktop_main.AI_WINDOW_COLLAPSED_HEIGHT * 1.5))
    assert bridge.start_resize("top") is False
    assert bridge.start_resize("bottom") is False
    assert bridge.start_resize("bottom-right") is False
    assert bridge.start_resize("left") is True
    assert resized_calls[-1][1] == "left"

    # Expand restores previous expanded_height (620 * 1.5 = 930)
    assert bridge.set_collapsed(False) is True
    assert native.Height == 930

    # Logical DPI-scaled get_bounds
    bounds = bridge.get_bounds()
    assert bounds["x"] == 200
    assert bounds["y"] == 150
    assert bounds["width"] == 410
    assert bounds["height"] == 620
    assert bounds["visible_height"] == 620
    assert bounds["on_top"] is True
    assert bounds["collapsed"] is False

    # Close delegates through decoupled token registry
    assert bridge.close_window() is True
    assert closed_calls == [True]
    desktop_main._unregister_ai_close_handler(handler_id)
    assert bridge.close_window() is False


def test_ai_window_bridge_start_drag_validation_and_async_dispatch(monkeypatch):
    bridge_detached = desktop_main.AiWindowBridge()
    assert bridge_detached.start_drag() is False

    bridge_no_native = desktop_main.AiWindowBridge()
    bridge_no_native.attach(_FakeWindow(native=None))
    assert bridge_no_native.start_drag() is False

    class _DeferredNativeForm(_FakeNativeForm):
        def __init__(self) -> None:
            super().__init__(left=240, top=120, width=410, height=620, scale=1.0)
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
        native.Left = 640
        native.Top = 180
        return True

    monkeypatch.setattr(desktop_main, "start_native_window_drag", _fake_drag)
    monkeypatch.setattr(desktop_main, "_make_winforms_action", lambda fn: fn)

    native = _DeferredNativeForm()
    win = _FakeWindow(native=native, min_size=(320, 260))
    bridge = desktop_main.AiWindowBridge()
    bridge.attach(
        win,
        initial_bounds={"x": 240, "y": 120, "width": 410, "height": 620, "visible_height": 620},
    )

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

    native.pump_one()
    assert drag_calls == [0x2468AC]
    assert bridge._bounds["x"] == 640
    assert bridge._bounds["y"] == 180

    # Collapsed AI window still supports dragging
    assert bridge.set_collapsed(True) is True
    native.pump_one()
    assert bridge.start_drag() is True
    native.pump_one()
    assert len(drag_calls) == 2

    native.IsDisposed = True
    assert bridge.start_drag() is False


def test_desktop_bridge_standalone_ai_window_lifecycle_visibility_and_shutdown():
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
    bridge.attach(main_win, base_url="http://127.0.0.1:54321")

    assert bridge.is_ai_open() is False

    # First toggle opens independent frameless AI window
    assert bridge.toggle_ai_window({"onTop": True, "backgroundColor": "#101218"}) is True
    assert bridge.is_ai_open() is True
    assert len(created_windows) == 1
    kw = created_kwargs[0]
    assert kw["title"] == "Utatan AI"
    assert kw["url"] == "http://127.0.0.1:54321/?window=ai"
    assert kw["frameless"] is True
    assert kw["easy_drag"] is False
    assert kw["resizable"] is True
    assert kw["shadow"] is True
    assert kw["on_top"] is True
    assert kw["text_select"] is True
    assert kw["background_color"] == "#101218"
    assert kw["min_size"] == (320, 260)

    # Isolated AiWindowBridge must NOT expose file dialogs, main maximize, or any DesktopBridge ref
    ai_api = kw["js_api"]
    assert isinstance(ai_api, desktop_main.AiWindowBridge)
    assert not hasattr(ai_api, "pick_open_file")
    assert not hasattr(ai_api, "toggle_maximize")
    for attr_val in vars(ai_api).values():
        assert not isinstance(attr_val, desktop_main.DesktopBridge)
        assert getattr(attr_val, "__self__", None) is not bridge
    handler_token = ai_api._close_handler_id
    assert handler_token in desktop_main._AI_CLOSE_HANDLERS

    # Main window notified of visibility=true via utatan-ai-window-visibility CustomEvent
    assert _wait_for_js_event(
        main_win, "new CustomEvent('utatan-ai-window-visibility', { detail: true })"
    )

    # Notepad window can coexist independently without affecting AI window state
    assert bridge.open_notepad_window() is True
    assert bridge.is_notepad_open() is True
    assert bridge.is_ai_open() is True
    assert len(created_windows) == 2

    # External Alt+F4 closing event cancels disposal and hides AI window instead
    ai_win = created_windows[0]
    main_win.js_scripts.clear()
    results = ai_win.events.closing.fire()
    assert results == [False]
    assert bridge.is_ai_open() is False
    assert bridge.is_notepad_open() is True
    assert "Hide" in ai_win.native.actions
    assert ai_win.native.IsDisposed is False
    assert _wait_for_js_event(
        main_win, "new CustomEvent('utatan-ai-window-visibility', { detail: false })"
    )

    # Re-opening reuses existing hidden AI window without spawning duplicates
    ai_win.native.WindowState = "Minimized"
    assert bridge.toggle_ai_window() is True
    assert len(created_windows) == 2
    assert bridge.is_ai_open() is True
    assert ai_win.native.WindowState == "Normal"
    assert "Show" in ai_win.native.actions
    assert "Activate" in ai_win.native.actions

    # Toggle again hides cleanly via close_ai_window
    assert bridge.toggle_ai_window() is False
    assert bridge.is_ai_open() is False

    # Closing the main Utatan window destroys both Notepad and AI windows and unregisters tokens
    bridge.close_window()
    assert handler_token not in desktop_main._AI_CLOSE_HANDLERS
    assert "Close" in ai_win.native.actions
    assert ai_win.native.IsDisposed is True
    assert "destroy" in main_win.calls

    # Once shutting down, open_ai_window refuses to spawn new windows
    assert bridge.open_ai_window() is False


def test_destroy_ai_for_shutdown_directly_and_on_main_closing():
    created_windows: list[_FakeWindow] = []

    def fake_factory(**kwargs):
        native = _FakeNativeForm(
            left=kwargs["x"],
            top=kwargs["y"],
            width=kwargs["width"],
            height=kwargs["height"],
        )
        w = _FakeWindow(native=native, min_size=kwargs["min_size"])
        created_windows.append(w)
        return w

    main_win = _FakeWindow(native=_FakeNativeForm(left=20, top=20, width=1440, height=880))
    bridge = desktop_main.DesktopBridge(window_factory=fake_factory)
    bridge.attach(main_win, base_url="http://127.0.0.1:54322")

    assert bridge.open_ai_window() is True
    ai_win = created_windows[0]
    token = bridge._ai_close_handler_id
    assert token in desktop_main._AI_CLOSE_HANDLERS

    # Main window closing event reliably destroys AI window
    main_win.events.closing.fire()
    assert bridge.is_ai_open() is False
    assert token not in desktop_main._AI_CLOSE_HANDLERS
    assert ai_win.native.IsDisposed is True
    # During shutdown, AI window closing callback returns True (allows real disposal)
    assert ai_win.events.closing.fire() == [True]
    assert bridge.open_ai_window() is False


@pytest.mark.skipif(os.name != "nt", reason="Windows-only WinForms standalone AI window integration test")
def test_winforms_standalone_ai_real_opacity_topmost_and_collapse():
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
            form.Location = Point(160, 120)
            form.Size = Size(410, 620)
            form.MinimumSize = Size(320, 260)
            form.TopMost = True
            form.Show()
            WinForms.Application.DoEvents()

            win = _FakeWindow(native=form, min_size=(320, 260))
            bridge = desktop_main.AiWindowBridge()
            bridge.attach(
                win,
                initial_bounds={"x": 160, "y": 120, "width": 410, "height": 620, "visible_height": 620},
                on_top=True,
                collapsed=False,
                expanded_height=620,
            )

            assert bridge.set_opacity(0.66) is True
            WinForms.Application.DoEvents()
            outcome["opacity_translucent"] = round(float(form.Opacity), 2)

            assert bridge.set_on_top(False) is True
            WinForms.Application.DoEvents()
            outcome["topmost_off"] = bool(form.TopMost)

            assert bridge.set_collapsed(True) is True
            WinForms.Application.DoEvents()
            outcome["collapsed_height"] = int(form.Height)

            assert bridge.set_collapsed(False, 580) is True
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
    assert done.wait(timeout=15.0), "WinForms AI STA test timed out"

    if "error" in outcome:
        raise outcome["error"]  # type: ignore[misc]

    assert outcome["opacity_translucent"] == pytest.approx(0.66, abs=0.02)
    assert outcome["topmost_off"] is False
    assert outcome["collapsed_height"] == desktop_main.AI_WINDOW_COLLAPSED_HEIGHT
    assert outcome["expanded_height"] == 580
    bounds = outcome["bounds"]
    assert isinstance(bounds, dict)
    assert bounds["width"] == 410
    assert bounds["height"] == 580


def test_backend_port_injection_and_ai_runtime_cleanup(monkeypatch):
    recorded_ports: list[int] = []
    cleanup_events: list[tuple] = []

    fake_schemas = types.ModuleType("app.ai.schemas")
    fake_schemas.set_server_port = lambda p: recorded_ports.append(p)  # type: ignore[attr-defined]

    fake_guard = types.ModuleType("app.ai.process_guard")
    fake_guard.terminate_all_managed_processes = lambda: cleanup_events.append(("terminate",))  # type: ignore[attr-defined]

    fake_bridge = types.ModuleType("app.ai.mcp_stdio_bridge")

    def _remove_with_pid(only_if_pid=None):
        cleanup_events.append(("remove_discovery", only_if_pid))

    fake_bridge.remove_bridge_discovery_file = _remove_with_pid  # type: ignore[attr-defined]

    mod_map = {
        "app.ai.schemas": fake_schemas,
        "app.ai.process_guard": fake_guard,
        "app.ai.mcp_stdio_bridge": fake_bridge,
    }
    monkeypatch.setattr(desktop_main.importlib, "import_module", lambda name: mod_map[name])

    assert desktop_main._notify_ai_backend_port(51234) is True
    assert recorded_ports == [51234]

    desktop_main._cleanup_ai_runtime()
    assert cleanup_events == [("terminate",), ("remove_discovery", os.getpid())]

    # Partial failure in process_guard must NOT block remove_bridge_discovery_file
    cleanup_events.clear()

    def _boom():
        raise RuntimeError("simulated guard failure")

    fake_guard.terminate_all_managed_processes = _boom  # type: ignore[attr-defined]
    desktop_main._cleanup_ai_runtime()
    assert cleanup_events == [("remove_discovery", os.getpid())]

    # Legacy 0-arg remove_bridge_discovery_file remains compatible
    cleanup_events.clear()
    fake_bridge.remove_bridge_discovery_file = lambda: cleanup_events.append(("remove_legacy",))  # type: ignore[attr-defined]
    desktop_main._cleanup_ai_runtime()
    assert cleanup_events == [("remove_legacy",)]

    # Internal TypeError inside PID-aware remove_bridge_discovery_file must NOT fallback to unconditional delete
    cleanup_events.clear()

    def _remove_internal_type_error(only_if_pid=None):
        cleanup_events.append(("remove_called", only_if_pid))
        raise TypeError("internal type error")

    fake_bridge.remove_bridge_discovery_file = _remove_internal_type_error  # type: ignore[attr-defined]
    desktop_main._cleanup_ai_runtime()
    assert cleanup_events == [("remove_called", os.getpid())]

    # Missing modules degrade gracefully without raising
    def _missing(_name):
        raise ModuleNotFoundError("no module")

    monkeypatch.setattr(desktop_main.importlib, "import_module", _missing)
    assert desktop_main._notify_ai_backend_port(51235) is False
    desktop_main._cleanup_ai_runtime()


def test_mcp_stdio_cli_branch_routing_and_clean_stdout(monkeypatch, capsys):
    bridge_calls: list[str] = []

    fake_bridge = types.ModuleType("app.ai.mcp_stdio_bridge")
    fake_bridge.run_stdio_bridge = lambda: bridge_calls.append("ran")  # type: ignore[attr-defined]

    # Poison pywebview import to guarantee --mcp-stdio exits before ever touching GUI
    class _ForbiddenWebview(types.ModuleType):
        def __getattr__(self, item):
            raise AssertionError(f"pywebview.{item} must not be accessed in --mcp-stdio mode")

    monkeypatch.setitem(sys.modules, "webview", _ForbiddenWebview("webview"))
    monkeypatch.setattr(
        desktop_main.importlib,
        "import_module",
        lambda name: fake_bridge if name == "app.ai.mcp_stdio_bridge" else (_ for _ in ()).throw(AssertionError(name)),
    )
    monkeypatch.setattr(sys, "argv", ["Utatan.exe", "--mcp-stdio"])

    desktop_main.main()
    captured = capsys.readouterr()
    assert bridge_calls == ["ran"]
    assert captured.out == ""
    assert captured.err == ""

    # Async coroutine run_stdio_bridge is also supported cleanly
    async def _async_bridge():
        bridge_calls.append("ran_async")
        return 0

    fake_bridge.run_stdio_bridge = _async_bridge  # type: ignore[attr-defined]
    desktop_main.main()
    captured_async = capsys.readouterr()
    assert bridge_calls == ["ran", "ran_async"]
    assert captured_async.out == ""

    # Errors must write strictly to stderr and keep stdout 100% clean
    def _failing_bridge():
        raise RuntimeError("bridge connect error")

    fake_bridge.run_stdio_bridge = _failing_bridge  # type: ignore[attr-defined]
    with pytest.raises(SystemExit) as exc_info:
        desktop_main.main()
    assert exc_info.value.code == 1
    captured_err = capsys.readouterr()
    assert captured_err.out == ""
    assert "bridge connect error" in captured_err.err


def test_mcp_stdio_subprocess_fast_path_clean_jsonrpc_stdout():
    """Run desktop/main.py --mcp-stdio in a fresh Python process and verify clean JSON-RPC stdout."""
    runner = (
        "import json, runpy, sys, types\n"
        "target = sys.argv[1]\n"
        "app_pkg = types.ModuleType('app')\n"
        "app_pkg.__path__ = []\n"
        "ai_pkg = types.ModuleType('app.ai')\n"
        "ai_pkg.__path__ = []\n"
        "bridge_mod = types.ModuleType('app.ai.mcp_stdio_bridge')\n"
        "def run_stdio_bridge():\n"
        "    assert 'webview' not in sys.modules\n"
        "    assert 'fastapi' not in sys.modules\n"
        "    sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': 1, 'result': {'ok': True}}) + '\\n')\n"
        "    sys.stdout.flush()\n"
        "    return 0\n"
        "bridge_mod.run_stdio_bridge = run_stdio_bridge\n"
        "sys.modules['app'] = app_pkg\n"
        "sys.modules['app.ai'] = ai_pkg\n"
        "sys.modules['app.ai.mcp_stdio_bridge'] = bridge_mod\n"
        "sys.argv = [target, '--mcp-stdio']\n"
        "runpy.run_path(target, run_name='__main__')\n"
    )

    proc = subprocess.run(
        [sys.executable, "-c", runner, str(DESKTOP_MAIN_PATH)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr!r}"
    assert proc.stderr == ""
    assert proc.stdout.strip() == '{"jsonrpc": "2.0", "id": 1, "result": {"ok": true}}'


def test_main_wires_port_injection_and_shutdown_cleanup(monkeypatch):
    """Verify main() injects bound port after health check and runs AI cleanup on update and exit."""
    events: list[tuple] = []
    captured_shutdown_cb: list = []

    class _FakeSocket:
        def close(self) -> None:
            events.append(("sock_close",))

    class _FakeServer:
        def __init__(self, config) -> None:
            self.config = config
            self.should_exit = False

        def run(self, sockets=None) -> None:
            events.append(("server_run",))

    class _FakeWebview(types.ModuleType):
        def __init__(self) -> None:
            super().__init__("webview")
            self.settings: dict[str, object] = {}

        def create_window(self, **kwargs):
            events.append(("create_window", kwargs["url"]))
            return _FakeWindow(native=_FakeNativeForm(left=0, top=0, width=1440, height=880))

        def start(self, **kwargs) -> None:
            events.append(("webview_start",))

    monkeypatch.setattr(sys, "argv", ["Utatan.exe"])
    monkeypatch.setattr(desktop_main, "is_frozen", lambda: False)
    monkeypatch.setattr(desktop_main, "_bind_ephemeral_socket", lambda: (_FakeSocket(), 54987))
    monkeypatch.setattr(desktop_main.uvicorn, "Server", _FakeServer)
    monkeypatch.setattr(desktop_main, "_wait_for_verified_server", lambda url, iid, timeout=12.0: True)
    monkeypatch.setattr(
        desktop_main,
        "_notify_ai_backend_port",
        lambda port: events.append(("set_server_port", port)) or True,
    )
    monkeypatch.setattr(
        desktop_main,
        "_cleanup_ai_runtime",
        lambda: events.append(("cleanup_ai_runtime",)),
    )
    monkeypatch.setattr(
        desktop_main.update_manager,
        "set_shutdown_callback",
        lambda cb: captured_shutdown_cb.append(cb),
    )
    monkeypatch.setitem(sys.modules, "webview", _FakeWebview())

    # Prevent real Timer(2.0, os._exit) during unit test invocation of _shutdown_for_update
    class _NoopTimer:
        def __init__(self, _interval, _fn) -> None:
            self.daemon = False

        def start(self) -> None:
            events.append(("watchdog_armed",))

    monkeypatch.setattr(desktop_main.threading, "Timer", _NoopTimer)

    desktop_main.main()

    assert ("set_server_port", 54987) in events
    assert ("cleanup_ai_runtime",) in events
    assert events.index(("set_server_port", 54987)) < events.index(("create_window", "http://127.0.0.1:54987"))
    assert events.index(("webview_start",)) < events.index(("cleanup_ai_runtime",))

    # Exercise update shutdown callback too
    assert len(captured_shutdown_cb) == 1
    events.clear()
    captured_shutdown_cb[0]()
    assert ("watchdog_armed",) in events
    assert ("cleanup_ai_runtime",) in events
