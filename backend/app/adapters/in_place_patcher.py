"""Lossless in-place patchers for VSQX, VPR, CCS, and SVP project files."""

from __future__ import annotations

import io
import json
import os
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Optional

from lxml import etree

from app.core.models import NoteItem, TrackItem
from app.core.security import (
    MAX_UPLOAD_BYTES,
    MAX_ZIP_ENTRIES,
    MAX_ZIP_ENTRY_BYTES,
    MAX_ZIP_TOTAL_BYTES,
    assert_safe_zip_entry_name,
    parse_safe_xml,
    read_zip_entry_limited,
)
from app.i18n import t
from app.japanese.phonemes import resolve_vocaloid_phoneme

SVP_BLICKS_PER_TICK = 1_470_000  # 705,600,000 blicks per beat / 480 ticks per beat
CCS_TICK_RATIO = 2               # CeVIO uses 960 ticks per beat vs standard 480


def atomic_write_bytes(target: Path, data: bytes) -> None:
    """Atomically write bytes to target via same-directory temp file + fsync + os.replace."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=".utatan_tmp_")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _find_child(elem: etree._Element, name: str) -> Optional[etree._Element]:
    for child in elem:
        if isinstance(child.tag, str) and _local_name(child.tag) == name:
            return child
    return None


def _find_children(elem: etree._Element, name: str) -> list[etree._Element]:
    return [c for c in elem if isinstance(c.tag, str) and _local_name(c.tag) == name]


def _make_tag_like(sibling_or_parent: etree._Element, local: str) -> str:
    tag = sibling_or_parent.tag
    if isinstance(tag, str) and tag.startswith("{") and "}" in tag:
        ns = tag.split("}", 1)[0] + "}"
        return f"{ns}{local}"
    return local


def _midi_to_cevio_pitch(midi_key: int) -> tuple[int, int]:
    """Convert MIDI note number (C4=60) to CeVIO (PitchStep 0..11, PitchOctave)."""
    octave = (midi_key // 12) - 1
    step = midi_key % 12
    return step, octave


_PATCHER_XML_ENC_RE = re.compile(r'(<\?xml\b[^?]*?encoding\s*=\s*["\'])[^"\']+(["\'])', re.IGNORECASE)


def _normalize_xml_bytes_utf8(raw: bytes) -> bytes:
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = _PATCHER_XML_ENC_RE.sub(r'\1UTF-8\2', raw.decode("utf-16"), count=1)
        return text.encode("utf-8")
    head = raw[:256].decode("ascii", errors="ignore")
    m = re.search(r'<\?xml\b[^?]*?encoding\s*=\s*["\']([^"\']+)["\']', head, re.IGNORECASE)
    if m and m.group(1).strip().lower() not in ("utf-8", "utf8"):
        try:
            text = _PATCHER_XML_ENC_RE.sub(r'\1UTF-8\2', raw.decode(m.group(1).strip()), count=1)
            return text.encode("utf-8")
        except (LookupError, UnicodeDecodeError):
            pass
    try:
        raw.decode("utf-8")
        return raw
    except UnicodeDecodeError:
        for enc in ("cp932", "shift_jis", "gb18030"):
            try:
                text = _PATCHER_XML_ENC_RE.sub(r'\1UTF-8\2', raw.decode(enc), count=1)
                return text.encode("utf-8")
            except UnicodeDecodeError:
                continue
        return raw


def ensure_vsqx_japanese_phonemes(
    xml_bytes: bytes,
    notes: list[NoteItem],
    track_index: int = 0,
    sync_geometry: bool = False,
    strict: bool = False,
    pre_measure_ticks: int = 0,
) -> bytes:
    """
    In-place patch a VOCALOID 3/4 .vsqx XML document.
    Preserves all <cc>, <pStyle>, <nStyle>, <mixer>, <masterTrack>, and <wavPart> nodes intact.
    """
    if track_index < 0:
        raise ValueError(t("formats.patch.negative_track_index"))

    root = parse_safe_xml(_normalize_xml_bytes_utf8(xml_bytes), strip_cdata=False)
    root_name = _local_name(root.tag)
    is_vsq4 = root_name == "vsq4"

    part_tag = "vsPart" if is_vsq4 else "musicalPart"
    pos_tag = "t" if is_vsq4 else "posTick"
    dur_tag = "dur" if is_vsq4 else "durTick"
    pitch_tag = "n" if is_vsq4 else "noteNum"
    lyric_tag = "y" if is_vsq4 else "lyric"
    phoneme_tag = "p" if is_vsq4 else "phnms"

    vs_tracks = _find_children(root, "vsTrack")
    if not vs_tracks or track_index >= len(vs_tracks):
        if strict:
            raise ValueError(t("formats.patch.vsqx_track_not_found", track_index=track_index))
        return xml_bytes

    target_track = vs_tracks[track_index]
    parts = _find_children(target_track, part_tag)
    if not parts:
        if strict:
            raise ValueError(t("formats.patch.vsqx_no_parts", track_index=track_index))
        return xml_bytes

    # Ensure Japanese bank select (bs=0) on singer definitions when Chinese default (4)
    for part in parts:
        for singer in _find_children(part, "singer"):
            bs_el = _find_child(singer, "bs")
            if bs_el is not None and bs_el.text and bs_el.text.strip() == "4":
                bs_el.text = "0"

    xml_notes: list[tuple[etree._Element, etree._Element, int, int, int]] = []
    for p_idx, part in enumerate(parts):
        part_pos_el = _find_child(part, pos_tag)
        part_pos = int(part_pos_el.text) if part_pos_el is not None and part_pos_el.text else 0
        for n_idx, note_el in enumerate(_find_children(part, "note")):
            xml_notes.append((part, note_el, p_idx, n_idx, part_pos))

    if strict and not xml_notes:
        raise ValueError(t("formats.patch.vsqx_no_notes"))

    sorted_notes = sorted(notes, key=lambda n: (n.start_pos, n.key_number))

    matched_pairs: list[tuple[etree._Element, int, NoteItem]] = []
    if len(xml_notes) == len(sorted_notes):
        for (_, note_el, _, _, part_pos), note in zip(xml_notes, sorted_notes):
            matched_pairs.append((note_el, part_pos, note))
    else:
        by_source: dict[tuple[int, int], tuple[etree._Element, int]] = {
            (p_idx, n_idx): (note_el, part_pos) for (_, note_el, p_idx, n_idx, part_pos) in xml_notes
        }
        for i, note in enumerate(sorted_notes):
            if note.source_part_index is not None and note.source_note_index is not None:
                found = by_source.get((note.source_part_index, note.source_note_index))
                if found:
                    matched_pairs.append((found[0], found[1], note))
                    continue
            if i < len(xml_notes):
                matched_pairs.append((xml_notes[i][1], xml_notes[i][4], note))

    prev_lyric: Optional[str] = None
    for note_el, part_pos, note in matched_pairs:
        lyric_val = "-" if note.is_slur else (note.lyric or "あ")
        phoneme_val = note.phoneme or resolve_vocaloid_phoneme(lyric_val, prev_lyric=prev_lyric)

        y_el = _find_child(note_el, lyric_tag)
        if y_el is None:
            y_el = etree.SubElement(note_el, _make_tag_like(note_el, lyric_tag))
        y_el.text = etree.CDATA(lyric_val)

        p_el = _find_child(note_el, phoneme_tag)
        if p_el is None:
            p_el = etree.SubElement(note_el, _make_tag_like(note_el, phoneme_tag))
        p_el.text = etree.CDATA(phoneme_val)
        if "lock" in p_el.attrib:
            del p_el.attrib["lock"]

        if sync_geometry:
            rel_pos = max(0, (note.start_pos + pre_measure_ticks) - part_pos)
            t_el = _find_child(note_el, pos_tag)
            if t_el is not None:
                t_el.text = str(rel_pos)
            dur_el = _find_child(note_el, dur_tag)
            if dur_el is not None:
                dur_el.text = str(max(15, note.length))
            n_el = _find_child(note_el, pitch_tag)
            if n_el is not None:
                n_el.text = str(note.key_number)
            v_el = _find_child(note_el, "v" if is_vsq4 else "velocity")
            if v_el is not None:
                v_el.text = str(max(1, min(127, note.velocity)))

        if not note.is_slur:
            prev_lyric = lyric_val

    return etree.tostring(root, encoding="UTF-8", xml_declaration=True, pretty_print=False)


def ensure_vpr_japanese_phonemes(
    vpr_bytes: bytes,
    notes: list[NoteItem],
    track_index: int = 0,
    sync_geometry: bool = False,
    strict: bool = False,
) -> bytes:
    """
    In-place patch a VOCALOID 5/6 .vpr ZIP archive.
    Defends against ZIP bombs / Zip Slip and preserves all embedded audio, controllers, and AI data.
    """
    if track_index < 0:
        raise ValueError(t("formats.patch.negative_track_index"))

    src_buf = io.BytesIO(vpr_bytes)
    out_buf = io.BytesIO()

    with zipfile.ZipFile(src_buf, "r") as zin:
        infos = zin.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ValueError(t("formats.vpr.too_many_entries"))
        seq_info = None
        for info in infos:
            assert_safe_zip_entry_name(info.filename)
            if info.filename.lower().endswith("sequence.json"):
                seq_info = info

        if seq_info is None:
            if strict:
                raise ValueError(t("formats.vpr.missing_sequence"))
            return vpr_bytes

        seq_raw = read_zip_entry_limited(zin, seq_info, MAX_ZIP_ENTRY_BYTES)
        seq_data = json.loads(seq_raw.decode("utf-8"))
        tracks = seq_data.get("tracks", [])
        vocal_tracks = [t for t in tracks if t.get("type", 0) != 1]
        if not vocal_tracks or track_index >= len(vocal_tracks):
            if strict:
                raise ValueError(t("formats.patch.vpr_track_not_found", track_index=track_index))
            return vpr_bytes

        target_track = vocal_tracks[track_index]
        parts = target_track.get("parts", [])
        vpr_notes: list[tuple[dict, int, int, int]] = []
        for p_idx, part in enumerate(parts):
            part_pos = int(part.get("pos", 0))
            for n_idx, n_obj in enumerate(part.get("notes", [])):
                vpr_notes.append((n_obj, p_idx, n_idx, part_pos))

        if strict and not vpr_notes:
            raise ValueError(t("formats.patch.vpr_no_notes"))

        sorted_notes = sorted(notes, key=lambda n: (n.start_pos, n.key_number))
        matched: list[tuple[dict, int, NoteItem]] = []
        if len(vpr_notes) == len(sorted_notes):
            for (n_obj, _, _, part_pos), note in zip(vpr_notes, sorted_notes):
                matched.append((n_obj, part_pos, note))
        else:
            by_src = {(p_idx, n_idx): (n_obj, part_pos) for n_obj, p_idx, n_idx, part_pos in vpr_notes}
            for i, note in enumerate(sorted_notes):
                if note.source_part_index is not None and note.source_note_index is not None:
                    hit = by_src.get((note.source_part_index, note.source_note_index))
                    if hit:
                        matched.append((hit[0], hit[1], note))
                        continue
                if i < len(vpr_notes):
                    matched.append((vpr_notes[i][0], vpr_notes[i][3], note))

        prev_lyric: Optional[str] = None
        for n_obj, part_pos, note in matched:
            lyric_val = "-" if note.is_slur else (note.lyric or "あ")
            phoneme_val = note.phoneme or resolve_vocaloid_phoneme(lyric_val, prev_lyric=prev_lyric)
            n_obj["lyric"] = lyric_val
            n_obj["phoneme"] = phoneme_val
            n_obj["langID"] = 0
            n_obj["isProtected"] = False
            if sync_geometry:
                n_obj["pos"] = max(0, note.start_pos - part_pos)
                n_obj["duration"] = max(15, note.length)
                n_obj["number"] = note.key_number
                n_obj["velocity"] = max(1, min(127, note.velocity))
            if not note.is_slur:
                prev_lyric = lyric_val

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


def patch_ccs_bytes(
    ccs_bytes: bytes,
    notes: list[NoteItem],
    track_index: int = 0,
    sync_geometry: bool = False,
    strict: bool = False,
) -> bytes:
    """
    In-place patch a CeVIO AI / CeVIO Creative Studio .ccs XML project.
    Preserves all Talk tracks, <Parameter> pitch/volume/tone curves, cast settings, and groups.
    """
    if track_index < 0:
        raise ValueError(t("formats.patch.negative_track_index"))

    root = parse_safe_xml(ccs_bytes, strip_cdata=False)

    song_units = [
        u for u in root.xpath(".//*[local-name()='Unit']")
        if u.attrib.get("Category") == "SingerSong"
    ]
    if not song_units or track_index >= len(song_units):
        if strict:
            raise ValueError(t("formats.patch.ccs_unit_not_found", track_index=track_index))
        return ccs_bytes

    unit = song_units[track_index]
    score_nodes = unit.xpath(".//*[local-name()='Song']/*[local-name()='Score']")
    if not score_nodes:
        if strict:
            raise ValueError(t("formats.patch.ccs_missing_score", track_index=track_index))
        return ccs_bytes
    score_el = score_nodes[0]
    ccs_notes = [c for c in score_el if isinstance(c.tag, str) and _local_name(c.tag) == "Note"]
    if strict and not ccs_notes:
        raise ValueError(t("formats.patch.ccs_no_notes"))

    sorted_notes = sorted(notes, key=lambda n: (n.start_pos, n.key_number))
    count = min(len(ccs_notes), len(sorted_notes))

    for i in range(count):
        n_el = ccs_notes[i]
        note = sorted_notes[i]
        lyric_val = "ー" if note.is_slur else (note.lyric or "あ")
        n_el.attrib["Lyric"] = lyric_val

        if note.phoneme:
            n_el.attrib["Phonetic"] = note.phoneme
        elif "Phonetic" in n_el.attrib:
            del n_el.attrib["Phonetic"]

        next_is_slur = (i + 1 < count) and sorted_notes[i + 1].is_slur
        if not note.is_slur and next_is_slur:
            n_el.attrib["SlurStart"] = "true"
            n_el.attrib.pop("SlurStop", None)
        elif note.is_slur and not next_is_slur:
            n_el.attrib["SlurStop"] = "true"
            n_el.attrib.pop("SlurStart", None)
        elif note.is_slur and next_is_slur:
            n_el.attrib.pop("SlurStart", None)
            n_el.attrib.pop("SlurStop", None)
        else:
            n_el.attrib.pop("SlurStart", None)
            n_el.attrib.pop("SlurStop", None)

        if sync_geometry:
            step, octave = _midi_to_cevio_pitch(note.key_number)
            n_el.attrib["Clock"] = str(max(0, note.start_pos * CCS_TICK_RATIO))
            n_el.attrib["Duration"] = str(max(30, note.length * CCS_TICK_RATIO))
            n_el.attrib["PitchStep"] = str(step)
            n_el.attrib["PitchOctave"] = str(octave)

    return etree.tostring(root, encoding="UTF-8", xml_declaration=True, pretty_print=False)


def patch_svp_bytes(
    svp_bytes: bytes,
    notes: list[NoteItem],
    track_index: int = 0,
    sync_geometry: bool = False,
    strict: bool = False,
) -> bytes:
    """
    In-place patch a Synthesizer V Studio 1/2 .svp JSON file.
    Preserves trailing NUL byte, AI Vocal Modes, Retakes, parameters, renderConfig, and groups.
    """
    if track_index < 0:
        raise ValueError(t("formats.patch.negative_track_index"))

    has_trailing_nul = svp_bytes.endswith(b"\x00")
    data = json.loads(svp_bytes.rstrip(b"\x00").decode("utf-8"))

    tracks = data.get("tracks", [])
    if not tracks or track_index >= len(tracks):
        if strict:
            raise ValueError(t("formats.patch.svp_track_not_found", track_index=track_index))
        return svp_bytes

    track = tracks[track_index]
    library_map = {g.get("uuid"): g for g in data.get("library", []) if isinstance(g, dict)}

    svp_note_refs: list[tuple[dict, int]] = []
    main_group = track.get("mainGroup")
    if isinstance(main_group, dict):
        for n_obj in main_group.get("notes", []):
            svp_note_refs.append((n_obj, 0))
    for grp_ref in track.get("groups", []):
        grp_uuid = grp_ref.get("groupID")
        blick_offset = int(grp_ref.get("blickOffset", 0))
        grp_obj = library_map.get(grp_uuid)
        if grp_obj:
            for n_obj in grp_obj.get("notes", []):
                svp_note_refs.append((n_obj, blick_offset))

    if strict and not svp_note_refs:
        raise ValueError(t("formats.patch.svp_no_notes"))

    svp_note_refs.sort(key=lambda pair: (int(pair[0].get("onset", 0)) + pair[1], int(pair[0].get("pitch", 60))))
    sorted_notes = sorted(notes, key=lambda n: (n.start_pos, n.key_number))

    count = min(len(svp_note_refs), len(sorted_notes))
    for i in range(count):
        n_obj, blick_offset = svp_note_refs[i]
        note = sorted_notes[i]
        lyric_val = "-" if note.is_slur else (note.lyric or "あ")
        n_obj["lyrics"] = lyric_val
        n_obj["phonemes"] = note.phoneme if note.phoneme else ""
        if sync_geometry:
            n_obj["onset"] = max(0, note.start_pos * SVP_BLICKS_PER_TICK - blick_offset)
            n_obj["duration"] = max(SVP_BLICKS_PER_TICK * 15, note.length * SVP_BLICKS_PER_TICK)
            n_obj["pitch"] = note.key_number

    out = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if has_trailing_nul:
        out += b"\x00"
    return out


def apply_in_place_patch_tracks(
    source_path: Path,
    tracks: list[TrackItem],
    sync_geometry: bool = False,
    create_backup: bool = True,
    pre_measure_ticks: int = 0,
) -> tuple[Path, Optional[Path]]:
    """
    Losslessly patch ALL singing tracks in an existing multi-track VSQX / VPR / CCS / SVP file on disk.
    Creates at most one pristine original .bak backup and writes atomically.
    """
    if not source_path.is_file():
        raise FileNotFoundError(t("formats.patch.source_file_not_found", path=str(source_path)))

    ext = source_path.suffix.lower()
    if ext not in (".vsqx", ".vpr", ".ccs", ".svp"):
        raise ValueError(t("formats.patch.unsupported_ext", ext=ext))

    if source_path.stat().st_size > MAX_UPLOAD_BYTES:
        raise ValueError(t("formats.patch.source_too_large"))

    raw_bytes = source_path.read_bytes()
    patched = raw_bytes
    matched_tracks = 0

    for idx, trk in enumerate(tracks):
        if trk.track_type != "singing" or not trk.notes:
            continue
        t_idx = trk.index if trk.index >= 0 else idx
        try:
            if ext == ".vsqx":
                patched = ensure_vsqx_japanese_phonemes(
                    patched,
                    trk.notes,
                    track_index=t_idx,
                    sync_geometry=sync_geometry,
                    strict=True,
                    pre_measure_ticks=pre_measure_ticks,
                )
            elif ext == ".vpr":
                patched = ensure_vpr_japanese_phonemes(
                    patched, trk.notes, track_index=t_idx, sync_geometry=sync_geometry, strict=True
                )
            elif ext == ".ccs":
                patched = patch_ccs_bytes(
                    patched, trk.notes, track_index=t_idx, sync_geometry=sync_geometry, strict=True
                )
            else:
                patched = patch_svp_bytes(
                    patched, trk.notes, track_index=t_idx, sync_geometry=sync_geometry, strict=True
                )
            matched_tracks += 1
        except ValueError:
            continue

    if matched_tracks == 0:
        raise ValueError(t("formats.patch.no_matching_tracks"))

    backup_path: Optional[Path] = None
    if create_backup:
        backup_path = source_path.with_suffix(source_path.suffix + ".bak")
        if not backup_path.exists():
            atomic_write_bytes(backup_path, raw_bytes)

    atomic_write_bytes(source_path, patched)
    return source_path, backup_path


def apply_in_place_patch(
    source_path: Path,
    notes: list[NoteItem],
    track_index: int = 0,
    sync_geometry: bool = False,
    create_backup: bool = True,
    pre_measure_ticks: int = 0,
) -> tuple[Path, Optional[Path]]:
    """
    Losslessly patch an existing VSQX / VPR / CCS / SVP file on disk.
    1. Validates & patches completely in memory BEFORE touching disk.
    2. Preserves the pristine original .bak on repeated saves (never overwrites existing .bak).
    3. Replaces target atomically.
    """
    if not source_path.is_file():
        raise FileNotFoundError(t("formats.patch.source_file_not_found", path=str(source_path)))

    ext = source_path.suffix.lower()
    if ext not in (".vsqx", ".vpr", ".ccs", ".svp"):
        raise ValueError(t("formats.patch.unsupported_ext", ext=ext))

    if source_path.stat().st_size > MAX_UPLOAD_BYTES:
        raise ValueError(t("formats.patch.source_too_large"))

    raw_bytes = source_path.read_bytes()

    if ext == ".vsqx":
        patched = ensure_vsqx_japanese_phonemes(
            raw_bytes,
            notes,
            track_index=track_index,
            sync_geometry=sync_geometry,
            strict=True,
            pre_measure_ticks=pre_measure_ticks,
        )
    elif ext == ".vpr":
        patched = ensure_vpr_japanese_phonemes(
            raw_bytes, notes, track_index=track_index, sync_geometry=sync_geometry, strict=True
        )
    elif ext == ".ccs":
        patched = patch_ccs_bytes(
            raw_bytes, notes, track_index=track_index, sync_geometry=sync_geometry, strict=True
        )
    else:
        patched = patch_svp_bytes(
            raw_bytes, notes, track_index=track_index, sync_geometry=sync_geometry, strict=True
        )

    backup_path: Optional[Path] = None
    if create_backup:
        backup_path = source_path.with_suffix(source_path.suffix + ".bak")
        # Preserve the original unpatched backup across consecutive saves
        if not backup_path.exists():
            atomic_write_bytes(backup_path, raw_bytes)

    atomic_write_bytes(source_path, patched)
    return source_path, backup_path
