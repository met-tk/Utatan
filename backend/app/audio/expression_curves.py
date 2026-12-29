"""Vocal expression curve interpolation (PCHIP/freehand/vibrato) and physical glottal DSP."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Iterable, Optional, Sequence

import numpy as np

from app.core.models import CurvePoint, PitchControlPoint, TrackParams

CURVE_CHANNEL_SPECS: dict[str, dict[str, float]] = {
    "pitch_dev": {"min": -1200.0, "max": 1200.0, "default": 0.0},
    "pitch_abs": {"min": 2400.0, "max": 10800.0, "default": 6000.0},
    "vibrato_depth": {"min": 0.0, "max": 300.0, "default": 0.0},
    "vibrato_rate": {"min": 2.0, "max": 12.0, "default": 5.5},
    "expr": {"min": 0.0, "max": 2.0, "default": 1.0},
    "dynamics": {"min": -24.0, "max": 12.0, "default": 0.0},
    "tension": {"min": -1.0, "max": 1.0, "default": 0.0},
    "breathiness": {"min": -1.0, "max": 1.0, "default": 0.0},
    "voicing": {"min": 0.0, "max": 1.0, "default": 1.0},
    "gender": {"min": -1.0, "max": 1.0, "default": 0.0},
    "velocity": {"min": 0.25, "max": 3.0, "default": 1.0},
    "growl": {"min": 0.0, "max": 1.0, "default": 0.0},
    "timbre_morph": {"min": 0.0, "max": 1.0, "default": 0.0},
}

_NEUTRAL_EPS = 1e-4
_SOFT_CLIP_THRESHOLD = 0.94
_SOFT_CLIP_HEADROOM = 0.055


def _extract_pt_fields(pt: Any) -> tuple[float, float, str]:
    if isinstance(pt, dict):
        tick = float(pt.get("tick", 0.0))
        val = float(pt.get("value", 0.0))
        interp = str(pt.get("interp", "pchip") or "pchip")
    else:
        tick = float(getattr(pt, "tick", 0.0))
        val = float(getattr(pt, "value", 0.0))
        interp = str(getattr(pt, "interp", "pchip") or "pchip")
    return tick, val, interp


def _dedup_sorted_control_points(
    points: Sequence[PitchControlPoint | dict[str, Any]],
) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Sort control points by tick and keep the last value on duplicate ticks."""
    cleaned: list[tuple[float, int, float, str]] = []
    for idx, pt in enumerate(points):
        t, v, mode = _extract_pt_fields(pt)
        if not (math.isfinite(t) and math.isfinite(v)):
            continue
        m = mode if mode in ("pchip", "linear", "ease") else "pchip"
        cleaned.append((t, idx, v, m))
    if not cleaned:
        return np.zeros((0,), dtype=np.float64), np.zeros((0,), dtype=np.float64), []

    cleaned.sort(key=lambda item: (item[0], item[1]))
    xs: list[float] = []
    ys: list[float] = []
    modes: list[str] = []
    for t, _idx, v, m in cleaned:
        if xs and abs(t - xs[-1]) <= 1e-9:
            ys[-1] = v
            modes[-1] = m
        else:
            xs.append(t)
            ys.append(v)
            modes.append(m)
    return np.asarray(xs, dtype=np.float64), np.asarray(ys, dtype=np.float64), modes


def _fritsch_carlson_slopes(xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Compute monotone-preserving Fritsch-Carlson / PCHIP knot derivatives."""
    n = xs.size
    if n <= 1:
        return np.zeros((n,), dtype=np.float64)
    h = np.diff(xs)
    delta = np.diff(ys) / np.maximum(h, 1e-12)
    if n == 2:
        return np.array([delta[0], delta[0]], dtype=np.float64)

    d = np.zeros((n,), dtype=np.float64)
    # Interior points: weighted harmonic mean when adjacent slopes share sign; 0 at extrema/flats
    for k in range(1, n - 1):
        dk_prev = delta[k - 1]
        dk_curr = delta[k]
        if dk_prev == 0.0 or dk_curr == 0.0 or (dk_prev > 0.0) != (dk_curr > 0.0):
            d[k] = 0.0
        else:
            w1 = 2.0 * h[k] + h[k - 1]
            w2 = h[k] + 2.0 * h[k - 1]
            d[k] = (w1 + w2) / (w1 / dk_prev + w2 / dk_curr)

    # Non-centered three-point endpoint slopes clamped for strict monotonicity
    def _edge_slope(h0: float, h1: float, del0: float, del1: float) -> float:
        slope = ((2.0 * h0 + h1) * del0 - h0 * del1) / max(h0 + h1, 1e-12)
        if del0 == 0.0 or (slope > 0.0) != (del0 > 0.0):
            return 0.0
        if (del0 > 0.0) != (del1 > 0.0) and abs(slope) > 3.0 * abs(del0):
            return 3.0 * del0
        if abs(slope) > 3.0 * abs(del0):
            return math.copysign(3.0 * abs(del0), del0)
        return slope

    d[0] = _edge_slope(float(h[0]), float(h[1]), float(delta[0]), float(delta[1]))
    d[-1] = _edge_slope(float(h[-1]), float(h[-2]), float(delta[-1]), float(delta[-2]))
    return d


def evaluate_control_points(
    points: Sequence[PitchControlPoint | dict[str, Any]],
    sample_ticks: Sequence[float] | np.ndarray,
    default_value: float = 0.0,
    *,
    mode: str = "offset",
    edge_fade_ticks: float = 120.0,
) -> np.ndarray:
    """Evaluate pitch control points using monotone PCHIP, linear, or cosine ease interpolation.

    In 'offset' mode, values outside [x_0, x_{n-1}] smoothly cosine-fade back to `default_value`.
    In 'absolute' mode, values outside [x_0, x_{n-1}] hold their boundary endpoint values.
    """
    ticks = np.asarray(sample_ticks, dtype=np.float64).reshape(-1)
    if ticks.size == 0:
        return np.zeros((0,), dtype=np.float64)

    xs, ys, modes = _dedup_sorted_control_points(points)
    n = xs.size
    if n == 0:
        return np.full((ticks.size,), float(default_value), dtype=np.float64)

    out = np.full((ticks.size,), float(default_value), dtype=np.float64)
    fade = max(1.0, float(edge_fade_ticks))

    if n == 1:
        x0 = float(xs[0])
        y0 = float(ys[0])
        if mode == "absolute":
            out[:] = y0
        else:
            dist = np.abs(ticks - x0)
            within = dist < fade
            if np.any(within):
                w = 0.5 * (1.0 + np.cos(np.pi * dist[within] / fade))
                out[within] = default_value + (y0 - default_value) * w
        return out

    # Compute PCHIP derivatives once over all knots
    slopes = _fritsch_carlson_slopes(xs, ys)

    # Interior evaluation: x_0 <= t <= x_{n-1}
    x_first = float(xs[0])
    x_last = float(xs[-1])
    y_first = float(ys[0])
    y_last = float(ys[-1])

    inside = (ticks >= x_first) & (ticks <= x_last)
    if np.any(inside):
        t_in = ticks[inside]
        seg_idx = np.searchsorted(xs, t_in, side="right") - 1
        seg_idx = np.clip(seg_idx, 0, n - 2)

        x0_arr = xs[seg_idx]
        x1_arr = xs[seg_idx + 1]
        y0_arr = ys[seg_idx]
        y1_arr = ys[seg_idx + 1]
        h_arr = np.maximum(x1_arr - x0_arr, 1e-12)
        s = np.clip((t_in - x0_arr) / h_arr, 0.0, 1.0)

        # Compute PCHIP Hermite polynomial by default
        s2 = s * s
        s3 = s2 * s
        h00 = 2.0 * s3 - 3.0 * s2 + 1.0
        h10 = s3 - 2.0 * s2 + s
        h01 = -2.0 * s3 + 3.0 * s2
        h11 = s3 - s2
        vals = h00 * y0_arr + h10 * h_arr * slopes[seg_idx] + h01 * y1_arr + h11 * h_arr * slopes[seg_idx + 1]
        # Guard against tiny floating-point rounding overshoot outside segment bounds
        lo_seg = np.minimum(y0_arr, y1_arr)
        hi_seg = np.maximum(y0_arr, y1_arr)
        vals = np.clip(vals, lo_seg, hi_seg)

        # Override segments using explicit linear or ease interpolation
        seg_modes = np.asarray([modes[int(i)] for i in seg_idx])
        lin_mask = seg_modes == "linear"
        if np.any(lin_mask):
            vals[lin_mask] = y0_arr[lin_mask] + s[lin_mask] * (y1_arr[lin_mask] - y0_arr[lin_mask])
        ease_mask = seg_modes == "ease"
        if np.any(ease_mask):
            e = 0.5 * (1.0 - np.cos(np.pi * s[ease_mask]))
            vals[ease_mask] = y0_arr[ease_mask] + e * (y1_arr[ease_mask] - y0_arr[ease_mask])

        out[inside] = vals

    # Left of first point
    left_mask = ticks < x_first
    if np.any(left_mask):
        if mode == "absolute":
            out[left_mask] = y_first
        else:
            dist = x_first - ticks[left_mask]
            w = np.where(dist < fade, 0.5 * (1.0 + np.cos(np.pi * np.minimum(dist, fade) / fade)), 0.0)
            out[left_mask] = default_value + (y_first - default_value) * w

    # Right of last point
    right_mask = ticks > x_last
    if np.any(right_mask):
        if mode == "absolute":
            out[right_mask] = y_last
        else:
            dist = ticks[right_mask] - x_last
            w = np.where(dist < fade, 0.5 * (1.0 + np.cos(np.pi * np.minimum(dist, fade) / fade)), 0.0)
            out[right_mask] = default_value + (y_last - default_value) * w

    return out


def evaluate_freehand_curve(
    points: Sequence[CurvePoint | dict[str, Any]],
    sample_ticks: Sequence[float] | np.ndarray,
    default_value: float,
    lo: float,
    hi: float,
    *,
    outside_mode: Literal["default", "hold"] = "default",
) -> np.ndarray:
    """Evaluate a freehand piecewise-linear curve with safe sorting, deduplication, and clamping.

    When `outside_mode == "default"` (matching frontend canvas evaluation), ticks strictly
    outside `[xs[0], xs[-1]]` return `default_value` so a local stroke never detunes or
    colors untouched neighboring notes. Use `outside_mode="hold"` for `pitch_abs` where
    an explicit cosine blend mask smoothly transitions across the outer margin.
    """
    ticks = np.asarray(sample_ticks, dtype=np.float64).reshape(-1)
    if ticks.size == 0:
        return np.zeros((0,), dtype=np.float64)

    lo_f = float(lo)
    hi_f = float(hi)
    def_clamped = max(lo_f, min(hi_f, float(default_value)))
    if not points:
        return np.full((ticks.size,), def_clamped, dtype=np.float64)

    cleaned: list[tuple[float, int, float]] = []
    for idx, pt in enumerate(points):
        if isinstance(pt, dict):
            t = float(pt.get("tick", 0.0))
            v = float(pt.get("value", def_clamped))
        else:
            t = float(getattr(pt, "tick", 0.0))
            v = float(getattr(pt, "value", def_clamped))
        if math.isfinite(t) and math.isfinite(v):
            cleaned.append((t, idx, max(lo_f, min(hi_f, v))))
    if not cleaned:
        return np.full((ticks.size,), def_clamped, dtype=np.float64)

    cleaned.sort(key=lambda item: (item[0], item[1]))
    xs: list[float] = []
    ys: list[float] = []
    for t, _idx, v in cleaned:
        if xs and abs(t - xs[-1]) <= 1e-9:
            ys[-1] = v
        else:
            xs.append(t)
            ys.append(v)

    xs_arr = np.asarray(xs, dtype=np.float64)
    ys_arr = np.asarray(ys, dtype=np.float64)
    if xs_arr.size == 1:
        if outside_mode == "hold":
            return np.full((ticks.size,), float(ys_arr[0]), dtype=np.float64)
        out = np.full((ticks.size,), def_clamped, dtype=np.float64)
        hit = np.abs(ticks - xs_arr[0]) <= 1e-6
        if np.any(hit):
            out[hit] = float(ys_arr[0])
        return out

    if outside_mode == "hold":
        vals = np.interp(ticks, xs_arr, ys_arr, left=float(ys_arr[0]), right=float(ys_arr[-1]))
    else:
        vals = np.interp(ticks, xs_arr, ys_arr, left=def_clamped, right=def_clamped)
    return np.clip(vals, lo_f, hi_f)


def compute_absolute_pitch_blend_mask(
    sample_ticks: Sequence[float] | np.ndarray,
    points: Sequence[Any],
    *,
    fade_ticks: float = 90.0,
) -> np.ndarray:
    """Compute a smooth [0, 1] coverage mask for absolute-pitch segments with cosine edge blending."""
    ticks = np.asarray(sample_ticks, dtype=np.float64).reshape(-1)
    if ticks.size == 0 or not points:
        return np.zeros((ticks.size,), dtype=np.float64)

    pt_ticks: list[float] = []
    for pt in points:
        t = float(pt.get("tick", 0.0)) if isinstance(pt, dict) else float(getattr(pt, "tick", 0.0))
        if math.isfinite(t):
            pt_ticks.append(t)
    if not pt_ticks:
        return np.zeros((ticks.size,), dtype=np.float64)

    t_min = min(pt_ticks)
    t_max = max(pt_ticks)
    fade = max(1.0, float(fade_ticks))

    mask = np.ones((ticks.size,), dtype=np.float64)
    left = ticks < t_min
    if np.any(left):
        dist = t_min - ticks[left]
        mask[left] = np.where(dist < fade, 0.5 * (1.0 + np.cos(np.pi * np.minimum(dist, fade) / fade)), 0.0)
    right = ticks > t_max
    if np.any(right):
        dist = ticks[right] - t_max
        mask[right] = np.where(dist < fade, 0.5 * (1.0 + np.cos(np.pi * np.minimum(dist, fade) / fade)), 0.0)
    return mask


def evaluate_vibrato_cents(
    depth_curve: Sequence[float] | np.ndarray,
    rate_curve: Sequence[float] | np.ndarray,
    frame_times_sec: Sequence[float] | np.ndarray,
) -> np.ndarray:
    """Generate phase-continuous frequency-modulated vibrato offset in cents via phase integration."""
    depth = np.asarray(depth_curve, dtype=np.float64).reshape(-1)
    rate = np.asarray(rate_curve, dtype=np.float64).reshape(-1)
    times = np.asarray(frame_times_sec, dtype=np.float64).reshape(-1)

    n = min(depth.size, rate.size, times.size)
    if n == 0:
        return np.zeros((0,), dtype=np.float64)
    depth = np.clip(np.nan_to_num(depth[:n], nan=0.0, posinf=300.0, neginf=0.0), 0.0, 300.0)
    if not np.any(depth > 1e-6):
        return np.zeros((n,), dtype=np.float64)

    rate = np.clip(np.nan_to_num(rate[:n], nan=5.5, posinf=12.0, neginf=2.0), 0.5, 20.0)
    times = times[:n]
    if n == 1:
        return np.zeros((1,), dtype=np.float64)

    dt = np.maximum(0.0, np.diff(times))
    avg_rate = 0.5 * (rate[:-1] + rate[1:])
    dphi = 2.0 * np.pi * avg_rate * dt
    phi = np.empty((n,), dtype=np.float64)
    phi[0] = 0.0
    np.cumsum(dphi, out=phi[1:])
    return depth * np.sin(phi)


def _curve_has_non_neutral(points: Sequence[CurvePoint], default_val: float) -> bool:
    for pt in points:
        if math.isfinite(pt.value) and abs(pt.value - default_val) > _NEUTRAL_EPS:
            return True
    return False


def has_active_expression(params: Optional[TrackParams]) -> bool:
    """Return True iff `params` contains any non-neutral expression edit."""
    if params is None:
        return False

    if int(params.active_seed or 0) > 0:
        return True
    if params.retake_regions:
        return True

    for ov in params.phoneme_overrides.values():
        if abs(ov.consonant_scale - 1.0) > _NEUTRAL_EPS or abs(ov.vowel_offset_ms) > 1e-3:
            return True

    if params.pitch_points:
        if params.pitch_mode == "absolute":
            return True
        if any(abs(pt.value) > _NEUTRAL_EPS for pt in params.pitch_points):
            return True

    curves = params.curves or {}
    has_vib_depth = _curve_has_non_neutral(curves.get("vibrato_depth", []), 0.0)
    if has_vib_depth:
        return True

    for ch, pts in curves.items():
        if not pts:
            continue
        spec = CURVE_CHANNEL_SPECS.get(ch)
        if spec is None:
            continue
        if ch == "vibrato_rate":
            # Only affects sound when vibrato_depth is non-zero (already returned above)
            continue
        if ch == "pitch_abs":
            if params.pitch_mode == "absolute":
                return True
            continue
        if ch == "timbre_morph":
            if params.morph_target_speaker and _curve_has_non_neutral(pts, spec["default"]):
                return True
            continue
        if _curve_has_non_neutral(pts, spec["default"]):
            return True

    return False


def _slice_points_for_window(
    points: Sequence[Any],
    start_tick: int,
    end_tick: int,
    *,
    pad_ticks: int = 960,
) -> list[Any]:
    """Retain points within [start_tick - pad, end_tick + pad] plus one boundary anchor on each side."""
    if not points:
        return []
    ordered = sorted(points, key=lambda p: getattr(p, "tick", 0))
    lo = start_tick - pad_ticks
    hi = end_tick + pad_ticks

    left_anchor: Optional[Any] = None
    right_anchor: Optional[Any] = None
    middle: list[Any] = []
    for pt in ordered:
        t = int(getattr(pt, "tick", 0))
        if t < lo:
            left_anchor = pt
        elif t > hi:
            if right_anchor is None:
                right_anchor = pt
        else:
            middle.append(pt)

    out: list[Any] = []
    if left_anchor is not None:
        out.append(left_anchor)
    out.extend(middle)
    if right_anchor is not None:
        out.append(right_anchor)
    return out


def compute_params_signature(
    params: Optional[TrackParams],
    start_tick: int = 0,
    end_tick: int = 10**9,
    *,
    relevant_note_ids: Optional[Iterable[str]] = None,
) -> str:
    """Compute a stable short hash for LRU WAV cache keys; returns '' when neutral/inactive."""
    if not has_active_expression(params) or params is None:
        return ""

    s_tick = max(0, int(start_tick))
    e_tick = max(s_tick, int(end_tick))
    payload: dict[str, Any] = {}

    if params.pitch_mode != "offset":
        payload["pm"] = params.pitch_mode

    if int(params.active_seed or 0) > 0:
        payload["seed"] = int(params.active_seed)

    # Pitch control points
    pts_slice = _slice_points_for_window(params.pitch_points, s_tick, e_tick)
    if pts_slice and (
        params.pitch_mode == "absolute" or any(abs(pt.value) > _NEUTRAL_EPS for pt in pts_slice)
    ):
        payload["pp"] = [[int(p.tick), round(float(p.value), 3), p.interp] for p in pts_slice]

    # Curves
    curves_sig: dict[str, list[list[Any]]] = {}
    vib_depth_slice = _slice_points_for_window(params.curves.get("vibrato_depth", []), s_tick, e_tick)
    has_vib = _curve_has_non_neutral(vib_depth_slice, 0.0)
    for ch in sorted(params.curves.keys()):
        spec = CURVE_CHANNEL_SPECS.get(ch)
        if spec is None:
            continue
        if ch == "vibrato_rate" and not has_vib:
            continue
        if ch == "pitch_abs" and params.pitch_mode != "absolute":
            continue
        if ch == "timbre_morph" and not params.morph_target_speaker:
            continue
        sliced = _slice_points_for_window(params.curves[ch], s_tick, e_tick)
        if not sliced:
            continue
        if ch == "pitch_abs" or _curve_has_non_neutral(sliced, spec["default"]):
            curves_sig[ch] = [[int(p.tick), round(float(p.value), 4)] for p in sliced]
    if curves_sig:
        payload["c"] = curves_sig
        if "timbre_morph" in curves_sig and params.morph_target_speaker:
            payload["morph"] = params.morph_target_speaker

    # Phoneme timing overrides
    id_filter = set(relevant_note_ids) if relevant_note_ids is not None else None
    ov_sig: list[list[Any]] = []
    for nid in sorted(params.phoneme_overrides.keys()):
        if id_filter is not None and nid not in id_filter:
            continue
        ov = params.phoneme_overrides[nid]
        if abs(ov.consonant_scale - 1.0) > _NEUTRAL_EPS or abs(ov.vowel_offset_ms) > 1e-3:
            ov_sig.append([nid, round(float(ov.consonant_scale), 4), round(float(ov.vowel_offset_ms), 3)])
    if ov_sig:
        payload["ov"] = ov_sig

    # Retake regions overlapping [s_tick, e_tick]
    retake_sig: list[list[Any]] = []
    for reg in params.retake_regions:
        if reg.end_tick > reg.start_tick and reg.end_tick >= s_tick and reg.start_tick <= e_tick:
            retake_sig.append([int(reg.start_tick), int(reg.end_tick), reg.target, int(reg.seed), int(reg.take_index)])
    if retake_sig:
        payload["rt"] = retake_sig

    if not payload:
        return ""

    payload["win"] = [s_tick, e_tick]
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


# ---------------------------------------------------------------------------
# Vectorized Physical Vocal / Glottal Post-Vocoder DSP (Pure NumPy)
# ---------------------------------------------------------------------------

def _upsample_curve(
    curve: np.ndarray,
    n_samples: int,
    *,
    default_value: float = 0.0,
    lo: Optional[float] = None,
    hi: Optional[float] = None,
) -> np.ndarray:
    flat = np.asarray(curve, dtype=np.float64).reshape(-1)
    if n_samples <= 0:
        return np.zeros((0,), dtype=np.float64)
    if flat.size == 0:
        return np.full((n_samples,), float(default_value), dtype=np.float64)
    posinf_val = float(hi) if hi is not None else float(default_value)
    neginf_val = float(lo) if lo is not None else float(default_value)
    flat = np.nan_to_num(flat, nan=float(default_value), posinf=posinf_val, neginf=neginf_val)
    if flat.size == 1:
        out = np.full((n_samples,), float(flat[0]), dtype=np.float64)
    elif flat.size == n_samples:
        out = flat.copy()
    else:
        x_old = np.linspace(0.0, 1.0, flat.size, dtype=np.float64)
        x_new = np.linspace(0.0, 1.0, n_samples, dtype=np.float64)
        out = np.interp(x_new, x_old, flat)
    if lo is not None and hi is not None:
        out = np.clip(out, float(lo), float(hi))
    return out


def _moving_rms(x: np.ndarray, win_samples: int) -> np.ndarray:
    """Fast O(N) centered sliding RMS envelope using cumulative sums."""
    n = x.size
    if n == 0:
        return np.zeros((0,), dtype=np.float64)
    w = max(3, int(win_samples))
    if w % 2 == 0:
        w += 1
    half = w // 2
    sq = np.pad(x * x, (half, half), mode="edge")
    cs = np.empty((sq.size + 1,), dtype=np.float64)
    cs[0] = 0.0
    np.cumsum(sq, out=cs[1:])
    mean_sq = np.maximum(0.0, (cs[w:] - cs[:-w]) / float(w))
    return np.sqrt(mean_sq)


def _stft_ola_spectral_pass(
    x: np.ndarray,
    sample_rate: int,
    *,
    tension: Optional[np.ndarray],
    breathiness: Optional[np.ndarray],
    voicing: Optional[np.ndarray],
    gender: Optional[np.ndarray],
    growl_presence: Optional[np.ndarray],
) -> np.ndarray:
    """Single-pass vectorized STFT/ISTFT (75% overlap sqrt-Hann) for formant, tilt, breath, whisper, and presence."""
    n = x.size
    if n < 64:
        return x

    sr = max(8000, int(sample_rate))
    n_fft = 1024 if sr <= 28000 else 2048
    hop = n_fft // 4  # 75% overlap for artifact-free time-varying modification

    # Pad signal so all samples have full 4x overlap coverage
    pad_left = n_fft - hop
    pad_right = n_fft
    x_pad = np.pad(x, (pad_left, pad_right), mode="constant")
    n_frames = max(1, 1 + (x_pad.size - n_fft) // hop)
    total_pad = (n_frames - 1) * hop + n_fft
    if x_pad.size < total_pad:
        x_pad = np.pad(x_pad, (0, total_pad - x_pad.size), mode="constant")

    # Strided framing (zero-copy view) + sqrt-Hann window (COLA sum of squares = 2.0 -> scale 0.5)
    win = np.sqrt(np.hanning(n_fft + 1)[:-1]).astype(np.float64)
    strides = (x_pad.strides[0] * hop, x_pad.strides[0])
    frames = np.lib.stride_tricks.as_strided(x_pad, shape=(n_frames, n_fft), strides=strides)
    spec = np.fft.rfft(frames * win[None, :], axis=1)  # (F, K)
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / float(sr))  # (K,)
    n_bins = freqs.size

    # Map sample-level parameter curves to STFT frame centers
    centers = np.clip(np.arange(n_frames, dtype=np.float64) * hop - pad_left + 0.5 * n_fft, 0.0, float(n - 1))
    sample_idx = np.arange(n, dtype=np.float64)

    def _frame_param(arr: Optional[np.ndarray], default_val: float) -> Optional[np.ndarray]:
        if arr is None:
            return None
        return np.interp(centers, sample_idx, arr, left=float(arr[0]), right=float(arr[-1]))

    t_f = _frame_param(tension, 0.0)
    b_f = _frame_param(breathiness, 0.0)
    v_f = _frame_param(voicing, 1.0)
    g_f = _frame_param(gender, 0.0)
    gp_f = _frame_param(growl_presence, 0.0)

    mag = np.abs(spec)
    # Compute smooth vocal-tract spectral envelope via moving average in log-magnitude domain
    need_env = (g_f is not None) or (b_f is not None) or (v_f is not None)
    env_lin: Optional[np.ndarray] = None
    if need_env:
        log_mag = np.log(mag + 1e-6)
        env_w = max(9, int(round(n_bins * 0.045)))
        if env_w % 2 == 0:
            env_w += 1
        half_e = env_w // 2
        lm_pad = np.pad(log_mag, ((0, 0), (half_e, half_e)), mode="edge")
        cs = np.zeros((n_frames, lm_pad.shape[1] + 1), dtype=np.float64)
        np.cumsum(lm_pad, axis=1, out=cs[:, 1:])
        smooth_log = (cs[:, env_w:] - cs[:, :-env_w]) / float(env_w)
        env_lin = np.exp(smooth_log)

    orig_frame_energy = np.sqrt(np.mean(mag * mag, axis=1) + 1e-12)
    out_spec = spec.copy()

    # 1. Formant shifting (gender_dsp): warp smooth vocal-tract envelope while preserving harmonic F0
    if g_f is not None and env_lin is not None:
        active_g = np.abs(g_f) > _NEUTRAL_EPS
        if np.any(active_g):
            bin_idx = np.arange(n_bins, dtype=np.float64)
            for fi in np.nonzero(active_g)[0]:
                gv = float(np.clip(g_f[fi], -1.0, 1.0))
                # Positive gender shifts formants brighter/higher; negative shifts deeper/warmer
                ratio = 2.0 ** (0.28 * gv)
                src_bins = np.clip(bin_idx / ratio, 0.0, float(n_bins - 1))
                warped_env = np.interp(src_bins, bin_idx, env_lin[fi])
                gain_env = np.clip(warped_env / np.maximum(env_lin[fi], 1e-6), 0.25, 4.0)
                out_spec[fi] *= gain_env

    # 2. Spectral tilt & presence (tension_dsp)
    if t_f is not None:
        # Smooth logistic shelf pivoted around 1400 Hz + 3.2 kHz presence bell
        log_ratio = np.log2(np.maximum(freqs, 60.0) / 1400.0)  # approx [-4.5, +3.5]
        tilt_shape = np.tanh(log_ratio * 0.55)  # [-1, +1]
        presence_bell = np.exp(-0.5 * ((freqs - 3200.0) / 1100.0) ** 2)
        t_col = np.clip(t_f, -1.0, 1.0)[:, None]
        db_gain = t_col * (5.5 * tilt_shape[None, :] + 3.5 * presence_bell[None, :])
        lin_gain = np.power(10.0, db_gain / 20.0)
        out_spec *= lin_gain

    # 3. Growl penetration formant boost (2.5 kHz - 4.5 kHz) + sub-90 Hz mud trim
    if gp_f is not None:
        gp_col = np.clip(gp_f, 0.0, 1.0)[:, None]
        growl_bell = np.exp(-0.5 * ((freqs - 3300.0) / 1150.0) ** 2)
        low_trim = np.where(freqs < 110.0, -3.0 * (1.0 - freqs / 110.0), 0.0)
        db_g = gp_col * (5.0 * growl_bell[None, :] + low_trim[None, :])
        out_spec *= np.power(10.0, db_g / 20.0)

    # 4. Energy-preserving normalization after EQ/formant shaping (before breath/whisper mix)
    if (g_f is not None) or (t_f is not None) or (gp_f is not None):
        new_energy = np.sqrt(np.mean(np.abs(out_spec) ** 2, axis=1) + 1e-12)
        # Preserve a touch of natural presence boost for tension/growl without wild level swings
        eq_comp = np.clip(orig_frame_energy / new_energy, 0.65, 1.55)
        out_spec *= eq_comp[:, None]

    # 5. Formant-shaped breathiness & whisper (voicing_dsp) with deterministic RNG and silence gating
    if (b_f is not None) or (v_f is not None):
        rng = np.random.default_rng(0x55746174)
        # Frame activity gate: strictly 0 during silence so zero background hiss ever leaks
        frame_peak = np.max(orig_frame_energy) if orig_frame_energy.size else 0.0
        gate_floor = max(1e-4, frame_peak * 0.012)
        activity = np.clip((orig_frame_energy - gate_floor) / max(gate_floor * 3.0, 1e-5), 0.0, 1.0)
        tract_env = env_lin if env_lin is not None else mag

        # Unit-variance complex Gaussian noise per bin (deterministic)
        noise_phase = rng.uniform(0.0, 2.0 * np.pi, size=(n_frames, n_bins))
        noise_amp = np.sqrt(-2.0 * np.log(np.maximum(rng.uniform(0.0, 1.0, size=(n_frames, n_bins)), 1e-9))) * 0.7071
        unit_noise = noise_amp * (np.cos(noise_phase) + 1j * np.sin(noise_phase))

        if b_f is not None:
            b_pos = np.clip(b_f, 0.0, 1.0)
            b_neg = np.clip(-b_f, 0.0, 1.0)
            if np.any(b_pos > _NEUTRAL_EPS):
                # Airy 2.0 kHz - 9.5 kHz band-pass shaped by the singer's vocal-tract envelope
                bp_lo = 1.0 / (1.0 + np.power(2000.0 / np.maximum(freqs, 20.0), 4.0))
                bp_hi = 1.0 / (1.0 + np.power(freqs / 9500.0, 4.0))
                air_mask = bp_lo * bp_hi
                breath_spec = unit_noise * tract_env * air_mask[None, :]
                b_e = np.sqrt(np.mean(np.abs(breath_spec) ** 2, axis=1) + 1e-12)
                # Normalize breath layer to track local vocal energy cleanly
                breath_norm = breath_spec * (orig_frame_energy / b_e)[:, None]
                mix_b = (0.48 * np.power(b_pos, 1.1) * activity)[:, None]
                # Slightly soften harsh harmonics as breath rises
                out_spec = out_spec * (1.0 - 0.18 * (b_pos * activity)[:, None]) + breath_norm * mix_b
            if np.any(b_neg > _NEUTRAL_EPS):
                # Negative breathiness tightens high-frequency aspiration (> 4.2 kHz)
                hf_weight = 1.0 / (1.0 + np.power(4200.0 / np.maximum(freqs, 20.0), 3.0))
                att_db = -6.0 * b_neg[:, None] * hf_weight[None, :]
                out_spec *= np.power(10.0, att_db / 20.0)

        if v_f is not None:
            w = np.clip(v_f, 0.0, 1.0)
            if np.any(w < 1.0 - _NEUTRAL_EPS):
                # Whisper band (420 Hz - 8500 Hz) shaped by exact formant envelope so vowels remain intelligible
                w_lo = 1.0 / (1.0 + np.power(420.0 / np.maximum(freqs, 20.0), 4.0))
                w_hi = 1.0 / (1.0 + np.power(freqs / 8500.0, 4.0))
                whisper_mask = w_lo * w_hi
                # Independent noise draw for whisper so it never correlates with breathiness
                w_phase = rng.uniform(0.0, 2.0 * np.pi, size=(n_frames, n_bins))
                w_spec = (np.cos(w_phase) + 1j * np.sin(w_phase)) * tract_env * whisper_mask[None, :]
                w_e = np.sqrt(np.mean(np.abs(w_spec) ** 2, axis=1) + 1e-12)
                w_norm = w_spec * (orig_frame_energy / w_e)[:, None]

                harmonic_keep = np.power(w, 0.90)[:, None]
                whisper_gain = (0.72 * np.power(1.0 - w, 0.78) * activity)[:, None]
                # Attenuate low F0 fundamental strongly when nearing pure whisper
                f0_cut = np.where(freqs < 380.0, np.power(w, 1.35)[:, None], 1.0)
                out_spec = out_spec * harmonic_keep * f0_cut + w_norm * whisper_gain

    # Inverse FFT + Overlap-Add (for 75% overlap sqrt-Hann, sum(win^2) == 2.0)
    rec_frames = np.fft.irfft(out_spec, n=n_fft, axis=1) * (win[None, :] * 0.5)
    y_pad = np.zeros((total_pad,), dtype=np.float64)
    # Vectorized 4-phase overlap-add (zero Python loop over frames!)
    for phase in range(4):
        idx_frames = np.arange(phase, n_frames, 4)
        if idx_frames.size == 0:
            continue
        start = phase * hop
        flat_chunk = rec_frames[idx_frames].reshape(-1)
        y_pad[start : start + flat_chunk.size] += flat_chunk

    return y_pad[pad_left : pad_left + n]


def _apply_growl_glottal_stage(
    x: np.ndarray,
    sample_rate: int,
    f0_samples: np.ndarray,
    growl_samples: np.ndarray,
) -> np.ndarray:
    """Physical false-vocal-fold growl: F0/2 + F0/3 subharmonic modulation, glottal flutter, asymmetric overdrive."""
    n = x.size
    if n == 0:
        return x
    sr = float(max(8000, int(sample_rate)))
    g = np.clip(growl_samples, 0.0, 1.0)

    # Short-time vocal envelope (~12 ms) for adaptive overdrive and strict silence gating
    env = _moving_rms(x, int(round(sr * 0.012)))
    peak_env = float(np.max(env)) if env.size else 0.0
    if peak_env <= 1e-6:
        return x
    active_gate = np.clip((env - peak_env * 0.015) / max(peak_env * 0.04, 1e-5), 0.0, 1.0)

    # Smooth voiced mask from F0 (fallback to energy activity when F0 is absent)
    if f0_samples.size == n and np.any(f0_samples > 40.0):
        raw_voiced = (f0_samples > 40.0).astype(np.float64)
        # Smooth edges (~6 ms) to avoid clicks on voiced/unvoiced boundaries
        voiced_mask = _moving_rms(raw_voiced, int(round(sr * 0.006))) * active_gate
        f0_safe = np.where(f0_samples > 40.0, np.clip(f0_samples, 55.0, 1800.0), 180.0)
    else:
        voiced_mask = active_gate
        f0_safe = np.full((n,), 220.0, dtype=np.float64)

    # (a) F0/2 & F0/3 false-vocal-fold period-doubling subharmonic phase integration
    dphi_sub2 = (2.0 * np.pi * (0.5 * f0_safe)) / sr
    dphi_sub3 = (2.0 * np.pi * (f0_safe / 3.0)) / sr
    phi_sub2 = np.cumsum(dphi_sub2)
    phi_sub3 = np.cumsum(dphi_sub3)

    # Period-doubling amplitude modulation + subtle subharmonic pulse injection before saturation
    sub_am = 1.0 - (g * voiced_mask) * (
        0.44 * (0.5 - 0.5 * np.cos(phi_sub2)) + 0.18 * (0.5 - 0.5 * np.cos(phi_sub3))
    )
    sub_carrier = (
        0.16 * np.sin(phi_sub2) + 0.09 * np.sin(phi_sub3)
    ) * (g * voiced_mask * env)

    # (b) 22 - 38 Hz glottal flutter envelope modulation
    t_sec = np.arange(n, dtype=np.float64) / sr
    f_flutter = 23.0 + 13.0 * g + 2.2 * np.sin(2.0 * np.pi * 1.6 * t_sec)
    phi_flutter = np.cumsum((2.0 * np.pi * f_flutter) / sr)
    flutter_am = 1.0 - (0.18 * g * voiced_mask) * (0.5 - 0.5 * np.cos(phi_flutter))

    x_mod = x * sub_am * flutter_am + sub_carrier

    # (c) Frame-adaptive asymmetric tanh soft overdrive (even + odd harmonics)
    norm_floor = max(0.02, peak_env * 0.08)
    x_norm = x_mod / (env + norm_floor)
    drive = 1.0 + 5.2 * np.power(g, 1.15)
    bias = 0.22 * g
    tanh_bias = np.tanh(bias)
    sat_norm = (np.tanh(drive * x_norm + bias) - tanh_bias) / np.maximum(np.tanh(drive), 0.25)
    wet = sat_norm * (env + norm_floor)

    # High-pass DC blocker (1-pole difference around 45 Hz via fast cumulative mean subtraction)
    dc_win = max(64, int(round(sr * 0.025)))
    if dc_win % 2 == 0:
        dc_win += 1
    half_dc = dc_win // 2
    w_pad = np.pad(wet, (half_dc, half_dc), mode="edge")
    cs = np.empty((w_pad.size + 1,), dtype=np.float64)
    cs[0] = 0.0
    np.cumsum(w_pad, out=cs[1:])
    wet = wet - (cs[dc_win:] - cs[:-dc_win]) / float(dc_win)

    # (d) Short-time RMS energy matching + smooth dry/wet crossfade
    wet_env = _moving_rms(wet, int(round(sr * 0.015)))
    rms_comp = np.clip(env / (wet_env + 1e-4), 0.35, 1.65)
    wet_matched = wet * rms_comp * (1.0 + 0.10 * g)

    mix = np.clip(np.power(g, 0.82), 0.0, 1.0) * active_gate
    return x * (1.0 - mix) + wet_matched * mix


def _soft_limit_waveform(x: np.ndarray) -> np.ndarray:
    """Bit-exact linear below 0.94; smooth C1 tanh soft limiter above 0.94 preventing clipping/NaN."""
    y = np.nan_to_num(x, nan=0.0, posinf=0.98, neginf=-0.98)
    abs_y = np.abs(y)
    over = abs_y > _SOFT_CLIP_THRESHOLD
    if np.any(over):
        excess = abs_y[over] - _SOFT_CLIP_THRESHOLD
        limited = _SOFT_CLIP_THRESHOLD + _SOFT_CLIP_HEADROOM * np.tanh(excess / _SOFT_CLIP_HEADROOM)
        y = y.copy()
        y[over] = np.sign(y[over]) * limited
    return y


def apply_vocal_expression_dsp(
    waveform: np.ndarray,
    sample_rate: int,
    hop_size: int,
    f0_hz: Optional[np.ndarray] = None,
    *,
    dynamics_db: Optional[np.ndarray] = None,
    growl: Optional[np.ndarray] = None,
    tension_dsp: Optional[np.ndarray] = None,
    breathiness_dsp: Optional[np.ndarray] = None,
    voicing_dsp: Optional[np.ndarray] = None,
    gender_dsp: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Apply physical glottal & vocal-tract post-vocoder DSP with bit-exact neutral passthrough."""
    arr_in = np.asarray(waveform)
    if arr_in.size == 0:
        return arr_in

    def _is_active(curve: Optional[np.ndarray], neutral: float) -> bool:
        if curve is None:
            return False
        c = np.asarray(curve, dtype=np.float64).reshape(-1)
        if c.size == 0:
            return False
        return bool(np.any(np.abs(np.nan_to_num(c, nan=neutral) - neutral) > _NEUTRAL_EPS))

    has_dyn = _is_active(dynamics_db, 0.0)
    has_growl = _is_active(growl, 0.0)
    has_tension = _is_active(tension_dsp, 0.0)
    has_breath = _is_active(breathiness_dsp, 0.0)
    has_voicing = _is_active(voicing_dsp, 1.0)
    has_gender = _is_active(gender_dsp, 0.0)

    # Zero-coloration rule: 100% bit-exact passthrough when every DSP control is neutral
    if not (has_dyn or has_growl or has_tension or has_breath or has_voicing or has_gender):
        return waveform

    orig_dtype = arr_in.dtype
    y = np.nan_to_num(arr_in.astype(np.float64).reshape(-1), nan=0.0, posinf=1.0, neginf=-1.0)
    n = y.size
    sr = max(8000, int(sample_rate))
    _ = hop_size  # accepted for API symmetry; upsampling aligns exact length n

    growl_s = _upsample_curve(np.asarray(growl), n, default_value=0.0, lo=0.0, hi=1.0) if has_growl else None
    tension_s = _upsample_curve(np.asarray(tension_dsp), n, default_value=0.0, lo=-1.0, hi=1.0) if has_tension else None
    breath_s = _upsample_curve(np.asarray(breathiness_dsp), n, default_value=0.0, lo=-1.0, hi=1.0) if has_breath else None
    voicing_s = _upsample_curve(np.asarray(voicing_dsp), n, default_value=1.0, lo=0.0, hi=1.0) if has_voicing else None
    gender_s = _upsample_curve(np.asarray(gender_dsp), n, default_value=0.0, lo=-1.0, hi=1.0) if has_gender else None

    # 1. Glottal false-vocal-fold growl stage (time-domain F0-locked nonlinear modulation)
    if growl_s is not None:
        if f0_hz is not None:
            f0_s = _upsample_curve(np.asarray(f0_hz), n, default_value=0.0, lo=0.0, hi=4000.0)
        else:
            f0_s = np.zeros((n,), dtype=np.float64)
        y = _apply_growl_glottal_stage(y, sr, f0_s, growl_s)

    # 2. Spectral vocal-tract & presence stage (formant shift, tilt, breath, whisper, growl presence)
    if (
        (tension_s is not None)
        or (breath_s is not None)
        or (voicing_s is not None)
        or (gender_s is not None)
        or (growl_s is not None)
    ):
        y = _stft_ola_spectral_pass(
            y,
            sr,
            tension=tension_s,
            breathiness=breath_s,
            voicing=voicing_s,
            gender=gender_s,
            growl_presence=growl_s,
        )

    # 3. Sample-accurate dynamics gain envelope (-24 to +12 dB)
    if has_dyn and dynamics_db is not None:
        db_s = _upsample_curve(np.asarray(dynamics_db), n, default_value=0.0, lo=-24.0, hi=12.0)
        y = y * np.power(10.0, db_s / 20.0)

    # 4. Clip-free soft limiter above 0.94
    y = _soft_limit_waveform(y)
    return y.astype(orig_dtype if np.issubdtype(orig_dtype, np.floating) else np.float32, copy=False)
