"""Thread-safe shared compute device & thread configuration for audio synthesis engines."""

from __future__ import annotations

import concurrent.futures
import logging
import os
import queue
import threading
from typing import Any, Callable, Literal, Optional, TypeVar

logger = logging.getLogger("utatan.compute_config")
T = TypeVar("T")

RenderDeviceMode = Literal["auto", "gpu", "cpu"]

CPU_COUNT = max(1, os.cpu_count() or 4)
MAX_CPU_THREADS = min(32, CPU_COUNT)
_DEFAULT_AUTO_THREADS = min(8, max(2, CPU_COUNT))
_VALID_MODES: frozenset[str] = frozenset({"auto", "gpu", "cpu"})

_LOCK = threading.Lock()
_state_mode: RenderDeviceMode = "auto"
_state_cpu_threads: int = 0  # 0 = automatic


def normalize_render_device(val: Any) -> RenderDeviceMode:
    if isinstance(val, str):
        low = val.strip().lower()
        if low in _VALID_MODES:
            return low  # type: ignore[return-value]
    return "auto"


def normalize_cpu_threads(val: Any) -> int:
    if isinstance(val, bool) or val is None:
        return 0
    try:
        num = int(val)
    except (TypeError, ValueError, OverflowError):
        return 0
    return max(0, min(MAX_CPU_THREADS, num))


def _snapshot_unlocked() -> dict[str, Any]:
    effective = _DEFAULT_AUTO_THREADS if _state_cpu_threads == 0 else _state_cpu_threads
    return {
        "mode": _state_mode,
        "cpu_threads": _state_cpu_threads,
        "effective_cpu_threads": effective,
        "cpu_count": CPU_COUNT,
        "max_cpu_threads": MAX_CPU_THREADS,
    }


def get_compute_config() -> dict[str, Any]:
    with _LOCK:
        return _snapshot_unlocked()


def set_compute_config(
    mode: Any = None,
    cpu_threads: Any = None,
) -> tuple[bool, dict[str, Any]]:
    global _state_mode, _state_cpu_threads
    with _LOCK:
        prev_mode = _state_mode
        prev_threads = _state_cpu_threads
        if mode is not None:
            _state_mode = normalize_render_device(mode)
        if cpu_threads is not None:
            _state_cpu_threads = normalize_cpu_threads(cpu_threads)
        changed = (_state_mode != prev_mode) or (_state_cpu_threads != prev_threads)
        return changed, _snapshot_unlocked()


def apply_preferences_compute_config(prefs: dict[str, Any] | None) -> bool:
    if not isinstance(prefs, dict):
        return False
    has_mode = "renderDevice" in prefs
    has_threads = "renderCpuThreads" in prefs
    if not has_mode and not has_threads:
        return False
    changed, _ = set_compute_config(
        mode=prefs.get("renderDevice") if has_mode else None,
        cpu_threads=prefs.get("renderCpuThreads") if has_threads else None,
    )
    return changed


class GpuWorker:
    """Dedicated single OS thread serializing all DirectML/GPU lifecycle, inference, and cleanup.

    DirectML/DXGI command queues and ONNX Runtime GPU session destructors are not safe when
    called or garbage-collected concurrently across arbitrary thread-pool threads. Routing
    every create/run/destroy operation through one lazily-started daemon thread prevents
    driver-level access violations (0xc0000005 in onnxruntime_pybind11_state.pyd / nvwgf2umx.dll)
    and DXGI_ERROR_DEVICE_REMOVED faults.
    """

    def __init__(self, thread_name: str = "utatan-gpu-worker") -> None:
        self._thread_name = thread_name
        self._start_lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._queue: queue.Queue[
            tuple[Callable[[], Any], Optional[concurrent.futures.Future[Any]]]
        ] = queue.Queue()

    def _ensure_started(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        with self._start_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            t = threading.Thread(target=self._loop, name=self._thread_name, daemon=True)
            t.start()
            self._thread = t

    def _loop(self) -> None:
        while True:
            fn, fut = self._queue.get()
            try:
                res = fn()
                if fut is not None and not fut.cancelled():
                    fut.set_result(res)
            except BaseException as exc:
                if fut is not None:
                    if not fut.cancelled():
                        fut.set_exception(exc)
                else:
                    logger.debug("Ignoring background GPU worker cleanup error: %s", exc)

    @property
    def worker_thread_ident(self) -> Optional[int]:
        t = self._thread
        return t.ident if t is not None and t.is_alive() else None

    def submit(self, fn: Callable[[], T]) -> T:
        if threading.current_thread() is self._thread:
            return fn()
        self._ensure_started()
        fut: concurrent.futures.Future[T] = concurrent.futures.Future()
        self._queue.put((fn, fut))
        return fut.result()

    def submit_nowait(self, fn: Callable[[], Any]) -> None:
        if threading.current_thread() is self._thread:
            try:
                fn()
            except Exception as exc:
                logger.debug("Ignoring inline GPU worker cleanup error: %s", exc)
            return
        if self._thread is None or not self._thread.is_alive():
            return
        self._queue.put((fn, None))


gpu_worker = GpuWorker()
