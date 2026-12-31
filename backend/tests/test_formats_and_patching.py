"""Tests for Cubase MIDI import, multi-engine export round-trips, and lossless in-place patching."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import mido
from lxml import etree

from app.adapters.format_hub import (
    create_empty_project,
    export_project_to_bytes,
    import_project_from_bytes,
)
from app.adapters.in_place_patcher import apply_in_place_patch
from app.core.models import EngineType, NoteItem, SokuonStrategy, VocalRulesConfig
from app.japanese.aligner import align_lyrics_to_notes, auto_detect_structure


def _make_test_vocal_project():
    proj = create_empty_project()
    proj.name = "Test_Vocal"
    notes = [
        NoteItem(id=f"tv_{i}", start_pos=480 + i * 240, length=240, original_length=240, key_number=p, velocity=88)
        for i, p in enumerate([64, 67, 69, 72, 71, 69, 67, 64])
    ]
    secs, slots = auto_detect_structure(notes, phrase_gap_ticks=360, section_gap_ticks=1200, preserve_lyrics=False)
    if slots:
        slots[0].lyric_text = "今日は空へー"
    proj.tracks[0].notes = notes
    proj.tracks[0].sections = secs
    proj.tracks[0].slots = slots
    return proj


def _create_cubase_style_midi(path: Path) -> None:
    """Create a realistic Type-1 multi-track Cubase MIDI file with tempo changes and overlapping tails."""
    mid = mido.MidiFile(type=1, ticks_per_beat=480)

    # Track 0: Conductor track (Tempo + TimeSig)
    t0 = mido.MidiTrack()
    t0.append(mido.MetaMessage("track_name", name="Tempo", time=0))
    t0.append(mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0))
    t0.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(136), time=0))
    t0.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(142), time=1920))
    t0.append(mido.MetaMessage("end_of_track", time=0))
    mid.tracks.append(t0)

    # Track 1: Lead vocal melody with slight Cubase legato overlap
    t1 = mido.MidiTrack()
    t1.append(mido.MetaMessage("track_name", name="Lead_Melody", time=0))
    pitches = [64, 67, 69, 71, 72, 71, 69, 67]
    # Write notes sequentially
    for i, pitch in enumerate(pitches):
        delta = 480 if i == 0 else 0
        t1.append(mido.Message("note_on", note=pitch, velocity=90, time=delta))
        t1.append(mido.Message("note_off", note=pitch, velocity=0, time=480))
    t1.append(mido.MetaMessage("end_of_track", time=0))
    mid.tracks.append(t1)

    # Track 2: Harmony vocal track
    t2 = mido.MidiTrack()
    t2.append(mido.MetaMessage("track_name", name="Harmony", time=0))
    for i, pitch in enumerate([60, 64, 67, 67]):
        t2.append(mido.Message("note_on", note=pitch, velocity=70, time=480 if i == 0 else 0))
        t2.append(mido.Message("note_off", note=pitch, velocity=0, time=960))
    t2.append(mido.MetaMessage("end_of_track", time=0))
    mid.tracks.append(t2)

    mid.save(str(path))


def test_cubase_midi_import_and_multi_engine_export_roundtrip(tmp_path: Path):
    midi_path = tmp_path / "cubase_song.mid"
    _create_cubase_style_midi(midi_path)

    proj = import_project_from_bytes(midi_path.name, midi_path.read_bytes(), source_path=str(midi_path))
    assert proj.source_format == "mid"
    assert len(proj.tempos) == 2
    assert abs(proj.tempos[0].bpm - 136.0) < 0.2
    assert len(proj.tracks) == 2
    assert proj.tracks[0].name == "Lead_Melody"
    assert len(proj.tracks[0].notes) == 8

    # Align 8-mora Japanese lyrics with a slur (きょ う わ そ ら い く -)
    proj.tracks[0].raw_lyric_text = "今日は空行くー"
    for engine in [
        EngineType.V4,
        EngineType.V6,
        EngineType.CEVIO,
        EngineType.SYNTHV,
        EngineType.VOISONA,
        EngineType.OPENUTAU,
        EngineType.MIDI,
        EngineType.MUSICXML,
    ]:
        proj.rules = VocalRulesConfig(target_engine=engine, sokuon_strategy=SokuonStrategy.NATIVE)
        rep = align_lyrics_to_notes(proj.tracks[0].notes, proj.tracks[0].raw_lyric_text, proj.rules)
        proj.tracks[0].notes = rep.notes

        raw_bytes, filename = export_project_to_bytes(proj, engine)
        assert len(raw_bytes) > 100

        # Verify engine-specific format integrity directly on raw output
        if engine == EngineType.V4:
            xml_text = raw_bytes.decode("utf-8")
            assert "<bs>0</bs>" in xml_text
            assert "<y><![CDATA[きょ]]></y>" in xml_text
            assert "<p><![CDATA[k' o]]></p>" in xml_text
            assert "<p><![CDATA[l a]]></p>" not in xml_text
            assert "<y><![CDATA[-]]></y>" in xml_text
        elif engine == EngineType.V6:
            vpr_file = tmp_path / filename
            vpr_file.write_bytes(raw_bytes)
            with zipfile.ZipFile(vpr_file) as zf:
                seq = json.loads(zf.read("Project/sequence.json").decode("utf-8"))
            vpr_notes = seq["tracks"][0]["parts"][0]["notes"]
            assert vpr_notes[0]["langID"] == 0
            assert vpr_notes[0]["lyric"] == "きょ"
            assert vpr_notes[0]["phoneme"] == "k' o"
            assert vpr_notes[0]["isProtected"] is False
            assert vpr_notes[-1]["lyric"] == "-"
        elif engine == EngineType.CEVIO:
            ccs_text = raw_bytes.decode("utf-8")
            assert 'Lyric="きょ"' in ccs_text
            assert 'Lyric="ー"' in ccs_text
            assert 'SlurStart="true"' in ccs_text
            assert 'SlurStop="true"' in ccs_text
            assert "Phonetic=" not in ccs_text
        elif engine == EngineType.SYNTHV:
            assert raw_bytes.endswith(b"\x00")
            svp = json.loads(raw_bytes.rstrip(b"\x00").decode("utf-8"))
            svp_notes = svp["tracks"][0]["mainGroup"]["notes"]
            assert svp_notes[0]["lyrics"] == "きょ"
            assert svp_notes[-1]["lyrics"] == "-"

        # Round-trip re-import check for all engines
        reimported = import_project_from_bytes(filename, raw_bytes)
        assert len(reimported.tracks) >= 1
        assert len(reimported.tracks[0].notes) == 8


def test_lossless_in_place_patch_preserves_custom_tuning_data(tmp_path: Path):
    base_proj = _make_test_vocal_project()
    trk = base_proj.tracks[0]
    trk.notes = trk.notes[:4]

    # 1. VSQX lossless patch preserves custom <cc> pitch curve & custom <nStyle>
    vsqx_bytes, _ = export_project_to_bytes(base_proj, EngineType.V4)
    root = etree.fromstring(vsqx_bytes)
    vs_part = root.xpath(".//*[local-name()='vsPart']")[0]
    custom_cc = etree.SubElement(vs_part, "{http://www.yamaha.co.jp/vocaloid/schema/vsq4/}cc")
    etree.SubElement(custom_cc, "{http://www.yamaha.co.jp/vocaloid/schema/vsq4/}t").text = "600"
    v_el = etree.SubElement(custom_cc, "{http://www.yamaha.co.jp/vocaloid/schema/vsq4/}v", id="P")
    v_el.text = "2048"
    vsqx_path = tmp_path / "tuned.vsqx"
    vsqx_path.write_bytes(etree.tostring(root, encoding="UTF-8", xml_declaration=True))

    # Re-open and align new lyrics
    opened_v4 = import_project_from_bytes(vsqx_path.name, vsqx_path.read_bytes(), source_path=str(vsqx_path))
    assert opened_v4.can_in_place_patch is True
    rep_v4 = align_lyrics_to_notes(opened_v4.tracks[0].notes, "しゃららー", VocalRulesConfig(target_engine=EngineType.V4))
    patched_path, bak_path = apply_in_place_patch(vsqx_path, rep_v4.notes, track_index=0)
    assert bak_path is not None and bak_path.exists()
    patched_xml = patched_path.read_text(encoding="utf-8")
    assert ">2048<" in patched_xml  # Custom PIT curve preserved!
    assert "<![CDATA[しゃ]]>" in patched_xml
    assert "<![CDATA[S a]]>" in patched_xml

    # 2. VPR lossless patch preserves custom AI controller & extra audio blob in ZIP
    vpr_bytes, _ = export_project_to_bytes(base_proj, EngineType.V6)
    vpr_path = tmp_path / "tuned.vpr"
    # Inject a sentinel audio asset and custom AI controller into VPR
    import io
    out_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(vpr_bytes), "r") as zin, zipfile.ZipFile(out_buf, "w") as zout:
        seq = json.loads(zin.read("Project/sequence.json").decode("utf-8"))
        seq["tracks"][0]["parts"][0]["aiCustomSentinel"] = {"air": 0.77, "breath": 0.42}
        zout.writestr("Project/sequence.json", json.dumps(seq).encode("utf-8"))
        zout.writestr("Project/Audio/guide.wav", b"RIFF_DUMMY_AUDIO")
    vpr_path.write_bytes(out_buf.getvalue())

    rep_v6 = align_lyrics_to_notes(opened_v4.tracks[0].notes, "ふぁいんー", VocalRulesConfig(target_engine=EngineType.V6))
    apply_in_place_patch(vpr_path, rep_v6.notes, track_index=0)
    with zipfile.ZipFile(vpr_path, "r") as zcheck:
        assert zcheck.read("Project/Audio/guide.wav") == b"RIFF_DUMMY_AUDIO"
        seq_after = json.loads(zcheck.read("Project/sequence.json").decode("utf-8"))
        assert seq_after["tracks"][0]["parts"][0]["aiCustomSentinel"]["air"] == 0.77
        assert seq_after["tracks"][0]["parts"][0]["notes"][0]["lyric"] == "ふぁ"
        assert seq_after["tracks"][0]["parts"][0]["notes"][0]["phoneme"] == "p\\ a"

    # 3. CCS lossless patch preserves custom CeVIO <Parameter> pitch points
    ccs_bytes, _ = export_project_to_bytes(base_proj, EngineType.CEVIO)
    ccs_root = etree.fromstring(ccs_bytes)
    param_node = ccs_root.xpath(".//*[local-name()='Parameter']")[0]
    log_f0 = etree.SubElement(param_node, "LogF0")
    etree.SubElement(log_f0, "Data", Index="100", Value="5.4321")
    ccs_path = tmp_path / "tuned.ccs"
    ccs_path.write_bytes(etree.tostring(ccs_root, encoding="UTF-8", xml_declaration=True))

    rep_ccs = align_lyrics_to_notes(opened_v4.tracks[0].notes, "空へー", VocalRulesConfig(target_engine=EngineType.CEVIO))
    apply_in_place_patch(ccs_path, rep_ccs.notes, track_index=0)
    ccs_after = ccs_path.read_text(encoding="utf-8")
    assert 'Value="5.4321"' in ccs_after
    assert 'Lyric="え"' in ccs_after
    assert 'Lyric="ー"' in ccs_after

    # 4. SVP lossless patch preserves SV2 vocalModes, retakes, and trailing NUL byte
    svp_bytes, _ = export_project_to_bytes(base_proj, EngineType.SYNTHV)
    svp_obj = json.loads(svp_bytes.rstrip(b"\x00").decode("utf-8"))
    svp_obj["tracks"][0]["mainGroup"]["vocalModes"] = {"Power": 0.85, "Soft": 0.2}
    svp_obj["tracks"][0]["mainGroup"]["notes"][0]["systemAttributes"] = {"retakeId": 3}
    svp_path = tmp_path / "tuned.svp"
    svp_path.write_bytes(json.dumps(svp_obj).encode("utf-8") + b"\x00")

    rep_sv = align_lyrics_to_notes(opened_v4.tracks[0].notes, "ほしぞら", VocalRulesConfig(target_engine=EngineType.SYNTHV))
    apply_in_place_patch(svp_path, rep_sv.notes, track_index=0)
    svp_raw_after = svp_path.read_bytes()
    assert svp_raw_after.endswith(b"\x00")
    svp_after = json.loads(svp_raw_after.rstrip(b"\x00").decode("utf-8"))
    assert svp_after["tracks"][0]["mainGroup"]["vocalModes"]["Power"] == 0.85
    assert svp_after["tracks"][0]["mainGroup"]["notes"][0]["systemAttributes"]["retakeId"] == 3
    assert svp_after["tracks"][0]["mainGroup"]["notes"][0]["lyrics"] == "ほ"


def test_fault_tolerant_multitrack_vsqx_v3_v4_romaji_and_premeasure_patch(tmp_path: Path):
    from app.adapters.in_place_patcher import apply_in_place_patch_tracks
    from app.japanese.aligner import align_slots_to_notes

    # VSQX 4 WITHOUT xmlns, WITH unknown vendor tags, missing <vsUnit>, preMeasure=1,
    # Track 1 empty, Track 2 & Track 3 populated with Romaji lyrics and custom <cc>.
    quirky_vsq4 = """<?xml version="1.0" encoding="UTF-8"?>
<vsq4>
  <vendorExt foo="bar"/>
  <masterTrack>
    <resolution>480</resolution>
    <preMeasure>1</preMeasure>
    <timeSig><m>0</m><nu>4</nu><de>4</de></timeSig>
    <tempo><t>0</t><v>13200</v></tempo>
  </masterTrack>
  <vsTrack>
    <tNo>0</tNo>
    <name><![CDATA[Empty Guide]]></name>
    <vsPart><t>1920</t><playTime>1920</playTime></vsPart>
  </vsTrack>
  <vsTrack>
    <tNo>1</tNo>
    <name><![CDATA[Lead Vocal]]></name>
    <vsPart>
      <t>1920</t><playTime>3840</playTime>
      <cc><t>240</t><v id="P">4096</v></cc>
      <note><t>0</t><dur>480</dur><n>64</n><v>88</v><y><![CDATA[ha]]></y><p><![CDATA[h a]]></p></note>
      <note><t>480</t><dur>480</dur><n>67</n><v>88</v><y><![CDATA[ru]]></y><p><![CDATA[4 M]]></p></note>
    </vsPart>
  </vsTrack>
  <vsTrack>
    <tNo>2</tNo>
    <name><![CDATA[Harmony]]></name>
    <vsPart>
      <t>1920</t><playTime>3840</playTime>
      <note><t>0</t><dur>480</dur><n>60</n><v>76</v><y><![CDATA[ka]]></y><p><![CDATA[k a]]></p></note>
    </vsPart>
  </vsTrack>
</vsq4>
""".encode("utf-8")

    vsqx_path = tmp_path / "quirky_multi.vsqx"
    vsqx_path.write_bytes(quirky_vsq4)

    proj = import_project_from_bytes(vsqx_path.name, quirky_vsq4, source_path=str(vsqx_path))
    assert len(proj.tracks) == 3
    # Must auto-select Track 2 (index 1) because Track 1 is empty
    assert proj.active_track_index == 1
    assert proj.metadata.get("vsqx_pre_measure_ticks") == 1920
    assert [n.lyric for n in proj.tracks[1].notes] == ["ha", "ru"]
    assert [n.lyric for n in proj.tracks[2].notes] == ["ka"]

    # Slot alignment must preserve space-separated Romaji lyrics cleanly
    rep = align_slots_to_notes(proj.tracks[1].notes, proj.tracks[1].sections, proj.tracks[1].slots, proj.rules)
    assert [n.lyric for n in rep.notes] == ["ha", "ru"]

    # Multi-track in-place patch updates tracks 2 & 3 while preserving custom <cc> and single pristine .bak
    proj.tracks[1].notes[0].lyric = "そ"
    proj.tracks[1].notes[1].lyric = "ら"
    proj.tracks[2].notes[0].lyric = "あ"
    patched_path, bak_path = apply_in_place_patch_tracks(
        vsqx_path,
        proj.tracks,
        sync_geometry=False,
        create_backup=True,
        pre_measure_ticks=int(proj.metadata.get("vsqx_pre_measure_ticks") or 0),
    )
    assert bak_path is not None and bak_path.read_bytes() == quirky_vsq4
    patched_text = patched_path.read_text(encoding="utf-8")
    assert ">4096<" in patched_text
    assert "<![CDATA[そ]]>" in patched_text
    assert "<![CDATA[ら]]>" in patched_text
    assert "<![CDATA[あ]]>" in patched_text

    # VSQX 3 legacy tag names (<vsq3>, <posTick>, <durTick>, <noteNum>, <lyric>, <phnms>)
    vsq3_xml = """<?xml version="1.0" encoding="UTF-8"?>
<vsq3>
  <masterTrack>
    <resolution>480</resolution>
    <preMeasure>1</preMeasure>
    <timeSig><posMes>0</posMes><nume>4</nume><denomi>4</denomi></timeSig>
    <tempo><posTick>0</posTick><bpm>12000</bpm></tempo>
  </masterTrack>
  <vsTrack>
    <vsTrackNo>0</vsTrackNo>
    <trackName><![CDATA[Miku V3]]></trackName>
    <musicalPart>
      <posTick>1920</posTick><playTime>1920</playTime>
      <note><posTick>0</posTick><durTick>480</durTick><noteNum>69</noteNum><velocity>90</velocity><lyric><![CDATA[み]]></lyric><phnms><![CDATA[m' i]]></phnms></note>
      <note><posTick>480</posTick><durTick>480</durTick><noteNum>71</noteNum><velocity>90</velocity><lyric><![CDATA[く]]></lyric><phnms><![CDATA[k M]]></phnms></note>
    </musicalPart>
  </vsTrack>
</vsq3>
""".encode("utf-8")
    proj3 = import_project_from_bytes("legacy_v3.vsqx", vsq3_xml)
    assert len(proj3.tracks) == 1
    assert [n.lyric for n in proj3.tracks[0].notes] == ["み", "く"]


def test_universal_virtual_instrument_formats_roundtrip():
    import pytest
    from app.adapters.format_hub import (
        ENGINE_FORMAT_MAP,
        get_allowed_open_exts,
        list_extended_formats,
    )
    from app.japanese.aligner import align_slots_to_notes

    demo = _make_test_vocal_project()
    rep = align_slots_to_notes(demo.tracks[0].notes, demo.tracks[0].sections, demo.tracks[0].slots, demo.rules)
    demo.tracks[0].notes = rep.notes

    extended = list_extended_formats()
    assert len(extended) >= 20
    assert ".vshp" in get_allowed_open_exts()

    # Export -> re-import across ALL primary (11) + extended (24) exportable virtual instrument formats
    for eng in ENGINE_FORMAT_MAP:
        blob, fname = export_project_to_bytes(demo, eng)
        reimp = import_project_from_bytes(fname, blob)
        assert reimp.tracks and len(reimp.tracks[0].notes) > 0, f"Empty roundtrip for {eng.value}"

    for fmt in extended:
        pid = fmt["plugin"]
        blob, fname = export_project_to_bytes(demo, EngineType.V4, target_plugin=pid)
        reimp = import_project_from_bytes(fname, blob)
        assert reimp.tracks and len(reimp.tracks[0].notes) > 0, f"Empty roundtrip for {pid}"

    # Read-only plugin (vshp) refuses export cleanly with ValueError
    with pytest.raises(ValueError):
        export_project_to_bytes(demo, EngineType.V4, target_plugin="vshp")


def test_multi_bpm_roundtrip_and_vsqx_xvsq_edge_cases():
    from app.core.models import TempoPoint

    proj = create_empty_project()
    proj.name = "MultiBpmSong"
    proj.tempos = [TempoPoint(position=0, bpm=120.0), TempoPoint(position=1920, bpm=140.0)]
    proj.tracks[0].notes = [
        NoteItem(id="mb_0", start_pos=480, length=480, original_length=480, key_number=64, lyric="あ"),
        NoteItem(id="mb_1", start_pos=960, length=480, original_length=480, key_number=67, lyric="い"),
        NoteItem(id="mb_2", start_pos=1920, length=480, original_length=480, key_number=69, lyric="う"),
    ]

    # 1. VSQX XML must write <t>0</t> and <t>3840</t> (1920 + 1920 preMeasure) and roundtrip to [(0, 120.0), (1920, 140.0)]
    vsqx_raw, vsqx_name = export_project_to_bytes(proj, EngineType.V4)
    vsqx_root = etree.fromstring(vsqx_raw)
    tempo_ticks = [
        el.text
        for el in vsqx_root.xpath(".//*[local-name()='masterTrack']/*[local-name()='tempo']/*[local-name()='t']")
    ]
    assert tempo_ticks == ["0", "3840"]
    vsqx_reimp = import_project_from_bytes(vsqx_name, vsqx_raw)
    assert [(t.position, round(t.bpm, 1)) for t in vsqx_reimp.tempos] == [(0, 120.0), (1920, 140.0)]

    # 2. Exact multi-BPM roundtrip across primary and shifted extended plugins
    for pid in (
        "vsqx",
        "vpr",
        "ccs",
        "svp",
        "acep",
        "ustx",
        "tssln",
        "tsmsln",
        "ufdata",
        "s5p",
        "svip3",
        "tlp",
        "tlpx",
        "vspx",
        "mtp",
        "vsq",
        "musicxml",
        "mid",
    ):
        raw, fname = export_project_to_bytes(proj, EngineType.V4, target_plugin=pid)
        reimp = import_project_from_bytes(fname, raw)
        got = [(t.position, round(t.bpm, 1)) for t in reimp.tempos]
        assert got == [(0, 120.0), (1920, 140.0)], f"Unexpected multi-BPM roundtrip for {pid}: {got}"

    # 3. Cadencii (.xvsq) snaps non-half-bar tempos cleanly without Pydantic ValidationError
    proj_xvsq = create_empty_project()
    proj_xvsq.tempos = [
        TempoPoint(position=0, bpm=120.0),
        TempoPoint(position=480, bpm=132.0),
        TempoPoint(position=1000, bpm=145.0),
        TempoPoint(position=2500, bpm=155.0),
    ]
    proj_xvsq.tracks[0].notes = [
        NoteItem(id="xv_0", start_pos=480, length=480, original_length=480, key_number=64, lyric="あ"),
    ]
    xvsq_raw, xvsq_name = export_project_to_bytes(proj_xvsq, EngineType.V4, target_plugin="xvsq")
    xvsq_root = etree.fromstring(xvsq_raw)
    clocks = [
        el.text
        for el in xvsq_root.xpath(".//*[local-name()='TempoTableEntry']/*[local-name()='Clock']")
    ]
    times = [
        el.text
        for el in xvsq_root.xpath(".//*[local-name()='TempoTableEntry']/*[local-name()='Time']")
    ]
    assert clocks == ["0", "960", "2880"]
    assert times == ["0", "1", "3"]
    xvsq_reimp = import_project_from_bytes(xvsq_name, xvsq_raw)
    assert len(xvsq_reimp.tracks[0].notes) == 1


def test_vsq_pitch_curve_roundtrip_no_duplicate_option_error():
    from app.core.models import CurvePoint, TempoPoint, TrackParams

    proj = create_empty_project()
    proj.tempos = [TempoPoint(position=0, bpm=120.0), TempoPoint(position=1920, bpm=140.0)]
    proj.tracks[0].notes = [
        NoteItem(id="vp_0", start_pos=0, length=480, original_length=480, key_number=60, lyric="あ"),
        NoteItem(id="vp_1", start_pos=1200, length=480, original_length=480, key_number=64, lyric="い"),
        NoteItem(id="vp_2", start_pos=2400, length=480, original_length=480, key_number=67, lyric="う"),
    ]
    proj.tracks[0].params = TrackParams(
        pitch_mode="offset",
        curves={
            "pitch_dev": [
                CurvePoint(tick=0, value=60.0),
                CurvePoint(tick=240, value=520.0),
                CurvePoint(tick=480, value=-80.0),
                CurvePoint(tick=1200, value=90.0),
                CurvePoint(tick=1680, value=-90.0),
                CurvePoint(tick=2400, value=480.0),
                CurvePoint(tick=2880, value=0.0),
            ]
        },
    )

    vsq_raw, vsq_name = export_project_to_bytes(proj, EngineType.V4, target_plugin="vsq")
    reimp = import_project_from_bytes(vsq_name, vsq_raw)
    assert len(reimp.tracks[0].notes) == 3
    assert [(t.position, round(t.bpm, 1)) for t in reimp.tempos] == [(0, 120.0), (1920, 140.0)]
    assert reimp.tracks[0].params is not None
    assert "pitch_dev" in reimp.tracks[0].params.curves


def test_ustx_trilingual_lyrics_and_vvproj_slur_preservation():
    # 1. OpenUtau (.ustx): preserve Chinese Hanzi & English words without phoneme overwrite, honor custom_phoneme, slur -> '+'
    proj_ou = create_empty_project()
    proj_ou.rules = VocalRulesConfig(target_engine=EngineType.OPENUTAU, lyric_language="ja")
    proj_ou.tracks[0].notes = [
        NoteItem(id="ou_0", start_pos=480, length=480, original_length=480, key_number=64, lyric="月", phoneme="yue", lyric_language="zh"),
        NoteItem(id="ou_1", start_pos=960, length=480, original_length=480, key_number=65, lyric="光", phoneme="guang", lyric_language="zh"),
        NoteItem(id="ou_2", start_pos=1440, length=480, original_length=480, key_number=67, lyric="star", phoneme="s t aa r", lyric_language="en"),
        NoteItem(id="ou_3", start_pos=1920, length=480, original_length=480, key_number=69, lyric="light", phoneme="l ay t", custom_phoneme="l ay t", lyric_language="en"),
        NoteItem(id="ou_4", start_pos=2400, length=480, original_length=480, key_number=71, lyric="そ", lyric_language="ja"),
        NoteItem(id="ou_5", start_pos=2880, length=480, original_length=480, key_number=71, lyric="-", is_slur=True, lyric_language="ja"),
    ]
    ustx_raw, ustx_name = export_project_to_bytes(proj_ou, EngineType.OPENUTAU)
    ustx_text = ustx_raw.decode("utf-8")
    lyric_lines = [line.strip() for line in ustx_text.splitlines() if line.strip().startswith("lyric:")]
    assert lyric_lines == [
        "lyric: 月",
        "lyric: 光",
        "lyric: star",
        "lyric: l ay t",
        "lyric: そ",
        "lyric: +",
    ]
    re_ou = import_project_from_bytes(ustx_name, ustx_raw)
    assert [n.lyric for n in re_ou.tracks[0].notes[:3]] == ["月", "光", "star"]
    assert re_ou.tracks[0].notes[4].lyric == "そ"
    assert re_ou.tracks[0].notes[5].lyric in ("+", "-")

    # 2. VOICEVOX (.vvproj): Japanese slur exported as 'ー' instead of fallback 'ラ'
    proj_vv = create_empty_project()
    proj_vv.tracks[0].notes = [
        NoteItem(id="vv_0", start_pos=480, length=480, original_length=480, key_number=64, lyric="そ"),
        NoteItem(id="vv_1", start_pos=960, length=480, original_length=480, key_number=64, lyric="-", is_slur=True),
        NoteItem(id="vv_2", start_pos=1440, length=480, original_length=480, key_number=67, lyric="ら"),
    ]
    vv_raw, vv_name = export_project_to_bytes(proj_vv, EngineType.V4, target_plugin="vvproj")
    re_vv = import_project_from_bytes(vv_name, vv_raw)
    assert [n.lyric for n in re_vv.tracks[0].notes] == ["そ", "ー", "ら"]


def test_format_catalog_ordered_newest_to_oldest():
    from app.adapters.format_hub import list_extended_formats, list_supported_formats

    supported = list_supported_formats()
    assert [item["engine"] for item in supported] == [
        "v6",
        "synthv",
        "ace",
        "diffsinger",
        "voisona",
        "openutau",
        "cevio",
        "v4",
        "utau",
        "musicxml",
        "midi",
    ]

    extended = list_extended_formats()
    expected_prefix = [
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
    ]
    assert [item["plugin"] for item in extended[: len(expected_prefix)]] == expected_prefix
