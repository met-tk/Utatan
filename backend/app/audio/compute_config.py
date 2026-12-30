"""Thread-safe shared compute device & thread configuration for audio synthesis engines."""

from __future__ import annotations

import os
import threading
from typing import Any, Literal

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
