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
from app.i18n import t as _t

_MAX_TICK = 1_000_000_000
_PITCH_OFFSET_MIN = -1200.0
_PITCH_OFFSET_MAX = 1200.0
_PITCH_ABS_MIN = 2400.0
_PITCH_ABS_MAX = 10800.0


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def _clamp_tick(tick: int | float) -> int:
    return max(0, min(_MAX_TICK, int(round(tick))))


def _sample_span_ticks(
    start: int,
    end: int,
    step: int,
    extra: Sequence[int] = (),
    max_pts: int = 1500,
) -> list[int]:
    """Sample sorted ticks in [start, end] with a strict upper bound to prevent huge-span OOM."""
    s = _clamp_tick(start)
    e = max(s, _clamp_tick(end))
    if e == s:
        return [s]
    span = e - s
    base_step = max(1, int(step))
    budget = max(1, int(max_pts))
    eff_step = max(base_step, int(math.ceil(max(1, span) / float(budget))))
    tick_set = set(range(s, e, eff_step))
    tick_set.add(s)
    tick_set.add(e)
    for pt in extra:
        t = _clamp_tick(pt)
        if s <= t <= e:
            tick_set.add(t)
    return sorted(tick_set)


def _validate_channel(channel: str) -> dict[str, float]:
    spec = CURVE_CHANNEL_SPECS.get(channel)
    if spec is None:
        valid = ", ".join(sorted(CURVE_CHANNEL_SPECS.keys()))
        raise ValueError(_t("ai_tools.curve.unsupported_channel", channel=channel, valid=valid))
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
    per_note_max = min(1500, max(64, 4000 // max(1, len(ordered))))

    for note in ordered:
        if note.length < min_len:
            continue
        t0 = note.start_pos
        t1 = note.start_pos + note.length
        t_delay_end = t0 + note.length * d_ratio
        t_fade_in_end = min(float(t1), t_delay_end + note.length * fi_ratio)
        t_fade_out_start = max(t_fade_in_end, t1 - note.length * fo_ratio)
        ticks = _sample_span_ticks(
            t0,
            t1,
            step,
            extra=(t0, int(round(t_delay_end)), int(round(t_fade_in_end)), int(round(t_fade_out_start)), t1),
            max_pts=per_note_max,
        )

        depth_pts: list[CurvePoint] = []
        rate_pts: list[CurvePoint] = []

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
    per_note_max = min(1500, max(64, 4000 // max(1, len(ordered))))

    for note in ordered:
        if note.length < 30:
            continue
        t_start = note.start_pos + int(round(note.length * s_ratio))
        t_end = note.start_pos + note.length
        if t_end <= t_start:
            continue
        ticks = _sample_span_ticks(t_start, t_end, step, extra=(t_start, t_end), max_pts=per_note_max)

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
    per_span_max = min(1500, max(64, 4000 // max(1, len(spans))))

    for s0, s1 in spans:
        length = s1 - s0
        if length <= 10:
            continue
        t_att_end = s0 + length * att
        t_rel_start = max(t_att_end, s1 - length * rel)
        ticks = _sample_span_ticks(
            s0,
            s1,
            step,
            extra=(s0, int(round(t_att_end)), int(round(t_rel_start)), s1),
            max_pts=per_span_max,
        )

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


def falsetto_flip(
    params: Optional[TrackParams],
    notes: Sequence[NoteItem],
    *,
    breathiness_peak: float = 0.72,
    tension_drop: float = -0.45,
    dynamics_drop_db: float = -3.5,
    flip_ratio: float = 0.18,
    pitch_drift_cents: float = 35.0,
    step_ticks: int = 20,
    interp: Literal["pchip", "linear", "ease"] = "pchip",
) -> tuple[TrackParams, dict[str, Any]]:
    """Create airy falsetto flip: quick breathiness rise, tension relaxation, subtle dynamics dip, and soft pitch float."""
    out = _clone_params(params)
    ordered = _sorted_notes(notes)
    if not ordered:
        return out, {"gesture": "falsetto_flip", "applied_notes": 0}

    b_spec = CURVE_CHANNEL_SPECS["breathiness"]
    t_spec = CURVE_CHANNEL_SPECS["tension"]
    d_spec = CURVE_CHANNEL_SPECS["dynamics"]

    b_peak = _clamp(breathiness_peak, b_spec["min"], b_spec["max"])
    t_drop = _clamp(tension_drop, t_spec["min"], t_spec["max"])
    d_drop = _clamp(dynamics_drop_db, d_spec["min"], d_spec["max"])
    f_ratio = _clamp(flip_ratio, 0.0, 0.7)
    drift = _clamp(pitch_drift_cents, -200.0, 200.0)
    step = max(5, min(120, int(step_ticks)))
    mode = out.pitch_mode

    b_curve = list(out.curves.get("breathiness", []))
    t_curve = list(out.curves.get("tension", []))
    d_curve = list(out.curves.get("dynamics", []))

    applied = 0
    added_pitch_points = 0
    range_lo: Optional[int] = None
    range_hi: Optional[int] = None
    per_note_max = min(1500, max(64, 4000 // max(1, len(ordered))))

    for note in ordered:
        if note.length < 25:
            continue
        t0 = note.start_pos
        t1 = note.start_pos + note.length
        t_flip = min(t1 - 15, t0 + int(round(note.length * f_ratio)))
        if t_flip < t0:
            t_flip = t0
        span = t1 - t_flip
        if span < 15:
            continue

        rise_len = max(6, min(80, int(round(span * 0.22))))
        rel_len = max(5, min(40, int(round(span * 0.12))))
        t_rise_end = min(t1 - 4, t_flip + rise_len)
        t_rel_start = max(t_rise_end, t1 - rel_len)

        ticks = _sample_span_ticks(
            t_flip,
            t1,
            step,
            extra=(t_flip, t_rise_end, t_rel_start, t1),
            max_pts=per_note_max,
        )

        b_pts: list[CurvePoint] = []
        t_pts: list[CurvePoint] = []
        d_pts: list[CurvePoint] = []

        for tick in ticks:
            if tick <= t_flip or tick >= t1:
                env = 0.0
            elif tick < t_rise_end and t_rise_end > t_flip:
                u = (tick - t_flip) / float(t_rise_end - t_flip)
                env = 0.5 * (1.0 - math.cos(math.pi * u))
            elif tick > t_rel_start and t1 > t_rel_start:
                u = (tick - t_rel_start) / float(t1 - t_rel_start)
                env = 0.5 * (1.0 + math.cos(math.pi * u))
            else:
                env = 1.0

            b_pts.append(
                CurvePoint(
                    tick=tick,
                    value=round(_clamp(b_spec["default"] + (b_peak - b_spec["default"]) * env, b_spec["min"], b_spec["max"]), 4),
                )
            )
            t_pts.append(
                CurvePoint(
                    tick=tick,
                    value=round(_clamp(t_spec["default"] + (t_drop - t_spec["default"]) * env, t_spec["min"], t_spec["max"]), 4),
                )
            )
            d_pts.append(
                CurvePoint(
                    tick=tick,
                    value=round(_clamp(d_spec["default"] + (d_drop - d_spec["default"]) * env, d_spec["min"], d_spec["max"]), 4),
                )
            )

        b_curve = _merge_curve_points_in_range(b_curve, b_pts, "breathiness", t_flip, t1)
        t_curve = _merge_curve_points_in_range(t_curve, t_pts, "tension", t_flip, t1)
        d_curve = _merge_curve_points_in_range(d_curve, d_pts, "dynamics", t_flip, t1)

        # Sparse PCHIP pitch float at flip onset (3~4 anchor points)
        base = float(note.key_number * 100.0) if mode == "absolute" else 0.0
        p_pts: list[PitchControlPoint] = [
            _make_pitch_point(t_flip, base - drift * 0.4, pitch_mode=mode, interp=interp),
        ]
        if t_rise_end > t_flip:
            p_pts.append(_make_pitch_point(t_rise_end, base + drift, pitch_mode=mode, interp=interp))
        t_float_mid = t_rise_end + max(5, int(round((t1 - t_rise_end) * 0.45)))
        if t_rise_end < t_float_mid < t1:
            p_pts.append(_make_pitch_point(t_float_mid, base + drift * 0.25, pitch_mode=mode, interp=interp))
        p_pts.append(_make_pitch_point(t1, base, pitch_mode=mode, interp=interp))

        out.pitch_points = _merge_pitch_points_in_range(out.pitch_points, p_pts, t_flip, t1)
        added_pitch_points += len(p_pts)
        applied += 1
        range_lo = t_flip if range_lo is None else min(range_lo, t_flip)
        range_hi = t1 if range_hi is None else max(range_hi, t1)

    out.curves["breathiness"] = b_curve
    out.curves["tension"] = t_curve
    out.curves["dynamics"] = d_curve

    return out, {
        "gesture": "falsetto_flip",
        "applied_notes": applied,
        "added_pitch_points": added_pitch_points,
        "breathiness_peak": b_peak,
        "tension_drop": t_drop,
        "dynamics_drop_db": d_drop,
        "pitch_drift_cents": drift,
        "range_ticks": [range_lo, range_hi] if range_lo is not None and range_hi is not None else None,
    }


def sob_break(
    params: Optional[TrackParams],
    notes: Sequence[NoteItem],
    *,
    position_ratio: float = 0.15,
    dip_cents: float = -190.0,
    dynamics_dip_db: float = -8.5,
    breathiness_pulse: float = 0.60,
    break_ticks: int = 75,
    interp: Literal["pchip", "linear", "ease"] = "pchip",
) -> tuple[TrackParams, dict[str, Any]]:
    """Create emotional vocal sob/catch: crisp 1-2 frame pitch dip-and-rebound with dynamics drop and breath pulse."""
    out = _clone_params(params)
    ordered = _sorted_notes(notes)
    if not ordered:
        return out, {"gesture": "sob_break", "applied_notes": 0}

    d_spec = CURVE_CHANNEL_SPECS["dynamics"]
    b_spec = CURVE_CHANNEL_SPECS["breathiness"]

    pos_r = _clamp(position_ratio, 0.05, 0.75)
    dip_c = _clamp(dip_cents, -600.0, 600.0)
    d_dip = _clamp(dynamics_dip_db, d_spec["min"], 0.0)
    b_pulse = _clamp(breathiness_pulse, b_spec["min"], b_spec["max"])
    brk = max(25, min(240, int(break_ticks)))
    mode = out.pitch_mode

    d_curve = list(out.curves.get("dynamics", []))
    b_curve = list(out.curves.get("breathiness", []))

    applied = 0
    added_pitch_points = 0
    range_lo: Optional[int] = None
    range_hi: Optional[int] = None

    for note in ordered:
        if note.length < 36:
            continue
        t0 = note.start_pos
        t1 = note.start_pos + note.length
        dur = min(brk, max(24, int(round(note.length * 0.45))))
        t_center = t0 + int(round(note.length * pos_r))
        t_a = max(t0, t_center - dur // 3)
        t_b = min(t1, t_a + dur)
        if t_b - t_a < 20:
            t_a = t0
            t_b = min(t1, t0 + max(20, dur))
        span = t_b - t_a
        if span < 18:
            continue

        t_dip = t_a + max(5, int(round(span * 0.42)))
        t_rebound = t_a + max(10, int(round(span * 0.76)))
        if t_rebound <= t_dip:
            t_rebound = min(t_b - 2, t_dip + 4)

        base = float(note.key_number * 100.0) if mode == "absolute" else 0.0
        p_pts: list[PitchControlPoint] = [
            _make_pitch_point(t_a, base, pitch_mode=mode, interp=interp),
            _make_pitch_point(t_dip, base + dip_c, pitch_mode=mode, interp=interp),
        ]
        if t_dip < t_rebound < t_b:
            p_pts.append(_make_pitch_point(t_rebound, base - dip_c * 0.15, pitch_mode=mode, interp=interp))
        p_pts.append(_make_pitch_point(t_b, base, pitch_mode=mode, interp=interp))
        out.pitch_points = _merge_pitch_points_in_range(out.pitch_points, p_pts, t_a, t_b)

        d_pts: list[CurvePoint] = [
            CurvePoint(tick=t_a, value=d_spec["default"]),
            CurvePoint(tick=t_dip, value=round(_clamp(d_spec["default"] + d_dip, d_spec["min"], d_spec["max"]), 4)),
        ]
        b_pts: list[CurvePoint] = [
            CurvePoint(tick=t_a, value=b_spec["default"]),
            CurvePoint(tick=t_dip, value=round(_clamp(b_spec["default"] + b_pulse, b_spec["min"], b_spec["max"]), 4)),
        ]
        if t_dip < t_rebound < t_b:
            d_pts.append(
                CurvePoint(
                    tick=t_rebound,
                    value=round(_clamp(d_spec["default"] + d_dip * 0.25, d_spec["min"], d_spec["max"]), 4),
                )
            )
            b_pts.append(
                CurvePoint(
                    tick=t_rebound,
                    value=round(_clamp(b_spec["default"] + b_pulse * 0.35, b_spec["min"], b_spec["max"]), 4),
                )
            )
        d_pts.append(CurvePoint(tick=t_b, value=d_spec["default"]))
        b_pts.append(CurvePoint(tick=t_b, value=b_spec["default"]))

        d_curve = _merge_curve_points_in_range(d_curve, d_pts, "dynamics", t_a, t_b)
        b_curve = _merge_curve_points_in_range(b_curve, b_pts, "breathiness", t_a, t_b)

        added_pitch_points += len(p_pts)
        applied += 1
        range_lo = t_a if range_lo is None else min(range_lo, t_a)
        range_hi = t_b if range_hi is None else max(range_hi, t_b)

    out.curves["dynamics"] = d_curve
    out.curves["breathiness"] = b_curve

    return out, {
        "gesture": "sob_break",
        "applied_notes": applied,
        "added_pitch_points": added_pitch_points,
        "dip_cents": dip_c,
        "dynamics_dip_db": d_dip,
        "breathiness_pulse": b_pulse,
        "range_ticks": [range_lo, range_hi] if range_lo is not None and range_hi is not None else None,
    }


def growl_accent(
    params: Optional[TrackParams],
    notes: Sequence[NoteItem],
    *,
    growl_peak: float = 0.72,
    tension_peak: float = 0.65,
    dynamics_boost_db: float = 3.5,
    attack_ratio: float = 0.15,
    decay_ratio: float = 0.35,
    step_ticks: int = 20,
) -> tuple[TrackParams, dict[str, Any]]:
    """Apply gritty vocal growl accent combining growl surge, high tension, and dynamics punch."""
    out = _clone_params(params)
    ordered = _sorted_notes(notes)
    if not ordered:
        return out, {"gesture": "growl_accent", "applied_notes": 0}

    g_spec = CURVE_CHANNEL_SPECS["growl"]
    t_spec = CURVE_CHANNEL_SPECS["tension"]
    d_spec = CURVE_CHANNEL_SPECS["dynamics"]

    g_pk = _clamp(growl_peak, g_spec["min"], g_spec["max"])
    t_pk = _clamp(tension_peak, t_spec["min"], t_spec["max"])
    d_pk = _clamp(dynamics_boost_db, d_spec["min"], d_spec["max"])
    att = _clamp(attack_ratio, 0.05, 0.45)
    dec = _clamp(decay_ratio, 0.10, 0.70)
    step = max(5, min(120, int(step_ticks)))

    g_curve = list(out.curves.get("growl", []))
    t_curve = list(out.curves.get("tension", []))
    d_curve = list(out.curves.get("dynamics", []))

    applied = 0
    range_lo: Optional[int] = None
    range_hi: Optional[int] = None
    per_note_max = min(1500, max(64, 4000 // max(1, len(ordered))))

    for note in ordered:
        if note.length < 25:
            continue
        t0 = note.start_pos
        t1 = note.start_pos + note.length
        t_peak = t0 + max(6, min(note.length - 8, int(round(note.length * att))))
        t_decay_start = max(t_peak, t1 - max(6, int(round(note.length * dec))))

        ticks = _sample_span_ticks(
            t0,
            t1,
            step,
            extra=(t0, t_peak, t_decay_start, t1),
            max_pts=per_note_max,
        )

        g_pts: list[CurvePoint] = []
        t_pts: list[CurvePoint] = []
        d_pts: list[CurvePoint] = []

        for tick in ticks:
            if tick <= t0 or tick >= t1:
                env = 0.0
            elif tick < t_peak and t_peak > t0:
                u = (tick - t0) / float(t_peak - t0)
                env = 0.5 * (1.0 - math.cos(math.pi * u))
            elif tick > t_decay_start and t1 > t_decay_start:
                u = (tick - t_decay_start) / float(t1 - t_decay_start)
                env = 0.5 * (1.0 + math.cos(math.pi * u))
            else:
                env = 1.0

            g_pts.append(
                CurvePoint(
                    tick=tick,
                    value=round(_clamp(g_spec["default"] + (g_pk - g_spec["default"]) * env, g_spec["min"], g_spec["max"]), 4),
                )
            )
            t_pts.append(
                CurvePoint(
                    tick=tick,
                    value=round(_clamp(t_spec["default"] + (t_pk - t_spec["default"]) * env, t_spec["min"], t_spec["max"]), 4),
                )
            )
            d_pts.append(
                CurvePoint(
                    tick=tick,
                    value=round(_clamp(d_spec["default"] + (d_pk - d_spec["default"]) * env, d_spec["min"], d_spec["max"]), 4),
                )
            )

        g_curve = _merge_curve_points_in_range(g_curve, g_pts, "growl", t0, t1)
        t_curve = _merge_curve_points_in_range(t_curve, t_pts, "tension", t0, t1)
        d_curve = _merge_curve_points_in_range(d_curve, d_pts, "dynamics", t0, t1)

        applied += 1
        range_lo = t0 if range_lo is None else min(range_lo, t0)
        range_hi = t1 if range_hi is None else max(range_hi, t1)

    out.curves["growl"] = g_curve
    out.curves["tension"] = t_curve
    out.curves["dynamics"] = d_curve

    return out, {
        "gesture": "growl_accent",
        "applied_notes": applied,
        "growl_peak": g_pk,
        "tension_peak": t_pk,
        "dynamics_boost_db": d_pk,
        "range_ticks": [range_lo, range_hi] if range_lo is not None and range_hi is not None else None,
    }


def straight_contrast(
    params: Optional[TrackParams],
    notes: Sequence[NoteItem],
    *,
    expr_level: float = 0.78,
    pitch_flatten_strength: float = 0.80,
    step_ticks: int = 25,
) -> tuple[TrackParams, dict[str, Any]]:
    """Create restrained straight-tone contrast: flatten vibrato_depth to 0, tame local pitch drift, and converge expr."""
    out = _clone_params(params)
    ordered = _sorted_notes(notes)
    if not ordered:
        return out, {"gesture": "straight_contrast", "applied_spans": 0}

    vd_spec = CURVE_CHANNEL_SPECS["vibrato_depth"]
    e_spec = CURVE_CHANNEL_SPECS["expr"]
    pd_spec = CURVE_CHANNEL_SPECS["pitch_dev"]

    e_lvl = _clamp(expr_level, e_spec["min"], e_spec["max"])
    flatten_s = _clamp(pitch_flatten_strength, 0.0, 1.0)
    step = max(5, min(120, int(step_ticks)))
    mode = out.pitch_mode

    # Merge contiguous/near-contiguous target notes into clean spans so untouched gaps remain unpolluted
    spans: list[tuple[int, int, list[NoteItem]]] = []
    for n in ordered:
        if n.length < 15:
            continue
        ns, ne = n.start_pos, n.start_pos + n.length
        if spans and ns <= spans[-1][1] + 30:
            prev_s, prev_e, grp = spans[-1]
            grp.append(n)
            spans[-1] = (prev_s, max(prev_e, ne), grp)
        else:
            spans.append((ns, ne, [n]))

    if not spans:
        return out, {"gesture": "straight_contrast", "applied_spans": 0}

    vd_curve = list(out.curves.get("vibrato_depth", []))
    e_curve = list(out.curves.get("expr", []))
    pd_curve = list(out.curves.get("pitch_dev", []))

    flattened_pitch_points = 0
    range_lo: Optional[int] = None
    range_hi: Optional[int] = None
    per_span_max = min(1500, max(64, 4000 // max(1, len(spans))))

    for s0, s1, grp in spans:
        length = s1 - s0
        if length < 15:
            continue
        taper = max(4, min(30, length // 10))
        t_in = min(s1 - 2, s0 + taper)
        t_out = max(t_in, s1 - taper)

        ticks = _sample_span_ticks(
            s0,
            s1,
            step,
            extra=(s0, t_in, t_out, s1),
            max_pts=per_span_max,
        )

        # 1. Crush vibrato_depth to exact 0.0 across the span
        vd_pts = [CurvePoint(tick=t, value=0.0) for t in ticks]
        vd_curve = _merge_curve_points_in_range(vd_curve, vd_pts, "vibrato_depth", s0, s1)

        # 2. Restrain expr smoothly to expr_level inside the span, returning to default at edges
        e_pts: list[CurvePoint] = []
        for t in ticks:
            if t <= s0 or t >= s1:
                env = 0.0
            elif t < t_in and t_in > s0:
                u = (t - s0) / float(t_in - s0)
                env = 0.5 * (1.0 - math.cos(math.pi * u))
            elif t > t_out and s1 > t_out:
                u = (t - t_out) / float(s1 - t_out)
                env = 0.5 * (1.0 + math.cos(math.pi * u))
            else:
                env = 1.0
            val = _clamp(e_spec["default"] + (e_lvl - e_spec["default"]) * env, e_spec["min"], e_spec["max"])
            e_pts.append(CurvePoint(tick=t, value=round(val, 4)))
        e_curve = _merge_curve_points_in_range(e_curve, e_pts, "expr", s0, s1)

        # 3. Attenuate local pitch_dev drift toward 0.0 inside the span
        if pd_curve:
            existing_pd = evaluate_freehand_curve(
                pd_curve, ticks, pd_spec["default"], pd_spec["min"], pd_spec["max"], outside_mode="default"
            )
            pd_pts = [
                CurvePoint(
                    tick=t,
                    value=round(_clamp(float(v) * (1.0 - flatten_s), pd_spec["min"], pd_spec["max"]), 4),
                )
                for t, v in zip(ticks, existing_pd.tolist())
            ]
        else:
            pd_pts = [CurvePoint(tick=s0, value=0.0), CurvePoint(tick=s1, value=0.0)]
        pd_curve = _merge_curve_points_in_range(pd_curve, pd_pts, "pitch_dev", s0, s1)

        # 4. Gently pull existing PCHIP pitch_points inside [s0, s1] toward neutral pitch
        updated_in_pts: list[PitchControlPoint] = []
        has_outside_pp = False
        for pp in out.pitch_points:
            if s0 <= pp.tick <= s1:
                if mode == "absolute":
                    owner = min(
                        grp,
                        key=lambda n: 0
                        if n.start_pos <= pp.tick <= n.start_pos + n.length
                        else min(abs(pp.tick - n.start_pos), abs(pp.tick - (n.start_pos + n.length))),
                    )
                    neutral = float(owner.key_number * 100.0)
                else:
                    neutral = 0.0
                new_val = pp.value * (1.0 - flatten_s) + neutral * flatten_s
                updated_in_pts.append(
                    _make_pitch_point(pp.tick, new_val, pitch_mode=mode, interp=pp.interp)
                )
                flattened_pitch_points += 1
            else:
                has_outside_pp = True

        if mode == "offset" and has_outside_pp:
            in_ticks = {p.tick for p in updated_in_pts}
            if s0 not in in_ticks:
                updated_in_pts.append(_make_pitch_point(s0, 0.0, pitch_mode="offset", interp="pchip"))
            if s1 not in in_ticks:
                updated_in_pts.append(_make_pitch_point(s1, 0.0, pitch_mode="offset", interp="pchip"))

        if updated_in_pts:
            out.pitch_points = _merge_pitch_points_in_range(out.pitch_points, updated_in_pts, s0, s1)

        range_lo = s0 if range_lo is None else min(range_lo, s0)
        range_hi = s1 if range_hi is None else max(range_hi, s1)

    out.curves["vibrato_depth"] = vd_curve
    out.curves["expr"] = e_curve
    out.curves["pitch_dev"] = pd_curve

    return out, {
        "gesture": "straight_contrast",
        "applied_spans": len(spans),
        "expr_level": e_lvl,
        "pitch_flatten_strength": flatten_s,
        "flattened_pitch_points": flattened_pitch_points,
        "range_ticks": [range_lo, range_hi] if range_lo is not None and range_hi is not None else None,
    }


def phrase_arch(
    params: Optional[TrackParams],
    notes: Sequence[NoteItem],
    *,
    peak_ratio: float = 0.62,
    dynamics_peak_db: float = 3.5,
    dynamics_edge_db: float = -3.0,
    tension_peak: float = 0.45,
    expr_peak: float = 1.32,
    step_ticks: int = 25,
) -> tuple[TrackParams, dict[str, Any]]:
    """Draw a musical phrase crescendo-climax-decrescendo arch across dynamics, tension, and expr."""
    out = _clone_params(params)
    ordered = _sorted_notes(notes)
    if not ordered:
        return out, {"gesture": "phrase_arch", "applied_notes": 0}

    s0 = ordered[0].start_pos
    s1 = max(n.start_pos + n.length for n in ordered)
    span = s1 - s0
    if span < 20:
        return out, {"gesture": "phrase_arch", "applied_notes": 0}

    d_spec = CURVE_CHANNEL_SPECS["dynamics"]
    t_spec = CURVE_CHANNEL_SPECS["tension"]
    e_spec = CURVE_CHANNEL_SPECS["expr"]

    p_ratio = _clamp(peak_ratio, 0.15, 0.85)
    d_peak = _clamp(dynamics_peak_db, d_spec["min"], d_spec["max"])
    d_edge = _clamp(dynamics_edge_db, d_spec["min"], d_spec["max"])
    t_peak = _clamp(tension_peak, t_spec["min"], t_spec["max"])
    e_peak = _clamp(expr_peak, e_spec["min"], e_spec["max"])
    step = max(5, min(120, int(step_ticks)))

    peak_tick = s0 + int(round(span * p_ratio))
    edge_pad = max(2, min(15, span // 20))
    ticks = _sample_span_ticks(
        s0,
        s1,
        step,
        extra=(s0, s0 + edge_pad, peak_tick, s1 - edge_pad, s1),
        max_pts=1500,
    )

    d_pts: list[CurvePoint] = []
    t_pts: list[CurvePoint] = []
    e_pts: list[CurvePoint] = []

    for tick in ticks:
        if tick <= s0 or tick >= s1:
            d_pts.append(CurvePoint(tick=tick, value=d_spec["default"]))
            t_pts.append(CurvePoint(tick=tick, value=t_spec["default"]))
            e_pts.append(CurvePoint(tick=tick, value=e_spec["default"]))
            continue

        u = _clamp((tick - s0) / float(span), 0.0, 1.0)
        if u <= p_ratio:
            s = u / max(1e-6, p_ratio)
            arch = 0.5 * (1.0 - math.cos(math.pi * s))
        else:
            s = (u - p_ratio) / max(1e-6, 1.0 - p_ratio)
            arch = 0.5 * (1.0 + math.cos(math.pi * s))

        d_val = _clamp(d_edge + (d_peak - d_edge) * arch, d_spec["min"], d_spec["max"])
        t_val = _clamp(t_spec["default"] + (t_peak - t_spec["default"]) * arch, t_spec["min"], t_spec["max"])
        e_val = _clamp(e_spec["default"] + (e_peak - e_spec["default"]) * arch, e_spec["min"], e_spec["max"])

        d_pts.append(CurvePoint(tick=tick, value=round(d_val, 4)))
        t_pts.append(CurvePoint(tick=tick, value=round(t_val, 4)))
        e_pts.append(CurvePoint(tick=tick, value=round(e_val, 4)))

    out.curves["dynamics"] = _merge_curve_points_in_range(
        out.curves.get("dynamics", []), d_pts, "dynamics", s0, s1
    )
    out.curves["tension"] = _merge_curve_points_in_range(
        out.curves.get("tension", []), t_pts, "tension", s0, s1
    )
    out.curves["expr"] = _merge_curve_points_in_range(
        out.curves.get("expr", []), e_pts, "expr", s0, s1
    )

    return out, {
        "gesture": "phrase_arch",
        "applied_notes": len(ordered),
        "peak_ratio": p_ratio,
        "peak_tick": peak_tick,
        "dynamics_peak_db": d_peak,
        "dynamics_edge_db": d_edge,
        "tension_peak": t_peak,
        "expr_peak": e_peak,
        "range_ticks": [s0, s1],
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
            t_val = item.get("tick")
            v = item.get("value")
        elif isinstance(item, (tuple, list)) and len(item) >= 2:
            t_val, v = item[0], item[1]
        else:
            raise ValueError(_t("ai_tools.curve.invalid_keyframe_format"))
        if isinstance(t_val, bool) or isinstance(v, bool) or t_val is None or v is None:
            raise ValueError(_t("ai_tools.curve.invalid_keyframe_number"))
        tf = float(t_val)
        vf = float(v)
        if not (math.isfinite(tf) and math.isfinite(vf)):
            raise ValueError(_t("ai_tools.curve.non_finite_keyframe"))
        parsed.append((_clamp_tick(tf), _clamp(vf, lo, hi)))

    if not parsed:
        raise ValueError(_t("ai_tools.curve.empty_keyframes"))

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
        raise ValueError(_t("ai_tools.curve.smooth_invalid_range"))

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
        raise ValueError(_t("ai_tools.curve.erase_invalid_range"))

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
