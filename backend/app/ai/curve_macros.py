"""Deterministic vocal expression curve macros for PCHIP pitch points and 13-channel curves."""

from __future__ import annotations

import math
import uuid
from typing import Any, Literal, Optional, Sequence

import numpy as np

from app.audio.expression_curves import (
    CURVE_CHANNEL_SPECS,
    evaluate_control_points,
    evaluate_freehand_curve,
)
from app.core.models import (
    MAX_CURVE_POINTS_PER_CHANNEL,
    MAX_PITCH_CONTROL_POINTS,
    CurvePoint,
    NoteItem,
    PitchControlPoint,
    TrackParams,
)

_MAX_TICK = 1_000_000_000
_PITCH_OFFSET_MIN = -1200.0
_PITCH_OFFSET_MAX = 1200.0
_PITCH_ABS_MIN = 2400.0
_PITCH_ABS_MAX = 10800.0


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def _clamp_tick(tick: int | float) -> int:
    return max(0, min(_MAX_TICK, int(round(tick))))


def _validate_channel(channel: str) -> dict[str, float]:
    spec = CURVE_CHANNEL_SPECS.get(channel)
    if spec is None:
        valid = ", ".join(sorted(CURVE_CHANNEL_SPECS.keys()))
        raise ValueError(f"不支持的曲线通道 '{channel}'，合法通道: {valid}")
    return spec


def _make_pitch_point(
    tick: int,
    value: float,
    *,
    pitch_mode: Literal["offset", "absolute"] = "offset",
    interp: Literal["pchip", "linear", "ease"] = "pchip",
) -> PitchControlPoint:
    lo = _PITCH_ABS_MIN if pitch_mode == "absolute" else _PITCH_OFFSET_MIN
    hi = _PITCH_ABS_MAX if pitch_mode == "absolute" else _PITCH_OFFSET_MAX
    return PitchControlPoint(
        id=f"pp_{uuid.uuid4().hex[:10]}",
        tick=_clamp_tick(tick),
        value=round(_clamp(value, lo, hi), 3),
        interp=interp,
    )


def _decimate_sorted_points(points: list[Any], limit: int) -> list[Any]:
    if len(points) <= limit:
        return points
    if limit <= 2:
        return [points[0], points[-1]][:limit]
    indices = np.linspace(0, len(points) - 1, limit, dtype=np.int64)
    dedup_idx: list[int] = []
    last = -1
    for idx in indices.tolist():
        if idx != last:
            dedup_idx.append(idx)
            last = idx
    return [points[i] for i in dedup_idx]


def _merge_pitch_points_in_range(
    existing: Sequence[PitchControlPoint],
    new_points: Sequence[PitchControlPoint],
    start_tick: int,
    end_tick: int,
    *,
    replace_existing_in_range: bool = True,
) -> list[PitchControlPoint]:
    """Merge new PCHIP pitch points into [start_tick, end_tick] without altering outside points."""
    s_tick = _clamp_tick(start_tick)
    e_tick = max(s_tick, _clamp_tick(end_tick))

    kept: list[PitchControlPoint] = []
    for pt in existing:
        if replace_existing_in_range and s_tick <= pt.tick <= e_tick:
            continue
        kept.append(pt.model_copy(deep=True))

    by_tick: dict[int, PitchControlPoint] = {pt.tick: pt for pt in kept}
    for pt in new_points:
        by_tick[pt.tick] = pt.model_copy(deep=True)

    merged = [by_tick[t] for t in sorted(by_tick.keys())]
    return _decimate_sorted_points(merged, MAX_PITCH_CONTROL_POINTS)


def _merge_curve_points_in_range(
    existing: Sequence[CurvePoint],
    new_points: Sequence[CurvePoint],
    channel: str,
    start_tick: int,
    end_tick: int,
    *,
    boundary_pad_ticks: int = 10,
) -> list[CurvePoint]:
    """Safely splice new curve points into [start_tick, end_tick], isolating neighbors outside the range."""
    spec = _validate_channel(channel)
    lo, hi, default_val = spec["min"], spec["max"], spec["default"]
    s_tick = _clamp_tick(start_tick)
    e_tick = max(s_tick, _clamp_tick(end_tick))
    pad = max(1, int(boundary_pad_ticks))

    outside_left: list[CurvePoint] = []
    outside_right: list[CurvePoint] = []
    for pt in existing:
        if pt.tick < s_tick:
            outside_left.append(CurvePoint(tick=pt.tick, value=_clamp(pt.value, lo, hi)))
        elif pt.tick > e_tick:
            outside_right.append(CurvePoint(tick=pt.tick, value=_clamp(pt.value, lo, hi)))

    outside_left.sort(key=lambda p: p.tick)
    outside_right.sort(key=lambda p: p.tick)

    cleaned_new: list[CurvePoint] = []
    for pt in new_points:
        if math.isfinite(pt.value):
            cleaned_new.append(
                CurvePoint(tick=_clamp_tick(pt.tick), value=round(_clamp(pt.value, lo, hi), 4))
            )
    cleaned_new.sort(key=lambda p: p.tick)

    # Insert isolation anchors on boundaries if neighboring outside points exist,
    # preventing linear interpolation from bleeding across untouched gaps.
    anchors: list[CurvePoint] = []
    if outside_left and cleaned_new:
        left_anchor_tick = max(outside_left[-1].tick + 1, s_tick - pad)
        if left_anchor_tick < cleaned_new[0].tick:
            if existing:
                outside_mode: Literal["default", "hold"] = (
                    "hold" if channel == "pitch_abs" else "default"
                )
                prev_val = float(
                    evaluate_freehand_curve(
                        existing,
                        [left_anchor_tick],
                        default_val,
                        lo,
                        hi,
                        outside_mode=outside_mode,
                    )[0]
                )
            else:
                prev_val = default_val
            anchors.append(CurvePoint(tick=left_anchor_tick, value=round(_clamp(prev_val, lo, hi), 4)))

    if outside_right and cleaned_new:
        right_anchor_tick = min(outside_right[0].tick - 1, e_tick + pad)
        if right_anchor_tick > cleaned_new[-1].tick:
            if existing:
                outside_mode = "hold" if channel == "pitch_abs" else "default"
                next_val = float(
                    evaluate_freehand_curve(
                        existing,
                        [right_anchor_tick],
                        default_val,
                        lo,
                        hi,
                        outside_mode=outside_mode,
                    )[0]
                )
            else:
                next_val = default_val
            anchors.append(CurvePoint(tick=right_anchor_tick, value=round(_clamp(next_val, lo, hi), 4)))

    by_tick: dict[int, CurvePoint] = {}
    for pt in outside_left:
        by_tick[pt.tick] = pt
    for pt in anchors:
        by_tick[pt.tick] = pt
    for pt in cleaned_new:
        by_tick[pt.tick] = pt
    for pt in outside_right:
        by_tick[pt.tick] = pt

    merged = [by_tick[t] for t in sorted(by_tick.keys())]
    return _decimate_sorted_points(merged, MAX_CURVE_POINTS_PER_CHANNEL)


def _clone_params(params: Optional[TrackParams]) -> TrackParams:
    return params.model_copy(deep=True) if params is not None else TrackParams()


def _sorted_notes(notes: Sequence[NoteItem]) -> list[NoteItem]:
    return sorted(notes, key=lambda n: (n.start_pos, n.key_number))


def scoop(
    params: Optional[TrackParams],
    notes: Sequence[NoteItem],
    *,
    cents: float = -180.0,
    duration_ratio: float = 0.28,
    max_duration_ticks: int = 180,
    pre_ticks: int = 25,
    interp: Literal["pchip", "linear", "ease"] = "pchip",
) -> tuple[TrackParams, dict[str, Any]]:
    """Apply smooth incoming pitch scoop (upward when cents < 0, downward when cents > 0) to notes."""
    out = _clone_params(params)
    ordered = _sorted_notes(notes)
    if not ordered:
        return out, {"gesture": "scoop", "applied_notes": 0, "added_points": 0}

    cents_clamped = _clamp(cents, -900.0, 900.0)
    ratio = _clamp(duration_ratio, 0.05, 0.75)
    max_dur = max(20, min(960, int(max_duration_ticks)))
    pre = max(0, min(120, int(pre_ticks)))
    mode = out.pitch_mode

    added_total = 0
    range_lo = ordered[0].start_pos
    range_hi = ordered[0].start_pos + ordered[0].length

    for idx, note in enumerate(ordered):
        if note.length <= 15:
            continue
        base = float(note.key_number * 100.0) if mode == "absolute" else 0.0
        dur = max(15, min(max_dur, int(round(note.length * ratio))))
        dur = min(dur, max(15, note.length - 10))

        prev_end = (
            ordered[idx - 1].start_pos + ordered[idx - 1].length if idx > 0 else 0
        )
        eff_pre = pre
        if idx > 0:
            avail_gap = max(0, note.start_pos - prev_end)
            eff_pre = min(pre, max(0, avail_gap - 5))

        t_onset = note.start_pos
        t_start = max(0, t_onset - eff_pre)
        t_mid = t_onset + max(5, int(round(dur * 0.45)))
        t_settle = t_onset + dur
        t_hold = min(note.start_pos + note.length - 5, t_settle + min(45, max(10, note.length // 6)))

        pts: list[PitchControlPoint] = []
        if eff_pre >= 5 and t_start < t_onset:
            pts.append(_make_pitch_point(t_start, base + cents_clamped, pitch_mode=mode, interp=interp))
            pts.append(
                _make_pitch_point(t_onset, base + cents_clamped * 0.82, pitch_mode=mode, interp=interp)
            )
        else:
            pts.append(_make_pitch_point(t_onset, base + cents_clamped, pitch_mode=mode, interp=interp))

        if t_mid < t_settle:
            pts.append(
                _make_pitch_point(t_mid, base + cents_clamped * 0.25, pitch_mode=mode, interp=interp)
            )
        pts.append(_make_pitch_point(t_settle, base, pitch_mode=mode, interp=interp))
        if t_hold > t_settle:
            pts.append(_make_pitch_point(t_hold, base, pitch_mode=mode, interp=interp))

        seg_lo = t_start
        seg_hi = max(t_settle, t_hold)
        out.pitch_points = _merge_pitch_points_in_range(out.pitch_points, pts, seg_lo, seg_hi)
        added_total += len(pts)
        range_lo = min(range_lo, seg_lo)
        range_hi = max(range_hi, seg_hi)

    return out, {
        "gesture": "scoop",
        "applied_notes": len(ordered),
        "added_points": added_total,
        "cents": cents_clamped,
        "range_ticks": [range_lo, range_hi],
    }


def fall(
    params: Optional[TrackParams],
    notes: Sequence[NoteItem],
    *,
    cents: float = -220.0,
    duration_ratio: float = 0.30,
    max_duration_ticks: int = 220,
    interp: Literal["pchip", "linear", "ease"] = "pchip",
) -> tuple[TrackParams, dict[str, Any]]:
    """Apply vocal tail pitch fall (cents < 0) or upward tail flick (cents > 0)."""
    out = _clone_params(params)
    ordered = _sorted_notes(notes)
    if not ordered:
        return out, {"gesture": "fall", "applied_notes": 0, "added_points": 0}

    cents_clamped = _clamp(cents, -900.0, 900.0)
    ratio = _clamp(duration_ratio, 0.05, 0.75)
    max_dur = max(20, min(960, int(max_duration_ticks)))
    mode = out.pitch_mode

    added_total = 0
    range_lo = ordered[0].start_pos
    range_hi = ordered[0].start_pos + ordered[0].length

    for idx, note in enumerate(ordered):
        if note.length <= 20:
            continue
        base = float(note.key_number * 100.0) if mode == "absolute" else 0.0
        dur = max(15, min(max_dur, int(round(note.length * ratio))))
        dur = min(dur, max(15, note.length - 10))
        t_end = note.start_pos + note.length
        t_fall_start = max(note.start_pos + 5, t_end - dur)
        t_guard = max(note.start_pos, t_fall_start - min(40, max(10, note.length // 6)))
        t_mid = t_fall_start + max(5, int(round((t_end - t_fall_start) * 0.55)))

        pts: list[PitchControlPoint] = []
        if t_guard < t_fall_start:
            pts.append(_make_pitch_point(t_guard, base, pitch_mode=mode, interp=interp))
        pts.append(_make_pitch_point(t_fall_start, base, pitch_mode=mode, interp=interp))
        if t_mid < t_end:
            pts.append(
                _make_pitch_point(t_mid, base + cents_clamped * 0.35, pitch_mode=mode, interp=interp)
            )
        pts.append(_make_pitch_point(t_end, base + cents_clamped, pitch_mode=mode, interp=interp))

        seg_hi = t_end
        if mode == "offset":
            next_start = ordered[idx + 1].start_pos if idx + 1 < len(ordered) else t_end + 40
            ret_gap = min(25, max(5, (next_start - t_end) // 2)) if next_start > t_end else 5
            t_return = t_end + ret_gap
            pts.append(_make_pitch_point(t_return, 0.0, pitch_mode=mode, interp=interp))
            seg_hi = t_return

        out.pitch_points = _merge_pitch_points_in_range(out.pitch_points, pts, t_guard, seg_hi)
        added_total += len(pts)
        range_lo = min(range_lo, t_guard)
        range_hi = max(range_hi, seg_hi)

    return out, {
        "gesture": "fall",
        "applied_notes": len(ordered),
        "added_points": added_total,
        "cents": cents_clamped,
        "range_ticks": [range_lo, range_hi],
    }


def portamento(
    params: Optional[TrackParams],
    notes: Sequence[NoteItem],
    *,
    transition_ticks: int = 110,
    pre_ratio: float = 0.45,
    max_gap_ticks: int = 240,
    interp: Literal["pchip", "linear", "ease"] = "pchip",
) -> tuple[TrackParams, dict[str, Any]]:
    """Create smooth pitch transitions across consecutive notes with different MIDI keys."""
    out = _clone_params(params)
    ordered = _sorted_notes(notes)
    if len(ordered) < 2:
        return out, {"gesture": "portamento", "applied_transitions": 0, "added_points": 0}

    trans = max(20, min(600, int(transition_ticks)))
    pre_r = _clamp(pre_ratio, 0.1, 0.85)
    max_gap = max(0, int(max_gap_ticks))
    mode = out.pitch_mode

    transitions = 0
    added_total = 0
    range_lo: Optional[int] = None
    range_hi: Optional[int] = None

    for i in range(len(ordered) - 1):
        prev_n = ordered[i]
        next_n = ordered[i + 1]
        if prev_n.key_number == next_n.key_number:
            continue
        prev_end = prev_n.start_pos + prev_n.length
        gap = next_n.start_pos - prev_end
        if gap > max_gap or gap < -prev_n.length:
            continue

        delta_cents = float((next_n.key_number - prev_n.key_number) * 100.0)
        pre_len = max(10, min(int(round(trans * pre_r)), max(10, prev_n.length // 2)))
        post_len = max(10, min(int(round(trans * (1.0 - pre_r))), max(10, next_n.length // 2)))

        t_a = max(prev_n.start_pos + 5, prev_end - pre_len)
        t_b = prev_end
        t_c = next_n.start_pos
        t_d = min(next_n.start_pos + next_n.length - 5, next_n.start_pos + post_len)
        if t_d <= t_c:
            t_d = next_n.start_pos + max(10, next_n.length // 2)

        pts: list[PitchControlPoint] = []
        if mode == "absolute":
            p0 = float(prev_n.key_number * 100.0)
            p1 = float(next_n.key_number * 100.0)
            pts.append(_make_pitch_point(t_a, p0, pitch_mode="absolute", interp=interp))
            pts.append(
                _make_pitch_point(t_b, p0 + delta_cents * 0.38, pitch_mode="absolute", interp=interp)
            )
            if t_c > t_b:
                pts.append(
                    _make_pitch_point(t_c, p0 + delta_cents * 0.62, pitch_mode="absolute", interp=interp)
                )
            pts.append(_make_pitch_point(t_d, p1, pitch_mode="absolute", interp=interp))
        else:
            # Offset mode: bend prev_n tail partway toward next_n, then meet at next_n onset and glide to 0.
            tail_offset = _clamp(delta_cents * 0.35, -1000.0, 1000.0)
            onset_offset = _clamp(-delta_cents * 0.55, -1000.0, 1000.0)
            pts.append(_make_pitch_point(t_a, 0.0, pitch_mode="offset", interp=interp))
            if t_b < t_c:
                pts.append(_make_pitch_point(t_b, tail_offset, pitch_mode="offset", interp=interp))
                pts.append(_make_pitch_point(t_c, onset_offset, pitch_mode="offset", interp=interp))
            else:
                # Immediately contiguous notes: keep t_b slightly before onset so step aligns cleanly
                t_before = max(t_a + 1, t_c - 4)
                if t_before < t_c:
                    pts.append(_make_pitch_point(t_before, tail_offset, pitch_mode="offset", interp=interp))
                pts.append(_make_pitch_point(t_c, onset_offset, pitch_mode="offset", interp=interp))
            pts.append(_make_pitch_point(t_d, 0.0, pitch_mode="offset", interp=interp))

        out.pitch_points = _merge_pitch_points_in_range(out.pitch_points, pts, t_a, t_d)
        transitions += 1
        added_total += len(pts)
        range_lo = t_a if range_lo is None else min(range_lo, t_a)
        range_hi = t_d if range_hi is None else max(range_hi, t_d)

    return out, {
        "gesture": "portamento",
        "applied_transitions": transitions,
        "added_points": added_total,
        "range_ticks": [range_lo, range_hi] if range_lo is not None and range_hi is not None else None,
    }


def vibrato_ramp(
    params: Optional[TrackParams],
    notes: Sequence[NoteItem],
    *,
    depth_cents: float = 55.0,
    rate_hz: float = 5.6,
    start_rate_hz: Optional[float] = None,
    delay_ratio: float = 0.25,
    fade_in_ratio: float = 0.35,
    fade_out_ratio: float = 0.12,
    min_note_ticks: int = 180,
    step_ticks: int = 20,
) -> tuple[TrackParams, dict[str, Any]]:
    """Shape progressive vibrato on sustained notes via vibrato_depth and vibrato_rate channels."""
    out = _clone_params(params)
    ordered = _sorted_notes(notes)
    if not ordered:
        return out, {"gesture": "vibrato_ramp", "applied_notes": 0}

    depth_spec = CURVE_CHANNEL_SPECS["vibrato_depth"]
    rate_spec = CURVE_CHANNEL_SPECS["vibrato_rate"]
    target_depth = _clamp(depth_cents, depth_spec["min"], depth_spec["max"])
    target_rate = _clamp(rate_hz, rate_spec["min"], rate_spec["max"])
    init_rate = _clamp(
        start_rate_hz if start_rate_hz is not None else target_rate * 0.88,
        rate_spec["min"],
        rate_spec["max"],
    )
    d_ratio = _clamp(delay_ratio, 0.0, 0.7)
    fi_ratio = _clamp(fade_in_ratio, 0.05, 0.8)
    fo_ratio = _clamp(fade_out_ratio, 0.0, 0.4)
    min_len = max(60, int(min_note_ticks))
    step = max(5, min(120, int(step_ticks)))

    depth_curve = list(out.curves.get("vibrato_depth", []))
    rate_curve = list(out.curves.get("vibrato_rate", []))

    applied = 0
    range_lo: Optional[int] = None
    range_hi: Optional[int] = None

    for note in ordered:
        if note.length < min_len:
            continue
        t0 = note.start_pos
        t1 = note.start_pos + note.length
        ticks = list(range(t0, t1, step))
        if not ticks or ticks[-1] != t1:
            ticks.append(t1)

        depth_pts: list[CurvePoint] = []
        rate_pts: list[CurvePoint] = []
        t_delay_end = t0 + note.length * d_ratio
        t_fade_in_end = min(float(t1), t_delay_end + note.length * fi_ratio)
        t_fade_out_start = max(t_fade_in_end, t1 - note.length * fo_ratio)

        for t in ticks:
            tf = float(t)
            if tf <= t_delay_end:
                env = 0.0
                prog = 0.0
            elif tf < t_fade_in_end and t_fade_in_end > t_delay_end:
                u = (tf - t_delay_end) / (t_fade_in_end - t_delay_end)
                env = 0.5 * (1.0 - math.cos(math.pi * u))
                prog = u
            elif tf > t_fade_out_start and t1 > t_fade_out_start:
                u = (tf - t_fade_out_start) / (t1 - t_fade_out_start)
                env = 0.5 * (1.0 + math.cos(math.pi * u))
                prog = 1.0
            else:
                env = 1.0
                prog = 1.0

            d_val = target_depth * env
            r_val = init_rate + (target_rate - init_rate) * prog
            depth_pts.append(CurvePoint(tick=t, value=round(d_val, 3)))
            rate_pts.append(CurvePoint(tick=t, value=round(r_val, 3)))

        # Reset immediately after note end so vibrato does not bleed into following notes
        depth_pts.append(CurvePoint(tick=t1 + 5, value=0.0))
        rate_pts.append(CurvePoint(tick=t1 + 5, value=rate_spec["default"]))

        depth_curve = _merge_curve_points_in_range(depth_curve, depth_pts, "vibrato_depth", t0, t1 + 5)
        rate_curve = _merge_curve_points_in_range(rate_curve, rate_pts, "vibrato_rate", t0, t1 + 5)
        applied += 1
        range_lo = t0 if range_lo is None else min(range_lo, t0)
        range_hi = (t1 + 5) if range_hi is None else max(range_hi, t1 + 5)

    out.curves["vibrato_depth"] = depth_curve
    out.curves["vibrato_rate"] = rate_curve
    return out, {
        "gesture": "vibrato_ramp",
        "applied_notes": applied,
        "skipped_short_notes": len(ordered) - applied,
        "depth_cents": target_depth,
        "rate_hz": target_rate,
        "range_ticks": [range_lo, range_hi] if range_lo is not None and range_hi is not None else None,
    }


def breathy_release(
    params: Optional[TrackParams],
    notes: Sequence[NoteItem],
    *,
    breathiness_peak: float = 0.65,
    dynamics_drop_db: float = -7.5,
    start_ratio: float = 0.50,
    voicing_drop: float = 0.0,
    step_ticks: int = 20,
) -> tuple[TrackParams, dict[str, Any]]:
    """Create airy phrase release: rising breathiness + soft dynamics decrescendo on note tails."""
    out = _clone_params(params)
    ordered = _sorted_notes(notes)
    if not ordered:
        return out, {"gesture": "breathy_release", "applied_notes": 0}

    b_spec = CURVE_CHANNEL_SPECS["breathiness"]
    d_spec = CURVE_CHANNEL_SPECS["dynamics"]
    v_spec = CURVE_CHANNEL_SPECS["voicing"]

    b_peak = _clamp(breathiness_peak, b_spec["min"], b_spec["max"])
    d_drop = _clamp(dynamics_drop_db, d_spec["min"], d_spec["max"])
    v_drop = _clamp(voicing_drop, 0.0, 0.85)
    s_ratio = _clamp(start_ratio, 0.1, 0.85)
    step = max(5, min(120, int(step_ticks)))

    b_curve = list(out.curves.get("breathiness", []))
    d_curve = list(out.curves.get("dynamics", []))
    v_curve = list(out.curves.get("voicing", []))

    applied = 0
    range_lo: Optional[int] = None
    range_hi: Optional[int] = None

    for note in ordered:
        if note.length < 30:
            continue
        t_start = note.start_pos + int(round(note.length * s_ratio))
        t_end = note.start_pos + note.length
        if t_end <= t_start:
            continue
        ticks = list(range(t_start, t_end, step))
        if not ticks or ticks[-1] != t_end:
            ticks.append(t_end)

        b_pts: list[CurvePoint] = []
        d_pts: list[CurvePoint] = []
        v_pts: list[CurvePoint] = []
        span = float(max(1, t_end - t_start))

        for t in ticks:
            u = _clamp((t - t_start) / span, 0.0, 1.0)
            ease = 0.5 * (1.0 - math.cos(math.pi * u))
            b_pts.append(CurvePoint(tick=t, value=round(b_spec["default"] + b_peak * ease, 4)))
            d_pts.append(CurvePoint(tick=t, value=round(d_spec["default"] + d_drop * ease, 4)))
            if v_drop > 1e-4:
                v_pts.append(CurvePoint(tick=t, value=round(v_spec["default"] - v_drop * ease, 4)))

        t_reset = t_end + 8
        b_pts.append(CurvePoint(tick=t_reset, value=b_spec["default"]))
        d_pts.append(CurvePoint(tick=t_reset, value=d_spec["default"]))
        b_curve = _merge_curve_points_in_range(b_curve, b_pts, "breathiness", t_start, t_reset)
        d_curve = _merge_curve_points_in_range(d_curve, d_pts, "dynamics", t_start, t_reset)

        if v_drop > 1e-4:
            v_pts.append(CurvePoint(tick=t_reset, value=v_spec["default"]))
            v_curve = _merge_curve_points_in_range(v_curve, v_pts, "voicing", t_start, t_reset)

        applied += 1
        range_lo = t_start if range_lo is None else min(range_lo, t_start)
        range_hi = t_reset if range_hi is None else max(range_hi, t_reset)

    out.curves["breathiness"] = b_curve
    out.curves["dynamics"] = d_curve
    if v_drop > 1e-4:
        out.curves["voicing"] = v_curve

    return out, {
        "gesture": "breathy_release",
        "applied_notes": applied,
        "breathiness_peak": b_peak,
        "dynamics_drop_db": d_drop,
        "range_ticks": [range_lo, range_hi] if range_lo is not None and range_hi is not None else None,
    }


def tension_push(
    params: Optional[TrackParams],
    notes: Sequence[NoteItem],
    *,
    tension_peak: float = 0.55,
    expr_peak: float = 1.35,
    dynamics_boost_db: float = 2.5,
    attack_ratio: float = 0.22,
    release_ratio: float = 0.18,
    per_note: bool = False,
    step_ticks: int = 25,
) -> tuple[TrackParams, dict[str, Any]]:
    """Build tension, expression, and dynamics lift for high notes or chorus climaxes."""
    out = _clone_params(params)
    ordered = _sorted_notes(notes)
    if not ordered:
        return out, {"gesture": "tension_push", "applied_spans": 0}

    t_spec = CURVE_CHANNEL_SPECS["tension"]
    e_spec = CURVE_CHANNEL_SPECS["expr"]
    d_spec = CURVE_CHANNEL_SPECS["dynamics"]

    t_peak = _clamp(tension_peak, t_spec["min"], t_spec["max"])
    e_peak = _clamp(expr_peak, e_spec["min"], e_spec["max"])
    d_peak = _clamp(dynamics_boost_db, d_spec["min"], d_spec["max"])
    att = _clamp(attack_ratio, 0.05, 0.5)
    rel = _clamp(release_ratio, 0.05, 0.5)
    step = max(5, min(120, int(step_ticks)))

    spans: list[tuple[int, int]] = (
        [(n.start_pos, n.start_pos + n.length) for n in ordered if n.length >= 20]
        if per_note or len(ordered) == 1
        else [(ordered[0].start_pos, max(n.start_pos + n.length for n in ordered))]
    )

    t_curve = list(out.curves.get("tension", []))
    e_curve = list(out.curves.get("expr", []))
    d_curve = list(out.curves.get("dynamics", []))

    range_lo: Optional[int] = None
    range_hi: Optional[int] = None

    for s0, s1 in spans:
        length = s1 - s0
        if length <= 10:
            continue
        ticks = list(range(s0, s1, step))
        if not ticks or ticks[-1] != s1:
            ticks.append(s1)

        t_att_end = s0 + length * att
        t_rel_start = max(t_att_end, s1 - length * rel)

        t_pts: list[CurvePoint] = []
        e_pts: list[CurvePoint] = []
        d_pts: list[CurvePoint] = []

        for tick in ticks:
            tf = float(tick)
            if tf < t_att_end and t_att_end > s0:
                u = (tf - s0) / (t_att_end - s0)
                env = 0.5 * (1.0 - math.cos(math.pi * u))
            elif tf > t_rel_start and s1 > t_rel_start:
                u = (tf - t_rel_start) / (s1 - t_rel_start)
                env = 0.5 * (1.0 + math.cos(math.pi * u))
            else:
                env = 1.0

            t_pts.append(CurvePoint(tick=tick, value=round(t_spec["default"] + (t_peak - t_spec["default"]) * env, 4)))
            e_pts.append(CurvePoint(tick=tick, value=round(e_spec["default"] + (e_peak - e_spec["default"]) * env, 4)))
            d_pts.append(CurvePoint(tick=tick, value=round(d_spec["default"] + (d_peak - d_spec["default"]) * env, 4)))

        t_reset = s1 + 10
        t_pts.append(CurvePoint(tick=t_reset, value=t_spec["default"]))
        e_pts.append(CurvePoint(tick=t_reset, value=e_spec["default"]))
        d_pts.append(CurvePoint(tick=t_reset, value=d_spec["default"]))

        t_curve = _merge_curve_points_in_range(t_curve, t_pts, "tension", s0, t_reset)
        e_curve = _merge_curve_points_in_range(e_curve, e_pts, "expr", s0, t_reset)
        d_curve = _merge_curve_points_in_range(d_curve, d_pts, "dynamics", s0, t_reset)

        range_lo = s0 if range_lo is None else min(range_lo, s0)
        range_hi = t_reset if range_hi is None else max(range_hi, t_reset)

    out.curves["tension"] = t_curve
    out.curves["expr"] = e_curve
    out.curves["dynamics"] = d_curve

    return out, {
        "gesture": "tension_push",
        "applied_spans": len(spans),
        "tension_peak": t_peak,
        "expr_peak": e_peak,
        "dynamics_boost_db": d_peak,
        "range_ticks": [range_lo, range_hi] if range_lo is not None and range_hi is not None else None,
    }


def draw_curve_keyframes(
    params: Optional[TrackParams],
    channel: str,
    keyframes: Sequence[tuple[int, float] | list[Any] | dict[str, Any]],
    *,
    interpolation: Literal["linear", "smooth", "step"] = "smooth",
    step_ticks: int = 20,
) -> tuple[TrackParams, dict[str, Any]]:
    """Write keyframes into any valid curve channel with linear, smooth PCHIP, or step interpolation."""
    spec = _validate_channel(channel)
    lo, hi = spec["min"], spec["max"]
    out = _clone_params(params)

    parsed: list[tuple[int, float]] = []
    for item in keyframes:
        if isinstance(item, dict):
            t = item.get("tick")
            v = item.get("value")
        elif isinstance(item, (tuple, list)) and len(item) >= 2:
            t, v = item[0], item[1]
        else:
            raise ValueError("关键帧格式必须是 {tick, value} 或 [tick, value]")
        if isinstance(t, bool) or isinstance(v, bool) or t is None or v is None:
            raise ValueError("关键帧 tick 与 value 必须为有效数值")
        tf = float(t)
        vf = float(v)
        if not (math.isfinite(tf) and math.isfinite(vf)):
            raise ValueError("关键帧包含非法非有限数值")
        parsed.append((_clamp_tick(tf), _clamp(vf, lo, hi)))

    if not parsed:
        raise ValueError("keyframes 不能为空")

    # Sort and deduplicate by tick (keep last)
    by_t: dict[int, float] = {}
    for t, v in parsed:
        by_t[t] = v
    sorted_ticks = sorted(by_t.keys())
    clean_kf = [(t, by_t[t]) for t in sorted_ticks]

    s_tick = clean_kf[0][0]
    e_tick = clean_kf[-1][0]
    step = max(5, min(240, int(step_ticks)))

    if len(clean_kf) == 1 or s_tick == e_tick:
        sampled_pts = [CurvePoint(tick=s_tick, value=round(clean_kf[-1][1], 4))]
    elif interpolation == "linear":
        sampled_pts = [CurvePoint(tick=t, value=round(v, 4)) for t, v in clean_kf]
    elif interpolation == "step":
        sampled_pts = []
        for idx, (t, v) in enumerate(clean_kf):
            sampled_pts.append(CurvePoint(tick=t, value=round(v, 4)))
            if idx + 1 < len(clean_kf):
                next_t = clean_kf[idx + 1][0]
                if next_t - 1 > t:
                    sampled_pts.append(CurvePoint(tick=next_t - 1, value=round(v, 4)))
    else:
        # Smooth monotone-preserving PCHIP sampling across the keyframe span
        span = e_tick - s_tick
        eff_step = max(step, int(math.ceil(span / 1500.0)))
        sample_ticks = np.arange(s_tick, e_tick + 1, eff_step, dtype=np.int64)
        if sample_ticks.size == 0 or int(sample_ticks[-1]) < e_tick:
            sample_ticks = np.append(sample_ticks, np.int64(e_tick))
        # Ensure every explicit keyframe tick is included exactly
        sample_ticks = np.unique(
            np.concatenate([sample_ticks, np.asarray(sorted_ticks, dtype=np.int64)])
        )
        ctrl_pts = [{"tick": t, "value": v, "interp": "pchip"} for t, v in clean_kf]
        vals = evaluate_control_points(ctrl_pts, sample_ticks.astype(np.float64), mode="absolute")
        vals = np.clip(vals, lo, hi)
        sampled_pts = [
            CurvePoint(tick=int(t), value=round(float(v), 4))
            for t, v in zip(sample_ticks.tolist(), vals.tolist())
        ]

    existing = out.curves.get(channel, [])
    out.curves[channel] = _merge_curve_points_in_range(
        existing, sampled_pts, channel, s_tick, e_tick
    )
    return out, {
        "channel": channel,
        "interpolation": interpolation,
        "keyframe_count": len(clean_kf),
        "written_points": len(sampled_pts),
        "total_channel_points": len(out.curves[channel]),
        "range_ticks": [s_tick, e_tick],
    }


def smooth_curve_range(
    params: Optional[TrackParams],
    channel: str,
    start_tick: int,
    end_tick: int,
    *,
    strength: float = 0.5,
    window_ticks: int = 60,
    step_ticks: int = 20,
    method: Literal["gaussian", "moving_average"] = "gaussian",
) -> tuple[TrackParams, dict[str, Any]]:
    """Smooth a curve channel or PCHIP pitch_points inside [start_tick, end_tick]."""
    out = _clone_params(params)
    s_tick = _clamp_tick(start_tick)
    e_tick = _clamp_tick(end_tick)
    if e_tick <= s_tick:
        raise ValueError("平滑区间的 end_tick 必须大于 start_tick")

    alpha = _clamp(strength, 0.05, 1.0)
    win_ticks = max(10, min(960, int(window_ticks)))

    if channel == "pitch_points":
        pts = sorted(out.pitch_points, key=lambda p: p.tick)
        in_indices = [i for i, p in enumerate(pts) if s_tick <= p.tick <= e_tick]
        if len(in_indices) < 2:
            return out, {
                "channel": "pitch_points",
                "smoothed_points": 0,
                "range_ticks": [s_tick, e_tick],
            }
        lo = _PITCH_ABS_MIN if out.pitch_mode == "absolute" else _PITCH_OFFSET_MIN
        hi = _PITCH_ABS_MAX if out.pitch_mode == "absolute" else _PITCH_OFFSET_MAX
        sigma = max(1.0, win_ticks * 0.5)
        orig_vals = [p.value for p in pts]
        new_pts = [p.model_copy(deep=True) for p in pts]
        for idx in in_indices:
            t_i = pts[idx].tick
            w_sum = 0.0
            v_sum = 0.0
            for j, pj in enumerate(pts):
                dt = abs(pj.tick - t_i)
                if dt > win_ticks * 2.5:
                    continue
                if method == "moving_average":
                    if dt > win_ticks:
                        continue
                    w = 1.0
                else:
                    w = math.exp(-0.5 * (dt / sigma) ** 2)
                w_sum += w
                v_sum += w * orig_vals[j]
            if w_sum > 0.0:
                smoothed_v = v_sum / w_sum
                blended = orig_vals[idx] * (1.0 - alpha) + smoothed_v * alpha
                new_pts[idx].value = round(_clamp(blended, lo, hi), 3)
        out.pitch_points = new_pts
        return out, {
            "channel": "pitch_points",
            "method": method,
            "smoothed_points": len(in_indices),
            "range_ticks": [s_tick, e_tick],
        }

    spec = _validate_channel(channel)
    lo, hi, default_val = spec["min"], spec["max"], spec["default"]
    existing = out.curves.get(channel, [])
    if not existing:
        return out, {
            "channel": channel,
            "method": method,
            "smoothed_points": 0,
            "range_ticks": [s_tick, e_tick],
        }

    step = max(5, min(120, int(step_ticks)))
    span = e_tick - s_tick
    eff_step = max(step, int(math.ceil(span / 1500.0)))
    sample_ticks = np.arange(s_tick, e_tick + 1, eff_step, dtype=np.int64)
    if sample_ticks.size == 0 or int(sample_ticks[-1]) < e_tick:
        sample_ticks = np.append(sample_ticks, np.int64(e_tick))

    outside_mode: Literal["default", "hold"] = "hold" if channel == "pitch_abs" else "default"
    raw_vals = evaluate_freehand_curve(
        existing, sample_ticks.astype(np.float64), default_val, lo, hi, outside_mode=outside_mode
    )

    radius = max(1, int(round(win_ticks / float(eff_step))))
    if method == "moving_average":
        kernel = np.ones((2 * radius + 1,), dtype=np.float64)
    else:
        kx = np.arange(-radius, radius + 1, dtype=np.float64)
        sigma_samples = max(0.6, (win_ticks * 0.45) / float(eff_step))
        kernel = np.exp(-0.5 * (kx / sigma_samples) ** 2)
    kernel /= float(np.sum(kernel))

    padded = np.pad(raw_vals, (radius, radius), mode="edge")
    convolved = np.convolve(padded, kernel, mode="valid")
    blended = np.clip(raw_vals * (1.0 - alpha) + convolved * alpha, lo, hi)

    smoothed_pts = [
        CurvePoint(tick=int(t), value=round(float(v), 4))
        for t, v in zip(sample_ticks.tolist(), blended.tolist())
    ]
    out.curves[channel] = _merge_curve_points_in_range(
        existing, smoothed_pts, channel, s_tick, e_tick
    )
    return out, {
        "channel": channel,
        "method": method,
        "smoothed_points": len(smoothed_pts),
        "range_ticks": [s_tick, e_tick],
    }


def erase_curve_range(
    params: Optional[TrackParams],
    channel: str,
    start_tick: int,
    end_tick: int,
) -> tuple[TrackParams, dict[str, Any]]:
    """Erase pitch control points or expression curve values inside [start_tick, end_tick]."""
    out = _clone_params(params)
    s_tick = _clamp_tick(start_tick)
    e_tick = _clamp_tick(end_tick)
    if e_tick < s_tick:
        raise ValueError("擦除区间的 end_tick 不能小于 start_tick")

    removed_pitch = 0
    erased_channels: list[str] = []

    if channel in ("pitch_points", "all"):
        before_len = len(out.pitch_points)
        out.pitch_points = [p for p in out.pitch_points if not (s_tick <= p.tick <= e_tick)]
        removed_pitch = before_len - len(out.pitch_points)

    target_channels: list[str]
    if channel == "all":
        target_channels = list(out.curves.keys())
    elif channel == "pitch_points":
        target_channels = []
    else:
        _validate_channel(channel)
        target_channels = [channel]

    for ch in target_channels:
        spec = CURVE_CHANNEL_SPECS.get(ch)
        if spec is None:
            continue
        existing = out.curves.get(ch, [])
        if not existing:
            continue
        left = [p for p in existing if p.tick < s_tick]
        right = [p for p in existing if p.tick > e_tick]
        if not left and not right:
            out.curves.pop(ch, None)
            erased_channels.append(ch)
            continue
        # If both sides remain, place neutral-default endpoints inside [s_tick, e_tick]
        # so the erased gap resets cleanly to default instead of interpolating straight across.
        neutral_pts: list[CurvePoint] = []
        if left and right:
            default_v = spec["default"]
            neutral_pts.append(CurvePoint(tick=s_tick, value=default_v))
            if e_tick > s_tick:
                neutral_pts.append(CurvePoint(tick=e_tick, value=default_v))
        out.curves[ch] = _merge_curve_points_in_range(
            existing, neutral_pts, ch, s_tick, e_tick
        )
        erased_channels.append(ch)

    return out, {
        "channel": channel,
        "removed_pitch_points": removed_pitch,
        "erased_channels": erased_channels,
        "range_ticks": [s_tick, e_tick],
    }
