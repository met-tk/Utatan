"""Domain tool registry, Pydantic schemas, schema exporters, and unified async executor for Utatan AI."""

from __future__ import annotations

from dataclasses import dataclass, field as dc_field
import functools
import json
import math
import time
import uuid
from typing import Any, Awaitable, Callable, Literal, Optional

import anyio
from pydantic import BaseModel, Field, ValidationError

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

_NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_MAX_TICK = 1_000_000_000
_MAX_NOTES_BATCH = 2000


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
        raise ValueError("当前工程没有任何音轨")
    if track_id is not None and track_id.strip():
        for idx, trk in enumerate(project.tracks):
            if trk.id == track_id.strip():
                return idx, trk
        raise ValueError(f"未找到指定的音轨 ID: {track_id}")
    if track_index is not None:
        if 0 <= track_index < len(project.tracks):
            return track_index, project.tracks[track_index]
        raise ValueError(f"音轨索引越界: {track_index}（当前共 {len(project.tracks)} 轨）")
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
            raise ValueError(f"未找到指定的乐句槽位 ID: {slot_id}")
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
    include_notepad_titles: bool = Field(default=True, description="是否包含歌词本页标题列表")


async def _tool_get_project_summary(
    args: GetProjectSummaryArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    snap = live_workspace.get_state_snapshot(include_project=False)
    if proj is None:
        return ToolOutcome(
            data={"connected": False, "message": "当前未连接或未加载任何工程", "state": snap},
            summary="读取工程摘要（未加载工程）",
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
    return ToolOutcome(data=data, summary=f"读取工程摘要：{proj.name}（{len(proj.tracks)} 轨）")


class EditProjectTimelineArgs(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200, description="新的工程名称")
    tempos: Optional[list[TempoPoint]] = Field(
        default=None, max_length=256, description="完整替换工程曲速表（按 position 升序）"
    )
    time_signatures: Optional[list[TimeSignaturePoint]] = Field(
        default=None, max_length=256, description="完整替换拍号表（按 bar_index 升序）"
    )
    target_engine: Optional[EngineType] = Field(default=None, description="目标虚拟歌手引擎")
    lyric_language: Optional[LyricLanguage] = Field(default=None, description="工程默认填词语言 ja/zh/en")
    kana_mode: Optional[KanaOutputMode] = Field(default=None, description="日语假名输出模式")
    particles: Optional[ParticleRules] = Field(default=None, description="日语助词读音规则")
    sokuon_strategy: Optional[SokuonStrategy] = Field(default=None, description="促音策略")
    choon_strategy: Optional[ChoonStrategy] = Field(default=None, description="长音策略")
    newline_align_rest: Optional[bool] = Field(default=None, description="换行对齐休止符开关")
    rest_threshold_ticks: Optional[int] = Field(default=None, ge=30, le=3840)
    auto_fill_phonemes: Optional[bool] = Field(default=None, description="自动填充音素开关")
    shorten_sokuon_ticks: Optional[int] = Field(default=None, ge=15, le=480)


async def _tool_edit_project_timeline(
    args: EditProjectTimelineArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    changes: list[str] = []
    if args.name is not None:
        proj.name = args.name.strip()
        changes.append(f"名称={proj.name}")
    if args.tempos is not None:
        if not args.tempos:
            raise ValueError("tempos 至少需要包含 1 个曲速点")
        proj.tempos = sorted(args.tempos, key=lambda t: t.position)
        changes.append(f"曲速={proj.tempos[0].bpm}BPM({len(proj.tempos)}点)")
    if args.time_signatures is not None:
        if not args.time_signatures:
            raise ValueError("time_signatures 至少需要包含 1 个拍号点")
        proj.time_signatures = sorted(args.time_signatures, key=lambda t: t.bar_index)
        ts0 = proj.time_signatures[0]
        changes.append(f"拍号={ts0.numerator}/{ts0.denominator}")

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
        changes.append(f"规则更新({', '.join(rule_updates.keys())})")

    if not changes:
        raise ValueError("未提供任何需要修改的工程或时间线字段")

    summary = "更新工程时间线与规则：" + "，".join(changes)
    return ToolOutcome(
        data={
            "name": proj.name,
            "tempos": [t.model_dump() for t in proj.tempos],
            "time_signatures": [ts.model_dump() for ts in proj.time_signatures],
            "rules": proj.rules.model_dump(),
        },
        summary=summary,
        mutated_project=proj,
        tx_title="更新工程与时间线设置",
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
        summary=f"列出全部 {len(items)} 条音轨",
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
    track_id: Optional[str] = Field(default=None, description="目标音轨 ID，省略则使用当前激活音轨")
    track_index: Optional[int] = Field(default=None, ge=0, description="目标音轨索引")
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
    clear_diffsinger_bank: bool = Field(default=False, description="为 True 时清空该轨 DiffSinger 声库绑定")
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
            summary=f"新建音轨「{new_track.name}」",
            mutated_project=proj,
            affected_track_ids=[new_id],
            tx_title=f"新建音轨 {new_track.name}",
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
            summary=f"复制音轨「{trk.name}」为「{cloned.name}」",
            mutated_project=proj,
            affected_track_ids=[cloned.id],
            tx_title=f"复制音轨 {cloned.name}",
        )

    if args.action == "delete":
        if len(proj.tracks) <= 1:
            raise ValueError("工程至少需要保留 1 条音轨，无法删除最后一条音轨")
        removed = proj.tracks.pop(idx)
        for i, item in enumerate(proj.tracks):
            item.index = i
        proj.active_track_index = max(0, min(proj.active_track_index, len(proj.tracks) - 1))
        return ToolOutcome(
            data={"action": "delete", "deleted_track_id": removed.id, "remaining_tracks": len(proj.tracks)},
            summary=f"删除音轨「{removed.name}」",
            mutated_project=proj,
            affected_track_ids=[removed.id],
            tx_title=f"删除音轨 {removed.name}",
        )

    if args.action == "rename":
        if not args.name:
            raise ValueError("rename 操作需要提供新的 name")
        old_name = trk.name
        trk.name = args.name.strip()
        return ToolOutcome(
            data={"action": "rename", "track_id": trk.id, "old_name": old_name, "name": trk.name},
            summary=f"重命名音轨「{old_name}」为「{trk.name}」",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            tx_title=f"重命名音轨为 {trk.name}",
        )

    if args.action == "select":
        proj.active_track_index = idx
        return ToolOutcome(
            data={"action": "select", "active_track_index": idx, "track_id": trk.id, "name": trk.name},
            summary=f"切换激活音轨至「{trk.name}」",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            tx_title=f"切换音轨 {trk.name}",
        )

    if args.action == "set_mix":
        updated: list[str] = []
        if args.muted is not None:
            trk.muted = args.muted
            updated.append(f"静音={trk.muted}")
        if args.solo is not None:
            trk.solo = args.solo
            updated.append(f"独奏={trk.solo}")
        if args.volume is not None:
            trk.volume = round(float(args.volume), 3)
            updated.append(f"音量={trk.volume}")
        if args.color is not None:
            trk.color = args.color.strip()
            updated.append(f"颜色={trk.color}")
        if args.show_ghost is not None:
            trk.show_ghost = args.show_ghost
            updated.append(f"幽灵音符={trk.show_ghost}")
        if args.track_type is not None:
            trk.track_type = args.track_type
            updated.append(f"类型={trk.track_type}")
        if not updated:
            raise ValueError("set_mix 需要至少指定 muted/solo/volume/color/show_ghost/track_type 之一")
        return ToolOutcome(
            data={"action": "set_mix", "track_id": trk.id, "updated": updated},
            summary=f"调整音轨「{trk.name}」混音参数（{'，'.join(updated)}）",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            tx_title=f"调整音轨 {trk.name} 混音",
        )

    if args.action == "set_voice":
        updated = []
        if args.singer_id is not None:
            trk.singer_id = int(args.singer_id)
            updated.append(f"VOICEVOX歌姬={trk.singer_id}")
        if args.clear_diffsinger_bank:
            trk.diffsinger_bank_id = None
            trk.diffsinger_speaker = None
            updated.append("清除DiffSinger声库")
        elif args.diffsinger_bank_id is not None:
            trk.diffsinger_bank_id = validate_bank_id(args.diffsinger_bank_id)
            updated.append(f"DiffSinger声库={trk.diffsinger_bank_id}")
        if args.diffsinger_speaker is not None:
            trk.diffsinger_speaker = args.diffsinger_speaker.strip() or None
            updated.append(f"音色说话人={trk.diffsinger_speaker}")
        if args.lyric_language is not None:
            trk.lyric_language = args.lyric_language
            updated.append(f"语言={trk.lyric_language}")
        if not updated:
            raise ValueError("set_voice 需要至少指定 singer_id/diffsinger_bank_id/diffsinger_speaker/lyric_language 之一")
        return ToolOutcome(
            data={
                "action": "set_voice",
                "track_id": trk.id,
                "singer_id": trk.singer_id,
                "diffsinger_bank_id": trk.diffsinger_bank_id,
                "diffsinger_speaker": trk.diffsinger_speaker,
                "lyric_language": trk.lyric_language,
            },
            summary=f"设置音轨「{trk.name}」声库与语言（{'，'.join(updated)}）",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            tx_title=f"设置音轨 {trk.name} 声库",
        )

    # shift_ticks
    if args.delta_ticks is None or args.delta_ticks == 0:
        raise ValueError("shift_ticks 需要提供非零的 delta_ticks")
    delta = int(args.delta_ticks)
    if trk.notes and min(n.start_pos for n in trk.notes) + delta < 0:
        raise ValueError("整体平移会导致部分音符起始位置小于 0 tick")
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
        summary=f"将音轨「{trk.name}」整体平移 {delta:+d} ticks",
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=_notes_range_ticks(trk.notes),
        tx_title=f"整体平移音轨 {trk.name}",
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
            raise ValueError(f"未找到乐句槽位 ID: {args.slot_id}")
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
        summary=f"查询音轨「{trk.name}」音符：命中 {total} 个，返回 {len(compact)} 个",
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


class SplitNoteSpec(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    split_tick: Optional[int] = Field(default=None, ge=0)
    ratio: float = Field(default=0.5, gt=0.05, lt=0.95)
    second_lyric: Optional[str] = Field(default=None, max_length=64)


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
            raise ValueError("add 操作需要提供非空的 notes_to_add 列表")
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
            summary=f"在音轨「{trk.name}」新增 {len(created_ids)} 个音符",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(affected),
            tx_title=f"新增 {len(created_ids)} 个音符",
        )

    if args.action in ("update", "set_note_language_lyric_phoneme"):
        if not args.updates:
            raise ValueError(f"{args.action} 操作需要提供非空的 updates 列表")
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
            raise ValueError(f"未找到任何匹配的音符 ID: {missing[:5]}")
        trk.notes.sort(key=lambda n: (n.start_pos, n.key_number))
        return ToolOutcome(
            data={
                "action": args.action,
                "track_id": trk.id,
                "updated_ids": updated_ids,
                "missing_ids": missing,
            },
            summary=f"更新音轨「{trk.name}」{len(updated_ids)} 个音符属性/歌词",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(affected),
            tx_title=f"修改 {len(updated_ids)} 个音符",
        )

    if args.action == "split":
        specs = args.splits or []
        if not specs and args.note_ids:
            specs = [SplitNoteSpec(id=nid) for nid in args.note_ids]
        if not specs:
            raise ValueError("split 操作需要提供 splits 或 note_ids")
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
                raise ValueError(f"音符 {note.id} 的切分点 {cut} 超出音符范围 [{note.start_pos}, {note.start_pos + note.length}]")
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
            raise ValueError("没有可切分的有效音符（音符长度需至少 30 ticks）")
        trk.notes.extend(new_notes)
        trk.notes.sort(key=lambda n: (n.start_pos, n.key_number))
        return ToolOutcome(
            data={"action": "split", "track_id": trk.id, "created_ids": created_ids, "count": len(created_ids)},
            summary=f"切分 {len(created_ids)} 个音符",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(affected),
            tx_title=f"切分 {len(created_ids)} 个音符",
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
        raise ValueError("未匹配到任何目标音符，请提供 note_ids、slot_id 或 start_tick/end_tick")

    if args.action == "delete":
        to_delete = [n for n in targets if args.force_locked or not n.locked]
        skipped_locked = [n.id for n in targets if n.locked and not args.force_locked]
        if not to_delete:
            raise ValueError("目标音符均处于锁定状态，如需强制删除请传入 force_locked=true")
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
            summary=f"从音轨「{trk.name}」删除 {len(del_ids)} 个音符",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=del_range,
            tx_title=f"删除 {len(del_ids)} 个音符",
        )

    if args.action == "merge":
        if len(targets) < 2:
            raise ValueError("merge 操作至少需要 2 个音符")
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
            summary=f"合并 {len(ordered_t)} 个音符为单个音符（长度 {keeper.length} ticks）",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(keeper.start_pos, keeper.start_pos + keeper.length),
            tx_title=f"合并 {len(ordered_t)} 个音符",
        )

    if args.action == "transpose":
        if args.semitones is None or args.semitones == 0:
            raise ValueError("transpose 操作需要提供非零的 semitones")
        for n in targets:
            n.key_number = max(0, min(127, n.key_number + int(args.semitones)))
        return ToolOutcome(
            data={"action": "transpose", "track_id": trk.id, "count": len(targets), "semitones": args.semitones},
            summary=f"对 {len(targets)} 个音符移调 {args.semitones:+d} 半音",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(targets),
            tx_title=f"移调 {args.semitones:+d} 半音",
        )

    if args.action == "shift_time":
        if args.delta_ticks is None or args.delta_ticks == 0:
            raise ValueError("shift_time 操作需要提供非零的 delta_ticks")
        delta = int(args.delta_ticks)
        for n in targets:
            n.start_pos = max(0, n.start_pos + delta)
        trk.notes.sort(key=lambda n: (n.start_pos, n.key_number))
        return ToolOutcome(
            data={"action": "shift_time", "track_id": trk.id, "count": len(targets), "delta_ticks": delta},
            summary=f"平移 {len(targets)} 个音符 {delta:+d} ticks",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(targets),
            tx_title=f"平移 {len(targets)} 个音符",
        )

    if args.action == "resize":
        if args.length is None and args.scale is None and args.delta_ticks is None:
            raise ValueError("resize 操作需要提供 length、scale 或 delta_ticks 之一")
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
            summary=f"调整 {len(targets)} 个音符时值长度",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(targets),
            tx_title=f"调整 {len(targets)} 个音符长度",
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
            summary=f"按 {grid} ticks 网格量化 {len(targets)} 个音符",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(targets),
            tx_title=f"网格量化 {len(targets)} 个音符",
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
            summary=f"连音修整延长 {extended} 个音符尾部间隙",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(targets),
            tx_title=f"连音处理 {extended} 个音符",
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
            summary=f"设置 {len(targets)} 个音符延音连线状态为 {val}",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=_notes_range_ticks(targets),
            tx_title=f"设置延音连线 ({len(targets)} 音符)",
        )

    # set_lock
    lock_val = True if args.locked is None else bool(args.locked)
    for n in targets:
        n.locked = lock_val
    return ToolOutcome(
        data={"action": "set_lock", "track_id": trk.id, "count": len(targets), "locked": lock_val},
        summary=f"将 {len(targets)} 个音符设为{'锁定' if lock_val else '解锁'}状态",
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=_notes_range_ticks(targets),
        tx_title=f"{'锁定' if lock_val else '解锁'} {len(targets)} 个音符",
    )


# ======================================================================
# Domain 4: Musical Sections & Phrase Slots
# ======================================================================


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
        summary=f"获取音轨「{trk.name}」曲式结构：{len(sections_out)} 个段落，{len(slots_out)} 个乐句槽位",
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
        summary=f"自动识别音轨「{trk.name}」结构：{len(trk.sections)} 段、{len(trk.slots)} 个乐句槽位",
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=_notes_range_ticks(trk.notes),
        tx_title="自动识别曲式段落与乐句槽位",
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
            raise ValueError("段落结束位置不能小于起始位置")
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
            summary=f"新增曲式段落「{sec.label}」[{sec.start_tick}..{sec.end_tick}]",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(sec.start_tick, sec.end_tick),
            tx_title=f"新增段落 {sec.label}",
        )

    if args.action == "reorder":
        if not args.section_ids_order:
            raise ValueError("reorder 操作需要提供 section_ids_order 列表")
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
            summary=f"重新排列 {len(trk.sections)} 个曲式段落顺序",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            tx_title="调整曲式段落顺序",
        )

    if not args.section_id:
        raise ValueError(f"{args.action} 操作需要提供 section_id")
    sec = next((s for s in trk.sections if s.id == args.section_id), None)
    if sec is None:
        raise ValueError(f"未找到曲式段落 ID: {args.section_id}")

    if args.action == "rename":
        if not args.label and not args.color:
            raise ValueError("rename 操作需要提供新的 label 或 color")
        old_label = sec.label
        if args.label:
            sec.label = args.label.strip()
        if args.color:
            sec.color = args.color.strip()
        return ToolOutcome(
            data={"action": "rename", "section": sec.model_dump()},
            summary=f"更新段落「{old_label}」为「{sec.label}」",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(sec.start_tick, sec.end_tick),
            tx_title=f"重命名段落 {sec.label}",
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
        summary=f"删除曲式段落「{sec.label}」",
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=(sec.start_tick, sec.end_tick),
        tx_title=f"删除段落 {sec.label}",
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
    swap: bool = Field(default=False, description="swap_or_copy_lyric 为 True 时互换歌词，False 时复制到目标槽位")


async def _tool_manage_slots(args: ManageSlotsArgs, _ctx: ToolExecutionContext) -> ToolOutcome:
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    trk.slots.sort(key=lambda s: (s.start_tick, s.index))

    if args.action in ("add", "create_from_range"):
        if args.start_tick is None or args.end_tick is None or args.end_tick <= args.start_tick:
            raise ValueError(f"{args.action} 需要合法的 start_tick < end_tick")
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
            summary=f"新增乐句槽位 [{sl.start_tick}..{sl.end_tick}]",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(sl.start_tick, sl.end_tick),
            tx_title="新增乐句槽位",
        )

    if not args.slot_id:
        raise ValueError(f"{args.action} 操作需要提供 slot_id")
    idx = next((i for i, s in enumerate(trk.slots) if s.id == args.slot_id), -1)
    if idx < 0:
        raise ValueError(f"未找到乐句槽位 ID: {args.slot_id}")
    sl = trk.slots[idx]

    if args.action == "split_at_tick":
        cut = args.split_tick if args.split_tick is not None else (sl.start_tick + sl.end_tick) // 2
        if not (sl.start_tick < cut < sl.end_tick):
            raise ValueError(f"切分位置 {cut} 必须严格位于槽位范围 ({sl.start_tick}, {sl.end_tick}) 内")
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
            summary=f"在 {cut} tick 处拆分乐句槽位",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(sl.start_tick, right.end_tick),
            tx_title="拆分乐句槽位",
        )

    if args.action == "merge_next":
        if idx + 1 >= len(trk.slots):
            raise ValueError("该槽位已是最后一个槽位，无法向后合并")
        nxt = trk.slots.pop(idx + 1)
        sl.end_tick = max(sl.end_tick, nxt.end_tick)
        if nxt.lyric_text.strip():
            sl.lyric_text = (sl.lyric_text + " " + nxt.lyric_text).strip() if sl.lyric_text.strip() else nxt.lyric_text
        _realign_track_slots(proj, trk)
        return ToolOutcome(
            data={"action": "merge_next", "merged_slot_id": sl.id, "removed_slot_id": nxt.id},
            summary=f"合并相邻乐句槽位至 [{sl.start_tick}..{sl.end_tick}]",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(sl.start_tick, sl.end_tick),
            tx_title="合并乐句槽位",
        )

    if args.action == "delete":
        removed = trk.slots.pop(idx)
        _realign_track_slots(proj, trk)
        return ToolOutcome(
            data={"action": "delete", "deleted_slot_id": removed.id, "remaining_slots": len(trk.slots)},
            summary=f"删除乐句槽位 {removed.id}",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(removed.start_tick, removed.end_tick),
            tx_title="删除乐句槽位",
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
            summary=f"复制乐句槽位至 [{dup.start_tick}..{dup.end_tick}]",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(dup.start_tick, dup.end_tick),
            tx_title="复制乐句槽位",
        )

    if args.action == "move_to_section":
        if not args.section_id:
            raise ValueError("move_to_section 需要提供 section_id")
        target_sec = next((s for s in trk.sections if s.id == args.section_id), None)
        if target_sec is None:
            raise ValueError(f"未找到目标段落 ID: {args.section_id}")
        sl.section_id = target_sec.id
        return ToolOutcome(
            data={"action": "move_to_section", "slot_id": sl.id, "section_id": target_sec.id},
            summary=f"将乐句槽位归属移动至段落「{target_sec.label}」",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(sl.start_tick, sl.end_tick),
            tx_title=f"移动槽位至段落 {target_sec.label}",
        )

    if args.action == "swap_or_copy_lyric":
        if not args.target_slot_id:
            raise ValueError("swap_or_copy_lyric 需要提供 target_slot_id")
        tgt = next((s for s in trk.slots if s.id == args.target_slot_id), None)
        if tgt is None:
            raise ValueError(f"未找到目标乐句槽位 ID: {args.target_slot_id}")
        if args.swap:
            sl.lyric_text, tgt.lyric_text = tgt.lyric_text, sl.lyric_text
            sl.reading_overrides, tgt.reading_overrides = tgt.reading_overrides, sl.reading_overrides
            sl.slur_spans, tgt.slur_spans = tgt.slur_spans, sl.slur_spans
        else:
            tgt.lyric_text = sl.lyric_text
            tgt.reading_overrides = dict(sl.reading_overrides)
            tgt.slur_spans = dict(sl.slur_spans)
        _realign_track_slots(proj, trk)
        verb = "互换" if args.swap else "复制"
        return ToolOutcome(
            data={"action": "swap_or_copy_lyric", "swap": args.swap, "slot_id": sl.id, "target_slot_id": tgt.id},
            summary=f"{verb}乐句槽位 {sl.id} 与 {tgt.id} 的歌词并重新对齐",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(min(sl.start_tick, tgt.start_tick), max(sl.end_tick, tgt.end_tick)),
            tx_title=f"{verb}乐句槽位歌词",
        )

    # clear_lyric
    sl.lyric_text = ""
    sl.reading_overrides = {}
    sl.slur_spans = {}
    _realign_track_slots(proj, trk)
    return ToolOutcome(
        data={"action": "clear_lyric", "slot_id": sl.id},
        summary=f"清空乐句槽位 {sl.id} 歌词",
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=(sl.start_tick, sl.end_tick),
        tx_title="清空乐句槽位歌词",
    )


# ======================================================================
# Domain 5: Lyrics Analysis, Mora Validation, Filling & Notepad
# ======================================================================


class AnalyzeLyricsMoraArgs(BaseModel):
    text: str = Field(max_length=20000, description="待分拍校验的歌词文本")
    lyric_language: Optional[LyricLanguage] = Field(default=None, description="语言 ja/zh/en，省略则沿用当前工程")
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
        summary=f"分拍分析完成（{rules.lyric_language}）：共 {res.total_morae} 拍 / {len(res.tokens)} 个词元",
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
        raise ValueError(f"未找到乐句槽位 ID: {args.slot_id}")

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
        summary=f"槽位 {sl.id} 填词对齐：填充 {assigned}/{note_count} 音符，溢出 {len(overflow_list)} 拍，空余 {len(unfilled_ids)} 音符",
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=(sl.start_tick, sl.end_tick),
        tx_title=f"填词对齐槽位 {sl.id}",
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
    slot_lyrics: Optional[dict[str, str]] = Field(default=None, description="slot_id -> lyric_text 映射")
    bulk_text: Optional[str] = Field(default=None, max_length=100000, description="整首多行歌词（每行依次填入一个乐句槽位）")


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
                raise ValueError(f"未找到乐句槽位 ID: {sid}")
            sl.lyric_text = text
            touched_slots.append(sl)

    if args.slot_updates:
        for item in args.slot_updates:
            sl = slot_map.get(item.slot_id)
            if sl is None:
                raise ValueError(f"未找到乐句槽位 ID: {item.slot_id}")
            sl.lyric_text = item.lyric_text
            if item.lyric_language is not None:
                sl.lyric_language = item.lyric_language
            if item.reading_overrides is not None:
                sl.reading_overrides = dict(item.reading_overrides)
            if item.slur_spans is not None:
                sl.slur_spans = dict(item.slur_spans)
            touched_slots.append(sl)

    if not touched_slots:
        raise ValueError("batch_fill_lyrics 需要提供 bulk_text、slot_lyrics 或 slot_updates 之一")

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
        summary=f"批量填词对齐音轨「{trk.name}」：已填充 {rep.total_assigned}/{rep.total_notes} 音符，总溢出 {rep.total_overflow} 拍",
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=(r_lo, r_hi),
        tx_title="批量填词与分拍对齐",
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
            summary=f"列出工程歌词本共 {len(pages)} 页",
        )

    if args.action == "read":
        if not proj.notepad_pages:
            return ToolOutcome(data={"page": None}, summary="工程歌词本当前为空")
        page = (
            next((p for p in proj.notepad_pages if p.id == args.page_id), None)
            if args.page_id
            else proj.notepad_pages[0]
        )
        if page is None:
            raise ValueError(f"未找到歌词本页面 ID: {args.page_id}")
        return ToolOutcome(
            data={"page": page.model_dump()},
            summary=f"读取歌词本页面「{page.title}」（{len(page.content)} 字符）",
        )

    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    if args.action == "add":
        if len(proj.notepad_pages) >= 64:
            raise ValueError("歌词本页数已达上限 (64)")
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
            summary=f"新建歌词本页面「{new_page.title}」",
            mutated_project=proj,
            tx_title=f"新建歌词本 {new_page.title}",
        )

    if not args.page_id:
        raise ValueError(f"{args.action} 操作需要提供 page_id")
    page = next((p for p in proj.notepad_pages if p.id == args.page_id), None)
    if page is None:
        raise ValueError(f"未找到歌词本页面 ID: {args.page_id}")

    if args.action == "rename":
        if not args.title:
            raise ValueError("rename 操作需要提供新的 title")
        old_title = page.title
        page.title = args.title.strip()
        page.updated_at = now_iso
        return ToolOutcome(
            data={"action": "rename", "page": page.model_dump()},
            summary=f"重命名歌词本「{old_title}」为「{page.title}」",
            mutated_project=proj,
            tx_title=f"重命名歌词本 {page.title}",
        )

    if args.action == "update":
        if args.content is None:
            raise ValueError("update 操作需要提供 content")
        page.content = args.content
        if args.title:
            page.title = args.title.strip()
        page.updated_at = now_iso
        return ToolOutcome(
            data={"action": "update", "page_id": page.id, "title": page.title, "length": len(page.content)},
            summary=f"更新歌词本页面「{page.title}」（{len(page.content)} 字符）",
            mutated_project=proj,
            tx_title=f"更新歌词本 {page.title}",
        )

    # delete
    proj.notepad_pages = [p for p in proj.notepad_pages if p.id != args.page_id]
    if proj.editor_state and proj.editor_state.active_notepad_page_id == args.page_id:
        next_id = proj.notepad_pages[0].id if proj.notepad_pages else None
        proj.editor_state = proj.editor_state.model_copy(update={"active_notepad_page_id": next_id})
    return ToolOutcome(
        data={"action": "delete", "deleted_page_id": args.page_id, "remaining": len(proj.notepad_pages)},
        summary=f"删除歌词本页面「{page.title}」",
        mutated_project=proj,
        tx_title=f"删除歌词本 {page.title}",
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
        summary=f"检查音轨「{trk.name}」调音参数：{len(p_pts)} 个音高锚点，{len(curves_summary)} 条活动曲线通道",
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
        raise ValueError("指定区间内没有任何音符，无法预测基线曲线")
    if len(notes) > 600:
        notes = notes[:600]

    tempos = proj.tempos or [TempoPoint(position=0, bpm=120.0)]
    eff_bank = args.bank_id or trk.diffsinger_bank_id
    eff_engine = args.engine or ("diffsinger" if eff_bank else "voicevox")
    eff_lang = trk.lyric_language or proj.rules.lyric_language

    if eff_engine == "diffsinger":
        if not eff_bank:
            raise ValueError("DiffSinger 曲线预测需要指定 bank_id 或先为音轨绑定 DiffSinger 声库")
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
        summary=f"预测音轨「{trk.name}」AI 基线表现力曲线（引擎：{eff_engine}，覆盖 {len(notes)} 音符）",
    )


class PitchControlPointInput(BaseModel):
    id: Optional[str] = Field(default=None, min_length=1, max_length=128)
    tick: int = Field(ge=0, le=_MAX_TICK)
    value: float = Field(ge=-1200.0, le=11500.0)
    interp: Literal["pchip", "linear", "ease"] = "pchip"


class SetPitchControlPointsArgs(BaseModel):
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    pitch_mode: Optional[Literal["offset", "absolute"]] = None
    upsert_points: Optional[list[PitchControlPointInput]] = Field(default=None, max_length=1000)
    delete_ids: Optional[list[str]] = Field(default=None, max_length=1000)
    replace_range_start: Optional[int] = Field(default=None, ge=0)
    replace_range_end: Optional[int] = Field(default=None, ge=0)
    clear_all: bool = False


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
        summary=f"更新音轨「{trk.name}」PCHIP 音高锚点（写入 {len(upserted)} 点，总计 {len(params.pitch_points)} 点）",
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=aff_range,
        tx_title="调整 PCHIP 音高控制锚点",
    )


class ApplyVocalGestureArgs(BaseModel):
    gesture: Literal[
        "scoop",
        "fall",
        "portamento",
        "vibrato_ramp",
        "breathy_release",
        "tension_push",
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
    per_note: bool = False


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
        raise ValueError("未匹配到任何目标音符，请提供 note_ids、slot_id 或 start_tick/end_tick")

    g = args.gesture
    if g == "scoop":
        kw: dict[str, Any] = {}
        if args.cents is not None:
            kw["cents"] = args.cents
        if args.duration_ratio is not None:
            kw["duration_ratio"] = args.duration_ratio
        new_params, info = curve_macros.scoop(trk.params, notes, **kw)
        label = "入音滑音 (scoop)"
    elif g == "fall":
        kw = {}
        if args.cents is not None:
            kw["cents"] = args.cents
        if args.duration_ratio is not None:
            kw["duration_ratio"] = args.duration_ratio
        new_params, info = curve_macros.fall(trk.params, notes, **kw)
        label = "尾音下坠/上挑 (fall)"
    elif g == "portamento":
        kw = {}
        if args.transition_ticks is not None:
            kw["transition_ticks"] = args.transition_ticks
        new_params, info = curve_macros.portamento(trk.params, notes, **kw)
        label = "连音过渡弯音 (portamento)"
    elif g == "vibrato_ramp":
        kw = {}
        if args.depth_cents is not None:
            kw["depth_cents"] = args.depth_cents
        if args.rate_hz is not None:
            kw["rate_hz"] = args.rate_hz
        if args.delay_ratio is not None:
            kw["delay_ratio"] = args.delay_ratio
        new_params, info = curve_macros.vibrato_ramp(trk.params, notes, **kw)
        label = "渐强颤音 (vibrato_ramp)"
    elif g == "breathy_release":
        kw = {}
        if args.breathiness_peak is not None:
            kw["breathiness_peak"] = args.breathiness_peak
        if args.dynamics_drop_db is not None:
            kw["dynamics_drop_db"] = args.dynamics_drop_db
        new_params, info = curve_macros.breathy_release(trk.params, notes, **kw)
        label = "气声收尾 (breathy_release)"
    else:
        kw = {"per_note": args.per_note}
        if args.tension_peak is not None:
            kw["tension_peak"] = args.tension_peak
        if args.expr_peak is not None:
            kw["expr_peak"] = args.expr_peak
        if args.dynamics_boost_db is not None:
            kw["dynamics_boost_db"] = args.dynamics_boost_db
        new_params, info = curve_macros.tension_push(trk.params, notes, **kw)
        label = "高潮张力推进 (tension_push)"

    trk.params = new_params
    r = info.get("range_ticks")
    aff_range = (int(r[0]), int(r[1])) if isinstance(r, list) and len(r) == 2 else _notes_range_ticks(notes)
    return ToolOutcome(
        data={"track_id": trk.id, **info},
        summary=f"对音轨「{trk.name}」{len(notes)} 个音符施加声乐技法：{label}",
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=aff_range,
        tx_title=f"施加声乐技法：{label}",
    )


class CurveKeyframeInput(BaseModel):
    tick: int = Field(ge=0, le=_MAX_TICK)
    value: float


class EditExpressionCurveArgs(BaseModel):
    action: Literal["draw", "smooth", "erase", "set_morph_speaker"]
    track_id: Optional[str] = None
    track_index: Optional[int] = Field(default=None, ge=0)
    channel: Optional[str] = Field(
        default=None,
        description="曲线通道名（13 条标准通道之一；smooth 支持 pitch_points；erase 支持 pitch_points 或 all）",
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
            summary=f"设置音轨「{trk.name}」音色融合目标说话人为 {params.morph_target_speaker or '无'}",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            tx_title="设置音色融合目标说话人",
        )

    if not args.channel:
        raise ValueError(f"{args.action} 操作需要指定 channel")

    if args.action == "draw":
        if not args.keyframes:
            raise ValueError("draw 操作需要提供非空的 keyframes 关键帧列表")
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
            summary=f"绘制音轨「{trk.name}」{args.channel} 曲线（{len(kf_pairs)} 关键帧）",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(int(r[0]), int(r[1])),
            tx_title=f"绘制 {args.channel} 表现力曲线",
        )

    if args.start_tick is None or args.end_tick is None:
        raise ValueError(f"{args.action} 操作需要提供 start_tick 与 end_tick")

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
            summary=f"平滑音轨「{trk.name}」{args.channel} 曲线 [{args.start_tick}..{args.end_tick}]",
            mutated_project=proj,
            affected_track_ids=[trk.id],
            affected_range_ticks=(args.start_tick, args.end_tick),
            tx_title=f"平滑 {args.channel} 曲线",
        )

    # erase
    new_params, info = curve_macros.erase_curve_range(
        trk.params, args.channel, args.start_tick, args.end_tick
    )
    trk.params = new_params
    return ToolOutcome(
        data={"action": "erase", "track_id": trk.id, **info},
        summary=f"擦除音轨「{trk.name}」{args.channel} 区间 [{args.start_tick}..{args.end_tick}]",
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=(args.start_tick, args.end_tick),
        tx_title=f"擦除 {args.channel} 曲线",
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
                raise ValueError(f"未找到音符 ID: {ov.note_id}")
            if len(params.phoneme_overrides) >= MAX_PHONEME_OVERRIDES and ov.note_id not in params.phoneme_overrides:
                raise ValueError(f"音素时值覆写数量已达上限 ({MAX_PHONEME_OVERRIDES})")
            params.phoneme_overrides[ov.note_id] = ov
            upserted_count += 1
            affected_notes.append(note_by_id[ov.note_id])

    if upserted_count == 0 and removed_count == 0:
        raise ValueError("set_phoneme_timing 需要提供 overrides 或 remove_note_ids")

    trk.params = params
    return ToolOutcome(
        data={
            "track_id": trk.id,
            "upserted_count": upserted_count,
            "removed_count": removed_count,
            "total_overrides": len(params.phoneme_overrides),
        },
        summary=f"更新音轨「{trk.name}」音素时值微调（写入 {upserted_count} 项，移除 {removed_count} 项）",
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=_notes_range_ticks(affected_notes),
        tx_title="调整音素咬字时值",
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


async def _tool_run_ai_retake(args: RunAiRetakeArgs, _ctx: ToolExecutionContext) -> ToolOutcome:
    if args.end_tick <= args.start_tick:
        raise ValueError("AI 重抽选区的 end_tick 必须大于 start_tick")
    proj = live_workspace.get_project_copy()
    assert proj is not None
    _, trk = _resolve_track(proj, args.track_id, args.track_index)
    eff_bank = args.bank_id or trk.diffsinger_bank_id
    if not eff_bank:
        raise ValueError("AI 区域重抽需要为音轨绑定 DiffSinger 声库或显式提供 bank_id")
    clean_bank = validate_bank_id(eff_bank)
    notes = _select_target_notes(trk, fallback_to_all=True)
    if not notes:
        raise ValueError("音轨内没有音符，无法执行 AI 重抽")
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
        summary=f"对音轨「{trk.name}」[{args.start_tick}..{args.end_tick}] 执行 AI 重抽（目标={args.target}, seed={args.seed}）",
        mutated_project=proj,
        affected_track_ids=[trk.id],
        affected_range_ticks=(args.start_tick, args.end_tick),
        tx_title="执行 DiffSinger 区域 AI 重抽",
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
            raise ValueError("play_range 需要提供合法的 start_tick < end_tick")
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
        summary=f"发送走带控制指令：{args.action}",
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


async def _tool_control_view(args: ControlViewArgs, ctx: ToolExecutionContext) -> ToolOutcome:
    if args.action == "focus_range":
        if args.start_tick is None:
            raise ValueError("focus_range 需要提供 start_tick")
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
        summary=f"发送工作台视图协同指令：{args.action}",
    )


# ======================================================================
# Domain 8: Voicebanks & Compute Query
# ======================================================================


class ListAvailableVoicebanksArgs(BaseModel):
    include_catalog_summary: bool = Field(default=False, description="是否附带未安装的推荐声库简表")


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
        summary=f"查询可用声库：VOICEVOX {len(data['voicevox_builtin']['singers'])} 项，已装 DiffSinger {len(installed_banks)} 套",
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
        summary=f"生成 {target_engine.value} 剪贴板歌词文本（{len(notes)} 音符）",
    )


class RequestUserSaveArgs(BaseModel):
    save_kind: Literal["in_place", "utatan", "export"] = "utatan"
    reason: str = Field(default="AI 已完成当前阶段编辑，建议保存工程", max_length=300)
    suggested_engine: Optional[EngineType] = None


async def _tool_request_user_save(
    args: RequestUserSaveArgs, ctx: ToolExecutionContext
) -> ToolOutcome:
    """Strictly request manual user confirmation in desktop UI; never writes to disk."""
    proj = live_workspace.get_project_copy()
    assert proj is not None
    payload = {
        "save_kind": args.save_kind,
        "reason": args.reason.strip(),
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
        summary=f"已向主工作台发起手动保存确认提示（方式：{args.save_kind}，未静默写盘）",
    )


# ======================================================================
# Domain 10: Transaction Step Management
# ======================================================================


class BeginNamedStepArgs(BaseModel):
    title: str = Field(min_length=1, max_length=120, description="新阶段操作步骤的中文概括标题")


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
        summary=f"开启命名操作步骤：{title}",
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
        summary=f"查询最近 {len(txs)} 条 AI 操作事务记录",
    )


class RevertAiTransactionArgs(BaseModel):
    tx_id: str = Field(min_length=1, max_length=128)
    mode: RevertMode = Field(default="checkpoint", description="checkpoint 整点回滚或 single 正交单步撤回")
    redo: bool = Field(default=False, description="为 True 时恢复已撤回的事务")


async def _tool_revert_ai_transaction(
    args: RevertAiTransactionArgs, _ctx: ToolExecutionContext
) -> ToolOutcome:
    if args.redo:
        res = live_workspace.redo_transaction(args.tx_id)
        return ToolOutcome(data=res, summary=f"恢复 AI 操作事务 {args.tx_id}")
    res = live_workspace.revert_transaction(args.tx_id, mode=args.mode)
    return ToolOutcome(data=res, summary=f"撤回 AI 操作事务 {args.tx_id}（模式：{args.mode}）")


# ======================================================================
# Tool Registry (29 focused tools across 10 capability domains)
# ======================================================================

_TOOL_SPECS: tuple[ToolSpec, ...] = (
    # 1. Project & Timeline
    ToolSpec(
        name="get_project_summary",
        title="读取工程摘要",
        description="读取当前 Utatan 工程摘要，包含工程名、BPM 曲速、拍号、语言与填词规则、所有音轨概览、当前选区与歌词本页列表。",
        category="project",
        mutates_project=False,
        requires_project=False,
        args_model=GetProjectSummaryArgs,
        handler=_tool_get_project_summary,
    ),
    ToolSpec(
        name="edit_project_timeline",
        title="编辑工程时间线与规则",
        description="修改工程名称、曲速表 tempos、拍号表 time_signatures、目标引擎 target_engine 及 VocalRulesConfig 填词/助词/促音/长音规则。",
        category="project",
        mutates_project=True,
        requires_project=True,
        args_model=EditProjectTimelineArgs,
        handler=_tool_edit_project_timeline,
    ),
    # 2. Multi-track Management
    ToolSpec(
        name="list_tracks",
        title="列出工程音轨",
        description="列出当前工程的全部音轨详情（ID、索引、名称、M/S/音量、声库绑定、语言、音符与槽位统计、是否含调音参数）。",
        category="track",
        mutates_project=False,
        requires_project=True,
        args_model=ListTracksArgs,
        handler=_tool_list_tracks,
    ),
    ToolSpec(
        name="manage_track",
        title="多轨管理",
        description="对音轨执行增删改切：add/duplicate/delete/rename/select/set_mix(静音独奏音量颜色幽灵)/set_voice(VOICEVOX或DiffSinger声库与语言)/shift_ticks(整体平移)。",
        category="track",
        mutates_project=True,
        requires_project=True,
        args_model=ManageTrackArgs,
        handler=_tool_manage_track,
    ),
    # 3. Note Arrangement & Batch Edit
    ToolSpec(
        name="query_notes",
        title="分页查询音符",
        description="按音轨、乐句槽位、tick 区间、选区或未填词条件分页查询紧凑音符列表（含音高名、起止位置、歌词、音素、锁定状态）。",
        category="note",
        mutates_project=False,
        requires_project=True,
        args_model=QueryNotesArgs,
        handler=_tool_query_notes,
    ),
    ToolSpec(
        name="batch_edit_notes",
        title="批量编辑音符",
        description="批量执行音符操作：add/update/delete/transpose/shift_time/resize/quantize/split/merge/legato/set_slur/set_lock/set_note_language_lyric_phoneme。",
        category="note",
        mutates_project=True,
        requires_project=True,
        args_model=BatchEditNotesArgs,
        handler=_tool_batch_edit_notes,
    ),
    # 4. Musical Sections & Phrase Slots
    ToolSpec(
        name="get_structure",
        title="读取曲式段落与槽位",
        description="获取指定音轨的全部曲式段落（Sections）与乐句槽位（PhraseSlots），包含每个槽位的起止位置、音符数、已填词数和当前歌词。",
        category="structure",
        mutates_project=False,
        requires_project=True,
        args_model=GetStructureArgs,
        handler=_tool_get_structure,
    ),
    ToolSpec(
        name="auto_detect_structure",
        title="自动识别曲式与槽位",
        description="基于休止符间隙自动切分旋律为曲式段落与乐句槽位，并重新执行槽位歌词对齐。",
        category="structure",
        mutates_project=True,
        requires_project=True,
        args_model=AutoDetectStructureArgs,
        handler=_tool_auto_detect_structure,
    ),
    ToolSpec(
        name="manage_sections",
        title="管理曲式段落",
        description="对曲式段落执行 add/rename/reorder/delete 操作。",
        category="structure",
        mutates_project=True,
        requires_project=True,
        args_model=ManageSectionsArgs,
        handler=_tool_manage_sections,
    ),
    ToolSpec(
        name="manage_slots",
        title="管理乐句槽位",
        description="对乐句槽位执行 add/split_at_tick/merge_next/delete/duplicate/move_to_section/create_from_range/swap_or_copy_lyric/clear_lyric，并自动保持对齐同步。",
        category="structure",
        mutates_project=True,
        requires_project=True,
        args_model=ManageSlotsArgs,
        handler=_tool_manage_slots,
    ),
    # 5. Lyrics, Mora Validation & Notepad
    ToolSpec(
        name="analyze_lyrics_mora",
        title="歌词分拍与读音分析",
        description="使用 Utatan 日/中/英形态学引擎精确计算歌词拍数（morae/音节）、拆分词元与多音字读音候选，填词前建议先校验拍数。",
        category="lyrics",
        mutates_project=False,
        requires_project=False,
        args_model=AnalyzeLyricsMoraArgs,
        handler=_tool_analyze_lyrics_mora,
    ),
    ToolSpec(
        name="fill_slot_lyrics",
        title="单槽位填词对齐",
        description="向单个乐句槽位填入歌词（支持 reading_overrides 多音字覆写与 slur_spans 延音连线），自动对齐音符并返回填充/溢出/空余校验报告。",
        category="lyrics",
        mutates_project=True,
        requires_project=True,
        args_model=FillSlotLyricsArgs,
        handler=_tool_fill_slot_lyrics,
    ),
    ToolSpec(
        name="batch_fill_lyrics",
        title="批量整首填词对齐",
        description="按多槽映射或整首多行文本批量填词并执行全轨对齐，返回每个槽位的溢出与空余汇总。",
        category="lyrics",
        mutates_project=True,
        requires_project=True,
        args_model=BatchFillLyricsArgs,
        handler=_tool_batch_fill_lyrics,
    ),
    ToolSpec(
        name="manage_notepad",
        title="管理工程歌词本",
        description="读写工程内置歌词本页面（list/read/add/rename/update/delete），用于草拟和保存歌词备忘。",
        category="lyrics",
        mutates_project=False,  # Dynamic check in execute_tool for mutating actions
        requires_project=True,
        args_model=ManageNotepadArgs,
        handler=_tool_manage_notepad,
    ),
    # 6. AI Expression Curves & Tuning
    ToolSpec(
        name="inspect_expression_curves",
        title="检查调音与表现力曲线",
        description="读取指定区间内的 PCHIP 音高锚点、13 通道表现力曲线摘要、音色融合说话人、音素时值覆写与 AI 重抽选区。",
        category="expression",
        mutates_project=False,
        requires_project=True,
        args_model=InspectExpressionCurvesArgs,
        handler=_tool_inspect_expression_curves,
    ),
    ToolSpec(
        name="predict_ai_baseline_curves",
        title="预测 AI 基线表现力曲线",
        description="调用 DiffSinger 或内置 VOICEVOX 引擎预测当前旋律的 AI 基线音高与方差曲线摘要（不触发声码器音频合成）。",
        category="expression",
        mutates_project=False,
        requires_project=True,
        args_model=PredictAiBaselineCurvesArgs,
        handler=_tool_predict_ai_baseline_curves,
    ),
    ToolSpec(
        name="set_pitch_control_points",
        title="编辑 PCHIP 音高锚点",
        description="设置音高模式（offset/absolute），并增删改或按区间替换丝滑 PCHIP 音高控制锚点。",
        category="expression",
        mutates_project=True,
        requires_project=True,
        args_model=SetPitchControlPointsArgs,
        handler=_tool_set_pitch_control_points,
    ),
    ToolSpec(
        name="apply_vocal_gesture",
        title="施加声乐技法宏",
        description="对目标音符施加确定性声乐技法宏：scoop(入音滑音)、fall(尾音下坠/上挑)、portamento(音间弯音)、vibrato_ramp(长音渐强颤音)、breathy_release(气声收尾)、tension_push(副歌张力推进)。",
        category="expression",
        mutates_project=True,
        requires_project=True,
        args_model=ApplyVocalGestureArgs,
        handler=_tool_apply_vocal_gesture,
    ),
    ToolSpec(
        name="edit_expression_curve",
        title="编辑 13 通道表现力曲线",
        description="对 13 条表现力曲线通道（pitch_dev/pitch_abs/vibrato_depth/vibrato_rate/expr/dynamics/tension/breathiness/voicing/gender/velocity/growl/timbre_morph）执行 draw/smooth/erase，或设置音色融合目标说话人。",
        category="expression",
        mutates_project=True,
        requires_project=True,
        args_model=EditExpressionCurveArgs,
        handler=_tool_edit_expression_curve,
    ),
    ToolSpec(
        name="set_phoneme_timing",
        title="微调音素咬字时值",
        description="批量设置或移除音符级辅音伸缩（consonant_scale 0.3..2.5）与元音偏移（vowel_offset_ms -120..120）。",
        category="expression",
        mutates_project=True,
        requires_project=True,
        args_model=SetPhonemeTimingArgs,
        handler=_tool_set_phoneme_timing,
    ),
    ToolSpec(
        name="run_ai_retake",
        title="执行区域 AI 重抽",
        description="对指定 tick 区间调用 DiffSinger 区域 AI 重抽（pitch/variance/both + seed），并写入音轨 retake_regions。",
        category="expression",
        mutates_project=True,
        requires_project=True,
        args_model=RunAiRetakeArgs,
        handler=_tool_run_ai_retake,
    ),
    # 7. Transport & View Collaboration
    ToolSpec(
        name="control_transport",
        title="走带与试听控制",
        description="控制主工作台播放/暂停、区间试听 play_range、循环开关、播放范围、节拍器与伴奏混音偏移。",
        category="transport",
        mutates_project=False,
        requires_project=False,
        args_model=ControlTransportArgs,
        handler=_tool_control_transport,
    ),
    ToolSpec(
        name="control_view",
        title="工作台视图协同",
        description="控制主工作台聚焦滚动到指定区间并高亮（focus_range）、切换面板显隐（toggle_panels）或切换活动曲线通道（set_curve_lanes）。",
        category="view",
        mutates_project=False,
        requires_project=False,
        args_model=ControlViewArgs,
        handler=_tool_control_view,
    ),
    # 8. Voicebanks & Compute
    ToolSpec(
        name="list_available_voicebanks",
        title="查询可用声库与算力",
        description="查询内置 VOICEVOX 歌姬列表、已安装的 DiffSinger 声库及其多音色说话人列表、声码器就绪状态以及 GPU/CPU 算力配置。",
        category="voicebank",
        mutates_project=False,
        requires_project=False,
        args_model=ListAvailableVoicebanksArgs,
        handler=_tool_list_available_voicebanks,
    ),
    # 9. Clipboard & Safe Save Confirmation
    ToolSpec(
        name="export_lyrics_clipboard",
        title="生成引擎剪贴板歌词",
        description="按指定虚拟歌手引擎格式生成可一键粘贴的歌词文本。",
        category="export",
        mutates_project=False,
        requires_project=True,
        args_model=ExportLyricsClipboardArgs,
        handler=_tool_export_lyrics_clipboard,
    ),
    ToolSpec(
        name="request_user_save",
        title="发起用户保存确认",
        description="安全提示用户在主工作台手动保存或导出工程（严禁静默写盘，仅弹出确认提示条）。",
        category="export",
        mutates_project=False,
        requires_project=True,
        args_model=RequestUserSaveArgs,
        handler=_tool_request_user_save,
    ),
    # 10. Transaction Step Management
    ToolSpec(
        name="begin_named_step",
        title="开启命名操作步骤",
        description="显式划分一个带中文标题的新操作阶段，将之前的修改封装为独立可撤回步骤卡片。",
        category="transaction",
        mutates_project=False,
        requires_project=False,
        args_model=BeginNamedStepArgs,
        handler=_tool_begin_named_step,
    ),
    ToolSpec(
        name="list_ai_transactions",
        title="查询 AI 操作历史",
        description="列出本次工程的 AI 事务步骤列表（含编号、标题、影响音轨与区间、是否已撤回）。",
        category="transaction",
        mutates_project=False,
        requires_project=False,
        args_model=ListAiTransactionsArgs,
        handler=_tool_list_ai_transactions,
    ),
    ToolSpec(
        name="revert_ai_transaction",
        title="撤回或恢复 AI 事务",
        description="按 tx_id 撤回指定 AI 事务（支持 checkpoint 检查点回滚或 single 正交独立撤销），或设置 redo=true 恢复已撤回事务。",
        category="transaction",
        mutates_project=True,
        requires_project=True,
        args_model=RevertAiTransactionArgs,
        handler=_tool_revert_ai_transaction,
    ),
)

TOOL_REGISTRY: dict[str, ToolSpec] = {spec.name: spec for spec in _TOOL_SPECS}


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
            resolved.setdefault("description", node["description"])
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
                    merged.setdefault("description", node["description"])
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
                "description": spec.description,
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
            "description": spec.description,
            "input_schema": _export_args_json_schema(spec.args_model, gemini_compat=False),
        }
        for spec in _TOOL_SPECS
    ]


def get_gemini_tools_schema() -> list[dict[str, Any]]:
    """Export all domain tools in Gemini functionDeclarations format."""
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "parameters": _export_args_json_schema(spec.args_model, gemini_compat=True),
        }
        for spec in _TOOL_SPECS
    ]


def get_mcp_tools_schema() -> list[dict[str, Any]]:
    """Export all domain tools in standard MCP tools/list format."""
    return [
        {
            "name": spec.name,
            "description": spec.description,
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
            "error": f"未知工具: {name}",
        }

    is_mutating = _is_mutating_invocation(spec, raw_args)
    started_at = time.time()
    step_id = f"step_{uuid.uuid4().hex[:10]}"
    args_preview = _preview_json(raw_args, max_chars=220)

    if is_mutating and (eff_ctx.readonly or live_workspace.is_readonly_mode()):
        err_msg = "当前处于只读保护模式，已阻止修改工程状态（可在设置中关闭只读模式）"
        record = ToolExecutionRecord(
            id=step_id,
            tool_name=spec.name,
            title=spec.title,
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
        err_msg = "当前未连接或未加载任何 Utatan 工程，请先在主工作台打开或新建工程"
        return {"ok": False, "tool_name": spec.name, "error": err_msg}

    try:
        parsed_args = spec.args_model.model_validate(raw_args)
    except ValidationError as exc:
        err_detail = "; ".join(
            f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors()[:5]
        )
        return {
            "ok": False,
            "tool_name": spec.name,
            "error": f"工具参数校验失败：{err_detail}",
        }

    live_workspace.emit_activity(
        AiEvent(
            type="tool_call_started",
            session_id=eff_ctx.session_id,
            turn_id=eff_ctx.turn_id,
            payload={
                "step_id": step_id,
                "tool_name": spec.name,
                "title": spec.title,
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
                title=spec.title,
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
            title=spec.title,
            summary=f"{spec.title}失败：{err_msg}",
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
