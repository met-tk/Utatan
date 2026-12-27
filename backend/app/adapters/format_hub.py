"""Multi-format project I/O hub combining LibreSVIP (40+ plugins), mido (Cubase MIDI), and Japanese post-processors."""

from __future__ import annotations

import json
import tempfile
import uuid
from pathlib import Path
from typing import Any, Optional

import mido
from libresvip.extension.manager import plugin_manager
from libresvip.model.base import (
    Note as SvipNote,
    Project as SvipProject,
    SingingTrack as SvipSingingTrack,
    SongTempo as SvipSongTempo,
    TimeSignature as SvipTimeSignature,
)

from app.adapters.in_place_patcher import (
    ensure_vpr_japanese_phonemes,
    ensure_vsqx_japanese_phonemes,
    patch_ccs_bytes,
)
from app.core.models import (
    EngineType,
    KanaProject,
    NoteItem,
    TempoPoint,
    TimeSignaturePoint,
    TrackItem,
    VocalRulesConfig,
)
from app.core.security import (
    MAX_UPLOAD_BYTES,
    assert_safe_xml_bytes,
    sanitize_filename_stem,
    validate_zip_bytes_safe,
)
from app.japanese.aligner import auto_detect_structure
from app.japanese.phonemes import resolve_vocaloid_phoneme, slur_symbol_for_engine

STANDARD_TPB = 480

# Map Utatan EngineType -> (libresvip plugin id, file extension, display tag)
ENGINE_FORMAT_MAP: dict[EngineType, dict[str, str]] = {
    EngineType.V4: {"plugin": "vsqx", "ext": ".vsqx", "tag": "V4"},
    EngineType.V6: {"plugin": "vpr", "ext": ".vpr", "tag": "V6"},
    EngineType.CEVIO: {"plugin": "ccs", "ext": ".ccs", "tag": "CeVIO"},
    EngineType.SYNTHV: {"plugin": "svp", "ext": ".svp", "tag": "SV"},
    EngineType.VOISONA: {"plugin": "tssln", "ext": ".tssln", "tag": "VoiSona"},
    EngineType.OPENUTAU: {"plugin": "ustx", "ext": ".ustx", "tag": "OpenUtau"},
    EngineType.UTAU: {"plugin": "ust", "ext": ".ust", "tag": "UTAU"},
    EngineType.ACE: {"plugin": "acep", "ext": ".acep", "tag": "ACE"},
    EngineType.DIFFSINGER: {"plugin": "ds", "ext": ".ds", "tag": "DS"},
    EngineType.MIDI: {"plugin": "mid", "ext": ".mid", "tag": "MIDI"},
    EngineType.MUSICXML: {"plugin": "musicxml", "ext": ".musicxml", "tag": "XML"},
}

EXT_TO_PLUGIN: dict[str, str] = {
    ".vsqx": "vsqx",
    ".vpr": "vpr",
    ".vprx": "vprx",
    ".vsq": "vsq",
    ".ccs": "ccs",
    ".svp": "svp",
    ".s5p": "s5p",
    ".tssln": "tssln",
    ".ustx": "ustx",
    ".ust": "ust",
    ".acep": "acep",
    ".ds": "ds",
    ".dspx": "dspx",
    ".tlp": "tlp",
    ".ufdata": "ufdata",
    ".musicxml": "musicxml",
    ".xml": "musicxml",
    ".mid": "mid",
    ".midi": "mid",
    ".ppsf": "ppsf",
    ".svip": "svip",
}

IN_PLACE_PATCHABLE_EXTS = {".vsqx", ".vpr", ".ccs", ".svp"}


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
                "available": plugin is not None,
                "in_place_patch": meta["ext"] in IN_PLACE_PATCHABLE_EXTS,
            }
        )
    return result


def _guess_engine_from_ext(ext: str) -> EngineType:
    mapping = {
        ".vsqx": EngineType.V4,
        ".vpr": EngineType.V6,
        ".ccs": EngineType.CEVIO,
        ".svp": EngineType.SYNTHV,
        ".tssln": EngineType.VOISONA,
        ".ustx": EngineType.OPENUTAU,
        ".ust": EngineType.UTAU,
        ".acep": EngineType.ACE,
        ".ds": EngineType.DIFFSINGER,
        ".musicxml": EngineType.MUSICXML,
    }
    return mapping.get(ext.lower(), EngineType.V4)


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

    # First pass: collect global tempo and time signature events across all tracks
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

    # Second pass: extract note tracks and lyrics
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
            # Prevent monophonic overlap on consecutive vocal notes (trim earlier note neatly)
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
        active_track_index=0,
        rules=VocalRulesConfig(target_engine=EngineType.V4),
    )


def import_project_from_bytes(
    filename: str,
    content: bytes,
    source_path: Optional[str] = None,
) -> KanaProject:
    """Import any supported project file (.mid, .vsqx, .vpr, .ccs, .svp, .utatan, .kroll, etc.) into KanaProject."""
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("Project file exceeds maximum allowed size")

    p = Path(filename)
    ext = p.suffix.lower()
    stem = sanitize_filename_stem(p.stem, fallback="Untitled")

    if ext in (".utatan", ".kroll"):
        data = json.loads(content.decode("utf-8"))
        proj = KanaProject.model_validate(data)
        # Never trust embedded local filesystem paths from an imported draft
        proj.source_path = None
        proj.can_in_place_patch = False
        return proj

    if ext not in (".mid", ".midi") and ext not in EXT_TO_PLUGIN:
        raise ValueError(f"Unsupported project format: {ext}")

    # Pre-validate XML / ZIP containers before handing off to downstream parsers
    if ext in (".vsqx", ".ccs", ".musicxml", ".xml", ".tssln"):
        assert_safe_xml_bytes(content)
    elif ext in (".vpr", ".vprx", ".ppsf"):
        validate_zip_bytes_safe(content)

    with tempfile.TemporaryDirectory() as td:
        tmp_file = Path(td) / f"input{ext}"
        tmp_file.write_bytes(content)

        if ext in (".mid", ".midi"):
            return _import_midi_with_mido(tmp_file, name=stem, source_path=source_path)

        plugin_id = EXT_TO_PLUGIN[ext]
        plugin = plugin_manager.get_plugin("svs", plugin_id)
        if plugin is None:
            raise RuntimeError(f"LibreSVIP plugin not available for format: {plugin_id}")

        svip_proj: SvipProject = plugin.load(tmp_file, {})

    tempos = [
        TempoPoint(position=int(t.position), bpm=float(t.bpm))
        for t in (svip_proj.song_tempo_list or [])
    ] or [TempoPoint(position=0, bpm=120.0)]

    time_sigs = [
        TimeSignaturePoint(
            bar_index=int(ts.bar_index),
            numerator=int(ts.numerator),
            denominator=int(ts.denominator),
        )
        for ts in (svip_proj.time_signature_list or [])
    ] or [TimeSignaturePoint(bar_index=0, numerator=4, denominator=4)]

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
                        start_pos=int(n.start_pos),
                        length=max(15, int(n.length)),
                        original_length=max(15, int(n.length)),
                        key_number=int(n.key_number),
                        lyric=lyr,
                        phoneme=n.pronunciation or None,
                        is_slur=is_slur,
                        source_track_index=singing_idx,
                        source_part_index=0,
                        source_note_index=n_idx,
                    )
                )
            note_items.sort(key=lambda x: (x.start_pos, x.key_number))
            raw_lyr = "".join(
                (n.lyric if not n.is_slur else "-") for n in note_items if n.lyric
            )
            secs, sls = auto_detect_structure(note_items, preserve_lyrics=True)
            tracks.append(
                TrackItem(
                    id=f"trk_{singing_idx}",
                    index=singing_idx,
                    name=trk.title or f"Vocal {singing_idx + 1}",
                    track_type="singing",
                    notes=note_items,
                    sections=secs,
                    slots=sls,
                    raw_lyric_text=raw_lyr,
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
        active_track_index=0,
        rules=VocalRulesConfig(target_engine=detected_engine),
    )


def _export_midi_with_mido(project: KanaProject) -> bytes:
    """Export KanaProject as clean Standard MIDI Type 1 with UTF-8 lyric meta events."""
    mid = mido.MidiFile(type=1, ticks_per_beat=STANDARD_TPB, charset="utf-8")

    # Conductor track for tempo & time signatures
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

    import io

    buf = io.BytesIO()
    mid.save(file=buf)
    return buf.getvalue()


def _build_svip_project(project: KanaProject, target_engine: EngineType) -> SvipProject:
    """Convert KanaProject into a LibreSVIP Project tailored for target_engine."""
    slur_sym = slur_symbol_for_engine(target_engine)
    is_vocaloid = target_engine in (EngineType.V4, EngineType.V6)

    svip_tracks: list[SvipSingingTrack] = []
    for trk in project.tracks:
        svip_notes: list[SvipNote] = []
        prev_lyric: Optional[str] = None
        for note in sorted(trk.notes, key=lambda n: (n.start_pos, n.key_number)):
            lyr = slur_sym if note.is_slur else (note.lyric or "あ")
            pron: Optional[str] = None
            if is_vocaloid:
                pron = note.phoneme or resolve_vocaloid_phoneme(lyr, prev_lyric=prev_lyric)
            elif target_engine == EngineType.SYNTHV and lyr == "っ":
                pron = "cl"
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
        svip_tracks.append(SvipSingingTrack(title=trk.name or "Vocal", note_list=svip_notes))

    tempos = [
        SvipSongTempo(position=max(0, int(t.position)), bpm=float(t.bpm))
        for t in project.tempos
    ] or [SvipSongTempo(position=0, bpm=120.0)]

    time_sigs = [
        SvipTimeSignature(
            bar_index=max(0, int(ts.bar_index)),
            numerator=int(ts.numerator),
            denominator=int(ts.denominator),
        )
        for ts in project.time_signatures
    ] or [SvipTimeSignature(bar_index=0, numerator=4, denominator=4)]

    return SvipProject(
        song_tempo_list=tempos,
        time_signature_list=time_sigs,
        track_list=svip_tracks,
    )


def _japanese_output_options(target_engine: EngineType) -> dict[str, Any]:
    """Return Japanese-first export options for each LibreSVIP plugin."""
    if target_engine == EngineType.V4:
        return {
            "vsqx_version": 4,
            "pretty_xml": True,
            "default_lang_id": 0,  # Japanese
            "default_singer_name": "MIKU_V4X_Original_EVEC",
        }
    if target_engine == EngineType.V6:
        return {
            "is_ai_singer": True,
            "default_lang_id": 0,  # Japanese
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
    return {}


def export_project_to_bytes(project: KanaProject, target_engine: EngineType) -> tuple[bytes, str]:
    """
    Export KanaProject to the target engine's native format.
    Returns (file_bytes, suggested_filename).
    """
    meta = ENGINE_FORMAT_MAP[target_engine]
    safe_stem = sanitize_filename_stem(project.name, fallback="Untitled")
    out_filename = f"{safe_stem}{meta['ext']}"

    if target_engine == EngineType.MIDI:
        return _export_midi_with_mido(project), out_filename

    plugin = plugin_manager.get_plugin("svs", meta["plugin"])
    if plugin is None:
        raise RuntimeError(f"Export plugin unavailable for {target_engine.value}")

    svip_proj = _build_svip_project(project, target_engine)
    options = _japanese_output_options(target_engine)

    with tempfile.TemporaryDirectory() as td:
        # Fixed safe temp filename; never concatenate untrusted project.name into disk paths
        out_path = Path(td) / f"export{meta['ext']}"
        plugin.dump(out_path, svip_proj, options)
        raw = out_path.read_bytes()

    # Post-process Japanese X-SAMPA phonemes & Slur tags for guaranteed engine fidelity
    if target_engine == EngineType.V4:
        for idx, trk in enumerate(project.tracks):
            raw = ensure_vsqx_japanese_phonemes(raw, trk.notes, track_index=idx, sync_geometry=False)
    elif target_engine == EngineType.V6:
        for idx, trk in enumerate(project.tracks):
            raw = ensure_vpr_japanese_phonemes(raw, trk.notes, track_index=idx, sync_geometry=False)
    elif target_engine == EngineType.CEVIO:
        for idx, trk in enumerate(project.tracks):
            raw = patch_ccs_bytes(raw, trk.notes, track_index=idx, sync_geometry=False)

    return raw, out_filename


def create_demo_project() -> KanaProject:
    """
    Create a 2-section, 4-phrase-slot Japanese J-Pop melody demo project.
    Phrases 01-03 showcase filled structured Japanese lyrics; Phrase 04 is intentionally
    pre-allocated as an empty slot to immediately demonstrate slot-based workflow.
    """
    # Section I (Verse): Phrase 01 (10 notes) + Phrase 02 (11 notes)
    # Section II (Chorus): Phrase 03 (9 notes) + Phrase 04 (8 notes, pre-allocated blank slot)
    melody = [
        # Phrase 01: 10 notes -> "今日は空へ行くよずっと" (きょ う わ そ ら え い く よ ず[っ] と -> 11 w/o sokuon trim, 10 w/ V4 trim)
        (480, 240, 64, 86),    # E4
        (720, 240, 67, 84),    # G4
        (960, 240, 69, 88),    # A4
        (1200, 240, 72, 96),   # C5
        (1440, 480, 71, 92),   # B4
        (1920, 240, 69, 86),   # A4
        (2160, 240, 67, 84),   # G4
        (2400, 480, 64, 82),   # E4
        (2880, 240, 62, 78),   # D4
        (3120, 240, 64, 84),   # E4
        (3360, 480, 67, 92),   # G4  (11 notes)
        # Phrase rest gap (3840 -> 4320 = 480 ticks)
        # Phrase 02: 11 notes -> "運命(さだめ)の扉開けてー"
        (4320, 240, 69, 88),   # A4
        (4560, 240, 71, 90),   # B4
        (4800, 240, 72, 96),   # C5
        (5040, 240, 74, 98),   # D5
        (5280, 480, 76, 104),  # E5
        (5760, 240, 74, 94),   # D5
        (6000, 240, 72, 90),   # C5
        (6240, 240, 71, 88),   # B4
        (6480, 240, 69, 84),   # A4
        (6720, 480, 71, 92),   # B4
        (7200, 720, 72, 98),   # C5  (11 notes)
        # Section rest gap (7920 -> 9600 = 1680 ticks -> auto Section II)
        # Phrase 03: 9 notes -> "光る星を追いかけー"
        (9600, 240, 72, 96),   # C5
        (9840, 240, 74, 100),  # D5
        (10080, 240, 76, 106), # E5
        (10320, 480, 79, 112), # G5
        (10800, 240, 76, 102), # E5
        (11040, 240, 74, 96),  # D5
        (11280, 240, 72, 94),  # C5
        (11520, 480, 74, 100), # D5
        (12000, 720, 76, 108), # E5  (9 notes)
        # Phrase rest gap (12720 -> 13440 = 720 ticks)
        # Phrase 04: 8 notes -> Pre-allocated EMPTY slot waiting for user lyrics!
        (13440, 240, 76, 100), # E5
        (13680, 240, 74, 96),  # D5
        (13920, 240, 72, 94),  # C5
        (14160, 240, 71, 90),  # B4
        (14400, 480, 69, 92),  # A4
        (14880, 240, 71, 94),  # B4
        (15120, 240, 72, 98),  # C5
        (15360, 960, 72, 104), # C5  (8 notes)
    ]
    notes = [
        NoteItem(
            id=f"demo_n_{i}",
            start_pos=pos,
            length=dur,
            original_length=dur,
            key_number=pitch,
            velocity=vel,
        )
        for i, (pos, dur, pitch, vel) in enumerate(melody)
    ]
    sections, slots = auto_detect_structure(notes, phrase_gap_ticks=360, section_gap_ticks=1200, preserve_lyrics=False)
    preset_lyrics = [
        "今日は空へ行くよずっと",
        "運命(さだめ)の扉開けてー",
        "光る星を追うー",
        "",  # Intentionally empty pre-allocated slot!
    ]
    for sl, text in zip(slots, preset_lyrics):
        sl.lyric_text = text

    return KanaProject(
        project_id=uuid.uuid4().hex[:12],
        name="Demo_Melody",
        source_format="mid",
        can_in_place_patch=False,
        ticks_per_beat=STANDARD_TPB,
        tempos=[TempoPoint(position=0, bpm=128.0)],
        time_signatures=[TimeSignaturePoint(bar_index=0, numerator=4, denominator=4)],
        tracks=[
            TrackItem(
                id="trk_0",
                index=0,
                name="Lead Vocal",
                track_type="singing",
                notes=notes,
                sections=sections,
                slots=slots,
                raw_lyric_text="\n".join(t for t in preset_lyrics if t),
            )
        ],
        active_track_index=0,
        rules=VocalRulesConfig(target_engine=EngineType.V4),
    )
