"""Domain tool registry, Pydantic schemas, schema exporters, and unified async executor for Utatan AI."""

from __future__ import annotations

from dataclasses import dataclass, field as dc_field
import bisect
import functools
import json
import math
import time
import uuid
from typing import Any, Awaitable, Callable, Literal, Optional, Sequence

import anyio
import numpy as np
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from app.ai import curve_macros
from app.ai.schemas import (
    AiEvent,
    RevertMode,
    ToolExecutionContext,
    ToolExecutionRecord,
)
from app.ai.workspace_store import live_workspace
from app.audio.compute_config import get_compute_config
from app.audio.diffsinger_catalog import validate_bank_id, voicebank_manager
from app.audio.diffsinger_engine import diffsinger_engine
from app.audio.embedded_singer import embedded_singer
from app.audio.expression_curves import CURVE_CHANNEL_SPECS, has_active_expression
from app.core.models import (
    MAX_PITCH_CONTROL_POINTS,
    MAX_PHONEME_OVERRIDES,
    MAX_RETAKE_REGIONS,
    AiRetakeRegion,
    ChoonStrategy,
    CurveChannelKey,
    EditorState,
    EngineType,
    KanaOutputMode,
    KanaProject,
    LyricLanguage,
    NoteItem,
    NotepadPage,
    ParticleRules,
    PhonemeTimingOverride,
    PhraseSlot,
    PitchControlPoint,
    SectionItem,
    SokuonStrategy,
    TempoPoint,
    TimeSignaturePoint,
    TrackItem,
    TrackParams,
    VocalRulesConfig,
)
from app.japanese.aligner import (
    SECTION_PALETTE,
    _derive_note_phoneme_for_language,
    align_slots_to_notes,
    auto_detect_structure as _auto_detect_structure,
    distribute_bulk_lyrics_to_slots,
    format_clipboard_text,
)
from app.japanese.analyzer import analyze_lyrics_by_language
from app.japanese.phonemes import slur_symbol_for_engine
from app.i18n import t as _t

_NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_MAX_TICK = 1_000_000_000
_MAX_NOTES_BATCH = 2000
_MAX_ORNAMENT_TARGETS = 200

# Standard Krumhansl-Kessler (1982) key-finding pitch-class profiles (C=0 .. B=11)
_KRUMHANSL_MAJOR = np.array(
    [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88],
    dtype=np.float64,
)
_KRUMHANSL_MINOR = np.array(
    [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17],
    dtype=np.float64,
)
_MAJOR_SCALE_INTERVALS: tuple[int, ...] = (0, 2, 4, 5, 7, 9, 11)
_MINOR_SCALE_INTERVALS: tuple[int, ...] = (0, 2, 3, 5, 7, 8, 10)
_PITCH_INTERP_ALIASES: dict[str, str] = {
    "pchip": "pchip",
    "smooth": "pchip",
    "cubic": "pchip",
    "spline": "pchip",
    "linear": "linear",
    "ease": "ease",
}


def _coerce_safe_int(val: Any, *, allow_none: bool = False) -> Any:
    """Safely coerce finite floats or numeric strings to rounded ints without relaxing numeric bounds."""
    if val is None:
        if allow_none:
            return None
        raise ValueError(_t("ai_tools.val.int_required"))
    if isinstance(val, bool):
        raise ValueError(_t("ai_tools.val.int_no_bool"))
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        if not math.isfinite(val):
            raise ValueError(_t("ai_tools.val.finite_required"))
        return int(round(val))
    if isinstance(val, str):
        s = val.strip()
        if not s:
            if allow_none:
                return None
            raise ValueError(_t("ai_tools.val.int_empty_str"))
        try:
            return int(s)
        except ValueError:
            pass
        try:
            f = float(s)
        except ValueError as exc:
            raise ValueError(_t("ai_tools.val.int_parse_failed", val=val)) from exc
        if not math.isfinite(f):
            raise ValueError(_t("ai_tools.val.finite_required"))
        return int(round(f))
    raise ValueError(_t("ai_tools.val.int_expected", type_name=type(val).__name__))


def _coerce_finite_float(val: Any, *, allow_none: bool = False) -> Any:
    """Validate finite numeric float input, rejecting bool and NaN/Inf."""
    if val is None:
        if allow_none:
            return None
        raise ValueError(_t("ai_tools.val.float_required"))
    if isinstance(val, bool):
        raise ValueError(_t("ai_tools.val.float_no_bool"))
    if isinstance(val, (int, float)):
        f = float(val)
    elif isinstance(val, str):
        s = val.strip()
        if not s:
            if allow_none:
                return None
            raise ValueError(_t("ai_tools.val.float_empty_str"))
        try:
            f = float(s)
        except ValueError as exc:
            raise ValueError(_t("ai_tools.val.float_parse_failed", val=val)) from exc
    else:
        raise ValueError(_t("ai_tools.val.float_expected", type_name=type(val).__name__))
    if not math.isfinite(f):
        raise ValueError(_t("ai_tools.val.finite_required"))
    return f


def _normalize_optional_id(val: Any) -> Any:
    """Normalize blank or whitespace-only optional ID strings to None so the backend allocates a fresh ID."""
    if val is None:
        return None
    if isinstance(val, str):
        s = val.strip()
        return s if s else None
    return val


def _normalize_pitch_interp(val: Any) -> Any:
    """Map common AI interpolation aliases (smooth/cubic/spline, case-insensitive) to pchip."""
    if isinstance(val, str):
        s = val.strip().lower()
        if not s:
            return "pchip"
        return _PITCH_INTERP_ALIASES.get(s, val)
    return val


def _is_breath_or_skipped(note: NoteItem) -> bool:
    if note.is_skipped:
        return True
    lyr = (note.custom_lyric or note.lyric or "").strip().lower()
    return lyr == "br"


def _estimate_key_krumhansl_schmuckler(notes: Sequence[NoteItem]) -> dict[str, Any]:
    """Estimate musical key (24 major/minor keys) via duration-weighted Krumhansl-Schmuckler correlation."""
    singing = [n for n in notes if not _is_breath_or_skipped(n)]
    pool = singing if singing else list(notes)
    if not pool:
        default_pcs = list(_MAJOR_SCALE_INTERVALS)
        return {
            "key": "C major",
            "tonic": "C",
            "tonic_pc": 0,
            "mode": "major",
            "scale_pitch_classes": default_pcs,
            "scale_notes": [_NOTE_NAMES[pc] for pc in default_pcs],
            "confidence": 0.0,
            "runner_up": None,
        }

    hist = np.zeros(12, dtype=np.float64)
    for n in pool:
        pc = int(n.key_number) % 12
        hist[pc] += float(max(1, int(n.length)))

    hist_std = float(np.std(hist))
    if hist_std < 1e-12:
        tonic = int(np.argmax(hist))
        scale_pcs = [(tonic + d) % 12 for d in _MAJOR_SCALE_INTERVALS]
        return {
            "key": f"{_NOTE_NAMES[tonic]} major",
            "tonic": _NOTE_NAMES[tonic],
            "tonic_pc": tonic,
            "mode": "major",
            "scale_pitch_classes": scale_pcs,
            "scale_notes": [_NOTE_NAMES[pc] for pc in scale_pcs],
            "confidence": 0.0,
            "runner_up": None,
        }

    hist_centered = hist - float(np.mean(hist))
    hist_norm = float(np.linalg.norm(hist_centered))

    candidates: list[tuple[float, int, str]] = []
    for tonic in range(12):
        for mode, base_prof in (("major", _KRUMHANSL_MAJOR), ("minor", _KRUMHANSL_MINOR)):
            prof = np.roll(base_prof, tonic)
            prof_centered = prof - float(np.mean(prof))
            denom = hist_norm * float(np.linalg.norm(prof_centered))
            corr = float(np.dot(hist_centered, prof_centered) / denom) if denom > 1e-12 else 0.0
            candidates.append((corr, tonic, mode))

    candidates.sort(key=lambda item: item[0], reverse=True)
    best_r, best_tonic, best_mode = candidates[0]
    runner_up = (
        f"{_NOTE_NAMES[candidates[1][1]]} {candidates[1][2]}" if len(candidates) > 1 else None
    )
    intervals = _MAJOR_SCALE_INTERVALS if best_mode == "major" else _MINOR_SCALE_INTERVALS
    scale_pcs = [(best_tonic + d) % 12 for d in intervals]

    return {
        "key": f"{_NOTE_NAMES[best_tonic]} {best_mode}",
        "tonic": _NOTE_NAMES[best_tonic],
        "tonic_pc": best_tonic,
        "mode": best_mode,
        "scale_pitch_classes": scale_pcs,
        "scale_notes": [_NOTE_NAMES[pc] for pc in scale_pcs],
        "confidence": round(max(0.0, min(1.0, best_r)), 3),
        "runner_up": runner_up,
    }


def _step_in_scale(midi_key: int, steps: int, scale_pcs: Sequence[int]) -> int:
    """Move `steps` diatonic degrees from `midi_key` while staying strictly within `scale_pcs` and [0, 127]."""
    valid_pcs = sorted({int(pc) % 12 for pc in scale_pcs})
    if not valid_pcs:
        valid_pcs = list(_MAJOR_SCALE_INTERVALS)
    scale_keys = [k for k in range(128) if (k % 12) in valid_pcs]
    if not scale_keys:
        return max(0, min(127, int(midi_key)))

    pos = bisect.bisect_left(scale_keys, int(midi_key))
    if pos < len(scale_keys) and scale_keys[pos] == int(midi_key):
        target_idx = max(0, min(len(scale_keys) - 1, pos + int(steps)))
        return scale_keys[target_idx]

    if steps > 0:
        target_idx = max(0, min(len(scale_keys) - 1, pos + int(steps) - 1))
    elif steps < 0:
        target_idx = max(0, min(len(scale_keys) - 1, pos + int(steps)))
    else:
        if pos == 0:
            target_idx = 0
        elif pos >= len(scale_keys):
            target_idx = len(scale_keys) - 1
        else:
            prev_k = scale_keys[pos - 1]
            next_k = scale_keys[pos]
            target_idx = (pos - 1) if abs(midi_key - prev_k) <= abs(next_k - midi_key) else pos
    return scale_keys[target_idx]


def _tick_to_bar_number(
    tick: int,
    ticks_per_beat: int,
    time_signatures: Sequence[TimeSignaturePoint],
) -> int:
    """Convert an absolute tick into a 1-indexed musical bar number (M1, M2, ...)."""
    tpb = max(1, int(ticks_per_beat))
    ts_list = (
        sorted(time_signatures, key=lambda ts: ts.bar_index)
        if time_signatures
        else [TimeSignaturePoint(bar_index=0, numerator=4, denominator=4)]
    )
    if ts_list[0].bar_index > 0:
        ts_list = [TimeSignaturePoint(bar_index=0, numerator=4, denominator=4)] + list(ts_list)

    t = max(0, int(tick))
    cur_tick = 0
    for idx, ts in enumerate(ts_list):
        bar_ticks = max(1, int(round(tpb * ts.numerator * (4.0 / max(1, ts.denominator)))))
        if idx + 1 < len(ts_list):
            next_bar = max(ts.bar_index, ts_list[idx + 1].bar_index)
            seg_bars = next_bar - ts.bar_index
            seg_end_tick = cur_tick + seg_bars * bar_ticks
            if t < seg_end_tick:
                return ts.bar_index + ((t - cur_tick) // bar_ticks) + 1
            cur_tick = seg_end_tick
        else:
            return ts.bar_index + ((t - cur_tick) // bar_ticks) + 1
    return 1


def _ticks_to_ms_between(
    start_tick: int,
    end_tick: int,
    ticks_per_beat: int,
    tempos: Sequence[TempoPoint],
) -> float:
    """Compute exact duration in milliseconds between two ticks under piecewise-constant tempo changes."""
    t0 = max(0, int(start_tick))
    t1 = max(0, int(end_tick))
    if t1 <= t0:
        return 0.0
    tpb = max(1, int(ticks_per_beat))
    sorted_tempos = (
        sorted(tempos, key=lambda tp: tp.position)
        if tempos
        else [TempoPoint(position=0, bpm=120.0)]
    )
    if sorted_tempos[0].position > 0:
        sorted_tempos = [TempoPoint(position=0, bpm=sorted_tempos[0].bpm)] + list(sorted_tempos)

    total_ms = 0.0
    for idx, tp in enumerate(sorted_tempos):
        seg_start = tp.position
        seg_end = sorted_tempos[idx + 1].position if idx + 1 < len(sorted_tempos) else t1
        lo = max(t0, seg_start)
        hi = min(t1, seg_end) if idx + 1 < len(sorted_tempos) else max(lo, t1)
        if hi > lo:
            bpm = max(1.0, float(tp.bpm))
            total_ms += (hi - lo) * (60000.0 / (bpm * tpb))
        if idx + 1 < len(sorted_tempos) and seg_end >= t1:
            break
    return total_ms


def _reconstruct_lyrics_from_notes(notes: Sequence[NoteItem]) -> str:
    """Reconstruct readable phrase lyrics directly from note lyrics when slot.lyric_text is empty."""
    pieces: list[str] = []
    for n in notes:
        if _is_breath_or_skipped(n):
            continue
        raw = (n.custom_lyric or n.lyric or "").strip()
        if not raw:
            continue
        if raw == "-" and n.is_slur:
            continue
        pieces.append(raw)
    if not pieces:
        return ""
    out_parts: list[str] = []
    for idx_p, piece in enumerate(pieces):
        if idx_p > 0:
            prev_p = pieces[idx_p - 1]
            prev_ascii = prev_p[-1].isascii() and prev_p[-1].isalnum()
            curr_ascii = piece[0].isascii() and piece[0].isalnum()
            bracket_boundary = prev_p.endswith("]") or piece.startswith("[")
            if prev_ascii or curr_ascii or bracket_boundary:
                out_parts.append(" ")
        out_parts.append(piece)
    return "".join(out_parts)


def _classify_pitch_contour(keys: Sequence[int]) -> Literal["ascending", "descending", "arch", "valley", "flat"]:
    """Classify a phrase pitch sequence into ascending, descending, arch, valley, or flat."""
    if len(keys) < 2 or (max(keys) - min(keys)) <= 1:
        return "flat"
    if len(keys) == 2:
        diff = keys[1] - keys[0]
        if diff >= 2:
            return "ascending"
        if diff <= -2:
            return "descending"
        return "flat"

    n = len(keys)
    k1 = max(1, n // 3)
    k2 = max(k1 + 1, (2 * n) // 3)
    s_avg = sum(keys[:k1]) / float(k1)
    m_avg = sum(keys[k1:k2]) / float(max(1, k2 - k1))
    e_avg = sum(keys[k2:]) / float(max(1, n - k2))

    end_diff = e_avg - s_avg
    mid_vs_ends = m_avg - 0.5 * (s_avg + e_avg)

    if (m_avg > s_avg + 1.0 and m_avg > e_avg + 1.0) or (
        mid_vs_ends >= 1.5 and abs(end_diff) < abs(mid_vs_ends) * 1.5
    ):
        return "arch"
    if (m_avg < s_avg - 1.0 and m_avg < e_avg - 1.0) or (
        mid_vs_ends <= -1.5 and abs(end_diff) < abs(mid_vs_ends) * 1.5
    ):
        return "valley"
    if end_diff >= 1.5:
        return "ascending"
    if end_diff <= -1.5:
        return "descending"
    if mid_vs_ends >= 1.0:
        return "arch"
    if mid_vs_ends <= -1.0:
        return "valley"
    return "flat"


def _range_has_existing_tuning(
    params: Optional[TrackParams],
    notes: Sequence[NoteItem],
    start_tick: int,
    end_tick: int,
) -> bool:
    """Return True if any pitch anchors, non-default curves, phoneme overrides, or retakes exist in [start_tick, end_tick]."""
    if params is None:
        return False
    for pp in params.pitch_points:
        if start_tick <= pp.tick <= end_tick:
            return True
    for ch, pts in params.curves.items():
        spec = CURVE_CHANNEL_SPECS.get(ch)
        default_v = spec["default"] if spec else 0.0
        for cp in pts:
            if start_tick <= cp.tick <= end_tick and abs(cp.value - default_v) > 1e-4:
                return True
    note_ids = {n.id for n in notes}
    if any(nid in params.phoneme_overrides for nid in note_ids):
        return True
    for reg in params.retake_regions:
        if reg.end_tick >= start_tick and reg.start_tick <= end_tick:
            return True
    return False


def _midi_to_pitch_name(key_number: int) -> str:
    octave = (int(key_number) // 12) - 1
    return f"{_NOTE_NAMES[int(key_number) % 12]}{octave}"


def _preview_json(obj: Any, max_chars: int = 240) -> str:
    try:
        text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        text = str(obj)
    if len(text) > max_chars:
        return text[: max_chars - 3] + "..."
    return text


def _resolve_track(
    project: KanaProject,
    track_id: Optional[str] = None,
    track_index: Optional[int] = None,
) -> tuple[int, TrackItem]:
    if not project.tracks:
        raise ValueError(_t("ai_tools.err.no_tracks"))
    if track_id is not None and track_id.strip():
        for idx, trk in enumerate(project.tracks):
            if trk.id == track_id.strip():
                return idx, trk
        raise ValueError(_t("ai_tools.err.track_not_found", track_id=track_id))
    if track_index is not None:
        if 0 <= track_index < len(project.tracks):
            return track_index, project.tracks[track_index]
        raise ValueError(_t("ai_tools.err.track_index_oob", index=track_index, count=len(project.tracks)))
    idx = max(0, min(project.active_track_index, len(project.tracks) - 1))
    return idx, project.tracks[idx]


def _effective_track_rules(project: KanaProject, track: TrackItem) -> VocalRulesConfig:
    if track.lyric_language and track.lyric_language != project.rules.lyric_language:
        return project.rules.model_copy(update={"lyric_language": track.lyric_language})
    return project.rules


def _notes_range_ticks(notes: list[NoteItem]) -> Optional[tuple[int, int]]:
    if not notes:
        return None
    lo = min(n.start_pos for n in notes)
    hi = max(n.start_pos + n.length for n in notes)
    return (lo, hi)


def _select_target_notes(
    track: TrackItem,
    *,
    note_ids: Optional[list[str]] = None,
    slot_id: Optional[str] = None,
    start_tick: Optional[int] = None,
    end_tick: Optional[int] = None,
    fallback_to_selection: bool = False,
    fallback_to_all: bool = False,
) -> list[NoteItem]:
    ordered = sorted(track.notes, key=lambda n: (n.start_pos, n.key_number))
    if note_ids:
        wanted = set(note_ids)
        return [n for n in ordered if n.id in wanted]
    if slot_id:
        slot = next((s for s in track.slots if s.id == slot_id), None)
        if slot is None:
            raise ValueError(_t("ai_tools.err.slot_not_found", slot_id=slot_id))
        by_id = [n for n in ordered if n.slot_id == slot_id]
        if by_id:
            return by_id
        return [
            n
            for n in ordered
            if slot.start_tick <= n.start_pos < slot.end_tick
            or (slot.start_tick == slot.end_tick and n.start_pos == slot.start_tick)
        ]
    if start_tick is not None or end_tick is not None:
        s_t = 0 if start_tick is None else int(start_tick)
        e_t = _MAX_TICK if end_tick is None else int(end_tick)
        return [n for n in ordered if (n.start_pos + n.length) > s_t and n.start_pos <= e_t]
    if fallback_to_selection:
        sel_ids = set(live_workspace.get_state_snapshot(include_project=False)["selection"]["selected_note_ids"])
        if sel_ids:
            matched = [n for n in ordered if n.id in sel_ids]
            if matched:
                return matched
    if fallback_to_all:
        return ordered
    return []


def _summarize_curve_samples(
    raw_points: list[list[Any]],
    max_samples: int = 32,
) -> dict[str, Any]:
    if not raw_points:
        return {"count": 0, "min": None, "max": None, "mean": None, "samples": []}
    vals = [float(p[1]) for p in raw_points if len(p) >= 2 and math.isfinite(float(p[1]))]
    if not vals:
        return {"count": 0, "min": None, "max": None, "mean": None, "samples": []}
    step = max(1, math.ceil(len(raw_points) / max_samples))
    samples = [raw_points[i] for i in range(0, len(raw_points), step)]
    if raw_points[-1] != samples[-1]:
        samples.append(raw_points[-1])
    return {
        "count": len(raw_points),
        "min": round(min(vals), 3),
        "max": round(max(vals), 3),
        "mean": round(sum(vals) / len(vals), 3),
        "samples": samples[: max_samples + 1],
    }


def _realign_track_slots(project: KanaProject, track: TrackItem) -> Any:
    rules = _effective_track_rules(project, track)
    rep = align_slots_to_notes(
        notes=track.notes,
        sections=track.sections,
        slots=track.slots,
        rules=rules,
    )
    track.notes = rep.notes
    track.sections = rep.sections
    track.slots = rep.slots
    return rep


@dataclass
class ToolOutcome:
    data: dict[str, Any]
    summary: str
    mutated_project: Optional[KanaProject] = None
    affected_track_ids: list[str] = dc_field(default_factory=list)
    affected_range_ticks: Optional[tuple[int, int]] = None
    tx_title: Optional[str] = None


@dataclass(frozen=True)
class ToolSpec:
    name: str
    title: str
    description: str
    category: str
    mutates_project: bool
    requires_project: bool
    args_model: type[BaseModel]
    handler: Callable[[Any, ToolExecutionContext], Awaitable[ToolOutcome]]


# ======================================================================
# Domain 1: Project & Timeline
# ======================================================================


class GetProjectSummaryArgs(BaseModel):
    include_notepad_titles: bool = Field(
        default=True, description="ai_tools.field.include_notepad_titles"
    )


async def _tool_get_project_summary(
    args: GetProjectSummaryArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    snap = live_workspace.get_state_snapshot(include_project=False)
    if proj is None:
        return ToolOutcome(
            data={"connected": False, "message": _t("ai_tools.project.not_connected_msg"), "state": snap},
            summary=_t("ai_tools.project.summary_empty"),
        )
    tracks_brief = []
    for t in proj.tracks:
        filled = sum(1 for n in t.notes if (n.lyric or "").strip() and not n.is_skipped)
        t_range = _notes_range_ticks(t.notes)
        tracks_brief.append(
            {
                "id": t.id,
                "index": t.index,
                "name": t.name,
                "track_type": t.track_type,
                "muted": t.muted,
                "solo": t.solo,
                "lyric_language": t.lyric_language or proj.rules.lyric_language,
                "diffsinger_bank_id": t.diffsinger_bank_id,
                "diffsinger_speaker": t.diffsinger_speaker,
                "singer_id": t.singer_id,
                "note_count": len(t.notes),
                "filled_note_count": filled,
                "section_count": len(t.sections),
                "slot_count": len(t.slots),
                "range_ticks": list(t_range) if t_range else None,
                "has_expression": has_active_expression(t.params),
            }
        )
    data: dict[str, Any] = {
        "connected": True,
        "project_id": proj.project_id,
        "name": proj.name,
        "source_format": proj.source_format,
        "can_in_place_patch": proj.can_in_place_patch,
        "ticks_per_beat": proj.ticks_per_beat,
        "tempos": [tp.model_dump() for tp in proj.tempos],
        "time_signatures": [ts.model_dump() for ts in proj.time_signatures],
        "active_track_index": proj.active_track_index,
        "rules": proj.rules.model_dump(),
        "tracks": tracks_brief,
        "selection": snap["selection"],
        "readonly_mode": snap["readonly_mode"],
        "revision": snap["revision"],
    }
    if args.include_notepad_titles:
        data["notepad_pages"] = [
            {"id": p.id, "title": p.title, "length": len(p.content or "")}
            for p in proj.notepad_pages
        ]
    return ToolOutcome(
        data=data,
        summary=_t("ai_tools.project.summary_ok", name=proj.name, count=len(proj.tracks)),
    )


class EditProjectTimelineArgs(BaseModel):
    name: Optional[str] = Field(
        default=None, min_length=1, max_length=200, description="ai_tools.field.project_name"
    )
    tempos: Optional[list[TempoPoint]] = Field(
        default=None, max_length=256, description="ai_tools.field.tempos"
    )
    time_signatures: Optional[list[TimeSignaturePoint]] = Field(
        default=None, max_length=256, description="ai_tools.field.time_signatures"
    )
    target_engine: Optional[EngineType] = Field(
        default=None, description="ai_tools.field.target_engine"
    )
    lyric_language: Optional[LyricLanguage] = Field(
        default=None, description="ai_tools.field.lyric_language_default"
    )
    kana_mode: Optional[KanaOutputMode] = Field(default=None, description="ai_tools.field.kana_mode")
    particles: Optional[ParticleRules] = Field(default=None, description="ai_tools.field.particles")
    sokuon_strategy: Optional[SokuonStrategy] = Field(
        default=None, description="ai_tools.field.sokuon_strategy"
    )
    choon_strategy: Optional[ChoonStrategy] = Field(
        default=None, description="ai_tools.field.choon_strategy"
    )
    newline_align_rest: Optional[bool] = Field(
        default=None, description="ai_tools.field.newline_align_rest"
    )
    rest_threshold_ticks: Optional[int] = Field(default=None, ge=30, le=3840)
    auto_fill_phonemes: Optional[bool] = Field(
        default=None, description="ai_tools.field.auto_fill_phonemes"
    )
    shorten_sokuon_ticks: Optional[int] = Field(default=None, ge=15, le=480)


async def _tool_edit_project_timeline(
    args: EditProjectTimelineArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    changes: list[str] = []
    if args.name is not None:
        proj.name = args.name.strip()
        changes.append(_t("ai_tools.project.change_name", name=proj.name))
    if args.tempos is not None:
        if not args.tempos:
            raise ValueError(_t("ai_tools.project.tempos_required"))
        proj.tempos = sorted(args.tempos, key=lambda t: t.position)
        changes.append(
            _t("ai_tools.project.change_tempo", bpm=proj.tempos[0].bpm, count=len(proj.tempos))
        )
    if args.time_signatures is not None:
        if not args.time_signatures:
            raise ValueError(_t("ai_tools.project.ts_required"))
        proj.time_signatures = sorted(args.time_signatures, key=lambda t: t.bar_index)
        ts0 = proj.time_signatures[0]
        changes.append(
            _t("ai_tools.project.change_ts", num=ts0.numerator, den=ts0.denominator)
        )

    rule_updates: dict[str, Any] = {}
    for field_name in (
        "target_engine",
        "lyric_language",
        "kana_mode",
        "particles",
        "sokuon_strategy",
        "choon_strategy",
        "newline_align_rest",
        "rest_threshold_ticks",
        "auto_fill_phonemes",
        "shorten_sokuon_ticks",
    ):
        val = getattr(args, field_name)
        if val is not None:
            rule_updates[field_name] = val
    if rule_updates:
        proj.rules = proj.rules.model_copy(update=rule_updates)
        changes.append(_t("ai_tools.project.change_rules", fields=", ".join(rule_updates.keys())))

    if not changes:
        raise ValueError(_t("ai_tools.project.no_changes"))

    summary = _t("ai_tools.project.edit_summary", changes=_t("ai_tools.list_sep").join(changes))
    return ToolOutcome(
        data={
            "name": proj.name,
            "tempos": [t.model_dump() for t in proj.tempos],
            "time_signatures": [ts.model_dump() for ts in proj.time_signatures],
            "rules": proj.rules.model_dump(),
        },
        summary=summary,
        mutated_project=proj,
        tx_title=_t("ai_tools.project.edit_tx"),
    )


# ======================================================================
# Domain 2: Multi-track Management
# ======================================================================


class ListTracksArgs(BaseModel):
    pass


async def _tool_list_tracks(_args: ListTracksArgs, _ctx: ToolExecutionContext) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    items = []
    for t in proj.tracks:
        t_range = _notes_range_ticks(t.notes)
        items.append(
            {
                "id": t.id,
                "index": t.index,
                "name": t.name,
                "track_type": t.track_type,
                "is_active": t.index == proj.active_track_index,
                "muted": t.muted,
                "solo": t.solo,
                "volume": t.volume,
                "color": t.color,
                "show_ghost": t.show_ghost,
                "singer_id": t.singer_id,
                "diffsinger_bank_id": t.diffsinger_bank_id,
                "diffsinger_speaker": t.diffsinger_speaker,
                "lyric_language": t.lyric_language,
                "note_count": len(t.notes),
                "section_count": len(t.sections),
                "slot_count": len(t.slots),
                "range_ticks": list(t_range) if t_range else None,
                "has_expression": has_active_expression(t.params),
            }
        )
    return ToolOutcome(
        data={"active_track_index": proj.active_track_index, "tracks": items},
        summary=_t("ai_tools.tracks.list_summary", count=len(items)),
    )


class ManageTrackArgs(BaseModel):
    action: Literal[
        "add",
        "duplicate",
        "delete",
        "rename",
        "select",
        "set_mix",
        "set_voice",
        "shift_ticks",
    ]
    track_id: Optional[str] = Field(default=None, description="ai_tools.field.track_id")
    track_index: Optional[int] = Field(default=None, ge=0, description="ai_tools.field.track_index")
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    track_type: Optional[Literal["singing", "instrumental"]] = None
    muted: Optional[bool] = None
    solo: Optional[bool] = None
    volume: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    color: Optional[str] = Field(default=None, max_length=32)
    show_ghost: Optional[bool] = None
    singer_id: Optional[int] = None
    diffsinger_bank_id: Optional[str] = Field(default=None, max_length=64)
    diffsinger_speaker: Optional[str] = Field(default=None, max_length=128)
    clear_diffsinger_bank: bool = Field(
        default=False, description="ai_tools.field.clear_diffsinger_bank"
    )
    lyric_language: Optional[LyricLanguage] = None
    delta_ticks: Optional[int] = Field(default=None, ge=-1_000_000, le=1_000_000)


async def _tool_manage_track(args: ManageTrackArgs, _ctx: ToolExecutionContext) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None

    if args.action == "add":
        new_idx = len(proj.tracks)
        new_id = f"trk_{uuid.uuid4().hex[:8]}"
        new_track = TrackItem(
            id=new_id,
            index=new_idx,
            name=(args.name or f"Vocal {new_idx + 1}").strip(),
            track_type=args.track_type or "singing",
            color=args.color or SECTION_PALETTE[new_idx % len(SECTION_PALETTE)],
            lyric_language=args.lyric_language,
            singer_id=args.singer_id,
            diffsinger_bank_id=validate_bank_id(args.diffsinger_bank_id)
            if args.diffsinger_bank_id
            else None,
            diffsinger_speaker=args.diffsinger_speaker,
        )
        proj.tracks.append(new_track)
        proj.active_track_index = new_idx
        return ToolOutcome(
            data={"action": "add", "track_id": new_id, "index": new_idx, "name": new_track.name},
            summary=_t("ai_tools.tracks.add_summary", name=new_track.name),
            mutated_project=proj,
            affected_track_ids=[new_id],
            tx_title=_t("ai_tools.tracks.add_tx", name=new_track.name),
        )

    idx, trk = _resolve_track(proj, args.track_id, args.track_index)

    if args.action == "duplicate":
        cloned = trk.model_copy(deep=True)
        cloned.id = f"trk_{uuid.uuid4().hex[:8]}"
        cloned.name = (args.name or f"{trk.name} Copy").strip()
        # Assign unique IDs to cloned notes/sections/slots
        sec_map: dict[str, str] = {}
        for sec in cloned.sections:
            nid = f"sec_{uuid.uuid4().hex[:8]}"
            sec_map[sec.id] = nid
            sec.id = nid
        slot_map: dict[str, str] = {}
        for sl in cloned.slots:
            nid = f"slot_{uuid.uuid4().hex[:8]}"
            slot_map[sl.id] = nid
            sl.id = nid
            if sl.section_id in sec_map:
                sl.section_id = sec_map[sl.section_id]
        note_map: dict[str, str] = {}
        for n in cloned.notes:
            nid = f"n_{uuid.uuid4().hex[:8]}"
            note_map[n.id] = nid
            n.id = nid
            if n.slot_id in slot_map:
                n.slot_id = slot_map[n.slot_id]
        if cloned.params is not None:
            new_ov: dict[str, PhonemeTimingOverride] = {}
            for old_nid, ov in cloned.params.phoneme_overrides.items():
                mapped_nid = note_map.get(old_nid, old_nid)
                new_ov[mapped_nid] = ov.model_copy(update={"note_id": mapped_nid})
            cloned.params.phoneme_overrides = new_ov
            for pp in cloned.params.pitch_points:
                pp.id = f"pp_{uuid.uuid4().hex[:10]}"
        proj.tracks.insert(idx + 1, cloned)
        for i, item in enumerate(proj.tracks):
            item.index = i
        proj.active_track_index = idx + 1
        return ToolOutcome(
            data={"action": "duplicate", "track_id": cloned.id, "index": cloned.index, "name": cloned.name},
            summary=_t("ai_tools.tracks.dup_summary", src=trk.name, dst=cloned.name),
            mutated_project=proj,
            affected_track_ids=[cloned.id],
            tx_title=_t("ai_tools.tracks.dup_tx", name=cloned.name),
        )

    if args.action == "delete":
        if len(proj.tracks) <= 1:
            raise ValueError(_t("ai_tools.tracks.delete_last_err"))
        removed = proj.tracks.pop(idx)
        for i, item in enumerate(proj.tracks):
            item.index = i
        proj.active_track_index = max(0, min(proj.active_track_index, len(proj.tracks) - 1))
        return ToolOutcome(
            data={"action": "delete", "deleted_track_id": removed.id, "remaining_tracks": len(proj.tracks)},
            summary=_t("ai_tools.tracks.delete_summary", name=removed.name),
            mutated_project=proj,
            affected_track_ids=[removed.id],
            tx_title=_t("ai_tools.tracks.delete_tx", name=removed.name),
        )

    if args.action == "rename":
        if not args.name:
            raise ValueError(_t("ai_tools.tracks.rename_missing_name"))
        old_name = trk.name
        trk.name = args.name.strip()
        return ToolOutcome(
            data={"action": "rename", "track_id": trk.id, "old_name": old_name, "name": trk.name},
            summary=_t("ai_tools.tracks.rename_summary", old=old_name, new=trk.name),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            tx_title=_t("ai_tools.tracks.rename_tx", name=trk.name),
        )

    if args.action == "select":
        proj.active_track_index = idx
        return ToolOutcome(
            data={"action": "select", "active_track_index": idx, "track_id": trk.id, "name": trk.name},
            summary=_t("ai_tools.tracks.select_summary", name=trk.name),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            tx_title=_t("ai_tools.tracks.select_tx", name=trk.name),
        )

    if args.action == "set_mix":
        updated: list[str] = []
        if args.muted is not None:
            trk.muted = args.muted
            updated.append(_t("ai_tools.tracks.mix_muted", val=trk.muted))
        if args.solo is not None:
            trk.solo = args.solo
            updated.append(_t("ai_tools.tracks.mix_solo", val=trk.solo))
        if args.volume is not None:
            trk.volume = round(float(args.volume), 3)
            updated.append(_t("ai_tools.tracks.mix_volume", val=trk.volume))
        if args.color is not None:
            trk.color = args.color.strip()
            updated.append(_t("ai_tools.tracks.mix_color", val=trk.color))
        if args.show_ghost is not None:
            trk.show_ghost = args.show_ghost
            updated.append(_t("ai_tools.tracks.mix_ghost", val=trk.show_ghost))
        if args.track_type is not None:
            trk.track_type = args.track_type
            updated.append(_t("ai_tools.tracks.mix_type", val=trk.track_type))
        if not updated:
            raise ValueError(_t("ai_tools.tracks.mix_missing"))
        return ToolOutcome(
            data={"action": "set_mix", "track_id": trk.id, "updated": updated},
            summary=_t(
                "ai_tools.tracks.mix_summary",
                name=trk.name,
                changes=_t("ai_tools.list_sep").join(updated),
            ),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            tx_title=_t("ai_tools.tracks.mix_tx", name=trk.name),
        )

    if args.action == "set_voice":
        updated = []
        if args.singer_id is not None:
            trk.singer_id = int(args.singer_id)
            updated.append(_t("ai_tools.tracks.voice_vv", val=trk.singer_id))
        if args.clear_diffsinger_bank:
            trk.diffsinger_bank_id = None
            trk.diffsinger_speaker = None
            updated.append(_t("ai_tools.tracks.voice_clear_ds"))
        elif args.diffsinger_bank_id is not None:
            trk.diffsinger_bank_id = validate_bank_id(args.diffsinger_bank_id)
            updated.append(_t("ai_tools.tracks.voice_ds", val=trk.diffsinger_bank_id))
        if args.diffsinger_speaker is not None:
            trk.diffsinger_speaker = args.diffsinger_speaker.strip() or None
            updated.append(_t("ai_tools.tracks.voice_speaker", val=trk.diffsinger_speaker))
        if args.lyric_language is not None:
            trk.lyric_language = args.lyric_language
            updated.append(_t("ai_tools.tracks.voice_lang", val=trk.lyric_language))
        if not updated:
            raise ValueError(_t("ai_tools.tracks.voice_missing"))
        return ToolOutcome(
            data={
                "action": "set_voice",
                "track_id": trk.id,
                "singer_id": trk.singer_id,
                "diffsinger_bank_id": trk.diffsinger_bank_id,
                "diffsinger_speaker": trk.diffsinger_speaker,
                "lyric_language": trk.lyric_language,
            },
            summary=_t(
                "ai_tools.tracks.voice_summary",
                name=trk.name,
                changes=_t("ai_tools.list_sep").join(updated),
            ),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            tx_title=_t("ai_tools.tracks.voice_tx", name=trk.name),
        )

    # shift_ticks
    if args.delta_ticks is None or args.delta_ticks == 0:
        raise ValueError(_t("ai_tools.tracks.shift_nonzero"))
    delta = int(args.delta_ticks)
    if trk.notes and min(n.start_pos for n in trk.notes) + delta < 0:
        raise ValueError(_t("ai_tools.tracks.shift_negative"))
    for n in trk.notes:
        n.start_pos = max(0, n.start_pos + delta)
    for sec in trk.sections:
        sec.start_tick = max(0, sec.start_tick + delta)
        sec.end_tick = max(sec.start_tick, sec.end_tick + delta)
    for sl in trk.slots:
        sl.start_tick = max(0, sl.start_tick + delta)
        sl.end_tick = max(sl.start_tick, sl.end_tick + delta)
    if trk.params is not None:
        for pp in trk.params.pitch_points:
            pp.tick = max(0, pp.tick + delta)
        for ch, pts in trk.params.curves.items():
            for cp in pts:
                cp.tick = max(0, cp.tick + delta)
        for reg in trk.params.retake_regions:
            reg.start_tick = max(0, reg.start_tick + delta)
            reg.end_tick = max(reg.start_tick, reg.end_tick + delta)
    return ToolOutcome(
        data={"action": "shift_ticks", "track_id": trk.id, "delta_ticks": delta, "note_count": len(trk.notes)},
        summary=_t("ai_tools.tracks.shift_summary", name=trk.name, delta=delta),
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=_notes_range_ticks(trk.notes),
        tx_title=_t("ai_tools.tracks.shift_tx", name=trk.name),
    )


# ======================================================================
# Domain 3: Note Arrangement & Batch Editing
# ======================================================================


class QueryNotesArgs(BaseModel):
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    slot_id: Optional[str] = None
    start_tick: Optional[int] = Field(default=None, ge=0)
    end_tick: Optional[int] = Field(default=None, ge=0)
    only_selected: bool = False
    only_unfilled: bool = False
    limit: int = Field(default=80, ge=1, le=300)
    offset: int = Field(default=0, ge=0)

    @field_validator("start_tick", "end_tick", mode="before")
    @classmethod
    def _coerce_optional_ticks(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)

    @field_validator("limit", "offset", mode="before")
    @classmethod
    def _coerce_paging_ints(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=False)


async def _tool_query_notes(args: QueryNotesArgs, _ctx: ToolExecutionContext) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)

    notes = sorted(trk.notes, key=lambda n: (n.start_pos, n.key_number))
    if args.only_selected:
        sel = set(live_workspace.get_state_snapshot(include_project=False)["selection"]["selected_note_ids"])
        notes = [n for n in notes if n.id in sel]
    if args.slot_id:
        slot = next((s for s in trk.slots if s.id == args.slot_id), None)
        if slot is None:
            raise ValueError(_t("ai_tools.slots.not_found", slot_id=args.slot_id))
        notes = [
            n
            for n in notes
            if n.slot_id == args.slot_id or (slot.start_tick <= n.start_pos < slot.end_tick)
        ]
    if args.start_tick is not None:
        notes = [n for n in notes if (n.start_pos + n.length) > args.start_tick]
    if args.end_tick is not None:
        notes = [n for n in notes if n.start_pos <= args.end_tick]
    if args.only_unfilled:
        notes = [n for n in notes if not (n.lyric or "").strip() and not n.is_skipped]

    total = len(notes)
    page = notes[args.offset : args.offset + args.limit]
    compact = [
        {
            "id": n.id,
            "start_pos": n.start_pos,
            "length": n.length,
            "end_pos": n.start_pos + n.length,
            "key_number": n.key_number,
            "pitch": _midi_to_pitch_name(n.key_number),
            "velocity": n.velocity,
            "lyric": n.lyric,
            "phoneme": n.phoneme,
            "custom_lyric": n.custom_lyric,
            "lyric_language": n.lyric_language,
            "is_slur": n.is_slur,
            "locked": n.locked,
            "slot_id": n.slot_id,
        }
        for n in page
    ]
    return ToolOutcome(
        data={
            "track_id": trk.id,
            "track_name": trk.name,
            "total_matched": total,
            "offset": args.offset,
            "limit": args.limit,
            "has_more": (args.offset + len(compact)) < total,
            "notes": compact,
        },
        summary=_t("ai_tools.notes.query_summary", name=trk.name, total=total, returned=len(compact)),
    )


class AddNoteSpec(BaseModel):
    id: Optional[str] = Field(default=None, min_length=1, max_length=128)
    start_pos: int = Field(ge=0, le=_MAX_TICK)
    length: int = Field(ge=15, le=1_000_000)
    key_number: int = Field(ge=0, le=127)
    velocity: int = Field(default=80, ge=1, le=127)
    lyric: str = Field(default="", max_length=64)
    phoneme: Optional[str] = Field(default=None, max_length=128)
    lyric_language: Optional[LyricLanguage] = None
    is_slur: bool = False

    @model_validator(mode="before")
    @classmethod
    def _compat_note_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        if d.get("start_pos") is None and "start" in d:
            d["start_pos"] = d.pop("start")
        if d.get("length") is None and "duration" in d:
            d["length"] = d.pop("duration")
        if d.get("key_number") is None and "key" in d:
            d["key_number"] = d.pop("key")
        return d

    @field_validator("id", mode="before")
    @classmethod
    def _norm_id(cls, v: Any) -> Any:
        return _normalize_optional_id(v)

    @field_validator("start_pos", "length", "key_number", "velocity", mode="before")
    @classmethod
    def _coerce_ints(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=False)


class UpdateNoteSpec(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    start_pos: Optional[int] = Field(default=None, ge=0, le=_MAX_TICK)
    length: Optional[int] = Field(default=None, ge=15, le=1_000_000)
    key_number: Optional[int] = Field(default=None, ge=0, le=127)
    velocity: Optional[int] = Field(default=None, ge=1, le=127)
    lyric: Optional[str] = Field(default=None, max_length=64)
    custom_lyric: Optional[str] = Field(default=None, max_length=64)
    phoneme: Optional[str] = Field(default=None, max_length=128)
    custom_phoneme: Optional[str] = Field(default=None, max_length=128)
    lyric_language: Optional[LyricLanguage] = None
    is_slur: Optional[bool] = None
    locked: Optional[bool] = None
    clear_custom: bool = False

    @model_validator(mode="before")
    @classmethod
    def _compat_update_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        if d.get("id") is None and "note_id" in d:
            d["id"] = d.pop("note_id")
        if d.get("start_pos") is None and "start" in d:
            d["start_pos"] = d.pop("start")
        if d.get("length") is None and "duration" in d:
            d["length"] = d.pop("duration")
        if d.get("key_number") is None and "key" in d:
            d["key_number"] = d.pop("key")
        return d

    @field_validator("start_pos", "length", "key_number", "velocity", mode="before")
    @classmethod
    def _coerce_optional_ints(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)


class SplitNoteSpec(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    split_tick: Optional[int] = Field(default=None, ge=0)
    ratio: float = Field(default=0.5, gt=0.05, lt=0.95)
    second_lyric: Optional[str] = Field(default=None, max_length=64)

    @model_validator(mode="before")
    @classmethod
    def _compat_split_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        if d.get("id") is None and "note_id" in d:
            d["id"] = d.pop("note_id")
        if d.get("split_tick") is None and "tick" in d:
            d["split_tick"] = d.pop("tick")
        return d

    @field_validator("split_tick", mode="before")
    @classmethod
    def _coerce_split_tick(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)


class BatchEditNotesArgs(BaseModel):
    action: Literal[
        "add",
        "update",
        "delete",
        "transpose",
        "shift_time",
        "resize",
        "quantize",
        "split",
        "merge",
        "legato",
        "set_slur",
        "set_lock",
        "set_note_language_lyric_phoneme",
    ]
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    note_ids: Optional[list[str]] = Field(default=None, max_length=_MAX_NOTES_BATCH)
    slot_id: Optional[str] = None
    start_tick: Optional[int] = Field(default=None, ge=0)
    end_tick: Optional[int] = Field(default=None, ge=0)
    notes_to_add: Optional[list[AddNoteSpec]] = Field(default=None, max_length=_MAX_NOTES_BATCH)
    updates: Optional[list[UpdateNoteSpec]] = Field(default=None, max_length=_MAX_NOTES_BATCH)
    splits: Optional[list[SplitNoteSpec]] = Field(default=None, max_length=200)
    semitones: Optional[int] = Field(default=None, ge=-60, le=60)
    delta_ticks: Optional[int] = Field(default=None, ge=-1_000_000, le=1_000_000)
    length: Optional[int] = Field(default=None, ge=15, le=1_000_000)
    scale: Optional[float] = Field(default=None, gt=0.05, le=20.0)
    grid_ticks: int = Field(default=120, ge=15, le=1920)
    quantize_length: bool = False
    max_gap_ticks: int = Field(default=480, ge=1, le=3840)
    is_slur: Optional[bool] = None
    locked: Optional[bool] = None
    force_locked: bool = False

    @model_validator(mode="before")
    @classmethod
    def _compat_batch_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        action = d.get("action")
        if "notes" in d and d.get("notes") is not None:
            if action == "add" and d.get("notes_to_add") is None:
                d["notes_to_add"] = d.pop("notes")
            elif action in ("update", "set_note_language_lyric_phoneme") and d.get("updates") is None:
                d["updates"] = d.pop("notes")
        if d.get("length") is None and "duration" in d:
            d["length"] = d.pop("duration")
        return d

    @field_validator("start_tick", "end_tick", "semitones", "delta_ticks", "length", mode="before")
    @classmethod
    def _coerce_optional_ints(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)

    @field_validator("grid_ticks", "max_gap_ticks", mode="before")
    @classmethod
    def _coerce_grid_ints(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=False)


async def _tool_batch_edit_notes(
    args: BatchEditNotesArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    rules = _effective_track_rules(proj, trk)
    slur_sym = slur_symbol_for_engine(rules.target_engine)

    affected: list[NoteItem] = []

    if args.action == "add":
        if not args.notes_to_add:
            raise ValueError(_t("ai_tools.notes.add_empty"))
        existing_ids = {n.id for n in trk.notes}
        created_ids: list[str] = []
        for spec in args.notes_to_add:
            nid = spec.id if (spec.id and spec.id not in existing_ids) else f"n_{uuid.uuid4().hex[:8]}"
            existing_ids.add(nid)
            eff_lang = spec.lyric_language or rules.lyric_language
            lyr = slur_sym if spec.is_slur and not spec.lyric else spec.lyric
            ph = spec.phoneme
            if ph is None and lyr:
                ph = _derive_note_phoneme_for_language(lyr, eff_lang, rules)
            note = NoteItem(
                id=nid,
                start_pos=spec.start_pos,
                length=spec.length,
                key_number=spec.key_number,
                velocity=spec.velocity,
                lyric=lyr,
                custom_lyric=lyr if lyr else None,
                phoneme=ph,
                custom_phoneme=spec.phoneme,
                lyric_language=spec.lyric_language,
                is_slur=spec.is_slur or lyr in ("-", "ー"),
                original_length=spec.length,
            )
            trk.notes.append(note)
            affected.append(note)
            created_ids.append(nid)
        trk.notes.sort(key=lambda n: (n.start_pos, n.key_number))
        return ToolOutcome(
            data={"action": "add", "track_id": trk.id, "created_ids": created_ids, "count": len(created_ids)},
            summary=_t("ai_tools.notes.add_summary", name=trk.name, count=len(created_ids)),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(affected),
            tx_title=_t("ai_tools.notes.add_tx", count=len(created_ids)),
        )

    if args.action in ("update", "set_note_language_lyric_phoneme"):
        if not args.updates:
            raise ValueError(_t("ai_tools.notes.updates_empty", action=args.action))
        by_id = {n.id: n for n in trk.notes}
        missing: list[str] = []
        updated_ids: list[str] = []
        for upd in args.updates:
            note = by_id.get(upd.id)
            if note is None:
                missing.append(upd.id)
                continue
            if upd.start_pos is not None:
                note.start_pos = upd.start_pos
            if upd.length is not None:
                note.length = upd.length
                note.original_length = upd.length
            if upd.key_number is not None:
                note.key_number = upd.key_number
            if upd.velocity is not None:
                note.velocity = upd.velocity
            if upd.lyric_language is not None:
                note.lyric_language = upd.lyric_language
            if upd.locked is not None:
                note.locked = upd.locked
            if upd.clear_custom:
                note.custom_lyric = None
                note.custom_phoneme = None
            eff_lang = note.lyric_language or rules.lyric_language
            new_lyr = upd.custom_lyric if upd.custom_lyric is not None else upd.lyric
            if new_lyr is not None:
                note.lyric = new_lyr
                note.custom_lyric = new_lyr
                note.is_slur = new_lyr in ("-", "ー")
                if upd.custom_phoneme is None and upd.phoneme is None:
                    note.phoneme = _derive_note_phoneme_for_language(new_lyr, eff_lang, rules)
            if upd.custom_phoneme is not None:
                note.custom_phoneme = upd.custom_phoneme
                note.phoneme = upd.custom_phoneme
            elif upd.phoneme is not None:
                note.phoneme = upd.phoneme
                note.custom_phoneme = upd.phoneme
            elif upd.lyric_language is not None and note.lyric and upd.custom_phoneme is None:
                note.phoneme = _derive_note_phoneme_for_language(note.lyric, eff_lang, rules)
            if upd.is_slur is not None:
                note.is_slur = upd.is_slur
            affected.append(note)
            updated_ids.append(note.id)
        if not updated_ids:
            raise ValueError(_t("ai_tools.notes.update_none_matched", ids=missing[:5]))
        trk.notes.sort(key=lambda n: (n.start_pos, n.key_number))
        return ToolOutcome(
            data={
                "action": args.action,
                "track_id": trk.id,
                "updated_ids": updated_ids,
                "missing_ids": missing,
            },
            summary=_t("ai_tools.notes.update_summary", name=trk.name, count=len(updated_ids)),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(affected),
            tx_title=_t("ai_tools.notes.update_tx", count=len(updated_ids)),
        )

    if args.action == "split":
        specs = args.splits or []
        if not specs and args.note_ids:
            specs = [SplitNoteSpec(id=nid) for nid in args.note_ids]
        if not specs:
            raise ValueError(_t("ai_tools.notes.split_missing"))
        by_id = {n.id: n for n in trk.notes}
        new_notes: list[NoteItem] = []
        created_ids = []
        for sp in specs:
            note = by_id.get(sp.id)
            if note is None or note.length < 30:
                continue
            cut = (
                sp.split_tick
                if sp.split_tick is not None
                else note.start_pos + int(round(note.length * sp.ratio))
            )
            if not (note.start_pos + 15 <= cut <= note.start_pos + note.length - 15):
                raise ValueError(
                    _t(
                        "ai_tools.notes.split_oob",
                        note_id=note.id,
                        cut=cut,
                        start=note.start_pos,
                        end=note.start_pos + note.length,
                    )
                )
            orig_end = note.start_pos + note.length
            note.length = cut - note.start_pos
            note.original_length = note.length
            sec_lyr = sp.second_lyric if sp.second_lyric is not None else slur_sym
            right = note.model_copy(deep=True)
            right.id = f"n_{uuid.uuid4().hex[:8]}"
            right.start_pos = cut
            right.length = orig_end - cut
            right.original_length = right.length
            right.lyric = sec_lyr
            right.custom_lyric = sec_lyr if sec_lyr else None
            right.is_slur = sec_lyr in ("-", "ー")
            right.phoneme = _derive_note_phoneme_for_language(
                sec_lyr, right.lyric_language or rules.lyric_language, rules
            )
            new_notes.append(right)
            created_ids.append(right.id)
            affected.extend([note, right])
        if not new_notes:
            raise ValueError(_t("ai_tools.notes.split_none"))
        trk.notes.extend(new_notes)
        trk.notes.sort(key=lambda n: (n.start_pos, n.key_number))
        return ToolOutcome(
            data={"action": "split", "track_id": trk.id, "created_ids": created_ids, "count": len(created_ids)},
            summary=_t("ai_tools.notes.split_summary", count=len(created_ids)),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(affected),
            tx_title=_t("ai_tools.notes.split_tx", count=len(created_ids)),
        )

    targets = _select_target_notes(
        trk,
        note_ids=args.note_ids,
        slot_id=args.slot_id,
        start_tick=args.start_tick,
        end_tick=args.end_tick,
        fallback_to_selection=True,
    )
    if not targets:
        raise ValueError(_t("ai_tools.err.no_target_notes"))

    if args.action == "delete":
        to_delete = [n for n in targets if args.force_locked or not n.locked]
        skipped_locked = [n.id for n in targets if n.locked and not args.force_locked]
        if not to_delete:
            raise ValueError(_t("ai_tools.notes.delete_all_locked"))
        del_ids = {n.id for n in to_delete}
        del_range = _notes_range_ticks(to_delete)
        trk.notes = [n for n in trk.notes if n.id not in del_ids]
        if trk.params is not None:
            for nid in del_ids:
                trk.params.phoneme_overrides.pop(nid, None)
        return ToolOutcome(
            data={
                "action": "delete",
                "track_id": trk.id,
                "deleted_count": len(del_ids),
                "skipped_locked_ids": skipped_locked,
            },
            summary=_t("ai_tools.notes.delete_summary", name=trk.name, count=len(del_ids)),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=del_range,
            tx_title=_t("ai_tools.notes.delete_tx", count=len(del_ids)),
        )

    if args.action == "merge":
        if len(targets) < 2:
            raise ValueError(_t("ai_tools.notes.merge_min_two"))
        ordered_t = sorted(targets, key=lambda n: (n.start_pos, n.key_number))
        keeper = ordered_t[0]
        merged_end = max(n.start_pos + n.length for n in ordered_t)
        keeper.length = max(15, merged_end - keeper.start_pos)
        keeper.original_length = keeper.length
        drop_ids = {n.id for n in ordered_t[1:]}
        trk.notes = [n for n in trk.notes if n.id not in drop_ids]
        return ToolOutcome(
            data={
                "action": "merge",
                "track_id": trk.id,
                "merged_note_id": keeper.id,
                "removed_count": len(drop_ids),
                "new_length": keeper.length,
            },
            summary=_t("ai_tools.notes.merge_summary", count=len(ordered_t), length=keeper.length),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(keeper.start_pos, keeper.start_pos + keeper.length),
            tx_title=_t("ai_tools.notes.merge_tx", count=len(ordered_t)),
        )

    if args.action == "transpose":
        if args.semitones is None or args.semitones == 0:
            raise ValueError(_t("ai_tools.notes.transpose_nonzero"))
        for n in targets:
            n.key_number = max(0, min(127, n.key_number + int(args.semitones)))
        return ToolOutcome(
            data={"action": "transpose", "track_id": trk.id, "count": len(targets), "semitones": args.semitones},
            summary=_t("ai_tools.notes.transpose_summary", count=len(targets), semitones=args.semitones),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(targets),
            tx_title=_t("ai_tools.notes.transpose_tx", semitones=args.semitones),
        )

    if args.action == "shift_time":
        if args.delta_ticks is None or args.delta_ticks == 0:
            raise ValueError(_t("ai_tools.notes.shift_nonzero"))
        delta = int(args.delta_ticks)
        for n in targets:
            n.start_pos = max(0, n.start_pos + delta)
        trk.notes.sort(key=lambda n: (n.start_pos, n.key_number))
        return ToolOutcome(
            data={"action": "shift_time", "track_id": trk.id, "count": len(targets), "delta_ticks": delta},
            summary=_t("ai_tools.notes.shift_summary", count=len(targets), delta=delta),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(targets),
            tx_title=_t("ai_tools.notes.shift_tx", count=len(targets)),
        )

    if args.action == "resize":
        if args.length is None and args.scale is None and args.delta_ticks is None:
            raise ValueError(_t("ai_tools.notes.resize_missing"))
        for n in targets:
            if args.length is not None:
                n.length = max(15, int(args.length))
            elif args.scale is not None:
                n.length = max(15, int(round(n.length * float(args.scale))))
            elif args.delta_ticks is not None:
                n.length = max(15, n.length + int(args.delta_ticks))
            n.original_length = n.length
        return ToolOutcome(
            data={"action": "resize", "track_id": trk.id, "count": len(targets)},
            summary=_t("ai_tools.notes.resize_summary", count=len(targets)),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(targets),
            tx_title=_t("ai_tools.notes.resize_tx", count=len(targets)),
        )

    if args.action == "quantize":
        grid = max(15, int(args.grid_ticks))
        for n in targets:
            n.start_pos = max(0, int(round(n.start_pos / grid) * grid))
            if args.quantize_length:
                n.length = max(grid, int(round(n.length / grid) * grid))
                n.original_length = n.length
        trk.notes.sort(key=lambda n: (n.start_pos, n.key_number))
        return ToolOutcome(
            data={"action": "quantize", "track_id": trk.id, "count": len(targets), "grid_ticks": grid},
            summary=_t("ai_tools.notes.quantize_summary", grid=grid, count=len(targets)),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(targets),
            tx_title=_t("ai_tools.notes.quantize_tx", count=len(targets)),
        )

    if args.action == "legato":
        ordered_all = sorted(trk.notes, key=lambda n: (n.start_pos, n.key_number))
        target_ids = {n.id for n in targets}
        extended = 0
        for idx, n in enumerate(ordered_all[:-1]):
            if n.id not in target_ids:
                continue
            nxt = ordered_all[idx + 1]
            gap = nxt.start_pos - (n.start_pos + n.length)
            if 0 < gap <= args.max_gap_ticks:
                n.length = max(15, nxt.start_pos - n.start_pos)
                n.original_length = n.length
                extended += 1
        return ToolOutcome(
            data={"action": "legato", "track_id": trk.id, "extended_count": extended},
            summary=_t("ai_tools.notes.legato_summary", count=extended),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(targets),
            tx_title=_t("ai_tools.notes.legato_tx", count=extended),
        )

    if args.action == "set_slur":
        val = True if args.is_slur is None else bool(args.is_slur)
        for n in targets:
            n.is_slur = val
            if val:
                n.lyric = slur_sym
                n.custom_lyric = slur_sym
                n.phoneme = _derive_note_phoneme_for_language(
                    slur_sym, n.lyric_language or rules.lyric_language, rules
                )
            elif n.custom_lyric in ("-", "ー"):
                n.custom_lyric = None
        return ToolOutcome(
            data={"action": "set_slur", "track_id": trk.id, "count": len(targets), "is_slur": val},
            summary=_t("ai_tools.notes.slur_summary", count=len(targets), val=val),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(targets),
            tx_title=_t("ai_tools.notes.slur_tx", count=len(targets)),
        )

    # set_lock
    lock_val = True if args.locked is None else bool(args.locked)
    for n in targets:
        n.locked = lock_val
    return ToolOutcome(
        data={"action": "set_lock", "track_id": trk.id, "count": len(targets), "locked": lock_val},
        summary=_t("ai_tools.notes.lock_summary" if lock_val else "ai_tools.notes.unlock_summary", count=len(targets)),
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=_notes_range_ticks(targets),
        tx_title=_t("ai_tools.notes.lock_tx" if lock_val else "ai_tools.notes.unlock_tx", count=len(targets)),
    )


class OrnamentNotesArgs(BaseModel):
    style: Literal["grace_note", "mordent_turn", "breath_note"]
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    note_ids: Optional[list[str]] = Field(default=None, max_length=200)
    slot_id: Optional[str] = None
    start_tick: Optional[int] = Field(default=None, ge=0, le=_MAX_TICK)
    end_tick: Optional[int] = Field(default=None, ge=0, le=_MAX_TICK)
    direction: Literal["up", "down", "auto"] = Field(
        default="auto",
        description="ai_tools.field.ornament_direction",
    )
    grace_ticks: int = Field(default=60, ge=20, le=240, description="ai_tools.field.grace_ticks")
    breath_ticks: int = Field(default=120, ge=45, le=480, description="ai_tools.field.breath_ticks")
    min_breath_gap_ticks: int = Field(
        default=90, ge=45, le=1920, description="ai_tools.field.min_breath_gap_ticks"
    )
    scale_pitch_classes: Optional[list[int]] = Field(
        default=None,
        min_length=1,
        max_length=12,
        description="ai_tools.field.scale_pitch_classes",
    )
    add_glide: bool = Field(default=True, description="ai_tools.field.add_glide")

    @field_validator("start_tick", "end_tick", mode="before")
    @classmethod
    def _coerce_optional_ticks(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)

    @field_validator("grace_ticks", "breath_ticks", "min_breath_gap_ticks", mode="before")
    @classmethod
    def _coerce_dur_ints(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=False)

    @field_validator("scale_pitch_classes", mode="before")
    @classmethod
    def _validate_scale_pcs(cls, v: Any) -> Any:
        if v is None:
            return None
        if not isinstance(v, list):
            raise ValueError(_t("ai_tools.ornament.scale_must_be_list"))
        cleaned: list[int] = []
        for item in v:
            iv = _coerce_safe_int(item, allow_none=False)
            if not (0 <= iv <= 11):
                raise ValueError(_t("ai_tools.ornament.scale_oob", val=iv))
            if iv not in cleaned:
                cleaned.append(iv)
        return cleaned


def _apply_batch_portamento_glides(
    params: Optional[TrackParams],
    glide_groups: Sequence[tuple[list[NoteItem], int, int]],
) -> TrackParams:
    """Apply portamento glides for multiple note groups with a single TrackParams clone and merge pass."""
    work = params.model_copy(deep=True) if params is not None else TrackParams()
    if not glide_groups:
        return work

    replaced_ranges: list[tuple[int, int]] = []
    generated_pts: list[PitchControlPoint] = []
    mode = work.pitch_mode

    for seg_notes, trans_ticks, max_gap in glide_groups:
        tmp_params, info = curve_macros.portamento(
            TrackParams(pitch_mode=mode),
            seg_notes,
            transition_ticks=trans_ticks,
            max_gap_ticks=max_gap,
        )
        if tmp_params.pitch_points:
            generated_pts.extend(tmp_params.pitch_points)
            rt = info.get("range_ticks")
            if isinstance(rt, list) and len(rt) == 2:
                replaced_ranges.append((int(rt[0]), int(rt[1])))

    if not generated_pts:
        return work

    kept: list[PitchControlPoint] = []
    for pt in work.pitch_points:
        if any(lo <= pt.tick <= hi for lo, hi in replaced_ranges):
            continue
        kept.append(pt)

    by_tick: dict[int, PitchControlPoint] = {pt.tick: pt for pt in kept}
    for pt in generated_pts:
        by_tick[pt.tick] = pt

    merged = [by_tick[t] for t in sorted(by_tick.keys())]
    work.pitch_points = curve_macros._decimate_sorted_points(merged, MAX_PITCH_CONTROL_POINTS)
    return work


async def _tool_ornament_notes(args: OrnamentNotesArgs, _ctx: ToolExecutionContext) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    rules = _effective_track_rules(proj, trk)
    slur_sym = slur_symbol_for_engine(rules.target_engine)

    key_info = _estimate_key_krumhansl_schmuckler(trk.notes)
    scale_pcs: list[int] = (
        list(args.scale_pitch_classes)
        if args.scale_pitch_classes
        else list(key_info["scale_pitch_classes"])
    )

    if args.style == "breath_note":
        all_sorted = sorted(trk.notes, key=lambda n: (n.start_pos, n.key_number))
        if not all_sorted:
            raise ValueError(_t("ai_tools.ornament.no_notes_breath"))

        if args.note_ids:
            targets = _select_target_notes(trk, note_ids=args.note_ids)
        elif args.slot_id:
            slot_notes = [n for n in _select_target_notes(trk, slot_id=args.slot_id) if not _is_breath_or_skipped(n)]
            targets = slot_notes[:1]
        elif args.start_tick is not None or args.end_tick is not None:
            in_range = [
                n
                for n in _select_target_notes(trk, start_tick=args.start_tick, end_tick=args.end_tick)
                if not _is_breath_or_skipped(n)
            ]
            in_range_ids = {x.id for x in in_range}
            first_in_range_id = in_range[0].id if in_range else None
            # Pick phrase-opening notes (slot starts or notes preceded by sufficient rest)
            slot_first_ids: set[str] = set()
            for sl in trk.slots:
                s_notes = sorted(
                    [
                        n
                        for n in in_range
                        if n.slot_id == sl.id or (n.slot_id is None and sl.start_tick <= n.start_pos < sl.end_tick)
                    ],
                    key=lambda x: (x.start_pos, x.key_number),
                )
                if s_notes:
                    slot_first_ids.add(s_notes[0].id)
            targets = []
            prev_end_scan = 0
            for n in all_sorted:
                if n.id in in_range_ids:
                    gap = n.start_pos - prev_end_scan
                    if (
                        n.id in slot_first_ids
                        or (not slot_first_ids and (n.id == first_in_range_id or gap >= args.min_breath_gap_ticks))
                    ):
                        targets.append(n)
                prev_end_scan = max(prev_end_scan, n.start_pos + n.length)
        else:
            sel = _select_target_notes(trk, fallback_to_selection=True)
            if sel:
                targets = [n for n in sel if not _is_breath_or_skipped(n)]
            else:
                targets = []
                if trk.slots:
                    for sl in sorted(trk.slots, key=lambda s: (s.start_tick, s.index)):
                        s_notes = sorted(
                            [
                                n
                                for n in all_sorted
                                if not _is_breath_or_skipped(n)
                                and (
                                    n.slot_id == sl.id
                                    or (n.slot_id is None and sl.start_tick <= n.start_pos < sl.end_tick)
                                )
                            ],
                            key=lambda x: (x.start_pos, x.key_number),
                        )
                        if s_notes:
                            targets.append(s_notes[0])
                else:
                    prev_e = 0
                    for idx_n, n in enumerate(all_sorted):
                        if not _is_breath_or_skipped(n) and (idx_n == 0 or (n.start_pos - prev_e) >= args.min_breath_gap_ticks):
                            targets.append(n)
                        prev_e = max(prev_e, n.start_pos + n.length)

        if not targets:
            raise ValueError(_t("ai_tools.ornament.no_breath_targets"))

        targets = sorted(targets, key=lambda x: (x.start_pos, x.key_number))
        truncated_targets = max(0, len(targets) - _MAX_ORNAMENT_TARGETS)
        targets = targets[:_MAX_ORNAMENT_TARGETS]

        created_ids: list[str] = []
        affected: list[NoteItem] = []
        skipped_tight = 0

        for note in targets:
            if _is_breath_or_skipped(note):
                continue
            preceding = [
                p
                for p in trk.notes
                if p.id != note.id and p.start_pos < note.start_pos
            ]
            prev_note = max(preceding, key=lambda p: p.start_pos + p.length) if preceding else None
            if prev_note is not None:
                prev_lyr = (prev_note.custom_lyric or prev_note.lyric or "").strip().lower()
                if prev_lyr == "br" and (note.start_pos - (prev_note.start_pos + prev_note.length)) <= 480:
                    skipped_tight += 1
                    continue
                prev_end = prev_note.start_pos + prev_note.length
            else:
                prev_end = 0

            avail_gap = note.start_pos - prev_end
            if avail_gap < args.min_breath_gap_ticks:
                skipped_tight += 1
                continue

            max_fit = avail_gap - 10 if avail_gap >= 60 else avail_gap
            b_len = min(args.breath_ticks, max_fit)
            if b_len < 45:
                skipped_tight += 1
                continue

            b_start = note.start_pos - b_len
            if b_start < prev_end or b_start < 0:
                skipped_tight += 1
                continue

            eff_lang = note.lyric_language or rules.lyric_language
            br_phoneme = _derive_note_phoneme_for_language("br", eff_lang, rules)
            br_note = NoteItem(
                id=f"n_{uuid.uuid4().hex[:8]}",
                start_pos=b_start,
                length=b_len,
                original_length=b_len,
                key_number=note.key_number,
                velocity=max(30, min(70, note.velocity)),
                lyric="br",
                custom_lyric="br",
                phoneme=br_phoneme,
                custom_phoneme=br_phoneme,
                lyric_language=note.lyric_language,
                is_slur=False,
                slot_id=note.slot_id,
            )
            trk.notes.append(br_note)
            created_ids.append(br_note.id)
            affected.extend([br_note, note])

        if not created_ids:
            raise ValueError(
                _t("ai_tools.ornament.breath_gap_too_small", min_gap=args.min_breath_gap_ticks)
            )
        trk.notes.sort(key=lambda n: (n.start_pos, n.key_number))
        return ToolOutcome(
            data={
                "style": "breath_note",
                "track_id": trk.id,
                "inserted_ids": created_ids,
                "inserted_count": len(created_ids),
                "skipped_count": skipped_tight,
                "truncated_targets": truncated_targets,
                "estimated_key": key_info["key"],
                "scale_pitch_classes": scale_pcs,
            },
            summary=_t("ai_tools.ornament.breath_summary", name=trk.name, count=len(created_ids)),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(affected),
            tx_title=_t("ai_tools.ornament.breath_tx", count=len(created_ids)),
        )

    # grace_note or mordent_turn
    targets = [
        n
        for n in _select_target_notes(
            trk,
            note_ids=args.note_ids,
            slot_id=args.slot_id,
            start_tick=args.start_tick,
            end_tick=args.end_tick,
            fallback_to_selection=True,
        )
        if not _is_breath_or_skipped(n)
    ]
    if not targets:
        raise ValueError(_t("ai_tools.err.no_target_notes"))

    targets = sorted(targets, key=lambda x: (x.start_pos, x.key_number))
    truncated_targets = max(0, len(targets) - _MAX_ORNAMENT_TARGETS)
    targets = targets[:_MAX_ORNAMENT_TARGETS]

    created_ids = []
    affected = []
    skipped_count = 0
    glide_groups: list[tuple[list[NoteItem], int, int]] = []

    if args.style == "grace_note":
        for note in targets:
            if note.locked:
                skipped_count += 1
                continue
            preceding = [
                p
                for p in trk.notes
                if p.id != note.id and p.start_pos < note.start_pos
            ]
            prev_note = max(preceding, key=lambda p: p.start_pos + p.length) if preceding else None
            prev_end = (prev_note.start_pos + prev_note.length) if prev_note is not None else 0
            avail_gap = max(0, note.start_pos - prev_end)

            if args.direction == "up":
                step_dir = -1
            elif args.direction == "down":
                step_dir = 1
            else:
                if (
                    prev_note is not None
                    and (note.start_pos - (prev_note.start_pos + prev_note.length)) <= 960
                    and prev_note.key_number > note.key_number
                ):
                    step_dir = 1
                else:
                    step_dir = -1

            grace_key = _step_in_scale(note.key_number, step_dir, scale_pcs)
            if grace_key == note.key_number:
                grace_key = _step_in_scale(note.key_number, -step_dir, scale_pcs)

            g_len = min(args.grace_ticks, max(20, note.length // 2))
            if avail_gap >= g_len and note.start_pos - g_len >= prev_end:
                g_start = note.start_pos - g_len
            else:
                # Carve from head of target note without ever touching prev_end
                if note.length < 45:
                    skipped_count += 1
                    continue
                g_len = min(g_len, max(20, note.length // 3))
                if note.length - g_len < 25:
                    skipped_count += 1
                    continue
                g_start = note.start_pos
                note.start_pos = note.start_pos + g_len
                note.length = note.length - g_len
                note.original_length = note.length

            eff_lang = note.lyric_language or rules.lyric_language
            orig_lyr = (note.custom_lyric if note.custom_lyric is not None else note.lyric) or ""
            grace_ph = (
                _derive_note_phoneme_for_language(orig_lyr, eff_lang, rules)
                if orig_lyr
                else None
            )
            grace = NoteItem(
                id=f"n_{uuid.uuid4().hex[:8]}",
                start_pos=g_start,
                length=g_len,
                original_length=g_len,
                key_number=grace_key,
                velocity=max(20, min(127, int(round(note.velocity * 0.9)))),
                lyric=orig_lyr,
                custom_lyric=orig_lyr if orig_lyr else None,
                phoneme=grace_ph,
                custom_phoneme=grace_ph,
                lyric_language=note.lyric_language,
                is_slur=False,
                slot_id=note.slot_id,
            )
            if orig_lyr:
                note.lyric = slur_sym
                note.custom_lyric = slur_sym
                note.is_slur = True
                note.phoneme = _derive_note_phoneme_for_language(
                    slur_sym, eff_lang, rules, prev_kana=orig_lyr
                )
                note.custom_phoneme = note.phoneme

            trk.notes.append(grace)
            created_ids.append(grace.id)
            affected.extend([grace, note])

            if args.add_glide:
                glide_groups.append(([grace, note], max(20, min(90, g_len)), 60))

        if not created_ids:
            raise ValueError(_t("ai_tools.ornament.grace_none"))
        if args.add_glide and glide_groups:
            trk.params = _apply_batch_portamento_glides(trk.params, glide_groups)
        trk.notes.sort(key=lambda n: (n.start_pos, n.key_number))
        return ToolOutcome(
            data={
                "style": "grace_note",
                "track_id": trk.id,
                "inserted_ids": created_ids,
                "inserted_count": len(created_ids),
                "skipped_count": skipped_count,
                "truncated_targets": truncated_targets,
                "estimated_key": key_info["key"],
                "scale_pitch_classes": scale_pcs,
            },
            summary=_t(
                "ai_tools.ornament.grace_summary",
                name=trk.name,
                count=len(created_ids),
                musical_key=key_info["key"],
            ),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(affected),
            tx_title=_t("ai_tools.ornament.grace_tx", count=len(created_ids)),
        )

    # style == "mordent_turn"
    for note in targets:
        if note.locked or note.length < 120:
            skipped_count += 1
            continue
        orig_start = note.start_pos
        orig_len = note.length
        orig_end = orig_start + orig_len
        eff_lang = note.lyric_language or rules.lyric_language
        orig_lyr = (note.custom_lyric if note.custom_lyric is not None else note.lyric) or ""
        slur_ph = _derive_note_phoneme_for_language(
            slur_sym, eff_lang, rules, prev_kana=orig_lyr or None
        )

        dir1 = -1 if args.direction == "down" else 1
        orn_len = min(args.grace_ticks, max(30, orig_len // 6))
        use_full_turn = orig_len >= orn_len * 5

        if use_full_turn:
            head_len = max(orn_len, min(orig_len // 4, orn_len * 2))
            orn_keys = [
                _step_in_scale(note.key_number, dir1, scale_pcs),
                _step_in_scale(note.key_number, -dir1, scale_pcs),
            ]
        else:
            orn_len = max(30, min(args.grace_ticks, orig_len // 4))
            head_len = max(30, orig_len // 4)
            orn_keys = [_step_in_scale(note.key_number, dir1, scale_pcs)]

        tail_start = orig_start + head_len + orn_len * len(orn_keys)
        tail_len = orig_end - tail_start
        if tail_len < 30:
            skipped_count += 1
            continue

        # Shorten head note cleanly while keeping original lyric
        note.length = head_len
        note.original_length = head_len

        seg_notes: list[NoteItem] = [note]
        cur_t = orig_start + head_len
        for o_key in orn_keys:
            orn_note = NoteItem(
                id=f"n_{uuid.uuid4().hex[:8]}",
                start_pos=cur_t,
                length=orn_len,
                original_length=orn_len,
                key_number=o_key,
                velocity=max(20, min(127, int(round(note.velocity * 0.92)))),
                lyric=slur_sym,
                custom_lyric=slur_sym,
                phoneme=slur_ph,
                custom_phoneme=slur_ph,
                lyric_language=note.lyric_language,
                is_slur=True,
                slot_id=note.slot_id,
            )
            trk.notes.append(orn_note)
            created_ids.append(orn_note.id)
            seg_notes.append(orn_note)
            cur_t += orn_len

        tail_note = NoteItem(
            id=f"n_{uuid.uuid4().hex[:8]}",
            start_pos=cur_t,
            length=orig_end - cur_t,
            original_length=orig_end - cur_t,
            key_number=note.key_number,
            velocity=note.velocity,
            lyric=slur_sym,
            custom_lyric=slur_sym,
            phoneme=slur_ph,
            custom_phoneme=slur_ph,
            lyric_language=note.lyric_language,
            is_slur=True,
            slot_id=note.slot_id,
        )
        trk.notes.append(tail_note)
        created_ids.append(tail_note.id)
        seg_notes.append(tail_note)
        affected.extend(seg_notes)

        if args.add_glide:
            glide_groups.append((seg_notes, max(20, min(60, orn_len)), 30))

    if not created_ids:
        raise ValueError(_t("ai_tools.ornament.mordent_none"))
    if args.add_glide and glide_groups:
        trk.params = _apply_batch_portamento_glides(trk.params, glide_groups)
    trk.notes.sort(key=lambda n: (n.start_pos, n.key_number))
    return ToolOutcome(
        data={
            "style": "mordent_turn",
            "track_id": trk.id,
            "inserted_ids": created_ids,
            "inserted_count": len(created_ids),
            "skipped_count": skipped_count,
            "truncated_targets": truncated_targets,
            "estimated_key": key_info["key"],
            "scale_pitch_classes": scale_pcs,
        },
        summary=_t("ai_tools.ornament.mordent_summary", name=trk.name, count=len(created_ids)),
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=_notes_range_ticks(affected),
        tx_title=_t("ai_tools.ornament.mordent_tx"),
    )


# ======================================================================
# Domain 4: Musical Sections & Phrase Slots
# ======================================================================


class AnalyzeMusicalContextArgs(BaseModel):
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    max_phrases: int = Field(default=48, ge=1, le=200, description="ai_tools.field.max_phrases")

    @field_validator("max_phrases", mode="before")
    @classmethod
    def _coerce_max_phrases(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=False)


async def _tool_analyze_musical_context(
    args: AnalyzeMusicalContextArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)

    ordered_notes = sorted(trk.notes, key=lambda n: (n.start_pos, n.key_number))
    singing_notes = [n for n in ordered_notes if not _is_breath_or_skipped(n)]
    pitch_pool = singing_notes if singing_notes else ordered_notes

    estimated_key = _estimate_key_krumhansl_schmuckler(ordered_notes)

    if pitch_pool:
        all_keys = [int(n.key_number) for n in pitch_pool]
        low_midi = min(all_keys)
        high_midi = max(all_keys)
        median_midi = float(np.median(all_keys))
        pitch_range: dict[str, Any] = {
            "low_midi": low_midi,
            "high_midi": high_midi,
            "median_midi": round(median_midi, 1),
            "low_pitch": _midi_to_pitch_name(low_midi),
            "high_pitch": _midi_to_pitch_name(high_midi),
            "median_pitch": _midi_to_pitch_name(int(round(median_midi))),
            "span_semitones": high_midi - low_midi,
        }
    else:
        low_midi = 60
        high_midi = 60
        pitch_range = {
            "low_midi": None,
            "high_midi": None,
            "median_midi": None,
            "low_pitch": None,
            "high_pitch": None,
            "median_pitch": None,
            "span_semitones": 0,
        }

    tempos = (
        sorted(proj.tempos, key=lambda t: t.position)
        if proj.tempos
        else [TempoPoint(position=0, bpm=120.0)]
    )
    time_sigs = (
        sorted(proj.time_signatures, key=lambda ts: ts.bar_index)
        if proj.time_signatures
        else [TimeSignaturePoint(bar_index=0, numerator=4, denominator=4)]
    )
    unique_bpms = sorted({round(float(t.bpm), 2) for t in tempos})
    primary_bpm = round(float(tempos[0].bpm), 2)
    if len(tempos) > 1 and ordered_notes:
        song_end = max(n.start_pos + n.length for n in ordered_notes)
        bpm_weights: dict[float, int] = {}
        for idx_t, tp in enumerate(tempos):
            seg_s = tp.position
            seg_e = tempos[idx_t + 1].position if idx_t + 1 < len(tempos) else max(song_end, seg_s)
            dur_t = max(0, seg_e - seg_s)
            b_val = round(float(tp.bpm), 2)
            bpm_weights[b_val] = bpm_weights.get(b_val, 0) + dur_t
        if bpm_weights:
            primary_bpm = max(bpm_weights.items(), key=lambda kv: kv[1])[0]

    ts0 = time_sigs[0]
    tempo_summary: dict[str, Any] = {
        "primary_bpm": primary_bpm,
        "min_bpm": min(unique_bpms) if unique_bpms else 120.0,
        "max_bpm": max(unique_bpms) if unique_bpms else 120.0,
        "is_variable_tempo": len(unique_bpms) > 1,
        "tempo_points_count": len(tempos),
        "primary_time_signature": f"{ts0.numerator}/{ts0.denominator}",
        "time_signatures": [
            f"{ts.numerator}/{ts.denominator}@M{ts.bar_index + 1}" for ts in time_sigs[:8]
        ],
        "ticks_per_beat": proj.ticks_per_beat,
    }

    # Resolve phrases: prefer persisted slots; fallback to read-only temporary rest segmentation
    using_temp_slots = False
    if trk.slots:
        active_sections = sorted(trk.sections, key=lambda s: (s.start_tick, s.index))
        active_slots = sorted(trk.slots, key=lambda s: (s.start_tick, s.index))
    elif ordered_notes:
        active_sections, active_slots = _auto_detect_structure(
            ordered_notes, preserve_lyrics=True
        )
        using_temp_slots = True
    else:
        active_sections, active_slots = [], []

    sec_label_by_id = {s.id: s.label for s in active_sections}
    long_note_threshold = max(1, int(round(proj.ticks_per_beat * 1.5)))
    pitch_span = max(1, high_midi - low_midi)

    # Pre-index chronological note end positions for fast breath-gap lookup
    note_ends_by_idx: list[int] = []
    running_end = 0
    for n in ordered_notes:
        note_ends_by_idx.append(running_end)
        running_end = max(running_end, n.start_pos + n.length)
    idx_by_note_id = {n.id: idx_n for idx_n, n in enumerate(ordered_notes)}

    phrases_out: list[dict[str, Any]] = []
    for sl in active_slots[: args.max_phrases]:
        if using_temp_slots:
            p_notes = [n for n in ordered_notes if sl.start_tick <= n.start_pos < sl.end_tick]
        else:
            by_slot = [n for n in ordered_notes if n.slot_id == sl.id]
            if by_slot:
                p_notes = [
                    n
                    for n in ordered_notes
                    if n.slot_id == sl.id
                    or (n.slot_id is None and sl.start_tick <= n.start_pos < sl.end_tick)
                ]
            else:
                p_notes = [
                    n
                    for n in ordered_notes
                    if sl.start_tick <= n.start_pos < sl.end_tick
                    or (sl.start_tick == sl.end_tick and n.start_pos == sl.start_tick)
                ]

        p_singing = [n for n in p_notes if not _is_breath_or_skipped(n)]
        p_pitch_pool = p_singing if p_singing else p_notes

        eff_start = p_notes[0].start_pos if p_notes else sl.start_tick
        eff_end = (
            max(n.start_pos + n.length for n in p_notes) if p_notes else sl.end_tick
        )
        b1 = _tick_to_bar_number(eff_start, proj.ticks_per_beat, time_sigs)
        b2 = _tick_to_bar_number(max(eff_start, eff_end - 1), proj.ticks_per_beat, time_sigs)
        bar_range = f"M{b1}" if b1 == b2 else f"M{b1}-M{b2}"

        slot_text = (sl.lyric_text or "").strip()
        lyrics_text = slot_text if slot_text else _reconstruct_lyrics_from_notes(p_notes)

        if p_pitch_pool:
            p_keys = [int(n.key_number) for n in p_pitch_pool]
            p_low = min(p_keys)
            p_high = max(p_keys)
            p_mean = sum(p_keys) / float(len(p_keys))
            rel_height = (
                0.5
                if high_midi == low_midi
                else max(0.0, min(1.0, (p_mean - low_midi) / float(pitch_span)))
            )
            contour = _classify_pitch_contour(p_keys)
            dur_ms = _ticks_to_ms_between(eff_start, eff_end, proj.ticks_per_beat, tempos)
            density_nps = round(len(p_pitch_pool) / max(0.05, dur_ms / 1000.0), 2)
        else:
            p_low = None
            p_high = None
            p_mean = None
            rel_height = 0.0
            contour = "flat"
            density_nps = 0.0

        long_notes = [
            {
                "id": n.id,
                "lyric": (n.custom_lyric or n.lyric or ""),
                "key_number": n.key_number,
                "pitch": _midi_to_pitch_name(n.key_number),
                "start_pos": n.start_pos,
                "length": n.length,
                "beats": round(n.length / float(max(1, proj.ticks_per_beat)), 2),
            }
            for n in p_singing
            if n.length >= long_note_threshold
        ]

        if p_notes:
            first_idx = idx_by_note_id.get(p_notes[0].id, 0)
            prev_end_tick = note_ends_by_idx[first_idx]
            breath_gap_ms = round(
                _ticks_to_ms_between(prev_end_tick, p_notes[0].start_pos, proj.ticks_per_beat, tempos),
                1,
            )
        else:
            breath_gap_ms = 0.0

        phrases_out.append(
            {
                "slot_id": sl.id,
                "section_label": sec_label_by_id.get(sl.section_id or "", ""),
                "bar_range": bar_range,
                "start_tick": sl.start_tick,
                "end_tick": sl.end_tick,
                "note_count": len(p_notes),
                "lyrics_text": lyrics_text,
                "pitch_low": p_low,
                "pitch_high": p_high,
                "pitch_mean": round(p_mean, 1) if p_mean is not None else None,
                "pitch_range_text": (
                    f"{_midi_to_pitch_name(p_low)}-{_midi_to_pitch_name(p_high)}"
                    if p_low is not None and p_high is not None
                    else ""
                ),
                "relative_height": round(rel_height, 3),
                "contour": contour,
                "density_nps": density_nps,
                "long_notes": long_notes,
                "breath_gap_before_ms": breath_gap_ms,
                "has_existing_tuning": _range_has_existing_tuning(
                    trk.params, p_notes, eff_start, eff_end
                ),
            }
        )

    return ToolOutcome(
        data={
            "track_id": trk.id,
            "track_name": trk.name,
            "lyric_language": trk.lyric_language or proj.rules.lyric_language,
            "note_count": len(ordered_notes),
            "estimated_key": estimated_key,
            "pitch_range": pitch_range,
            "tempo_summary": tempo_summary,
            "is_auto_segmented": using_temp_slots,
            "total_phrases": len(active_slots),
            "returned_phrases": len(phrases_out),
            "truncated": len(active_slots) > len(phrases_out),
            "phrases": phrases_out,
        },
        summary=_t(
            "ai_tools.context.summary",
            name=trk.name,
            musical_key=estimated_key["key"],
            low=pitch_range["low_pitch"] or "-",
            high=pitch_range["high_pitch"] or "-",
            returned=len(phrases_out),
            total=len(active_slots),
        ),
    )


class GetStructureArgs(BaseModel):
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)


async def _tool_get_structure(args: GetStructureArgs, _ctx: ToolExecutionContext) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    rules = _effective_track_rules(proj, trk)

    slots_out = []
    for sl in sorted(trk.slots, key=lambda s: (s.start_tick, s.index)):
        slot_notes = [
            n
            for n in trk.notes
            if n.slot_id == sl.id or (sl.start_tick <= n.start_pos < sl.end_tick)
        ]
        filled = sum(1 for n in slot_notes if (n.lyric or "").strip() and not n.is_skipped)
        sl_lang = sl.lyric_language or rules.lyric_language
        slots_out.append(
            {
                "id": sl.id,
                "section_id": sl.section_id,
                "index": sl.index,
                "start_tick": sl.start_tick,
                "end_tick": sl.end_tick,
                "note_count": len(slot_notes),
                "filled_count": filled,
                "lyric_text": sl.lyric_text,
                "lyric_language": sl_lang,
                "reading_overrides": sl.reading_overrides,
                "slur_spans": sl.slur_spans,
            }
        )
    sections_out = [
        s.model_dump() for s in sorted(trk.sections, key=lambda s: (s.start_tick, s.index))
    ]
    return ToolOutcome(
        data={
            "track_id": trk.id,
            "track_name": trk.name,
            "sections": sections_out,
            "slots": slots_out,
        },
        summary=_t(
            "ai_tools.structure.get_summary",
            name=trk.name,
            sections=len(sections_out),
            slots=len(slots_out),
        ),
    )


class AutoDetectStructureArgs(BaseModel):
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    phrase_gap_ticks: int = Field(default=360, ge=60, le=3840)
    section_gap_ticks: int = Field(default=1200, ge=240, le=7680)
    max_phrases_per_section: int = Field(default=4, ge=1, le=16)
    preserve_lyrics: bool = True


async def _tool_auto_detect_structure(
    args: AutoDetectStructureArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    sections, slots = _auto_detect_structure(
        notes=trk.notes,
        phrase_gap_ticks=args.phrase_gap_ticks,
        section_gap_ticks=args.section_gap_ticks,
        max_phrases_per_section=args.max_phrases_per_section,
        preserve_lyrics=args.preserve_lyrics,
    )
    trk.sections = sections
    trk.slots = slots
    rep = _realign_track_slots(proj, trk)
    return ToolOutcome(
        data={
            "track_id": trk.id,
            "section_count": len(trk.sections),
            "slot_count": len(trk.slots),
            "total_notes": rep.total_notes,
            "total_assigned": rep.total_assigned,
            "sections": [s.model_dump() for s in trk.sections],
            "slots": [
                {
                    "id": sl.id,
                    "section_id": sl.section_id,
                    "index": sl.index,
                    "start_tick": sl.start_tick,
                    "end_tick": sl.end_tick,
                    "note_count": rep.slot_reports[sl.id].note_count if sl.id in rep.slot_reports else 0,
                    "lyric_text": sl.lyric_text,
                }
                for sl in trk.slots
            ],
        },
        summary=_t(
            "ai_tools.structure.detect_summary",
            name=trk.name,
            sections=len(trk.sections),
            slots=len(trk.slots),
        ),
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=_notes_range_ticks(trk.notes),
        tx_title=_t("ai_tools.structure.detect_tx"),
    )


class ManageSectionsArgs(BaseModel):
    action: Literal["add", "rename", "reorder", "delete"]
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    section_id: Optional[str] = None
    label: Optional[str] = Field(default=None, min_length=1, max_length=64)
    color: Optional[str] = Field(default=None, max_length=32)
    start_tick: Optional[int] = Field(default=None, ge=0)
    end_tick: Optional[int] = Field(default=None, ge=0)
    section_ids_order: Optional[list[str]] = None

    @field_validator("start_tick", "end_tick", mode="before")
    @classmethod
    def _coerce_optional_ticks(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)


async def _tool_manage_sections(args: ManageSectionsArgs, _ctx: ToolExecutionContext) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)

    if args.action == "add":
        sec_idx = len(trk.sections)
        s_t = args.start_tick if args.start_tick is not None else (
            max((s.end_tick for s in trk.sections), default=0)
        )
        e_t = args.end_tick if args.end_tick is not None else (s_t + 1920)
        if e_t < s_t:
            raise ValueError(_t("ai_tools.sections.invalid_range"))
        sec = SectionItem(
            id=f"sec_{uuid.uuid4().hex[:8]}",
            index=sec_idx,
            label=(args.label or f"S{sec_idx + 1}").strip(),
            color=args.color or SECTION_PALETTE[sec_idx % len(SECTION_PALETTE)],
            start_tick=s_t,
            end_tick=e_t,
        )
        trk.sections.append(sec)
        trk.sections.sort(key=lambda s: (s.start_tick, s.index))
        for i, item in enumerate(trk.sections):
            item.index = i
        return ToolOutcome(
            data={"action": "add", "section": sec.model_dump()},
            summary=_t("ai_tools.sections.add_summary", label=sec.label, start=sec.start_tick, end=sec.end_tick),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(sec.start_tick, sec.end_tick),
            tx_title=_t("ai_tools.sections.add_tx", label=sec.label),
        )

    if args.action == "reorder":
        if not args.section_ids_order:
            raise ValueError(_t("ai_tools.sections.reorder_missing"))
        by_id = {s.id: s for s in trk.sections}
        reordered: list[SectionItem] = []
        for sid in args.section_ids_order:
            if sid in by_id and by_id[sid] not in reordered:
                reordered.append(by_id[sid])
        for s in trk.sections:
            if s not in reordered:
                reordered.append(s)
        for i, item in enumerate(reordered):
            item.index = i
        trk.sections = reordered
        return ToolOutcome(
            data={"action": "reorder", "section_ids": [s.id for s in trk.sections]},
            summary=_t("ai_tools.sections.reorder_summary", count=len(trk.sections)),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            tx_title=_t("ai_tools.sections.reorder_tx"),
        )

    if not args.section_id:
        raise ValueError(_t("ai_tools.sections.missing_id", action=args.action))
    sec = next((s for s in trk.sections if s.id == args.section_id), None)
    if sec is None:
        raise ValueError(_t("ai_tools.sections.not_found", section_id=args.section_id))

    if args.action == "rename":
        if not args.label and not args.color:
            raise ValueError(_t("ai_tools.sections.rename_missing"))
        old_label = sec.label
        if args.label:
            sec.label = args.label.strip()
        if args.color:
            sec.color = args.color.strip()
        return ToolOutcome(
            data={"action": "rename", "section": sec.model_dump()},
            summary=_t("ai_tools.sections.rename_summary", old=old_label, new=sec.label),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(sec.start_tick, sec.end_tick),
            tx_title=_t("ai_tools.sections.rename_tx", label=sec.label),
        )

    # delete
    trk.sections = [s for s in trk.sections if s.id != args.section_id]
    for i, item in enumerate(trk.sections):
        item.index = i
    fallback_sec = trk.sections[0].id if trk.sections else None
    for sl in trk.slots:
        if sl.section_id == args.section_id:
            sl.section_id = fallback_sec
    return ToolOutcome(
        data={"action": "delete", "deleted_section_id": args.section_id, "remaining": len(trk.sections)},
        summary=_t("ai_tools.sections.delete_summary", label=sec.label),
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=(sec.start_tick, sec.end_tick),
        tx_title=_t("ai_tools.sections.delete_tx", label=sec.label),
    )


class ManageSlotsArgs(BaseModel):
    action: Literal[
        "add",
        "split_at_tick",
        "merge_next",
        "delete",
        "duplicate",
        "move_to_section",
        "create_from_range",
        "swap_or_copy_lyric",
        "clear_lyric",
    ]
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    slot_id: Optional[str] = None
    target_slot_id: Optional[str] = None
    section_id: Optional[str] = None
    start_tick: Optional[int] = Field(default=None, ge=0)
    end_tick: Optional[int] = Field(default=None, ge=0)
    split_tick: Optional[int] = Field(default=None, ge=0)
    lyric_text: str = Field(default="", max_length=4000)
    lyric_language: Optional[LyricLanguage] = None
    swap: bool = Field(default=False, description="ai_tools.field.swap_flag")

    @field_validator("start_tick", "end_tick", "split_tick", mode="before")
    @classmethod
    def _coerce_optional_ticks(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)


async def _tool_manage_slots(args: ManageSlotsArgs, _ctx: ToolExecutionContext) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    trk.slots.sort(key=lambda s: (s.start_tick, s.index))

    if args.action in ("add", "create_from_range"):
        if args.start_tick is None or args.end_tick is None or args.end_tick <= args.start_tick:
            raise ValueError(_t("ai_tools.slots.invalid_range", action=args.action))
        sec_id = args.section_id or (trk.sections[0].id if trk.sections else None)
        sl = PhraseSlot(
            id=f"slot_{uuid.uuid4().hex[:8]}",
            section_id=sec_id,
            index=len(trk.slots),
            start_tick=args.start_tick,
            end_tick=args.end_tick,
            lyric_text=args.lyric_text,
            lyric_language=args.lyric_language,
        )
        trk.slots.append(sl)
        rep = _realign_track_slots(proj, trk)
        return ToolOutcome(
            data={"action": args.action, "slot": sl.model_dump(), "total_slots": len(trk.slots), "total_assigned": rep.total_assigned},
            summary=_t("ai_tools.slots.add_summary", start=sl.start_tick, end=sl.end_tick),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(sl.start_tick, sl.end_tick),
            tx_title=_t("ai_tools.slots.add_tx"),
        )

    if not args.slot_id:
        raise ValueError(_t("ai_tools.slots.missing_id", action=args.action))
    idx = next((i for i, s in enumerate(trk.slots) if s.id == args.slot_id), -1)
    if idx < 0:
        raise ValueError(_t("ai_tools.slots.not_found", slot_id=args.slot_id))
    sl = trk.slots[idx]

    if args.action == "split_at_tick":
        cut = args.split_tick if args.split_tick is not None else (sl.start_tick + sl.end_tick) // 2
        if not (sl.start_tick < cut < sl.end_tick):
            raise ValueError(_t("ai_tools.slots.split_oob", cut=cut, start=sl.start_tick, end=sl.end_tick))
        right = PhraseSlot(
            id=f"slot_{uuid.uuid4().hex[:8]}",
            section_id=sl.section_id,
            index=idx + 1,
            start_tick=cut,
            end_tick=sl.end_tick,
            lyric_text="",
            lyric_language=sl.lyric_language,
        )
        sl.end_tick = cut
        trk.slots.insert(idx + 1, right)
        _realign_track_slots(proj, trk)
        return ToolOutcome(
            data={"action": "split_at_tick", "left_slot_id": sl.id, "right_slot_id": right.id, "split_tick": cut},
            summary=_t("ai_tools.slots.split_summary", cut=cut),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(sl.start_tick, right.end_tick),
            tx_title=_t("ai_tools.slots.split_tx"),
        )

    if args.action == "merge_next":
        if idx + 1 >= len(trk.slots):
            raise ValueError(_t("ai_tools.slots.merge_last_err"))
        nxt = trk.slots.pop(idx + 1)
        sl.end_tick = max(sl.end_tick, nxt.end_tick)
        if nxt.lyric_text.strip():
            sl.lyric_text = (sl.lyric_text + " " + nxt.lyric_text).strip() if sl.lyric_text.strip() else nxt.lyric_text
        _realign_track_slots(proj, trk)
        return ToolOutcome(
            data={"action": "merge_next", "merged_slot_id": sl.id, "removed_slot_id": nxt.id},
            summary=_t("ai_tools.slots.merge_summary", start=sl.start_tick, end=sl.end_tick),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(sl.start_tick, sl.end_tick),
            tx_title=_t("ai_tools.slots.merge_tx"),
        )

    if args.action == "delete":
        removed = trk.slots.pop(idx)
        _realign_track_slots(proj, trk)
        return ToolOutcome(
            data={"action": "delete", "deleted_slot_id": removed.id, "remaining_slots": len(trk.slots)},
            summary=_t("ai_tools.slots.delete_summary", slot_id=removed.id),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(removed.start_tick, removed.end_tick),
            tx_title=_t("ai_tools.slots.delete_tx"),
        )

    if args.action == "duplicate":
        span = max(120, sl.end_tick - sl.start_tick)
        dup = sl.model_copy(deep=True)
        dup.id = f"slot_{uuid.uuid4().hex[:8]}"
        dup.start_tick = sl.end_tick
        dup.end_tick = sl.end_tick + span
        trk.slots.insert(idx + 1, dup)
        _realign_track_slots(proj, trk)
        return ToolOutcome(
            data={"action": "duplicate", "source_slot_id": sl.id, "new_slot": dup.model_dump()},
            summary=_t("ai_tools.slots.dup_summary", start=dup.start_tick, end=dup.end_tick),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(dup.start_tick, dup.end_tick),
            tx_title=_t("ai_tools.slots.dup_tx"),
        )

    if args.action == "move_to_section":
        if not args.section_id:
            raise ValueError(_t("ai_tools.slots.move_missing_sec"))
        target_sec = next((s for s in trk.sections if s.id == args.section_id), None)
        if target_sec is None:
            raise ValueError(_t("ai_tools.slots.target_sec_not_found", section_id=args.section_id))
        sl.section_id = target_sec.id
        return ToolOutcome(
            data={"action": "move_to_section", "slot_id": sl.id, "section_id": target_sec.id},
            summary=_t("ai_tools.slots.move_summary", label=target_sec.label),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(sl.start_tick, sl.end_tick),
            tx_title=_t("ai_tools.slots.move_tx", label=target_sec.label),
        )

    if args.action == "swap_or_copy_lyric":
        if not args.target_slot_id:
            raise ValueError(_t("ai_tools.slots.swap_missing_target"))
        tgt = next((s for s in trk.slots if s.id == args.target_slot_id), None)
        if tgt is None:
            raise ValueError(_t("ai_tools.slots.target_slot_not_found", slot_id=args.target_slot_id))
        if args.swap:
            sl.lyric_text, tgt.lyric_text = tgt.lyric_text, sl.lyric_text
            sl.reading_overrides, tgt.reading_overrides = tgt.reading_overrides, sl.reading_overrides
            sl.slur_spans, tgt.slur_spans = tgt.slur_spans, sl.slur_spans
        else:
            tgt.lyric_text = sl.lyric_text
            tgt.reading_overrides = dict(sl.reading_overrides)
            tgt.slur_spans = dict(sl.slur_spans)
        _realign_track_slots(proj, trk)
        return ToolOutcome(
            data={"action": "swap_or_copy_lyric", "swap": args.swap, "slot_id": sl.id, "target_slot_id": tgt.id},
            summary=_t(
                "ai_tools.slots.swap_summary" if args.swap else "ai_tools.slots.copy_summary",
                src=sl.id,
                dst=tgt.id,
            ),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(min(sl.start_tick, tgt.start_tick), max(sl.end_tick, tgt.end_tick)),
            tx_title=_t("ai_tools.slots.swap_tx" if args.swap else "ai_tools.slots.copy_tx"),
        )

    # clear_lyric
    sl.lyric_text = ""
    sl.reading_overrides = {}
    sl.slur_spans = {}
    _realign_track_slots(proj, trk)
    return ToolOutcome(
        data={"action": "clear_lyric", "slot_id": sl.id},
        summary=_t("ai_tools.slots.clear_summary", slot_id=sl.id),
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=(sl.start_tick, sl.end_tick),
        tx_title=_t("ai_tools.slots.clear_tx"),
    )


# ======================================================================
# Domain 5: Lyrics Analysis, Mora Validation, Filling & Notepad
# ======================================================================


class AnalyzeLyricsMoraArgs(BaseModel):
    text: str = Field(max_length=20000, description="ai_tools.field.analyze_text")
    lyric_language: Optional[LyricLanguage] = Field(
        default=None, description="ai_tools.field.lyric_language_opt"
    )
    reading_overrides: dict[str, str] = Field(default_factory=dict)
    kana_mode: Optional[KanaOutputMode] = None
    sokuon_strategy: Optional[SokuonStrategy] = None
    choon_strategy: Optional[ChoonStrategy] = None


async def _tool_analyze_lyrics_mora(
    args: AnalyzeLyricsMoraArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    base_rules = proj.rules.model_copy(deep=True) if proj is not None else VocalRulesConfig()
    updates: dict[str, Any] = {}
    if args.lyric_language is not None:
        updates["lyric_language"] = args.lyric_language
    if args.kana_mode is not None:
        updates["kana_mode"] = args.kana_mode
    if args.sokuon_strategy is not None:
        updates["sokuon_strategy"] = args.sokuon_strategy
    if args.choon_strategy is not None:
        updates["choon_strategy"] = args.choon_strategy
    rules = base_rules.model_copy(update=updates) if updates else base_rules

    res = analyze_lyrics_by_language(
        args.text, rules, reading_overrides=args.reading_overrides or None
    )
    tokens_brief = [
        {
            "id": t.id,
            "surface": t.surface,
            "reading": t.reading,
            "candidates": t.candidates,
            "pos": t.pos,
            "is_particle": t.is_particle,
            "mora_count": len(t.mora_ids),
        }
        for t in res.tokens
    ]
    morae_brief = [
        {
            "id": m.id,
            "token_id": m.token_id,
            "kana": m.kana,
            "display": m.display,
            "kind": m.kind,
        }
        for m in res.morae
        if m.kind != "newline"
    ]
    return ToolOutcome(
        data={
            "lyric_language": rules.lyric_language,
            "total_morae": res.total_morae,
            "tokens": tokens_brief,
            "morae": morae_brief,
        },
        summary=_t(
            "ai_tools.lyrics.analyze_summary",
            lyric_lang=rules.lyric_language,
            morae=res.total_morae,
            tokens=len(res.tokens),
        ),
    )


class FillSlotLyricsArgs(BaseModel):
    slot_id: str = Field(min_length=1, max_length=128)
    lyric_text: str = Field(max_length=4000)
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    lyric_language: Optional[LyricLanguage] = None
    reading_overrides: Optional[dict[str, str]] = None
    slur_spans: Optional[dict[str, int]] = None


async def _tool_fill_slot_lyrics(
    args: FillSlotLyricsArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    sl = next((s for s in trk.slots if s.id == args.slot_id), None)
    if sl is None:
        raise ValueError(_t("ai_tools.slots.not_found", slot_id=args.slot_id))

    sl.lyric_text = args.lyric_text
    if args.lyric_language is not None:
        sl.lyric_language = args.lyric_language
    if args.reading_overrides is not None:
        sl.reading_overrides = dict(args.reading_overrides)
    if args.slur_spans is not None:
        sl.slur_spans = dict(args.slur_spans)

    rep = _realign_track_slots(proj, trk)
    detail = rep.slot_reports.get(sl.id)
    overflow_list = [m.display for m in detail.overflow_morae] if detail else []
    unfilled_ids = list(detail.unfilled_note_ids) if detail else []
    assigned = detail.assigned_count if detail else 0
    note_count = detail.note_count if detail else 0

    note_preview = [
        {"id": n.id, "lyric": n.lyric, "phoneme": n.phoneme, "is_slur": n.is_slur}
        for n in trk.notes
        if n.slot_id == sl.id
    ][:40]

    return ToolOutcome(
        data={
            "track_id": trk.id,
            "slot_id": sl.id,
            "lyric_text": sl.lyric_text,
            "note_count": note_count,
            "assigned_count": assigned,
            "overflow_count": len(overflow_list),
            "overflow_morae": overflow_list,
            "unfilled_count": len(unfilled_ids),
            "unfilled_note_ids": unfilled_ids,
            "exact_match": len(overflow_list) == 0 and len(unfilled_ids) == 0,
            "notes_preview": note_preview,
        },
        summary=_t(
            "ai_tools.lyrics.fill_slot_summary",
            slot_id=sl.id,
            assigned=assigned,
            total=note_count,
            overflow=len(overflow_list),
            unfilled=len(unfilled_ids),
        ),
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=(sl.start_tick, sl.end_tick),
        tx_title=_t("ai_tools.lyrics.fill_slot_tx", slot_id=sl.id),
    )


class SlotFillItem(BaseModel):
    slot_id: str = Field(min_length=1, max_length=128)
    lyric_text: str = Field(max_length=4000)
    lyric_language: Optional[LyricLanguage] = None
    reading_overrides: Optional[dict[str, str]] = None
    slur_spans: Optional[dict[str, int]] = None


class BatchFillLyricsArgs(BaseModel):
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    slot_updates: Optional[list[SlotFillItem]] = Field(default=None, max_length=500)
    slot_lyrics: Optional[dict[str, str]] = Field(
        default=None, description="ai_tools.field.slot_lyrics_map"
    )
    bulk_text: Optional[str] = Field(
        default=None, max_length=100000, description="ai_tools.field.bulk_text"
    )


async def _tool_batch_fill_lyrics(
    args: BatchFillLyricsArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    rules = _effective_track_rules(proj, trk)

    if not trk.slots:
        sections, slots = _auto_detect_structure(trk.notes, preserve_lyrics=False)
        trk.sections = sections
        trk.slots = slots

    touched_slots: list[PhraseSlot] = []
    if args.bulk_text is not None:
        trk.slots = distribute_bulk_lyrics_to_slots(trk.slots, args.bulk_text, rules=rules)
        touched_slots.extend(trk.slots)

    slot_map = {s.id: s for s in trk.slots}
    if args.slot_lyrics:
        for sid, text in args.slot_lyrics.items():
            sl = slot_map.get(sid)
            if sl is None:
                raise ValueError(_t("ai_tools.slots.not_found", slot_id=sid))
            sl.lyric_text = text
            touched_slots.append(sl)

    if args.slot_updates:
        for item in args.slot_updates:
            sl = slot_map.get(item.slot_id)
            if sl is None:
                raise ValueError(_t("ai_tools.slots.not_found", slot_id=item.slot_id))
            sl.lyric_text = item.lyric_text
            if item.lyric_language is not None:
                sl.lyric_language = item.lyric_language
            if item.reading_overrides is not None:
                sl.reading_overrides = dict(item.reading_overrides)
            if item.slur_spans is not None:
                sl.slur_spans = dict(item.slur_spans)
            touched_slots.append(sl)

    if not touched_slots:
        raise ValueError(_t("ai_tools.lyrics.batch_missing"))

    rep = _realign_track_slots(proj, trk)
    slot_summaries = []
    overflow_slots: list[str] = []
    unfilled_slots: list[str] = []
    for sl in trk.slots:
        d = rep.slot_reports.get(sl.id)
        if d is None:
            continue
        ov_cnt = len(d.overflow_morae)
        uf_cnt = len(d.unfilled_note_ids)
        if ov_cnt > 0:
            overflow_slots.append(sl.id)
        if uf_cnt > 0:
            unfilled_slots.append(sl.id)
        slot_summaries.append(
            {
                "slot_id": sl.id,
                "note_count": d.note_count,
                "assigned_count": d.assigned_count,
                "overflow_count": ov_cnt,
                "unfilled_count": uf_cnt,
            }
        )

    r_lo = min(s.start_tick for s in touched_slots)
    r_hi = max(s.end_tick for s in touched_slots)
    return ToolOutcome(
        data={
            "track_id": trk.id,
            "total_notes": rep.total_notes,
            "total_assigned": rep.total_assigned,
            "total_overflow": rep.total_overflow,
            "overflow_slots": overflow_slots,
            "unfilled_slots": unfilled_slots,
            "slot_reports": slot_summaries,
        },
        summary=_t(
            "ai_tools.lyrics.batch_summary",
            name=trk.name,
            assigned=rep.total_assigned,
            total=rep.total_notes,
            overflow=rep.total_overflow,
        ),
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=(r_lo, r_hi),
        tx_title=_t("ai_tools.lyrics.batch_tx"),
    )


class ManageNotepadArgs(BaseModel):
    action: Literal["list", "read", "add", "rename", "update", "delete"]
    page_id: Optional[str] = Field(default=None, max_length=128)
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    content: Optional[str] = Field(default=None, max_length=100000)


async def _tool_manage_notepad(args: ManageNotepadArgs, _ctx: ToolExecutionContext) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None

    if args.action == "list":
        pages = [
            {
                "id": p.id,
                "title": p.title,
                "length": len(p.content or ""),
                "updated_at": p.updated_at,
            }
            for p in proj.notepad_pages
        ]
        return ToolOutcome(
            data={"pages": pages, "count": len(pages)},
            summary=_t("ai_tools.notepad.list_summary", count=len(pages)),
        )

    if args.action == "read":
        if not proj.notepad_pages:
            return ToolOutcome(data={"page": None}, summary=_t("ai_tools.notepad.empty"))
        page = (
            next((p for p in proj.notepad_pages if p.id == args.page_id), None)
            if args.page_id
            else proj.notepad_pages[0]
        )
        if page is None:
            raise ValueError(_t("ai_tools.notepad.not_found", page_id=args.page_id))
        return ToolOutcome(
            data={"page": page.model_dump()},
            summary=_t("ai_tools.notepad.read_summary", title=page.title, length=len(page.content)),
        )

    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    if args.action == "add":
        if len(proj.notepad_pages) >= 64:
            raise ValueError(_t("ai_tools.notepad.limit_reached"))
        new_page = NotepadPage(
            id=f"np_{uuid.uuid4().hex[:8]}",
            title=(args.title or f"{len(proj.notepad_pages) + 1:02d}").strip(),
            content=args.content or "",
            updated_at=now_iso,
        )
        proj.notepad_pages.append(new_page)
        cur_es = proj.editor_state or EditorState()
        proj.editor_state = cur_es.model_copy(update={"active_notepad_page_id": new_page.id})
        return ToolOutcome(
            data={"action": "add", "page": new_page.model_dump()},
            summary=_t("ai_tools.notepad.add_summary", title=new_page.title),
            mutated_project=proj,
            tx_title=_t("ai_tools.notepad.add_tx", title=new_page.title),
        )

    if not args.page_id:
        raise ValueError(_t("ai_tools.notepad.missing_id", action=args.action))
    page = next((p for p in proj.notepad_pages if p.id == args.page_id), None)
    if page is None:
        raise ValueError(_t("ai_tools.notepad.not_found", page_id=args.page_id))

    if args.action == "rename":
        if not args.title:
            raise ValueError(_t("ai_tools.notepad.rename_missing"))
        old_title = page.title
        page.title = args.title.strip()
        page.updated_at = now_iso
        return ToolOutcome(
            data={"action": "rename", "page": page.model_dump()},
            summary=_t("ai_tools.notepad.rename_summary", old=old_title, new=page.title),
            mutated_project=proj,
            tx_title=_t("ai_tools.notepad.rename_tx", title=page.title),
        )

    if args.action == "update":
        if args.content is None:
            raise ValueError(_t("ai_tools.notepad.update_missing"))
        page.content = args.content
        if args.title:
            page.title = args.title.strip()
        page.updated_at = now_iso
        return ToolOutcome(
            data={"action": "update", "page_id": page.id, "title": page.title, "length": len(page.content)},
            summary=_t("ai_tools.notepad.update_summary", title=page.title, length=len(page.content)),
            mutated_project=proj,
            tx_title=_t("ai_tools.notepad.update_tx", title=page.title),
        )

    # delete
    proj.notepad_pages = [p for p in proj.notepad_pages if p.id != args.page_id]
    if proj.editor_state and proj.editor_state.active_notepad_page_id == args.page_id:
        next_id = proj.notepad_pages[0].id if proj.notepad_pages else None
        proj.editor_state = proj.editor_state.model_copy(update={"active_notepad_page_id": next_id})
    return ToolOutcome(
        data={"action": "delete", "deleted_page_id": args.page_id, "remaining": len(proj.notepad_pages)},
        summary=_t("ai_tools.notepad.delete_summary", title=page.title),
        mutated_project=proj,
        tx_title=_t("ai_tools.notepad.delete_tx", title=page.title),
    )


# ======================================================================
# Domain 6: AI Expression Curves, Pitch Control, Gestures, Phonemes & Retake
# ======================================================================


class InspectExpressionCurvesArgs(BaseModel):
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    start_tick: Optional[int] = Field(default=None, ge=0)
    end_tick: Optional[int] = Field(default=None, ge=0)
    channels: Optional[list[CurveChannelKey]] = None
    max_points_preview: int = Field(default=40, ge=5, le=200)

    @field_validator("start_tick", "end_tick", mode="before")
    @classmethod
    def _coerce_optional_ticks(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)


async def _tool_inspect_expression_curves(
    args: InspectExpressionCurvesArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    params = trk.params or TrackParams()
    s_t = 0 if args.start_tick is None else int(args.start_tick)
    e_t = _MAX_TICK if args.end_tick is None else int(args.end_tick)

    p_pts = [p for p in params.pitch_points if s_t <= p.tick <= e_t]
    p_step = max(1, math.ceil(len(p_pts) / args.max_points_preview)) if p_pts else 1
    pitch_preview = [p.model_dump() for p in p_pts[::p_step][: args.max_points_preview]]

    target_chs = list(args.channels) if args.channels else sorted(params.curves.keys())
    curves_summary: dict[str, Any] = {}
    for ch in target_chs:
        pts = [p for p in params.curves.get(ch, []) if s_t <= p.tick <= e_t]
        if not pts:
            continue
        raw = [[p.tick, p.value] for p in pts]
        curves_summary[ch] = _summarize_curve_samples(raw, max_samples=args.max_points_preview)

    note_ids_in_range = {
        n.id for n in trk.notes if (n.start_pos + n.length) > s_t and n.start_pos <= e_t
    }
    phoneme_ov = {
        nid: ov.model_dump()
        for nid, ov in params.phoneme_overrides.items()
        if nid in note_ids_in_range or (args.start_tick is None and args.end_tick is None)
    }
    retakes = [
        r.model_dump()
        for r in params.retake_regions
        if r.end_tick >= s_t and r.start_tick <= e_t
    ]

    return ToolOutcome(
        data={
            "track_id": trk.id,
            "has_active_expression": has_active_expression(params),
            "pitch_mode": params.pitch_mode,
            "pitch_points_total": len(p_pts),
            "pitch_points_preview": pitch_preview,
            "curves": curves_summary,
            "morph_target_speaker": params.morph_target_speaker,
            "phoneme_overrides": phoneme_ov,
            "retake_regions": retakes,
            "active_seed": params.active_seed,
        },
        summary=_t(
            "ai_tools.expr.inspect_summary",
            name=trk.name,
            pitch_pts=len(p_pts),
            channels=len(curves_summary),
        ),
    )


class PredictAiBaselineCurvesArgs(BaseModel):
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    engine: Optional[Literal["diffsinger", "voicevox"]] = None
    bank_id: Optional[str] = Field(default=None, max_length=64)
    speaker: Optional[str] = Field(default=None, max_length=128)
    singer_id: Optional[int] = None
    start_tick: Optional[int] = Field(default=None, ge=0)
    end_tick: Optional[int] = Field(default=None, ge=0)

    @field_validator("start_tick", "end_tick", mode="before")
    @classmethod
    def _coerce_optional_ticks(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)


async def _tool_predict_ai_baseline_curves(
    args: PredictAiBaselineCurvesArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    notes = _select_target_notes(
        trk, start_tick=args.start_tick, end_tick=args.end_tick, fallback_to_all=True
    )
    if not notes:
        raise ValueError(_t("ai_tools.expr.predict_no_notes"))
    if len(notes) > 600:
        notes = notes[:600]

    tempos = proj.tempos or [TempoPoint(position=0, bpm=120.0)]
    eff_bank = args.bank_id or trk.diffsinger_bank_id
    eff_engine = args.engine or ("diffsinger" if eff_bank else "voicevox")
    eff_lang = trk.lyric_language or proj.rules.lyric_language

    if eff_engine == "diffsinger":
        if not eff_bank:
            raise ValueError(_t("ai_tools.expr.predict_need_bank"))
        clean_bank = validate_bank_id(eff_bank)
        raw_res = await anyio.to_thread.run_sync(
            functools.partial(
                diffsinger_engine.predict_expression_curves,
                bank_id=clean_bank,
                notes=notes,
                tempos=tempos,
                speaker=args.speaker or trk.diffsinger_speaker,
                language=eff_lang,
                ticks_per_beat=proj.ticks_per_beat,
                params=trk.params,
            )
        )
    else:
        raw_res = await anyio.to_thread.run_sync(
            functools.partial(
                embedded_singer.predict_expression_curves,
                notes=notes,
                tempos=tempos,
                singer_id=args.singer_id if args.singer_id is not None else trk.singer_id,
                ticks_per_beat=proj.ticks_per_beat,
                params=trk.params,
            )
        )

    variance_summary = {
        k: _summarize_curve_samples(v, max_samples=24)
        for k, v in (raw_res.get("base_variance") or {}).items()
    }
    return ToolOutcome(
        data={
            "engine": eff_engine,
            "start_tick": raw_res.get("start_tick"),
            "end_tick": raw_res.get("end_tick"),
            "base_pitch_cents": _summarize_curve_samples(raw_res.get("base_pitch_cents") or [], max_samples=32),
            "final_pitch_cents": _summarize_curve_samples(raw_res.get("final_pitch_cents") or [], max_samples=32),
            "base_variance": variance_summary,
            "capabilities": raw_res.get("capabilities"),
        },
        summary=_t(
            "ai_tools.expr.predict_summary",
            name=trk.name,
            engine=eff_engine,
            count=len(notes),
        ),
    )


class PitchControlPointInput(BaseModel):
    id: Optional[str] = Field(default=None, min_length=1, max_length=128)
    tick: int = Field(ge=0, le=_MAX_TICK)
    value: float = Field(ge=-1200.0, le=11500.0)
    interp: Literal["pchip", "linear", "ease"] = "pchip"

    @model_validator(mode="before")
    @classmethod
    def _compat_point_input(cls, data: Any) -> Any:
        if isinstance(data, str):
            s = data.strip()
            if len(s) <= 2048 and ((s.startswith("{") and s.endswith("}")) or (s.startswith("[") and s.endswith("]"))):
                try:
                    data = json.loads(s)
                except Exception:
                    return data
        if isinstance(data, (list, tuple)) and len(data) >= 2:
            mapped: dict[str, Any] = {"tick": data[0], "value": data[1]}
            if len(data) >= 3 and data[2] is not None and str(data[2]).strip():
                mapped["interp"] = data[2]
            if len(data) >= 4 and data[3] is not None and str(data[3]).strip():
                mapped["id"] = data[3]
            return mapped
        if isinstance(data, dict):
            d = dict(data)
            if d.get("tick") is None:
                for alt in ("t", "pos", "position", "start_tick"):
                    if alt in d and d[alt] is not None:
                        d["tick"] = d[alt]
                        break
            if d.get("value") is None:
                for alt in ("v", "val", "cents", "pitch", "offset"):
                    if alt in d and d[alt] is not None:
                        d["value"] = d[alt]
                        break
            if d.get("interp") is None:
                for alt in ("interpolation", "mode"):
                    if alt in d and d[alt] is not None:
                        d["interp"] = d[alt]
                        break
            return d
        return data

    @field_validator("id", mode="before")
    @classmethod
    def _norm_id(cls, v: Any) -> Any:
        return _normalize_optional_id(v)

    @field_validator("tick", mode="before")
    @classmethod
    def _coerce_tick(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=False)

    @field_validator("value", mode="before")
    @classmethod
    def _validate_value_finite(cls, v: Any) -> Any:
        return _coerce_finite_float(v, allow_none=False)

    @field_validator("interp", mode="before")
    @classmethod
    def _norm_interp(cls, v: Any) -> Any:
        return _normalize_pitch_interp(v)


class SetPitchControlPointsArgs(BaseModel):
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    pitch_mode: Optional[Literal["offset", "absolute"]] = None
    upsert_points: Optional[list[PitchControlPointInput]] = Field(default=None, max_length=1000)
    delete_ids: Optional[list[str]] = Field(default=None, max_length=1000)
    replace_range_start: Optional[int] = Field(default=None, ge=0)
    replace_range_end: Optional[int] = Field(default=None, ge=0)
    clear_all: bool = False

    @model_validator(mode="before")
    @classmethod
    def _compat_pitch_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        if d.get("upsert_points") is None and "points" in d:
            d["upsert_points"] = d.pop("points")
        if d.get("pitch_mode") is None and "mode" in d:
            d["pitch_mode"] = d.pop("mode")

        rr = d.get("replace_range")
        if isinstance(rr, (list, tuple)) and len(rr) == 2:
            if d.get("replace_range_start") is None:
                d["replace_range_start"] = rr[0]
            if d.get("replace_range_end") is None:
                d["replace_range_end"] = rr[1]
            d.pop("replace_range", None)
        elif isinstance(rr, dict):
            if d.get("replace_range_start") is None:
                d["replace_range_start"] = rr.get("start", rr.get("start_tick"))
            if d.get("replace_range_end") is None:
                d["replace_range_end"] = rr.get("end", rr.get("end_tick"))
            d.pop("replace_range", None)

        if d.get("replace_range_start") is None and "range_start" in d:
            d["replace_range_start"] = d.pop("range_start")
        if d.get("replace_range_end") is None and "range_end" in d:
            d["replace_range_end"] = d.pop("range_end")

        if rr is not False:
            if d.get("replace_range_start") is None and "start_tick" in d:
                d["replace_range_start"] = d.pop("start_tick")
            if d.get("replace_range_end") is None and "end_tick" in d:
                d["replace_range_end"] = d.pop("end_tick")

        if isinstance(d.get("replace_range"), bool):
            d.pop("replace_range", None)

        raw_pts = d.get("upsert_points")
        if isinstance(raw_pts, str):
            s = raw_pts.strip()
            if len(s) <= 262_144 and ((s.startswith("[") and s.endswith("]")) or (s.startswith("{") and s.endswith("}"))):
                try:
                    raw_pts = json.loads(s)
                except Exception:
                    raw_pts = d.get("upsert_points")
        if isinstance(raw_pts, dict):
            raw_pts = [raw_pts]
        if raw_pts is not d.get("upsert_points"):
            d["upsert_points"] = raw_pts
        return d

    @field_validator("replace_range_start", "replace_range_end", mode="before")
    @classmethod
    def _coerce_range_ticks(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)


async def _tool_set_pitch_control_points(
    args: SetPitchControlPointsArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    params = trk.params.model_copy(deep=True) if trk.params is not None else TrackParams()

    if args.pitch_mode is not None:
        params.pitch_mode = args.pitch_mode

    if args.clear_all:
        params.pitch_points = []
    elif args.delete_ids:
        del_set = set(args.delete_ids)
        params.pitch_points = [p for p in params.pitch_points if p.id not in del_set]

    if args.replace_range_start is not None and args.replace_range_end is not None:
        lo_r = min(args.replace_range_start, args.replace_range_end)
        hi_r = max(args.replace_range_start, args.replace_range_end)
        params.pitch_points = [p for p in params.pitch_points if not (lo_r <= p.tick <= hi_r)]

    upserted: list[PitchControlPoint] = []
    if args.upsert_points:
        lo_v = 2400.0 if params.pitch_mode == "absolute" else -1200.0
        hi_v = 10800.0 if params.pitch_mode == "absolute" else 1200.0
        by_id = {p.id: p for p in params.pitch_points}
        by_tick = {p.tick: p for p in params.pitch_points}
        for item in args.upsert_points:
            clamped_v = max(lo_v, min(hi_v, float(item.value)))
            pt = PitchControlPoint(
                id=item.id or f"pp_{uuid.uuid4().hex[:10]}",
                tick=int(item.tick),
                value=round(clamped_v, 3),
                interp=item.interp,
            )
            if pt.id in by_id:
                old = by_id[pt.id]
                by_tick.pop(old.tick, None)
            by_id[pt.id] = pt
            by_tick[pt.tick] = pt
            upserted.append(pt)
        merged = sorted(by_tick.values(), key=lambda p: p.tick)
        if len(merged) > MAX_PITCH_CONTROL_POINTS:
            merged = merged[:MAX_PITCH_CONTROL_POINTS]
        params.pitch_points = merged

    trk.params = params
    aff_range: Optional[tuple[int, int]] = None
    if upserted:
        aff_range = (min(p.tick for p in upserted), max(p.tick for p in upserted))
    elif args.replace_range_start is not None and args.replace_range_end is not None:
        aff_range = (
            min(args.replace_range_start, args.replace_range_end),
            max(args.replace_range_start, args.replace_range_end),
        )

    return ToolOutcome(
        data={
            "track_id": trk.id,
            "pitch_mode": params.pitch_mode,
            "upserted_count": len(upserted),
            "total_pitch_points": len(params.pitch_points),
        },
        summary=_t(
            "ai_tools.expr.pitch_summary",
            name=trk.name,
            upserted=len(upserted),
            total=len(params.pitch_points),
        ),
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=aff_range,
        tx_title=_t("ai_tools.expr.pitch_tx"),
    )


class ApplyVocalGestureArgs(BaseModel):
    gesture: Literal[
        "scoop",
        "fall",
        "portamento",
        "vibrato_ramp",
        "breathy_release",
        "tension_push",
        "falsetto_flip",
        "sob_break",
        "growl_accent",
        "straight_contrast",
        "phrase_arch",
    ]
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    note_ids: Optional[list[str]] = Field(default=None, max_length=500)
    slot_id: Optional[str] = None
    start_tick: Optional[int] = Field(default=None, ge=0)
    end_tick: Optional[int] = Field(default=None, ge=0)
    # Optional macro tuning parameters
    cents: Optional[float] = Field(default=None, ge=-900.0, le=900.0)
    duration_ratio: Optional[float] = Field(default=None, ge=0.05, le=0.75)
    transition_ticks: Optional[int] = Field(default=None, ge=20, le=600)
    depth_cents: Optional[float] = Field(default=None, ge=0.0, le=300.0)
    rate_hz: Optional[float] = Field(default=None, ge=2.0, le=12.0)
    delay_ratio: Optional[float] = Field(default=None, ge=0.0, le=0.7)
    breathiness_peak: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    dynamics_drop_db: Optional[float] = Field(default=None, ge=-24.0, le=12.0)
    tension_peak: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    expr_peak: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    dynamics_boost_db: Optional[float] = Field(default=None, ge=-24.0, le=12.0)
    tension_drop: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    flip_ratio: Optional[float] = Field(default=None, ge=0.0, le=0.7)
    pitch_drift_cents: Optional[float] = Field(default=None, ge=-200.0, le=200.0)
    position_ratio: Optional[float] = Field(default=None, ge=0.05, le=0.75)
    dip_cents: Optional[float] = Field(default=None, ge=-600.0, le=600.0)
    dynamics_dip_db: Optional[float] = Field(default=None, ge=-24.0, le=0.0)
    breathiness_pulse: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    break_ticks: Optional[int] = Field(default=None, ge=25, le=240)
    growl_peak: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    expr_level: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    pitch_flatten_strength: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    peak_ratio: Optional[float] = Field(default=None, ge=0.15, le=0.85)
    dynamics_peak_db: Optional[float] = Field(default=None, ge=-24.0, le=12.0)
    dynamics_edge_db: Optional[float] = Field(default=None, ge=-24.0, le=12.0)
    per_note: bool = False

    @field_validator("start_tick", "end_tick", "transition_ticks", "break_ticks", mode="before")
    @classmethod
    def _coerce_optional_ints(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)


async def _tool_apply_vocal_gesture(
    args: ApplyVocalGestureArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    notes = _select_target_notes(
        trk,
        note_ids=args.note_ids,
        slot_id=args.slot_id,
        start_tick=args.start_tick,
        end_tick=args.end_tick,
        fallback_to_selection=True,
        fallback_to_all=False,
    )
    if not notes:
        raise ValueError(_t("ai_tools.err.no_target_notes"))

    g = args.gesture
    if g == "scoop":
        kw: dict[str, Any] = {}
        if args.cents is not None:
            kw["cents"] = args.cents
        if args.duration_ratio is not None:
            kw["duration_ratio"] = args.duration_ratio
        new_params, info = curve_macros.scoop(trk.params, notes, **kw)
        label = _t("ai_tools.gesture.scoop")
    elif g == "fall":
        kw = {}
        if args.cents is not None:
            kw["cents"] = args.cents
        if args.duration_ratio is not None:
            kw["duration_ratio"] = args.duration_ratio
        new_params, info = curve_macros.fall(trk.params, notes, **kw)
        label = _t("ai_tools.gesture.fall")
    elif g == "portamento":
        kw = {}
        if args.transition_ticks is not None:
            kw["transition_ticks"] = args.transition_ticks
        new_params, info = curve_macros.portamento(trk.params, notes, **kw)
        label = _t("ai_tools.gesture.portamento")
    elif g == "vibrato_ramp":
        kw = {}
        if args.depth_cents is not None:
            kw["depth_cents"] = args.depth_cents
        if args.rate_hz is not None:
            kw["rate_hz"] = args.rate_hz
        if args.delay_ratio is not None:
            kw["delay_ratio"] = args.delay_ratio
        new_params, info = curve_macros.vibrato_ramp(trk.params, notes, **kw)
        label = _t("ai_tools.gesture.vibrato_ramp")
    elif g == "breathy_release":
        kw = {}
        if args.breathiness_peak is not None:
            kw["breathiness_peak"] = args.breathiness_peak
        if args.dynamics_drop_db is not None:
            kw["dynamics_drop_db"] = args.dynamics_drop_db
        new_params, info = curve_macros.breathy_release(trk.params, notes, **kw)
        label = _t("ai_tools.gesture.breathy_release")
    elif g == "tension_push":
        kw = {"per_note": args.per_note}
        if args.tension_peak is not None:
            kw["tension_peak"] = args.tension_peak
        if args.expr_peak is not None:
            kw["expr_peak"] = args.expr_peak
        if args.dynamics_boost_db is not None:
            kw["dynamics_boost_db"] = args.dynamics_boost_db
        new_params, info = curve_macros.tension_push(trk.params, notes, **kw)
        label = _t("ai_tools.gesture.tension_push")
    elif g == "falsetto_flip":
        kw = {}
        if args.breathiness_peak is not None:
            kw["breathiness_peak"] = args.breathiness_peak
        if args.tension_drop is not None:
            kw["tension_drop"] = args.tension_drop
        if args.dynamics_drop_db is not None:
            kw["dynamics_drop_db"] = args.dynamics_drop_db
        if args.flip_ratio is not None:
            kw["flip_ratio"] = args.flip_ratio
        if args.pitch_drift_cents is not None:
            kw["pitch_drift_cents"] = args.pitch_drift_cents
        new_params, info = curve_macros.falsetto_flip(trk.params, notes, **kw)
        label = _t("ai_tools.gesture.falsetto_flip")
    elif g == "sob_break":
        kw = {}
        if args.position_ratio is not None:
            kw["position_ratio"] = args.position_ratio
        if args.dip_cents is not None:
            kw["dip_cents"] = args.dip_cents
        if args.dynamics_dip_db is not None:
            kw["dynamics_dip_db"] = args.dynamics_dip_db
        if args.breathiness_pulse is not None:
            kw["breathiness_pulse"] = args.breathiness_pulse
        if args.break_ticks is not None:
            kw["break_ticks"] = args.break_ticks
        new_params, info = curve_macros.sob_break(trk.params, notes, **kw)
        label = _t("ai_tools.gesture.sob_break")
    elif g == "growl_accent":
        kw = {}
        if args.growl_peak is not None:
            kw["growl_peak"] = args.growl_peak
        if args.tension_peak is not None:
            kw["tension_peak"] = args.tension_peak
        if args.dynamics_boost_db is not None:
            kw["dynamics_boost_db"] = args.dynamics_boost_db
        new_params, info = curve_macros.growl_accent(trk.params, notes, **kw)
        label = _t("ai_tools.gesture.growl_accent")
    elif g == "straight_contrast":
        kw = {}
        if args.expr_level is not None:
            kw["expr_level"] = args.expr_level
        if args.pitch_flatten_strength is not None:
            kw["pitch_flatten_strength"] = args.pitch_flatten_strength
        new_params, info = curve_macros.straight_contrast(trk.params, notes, **kw)
        label = _t("ai_tools.gesture.straight_contrast")
    else:
        kw = {}
        if args.peak_ratio is not None:
            kw["peak_ratio"] = args.peak_ratio
        if args.dynamics_peak_db is not None:
            kw["dynamics_peak_db"] = args.dynamics_peak_db
        if args.dynamics_edge_db is not None:
            kw["dynamics_edge_db"] = args.dynamics_edge_db
        if args.tension_peak is not None:
            kw["tension_peak"] = args.tension_peak
        if args.expr_peak is not None:
            kw["expr_peak"] = args.expr_peak
        new_params, info = curve_macros.phrase_arch(trk.params, notes, **kw)
        label = _t("ai_tools.gesture.phrase_arch")

    trk.params = new_params
    r = info.get("range_ticks")
    aff_range = (int(r[0]), int(r[1])) if isinstance(r, list) and len(r) == 2 else _notes_range_ticks(notes)
    return ToolOutcome(
        data={"track_id": trk.id, **info},
        summary=_t("ai_tools.gesture.summary", name=trk.name, count=len(notes), label=label),
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=aff_range,
        tx_title=_t("ai_tools.gesture.tx", label=label),
    )


class CurveKeyframeInput(BaseModel):
    tick: int = Field(ge=0, le=_MAX_TICK)
    value: float

    @model_validator(mode="before")
    @classmethod
    def _compat_pair(cls, data: Any) -> Any:
        if isinstance(data, str):
            s = data.strip()
            if len(s) <= 2048 and ((s.startswith("{") and s.endswith("}")) or (s.startswith("[") and s.endswith("]"))):
                try:
                    data = json.loads(s)
                except Exception:
                    return data
        if isinstance(data, (list, tuple)) and len(data) >= 2:
            return {"tick": data[0], "value": data[1]}
        if isinstance(data, dict):
            d = dict(data)
            if d.get("tick") is None:
                for alt in ("t", "pos", "position", "start_tick"):
                    if alt in d and d[alt] is not None:
                        d["tick"] = d[alt]
                        break
            if d.get("value") is None:
                for alt in ("v", "val"):
                    if alt in d and d[alt] is not None:
                        d["value"] = d[alt]
                        break
            return d
        return data

    @field_validator("tick", mode="before")
    @classmethod
    def _coerce_tick(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=False)

    @field_validator("value", mode="before")
    @classmethod
    def _validate_value_finite(cls, v: Any) -> Any:
        return _coerce_finite_float(v, allow_none=False)


class EditExpressionCurveArgs(BaseModel):
    action: Literal["draw", "smooth", "erase", "set_morph_speaker"]
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    channel: Optional[str] = Field(
        default=None,
        description="ai_tools.field.curve_channel",
    )
    keyframes: Optional[list[CurveKeyframeInput]] = Field(default=None, max_length=1000)
    interpolation: Literal["linear", "smooth", "step"] = "smooth"
    step_ticks: int = Field(default=20, ge=5, le=240)
    start_tick: Optional[int] = Field(default=None, ge=0)
    end_tick: Optional[int] = Field(default=None, ge=0)
    strength: float = Field(default=0.5, ge=0.05, le=1.0)
    window_ticks: int = Field(default=60, ge=10, le=960)
    smooth_method: Literal["gaussian", "moving_average"] = "gaussian"
    morph_target_speaker: Optional[str] = Field(default=None, max_length=128)

    @model_validator(mode="before")
    @classmethod
    def _compat_keyframes(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        raw_kf = d.get("keyframes")
        if isinstance(raw_kf, str):
            s = raw_kf.strip()
            if len(s) <= 262_144 and ((s.startswith("[") and s.endswith("]")) or (s.startswith("{") and s.endswith("}"))):
                try:
                    raw_kf = json.loads(s)
                except Exception:
                    raw_kf = d.get("keyframes")
        if isinstance(raw_kf, dict):
            raw_kf = [raw_kf]
        if raw_kf is not d.get("keyframes"):
            d["keyframes"] = raw_kf
        return d

    @field_validator("start_tick", "end_tick", mode="before")
    @classmethod
    def _coerce_optional_ticks(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)

    @field_validator("step_ticks", "window_ticks", mode="before")
    @classmethod
    def _coerce_step_ints(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=False)


async def _tool_edit_expression_curve(
    args: EditExpressionCurveArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)

    if args.action == "set_morph_speaker":
        params = trk.params.model_copy(deep=True) if trk.params is not None else TrackParams()
        params.morph_target_speaker = (
            args.morph_target_speaker.strip() if args.morph_target_speaker else None
        )
        trk.params = params
        return ToolOutcome(
            data={"action": "set_morph_speaker", "track_id": trk.id, "morph_target_speaker": params.morph_target_speaker},
            summary=_t(
                "ai_tools.expr.morph_summary",
                name=trk.name,
                speaker=params.morph_target_speaker or _t("ai_tools.expr.none_speaker"),
            ),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            tx_title=_t("ai_tools.expr.morph_tx"),
        )

    if not args.channel:
        raise ValueError(_t("ai_tools.expr.channel_required", action=args.action))

    if args.action == "draw":
        if not args.keyframes:
            raise ValueError(_t("ai_tools.expr.draw_keyframes_required"))
        kf_pairs = [(k.tick, k.value) for k in args.keyframes]
        new_params, info = curve_macros.draw_curve_keyframes(
            trk.params,
            args.channel,
            kf_pairs,
            interpolation=args.interpolation,
            step_ticks=args.step_ticks,
        )
        trk.params = new_params
        r = info["range_ticks"]
        return ToolOutcome(
            data={"action": "draw", "track_id": trk.id, **info},
            summary=_t("ai_tools.expr.draw_summary", name=trk.name, channel=args.channel, count=len(kf_pairs)),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(int(r[0]), int(r[1])),
            tx_title=_t("ai_tools.expr.draw_tx", channel=args.channel),
        )

    if args.start_tick is None or args.end_tick is None:
        raise ValueError(_t("ai_tools.expr.range_required", action=args.action))

    if args.action == "smooth":
        new_params, info = curve_macros.smooth_curve_range(
            trk.params,
            args.channel,
            args.start_tick,
            args.end_tick,
            strength=args.strength,
            window_ticks=args.window_ticks,
            step_ticks=args.step_ticks,
            method=args.smooth_method,
        )
        trk.params = new_params
        return ToolOutcome(
            data={"action": "smooth", "track_id": trk.id, **info},
            summary=_t(
                "ai_tools.expr.smooth_summary",
                name=trk.name,
                channel=args.channel,
                start=args.start_tick,
                end=args.end_tick,
            ),
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(args.start_tick, args.end_tick),
            tx_title=_t("ai_tools.expr.smooth_tx", channel=args.channel),
        )

    # erase
    new_params, info = curve_macros.erase_curve_range(
        trk.params, args.channel, args.start_tick, args.end_tick
    )
    trk.params = new_params
    return ToolOutcome(
        data={"action": "erase", "track_id": trk.id, **info},
        summary=_t(
            "ai_tools.expr.erase_summary",
            name=trk.name,
            channel=args.channel,
            start=args.start_tick,
            end=args.end_tick,
        ),
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=(args.start_tick, args.end_tick),
        tx_title=_t("ai_tools.expr.erase_tx", channel=args.channel),
    )


class SetPhonemeTimingArgs(BaseModel):
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    overrides: Optional[list[PhonemeTimingOverride]] = Field(default=None, max_length=500)
    remove_note_ids: Optional[list[str]] = Field(default=None, max_length=500)


async def _tool_set_phoneme_timing(
    args: SetPhonemeTimingArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    params = trk.params.model_copy(deep=True) if trk.params is not None else TrackParams()

    note_by_id = {n.id: n for n in trk.notes}
    affected_notes: list[NoteItem] = []
    removed_count = 0
    if args.remove_note_ids:
        for nid in args.remove_note_ids:
            if nid in params.phoneme_overrides:
                params.phoneme_overrides.pop(nid, None)
                removed_count += 1
                if nid in note_by_id:
                    affected_notes.append(note_by_id[nid])

    upserted_count = 0
    if args.overrides:
        for ov in args.overrides:
            if ov.note_id not in note_by_id:
                raise ValueError(_t("ai_tools.phoneme.note_not_found", note_id=ov.note_id))
            if len(params.phoneme_overrides) >= MAX_PHONEME_OVERRIDES and ov.note_id not in params.phoneme_overrides:
                raise ValueError(_t("ai_tools.phoneme.limit_reached", limit=MAX_PHONEME_OVERRIDES))
            params.phoneme_overrides[ov.note_id] = ov
            upserted_count += 1
            affected_notes.append(note_by_id[ov.note_id])

    if upserted_count == 0 and removed_count == 0:
        raise ValueError(_t("ai_tools.phoneme.missing_input"))

    trk.params = params
    return ToolOutcome(
        data={
            "track_id": trk.id,
            "upserted_count": upserted_count,
            "removed_count": removed_count,
            "total_overrides": len(params.phoneme_overrides),
        },
        summary=_t(
            "ai_tools.phoneme.summary",
            name=trk.name,
            upserted=upserted_count,
            removed=removed_count,
        ),
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=_notes_range_ticks(affected_notes),
        tx_title=_t("ai_tools.phoneme.tx"),
    )


class RunAiRetakeArgs(BaseModel):
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    start_tick: int = Field(ge=0, le=_MAX_TICK)
    end_tick: int = Field(ge=0, le=_MAX_TICK)
    target: Literal["pitch", "variance", "both"] = "pitch"
    seed: int = Field(default=1, ge=1, le=2147483647)
    bank_id: Optional[str] = Field(default=None, max_length=64)
    speaker: Optional[str] = Field(default=None, max_length=128)

    @field_validator("start_tick", "end_tick", "seed", mode="before")
    @classmethod
    def _coerce_ints(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=False)


async def _tool_run_ai_retake(args: RunAiRetakeArgs, _ctx: ToolExecutionContext) -> ToolOutcome:
    if args.end_tick <= args.start_tick:
        raise ValueError(_t("ai_tools.retake.invalid_range"))
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    eff_bank = args.bank_id or trk.diffsinger_bank_id
    if not eff_bank:
        raise ValueError(_t("ai_tools.retake.need_bank"))
    clean_bank = validate_bank_id(eff_bank)
    notes = _select_target_notes(trk, fallback_to_all=True)
    if not notes:
        raise ValueError(_t("ai_tools.retake.no_notes"))
    if len(notes) > 600:
        notes = _select_target_notes(
            trk, start_tick=max(0, args.start_tick - 960), end_tick=args.end_tick + 960
        )[:600] or notes[:600]

    params = trk.params.model_copy(deep=True) if trk.params is not None else TrackParams()
    hit_idx = next(
        (
            i
            for i, reg in enumerate(params.retake_regions)
            if reg.start_tick == args.start_tick
            and reg.end_tick == args.end_tick
            and reg.target == args.target
        ),
        -1,
    )
    if hit_idx >= 0:
        prev = params.retake_regions[hit_idx]
        applied_region = AiRetakeRegion(
            id=prev.id,
            start_tick=args.start_tick,
            end_tick=args.end_tick,
            target=args.target,
            seed=args.seed,
            take_index=min(32, int(prev.take_index) + 1),
        )
        params.retake_regions[hit_idx] = applied_region
    else:
        applied_region = AiRetakeRegion(
            id=f"rtk_{uuid.uuid4().hex[:10]}",
            start_tick=args.start_tick,
            end_tick=args.end_tick,
            target=args.target,
            seed=args.seed,
            take_index=0,
        )
        if len(params.retake_regions) >= MAX_RETAKE_REGIONS:
            params.retake_regions = params.retake_regions[-(MAX_RETAKE_REGIONS - 1) :]
        params.retake_regions.append(applied_region)

    tempos = proj.tempos or [TempoPoint(position=0, bpm=120.0)]
    eff_lang = trk.lyric_language or proj.rules.lyric_language
    raw_res = await anyio.to_thread.run_sync(
        functools.partial(
            diffsinger_engine.predict_expression_curves,
            bank_id=clean_bank,
            notes=notes,
            tempos=tempos,
            speaker=args.speaker or trk.diffsinger_speaker,
            language=eff_lang,
            ticks_per_beat=proj.ticks_per_beat,
            params=params,
        )
    )
    trk.params = params
    return ToolOutcome(
        data={
            "track_id": trk.id,
            "applied_region": applied_region.model_dump(),
            "final_pitch_cents": _summarize_curve_samples(raw_res.get("final_pitch_cents") or [], max_samples=24),
        },
        summary=_t(
            "ai_tools.retake.summary",
            name=trk.name,
            start=args.start_tick,
            end=args.end_tick,
            target=args.target,
            seed=args.seed,
        ),
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=(args.start_tick, args.end_tick),
        tx_title=_t("ai_tools.retake.tx"),
    )


# ======================================================================
# Domain 7: Transport Audition & View Collaboration
# ======================================================================


class ControlTransportArgs(BaseModel):
    action: Literal[
        "play",
        "pause",
        "toggle_play",
        "play_range",
        "set_loop",
        "set_range",
        "set_metronome",
        "set_backing_mix",
    ]
    start_tick: Optional[int] = Field(default=None, ge=0)
    end_tick: Optional[int] = Field(default=None, ge=0)
    enabled: Optional[bool] = None
    backing_muted: Optional[bool] = None
    backing_offset_ms: Optional[float] = Field(default=None, ge=-600000.0, le=600000.0)

    @field_validator("start_tick", "end_tick", mode="before")
    @classmethod
    def _coerce_optional_ticks(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)


async def _tool_control_transport(
    args: ControlTransportArgs, ctx: ToolExecutionContext
) -> ToolOutcome:
    if args.action in ("play", "pause", "toggle_play"):
        cmd = "toggle_play"
        payload: dict[str, Any] = {"mode": args.action}
        if args.start_tick is not None:
            payload["playhead_tick"] = args.start_tick
    elif args.action == "play_range":
        if args.start_tick is None or args.end_tick is None or args.end_tick <= args.start_tick:
            raise ValueError(_t("ai_tools.transport.invalid_range"))
        cmd = "play_range"
        payload = {"start_tick": args.start_tick, "end_tick": args.end_tick}
    else:
        cmd = "set_transport"
        payload = {"sub_action": args.action}
        if args.enabled is not None:
            payload["enabled"] = args.enabled
        if args.start_tick is not None:
            payload["start_tick"] = args.start_tick
        if args.end_tick is not None:
            payload["end_tick"] = args.end_tick
        if args.backing_muted is not None:
            payload["backing_muted"] = args.backing_muted
        if args.backing_offset_ms is not None:
            payload["backing_offset_ms"] = args.backing_offset_ms

    res = live_workspace.broadcast_ui_command(
        cmd, payload, session_id=ctx.session_id, turn_id=ctx.turn_id
    )
    return ToolOutcome(
        data={"action": args.action, **res},
        summary=_t("ai_tools.transport.summary", action=args.action),
    )


class ControlViewArgs(BaseModel):
    action: Literal["focus_range", "toggle_panels", "set_curve_lanes"]
    track_id: Optional[str] = None
    start_tick: Optional[int] = Field(default=None, ge=0)
    end_tick: Optional[int] = Field(default=None, ge=0)
    highlight: bool = True
    show_curves: Optional[bool] = None
    show_pitch_overlay: Optional[bool] = None
    show_phonemes: Optional[bool] = None
    show_tracks: Optional[bool] = None
    show_slots: Optional[bool] = None
    active_curve_channel: Optional[CurveChannelKey] = None
    visible_curve_channels: Optional[list[CurveChannelKey]] = None

    @field_validator("start_tick", "end_tick", mode="before")
    @classmethod
    def _coerce_optional_ticks(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)


async def _tool_control_view(args: ControlViewArgs, ctx: ToolExecutionContext) -> ToolOutcome:
    if args.action == "focus_range":
        if args.start_tick is None:
            raise ValueError(_t("ai_tools.view.focus_need_start"))
        end_t = args.end_tick if args.end_tick is not None else args.start_tick + 960
        cmd = "focus_range"
        payload: dict[str, Any] = {
            "track_id": args.track_id,
            "start_tick": args.start_tick,
            "end_tick": max(args.start_tick, end_t),
            "highlight": args.highlight,
        }
    else:
        cmd = "set_view"
        payload = {"sub_action": args.action}
        for key in (
            "show_curves",
            "show_pitch_overlay",
            "show_phonemes",
            "show_tracks",
            "show_slots",
            "active_curve_channel",
            "visible_curve_channels",
        ):
            val = getattr(args, key)
            if val is not None:
                payload[key] = val

    res = live_workspace.broadcast_ui_command(
        cmd, payload, session_id=ctx.session_id, turn_id=ctx.turn_id
    )
    return ToolOutcome(
        data={"action": args.action, **res},
        summary=_t("ai_tools.view.summary", action=args.action),
    )


# ======================================================================
# Domain 8: Voicebanks & Compute Query
# ======================================================================


class ListAvailableVoicebanksArgs(BaseModel):
    include_catalog_summary: bool = Field(
        default=False, description="ai_tools.field.include_catalog_summary"
    )


async def _tool_list_available_voicebanks(
    args: ListAvailableVoicebanksArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    vv_status = await anyio.to_thread.run_sync(
        functools.partial(embedded_singer.get_status, block_if_unloaded=False)
    )
    catalog_state = await anyio.to_thread.run_sync(voicebank_manager.get_catalog_state)
    compute_cfg = get_compute_config()

    installed_banks = []
    for item in catalog_state.get("installed_banks") or []:
        installed_banks.append(
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "languages": item.get("languages"),
                "speakers": item.get("speakers") or [],
                "ready": item.get("ready", True),
            }
        )

    data: dict[str, Any] = {
        "voicevox_builtin": {
            "loaded": vv_status.get("loaded", False),
            "available": vv_status.get("available", False),
            "default_singer_id": vv_status.get("default_singer_id"),
            "singers": vv_status.get("singers") or [],
        },
        "diffsinger_installed": installed_banks,
        "vocoder_ready": catalog_state.get("vocoder_ready", False),
        "compute": {
            **compute_cfg,
            "diffsinger": diffsinger_engine.get_runtime_info(),
            "voicevox": embedded_singer.get_compute_info(),
        },
    }
    if args.include_catalog_summary:
        data["diffsinger_catalog_count"] = len(catalog_state.get("catalog") or [])
    return ToolOutcome(
        data=data,
        summary=_t(
            "ai_tools.voicebanks.summary",
            vv_count=len(data["voicevox_builtin"]["singers"]),
            ds_count=len(installed_banks),
        ),
    )


# ======================================================================
# Domain 9: Clipboard Export & Safe Save Confirmation
# ======================================================================


class ExportLyricsClipboardArgs(BaseModel):
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    slot_id: Optional[str] = None
    start_tick: Optional[int] = Field(default=None, ge=0)
    end_tick: Optional[int] = Field(default=None, ge=0)
    engine: Optional[EngineType] = None
    separator: str = Field(default=" ", max_length=16)

    @field_validator("start_tick", "end_tick", mode="before")
    @classmethod
    def _coerce_optional_ticks(cls, v: Any) -> Any:
        return _coerce_safe_int(v, allow_none=True)


async def _tool_export_lyrics_clipboard(
    args: ExportLyricsClipboardArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    notes = _select_target_notes(
        trk,
        slot_id=args.slot_id,
        start_tick=args.start_tick,
        end_tick=args.end_tick,
        fallback_to_all=True,
    )
    target_engine = args.engine or proj.rules.target_engine
    text = format_clipboard_text(notes, engine=target_engine, separator=args.separator)
    return ToolOutcome(
        data={
            "track_id": trk.id,
            "engine": target_engine.value,
            "note_count": len(notes),
            "text": text,
        },
        summary=_t(
            "ai_tools.export.clipboard_summary",
            engine=target_engine.value,
            count=len(notes),
        ),
    )


class RequestUserSaveArgs(BaseModel):
    save_kind: Literal["in_place", "utatan", "export"] = "utatan"
    reason: Optional[str] = Field(default=None, max_length=300)
    suggested_engine: Optional[EngineType] = None


async def _tool_request_user_save(
    args: RequestUserSaveArgs, ctx: ToolExecutionContext
) -> ToolOutcome:
    """Strictly request manual user confirmation in desktop UI; never writes to disk."""
    proj = live_workspace.get_project_copy()
    assert proj is not None
    reason_text = (args.reason or "").strip() or _t("ai_tools.save.default_reason")
    payload = {
        "save_kind": args.save_kind,
        "reason": reason_text,
        "project_name": proj.name,
        "can_in_place_patch": proj.can_in_place_patch,
        "suggested_engine": args.suggested_engine.value if args.suggested_engine else None,
    }
    res = live_workspace.broadcast_ui_command(
        "request_save_confirmation",
        payload,
        session_id=ctx.session_id,
        turn_id=ctx.turn_id,
    )
    return ToolOutcome(
        data={"requested": True, "disk_written": False, **res},
        summary=_t("ai_tools.save.summary", kind=args.save_kind),
    )


# ======================================================================
# Domain 10: Transaction Step Management
# ======================================================================


class BeginNamedStepArgs(BaseModel):
    title: str = Field(
        min_length=1, max_length=120, description="ai_tools.field.named_step_title"
    )


async def _tool_begin_named_step(
    args: BeginNamedStepArgs, ctx: ToolExecutionContext
) -> ToolOutcome:
    title = args.title.strip()
    prev_tx = None
    active_turn = False
    if ctx.source != "external_mcp" and ctx.session_id and ctx.turn_id:
        prev_tx = live_workspace.mark_step(ctx.session_id, ctx.turn_id, title, source=ctx.source)
        active_turn = live_workspace.get_active_turn_context() is not None
    return ToolOutcome(
        data={
            "step_title": title,
            "active_turn": active_turn,
            "committed_previous_tx_id": prev_tx.id if prev_tx is not None else None,
        },
        summary=_t("ai_tools.tx.begin_step_summary", title=title),
    )


class ListAiTransactionsArgs(BaseModel):
    limit: int = Field(default=20, ge=1, le=100)
    include_reverted: bool = True


async def _tool_list_ai_transactions(
    args: ListAiTransactionsArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    txs = live_workspace.list_transactions(
        limit=args.limit, include_reverted=args.include_reverted, include_snapshots=False
    )
    return ToolOutcome(
        data={"transactions": txs, "count": len(txs)},
        summary=_t("ai_tools.tx.list_summary", count=len(txs)),
    )


class RevertAiTransactionArgs(BaseModel):
    tx_id: str = Field(min_length=1, max_length=128)
    mode: RevertMode = Field(default="checkpoint", description="ai_tools.field.revert_mode")
    redo: bool = Field(default=False, description="ai_tools.field.redo_flag")


async def _tool_revert_ai_transaction(
    args: RevertAiTransactionArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    if args.redo:
        res = live_workspace.redo_transaction(args.tx_id)
        return ToolOutcome(data=res, summary=_t("ai_tools.tx.redo_summary", tx_id=args.tx_id))
    res = live_workspace.revert_transaction(args.tx_id, mode=args.mode)
    return ToolOutcome(
        data=res,
        summary=_t("ai_tools.tx.revert_summary", tx_id=args.tx_id, mode=args.mode),
    )


# ======================================================================
# Tool Registry (31 focused tools across 10 capability domains)
# ======================================================================

_TOOL_SPECS: tuple[ToolSpec, ...] = (
    # 1. Project & Timeline
    ToolSpec(
        name="get_project_summary",
        title="ai_tools.spec.get_project_summary.title",
        description="ai_tools.spec.get_project_summary.description",
        category="project",
        mutates_project=False,
        requires_project=False,
        args_model=GetProjectSummaryArgs,
        handler=_tool_get_project_summary,
    ),
    ToolSpec(
        name="edit_project_timeline",
        title="ai_tools.spec.edit_project_timeline.title",
        description="ai_tools.spec.edit_project_timeline.description",
        category="project",
        mutates_project=True,
        requires_project=True,
        args_model=EditProjectTimelineArgs,
        handler=_tool_edit_project_timeline,
    ),
    # 2. Multi-track Management
    ToolSpec(
        name="list_tracks",
        title="ai_tools.spec.list_tracks.title",
        description="ai_tools.spec.list_tracks.description",
        category="track",
        mutates_project=False,
        requires_project=True,
        args_model=ListTracksArgs,
        handler=_tool_list_tracks,
    ),
    ToolSpec(
        name="manage_track",
        title="ai_tools.spec.manage_track.title",
        description="ai_tools.spec.manage_track.description",
        category="track",
        mutates_project=True,
        requires_project=True,
        args_model=ManageTrackArgs,
        handler=_tool_manage_track,
    ),
    # 3. Note Arrangement & Batch Edit
    ToolSpec(
        name="query_notes",
        title="ai_tools.spec.query_notes.title",
        description="ai_tools.spec.query_notes.description",
        category="note",
        mutates_project=False,
        requires_project=True,
        args_model=QueryNotesArgs,
        handler=_tool_query_notes,
    ),
    ToolSpec(
        name="batch_edit_notes",
        title="ai_tools.spec.batch_edit_notes.title",
        description="ai_tools.spec.batch_edit_notes.description",
        category="note",
        mutates_project=True,
        requires_project=True,
        args_model=BatchEditNotesArgs,
        handler=_tool_batch_edit_notes,
    ),
    ToolSpec(
        name="ornament_notes",
        title="ai_tools.spec.ornament_notes.title",
        description="ai_tools.spec.ornament_notes.description",
        category="note",
        mutates_project=True,
        requires_project=True,
        args_model=OrnamentNotesArgs,
        handler=_tool_ornament_notes,
    ),
    # 4. Musical Sections & Phrase Slots
    ToolSpec(
        name="analyze_musical_context",
        title="ai_tools.spec.analyze_musical_context.title",
        description="ai_tools.spec.analyze_musical_context.description",
        category="structure",
        mutates_project=False,
        requires_project=True,
        args_model=AnalyzeMusicalContextArgs,
        handler=_tool_analyze_musical_context,
    ),
    ToolSpec(
        name="get_structure",
        title="ai_tools.spec.get_structure.title",
        description="ai_tools.spec.get_structure.description",
        category="structure",
        mutates_project=False,
        requires_project=True,
        args_model=GetStructureArgs,
        handler=_tool_get_structure,
    ),
    ToolSpec(
        name="auto_detect_structure",
        title="ai_tools.spec.auto_detect_structure.title",
        description="ai_tools.spec.auto_detect_structure.description",
        category="structure",
        mutates_project=True,
        requires_project=True,
        args_model=AutoDetectStructureArgs,
        handler=_tool_auto_detect_structure,
    ),
    ToolSpec(
        name="manage_sections",
        title="ai_tools.spec.manage_sections.title",
        description="ai_tools.spec.manage_sections.description",
        category="structure",
        mutates_project=True,
        requires_project=True,
        args_model=ManageSectionsArgs,
        handler=_tool_manage_sections,
    ),
    ToolSpec(
        name="manage_slots",
        title="ai_tools.spec.manage_slots.title",
        description="ai_tools.spec.manage_slots.description",
        category="structure",
        mutates_project=True,
        requires_project=True,
        args_model=ManageSlotsArgs,
        handler=_tool_manage_slots,
    ),
    # 5. Lyrics, Mora Validation & Notepad
    ToolSpec(
        name="analyze_lyrics_mora",
        title="ai_tools.spec.analyze_lyrics_mora.title",
        description="ai_tools.spec.analyze_lyrics_mora.description",
        category="lyrics",
        mutates_project=False,
        requires_project=False,
        args_model=AnalyzeLyricsMoraArgs,
        handler=_tool_analyze_lyrics_mora,
    ),
    ToolSpec(
        name="fill_slot_lyrics",
        title="ai_tools.spec.fill_slot_lyrics.title",
        description="ai_tools.spec.fill_slot_lyrics.description",
        category="lyrics",
        mutates_project=True,
        requires_project=True,
        args_model=FillSlotLyricsArgs,
        handler=_tool_fill_slot_lyrics,
    ),
    ToolSpec(
        name="batch_fill_lyrics",
        title="ai_tools.spec.batch_fill_lyrics.title",
        description="ai_tools.spec.batch_fill_lyrics.description",
        category="lyrics",
        mutates_project=True,
        requires_project=True,
        args_model=BatchFillLyricsArgs,
        handler=_tool_batch_fill_lyrics,
    ),
    ToolSpec(
        name="manage_notepad",
        title="ai_tools.spec.manage_notepad.title",
        description="ai_tools.spec.manage_notepad.description",
        category="lyrics",
        mutates_project=False,  # Dynamic check in execute_tool for mutating actions
        requires_project=True,
        args_model=ManageNotepadArgs,
        handler=_tool_manage_notepad,
    ),
    # 6. AI Expression Curves & Tuning
    ToolSpec(
        name="inspect_expression_curves",
        title="ai_tools.spec.inspect_expression_curves.title",
        description="ai_tools.spec.inspect_expression_curves.description",
        category="expression",
        mutates_project=False,
        requires_project=True,
        args_model=InspectExpressionCurvesArgs,
        handler=_tool_inspect_expression_curves,
    ),
    ToolSpec(
        name="predict_ai_baseline_curves",
        title="ai_tools.spec.predict_ai_baseline_curves.title",
        description="ai_tools.spec.predict_ai_baseline_curves.description",
        category="expression",
        mutates_project=False,
        requires_project=True,
        args_model=PredictAiBaselineCurvesArgs,
        handler=_tool_predict_ai_baseline_curves,
    ),
    ToolSpec(
        name="set_pitch_control_points",
        title="ai_tools.spec.set_pitch_control_points.title",
        description="ai_tools.spec.set_pitch_control_points.description",
        category="expression",
        mutates_project=True,
        requires_project=True,
        args_model=SetPitchControlPointsArgs,
        handler=_tool_set_pitch_control_points,
    ),
    ToolSpec(
        name="apply_vocal_gesture",
        title="ai_tools.spec.apply_vocal_gesture.title",
        description="ai_tools.spec.apply_vocal_gesture.description",
        category="expression",
        mutates_project=True,
        requires_project=True,
        args_model=ApplyVocalGestureArgs,
        handler=_tool_apply_vocal_gesture,
    ),
    ToolSpec(
        name="edit_expression_curve",
        title="ai_tools.spec.edit_expression_curve.title",
        description="ai_tools.spec.edit_expression_curve.description",
        category="expression",
        mutates_project=True,
        requires_project=True,
        args_model=EditExpressionCurveArgs,
        handler=_tool_edit_expression_curve,
    ),
    ToolSpec(
        name="set_phoneme_timing",
        title="ai_tools.spec.set_phoneme_timing.title",
        description="ai_tools.spec.set_phoneme_timing.description",
        category="expression",
        mutates_project=True,
        requires_project=True,
        args_model=SetPhonemeTimingArgs,
        handler=_tool_set_phoneme_timing,
    ),
    ToolSpec(
        name="run_ai_retake",
        title="ai_tools.spec.run_ai_retake.title",
        description="ai_tools.spec.run_ai_retake.description",
        category="expression",
        mutates_project=True,
        requires_project=True,
        args_model=RunAiRetakeArgs,
        handler=_tool_run_ai_retake,
    ),
    # 7. Transport & View Collaboration
    ToolSpec(
        name="control_transport",
        title="ai_tools.spec.control_transport.title",
        description="ai_tools.spec.control_transport.description",
        category="transport",
        mutates_project=False,
        requires_project=False,
        args_model=ControlTransportArgs,
        handler=_tool_control_transport,
    ),
    ToolSpec(
        name="control_view",
        title="ai_tools.spec.control_view.title",
        description="ai_tools.spec.control_view.description",
        category="view",
        mutates_project=False,
        requires_project=False,
        args_model=ControlViewArgs,
        handler=_tool_control_view,
    ),
    # 8. Voicebanks & Compute
    ToolSpec(
        name="list_available_voicebanks",
        title="ai_tools.spec.list_available_voicebanks.title",
        description="ai_tools.spec.list_available_voicebanks.description",
        category="voicebank",
        mutates_project=False,
        requires_project=False,
        args_model=ListAvailableVoicebanksArgs,
        handler=_tool_list_available_voicebanks,
    ),
    # 9. Clipboard & Safe Save Confirmation
    ToolSpec(
        name="export_lyrics_clipboard",
        title="ai_tools.spec.export_lyrics_clipboard.title",
        description="ai_tools.spec.export_lyrics_clipboard.description",
        category="export",
        mutates_project=False,
        requires_project=True,
        args_model=ExportLyricsClipboardArgs,
        handler=_tool_export_lyrics_clipboard,
    ),
    ToolSpec(
        name="request_user_save",
        title="ai_tools.spec.request_user_save.title",
        description="ai_tools.spec.request_user_save.description",
        category="export",
        mutates_project=False,
        requires_project=True,
        args_model=RequestUserSaveArgs,
        handler=_tool_request_user_save,
    ),
    # 10. Transaction Step Management
    ToolSpec(
        name="begin_named_step",
        title="ai_tools.spec.begin_named_step.title",
        description="ai_tools.spec.begin_named_step.description",
        category="transaction",
        mutates_project=False,
        requires_project=False,
        args_model=BeginNamedStepArgs,
        handler=_tool_begin_named_step,
    ),
    ToolSpec(
        name="list_ai_transactions",
        title="ai_tools.spec.list_ai_transactions.title",
        description="ai_tools.spec.list_ai_transactions.description",
        category="transaction",
        mutates_project=False,
        requires_project=False,
        args_model=ListAiTransactionsArgs,
        handler=_tool_list_ai_transactions,
    ),
    ToolSpec(
        name="revert_ai_transaction",
        title="ai_tools.spec.revert_ai_transaction.title",
        description="ai_tools.spec.revert_ai_transaction.description",
        category="transaction",
        mutates_project=True,
        requires_project=True,
        args_model=RevertAiTransactionArgs,
        handler=_tool_revert_ai_transaction,
    ),
)

TOOL_REGISTRY: dict[str, ToolSpec] = {spec.name: spec for spec in _TOOL_SPECS}


def get_tool_title(tool_name: str, lang: Optional[str] = None) -> str:
    """Return localized display title for a registered domain tool."""
    spec = TOOL_REGISTRY.get(tool_name)
    if spec is None:
        return tool_name
    if spec.title.startswith("ai_tools."):
        return _t(spec.title, lang=lang)
    return spec.title


def get_tool_description(tool_name: str, lang: Optional[str] = None) -> str:
    """Return localized description for a registered domain tool."""
    spec = TOOL_REGISTRY.get(tool_name)
    if spec is None:
        return ""
    if spec.description.startswith("ai_tools."):
        return _t(spec.description, lang=lang)
    return spec.description


# ======================================================================
# Schema Exporters (OpenAI / Anthropic / Gemini / MCP)
# ======================================================================


def _resolve_json_schema_node(
    node: Any,
    defs: dict[str, Any],
    *,
    gemini_compat: bool = False,
) -> Any:
    if isinstance(node, list):
        return [_resolve_json_schema_node(x, defs, gemini_compat=gemini_compat) for x in node]
    if not isinstance(node, dict):
        return node

    if "$ref" in node:
        ref_path = str(node["$ref"])
        ref_name = ref_path.rsplit("/", 1)[-1]
        target = defs.get(ref_name, {})
        resolved = _resolve_json_schema_node(dict(target), defs, gemini_compat=gemini_compat)
        if "description" in node and isinstance(resolved, dict):
            raw_desc = node["description"]
            resolved.setdefault(
                "description",
                _t(raw_desc) if isinstance(raw_desc, str) and raw_desc.startswith("ai_tools.") else raw_desc,
            )
        return resolved

    out: dict[str, Any] = {}
    if "anyOf" in node and isinstance(node["anyOf"], list):
        non_null = [
            branch
            for branch in node["anyOf"]
            if not (isinstance(branch, dict) and branch.get("type") == "null")
        ]
        if len(non_null) == 1:
            merged = _resolve_json_schema_node(dict(non_null[0]), defs, gemini_compat=gemini_compat)
            if isinstance(merged, dict):
                if "description" in node:
                    raw_desc = node["description"]
                    merged.setdefault(
                        "description",
                        _t(raw_desc) if isinstance(raw_desc, str) and raw_desc.startswith("ai_tools.") else raw_desc,
                    )
                if not gemini_compat and "default" in node and node["default"] is not None:
                    merged.setdefault("default", node["default"])
                return merged

    for k, v in node.items():
        if k in ("$defs", "title"):
            continue
        if gemini_compat and k in (
            "default",
            "additionalProperties",
            "exclusiveMinimum",
            "exclusiveMaximum",
            "minimum",
            "maximum",
            "minLength",
            "maxLength",
            "minItems",
            "maxItems",
        ):
            continue
        if k == "description" and isinstance(v, str) and v.startswith("ai_tools."):
            out[k] = _t(v)
            continue
        out[k] = _resolve_json_schema_node(v, defs, gemini_compat=gemini_compat)

    if gemini_compat and out.get("type") == "object" and "properties" not in out:
        out["properties"] = {}
    return out


def _export_args_json_schema(
    model_cls: type[BaseModel], *, gemini_compat: bool = False
) -> dict[str, Any]:
    raw = model_cls.model_json_schema()
    defs = raw.get("$defs") or {}
    cleaned = _resolve_json_schema_node(raw, defs, gemini_compat=gemini_compat)
    if not isinstance(cleaned, dict):
        cleaned = {"type": "object", "properties": {}}
    cleaned.setdefault("type", "object")
    cleaned.setdefault("properties", {})
    return cleaned


def get_openai_tools_schema() -> list[dict[str, Any]]:
    """Export all domain tools in OpenAI Chat Completions tool-calling format."""
    return [
        {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": get_tool_description(spec.name),
                "parameters": _export_args_json_schema(spec.args_model, gemini_compat=False),
            },
        }
        for spec in _TOOL_SPECS
    ]


def get_anthropic_tools_schema() -> list[dict[str, Any]]:
    """Export all domain tools in Anthropic Messages API tool format."""
    return [
        {
            "name": spec.name,
            "description": get_tool_description(spec.name),
            "input_schema": _export_args_json_schema(spec.args_model, gemini_compat=False),
        }
        for spec in _TOOL_SPECS
    ]


def get_gemini_tools_schema() -> list[dict[str, Any]]:
    """Export all domain tools in Gemini functionDeclarations format."""
    return [
        {
            "name": spec.name,
            "description": get_tool_description(spec.name),
            "parameters": _export_args_json_schema(spec.args_model, gemini_compat=True),
        }
        for spec in _TOOL_SPECS
    ]


def get_mcp_tools_schema() -> list[dict[str, Any]]:
    """Export all domain tools in standard MCP tools/list format."""
    return [
        {
            "name": spec.name,
            "description": get_tool_description(spec.name),
            "inputSchema": _export_args_json_schema(spec.args_model, gemini_compat=False),
        }
        for spec in _TOOL_SPECS
    ]


# ======================================================================
# Unified Async Tool Executor
# ======================================================================


def _is_mutating_invocation(spec: ToolSpec, arguments: dict[str, Any]) -> bool:
    if spec.name == "manage_notepad":
        action = str(arguments.get("action") or "").strip()
        return action in ("add", "rename", "update", "delete")
    return spec.mutates_project


async def execute_tool(
    name: str,
    arguments: Optional[dict[str, Any]] = None,
    ctx: Optional[ToolExecutionContext] = None,
) -> dict[str, Any]:
    """Validate, authorize, execute, and record a domain tool invocation."""
    eff_ctx = ctx or ToolExecutionContext()
    raw_args = arguments if isinstance(arguments, dict) else {}
    spec = TOOL_REGISTRY.get(name)
    if spec is None:
        return {
            "ok": False,
            "tool_name": name,
            "error": _t("ai_tools.exec.unknown_tool", name=name),
        }

    spec_title = get_tool_title(spec.name)
    is_mutating = _is_mutating_invocation(spec, raw_args)
    started_at = time.time()
    step_id = f"step_{uuid.uuid4().hex[:10]}"
    args_preview = _preview_json(raw_args, max_chars=220)

    if is_mutating and (eff_ctx.readonly or live_workspace.is_readonly_mode()):
        err_msg = _t("ai_tools.exec.readonly_blocked")
        record = ToolExecutionRecord(
            id=step_id,
            tool_name=spec.name,
            title=spec_title,
            summary=err_msg,
            category=spec.category,
            status="denied",
            args_preview=args_preview,
            started_at=started_at,
            finished_at=time.time(),
            error=err_msg,
        )
        live_workspace.emit_activity(
            AiEvent(
                type="tool_call_finished",
                session_id=eff_ctx.session_id,
                turn_id=eff_ctx.turn_id,
                payload={"step": record.model_dump(), "source": eff_ctx.source},
            )
        )
        return {"ok": False, "tool_name": spec.name, "error": err_msg, "readonly_blocked": True}

    if spec.requires_project and not live_workspace.has_project():
        err_msg = _t("ai_tools.exec.no_project")
        fail_rec = ToolExecutionRecord(
            id=step_id,
            tool_name=spec.name,
            title=spec_title,
            summary=_t("ai_tools.exec.failed_summary", title=spec_title, error=err_msg),
            category=spec.category,
            status="error",
            args_preview=args_preview,
            started_at=started_at,
            finished_at=time.time(),
            error=err_msg,
        )
        live_workspace.emit_activity(
            AiEvent(
                type="tool_call_finished",
                session_id=eff_ctx.session_id,
                turn_id=eff_ctx.turn_id,
                payload={"step": fail_rec.model_dump(), "source": eff_ctx.source},
            )
        )
        return {"ok": False, "tool_name": spec.name, "error": err_msg}

    try:
        parsed_args = spec.args_model.model_validate(raw_args)
    except ValidationError as exc:
        err_detail = "; ".join(
            f"{'.'.join(str(x) for x in e['loc']) or 'args'}: {e['msg']}" for e in exc.errors()[:5]
        )
        err_msg = _t("ai_tools.exec.validation_error", detail=err_detail)
        fail_rec = ToolExecutionRecord(
            id=step_id,
            tool_name=spec.name,
            title=spec_title,
            summary=_t("ai_tools.exec.validation_summary", title=spec_title, detail=err_detail),
            category=spec.category,
            status="error",
            args_preview=args_preview,
            started_at=started_at,
            finished_at=time.time(),
            error=err_msg,
        )
        live_workspace.emit_activity(
            AiEvent(
                type="tool_call_finished",
                session_id=eff_ctx.session_id,
                turn_id=eff_ctx.turn_id,
                payload={"step": fail_rec.model_dump(), "source": eff_ctx.source},
            )
        )
        return {
            "ok": False,
            "tool_name": spec.name,
            "error": err_msg,
        }

    live_workspace.emit_activity(
        AiEvent(
            type="tool_call_started",
            session_id=eff_ctx.session_id,
            turn_id=eff_ctx.turn_id,
            payload={
                "step_id": step_id,
                "tool_name": spec.name,
                "title": spec_title,
                "category": spec.category,
                "args_preview": args_preview,
                "source": eff_ctx.source,
            },
        )
    )

    try:
        async with live_workspace.get_async_lock():
            outcome = await spec.handler(parsed_args, eff_ctx)
            finished_at = time.time()
            record = ToolExecutionRecord(
                id=step_id,
                tool_name=spec.name,
                title=spec_title,
                summary=outcome.summary,
                category=spec.category,
                status="completed",
                args_preview=args_preview,
                result_preview=_preview_json(outcome.data, max_chars=240),
                affected_track_ids=list(outcome.affected_track_ids),
                affected_range_ticks=outcome.affected_range_ticks,
                started_at=started_at,
                finished_at=finished_at,
            )
            tx_id: Optional[str] = None
            revision: Optional[int] = None
            if outcome.mutated_project is not None:
                committed_tx, revision = live_workspace.apply_mutation(
                    outcome.mutated_project,
                    record,
                    ctx=eff_ctx,
                    tx_title=outcome.tx_title,
                )
                if committed_tx is not None:
                    tx_id = committed_tx.id
    except Exception as exc:
        err_msg = str(exc) or exc.__class__.__name__
        fail_rec = ToolExecutionRecord(
            id=step_id,
            tool_name=spec.name,
            title=spec_title,
            summary=_t("ai_tools.exec.failed_summary", title=spec_title, error=err_msg),
            category=spec.category,
            status="error",
            args_preview=args_preview,
            started_at=started_at,
            finished_at=time.time(),
            error=err_msg,
        )
        live_workspace.emit_activity(
            AiEvent(
                type="tool_call_finished",
                session_id=eff_ctx.session_id,
                turn_id=eff_ctx.turn_id,
                payload={"step": fail_rec.model_dump(), "source": eff_ctx.source},
            )
        )
        return {
            "ok": False,
            "tool_name": spec.name,
            "error": err_msg,
        }

    live_workspace.emit_activity(
        AiEvent(
            type="tool_call_finished",
            session_id=eff_ctx.session_id,
            turn_id=eff_ctx.turn_id,
            payload={
                "step": record.model_dump(),
                "source": eff_ctx.source,
                "tx_id": tx_id,
                "revision": revision,
            },
        )
    )
    if eff_ctx.source == "external_mcp" and outcome.mutated_project is None:
        live_workspace.emit_activity(
            AiEvent(
                type="external_mcp_activity",
                session_id=eff_ctx.session_id,
                turn_id=eff_ctx.turn_id,
                payload={"step": record.model_dump()},
            )
        )

    result: dict[str, Any] = {
        "ok": True,
        "tool_name": spec.name,
        "summary": outcome.summary,
        "data": outcome.data,
    }
    if tx_id is not None:
        result["tx_id"] = tx_id
    if revision is not None:
        result["revision"] = revision
    return result
