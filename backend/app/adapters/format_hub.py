"""Multi-format project I/O hub combining LibreSVIP (36+ vocal synth plugins), native VSQX/MIDI parsers, and Japanese post-processors."""

from __future__ import annotations

import io
import json
import logging
import math
import re
import tempfile
import uuid
import zipfile
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Optional

import mido
import numpy as np
import wanakana
from lxml import etree
from libresvip.core.tick_counter import shift_tempo_list, skip_tempo_list
from libresvip.extension.base import ReadOnlyConverterMixin
from libresvip.extension.manager import plugin_manager
from libresvip.model.base import (
    Note as SvipNote,
    ParamCurve as SvipParamCurve,
    Params as SvipParams,
    Points as SvipPoints,
    Project as SvipProject,
    SingingTrack as SvipSingingTrack,
    SongTempo as SvipSongTempo,
    TimeSignature as SvipTimeSignature,
)
from libresvip.model.point import Point as SvipPoint

from app.adapters.in_place_patcher import (
    ensure_vpr_japanese_phonemes,
    ensure_vsqx_japanese_phonemes,
    patch_ccs_bytes,
)
from app.audio.expression_curves import (
    compute_absolute_pitch_blend_mask,
    evaluate_control_points,
    evaluate_freehand_curve,
    evaluate_vibrato_cents,
)
from app.core.models import (
    CurvePoint,
    EngineType,
    KanaProject,
    LyricLanguage,
    NoteItem,
    TempoPoint,
    TimeSignaturePoint,
    TrackItem,
    TrackParams,
    VocalRulesConfig,
)
from app.core.security import (
    MAX_UPLOAD_BYTES,
    MAX_ZIP_ENTRIES,
    MAX_ZIP_ENTRY_BYTES,
    MAX_ZIP_TOTAL_BYTES,
    assert_safe_xml_bytes,
    assert_safe_zip_entry_name,
    parse_safe_xml,
    read_zip_entry_limited,
    sanitize_filename_stem,
    validate_zip_bytes_safe,
)
from app.i18n import t
from app.japanese.aligner import auto_detect_structure
from app.japanese.multilang import english_text_to_arpabet, normalize_chinese_pinyin
from app.japanese.phonemes import resolve_vocaloid_phoneme, slur_symbol_for_engine

logger = logging.getLogger("utatan.format_hub")

STANDARD_TPB = 480
_SVIP_START_X = -192000
_SVIP_END_X = 1073741823
_SVIP_PITCH_BREAK = -100
_MAX_CURVE_TICK = 1_000_000_000
_MAX_IMPORT_CURVE_POINTS = 4000
_MAX_EXPORT_PITCH_POINTS = 6000
_EXPORT_PITCH_STEP_TICKS = 15
_MAX_VSQX_RAW_CC_EVENTS = 200_000
_USTX_PITCH_CURVE_MARKERS = (
    b"abbr: pitd",
    b"abbr: 'pitd'",
    b'abbr: "pitd"',
    b"abbr: pito",
    b"abbr: 'pito'",
    b'abbr: "pito"',
    b"abbr: rpit",
    b"abbr: 'rpit'",
    b'abbr: "rpit"',
)


def _dynamics_db_to_svip_vol(db: float) -> int:
    if not math.isfinite(db):
        return 0
    if db >= 0.0:
        return int(round(max(0.0, min(12.0, db)) / 12.0 * 1000.0))
    return int(round(max(-24.0, min(0.0, db)) / 24.0 * 1000.0))


def _svip_vol_to_dynamics_db(val: int) -> float:
    v = max(-1000, min(1000, int(val)))
    if v >= 0:
        return round(v / 1000.0 * 12.0, 4)
    return round(v / 1000.0 * 24.0, 4)


def _unit_bipolar_to_svip(val: float) -> int:
    if not math.isfinite(val):
        return 0
    return int(round(max(-1.0, min(1.0, val)) * 1000.0))


def _svip_to_unit_bipolar(val: int) -> float:
    return round(max(-1000, min(1000, int(val))) / 1000.0, 4)


def _downsample_curve_points(
    points: list[CurvePoint],
    max_points: int = _MAX_IMPORT_CURVE_POINTS,
) -> list[CurvePoint]:
    """Sort, deduplicate ticks, remove collinear flat runs, and uniformly cap to <= max_points."""
    if not points:
        return []
    ordered = sorted(points, key=lambda p: p.tick)
    dedup: list[CurvePoint] = []
    for pt in ordered:
        if dedup and dedup[-1].tick == pt.tick:
            dedup[-1] = pt
        else:
            dedup.append(pt)

    if len(dedup) > 2:
        pruned: list[CurvePoint] = [dedup[0]]
        for idx in range(1, len(dedup) - 1):
            prev_v = pruned[-1].value
            cur_v = dedup[idx].value
            next_v = dedup[idx + 1].value
            if abs(cur_v - prev_v) <= 1e-6 and abs(next_v - cur_v) <= 1e-6:
                continue
            pruned.append(dedup[idx])
        pruned.append(dedup[-1])
        dedup = pruned

    n = len(dedup)
    if n <= max_points:
        return dedup
    if max_points <= 1:
        return [dedup[0]]

    out: list[CurvePoint] = []
    last_idx = -1
    for i in range(max_points):
        src_idx = round(i * (n - 1) / (max_points - 1))
        if src_idx != last_idx:
            out.append(dedup[src_idx])
            last_idx = src_idx
    return out


def _build_note_base_pitch_evaluator(
    notes: list[NoteItem],
) -> Callable[[float], Optional[float]]:
    """Build O(log N) base note pitch evaluator returning MIDI cents (key_number * 100)."""
    active = sorted(
        [n for n in notes if not n.is_skipped and n.length > 0],
        key=lambda n: (n.start_pos, n.key_number),
    )
    if not active:
        return lambda _tick: None

    starts = [int(n.start_pos) for n in active]
    ends = [int(n.start_pos) + max(1, int(n.length)) for n in active]
    cents = [float(max(0, min(127, int(n.key_number)))) * 100.0 for n in active]
    count = len(active)

    def _eval(tick: float) -> Optional[float]:
        idx = bisect_right(starts, tick) - 1
        if idx < 0:
            return cents[0] if (starts[0] - tick) <= 240.0 else None
        if tick < ends[idx]:
            return cents[idx]
        if idx + 1 < count:
            gap = starts[idx + 1] - ends[idx]
            if gap <= 0:
                return cents[idx + 1]
            if gap <= 480:
                ratio = max(0.0, min(1.0, (tick - ends[idx]) / float(gap)))
                return cents[idx] + (cents[idx + 1] - cents[idx]) * ratio
            if (tick - ends[idx]) <= 120.0:
                return cents[idx]
            if (starts[idx + 1] - tick) <= 120.0:
                return cents[idx + 1]
            return None
        return cents[idx] if (tick - ends[idx]) <= 240.0 else None

    return _eval


def _build_tick_to_seconds_fn(
    tempos: list[TempoPoint],
    ticks_per_beat: int = STANDARD_TPB,
) -> Callable[[np.ndarray], np.ndarray]:
    """Build vectorized piecewise-linear tick -> seconds converter for vibrato phase integration."""
    tpb = max(1, min(9600, int(ticks_per_beat or STANDARD_TPB)))
    clean: list[tuple[int, float]] = []
    for tp in sorted(tempos or [], key=lambda t: t.position):
        bpm_val = max(20.0, min(400.0, float(tp.bpm))) if math.isfinite(tp.bpm) else 120.0
        pos_val = max(0, min(10**9, int(tp.position)))
        if clean and clean[-1][0] == pos_val:
            clean[-1] = (pos_val, bpm_val)
        else:
            clean.append((pos_val, bpm_val))
    if not clean or clean[0][0] > 0:
        clean.insert(0, (0, clean[0][1] if clean else 120.0))

    seg_ticks = np.asarray([p for p, _ in clean], dtype=np.float64)
    seg_bpms = np.asarray([b for _, b in clean], dtype=np.float64)
    seg_secs = np.zeros_like(seg_ticks)
    for i in range(1, seg_ticks.size):
        seg_secs[i] = seg_secs[i - 1] + (seg_ticks[i] - seg_ticks[i - 1]) * (60.0 / (seg_bpms[i - 1] * tpb))

    def _convert(ticks_arr: np.ndarray) -> np.ndarray:
        t = np.clip(np.asarray(ticks_arr, dtype=np.float64), 0.0, 1e9)
        idx = np.clip(np.searchsorted(seg_ticks, t, side="right") - 1, 0, seg_ticks.size - 1)
        return seg_secs[idx] + (t - seg_ticks[idx]) * (60.0 / (seg_bpms[idx] * tpb))

    return _convert


def _build_svip_scalar_curve(
    points: list[CurvePoint],
    mapper: Callable[[float], int],
    first_bar_tick: int,
) -> Optional[SvipParamCurve]:
    """Encode an Utatan scalar curve into an OpenSVIP ParamCurve (-1000..1000, neutral 0)."""
    if not points:
        return None
    reduced = _downsample_curve_points(points, max_points=_MAX_IMPORT_CURVE_POINTS)
    mapped: list[tuple[int, int]] = []
    has_non_zero = False
    for pt in reduced:
        tick = max(0, int(pt.tick))
        if tick + first_bar_tick >= _SVIP_END_X - 2:
            continue
        sv_val = max(-1000, min(1000, int(mapper(pt.value))))
        if sv_val != 0:
            has_non_zero = True
        mapped.append((tick, sv_val))
    if not has_non_zero or not mapped:
        return None

    svip_pts: list[SvipPoint] = [SvipPoint.start_point(0)]
    if mapped[0][1] != 0 and mapped[0][0] > 0:
        svip_pts.append(SvipPoint(mapped[0][0] - 1 + first_bar_tick, 0))
    for tick, sv_val in mapped:
        svip_pts.append(SvipPoint(tick + first_bar_tick, sv_val))
    if mapped[-1][1] != 0:
        svip_pts.append(SvipPoint(mapped[-1][0] + 1 + first_bar_tick, 0))
    svip_pts.append(SvipPoint.end_point(0))
    return SvipParamCurve(points=SvipPoints(root=svip_pts))


def _build_svip_edited_params(
    track: TrackItem,
    tempos: list[TempoPoint],
    ticks_per_beat: int,
    first_bar_tick: int,
) -> Optional[SvipParams]:
    """Convert TrackItem.params into LibreSVIP Params when active curves exist; otherwise return None."""
    params = track.params
    if params is None:
        return None

    curves = params.curves or {}
    pitch_points = params.pitch_points or []
    pitch_dev_pts = curves.get("pitch_dev") or []
    pitch_abs_pts = curves.get("pitch_abs") or []
    vib_depth_pts = curves.get("vibrato_depth") or []
    vib_rate_pts = curves.get("vibrato_rate") or []

    has_vib = any(math.isfinite(p.value) and p.value > 1e-4 for p in vib_depth_pts)
    has_pitch_edit = (
        (params.pitch_mode == "absolute" and (bool(pitch_points) or bool(pitch_abs_pts)))
        or any(math.isfinite(p.value) and abs(p.value) > 1e-4 for p in pitch_points)
        or any(math.isfinite(p.value) and abs(p.value) > 1e-4 for p in pitch_dev_pts)
        or has_vib
    )

    vol_curve = _build_svip_scalar_curve(curves.get("dynamics") or [], _dynamics_db_to_svip_vol, first_bar_tick)
    bre_curve = _build_svip_scalar_curve(curves.get("breathiness") or [], _unit_bipolar_to_svip, first_bar_tick)
    gen_curve = _build_svip_scalar_curve(curves.get("gender") or [], _unit_bipolar_to_svip, first_bar_tick)
    str_curve = _build_svip_scalar_curve(curves.get("tension") or [], _unit_bipolar_to_svip, first_bar_tick)

    pitch_curve: Optional[SvipParamCurve] = None
    if has_pitch_edit:
        max_export_tick = min(_MAX_CURVE_TICK, _SVIP_END_X - first_bar_tick - 2)
        active_notes = sorted(
            [n for n in track.notes if not n.is_skipped and n.length > 0],
            key=lambda n: (n.start_pos, n.key_number),
        )
        clusters: list[tuple[int, int]] = []
        for n in active_notes:
            n_start = min(max_export_tick, max(0, int(n.start_pos)))
            n_end = min(max_export_tick, n_start + max(15, int(n.length)))
            if n_end <= n_start:
                continue
            if clusters and n_start <= clusters[-1][1] + 240:
                clusters[-1] = (clusters[-1][0], max(clusters[-1][1], n_end))
            else:
                clusters.append((n_start, n_end))

        if not clusters and params.pitch_mode == "absolute":
            abs_ticks = [p.tick for p in pitch_abs_pts] + [p.tick for p in pitch_points]
            if abs_ticks:
                c_lo = min(max_export_tick, max(0, int(min(abs_ticks))))
                c_hi = min(max_export_tick, max(c_lo + 15, int(max(abs_ticks))))
                if c_hi > c_lo:
                    clusters.append((c_lo, c_hi))

        if clusters:
            total_span = sum(max(1, c_end - c_start) for c_start, c_end in clusters)
            step = max(_EXPORT_PITCH_STEP_TICKS, math.ceil(total_span / max(1, _MAX_EXPORT_PITCH_POINTS)))
            base_eval = _build_note_base_pitch_evaluator(active_notes)
            tick_to_sec = _build_tick_to_seconds_fn(tempos, ticks_per_beat)

            svip_pitch_pts: list[SvipPoint] = [SvipPoint.start_point(_SVIP_PITCH_BREAK)]
            for c_start, c_end in clusters:
                sample_ticks_list = list(range(c_start, c_end, step))
                if not sample_ticks_list or sample_ticks_list[-1] != c_end:
                    sample_ticks_list.append(c_end)
                sample_ticks = np.asarray(sample_ticks_list, dtype=np.float64)

                base_cents = np.empty((sample_ticks.size,), dtype=np.float64)
                last_valid = 6000.0
                for i, t_val in enumerate(sample_ticks_list):
                    b = base_eval(float(t_val))
                    if b is not None:
                        last_valid = b
                    base_cents[i] = last_valid

                if has_vib:
                    depth_vals = evaluate_freehand_curve(vib_depth_pts, sample_ticks, 0.0, 0.0, 300.0)
                    rate_vals = (
                        evaluate_freehand_curve(vib_rate_pts, sample_ticks, 5.5, 2.0, 12.0)
                        if vib_rate_pts
                        else np.full((sample_ticks.size,), 5.5, dtype=np.float64)
                    )
                    vib_cents = evaluate_vibrato_cents(depth_vals, rate_vals, tick_to_sec(sample_ticks))
                else:
                    vib_cents = np.zeros((sample_ticks.size,), dtype=np.float64)

                if params.pitch_mode == "absolute":
                    effective = base_cents.copy()
                    if pitch_abs_pts:
                        abs_vals = evaluate_freehand_curve(
                            pitch_abs_pts, sample_ticks, 6000.0, 1200.0, 11500.0, outside_mode="hold"
                        )
                        abs_mask = compute_absolute_pitch_blend_mask(sample_ticks, pitch_abs_pts)
                        effective = effective * (1.0 - abs_mask) + abs_vals * abs_mask
                    if pitch_points:
                        pt_vals = evaluate_control_points(pitch_points, sample_ticks, 6000.0, mode="absolute")
                        pt_mask = compute_absolute_pitch_blend_mask(sample_ticks, pitch_points)
                        effective = effective * (1.0 - pt_mask) + pt_vals * pt_mask
                    effective = np.clip(effective + vib_cents, 1200.0, 11500.0)
                else:
                    pts_dev = (
                        evaluate_control_points(pitch_points, sample_ticks, 0.0, mode="offset")
                        if pitch_points
                        else np.zeros((sample_ticks.size,), dtype=np.float64)
                    )
                    free_dev = (
                        evaluate_freehand_curve(pitch_dev_pts, sample_ticks, 0.0, -1200.0, 1200.0)
                        if pitch_dev_pts
                        else np.zeros((sample_ticks.size,), dtype=np.float64)
                    )
                    effective = np.clip(base_cents + pts_dev + free_dev + vib_cents, 1200.0, 11500.0)

                svip_pitch_pts.append(SvipPoint(c_start - 1 + first_bar_tick, _SVIP_PITCH_BREAK))
                for t_int, cents_val in zip(sample_ticks_list, effective):
                    svip_pitch_pts.append(SvipPoint(t_int + first_bar_tick, int(round(float(cents_val)))))
                svip_pitch_pts.append(SvipPoint(min(_SVIP_END_X - 1, c_end + 1 + first_bar_tick), _SVIP_PITCH_BREAK))

            svip_pitch_pts.append(SvipPoint.end_point(_SVIP_PITCH_BREAK))
            pitch_curve = SvipParamCurve(points=SvipPoints(root=svip_pitch_pts))

    if not any((pitch_curve, vol_curve, bre_curve, gen_curve, str_curve)):
        return None

    return SvipParams(
        pitch=pitch_curve or SvipParamCurve(),
        volume=vol_curve or SvipParamCurve(),
        breath=bre_curve or SvipParamCurve(),
        gender=gen_curve or SvipParamCurve(),
        strength=str_curve or SvipParamCurve(),
    )


def _svp_has_explicit_pitch_edits(content: bytes) -> bool:
    """Return True if raw .svp JSON contains actual pitchDelta, vibratoEnv, pitchControls, or note pitch edits."""
    try:
        data = json.loads(content.rstrip(b"\x00").decode("utf-8"))
    except Exception:
        return True
    if not isinstance(data, dict):
        return False

    def _group_has_pitch(group: Any) -> bool:
        if not isinstance(group, dict):
            return False
        p_ctrls = group.get("pitchControls")
        if isinstance(p_ctrls, list) and p_ctrls:
            return True
        g_params = group.get("parameters")
        if isinstance(g_params, dict):
            p_delta = g_params.get("pitchDelta")
            if isinstance(p_delta, dict) and p_delta.get("points"):
                return True
            vib_env = g_params.get("vibratoEnv")
            if isinstance(vib_env, dict):
                v_pts = vib_env.get("points")
                if isinstance(v_pts, list) and len(v_pts) >= 2:
                    for val in v_pts[1::2]:
                        if isinstance(val, (int, float)) and abs(float(val) - 1.0) > 1e-4:
                            return True
        for note in group.get("notes") or []:
            if not isinstance(note, dict):
                continue
            attrs = note.get("attributes")
            if not isinstance(attrs, dict):
                continue
            d_vbr = attrs.get("dF0Vbr")
            if isinstance(d_vbr, (int, float)) and abs(float(d_vbr)) > 1e-4:
                return True
            for k in ("tF0Left", "tF0Right", "dF0Left", "dF0Right", "tF0Offset"):
                if attrs.get(k) is not None:
                    return True
        return False

    for trk in data.get("tracks") or []:
        if isinstance(trk, dict) and _group_has_pitch(trk.get("mainGroup")):
            return True
    for lib_grp in data.get("library") or []:
        if _group_has_pitch(lib_grp):
            return True
    return False


def _ustx_has_explicit_pitch_edits(content: bytes) -> bool:
    """Fast O(N) check for explicit OpenUtau pitch curves (pitd/pito/rpit) without heavy YAML parsing."""
    return any(marker in content for marker in _USTX_PITCH_CURVE_MARKERS)


def _extract_params_from_svip_track(
    svip_trk: SvipSingingTrack,
    notes: list[NoteItem],
    first_bar_tick: int,
    *,
    allow_pitch: bool = True,
) -> Optional[TrackParams]:
    """Safely extract non-empty LibreSVIP edited_params into Utatan TrackParams (<= 4000 pts/channel)."""
    ep = getattr(svip_trk, "edited_params", None)
    if ep is None:
        return None

    curves: dict[str, list[CurvePoint]] = {}

    def _extract_scalar(
        param_curve: Optional[SvipParamCurve],
        mapper: Callable[[int], float],
    ) -> Optional[list[CurvePoint]]:
        if param_curve is None or not param_curve.points or not param_curve.points.root:
            return None
        pts: list[CurvePoint] = []
        has_non_zero = False
        for raw_pt in param_curve.points.root:
            if raw_pt.x <= _SVIP_START_X or raw_pt.x >= _SVIP_END_X or raw_pt.x < first_bar_tick:
                continue
            tick = int(raw_pt.x - first_bar_tick)
            if tick > _MAX_CURVE_TICK:
                continue
            val = mapper(int(raw_pt.y))
            if not math.isfinite(val):
                continue
            if abs(val) > 1e-4:
                has_non_zero = True
            pts.append(CurvePoint(tick=tick, value=val))
        if not has_non_zero or not pts:
            return None
        return _downsample_curve_points(pts, max_points=_MAX_IMPORT_CURVE_POINTS)

    dyn = _extract_scalar(ep.volume, _svip_vol_to_dynamics_db)
    if dyn:
        curves["dynamics"] = dyn
    bre = _extract_scalar(ep.breath, _svip_to_unit_bipolar)
    if bre:
        curves["breathiness"] = bre
    gen = _extract_scalar(ep.gender, _svip_to_unit_bipolar)
    if gen:
        curves["gender"] = gen
    ten = _extract_scalar(ep.strength, _svip_to_unit_bipolar)
    if ten:
        curves["tension"] = ten

    if allow_pitch and notes and ep.pitch is not None and ep.pitch.points and ep.pitch.points.root:
        base_eval = _build_note_base_pitch_evaluator(notes)
        dev_pts: list[CurvePoint] = []
        has_meaningful_dev = False
        in_segment = False
        last_seg_tick = 0
        for raw_pt in ep.pitch.points.root:
            if raw_pt.x <= _SVIP_START_X or raw_pt.x >= _SVIP_END_X or raw_pt.x < first_bar_tick:
                continue
            tick = int(raw_pt.x - first_bar_tick)
            if tick > _MAX_CURVE_TICK:
                continue
            if raw_pt.y == _SVIP_PITCH_BREAK or raw_pt.y <= 0:
                if in_segment:
                    dev_pts.append(CurvePoint(tick=min(_MAX_CURVE_TICK, max(last_seg_tick, tick)), value=0.0))
                    in_segment = False
                continue
            base = base_eval(float(tick))
            if base is None:
                continue
            dev = round(max(-1200.0, min(1200.0, float(raw_pt.y) - base)), 2)
            if abs(dev) >= 3.0:
                has_meaningful_dev = True
            if not in_segment:
                if tick > 0 and abs(dev) > 1e-4:
                    dev_pts.append(CurvePoint(tick=tick - 1, value=0.0))
                in_segment = True
            dev_pts.append(CurvePoint(tick=tick, value=dev))
            last_seg_tick = tick
        if in_segment and dev_pts and abs(dev_pts[-1].value) > 1e-4:
            dev_pts.append(CurvePoint(tick=min(_MAX_CURVE_TICK, last_seg_tick + 1), value=0.0))
        if has_meaningful_dev and dev_pts:
            curves["pitch_dev"] = _downsample_curve_points(dev_pts, max_points=_MAX_IMPORT_CURVE_POINTS)

    if not curves:
        return None
    return TrackParams(pitch_mode="offset", curves=curves)


def _vsqx_ctrl_to_svip_internal(
    val: int,
    default_val: int,
    min_val: int,
    max_val: int,
    *,
    reverse: bool = False,
) -> int:
    """Mirror LibreSVIP SimpleControllerHandler external->internal [-1000, 1000] mapping."""
    clamped = max(min_val, min(max_val, int(val)))
    if clamped >= default_val:
        denom = max_val - default_val
        mapped = 0 if denom == 0 else round((clamped - default_val) / denom * 1000.0)
    else:
        denom = default_val - min_val
        mapped = 0 if denom == 0 else round((clamped - default_val) / denom * 1000.0)
    if reverse:
        mapped = -mapped
    return max(-1000, min(1000, int(mapped)))


def _extract_vsqx_part_params(
    parts: list[Any],
    *,
    is_vsq4: bool,
    pos_tag: str,
    scale: float,
    effective_prefix: int,
) -> Optional[TrackParams]:
    """Extract VSQ3 <mCtrl> / VSQ4 <cc> pitch & expression curves into TrackParams safely."""
    ctrl_tag = "cc" if is_vsq4 else "mCtrl"
    val_tag = "v" if is_vsq4 else "attr"

    pit_events: list[tuple[int, int, int]] = []  # (abs_tick, kind: 0=PBS / 1=PIT, value)
    dyn_pts: list[CurvePoint] = []
    bre_pts: list[CurvePoint] = []
    gen_pts: list[CurvePoint] = []
    ten_pts: list[CurvePoint] = []

    raw_count = 0
    for part_el in parts:
        part_pos = round(_child_int(part_el, pos_tag, 0) * scale)
        for cc_el in _find_children(part_el, ctrl_tag):
            raw_count += 1
            if raw_count > _MAX_VSQX_RAW_CC_EVENTS:
                break
            rel_t = round(_child_int(cc_el, pos_tag, 0) * scale)
            abs_t = min(_MAX_CURVE_TICK, max(0, (part_pos + rel_t) - effective_prefix))
            v_el = _find_child(cc_el, val_tag)
            if v_el is None or not v_el.text:
                continue
            cid = (v_el.attrib.get("id") or "").strip().upper()
            try:
                raw_val = int(round(float(v_el.text.strip())))
            except (ValueError, OverflowError):
                continue

            if cid in ("S", "PBS"):
                pit_events.append((abs_t, 0, max(1, min(24, raw_val))))
            elif cid in ("P", "PIT"):
                pit_events.append((abs_t, 1, max(-8192, min(8191, raw_val))))
            elif cid in ("D", "DYN"):
                internal = _vsqx_ctrl_to_svip_internal(raw_val, 64, 0, 127, reverse=False)
                dyn_pts.append(CurvePoint(tick=abs_t, value=_svip_vol_to_dynamics_db(internal)))
            elif cid in ("B", "BRE"):
                internal = _vsqx_ctrl_to_svip_internal(raw_val, 0, 0, 127, reverse=False)
                bre_pts.append(CurvePoint(tick=abs_t, value=_svip_to_unit_bipolar(internal)))
            elif cid in ("G", "GEN"):
                internal = _vsqx_ctrl_to_svip_internal(raw_val, 64, 0, 127, reverse=True)
                gen_pts.append(CurvePoint(tick=abs_t, value=_svip_to_unit_bipolar(internal)))
            elif cid in ("R", "BRI"):
                internal = _vsqx_ctrl_to_svip_internal(raw_val, 0, 0, 127, reverse=False)
                ten_pts.append(CurvePoint(tick=abs_t, value=_svip_to_unit_bipolar(internal)))

    curves: dict[str, list[CurvePoint]] = {}

    if pit_events:
        pit_events.sort(key=lambda item: (item[0], item[1]))
        current_pbs = 2
        pitch_pts: list[CurvePoint] = []
        has_pitch = False
        for abs_t, kind, val in pit_events:
            if kind == 0:
                current_pbs = val
            else:
                dev = round(max(-1200.0, min(1200.0, (val / 8191.0) * current_pbs * 100.0)), 2)
                if abs(dev) >= 1.0:
                    has_pitch = True
                pitch_pts.append(CurvePoint(tick=abs_t, value=dev))
        if has_pitch and pitch_pts:
            curves["pitch_dev"] = _downsample_curve_points(pitch_pts, max_points=_MAX_IMPORT_CURVE_POINTS)

    for key, pts in (
        ("dynamics", dyn_pts),
        ("breathiness", bre_pts),
        ("gender", gen_pts),
        ("tension", ten_pts),
    ):
        if pts and any(abs(p.value) > 1e-4 for p in pts):
            curves[key] = _downsample_curve_points(pts, max_points=_MAX_IMPORT_CURVE_POINTS)

    if not curves:
        return None
    return TrackParams(pitch_mode="offset", curves=curves)

# Studio track accent colors assigned automatically to multi-track vocal parts
TRACK_PALETTE: tuple[str, ...] = (
    "#2DD4BF",
    "#38BDF8",
    "#A78BFA",
    "#FB7185",
    "#F59E0B",
    "#34D399",
    "#60A5FA",
    "#F472B6",
)

# Non-musical subtitle/graphic plugins excluded from virtual instrument project catalog
_EXCLUDED_NON_PROJECT_PLUGINS = {"ass", "lrc", "srt", "svg"}

# LibreSVIP plugins whose generators subtract 1-bar pre-roll from song_tempo_list (or write preMeasure=1 raw ticks)
_SHIFTED_TEMPO_EXPORT_PLUGINS: frozenset[str] = frozenset(
    {"acep", "mtp", "s5p", "svip3", "svp", "tlp", "tlpx", "ufdata", "ustx", "vspx", "vsq", "vsqx", "xvsq"}
)

# LibreSVIP plugins whose parsers add a 1-bar pre-roll offset onto song_tempo_list
_SHIFTED_TEMPO_IMPORT_PLUGINS: frozenset[str] = frozenset(
    {"acep", "mtp", "s5p", "svip3", "svp", "tlp", "tlpx", "ustx", "vspx", "tssln", "tsmsln"}
)

# Primary Utatan EngineType -> (libresvip plugin id, file extension, display tag), ordered newest -> oldest
ENGINE_FORMAT_MAP: dict[EngineType, dict[str, str]] = {
    EngineType.V6: {"plugin": "vpr", "ext": ".vpr", "tag": "V6"},
    EngineType.SYNTHV: {"plugin": "svp", "ext": ".svp", "tag": "SV"},
    EngineType.ACE: {"plugin": "acep", "ext": ".acep", "tag": "ACE"},
    EngineType.DIFFSINGER: {"plugin": "ds", "ext": ".ds", "tag": "DS"},
    EngineType.VOISONA: {"plugin": "tssln", "ext": ".tssln", "tag": "VoiSona"},
    EngineType.OPENUTAU: {"plugin": "ustx", "ext": ".ustx", "tag": "OpenUtau"},
    EngineType.CEVIO: {"plugin": "ccs", "ext": ".ccs", "tag": "CeVIO"},
    EngineType.V4: {"plugin": "vsqx", "ext": ".vsqx", "tag": "V4"},
    EngineType.UTAU: {"plugin": "ust", "ext": ".ust", "tag": "UTAU"},
    EngineType.MUSICXML: {"plugin": "musicxml", "ext": ".musicxml", "tag": "XML"},
    EngineType.MIDI: {"plugin": "mid", "ext": ".mid", "tag": "MIDI"},
}

# Explicit chronological priority (newest -> oldest) for extended virtual synth formats
_EXTENDED_FORMAT_ORDER: tuple[str, ...] = (
    "vprx",
    "dspx",
    "tlpx",
    "tsmsln",
    "vvproj",
    "svip3",
    "y77",
    "vxf",
    "vfp",
    "aisp",
    "ufdata",
    "json",
    "tlp",
    "ace",
    "vog",
    "svip",
    "dv",
    "s5p",
    "ppsf",
    "vspx",
    "mtp",
    "nn",
    "xvsq",
    "vsq",
)
_EXTENDED_FORMAT_RANK: dict[str, int] = {
    pid: idx for idx, pid in enumerate(_EXTENDED_FORMAT_ORDER)
}

# Friendly tags for extended virtual singer / instrument project plugins
_EXTRA_PLUGIN_TAGS: dict[str, tuple[str, str]] = {
    "vsq": ("VSQ2", "VOCALOID 2"),
    "vprx": ("V7", "VOCALOID 7"),
    "xvsq": ("Cad", "Cadencii"),
    "ppsf": ("Piapro", "Piapro Studio"),
    "s5p": ("SV1", "Synthesizer V Editor"),
    "tsmsln": ("VSnM", "VoiSona Mobile"),
    "ace": ("ACEm", "ACE Virtual Singer"),
    "dspx": ("DSPX", "DiffScope"),
    "tlp": ("TLP", "TuneLab Legacy"),
    "tlpx": ("TLPX", "TuneLab"),
    "vvproj": ("VV", "VOICEVOX"),
    "dv": ("DV", "DeepVocal"),
    "nn": ("NN", "NIAONiao"),
    "svip": ("SVIP", "X Studio"),
    "svip3": ("XS3", "NetEase XStudio"),
    "json": ("OSVIP", "OpenSVIP JSON"),
    "ufdata": ("UF3", "UtaFormatix3"),
    "vog": ("Vog", "Vogen"),
    "vspx": ("VSPX", "VocalSharp"),
    "vshp": ("VSHP", "VocalShifter"),
    "vfp": ("VFP", "VOX Factory"),
    "aisp": ("AISP", "AISingers"),
    "mtp": ("MTP", "Muta"),
    "vxf": ("VXF", "VX-beta"),
    "y77": ("Y77", "Yuan77"),
}

_STATIC_EXT_TO_PLUGIN: dict[str, str] = {
    ".vsqx": "vsqx",
    ".vpr": "vpr",
    ".vprx": "vprx",
    ".vsq": "vsq",
    ".xvsq": "xvsq",
    ".ccs": "ccs",
    ".svp": "svp",
    ".s5p": "s5p",
    ".tssln": "tssln",
    ".tsmsln": "tsmsln",
    ".ustx": "ustx",
    ".ust": "ust",
    ".acep": "acep",
    ".acet": "acep",
    ".ace": "ace",
    ".ds": "ds",
    ".dspx": "dspx",
    ".tlp": "tlp",
    ".tlpx": "tlpx",
    ".ufdata": "ufdata",
    ".musicxml": "musicxml",
    ".xml": "musicxml",
    ".mxl": "musicxml",
    ".mid": "mid",
    ".midi": "mid",
    ".ppsf": "ppsf",
    ".svip": "svip",
    ".svip3": "svip3",
    ".dv": "dv",
    ".sk": "dv",
    ".nn": "nn",
    ".vvproj": "vvproj",
    ".vog": "vog",
    ".vspx": "vspx",
    ".vshp": "vshp",
    ".vfp": "vfp",
    ".aisp": "aisp",
    ".mtp": "mtp",
    ".vxf": "vxf",
    ".y77": "y77",
    ".json": "json",
}


def _build_ext_to_plugin_map() -> dict[str, str]:
    mapping = dict(_STATIC_EXT_TO_PLUGIN)
    svs_plugins = plugin_manager.plugins.get("svs", {})
    for plugin_id, plugin in svs_plugins.items():
        if plugin_id in _EXCLUDED_NON_PROJECT_PLUGINS:
            continue
        suffixes = getattr(getattr(plugin, "info", None), "suffixes", ()) or ()
        for raw_sfx in suffixes:
            ext = raw_sfx.lower() if raw_sfx.startswith(".") else f".{raw_sfx.lower()}"
            mapping.setdefault(ext, plugin_id)
    return mapping


EXT_TO_PLUGIN: dict[str, str] = _build_ext_to_plugin_map()
IN_PLACE_PATCHABLE_EXTS = {".vsqx", ".vpr", ".ccs", ".svp"}
_XML_EXTS = {".vsqx", ".ccs", ".musicxml", ".xml", ".tssln", ".tsmsln", ".xvsq", ".vspx"}
_ALWAYS_ZIP_EXTS = {".vpr", ".vprx", ".mxl"}


class _UnsupportedVsqxRootError(ValueError):
    """Internal signal that a .vsqx document has a non-vsq3/vsq4 root and may fall back to LibreSVIP."""


def get_allowed_open_exts() -> set[str]:
    return set(EXT_TO_PLUGIN.keys()) | {".utatan", ".kroll"}


def get_allowed_export_exts() -> set[str]:
    exts = {meta["ext"] for meta in ENGINE_FORMAT_MAP.values()} | {".utatan", ".kroll"}
    for plugin_id, plugin in plugin_manager.plugins.get("svs", {}).items():
        if plugin_id in _EXCLUDED_NON_PROJECT_PLUGINS or issubclass(plugin, ReadOnlyConverterMixin):
            continue
        out_sfx = getattr(getattr(plugin, "info", None), "suffix", "")
        if out_sfx:
            exts.add(out_sfx.lower() if out_sfx.startswith(".") else f".{out_sfx.lower()}")
    return exts


def list_supported_formats() -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for engine, meta in ENGINE_FORMAT_MAP.items():
        plugin = plugin_manager.get_plugin("svs", meta["plugin"])
        result.append(
            {
                "engine": engine.value,
                "plugin": meta["plugin"],
                "ext": meta["ext"],
                "tag": meta["tag"],
                "available": (plugin is not None) or (meta["plugin"] in ("vsqx", "mid")),
                "in_place_patch": meta["ext"] in IN_PLACE_PATCHABLE_EXTS,
            }
        )
    return result


def list_extended_formats() -> list[dict[str, Any]]:
    """Return all additional exportable LibreSVIP virtual synth / instrument project formats beyond the primary 11."""
    primary_plugins = {meta["plugin"] for meta in ENGINE_FORMAT_MAP.values()}
    svs_plugins = plugin_manager.plugins.get("svs", {})
    result: list[dict[str, Any]] = []
    ordered_plugin_ids = sorted(
        svs_plugins.keys(),
        key=lambda pid: (_EXTENDED_FORMAT_RANK.get(pid, len(_EXTENDED_FORMAT_ORDER)), pid),
    )
    for plugin_id in ordered_plugin_ids:
        if plugin_id in primary_plugins or plugin_id in _EXCLUDED_NON_PROJECT_PLUGINS:
            continue
        plugin = svs_plugins[plugin_id]
        if issubclass(plugin, ReadOnlyConverterMixin):
            continue
        info = getattr(plugin, "info", None)
        out_sfx = getattr(info, "suffix", "") or plugin_id
        ext = out_sfx.lower() if out_sfx.startswith(".") else f".{out_sfx.lower()}"
        tag, label = _EXTRA_PLUGIN_TAGS.get(
            plugin_id,
            (plugin_id.upper()[:5], getattr(info, "file_format", plugin_id) or plugin_id),
        )
        result.append(
            {
                "plugin": plugin_id,
                "ext": ext,
                "tag": tag,
                "label": label,
                "available": True,
                "in_place_patch": ext in IN_PLACE_PATCHABLE_EXTS,
            }
        )
    return result


def _guess_engine_from_ext(ext: str) -> EngineType:
    mapping = {
        ".vsqx": EngineType.V4,
        ".vsq": EngineType.V4,
        ".xvsq": EngineType.V4,
        ".ppsf": EngineType.V4,
        ".vpr": EngineType.V6,
        ".vprx": EngineType.V6,
        ".ccs": EngineType.CEVIO,
        ".svp": EngineType.SYNTHV,
        ".s5p": EngineType.SYNTHV,
        ".tssln": EngineType.VOISONA,
        ".tsmsln": EngineType.VOISONA,
        ".ustx": EngineType.OPENUTAU,
        ".ust": EngineType.UTAU,
        ".acep": EngineType.ACE,
        ".acet": EngineType.ACE,
        ".ace": EngineType.ACE,
        ".ds": EngineType.DIFFSINGER,
        ".dspx": EngineType.DIFFSINGER,
        ".musicxml": EngineType.MUSICXML,
        ".xml": EngineType.MUSICXML,
        ".mxl": EngineType.MUSICXML,
        ".mid": EngineType.MIDI,
        ".midi": EngineType.MIDI,
    }
    return mapping.get(ext.lower(), EngineType.V4)


def _select_initial_track_index(tracks: list[TrackItem]) -> int:
    """Prefer the first singing track that actually contains notes so multi-track projects never open blank."""
    for idx, trk in enumerate(tracks):
        if trk.track_type == "singing" and trk.notes:
            return idx
    return 0


def _local_name(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.split("}", 1)[1] if "}" in tag else tag


def _find_child(elem: Any, name: str) -> Any:
    for child in elem:
        if _local_name(child.tag) == name:
            return child
    return None


def _find_children(elem: Any, name: str) -> list[Any]:
    return [c for c in elem if _local_name(c.tag) == name]


def _child_text(elem: Any, name: str, default: str = "") -> str:
    ch = _find_child(elem, name)
    if ch is None or ch.text is None:
        return default
    return ch.text


def _child_int(elem: Any, name: str, default: int = 0) -> int:
    txt = _child_text(elem, name, "").strip()
    if not txt:
        return default
    try:
        return int(round(float(txt)))
    except ValueError:
        return default


_XML_DECL_ENC_RE = re.compile(r'(<\?xml\b[^?]*?encoding\s*=\s*["\'])[^"\']+(["\'])', re.IGNORECASE)


def _normalize_xml_encoding_to_utf8(raw: bytes) -> bytes:
    """Safely transcode UTF-8-BOM / UTF-16 / Shift-JIS XML declarations into clean UTF-8 bytes for lxml."""
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
        text = _XML_DECL_ENC_RE.sub(r'\1UTF-8\2', text, count=1)
        return text.encode("utf-8")
    head = raw[:256].decode("ascii", errors="ignore")
    m = re.search(r'<\?xml\b[^?]*?encoding\s*=\s*["\']([^"\']+)["\']', head, re.IGNORECASE)
    if m:
        enc = m.group(1).strip().lower()
        if enc not in ("utf-8", "utf8"):
            try:
                text = raw.decode(enc)
                text = _XML_DECL_ENC_RE.sub(r'\1UTF-8\2', text, count=1)
                return text.encode("utf-8")
            except (LookupError, UnicodeDecodeError):
                pass
    try:
        raw.decode("utf-8")
        return raw
    except UnicodeDecodeError:
        for fallback in ("cp932", "shift_jis", "gb18030", "latin1"):
            try:
                text = raw.decode(fallback)
                text = _XML_DECL_ENC_RE.sub(r'\1UTF-8\2', text, count=1)
                return text.encode("utf-8")
            except UnicodeDecodeError:
                continue
        return raw


def _import_vsqx_native(content: bytes, name: str, source_path: Optional[str] = None) -> KanaProject:
    """
    Fault-tolerant, namespace-agnostic native VOCALOID 3/4/Piapro .vsqx parser using lxml.
    Preserves ALL <vsTrack> tracks (even without matching <mixer><vsUnit>), multi-part indices,
    preMeasure offsets, exact source coordinates for lossless multi-track in-place patching,
    and ignores unknown vendor extension tags that break strict xsdata schemas.
    """
    xml_bytes = _normalize_xml_encoding_to_utf8(content)
    try:
        root = parse_safe_xml(xml_bytes, strip_cdata=False)
    except etree.XMLSyntaxError as exc:
        raise ValueError(t("formats.vsqx.xml_parse_failed")) from exc
    root_name = _local_name(root.tag).lower()
    if root_name not in ("vsq4", "vsq3"):
        raise _UnsupportedVsqxRootError(
            t("formats.vsqx.invalid_root", root=root_name or t("formats.unknown"))
        )

    is_vsq4 = root_name == "vsq4"
    part_tag = "vsPart" if is_vsq4 else "musicalPart"
    pos_tag = "t" if is_vsq4 else "posTick"
    dur_tag = "dur" if is_vsq4 else "durTick"
    pitch_tag = "n" if is_vsq4 else "noteNum"
    vel_tag = "v" if is_vsq4 else "velocity"
    lyric_tag = "y" if is_vsq4 else "lyric"
    phoneme_tag = "p" if is_vsq4 else "phnms"
    track_name_tag = "name" if is_vsq4 else "trackName"
    track_no_tag = "tNo" if is_vsq4 else "vsTrackNo"
    ts_bar_tag = "m" if is_vsq4 else "posMes"
    ts_num_tag = "nu" if is_vsq4 else "nume"
    ts_den_tag = "de" if is_vsq4 else "denomi"
    tempo_pos_tag = "t" if is_vsq4 else "posTick"
    tempo_val_tag = "v" if is_vsq4 else "bpm"

    master = _find_child(root, "masterTrack")
    resolution = _child_int(master, "resolution", STANDARD_TPB) if master is not None else STANDARD_TPB
    if resolution <= 0:
        resolution = STANDARD_TPB
    scale = STANDARD_TPB / resolution
    pre_measure = max(0, _child_int(master, "preMeasure", 0)) if master is not None else 0

    raw_ts: list[tuple[int, int, int]] = []
    raw_tempos: list[tuple[int, float]] = []
    if master is not None:
        for ts_el in _find_children(master, "timeSig"):
            m_bar = max(0, _child_int(ts_el, ts_bar_tag, 0))
            nu = max(1, min(64, _child_int(ts_el, ts_num_tag, 4)))
            de = max(1, min(64, _child_int(ts_el, ts_den_tag, 4)))
            raw_ts.append((m_bar, nu, de))
        for tp_el in _find_children(master, "tempo"):
            t_pos = max(0, round(_child_int(tp_el, tempo_pos_tag, 0) * scale))
            raw_bpm = _child_int(tp_el, tempo_val_tag, 12000)
            bpm = round(raw_bpm / 100.0, 3) if raw_bpm > 0 else 120.0
            bpm = max(10.0, min(999.0, bpm))
            raw_tempos.append((t_pos, bpm))

    if not raw_ts:
        raw_ts = [(0, 4, 4)]
    raw_ts.sort(key=lambda x: x[0])

    # Compute tick_prefix corresponding to preMeasure bars
    tick_prefix = 0
    if pre_measure > 0:
        cur_bar = 0
        cur_nu, cur_de = raw_ts[0][1], raw_ts[0][2]
        for bar_idx, nu, de in raw_ts:
            if bar_idx >= pre_measure:
                break
            if bar_idx > cur_bar:
                tick_prefix += round((bar_idx - cur_bar) * STANDARD_TPB * 4 * cur_nu / cur_de)
                cur_bar = bar_idx
            cur_nu, cur_de = nu, de
        if pre_measure > cur_bar:
            tick_prefix += round((pre_measure - cur_bar) * STANDARD_TPB * 4 * cur_nu / cur_de)

    # Read mixer mute/solo state by track number when present (never drop tracks if missing)
    unit_state: dict[int, tuple[bool, bool]] = {}
    mixer_el = _find_child(root, "mixer")
    if mixer_el is not None:
        for u_idx, u_el in enumerate(_find_children(mixer_el, "vsUnit")):
            u_no = _child_int(u_el, track_no_tag, u_idx)
            muted = _child_int(u_el, "m" if is_vsq4 else "mute", 0) != 0
            solo = _child_int(u_el, "s" if is_vsq4 else "solo", 0) != 0
            unit_state[u_no] = (muted, solo)

    vs_tracks = _find_children(root, "vsTrack")
    # Inspect raw minimum note onset across all tracks to decide whether tick_prefix applies cleanly
    min_raw_onset: Optional[int] = None
    for vs_trk in vs_tracks:
        for part_el in _find_children(vs_trk, part_tag):
            p_pos = round(_child_int(part_el, pos_tag, 0) * scale)
            for note_el in _find_children(part_el, "note"):
                raw_start = p_pos + round(_child_int(note_el, pos_tag, 0) * scale)
                if min_raw_onset is None or raw_start < min_raw_onset:
                    min_raw_onset = raw_start

    effective_prefix = tick_prefix if (min_raw_onset is None or min_raw_onset >= tick_prefix) else 0

    # Shift time signatures & tempos relative to effective_prefix
    time_sigs: list[TimeSignaturePoint] = []
    if effective_prefix > 0 and pre_measure > 0:
        base_nu, base_de = raw_ts[0][1], raw_ts[0][2]
        for bar_idx, nu, de in raw_ts:
            if bar_idx <= pre_measure:
                base_nu, base_de = nu, de
            else:
                time_sigs.append(TimeSignaturePoint(bar_index=bar_idx - pre_measure, numerator=nu, denominator=de))
        time_sigs.insert(0, TimeSignaturePoint(bar_index=0, numerator=base_nu, denominator=base_de))
    else:
        for bar_idx, nu, de in raw_ts:
            time_sigs.append(TimeSignaturePoint(bar_index=bar_idx, numerator=nu, denominator=de))
    if not time_sigs or time_sigs[0].bar_index > 0:
        time_sigs.insert(0, TimeSignaturePoint(bar_index=0, numerator=4, denominator=4))

    tempos: list[TempoPoint] = []
    if raw_tempos:
        raw_tempos.sort(key=lambda x: x[0])
        base_bpm = raw_tempos[0][1]
        seen_t: set[int] = set()
        for t_pos, bpm in raw_tempos:
            if t_pos <= effective_prefix:
                base_bpm = bpm
            else:
                shifted = t_pos - effective_prefix
                if shifted not in seen_t:
                    tempos.append(TempoPoint(position=shifted, bpm=bpm))
                    seen_t.add(shifted)
        tempos.insert(0, TempoPoint(position=0, bpm=base_bpm))
    else:
        tempos = [TempoPoint(position=0, bpm=120.0)]

    tracks: list[TrackItem] = []
    for t_idx, vs_trk in enumerate(vs_tracks):
        t_no = _child_int(vs_trk, track_no_tag, t_idx)
        trk_name = _child_text(vs_trk, track_name_tag, "").strip() or f"Vocal {t_idx + 1}"
        muted, solo = unit_state.get(t_no, (False, False))

        note_items: list[NoteItem] = []
        parts = _find_children(vs_trk, part_tag)
        for p_idx, part_el in enumerate(parts):
            part_pos = round(_child_int(part_el, pos_tag, 0) * scale)
            for n_idx, note_el in enumerate(_find_children(part_el, "note")):
                rel_t = round(_child_int(note_el, pos_tag, 0) * scale)
                dur = max(15, round(_child_int(note_el, dur_tag, 240) * scale))
                pitch = max(0, min(127, _child_int(note_el, pitch_tag, 60)))
                vel = max(1, min(127, _child_int(note_el, vel_tag, 64)))
                lyr = _child_text(note_el, lyric_tag, "").strip()
                ph = _child_text(note_el, phoneme_tag, "").strip() or None
                is_slur = lyr in ("-", "ー")
                abs_start = max(0, (part_pos + rel_t) - effective_prefix)
                note_items.append(
                    NoteItem(
                        id=f"n_{uuid.uuid4().hex[:10]}",
                        start_pos=abs_start,
                        length=dur,
                        original_length=dur,
                        key_number=pitch,
                        velocity=vel,
                        lyric=lyr,
                        phoneme=ph,
                        is_slur=is_slur,
                        source_track_index=t_idx,
                        source_part_index=p_idx,
                        source_note_index=n_idx,
                    )
                )

        note_items.sort(key=lambda x: (x.start_pos, x.key_number))
        raw_lyr = " ".join((n.lyric if not n.is_slur else "-") for n in note_items if n.lyric)
        secs, sls = auto_detect_structure(note_items, preserve_lyrics=True)
        trk_params = _extract_vsqx_part_params(
            parts,
            is_vsq4=is_vsq4,
            pos_tag=pos_tag,
            scale=scale,
            effective_prefix=effective_prefix,
        )
        tracks.append(
            TrackItem(
                id=f"trk_{t_idx}",
                index=t_idx,
                name=trk_name,
                track_type="singing",
                muted=muted,
                solo=solo,
                color=TRACK_PALETTE[t_idx % len(TRACK_PALETTE)],
                notes=note_items,
                sections=secs,
                slots=sls,
                raw_lyric_text=raw_lyr,
                params=trk_params,
            )
        )

    if not tracks:
        tracks.append(TrackItem(id="trk_0", index=0, name="Vocal 1", notes=[]))

    return KanaProject(
        project_id=uuid.uuid4().hex[:12],
        name=name,
        source_format="vsqx",
        source_path=source_path,
        can_in_place_patch=bool(source_path),
        ticks_per_beat=STANDARD_TPB,
        tempos=tempos,
        time_signatures=time_sigs,
        tracks=tracks,
        active_track_index=_select_initial_track_index(tracks),
        rules=VocalRulesConfig(target_engine=EngineType.V4),
        metadata={"vsqx_pre_measure_ticks": effective_prefix},
    )


def _import_midi_with_mido(midi_path: Path, name: str, source_path: Optional[str] = None) -> KanaProject:
    """
    High-fidelity MIDI importer tailored for DAW (Cubase / FL / Studio One) melodic exports.
    Preserves multi-track layouts, tempo maps, time signatures, and embedded UTF-8/Shift-JIS lyrics,
    while scaling ticks cleanly to 480 ticks/beat and resolving overlapping vocal notes.
    """
    mid = None
    for enc in ("utf-8", "cp932", "latin1"):
        try:
            mid = mido.MidiFile(str(midi_path), charset=enc)
            break
        except Exception:
            continue
    if mid is None:
        mid = mido.MidiFile(str(midi_path))
    tpb = mid.ticks_per_beat or STANDARD_TPB
    scale = STANDARD_TPB / tpb

    tempos: list[TempoPoint] = []
    time_sigs: list[TimeSignaturePoint] = []
    tracks: list[TrackItem] = []

    raw_tempos: list[tuple[int, float]] = []
    raw_ts: list[tuple[int, int, int]] = []
    for trk in mid.tracks:
        abs_t = 0
        for msg in trk:
            abs_t += msg.time
            scaled_t = round(abs_t * scale)
            if msg.type == "set_tempo":
                bpm = round(mido.tempo2bpm(msg.tempo), 3)
                raw_tempos.append((scaled_t, bpm))
            elif msg.type == "time_signature":
                raw_ts.append((scaled_t, msg.numerator, msg.denominator))

    if raw_tempos:
        raw_tempos.sort(key=lambda x: x[0])
        seen_t: set[int] = set()
        for pos, bpm in raw_tempos:
            if pos not in seen_t:
                tempos.append(TempoPoint(position=pos, bpm=bpm))
                seen_t.add(pos)
    if not tempos or tempos[0].position > 0:
        tempos.insert(0, TempoPoint(position=0, bpm=tempos[0].bpm if tempos else 120.0))

    if raw_ts:
        raw_ts.sort(key=lambda x: x[0])
        bar_idx = 0
        prev_tick = 0
        prev_num, prev_den = 4, 4
        for idx, (tick, num, den) in enumerate(raw_ts):
            if idx == 0:
                time_sigs.append(TimeSignaturePoint(bar_index=0, numerator=num, denominator=den))
                prev_tick, prev_num, prev_den = tick, num, den
            else:
                ticks_per_bar = round(STANDARD_TPB * 4 * prev_num / prev_den)
                if ticks_per_bar > 0:
                    bar_idx += max(1, round((tick - prev_tick) / ticks_per_bar))
                time_sigs.append(TimeSignaturePoint(bar_index=bar_idx, numerator=num, denominator=den))
                prev_tick, prev_num, prev_den = tick, num, den
    else:
        time_sigs.append(TimeSignaturePoint(bar_index=0, numerator=4, denominator=4))

    track_counter = 0
    for trk in mid.tracks:
        abs_t = 0
        track_name = ""
        active_notes: dict[tuple[int, int], list[tuple[int, int]]] = {}
        lyrics_by_tick: dict[int, str] = {}
        extracted: list[NoteItem] = []

        for msg in trk:
            abs_t += msg.time
            scaled_t = round(abs_t * scale)
            if msg.type == "track_name" and msg.name:
                track_name = msg.name.strip()
            elif msg.type == "lyrics" and msg.text:
                lyrics_by_tick[scaled_t] = msg.text.strip()
            elif msg.type == "note_on" and msg.velocity > 0:
                key = (msg.channel, msg.note)
                active_notes.setdefault(key, []).append((scaled_t, msg.velocity))
            elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                key = (msg.channel, msg.note)
                starts = active_notes.get(key)
                if starts:
                    start_t, vel = starts.pop(0)
                    dur = max(30, scaled_t - start_t)
                    lyr = lyrics_by_tick.pop(start_t, "")
                    extracted.append(
                        NoteItem(
                            id=f"n_{uuid.uuid4().hex[:10]}",
                            start_pos=start_t,
                            length=dur,
                            original_length=dur,
                            key_number=msg.note,
                            velocity=max(1, min(127, int(vel))),
                            lyric=lyr,
                            is_slur=lyr in ("-", "ー"),
                            source_track_index=track_counter,
                            source_note_index=len(extracted),
                        )
                    )

        if extracted:
            extracted.sort(key=lambda n: (n.start_pos, n.key_number))
            for i in range(len(extracted) - 1):
                curr = extracted[i]
                nxt = extracted[i + 1]
                if curr.start_pos == nxt.start_pos:
                    continue
                if curr.start_pos + curr.length > nxt.start_pos:
                    curr.length = max(30, nxt.start_pos - curr.start_pos)
                    curr.original_length = curr.length

            raw_lyrics = " ".join(n.lyric for n in extracted if n.lyric)
            secs, sls = auto_detect_structure(extracted, preserve_lyrics=bool(raw_lyrics))
            tracks.append(
                TrackItem(
                    id=f"trk_{track_counter}",
                    index=track_counter,
                    name=track_name or f"Track {track_counter + 1}",
                    track_type="singing",
                    color=TRACK_PALETTE[track_counter % len(TRACK_PALETTE)],
                    notes=extracted,
                    sections=secs,
                    slots=sls,
                    raw_lyric_text=raw_lyrics,
                )
            )
            track_counter += 1

    if not tracks:
        tracks.append(TrackItem(id="trk_0", index=0, name="Vocal 1", notes=[]))

    return KanaProject(
        project_id=uuid.uuid4().hex[:12],
        name=name,
        source_format="mid",
        source_path=source_path,
        can_in_place_patch=False,
        ticks_per_beat=STANDARD_TPB,
        tempos=tempos,
        time_signatures=time_sigs,
        tracks=tracks,
        active_track_index=_select_initial_track_index(tracks),
        rules=VocalRulesConfig(target_engine=EngineType.V4),
    )


def import_project_from_bytes(
    filename: str,
    content: bytes,
    source_path: Optional[str] = None,
) -> KanaProject:
    """Import any supported virtual singer / DAW project file into KanaProject."""
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError(t("formats.import.file_too_large"))

    p = Path(filename)
    ext = p.suffix.lower()
    stem = sanitize_filename_stem(p.stem, fallback="Untitled")

    if ext in (".utatan", ".kroll"):
        try:
            data = json.loads(content.decode("utf-8"))
            proj = KanaProject.model_validate(data)
        except Exception as exc:
            raise ValueError(t("formats.import.native_parse_failed", ext=ext)) from exc
        if source_path is not None:
            # Locally opened authorized .utatan/.kroll draft can save directly back to itself
            proj.source_path = source_path
            proj.source_format = ext.lstrip(".")
            proj.can_in_place_patch = False
        else:
            # Never trust embedded local filesystem paths from an uploaded draft
            proj.source_path = None
            proj.can_in_place_patch = False
        if proj.tracks:
            proj.active_track_index = max(0, min(proj.active_track_index, len(proj.tracks) - 1))
        return proj

    if ext not in (".mid", ".midi") and ext not in EXT_TO_PLUGIN:
        raise ValueError(t("formats.import.unsupported_file_format", ext=ext or t("formats.no_extension")))

    # Pre-validate ZIP / XML containers safely (defends against prepended-junk ZIPs & UTF-16/UTF-32 XML XXE)
    if ext in _ALWAYS_ZIP_EXTS or content.startswith(b"PK\x03\x04") or zipfile.is_zipfile(io.BytesIO(content)):
        validate_zip_bytes_safe(content)
    elif ext in _XML_EXTS or content.lstrip()[:24].replace(b"\x00", b"").startswith(b"<?xml"):
        assert_safe_xml_bytes(content)

    # Native fault-tolerant VSQX 3/4 importer (handles missing xmlns, extra vendor tags, multi-track & preMeasure)
    if ext == ".vsqx":
        try:
            return _import_vsqx_native(content, name=stem, source_path=source_path)
        except _UnsupportedVsqxRootError:
            # Fall back to LibreSVIP ONLY for unexpected root element, never for XML security rejections
            plugin = plugin_manager.get_plugin("svs", "vsqx")
            if plugin is None:
                raise
            logger.warning("Native VSQX parser fell back to LibreSVIP for %s", filename)

    with tempfile.TemporaryDirectory() as td:
        tmp_file = Path(td) / f"input{ext}"
        tmp_file.write_bytes(content)

        if ext in (".mid", ".midi"):
            return _import_midi_with_mido(tmp_file, name=stem, source_path=source_path)

        plugin_id = EXT_TO_PLUGIN[ext]
        plugin = plugin_manager.get_plugin("svs", plugin_id)
        if plugin is None:
            raise RuntimeError(t("formats.import.missing_plugin", ext=ext, plugin_id=plugin_id))

        try:
            svip_proj: SvipProject = plugin.load(tmp_file, {})
        except Exception as exc:
            logger.exception("LibreSVIP plugin %s failed on %s", plugin_id, filename)
            raise ValueError(
                t("formats.import.plugin_parse_failed", ext=ext, error_type=type(exc).__name__)
            ) from exc

    time_sigs = [
        TimeSignaturePoint(
            bar_index=max(0, int(ts.bar_index)),
            numerator=max(1, min(64, int(ts.numerator))),
            denominator=max(1, min(64, int(ts.denominator))),
        )
        for ts in (svip_proj.time_signature_list or [])
    ] or [TimeSignaturePoint(bar_index=0, numerator=4, denominator=4)]

    if plugin_id == "ustx":
        svip_first_bar_tick = STANDARD_TPB * 4
        allow_svip_pitch = _ustx_has_explicit_pitch_edits(content)
    elif plugin_id == "svp":
        svip_first_bar_tick = (
            round(svip_proj.time_signature_list[0].bar_length())
            if svip_proj.time_signature_list
            else STANDARD_TPB * 4
        )
        allow_svip_pitch = _svp_has_explicit_pitch_edits(content)
    else:
        svip_first_bar_tick = (
            round(svip_proj.time_signature_list[0].bar_length())
            if svip_proj.time_signature_list
            else STANDARD_TPB * 4
        )
        allow_svip_pitch = True

    raw_svip_tempos = list(svip_proj.song_tempo_list or [])
    if plugin_id in _SHIFTED_TEMPO_IMPORT_PLUGINS and raw_svip_tempos:
        raw_svip_tempos = skip_tempo_list(raw_svip_tempos, svip_first_bar_tick)

    tempos = [
        TempoPoint(position=max(0, int(t.position)), bpm=max(10.0, min(999.0, float(t.bpm))))
        for t in raw_svip_tempos
    ] or [TempoPoint(position=0, bpm=120.0)]

    tracks: list[TrackItem] = []
    singing_idx = 0
    for trk in svip_proj.track_list:
        if isinstance(trk, SvipSingingTrack):
            note_items: list[NoteItem] = []
            for n_idx, n in enumerate(trk.note_list):
                lyr = (n.lyric or "").strip()
                is_slur = lyr in ("-", "ー")
                note_items.append(
                    NoteItem(
                        id=f"n_{uuid.uuid4().hex[:10]}",
                        start_pos=max(0, int(n.start_pos)),
                        length=max(15, int(n.length)),
                        original_length=max(15, int(n.length)),
                        key_number=max(0, min(127, int(n.key_number))),
                        lyric=lyr,
                        phoneme=n.pronunciation or None,
                        is_slur=is_slur,
                        source_track_index=singing_idx,
                        source_part_index=0,
                        source_note_index=n_idx,
                    )
                )
            note_items.sort(key=lambda x: (x.start_pos, x.key_number))
            raw_lyr = " ".join(
                (n.lyric if not n.is_slur else "-") for n in note_items if n.lyric
            )
            secs, sls = auto_detect_structure(note_items, preserve_lyrics=True)
            trk_params = _extract_params_from_svip_track(
                trk,
                note_items,
                svip_first_bar_tick,
                allow_pitch=allow_svip_pitch,
            )
            tracks.append(
                TrackItem(
                    id=f"trk_{singing_idx}",
                    index=singing_idx,
                    name=trk.title or f"Vocal {singing_idx + 1}",
                    track_type="singing",
                    muted=bool(getattr(trk, "mute", False)),
                    solo=bool(getattr(trk, "solo", False)),
                    color=TRACK_PALETTE[singing_idx % len(TRACK_PALETTE)],
                    notes=note_items,
                    sections=secs,
                    slots=sls,
                    raw_lyric_text=raw_lyr,
                    params=trk_params,
                )
            )
            singing_idx += 1

    if not tracks:
        tracks.append(TrackItem(id="trk_0", index=0, name="Vocal 1", notes=[]))

    detected_engine = _guess_engine_from_ext(ext)
    return KanaProject(
        project_id=uuid.uuid4().hex[:12],
        name=stem,
        source_format=ext.lstrip("."),
        source_path=source_path,
        can_in_place_patch=bool(source_path and ext in IN_PLACE_PATCHABLE_EXTS),
        ticks_per_beat=STANDARD_TPB,
        tempos=tempos,
        time_signatures=time_sigs,
        tracks=tracks,
        active_track_index=_select_initial_track_index(tracks),
        rules=VocalRulesConfig(target_engine=detected_engine),
    )


def _export_midi_with_mido(project: KanaProject) -> bytes:
    """Export KanaProject as clean Standard MIDI Type 1 with UTF-8 lyric meta events."""
    mid = mido.MidiFile(type=1, ticks_per_beat=STANDARD_TPB, charset="utf-8")

    meta_track = mido.MidiTrack()
    meta_track.append(mido.MetaMessage("track_name", name=project.name or "TempoMap", time=0))
    meta_events: list[tuple[int, mido.MetaMessage]] = []
    for t in sorted(project.tempos, key=lambda x: x.position):
        meta_events.append((max(0, t.position), mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(t.bpm), time=0)))
    cur_bar = 0
    cur_tick = 0
    prev_num, prev_den = 4, 4
    for idx, ts in enumerate(sorted(project.time_signatures, key=lambda x: x.bar_index)):
        if idx > 0:
            ticks_per_bar = round(STANDARD_TPB * 4 * prev_num / prev_den)
            cur_tick += max(0, ts.bar_index - cur_bar) * ticks_per_bar
        meta_events.append(
            (cur_tick, mido.MetaMessage("time_signature", numerator=ts.numerator, denominator=ts.denominator, time=0))
        )
        cur_bar = ts.bar_index
        prev_num, prev_den = ts.numerator, ts.denominator
    meta_events.sort(key=lambda pair: pair[0])
    last_t = 0
    for tick, msg in meta_events:
        msg.time = max(0, tick - last_t)
        meta_track.append(msg)
        last_t = tick
    meta_track.append(mido.MetaMessage("end_of_track", time=0))
    mid.tracks.append(meta_track)

    slur_sym = slur_symbol_for_engine(project.rules.target_engine)
    for trk in project.tracks:
        mtrk = mido.MidiTrack()
        mtrk.append(mido.MetaMessage("track_name", name=trk.name or "Vocal", time=0))
        events: list[tuple[int, int, mido.Message | mido.MetaMessage]] = []
        for note in sorted(trk.notes, key=lambda n: (n.start_pos, n.key_number)):
            start = max(0, note.start_pos)
            end = start + max(15, note.length)
            lyr = slur_sym if note.is_slur else (note.lyric or "")
            if lyr:
                events.append((start, 0, mido.MetaMessage("lyrics", text=lyr, time=0)))
            events.append((start, 1, mido.Message("note_on", note=note.key_number, velocity=max(1, min(127, note.velocity)), time=0)))
            events.append((end, -1, mido.Message("note_off", note=note.key_number, velocity=0, time=0)))
        events.sort(key=lambda item: (item[0], item[1]))
        prev = 0
        for tick, _, msg in events:
            msg.time = max(0, tick - prev)
            mtrk.append(msg)
            prev = tick
        mtrk.append(mido.MetaMessage("end_of_track", time=0))
        mid.tracks.append(mtrk)

    buf = io.BytesIO()
    mid.save(file=buf)
    return buf.getvalue()


_VOCALOID_PLUGINS = {"vsqx", "vsq", "vpr", "vprx", "xvsq", "ppsf"}
_SVP_LANG_MAP: dict[LyricLanguage, tuple[str, str]] = {
    "ja": ("japanese", "romaji"),
    "zh": ("mandarin", "xsampa"),
    "en": ("english", "arpabet"),
}
_ACEP_LANG_MAP: dict[LyricLanguage, str] = {
    "ja": "JPN",
    "zh": "CHN",
    "en": "ENG",
}


def _build_slot_lang_map(track: TrackItem) -> dict[str, LyricLanguage]:
    return {
        sl.id: sl.lyric_language
        for sl in track.slots
        if sl.lyric_language is not None
    }


def _resolve_note_export_lang(
    note: NoteItem,
    track: Optional[TrackItem],
    slot_lang_by_id: dict[str, LyricLanguage],
    track_lang: LyricLanguage,
) -> LyricLanguage:
    """Resolve four-level export language: note > phrase slot > track > project default."""
    if note.lyric_language is not None:
        return note.lyric_language
    if note.slot_id and note.slot_id in slot_lang_by_id:
        return slot_lang_by_id[note.slot_id]
    if note.slot_id is None and slot_lang_by_id and track is not None and track.slots:
        for sl in track.slots:
            if sl.lyric_language is not None and (
                sl.start_tick <= note.start_pos < sl.end_tick
                or (sl.start_tick == sl.end_tick and note.start_pos == sl.start_tick)
            ):
                return sl.lyric_language
    return track_lang


def _resolve_ja_vocaloid_phoneme(
    note: NoteItem,
    lyr: str,
    prev_lyric: Optional[str],
) -> str:
    """Resolve VOCALOID Japanese X-SAMPA safely, converting non-ASCII kana/kanji phoneme hints if present."""
    if note.is_slur:
        return "-"
    if note.phoneme:
        ph = note.phoneme.strip()
        if ph and ph.isascii():
            return ph
        if ph:
            return resolve_vocaloid_phoneme(ph, prev_lyric=prev_lyric)
    return resolve_vocaloid_phoneme(lyr, prev_lyric=prev_lyric)


def _track_has_non_japanese_notes(track: TrackItem, track_lang: LyricLanguage) -> bool:
    if track_lang != "ja":
        return True
    slot_map = _build_slot_lang_map(track)
    if any(lg != "ja" for lg in slot_map.values()):
        return True
    return any(
        _resolve_note_export_lang(n, track, slot_map, track_lang) != "ja"
        for n in track.notes
    )


def _has_multilang_overrides(project: KanaProject, default_export_lang: LyricLanguage) -> bool:
    proj_lang = project.rules.lyric_language
    for trk in project.tracks:
        trk_lang = trk.lyric_language or proj_lang
        if trk_lang != default_export_lang:
            return True
        slot_map = _build_slot_lang_map(trk)
        for lg in slot_map.values():
            if lg != trk_lang:
                return True
        for n in trk.notes:
            if _resolve_note_export_lang(n, trk, slot_map, trk_lang) != trk_lang:
                return True
    return False


@lru_cache(maxsize=2)
def _get_ds_phoneme_dict(dict_name: str) -> dict[str, str]:
    try:
        from libresvip.plugins.ds.utils.phoneme_dict import get_opencpop_dict

        return dict(get_opencpop_dict(dict_name))
    except Exception:
        return {}


def _kana_to_diffsinger_romaji(lyric: str) -> str:
    """Convert Japanese kana/romaji lyric to a valid key in DiffSinger japanese_dict_full.txt."""
    s = lyric.strip()
    if not s or s in ("-", "ー"):
        return "a"
    if s in ("っ", "ッ", "cl"):
        return "cl"
    if s in ("ん", "ン", "n", "n'"):
        return "n"
    romaji = wanakana.to_romaji(s).lower().replace("'", "").replace("-", "")
    romaji = re.sub(r"[^a-z]", "", romaji)
    if romaji in ("nn", "m"):
        return "n"
    if romaji == "ltsu" or romaji == "xtu" or romaji == "xtsu":
        return "cl"
    return romaji or "a"


@lru_cache(maxsize=1)
def _get_opencpop_keys() -> frozenset[str]:
    try:
        from libresvip.plugins.ds.utils.phoneme_dict import get_opencpop_dict

        return frozenset(get_opencpop_dict("opencpop-extension").keys())
    except Exception:
        return frozenset()


def _chinese_to_diffsinger_pinyin(text: str) -> str:
    """Convert Chinese character or pinyin into a valid opencpop-extension DiffSinger key."""
    s = (text or "").strip()
    if not s or s in ("-", "ー"):
        return "a"
    pys = normalize_chinese_pinyin(s)
    opencpop = _get_opencpop_keys()
    for py in pys:
        if not opencpop or py in opencpop:
            return py
    return "a"


def _chinese_to_vocaloid_xsampa(pinyin_or_lyric: str) -> str:
    """Resolve Chinese pinyin/lyric to VOCALOID Mandarin X-SAMPA (falling back to pinyin, never Japanese)."""
    pys = normalize_chinese_pinyin(pinyin_or_lyric)
    py = pys[0] if pys else (pinyin_or_lyric.strip().lower() or "a")
    try:
        from libresvip.core.lyric_phoneme.chinese.vocaloid_xsampa import pinyin2xsampa

        hit = pinyin2xsampa.get(py)
        if hit:
            return hit
    except Exception:
        pass
    return py


_XML_ILLEGAL_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _sanitize_xml_cdata_text(text: str, fallback: str = "") -> str:
    """Strip XML 1.0 illegal control characters and neutralize ']]>' before wrapping in etree.CDATA."""
    cleaned = _XML_ILLEGAL_CTRL_RE.sub("", text or "")
    if "]]>" in cleaned:
        cleaned = cleaned.replace("]]>", "]] >")
    return cleaned if cleaned else fallback


def _finalize_multilang_vsqx(
    xml_bytes: bytes,
    notes: list[NoteItem],
    lyric_language: LyricLanguage,
    track_index: int = 0,
    track: Optional[TrackItem] = None,
) -> bytes:
    """Preserve per-note Japanese/Chinese/English lyrics and language-native phonemes in exported VSQX."""
    root = parse_safe_xml(_normalize_xml_encoding_to_utf8(xml_bytes), strip_cdata=False)
    is_vsq4 = _local_name(root.tag).lower() == "vsq4"
    part_tag = "vsPart" if is_vsq4 else "musicalPart"
    lyric_tag = "y" if is_vsq4 else "lyric"
    phoneme_tag = "p" if is_vsq4 else "phnms"
    lang_bs = "0" if lyric_language == "ja" else ("4" if lyric_language == "zh" else "1")

    vs_tracks = _find_children(root, "vsTrack")
    if not vs_tracks or track_index >= len(vs_tracks):
        return xml_bytes
    parts = _find_children(vs_tracks[track_index], part_tag)
    if not parts:
        return xml_bytes

    for part in parts:
        for singer in _find_children(part, "singer"):
            bs_el = _find_child(singer, "bs")
            if bs_el is not None:
                bs_el.text = lang_bs

    xml_notes: list[Any] = []
    for part in parts:
        xml_notes.extend(_find_children(part, "note"))
    sorted_notes = sorted(notes, key=lambda n: (n.start_pos, n.key_number))
    slot_lang_by_id = _build_slot_lang_map(track) if track is not None else {}

    def _ns_tag(parent: Any, local: str) -> str:
        t = parent.tag
        if isinstance(t, str) and t.startswith("{") and "}" in t:
            return f"{t.split('}', 1)[0]}}}{local}"
        return local

    prev_lyric: Optional[str] = None
    for note_el, note in zip(xml_notes, sorted_notes):
        note_lang = _resolve_note_export_lang(note, track, slot_lang_by_id, lyric_language)
        default_lyr = "あ" if note_lang == "ja" else ("啊" if note_lang == "zh" else "la")
        default_ph = "a" if note_lang != "en" else "ah"
        lyr_val = "-" if note.is_slur else (note.lyric or default_lyr)
        if note.is_slur:
            ph_val = "-"
        elif note_lang == "ja":
            ph_val = _resolve_ja_vocaloid_phoneme(note, lyr_val, prev_lyric=prev_lyric)
        elif note_lang == "zh":
            ph_val = _chinese_to_vocaloid_xsampa(note.phoneme or lyr_val)
        else:
            ph_val = note.phoneme or english_text_to_arpabet(lyr_val)

        safe_lyr = _sanitize_xml_cdata_text(lyr_val, fallback=default_lyr)
        safe_ph = _sanitize_xml_cdata_text(ph_val, fallback=default_ph)

        y_el = _find_child(note_el, lyric_tag)
        if y_el is None:
            y_el = etree.SubElement(note_el, _ns_tag(note_el, lyric_tag))
        y_el.text = etree.CDATA(safe_lyr)

        p_el = _find_child(note_el, phoneme_tag)
        if p_el is None:
            p_el = etree.SubElement(note_el, _ns_tag(note_el, phoneme_tag))
        p_el.text = etree.CDATA(safe_ph)
        if "lock" in p_el.attrib:
            del p_el.attrib["lock"]

        if not note.is_slur:
            prev_lyric = lyr_val

    return etree.tostring(root, encoding="UTF-8", xml_declaration=True, pretty_print=False)


def _finalize_multilang_vpr(
    vpr_bytes: bytes,
    notes: list[NoteItem],
    lyric_language: LyricLanguage,
    track_index: int = 0,
    track: Optional[TrackItem] = None,
) -> bytes:
    """Preserve per-note Japanese/Chinese/English lyrics, langID, and native phonemes in exported VPR archive."""
    src_buf = io.BytesIO(vpr_bytes)
    out_buf = io.BytesIO()

    with zipfile.ZipFile(src_buf, "r") as zin:
        infos = zin.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            return vpr_bytes
        seq_info = None
        for info in infos:
            assert_safe_zip_entry_name(info.filename)
            if info.filename.lower().endswith("sequence.json"):
                seq_info = info
        if seq_info is None:
            return vpr_bytes

        seq_raw = read_zip_entry_limited(zin, seq_info, MAX_ZIP_ENTRY_BYTES)
        seq_data = json.loads(seq_raw.decode("utf-8"))
        vocal_tracks = [t for t in seq_data.get("tracks", []) if t.get("type", 0) != 1]
        if not vocal_tracks or track_index >= len(vocal_tracks):
            return vpr_bytes

        vpr_notes: list[dict[str, Any]] = []
        for part in vocal_tracks[track_index].get("parts", []):
            vpr_notes.extend(part.get("notes", []))

        sorted_notes = sorted(notes, key=lambda n: (n.start_pos, n.key_number))
        slot_lang_by_id = _build_slot_lang_map(track) if track is not None else {}
        prev_lyric: Optional[str] = None
        for n_obj, note in zip(vpr_notes, sorted_notes):
            note_lang = _resolve_note_export_lang(note, track, slot_lang_by_id, lyric_language)
            note_lang_id = 0 if note_lang == "ja" else (4 if note_lang == "zh" else 1)
            default_lyr = "あ" if note_lang == "ja" else ("啊" if note_lang == "zh" else "la")
            lyr_val = "-" if note.is_slur else (note.lyric or default_lyr)
            if note.is_slur:
                ph_val = "-"
            elif note_lang == "ja":
                ph_val = _resolve_ja_vocaloid_phoneme(note, lyr_val, prev_lyric=prev_lyric)
            elif note_lang == "zh":
                ph_val = _chinese_to_vocaloid_xsampa(note.phoneme or lyr_val)
            else:
                ph_val = note.phoneme or english_text_to_arpabet(lyr_val)
            n_obj["lyric"] = lyr_val
            n_obj["phoneme"] = ph_val
            n_obj["langID"] = note_lang_id
            n_obj["isProtected"] = False
            if not note.is_slur:
                prev_lyric = lyr_val

        total_copied = 0
        with zipfile.ZipFile(out_buf, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for item in infos:
                assert_safe_zip_entry_name(item.filename)
                if item.is_dir():
                    zout.writestr(item, b"")
                    continue
                if item.filename == seq_info.filename:
                    payload = json.dumps(seq_data, ensure_ascii=False).encode("utf-8")
                else:
                    payload = read_zip_entry_limited(zin, item, MAX_ZIP_ENTRY_BYTES)
                total_copied += len(payload)
                if total_copied > MAX_ZIP_TOTAL_BYTES:
                    raise ValueError(t("formats.vpr.uncompressed_too_large"))
                zout.writestr(item, payload)

    return out_buf.getvalue()


def _finalize_multilang_svp(svp_bytes: bytes, project: KanaProject) -> bytes:
    """Write per-track database languageOverride and per-note attributes.languageOverride into SynthV .svp JSON."""
    has_trailing_nul = svp_bytes.endswith(b"\x00")
    try:
        svp_data = json.loads(svp_bytes.rstrip(b"\x00").decode("utf-8"))
    except Exception:
        return svp_bytes
    if not isinstance(svp_data, dict):
        return svp_bytes

    svp_tracks = svp_data.get("tracks")
    if not isinstance(svp_tracks, list):
        return svp_bytes

    proj_lang: LyricLanguage = project.rules.lyric_language
    for trk, svp_trk in zip(project.tracks, svp_tracks):
        if not isinstance(svp_trk, dict):
            continue
        track_lang: LyricLanguage = trk.lyric_language or proj_lang
        db_lang, db_phoneset = _SVP_LANG_MAP[track_lang]
        main_ref = svp_trk.get("mainRef")
        if isinstance(main_ref, dict):
            db = main_ref.get("database")
            if isinstance(db, dict):
                db["languageOverride"] = db_lang
                db["phonesetOverride"] = db_phoneset

        main_group = svp_trk.get("mainGroup")
        if not isinstance(main_group, dict):
            continue
        svp_notes = main_group.get("notes")
        if not isinstance(svp_notes, list):
            continue

        slot_lang_by_id = _build_slot_lang_map(trk)
        sorted_notes = sorted(trk.notes, key=lambda n: (n.start_pos, n.key_number))
        for svp_note, note in zip(svp_notes, sorted_notes):
            if not isinstance(svp_note, dict):
                continue
            note_lang = _resolve_note_export_lang(note, trk, slot_lang_by_id, track_lang)
            if note_lang != track_lang and not note.is_slur:
                n_lang, n_phoneset = _SVP_LANG_MAP[note_lang]
                attrs = svp_note.get("attributes")
                if not isinstance(attrs, dict):
                    attrs = {}
                    svp_note["attributes"] = attrs
                attrs["languageOverride"] = n_lang
                attrs["phonesetOverride"] = n_phoneset

    encoded = json.dumps(svp_data, ensure_ascii=False).encode("utf-8")
    return encoded + b"\x00" if has_trailing_nul else encoded


def _finalize_multilang_acep(acep_bytes: bytes, project: KanaProject) -> bytes:
    """Apply per-track and per-note language tags (JPN/CHN/ENG) inside exported ACE Studio .acep archives."""
    try:
        from libresvip.plugins.acep import acep_io
        from libresvip.plugins.acep.options import AcepSerialization

        with tempfile.TemporaryDirectory() as td:
            in_path = Path(td) / "in.acep"
            out_path = Path(td) / "out.acep"
            in_path.write_bytes(acep_bytes)
            acep_data = acep_io.decompress_ace_studio_project(in_path)
            if not isinstance(acep_data, dict):
                return acep_bytes
            ace_tracks = [
                t for t in (acep_data.get("tracks") or [])
                if isinstance(t, dict) and t.get("type") == "sing"
            ]
            proj_lang: LyricLanguage = project.rules.lyric_language
            for trk, ace_trk in zip(project.tracks, ace_tracks):
                track_lang: LyricLanguage = trk.lyric_language or proj_lang
                ace_trk["language"] = _ACEP_LANG_MAP[track_lang]
                slot_lang_by_id = _build_slot_lang_map(trk)
                sorted_notes = sorted(trk.notes, key=lambda n: (n.start_pos, n.key_number))
                ace_notes: list[tuple[dict[str, Any], dict[str, Any]]] = []
                for pat in (ace_trk.get("patterns") or []):
                    if isinstance(pat, dict):
                        pat["language"] = _ACEP_LANG_MAP[track_lang]
                        for an in (pat.get("notes") or []):
                            if isinstance(an, dict):
                                ace_notes.append((pat, an))
                pat_langs: dict[int, list[str]] = {}
                for (pat, an), note in zip(ace_notes, sorted_notes):
                    note_lang = _resolve_note_export_lang(note, trk, slot_lang_by_id, track_lang)
                    ace_lang = _ACEP_LANG_MAP[note_lang]
                    an["language"] = ace_lang
                    pat_langs.setdefault(id(pat), []).append(ace_lang)
                for pat in (ace_trk.get("patterns") or []):
                    if isinstance(pat, dict):
                        langs_in_pat = pat_langs.get(id(pat))
                        if langs_in_pat:
                            pat["language"] = langs_in_pat[0]
            acep_io.compress_ace_studio_project(acep_data, out_path, AcepSerialization.JSON)
            return out_path.read_bytes()
    except Exception as exc:
        logger.warning("Failed to post-process multilingual ACEP export: %s", exc)
        return acep_bytes


def _finalize_multilang_ds(
    ds_bytes: bytes,
    track: TrackItem,
    track_lang: LyricLanguage,
    default_export_lang: LyricLanguage,
) -> bytes:
    """Resolve per-note zh/ja/en phonemes inside LibreSVIP-generated .ds JSON."""
    try:
        items = json.loads(ds_bytes.decode("utf-8"))
    except Exception:
        return ds_bytes
    if not isinstance(items, list):
        return ds_bytes

    sorted_notes = sorted(track.notes, key=lambda n: (n.start_pos, n.key_number))
    slot_lang_by_id = _build_slot_lang_map(track)
    zh_dict = _get_ds_phoneme_dict("opencpop-extension")
    ja_dict = _get_ds_phoneme_dict("japanese_dict_full")
    note_cursor = 0

    for item in items:
        if not isinstance(item, dict):
            continue
        raw_text = item.get("text", "")
        text_tokens = raw_text.split() if isinstance(raw_text, str) else list(raw_text)
        raw_ph = item.get("ph_seq", "")
        old_phs = raw_ph.split() if isinstance(raw_ph, str) else list(raw_ph)
        raw_num = item.get("ph_num", "")
        old_nums = (
            [int(x) for x in raw_num.split()]
            if isinstance(raw_num, str)
            else [int(x) for x in raw_num]
        )
        if not text_tokens or len(text_tokens) != len(old_nums):
            continue

        new_phs: list[str] = []
        new_nums: list[int] = []
        ph_pos = 0
        for tok, cnt in zip(text_tokens, old_nums):
            seg_phs = old_phs[ph_pos : ph_pos + cnt]
            ph_pos += cnt
            if tok in ("SP", "AP"):
                new_phs.extend(seg_phs or [tok])
                new_nums.append(len(seg_phs or [tok]))
                continue
            while note_cursor < len(sorted_notes) and sorted_notes[note_cursor].is_slur:
                note_cursor += 1
            if note_cursor < len(sorted_notes):
                cur_note = sorted_notes[note_cursor]
                note_cursor += 1
                note_lang = _resolve_note_export_lang(cur_note, track, slot_lang_by_id, track_lang)
                if note_lang == "en":
                    arpa = (cur_note.phoneme or english_text_to_arpabet(cur_note.lyric or tok)).split()
                    arpa = [p for p in arpa if p and p != "-"] or ["ah"]
                    new_phs.extend(arpa)
                    new_nums.append(len(arpa))
                elif note_lang == "zh" and default_export_lang != "zh":
                    py = _chinese_to_diffsinger_pinyin(cur_note.phoneme or cur_note.lyric or tok)
                    zh_phs = (zh_dict.get(py) or py or "a").split()
                    new_phs.extend(zh_phs)
                    new_nums.append(len(zh_phs))
                elif note_lang == "ja" and default_export_lang != "ja":
                    ja_src = cur_note.lyric or tok
                    if cur_note.phoneme and not cur_note.phoneme.isascii():
                        ja_src = cur_note.phoneme
                    rom = _kana_to_diffsinger_romaji(ja_src)
                    ja_phs = (ja_dict.get(rom) or rom or "a").split()
                    new_phs.extend(ja_phs)
                    new_nums.append(len(ja_phs))
                else:
                    new_phs.extend(seg_phs or ["a"])
                    new_nums.append(len(seg_phs or ["a"]))
            else:
                if track_lang == "en":
                    arpa = english_text_to_arpabet(tok).split() or ["ah"]
                    new_phs.extend(arpa)
                    new_nums.append(len(arpa))
                else:
                    new_phs.extend(seg_phs or ["a"])
                    new_nums.append(len(seg_phs or ["a"]))

        item["ph_seq"] = " ".join(new_phs)
        item["ph_num"] = " ".join(str(x) for x in new_nums)

    return json.dumps(items, ensure_ascii=False, indent=2).encode("utf-8")


def _finalize_english_ds(ds_bytes: bytes, notes: list[NoteItem]) -> bytes:
    """Backwards-compatible wrapper for English DiffSinger .ds phoneme post-processing."""
    dummy_track = TrackItem(id="trk_0", index=0, name="Vocal", notes=notes, lyric_language="en")
    return _finalize_multilang_ds(ds_bytes, dummy_track, "en", "en")


def _build_svip_project(
    project: KanaProject,
    target_engine: EngineType,
    target_plugin: Optional[str] = None,
) -> SvipProject:
    """Convert KanaProject into a LibreSVIP Project tailored for target_engine / target_plugin and 4-level language."""
    plugin_id = target_plugin if target_plugin is not None else ENGINE_FORMAT_MAP[target_engine]["plugin"]
    is_ustx = plugin_id == "ustx"
    is_vvproj = plugin_id == "vvproj"
    slur_sym = "ー" if is_vvproj else slur_symbol_for_engine(target_engine)
    is_vocaloid = plugin_id in _VOCALOID_PLUGINS
    is_romaji_pron = plugin_id in ("ds", "nn")
    is_ascii_lyric = plugin_id == "nn"
    is_synthv = plugin_id in ("svp", "s5p")

    time_sigs = [
        SvipTimeSignature(
            bar_index=max(0, int(ts.bar_index)),
            numerator=int(ts.numerator),
            denominator=int(ts.denominator),
        )
        for ts in project.time_signatures
    ] or [SvipTimeSignature(bar_index=0, numerator=4, denominator=4)]

    first_bar_tick = max(1, round(time_sigs[0].bar_length()))

    raw_tempos: list[tuple[int, float]] = []
    for t in sorted(project.tempos or [], key=lambda tp: max(0, int(tp.position))):
        pos = max(0, int(t.position))
        bpm = float(t.bpm)
        if raw_tempos and raw_tempos[-1][0] == pos:
            raw_tempos[-1] = (pos, bpm)
        else:
            raw_tempos.append((pos, bpm))
    if not raw_tempos:
        raw_tempos = [(0, 120.0)]
    elif raw_tempos[0][0] > 0:
        raw_tempos.insert(0, (0, raw_tempos[0][1]))

    if plugin_id == "xvsq":
        half_bar = (
            first_bar_tick // 2
            if (first_bar_tick >= 2 and first_bar_tick % 2 == 0)
            else max(1, first_bar_tick)
        )
        snapped_tempos: list[tuple[int, float]] = []
        for pos, bpm in raw_tempos:
            if pos > 0:
                pos = max(half_bar, int(round(pos / half_bar)) * half_bar)
            if snapped_tempos and snapped_tempos[-1][0] == pos:
                snapped_tempos[-1] = (pos, bpm)
            else:
                snapped_tempos.append((pos, bpm))
        raw_tempos = snapped_tempos

    tempos = [SvipSongTempo(position=pos, bpm=bpm) for pos, bpm in raw_tempos]
    if plugin_id in _SHIFTED_TEMPO_EXPORT_PLUGINS:
        tempos = shift_tempo_list(tempos, first_bar_tick)

    proj_lang: LyricLanguage = project.rules.lyric_language
    svip_tracks: list[SvipSingingTrack] = []
    for trk in project.tracks:
        track_lang: LyricLanguage = trk.lyric_language or proj_lang
        slot_lang_by_id = _build_slot_lang_map(trk)
        svip_notes: list[SvipNote] = []
        prev_lyric: Optional[str] = None
        for note in sorted(trk.notes, key=lambda n: (n.start_pos, n.key_number)):
            lang: LyricLanguage = _resolve_note_export_lang(note, trk, slot_lang_by_id, track_lang)
            is_effective_slur = note.is_slur or (is_vvproj and note.lyric == "-")
            if lang == "ja":
                lyr = slur_sym if is_effective_slur else (note.lyric or "あ")
                pron: Optional[str] = None
                if is_vocaloid:
                    pron = _resolve_ja_vocaloid_phoneme(note, lyr, prev_lyric=prev_lyric)
                elif is_romaji_pron:
                    if note.is_slur:
                        pron = "-" if is_ascii_lyric else None
                    else:
                        ja_src = note.phoneme if (note.phoneme and not note.phoneme.isascii()) else lyr
                        rom = _kana_to_diffsinger_romaji(ja_src)
                        pron = rom
                        if is_ascii_lyric and not re.fullmatch(r"[\u4e00-\u9fff-]|[a-z]+", lyr):
                            lyr = rom
                elif is_synthv and lyr == "っ":
                    pron = "cl"
            elif lang == "zh":
                lyr = slur_sym if is_effective_slur else (note.lyric or "啊")
                pron = None
                if is_vocaloid:
                    pron = "-" if note.is_slur else (note.phoneme or _chinese_to_diffsinger_pinyin(lyr))
                elif is_romaji_pron:
                    if note.is_slur:
                        pron = "-" if is_ascii_lyric else None
                    else:
                        py = _chinese_to_diffsinger_pinyin(note.phoneme or lyr)
                        pron = py
                        if is_ascii_lyric and not re.fullmatch(r"[\u4e00-\u9fff-]|[a-z]+", lyr):
                            lyr = py
                elif is_synthv or is_ustx:
                    pron = note.custom_phoneme if (not note.is_slur and note.custom_phoneme) else None
                else:
                    pron = note.phoneme if not note.is_slur else None
            else:
                # English ('en')
                lyr = slur_sym if is_effective_slur else (note.lyric or "la")
                pron = None
                if is_vocaloid:
                    pron = "-" if note.is_slur else (note.phoneme or english_text_to_arpabet(lyr))
                elif is_romaji_pron:
                    if note.is_slur:
                        pron = "-" if is_ascii_lyric else None
                    else:
                        pron = "a"
                        if is_ascii_lyric and not re.fullmatch(r"[a-z]+", lyr.lower()):
                            lyr = "la"
                elif is_synthv or is_ustx:
                    pron = note.custom_phoneme if (not note.is_slur and note.custom_phoneme) else None
                else:
                    pron = note.phoneme if not note.is_slur else None

            if is_vocaloid:
                default_lyr = "あ" if lang == "ja" else ("啊" if lang == "zh" else "la")
                lyr = _sanitize_xml_cdata_text(lyr, fallback=default_lyr)
                if pron is not None:
                    pron = _sanitize_xml_cdata_text(pron, fallback="a" if lang != "en" else "ah")

            svip_notes.append(
                SvipNote(
                    start_pos=max(0, int(note.start_pos)),
                    length=max(15, int(note.length)),
                    key_number=max(0, min(127, int(note.key_number))),
                    lyric=lyr,
                    pronunciation=pron,
                )
            )
            if not note.is_slur:
                prev_lyric = lyr

        edited_params = _build_svip_edited_params(
            trk,
            project.tempos,
            project.ticks_per_beat,
            first_bar_tick,
        )
        track_kwargs: dict[str, Any] = {
            "title": (
                _sanitize_xml_cdata_text(trk.name or "Vocal", fallback="Vocal")
                if is_vocaloid
                else (trk.name or "Vocal")
            ),
            "mute": trk.muted,
            "solo": trk.solo,
            "note_list": svip_notes,
        }
        if edited_params is not None:
            track_kwargs["edited_params"] = edited_params
        svip_tracks.append(SvipSingingTrack(**track_kwargs))

    return SvipProject(
        song_tempo_list=tempos,
        time_signature_list=time_sigs,
        track_list=svip_tracks,
    )


def _language_output_options(
    target_engine: EngineType,
    lyric_language: LyricLanguage = "ja",
) -> dict[str, Any]:
    """Return language-appropriate export options for each LibreSVIP plugin."""
    if lyric_language == "zh":
        if target_engine == EngineType.V4:
            return {
                "vsqx_version": 4,
                "pretty_xml": True,
                "default_lang_id": 4,
                "default_singer_name": "Tianyi_CHN",
            }
        if target_engine == EngineType.V6:
            return {
                "is_ai_singer": True,
                "default_lang_id": 4,
                "default_singer_name": "Luo_Tianyi_Wan",
            }
        if target_engine == EngineType.SYNTHV:
            return {
                "version_compatibility": 135,
                "language_override": "mandarin",
                "write_phonemes": False,
            }
        if target_engine == EngineType.ACE:
            return {
                "lyric_language": "CHN",
            }
        if target_engine == EngineType.DIFFSINGER:
            return {
                "dict_name": "opencpop-extension",
            }
        return {}

    if lyric_language == "en":
        if target_engine == EngineType.V4:
            return {
                "vsqx_version": 4,
                "pretty_xml": True,
                "default_lang_id": 1,
                "default_singer_name": "MIKU_V4_English",
            }
        if target_engine == EngineType.V6:
            return {
                "is_ai_singer": True,
                "default_lang_id": 1,
                "default_singer_name": "ALLEN",
            }
        if target_engine == EngineType.SYNTHV:
            return {
                "version_compatibility": 135,
                "language_override": "english",
                "write_phonemes": False,
            }
        if target_engine == EngineType.ACE:
            return {
                "lyric_language": "ENG",
            }
        if target_engine == EngineType.DIFFSINGER:
            return {
                "dict_name": "opencpop-extension",
            }
        return {}

    # Default: Japanese ('ja') — preserve exact legacy behavior
    if target_engine == EngineType.V4:
        return {
            "vsqx_version": 4,
            "pretty_xml": True,
            "default_lang_id": 0,
            "default_singer_name": "MIKU_V4X_Original_EVEC",
        }
    if target_engine == EngineType.V6:
        return {
            "is_ai_singer": True,
            "default_lang_id": 0,
            "default_singer_name": "HARUKA",
        }
    if target_engine == EngineType.SYNTHV:
        return {
            "version_compatibility": 135,
            "language_override": "japanese",
            "write_phonemes": False,
        }
    if target_engine == EngineType.ACE:
        return {
            "lyric_language": "JPN",
        }
    if target_engine == EngineType.CEVIO:
        return {
            "default_singer_name": "さとうささら",
        }
    if target_engine == EngineType.DIFFSINGER:
        return {
            "dict_name": "japanese_dict_full",
        }
    return {}


def _japanese_output_options(target_engine: EngineType) -> dict[str, Any]:
    """Backwards-compatible alias returning Japanese export options."""
    return _language_output_options(target_engine, "ja")


def _fix_vsqx_tempo_premeasure_offset(raw: bytes) -> bytes:
    """Add <preMeasure> tick_prefix back onto t > 0 <masterTrack><tempo><t> emitted by LibreSVIP vsq4_generator."""
    try:
        root = parse_safe_xml(_normalize_xml_encoding_to_utf8(raw), strip_cdata=False)
    except Exception:
        return raw

    root_name = _local_name(root.tag).lower()
    if root_name not in ("vsq4", "vsq3"):
        return raw

    is_vsq4 = root_name == "vsq4"
    part_tag = "vsPart" if is_vsq4 else "musicalPart"
    pos_tag = "t" if is_vsq4 else "posTick"
    ts_bar_tag = "m" if is_vsq4 else "posMes"
    ts_num_tag = "nu" if is_vsq4 else "nume"
    ts_den_tag = "de" if is_vsq4 else "denomi"

    master = _find_child(root, "masterTrack")
    if master is None:
        return raw

    resolution = _child_int(master, "resolution", STANDARD_TPB)
    if resolution <= 0:
        resolution = STANDARD_TPB
    pre_measure = max(0, _child_int(master, "preMeasure", 0))
    if pre_measure <= 0:
        return raw

    raw_ts: list[tuple[int, int, int]] = []
    for ts_el in _find_children(master, "timeSig"):
        m_bar = max(0, _child_int(ts_el, ts_bar_tag, 0))
        nu = max(1, min(64, _child_int(ts_el, ts_num_tag, 4)))
        de = max(1, min(64, _child_int(ts_el, ts_den_tag, 4)))
        raw_ts.append((m_bar, nu, de))
    if not raw_ts:
        raw_ts = [(0, 4, 4)]
    raw_ts.sort(key=lambda x: x[0])

    tick_prefix = 0
    cur_bar = 0
    cur_nu, cur_de = raw_ts[0][1], raw_ts[0][2]
    for bar_idx, nu, de in raw_ts:
        if bar_idx >= pre_measure:
            break
        if bar_idx > cur_bar:
            tick_prefix += round((bar_idx - cur_bar) * resolution * 4 * cur_nu / cur_de)
            cur_bar = bar_idx
        cur_nu, cur_de = nu, de
    if pre_measure > cur_bar:
        tick_prefix += round((pre_measure - cur_bar) * resolution * 4 * cur_nu / cur_de)
    if tick_prefix <= 0:
        return raw

    first_part_t: Optional[int] = None
    for vs_trk in _find_children(root, "vsTrack"):
        parts = _find_children(vs_trk, part_tag)
        if parts:
            first_part_t = _child_int(parts[0], pos_tag, 0)
            break
    if first_part_t is None or first_part_t < tick_prefix:
        return raw

    changed = False
    for tp_el in _find_children(master, "tempo"):
        t_el = _find_child(tp_el, pos_tag)
        if t_el is None or not t_el.text:
            continue
        try:
            raw_val = float(t_el.text.strip())
            if not math.isfinite(raw_val):
                continue
            t_val = int(round(raw_val))
        except (ValueError, OverflowError):
            continue
        if t_val > 0:
            t_el.text = str(t_val + tick_prefix)
            changed = True

    if not changed:
        return raw
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True, pretty_print=False)


def _fix_musicxml_measure_order(raw: bytes) -> bytes:
    """Move measure-level <attributes>/<direction>/<sound> ahead of <note> in LibreSVIP-exported MusicXML."""
    try:
        root = parse_safe_xml(_normalize_xml_encoding_to_utf8(raw), strip_cdata=False)
    except Exception:
        return raw
    if _local_name(root.tag).lower() != "score-partwise":
        return raw

    priority = {"attributes": 0, "direction": 1, "sound": 2}
    changed = False
    for part_el in _find_children(root, "part"):
        for measure_el in _find_children(part_el, "measure"):
            children = list(measure_el)
            if len(children) <= 1:
                continue
            ordered = sorted(children, key=lambda el: priority.get(_local_name(el.tag), 3))
            if ordered != children:
                for child in children:
                    measure_el.remove(child)
                for child in ordered:
                    measure_el.append(child)
                changed = True

    if not changed:
        return raw
    doctype = root.getroottree().docinfo.doctype or None
    return etree.tostring(
        root,
        encoding="UTF-8",
        xml_declaration=True,
        doctype=doctype,
        pretty_print=False,
    )


def _postprocess_exported_bytes(
    raw: bytes,
    project: KanaProject,
    plugin_id: str,
    default_export_lang: Optional[LyricLanguage] = None,
) -> bytes:
    """Apply four-level language-aware post-processing after LibreSVIP dump."""
    proj_lang: LyricLanguage = project.rules.lyric_language
    eff_default_lang: LyricLanguage = default_export_lang or proj_lang
    if plugin_id == "vsqx":
        raw = _fix_vsqx_tempo_premeasure_offset(raw)
        for idx, trk in enumerate(project.tracks):
            trk_lang: LyricLanguage = trk.lyric_language or proj_lang
            if not _track_has_non_japanese_notes(trk, trk_lang):
                raw = ensure_vsqx_japanese_phonemes(raw, trk.notes, track_index=idx, sync_geometry=False)
            else:
                raw = _finalize_multilang_vsqx(raw, trk.notes, trk_lang, track_index=idx, track=trk)
    elif plugin_id == "musicxml":
        raw = _fix_musicxml_measure_order(raw)
    elif plugin_id == "vpr":
        for idx, trk in enumerate(project.tracks):
            trk_lang = trk.lyric_language or proj_lang
            if not _track_has_non_japanese_notes(trk, trk_lang):
                raw = ensure_vpr_japanese_phonemes(raw, trk.notes, track_index=idx, sync_geometry=False)
            else:
                raw = _finalize_multilang_vpr(raw, trk.notes, trk_lang, track_index=idx, track=trk)
    elif plugin_id == "ccs":
        for idx, trk in enumerate(project.tracks):
            trk_lang = trk.lyric_language or proj_lang
            if not _track_has_non_japanese_notes(trk, trk_lang):
                raw = patch_ccs_bytes(raw, trk.notes, track_index=idx, sync_geometry=False)
    elif plugin_id == "svp":
        if _has_multilang_overrides(project, eff_default_lang):
            raw = _finalize_multilang_svp(raw, project)
    elif plugin_id == "acep":
        if _has_multilang_overrides(project, eff_default_lang):
            raw = _finalize_multilang_acep(raw, project)
    elif plugin_id == "ds" and project.tracks:
        active_idx = max(0, min(project.active_track_index, len(project.tracks) - 1))
        active_trk = project.tracks[active_idx]
        active_trk_lang: LyricLanguage = active_trk.lyric_language or proj_lang
        slot_map = _build_slot_lang_map(active_trk)
        note_langs = {
            _resolve_note_export_lang(n, active_trk, slot_map, active_trk_lang)
            for n in active_trk.notes
        }
        if "en" in note_langs or any(lg != eff_default_lang for lg in note_langs):
            raw = _finalize_multilang_ds(raw, active_trk, active_trk_lang, eff_default_lang)
    return raw


def export_project_to_bytes(
    project: KanaProject,
    target_engine: EngineType,
    target_plugin: Optional[str] = None,
) -> tuple[bytes, str]:
    """
    Export KanaProject to the target engine or any LibreSVIP virtual synth plugin format.
    Returns (file_bytes, suggested_filename).
    """
    safe_stem = sanitize_filename_stem(project.name, fallback="Untitled")
    proj_lang: LyricLanguage = project.rules.lyric_language
    active_idx = max(0, min(project.active_track_index, len(project.tracks) - 1)) if project.tracks else 0
    default_export_lang: LyricLanguage = (
        (project.tracks[active_idx].lyric_language or proj_lang)
        if project.tracks
        else proj_lang
    )

    if target_plugin:
        clean_plugin = target_plugin.strip().lower()
        if clean_plugin in _EXCLUDED_NON_PROJECT_PLUGINS:
            raise ValueError(t("formats.export.non_project_plugin", plugin=clean_plugin))
        if clean_plugin == "mid":
            return _export_midi_with_mido(project), f"{safe_stem}.mid"
        plugin = plugin_manager.get_plugin("svs", clean_plugin)
        if plugin is None:
            raise RuntimeError(t("formats.export.plugin_unavailable", plugin=clean_plugin))
        if issubclass(plugin, ReadOnlyConverterMixin):
            raise ValueError(t("formats.export.read_only_plugin", plugin=clean_plugin))
        info = getattr(plugin, "info", None)
        out_sfx = getattr(info, "suffix", "") or clean_plugin
        ext = out_sfx.lower() if out_sfx.startswith(".") else f".{out_sfx.lower()}"
        out_filename = f"{safe_stem}{ext}"
        inferred_engine = _guess_engine_from_ext(ext)
        svip_proj = _build_svip_project(project, inferred_engine, target_plugin=clean_plugin)
        options = (
            _language_output_options(inferred_engine, default_export_lang)
            if clean_plugin in {m["plugin"] for m in ENGINE_FORMAT_MAP.values()}
            else {}
        )
        with tempfile.TemporaryDirectory() as td:
            out_path = Path(td) / f"export{ext}"
            plugin.dump(out_path, svip_proj, options)
            raw = out_path.read_bytes()
        raw = _postprocess_exported_bytes(raw, project, clean_plugin, default_export_lang=default_export_lang)
        return raw, out_filename

    meta = ENGINE_FORMAT_MAP[target_engine]
    out_filename = f"{safe_stem}{meta['ext']}"

    if target_engine == EngineType.MIDI:
        return _export_midi_with_mido(project), out_filename

    plugin = plugin_manager.get_plugin("svs", meta["plugin"])
    if plugin is None:
        raise RuntimeError(t("formats.export.plugin_unavailable", plugin=target_engine.value))

    svip_proj = _build_svip_project(project, target_engine)
    options = _language_output_options(target_engine, default_export_lang)

    with tempfile.TemporaryDirectory() as td:
        out_path = Path(td) / f"export{meta['ext']}"
        plugin.dump(out_path, svip_proj, options)
        raw = out_path.read_bytes()

    raw = _postprocess_exported_bytes(raw, project, meta["plugin"], default_export_lang=default_export_lang)
    return raw, out_filename


def create_empty_project() -> KanaProject:
    """Create a clean, empty single-track Utatan project ready for import or note drawing."""
    return KanaProject(
        schema_version="2.1",
        project_id=uuid.uuid4().hex[:12],
        name="Untitled",
        source_format="utatan",
        can_in_place_patch=False,
        ticks_per_beat=STANDARD_TPB,
        tempos=[TempoPoint(position=0, bpm=120.0)],
        time_signatures=[TimeSignaturePoint(bar_index=0, numerator=4, denominator=4)],
        tracks=[
            TrackItem(
                id="trk_0",
                index=0,
                name="Vocal 1",
                track_type="singing",
                color=TRACK_PALETTE[0],
                notes=[],
                sections=[],
                slots=[],
                raw_lyric_text="",
            )
        ],
        active_track_index=0,
        rules=VocalRulesConfig(target_engine=EngineType.V4),
    )
