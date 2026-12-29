"""Comprehensive tests for trilingual (Japanese / Chinese / English) lyric analysis, alignment, and cross-engine export."""

from __future__ import annotations

import json
import time
import zipfile
from pathlib import Path

from app.adapters.format_hub import (
    _language_output_options,
    create_empty_project,
    export_project_to_bytes,
    import_project_from_bytes,
)
from app.core.models import (
    ChoonStrategy,
    EditorState,
    EngineType,
    KanaOutputMode,
    KanaProject,
    NoteItem,
    SokuonStrategy,
    TrackItem,
    VocalRulesConfig,
)
from app.japanese.aligner import (
    align_lyrics_to_notes,
    align_slots_to_notes,
    auto_detect_structure,
    distribute_bulk_lyrics_to_slots,
)
from app.japanese.analyzer import analyze_japanese_lyrics, analyze_lyrics_by_language
from app.japanese.multilang import (
    ARPABET_VOWELS,
    VALID_ARPABET_PHONEMES,
    VALID_MANDARIN_PINYIN,
    english_word_to_syllables_and_phonemes,
    normalize_chinese_pinyin,
    resolve_custom_lyric_phoneme,
    split_english_syllables,
    split_mandarin_pinyin_sequence,
)


def _make_notes(
    count: int,
    step: int = 480,
    length: int = 480,
    gap_at: dict[int, int] | None = None,
) -> list[NoteItem]:
    notes: list[NoteItem] = []
    pos = 480
    for i in range(count):
        if gap_at and i in gap_at:
            pos += gap_at[i]
        notes.append(
            NoteItem(
                id=f"n_{i}",
                start_pos=pos,
                length=length,
                original_length=length,
                key_number=60 + (i % 7),
                velocity=88,
            )
        )
        pos += step
    return notes


def _make_project_with_notes(notes: list[NoteItem], lang: str, engine: EngineType) -> KanaProject:
    proj = create_empty_project()
    proj.name = f"Test_{lang}"
    proj.rules = VocalRulesConfig(lyric_language=lang, target_engine=engine)  # type: ignore[arg-type]
    secs, slots = auto_detect_structure(notes, phrase_gap_ticks=360, section_gap_ticks=1200, preserve_lyrics=False)
    proj.tracks[0].notes = notes
    proj.tracks[0].sections = secs
    proj.tracks[0].slots = slots
    return proj


# ---------------------------------------------------------------------------
# 1. Core model backward compatibility & trilingual metadata fields
# ---------------------------------------------------------------------------

def test_models_backward_compatibility_and_new_fields():
    default_rules = VocalRulesConfig()
    assert default_rules.lyric_language == "ja"

    # Legacy .utatan payload lacking lyric_language / diffsinger_* fields must load cleanly
    legacy_payload = {
        "schema_version": "2.1",
        "project_id": "legacy_001",
        "name": "Legacy",
        "tracks": [{"id": "trk_0", "index": 0, "name": "Vocal 1", "notes": []}],
        "rules": {"target_engine": "v4", "kana_mode": "hiragana"},
        "editor_state": {"audition_mode": "ai", "ai_singer_id": 3000},
    }
    proj = KanaProject.model_validate(legacy_payload)
    assert proj.rules.lyric_language == "ja"
    assert proj.tracks[0].diffsinger_bank_id is None
    assert proj.tracks[0].diffsinger_speaker is None
    assert proj.tracks[0].lyric_language is None
    assert proj.editor_state is not None
    assert proj.editor_state.diffsinger_bank_id is None
    assert proj.editor_state.lyric_language is None

    # Explicit multilingual + DiffSinger metadata round-trips cleanly
    trk = TrackItem(
        id="trk_zh",
        index=0,
        name="Mandarin Lead",
        diffsinger_bank_id="qixuan",
        diffsinger_speaker="normal",
        lyric_language="zh",
    )
    es = EditorState(
        diffsinger_bank_id="qixuan",
        diffsinger_speaker="normal",
        lyric_language="zh",
    )
    assert trk.diffsinger_bank_id == "qixuan"
    assert trk.lyric_language == "zh"
    assert es.diffsinger_speaker == "normal"
    assert es.lyric_language == "zh"


# ---------------------------------------------------------------------------
# 2. Chinese Mandarin analyzer, polyphones, inline ruby & alignment
# ---------------------------------------------------------------------------

def test_chinese_pinyin_normalization_helper():
    assert normalize_chinese_pinyin("你好") == ["ni", "hao"]
    assert normalize_chinese_pinyin("绿色略微") == ["lv", "se", "lve", "wei"]
    assert normalize_chinese_pinyin("音乐银行") == ["yin", "yue", "yin", "hang"]
    assert normalize_chinese_pinyin("nǐ hǎo lüè") == ["ni", "hao", "lve"]
    assert normalize_chinese_pinyin("ni3 hao3 lv4") == ["ni", "hao", "lv"]
    assert normalize_chinese_pinyin("嗯") == ["en"]


def test_chinese_single_char_alignment_and_modes():
    notes = _make_notes(6)
    rules_hanzi = VocalRulesConfig(lyric_language="zh", target_engine=EngineType.DIFFSINGER)
    rep = align_lyrics_to_notes(notes, "你好，世界！", rules_hanzi)
    assert [n.lyric for n in rep.notes[:4]] == ["你", "好", "世", "界"]
    assert [n.phoneme for n in rep.notes[:4]] == ["ni", "hao", "shi", "jie"]
    assert rep.notes[4].lyric == ""

    # ROMAJI mode displays normalized pinyin instead of Hanzi
    rules_romaji = VocalRulesConfig(
        lyric_language="zh",
        target_engine=EngineType.DIFFSINGER,
        kana_mode=KanaOutputMode.ROMAJI,
    )
    rep_rom = align_lyrics_to_notes(notes, "绿色的光", rules_romaji)
    assert [n.lyric for n in rep_rom.notes[:4]] == ["lv", "se", "de", "guang"]
    assert [n.phoneme for n in rep_rom.notes[:4]] == ["lv", "se", "de", "guang"]

    # Pure pinyin & mixed English word input separated by spaces
    rep_mix = align_lyrics_to_notes(notes, "ni hao love 你好", rules_hanzi)
    assert [n.lyric for n in rep_mix.notes[:5]] == ["ni", "hao", "love", "你", "好"]
    assert [n.phoneme for n in rep_mix.notes[:5]] == ["ni", "hao", "love", "ni", "hao"]


def test_chinese_polyphone_candidates_and_reading_override():
    rules = VocalRulesConfig(lyric_language="zh", target_engine=EngineType.SYNTHV)
    analysis = analyze_lyrics_by_language("银行旅行快乐音乐", rules)
    assert len(analysis.tokens) == 8

    # Contextual readings are ranked first while all heteronyms remain available as candidates
    hang_tok = analysis.tokens[1]  # 行 in 银行
    xing_tok = analysis.tokens[3]  # 行 in 旅行
    le_tok = analysis.tokens[5]    # 乐 in 快乐
    yue_tok = analysis.tokens[7]   # 乐 in 音乐

    assert hang_tok.reading == "hang"
    assert "xing" in hang_tok.candidates
    assert xing_tok.reading == "xing"
    assert "hang" in xing_tok.candidates
    assert le_tok.reading == "le"
    assert "yue" in le_tok.candidates
    assert yue_tok.reading == "yue"
    assert "le" in yue_tok.candidates

    # Apply reading_overrides to flip 行 -> xing and 乐 -> yue
    notes = _make_notes(8)
    rep = align_lyrics_to_notes(
        notes,
        "银行旅行快乐音乐",
        rules,
        reading_overrides={hang_tok.id: "xing", le_tok.id: "yue"},
    )
    assert rep.notes[1].lyric == "行"
    assert rep.notes[1].phoneme == "xing"
    assert "hang" in rep.notes[1].reading_candidates
    assert rep.notes[5].lyric == "乐"
    assert rep.notes[5].phoneme == "yue"


def test_chinese_inline_ruby_and_controls():
    rules = VocalRulesConfig(
        lyric_language="zh",
        target_engine=EngineType.V4,
        choon_strategy=ChoonStrategy.EXPAND_VOWEL,  # Must NOT expand to Japanese あ/い/う in zh mode!
    )
    notes = _make_notes(9)
    # Inline ruby (both () and [], standalone & suffix-attached), slur (- and ー), skip (/), breath (<br>), parenthetical Hanzi
    rep = align_lyrics_to_notes(notes, "乐(yue) 银行[hang] - ー / <br> 光（明）", rules)
    assert rep.notes[0].lyric == "乐"
    assert rep.notes[0].phoneme == "yue"
    assert rep.notes[1].lyric == "银"
    assert rep.notes[1].phoneme == "yin"
    assert rep.notes[2].lyric == "行"
    assert rep.notes[2].phoneme == "hang"
    assert rep.notes[3].lyric == "-"
    assert rep.notes[3].is_slur is True
    assert rep.notes[4].lyric == "-"
    assert rep.notes[4].is_slur is True
    assert rep.notes[5].is_skipped is True
    assert rep.notes[5].lyric == ""
    assert rep.notes[6].lyric == "br"
    assert rep.notes[7].lyric == "光"
    assert rep.notes[7].phoneme == "guang"
    assert rep.notes[8].lyric == "明"
    assert rep.notes[8].phoneme == "ming"

    # CeVIO slur symbol should be 'ー' in Chinese mode too
    cevio_rules = VocalRulesConfig(lyric_language="zh", target_engine=EngineType.CEVIO)
    rep_cevio = align_lyrics_to_notes(_make_notes(3), "风 - 吹", cevio_rules)
    assert [n.lyric for n in rep_cevio.notes] == ["风", "ー", "吹"]
    assert rep_cevio.notes[1].is_slur is True


# ---------------------------------------------------------------------------
# 3. English analyzer, syllable splitting, ARPABET G2P & alignment
# ---------------------------------------------------------------------------

def test_english_dictionary_and_manual_syllable_splitting():
    assert split_english_syllables("melody") == ["mel", "o", "dy"]
    assert split_english_syllables("hello") == ["hel", "lo"]
    assert split_english_syllables("starlight") == ["star", "light"]
    assert split_english_syllables("be-lieve") == ["be", "lieve"]

    mel_pairs = english_word_to_syllables_and_phonemes("melody")
    assert [s for s, _ in mel_pairs] == ["mel", "o", "dy"]
    assert [p for _, p in mel_pairs] == ["m eh l", "ah", "d iy"]

    bel_pairs = english_word_to_syllables_and_phonemes("be-lieve")
    assert [s for s, _ in bel_pairs] == ["be", "lieve"]
    assert [p for _, p in bel_pairs] == ["b ih", "l iy v"]


def test_english_rule_based_syllables_and_arpabet_fallback_for_oov_words():
    oov_words = [
        "glimmering",
        "astronaut",
        "synthesizer",
        "utatan",
        "xylophonic",
        "cyberpunk",
        "blizzard",
        "moonbeam",
    ]
    for word in oov_words:
        pairs = english_word_to_syllables_and_phonemes(word)
        assert len(pairs) >= 2, f"Expected multi-syllable split for {word}, got {pairs}"
        for syl_text, arpabet in pairs:
            assert syl_text.strip() != ""
            phones = arpabet.split()
            assert phones, f"Empty ARPABET for {word}/{syl_text}"
            assert all(p in VALID_ARPABET_PHONEMES for p in phones), (
                f"Invalid ARPABET in {word}/{syl_text}: {phones}"
            )
            assert any(p in ARPABET_VOWELS for p in phones), (
                f"Missing vowel phoneme in {word}/{syl_text}: {phones}"
            )


def test_english_alignment_inline_ruby_controls_and_slots():
    rules = VocalRulesConfig(
        lyric_language="en",
        target_engine=EngineType.SYNTHV,
        choon_strategy=ChoonStrategy.EXPAND_VOWEL,  # Must NOT expand to Japanese vowels!
    )
    notes = _make_notes(11)
    rep = align_lyrics_to_notes(
        notes,
        "Hello, melody! be-lieve - / <br> read(r eh d)",
        rules,
    )
    assert [n.lyric for n in rep.notes[:7]] == ["Hel", "lo", "mel", "o", "dy", "be", "lieve"]
    assert rep.notes[0].phoneme == "hh eh"
    assert rep.notes[1].phoneme == "l ow"
    assert rep.notes[2].phoneme == "m eh l"
    assert rep.notes[3].phoneme == "ah"
    assert rep.notes[4].phoneme == "d iy"
    assert rep.notes[5].phoneme == "b ih"
    assert rep.notes[6].phoneme == "l iy v"
    assert rep.notes[7].lyric == "-"
    assert rep.notes[7].is_slur is True
    assert rep.notes[8].is_skipped is True
    assert rep.notes[9].lyric == "br"
    assert rep.notes[10].lyric == "read"
    assert rep.notes[10].phoneme == "r eh d"

    # Heteronym candidate switching via reading_overrides on 'read'
    analysis = analyze_lyrics_by_language("read", rules)
    read_tok = analysis.tokens[0]
    assert "r iy d" in read_tok.candidates and "r eh d" in read_tok.candidates
    rep_ov = align_lyrics_to_notes(_make_notes(1), "read", rules, reading_overrides={read_tok.id: "r eh d"})
    assert rep_ov.notes[0].phoneme == "r eh d"

    # Bulk fill + structured slots isolation in English mode
    slot_notes = _make_notes(6, gap_at={3: 600})
    secs, slots = auto_detect_structure(slot_notes, phrase_gap_ticks=360, preserve_lyrics=False)
    assert len(slots) == 2
    filled = distribute_bulk_lyrics_to_slots(slots, "melody\n...\nstarlight", rules=rules)
    assert filled[0].lyric_text == "melody"
    assert filled[1].lyric_text == "starlight"
    srep = align_slots_to_notes(slot_notes, secs, filled, rules)
    assert [n.lyric for n in srep.notes[:3]] == ["mel", "o", "dy"]
    assert [n.lyric for n in srep.notes[3:5]] == ["star", "light"]


# ---------------------------------------------------------------------------
# 4. Japanese zero-regression verification
# ---------------------------------------------------------------------------

def test_japanese_zero_regression_via_unified_dispatcher():
    rules = VocalRulesConfig(
        lyric_language="ja",
        target_engine=EngineType.V4,
        sokuon_strategy=SokuonStrategy.SHORTEN_PREV,
        choon_strategy=ChoonStrategy.EXPAND_VOWEL,
    )
    direct = analyze_japanese_lyrics("今日は空へ ずっと らー", rules)
    dispatched = analyze_lyrics_by_language("今日は空へ ずっと らー", rules)
    assert [m.kana for m in dispatched.morae] == [m.kana for m in direct.morae]
    assert [m.display for m in dispatched.morae] == [m.display for m in direct.morae]
    assert [t.reading for t in dispatched.tokens] == [t.reading for t in direct.tokens]

    rep = align_lyrics_to_notes(_make_notes(10), "今日は空へ ずっと らー", rules)
    assert [n.lyric for n in rep.notes[:10]] == ["きょ", "う", "わ", "そ", "ら", "え", "ず", "と", "ら", "あ"]
    assert rep.notes[6].is_sokuon_trimmed is True


def test_chinese_slot_alignment_with_override_and_custom_lyric():
    notes = _make_notes(6, gap_at={3: 600})
    secs, slots = auto_detect_structure(notes, phrase_gap_ticks=360, preserve_lyrics=False)
    assert len(slots) == 2

    rules_zh = VocalRulesConfig(lyric_language="zh", target_engine=EngineType.DIFFSINGER)
    filled = distribute_bulk_lyrics_to_slots(slots, "银行\n...\n音乐光", rules=rules_zh)
    assert filled[0].lyric_text == "银行"
    assert filled[1].lyric_text == "音乐光"

    # Override 行 in slot 0 using namespaced slot token id, and inline custom_lyric on note 5
    filled[0].reading_overrides[f"{filled[0].id}_t_1"] = "xing"
    notes[5].custom_lyric = "梦"

    srep = align_slots_to_notes(notes, secs, filled, rules_zh)
    assert [n.lyric for n in srep.notes[:2]] == ["银", "行"]
    assert [n.phoneme for n in srep.notes[:2]] == ["yin", "xing"]
    assert srep.notes[3].lyric == "音" and srep.notes[3].phoneme == "yin"
    assert srep.notes[4].lyric == "乐" and srep.notes[4].phoneme == "yue"
    assert srep.notes[5].lyric == "梦" and srep.notes[5].phoneme == "meng"


# ---------------------------------------------------------------------------
# 5. Cross-engine export round-trip for Chinese, English, and Japanese
# ---------------------------------------------------------------------------

def test_language_output_options_matrix():
    assert _language_output_options(EngineType.SYNTHV, "ja")["language_override"] == "japanese"
    assert _language_output_options(EngineType.SYNTHV, "zh")["language_override"] == "mandarin"
    assert _language_output_options(EngineType.SYNTHV, "en")["language_override"] == "english"

    assert _language_output_options(EngineType.ACE, "ja")["lyric_language"] == "JPN"
    assert _language_output_options(EngineType.ACE, "zh")["lyric_language"] == "CHN"
    assert _language_output_options(EngineType.ACE, "en")["lyric_language"] == "ENG"

    assert _language_output_options(EngineType.DIFFSINGER, "ja")["dict_name"] == "japanese_dict_full"
    assert _language_output_options(EngineType.DIFFSINGER, "zh")["dict_name"] == "opencpop-extension"

    assert _language_output_options(EngineType.V4, "ja")["default_lang_id"] == 0
    assert _language_output_options(EngineType.V4, "zh")["default_lang_id"] == 4
    assert _language_output_options(EngineType.V4, "en")["default_lang_id"] == 1


def test_chinese_cross_engine_export_roundtrip(tmp_path: Path):
    base_notes = _make_notes(6)
    rules_zh = VocalRulesConfig(lyric_language="zh", target_engine=EngineType.SYNTHV)
    rep = align_lyrics_to_notes(base_notes, "你好乐(yue)绿行-", rules_zh)

    for engine in [
        EngineType.SYNTHV,
        EngineType.ACE,
        EngineType.DIFFSINGER,
        EngineType.V4,
        EngineType.V6,
        EngineType.OPENUTAU,
        EngineType.MIDI,
    ]:
        proj = _make_project_with_notes(rep.notes, "zh", engine)
        raw, fname = export_project_to_bytes(proj, engine)
        assert len(raw) > 50

        if engine == EngineType.SYNTHV:
            svp = json.loads(raw.rstrip(b"\x00").decode("utf-8"))
            svp_notes = svp["tracks"][0]["mainGroup"]["notes"]
            assert [n["lyrics"] for n in svp_notes[:5]] == ["你", "好", "乐", "绿", "行"]
            assert svp_notes[5]["lyrics"] == "-"
            db_cfg = svp["tracks"][0]["mainRef"]["database"]
            assert db_cfg["languageOverride"] == "mandarin"
        elif engine == EngineType.DIFFSINGER:
            ds_items = json.loads(raw.decode("utf-8"))
            assert ds_items and isinstance(ds_items, list)
            ph_seq = ds_items[0]["ph_seq"]
            # Must contain standard Chinese opencpop phonemes (e.g. n i, y ve, l v)
            assert "n i" in ph_seq
            assert "y ve" in ph_seq
            assert "l v" in ph_seq
        elif engine == EngineType.V4:
            xml_text = raw.decode("utf-8")
            assert "<bs>4</bs>" in xml_text
            assert "<y><![CDATA[你]]></y>" in xml_text
            assert "<y><![CDATA[乐]]></y>" in xml_text
            # Must use Mandarin X-SAMPA (yE_r for yue), NOT Japanese X-SAMPA!
            assert "<p><![CDATA[yE_r]]></p>" in xml_text
            assert "<y><![CDATA[-]]></y>" in xml_text
        elif engine == EngineType.V6:
            vpr_path = tmp_path / fname
            vpr_path.write_bytes(raw)
            with zipfile.ZipFile(vpr_path) as zf:
                seq = json.loads(zf.read("Project/sequence.json").decode("utf-8"))
            vpr_notes = seq["tracks"][0]["parts"][0]["notes"]
            assert vpr_notes[0]["langID"] == 4
            assert vpr_notes[0]["lyric"] == "你"
            assert vpr_notes[2]["lyric"] == "乐"
            assert vpr_notes[2]["phoneme"] == "yE_r"
            assert vpr_notes[5]["lyric"] == "-"

        # Re-import round-trip check
        reimp = import_project_from_bytes(fname, raw)
        assert reimp.tracks and len(reimp.tracks[0].notes) == 6


def test_english_cross_engine_export_roundtrip(tmp_path: Path):
    base_notes = _make_notes(6)
    rules_en = VocalRulesConfig(lyric_language="en", target_engine=EngineType.SYNTHV)
    rep = align_lyrics_to_notes(base_notes, "Hello melody -", rules_en)
    assert [n.lyric for n in rep.notes] == ["Hel", "lo", "mel", "o", "dy", "-"]

    for engine in [
        EngineType.SYNTHV,
        EngineType.ACE,
        EngineType.DIFFSINGER,
        EngineType.V4,
        EngineType.V6,
        EngineType.OPENUTAU,
        EngineType.MIDI,
    ]:
        proj = _make_project_with_notes(rep.notes, "en", engine)
        raw, fname = export_project_to_bytes(proj, engine)
        assert len(raw) > 50

        if engine == EngineType.SYNTHV:
            svp = json.loads(raw.rstrip(b"\x00").decode("utf-8"))
            svp_notes = svp["tracks"][0]["mainGroup"]["notes"]
            assert [n["lyrics"] for n in svp_notes] == ["Hel", "lo", "mel", "o", "dy", "-"]
            db_cfg = svp["tracks"][0]["mainRef"]["database"]
            assert db_cfg["languageOverride"] == "english"
            assert db_cfg["phonesetOverride"] == "arpabet"
        elif engine == EngineType.DIFFSINGER:
            ds_items = json.loads(raw.decode("utf-8"))
            assert ds_items and isinstance(ds_items, list)
            ph_seq = ds_items[0]["ph_seq"]
            assert "hh eh" in ph_seq
            assert "m eh l" in ph_seq
            assert "d iy" in ph_seq
        elif engine == EngineType.V4:
            xml_text = raw.decode("utf-8")
            assert "<bs>1</bs>" in xml_text
            assert "<y><![CDATA[Hel]]></y>" in xml_text
            assert "<p><![CDATA[hh eh]]></p>" in xml_text
            assert "<y><![CDATA[mel]]></y>" in xml_text
            assert "<p><![CDATA[m eh l]]></p>" in xml_text
            assert "<p><![CDATA[l a]]></p>" not in xml_text
        elif engine == EngineType.V6:
            vpr_path = tmp_path / fname
            vpr_path.write_bytes(raw)
            with zipfile.ZipFile(vpr_path) as zf:
                seq = json.loads(zf.read("Project/sequence.json").decode("utf-8"))
            vpr_notes = seq["tracks"][0]["parts"][0]["notes"]
            assert vpr_notes[0]["langID"] == 1
            assert vpr_notes[0]["lyric"] == "Hel"
            assert vpr_notes[0]["phoneme"] == "hh eh"
            assert vpr_notes[2]["lyric"] == "mel"
            assert vpr_notes[2]["phoneme"] == "m eh l"
            assert vpr_notes[5]["lyric"] == "-"

        # Re-import round-trip check
        reimp = import_project_from_bytes(fname, raw)
        assert reimp.tracks and len(reimp.tracks[0].notes) == 6


# ---------------------------------------------------------------------------
# 6. Security & performance regression tests (O(N) parsing & VSQX CDATA safety)
# ---------------------------------------------------------------------------

def test_chinese_inline_ruby_variants_and_linear_time_on_6000_hanzi():
    rules = VocalRulesConfig(lyric_language="zh", target_engine=EngineType.DIFFSINGER)

    # All standard inline ruby forms must preserve exact semantics
    res_single = analyze_lyrics_by_language("行(xing)", rules)
    assert [(m.display, m.kana) for m in res_single.morae] == [("行", "xing")]

    res_adjacent = analyze_lyrics_by_language("月(yue)光(guang)", rules)
    assert [(m.display, m.kana) for m in res_adjacent.morae] == [("月", "yue"), ("光", "guang")]

    res_multi = analyze_lyrics_by_language("你好世界(shi jie)", rules)
    assert [(m.display, m.kana) for m in res_multi.morae] == [
        ("你", "ni"),
        ("好", "hao"),
        ("世", "shi"),
        ("界", "jie"),
    ]

    res_suffix = analyze_lyrics_by_language("长行(xing)", rules)
    assert [m.display for m in res_suffix.morae] == ["长", "行"]
    assert res_suffix.morae[0].kana in ("zhang", "chang")
    assert "chang" in res_suffix.morae[0].reading_candidates
    assert res_suffix.morae[1].kana == "xing"

    # Linear O(N) performance on 6000-character plain & unclosed-paren adversarial inputs
    long_plain = "你" * 6000
    t0 = time.perf_counter()
    res_plain = analyze_lyrics_by_language(long_plain, rules)
    elapsed_plain = time.perf_counter() - t0
    assert res_plain.total_morae == 6000
    assert elapsed_plain < 2.0, f"6000-char Chinese analysis too slow: {elapsed_plain:.3f}s"

    long_unclosed = ("你" * 6000) + "(" + ("a" * 2000)
    t1 = time.perf_counter()
    res_unclosed = analyze_lyrics_by_language(long_unclosed, rules)
    elapsed_unclosed = time.perf_counter() - t1
    assert res_unclosed.total_morae == 6001
    assert elapsed_unclosed < 2.0, f"Unclosed-paren Chinese analysis too slow: {elapsed_unclosed:.3f}s"


def test_english_long_unknown_words_remain_linear_and_valid_arpabet():
    rules = VocalRulesConfig(lyric_language="en", target_engine=EngineType.SYNTHV)
    long_words = [
        "glimmering" * 200,
        "bcdfg" * 600,
        "a" * 3000,
    ]
    t0 = time.perf_counter()
    for w in long_words:
        pairs = english_word_to_syllables_and_phonemes(w)
        assert pairs
        for _, ph in pairs:
            tokens = ph.split()
            assert tokens
            assert all(p in VALID_ARPABET_PHONEMES for p in tokens)
            assert any(p in ARPABET_VOWELS for p in tokens)
        res = analyze_lyrics_by_language(w + "(unclosed", rules)
        assert res.total_morae >= 1
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0, f"Long English word analysis too slow: {elapsed:.3f}s"


def test_vsqx_multilang_cdata_sanitizes_closing_marker_and_control_chars():
    # English VSQX with adversarial ']]>' and XML 1.0 illegal control characters in lyric & phoneme
    en_notes = _make_notes(2)
    en_notes[0].lyric = "bad]]>\x00\x07\x0b\x0c\x1fword"
    en_notes[0].phoneme = "b ae d ]]> \x01\x08\x1f"
    en_notes[1].lyric = "\x00\x02\x1f"
    en_notes[1].phoneme = "\x00\x07"
    en_proj = _make_project_with_notes(en_notes, "en", EngineType.V4)

    en_raw, en_fname = export_project_to_bytes(en_proj, EngineType.V4)
    en_xml = en_raw.decode("utf-8")
    assert "<bs>1</bs>" in en_xml
    assert "\x00" not in en_xml and "\x07" not in en_xml and "\x1f" not in en_xml
    assert "]] >" in en_xml
    reimp_en = import_project_from_bytes(en_fname, en_raw)
    assert reimp_en.tracks and len(reimp_en.tracks[0].notes) == 2
    assert reimp_en.tracks[0].notes[1].lyric == "la"

    # Chinese VSQX with adversarial ']]>' and control characters
    zh_notes = _make_notes(2)
    zh_notes[0].lyric = "测]]>\x00\x0b试"
    zh_notes[0].phoneme = "ce]]>\x07"
    zh_notes[1].lyric = "\x00\x1f"
    zh_notes[1].phoneme = "\x00"
    zh_proj = _make_project_with_notes(zh_notes, "zh", EngineType.V4)

    zh_raw, zh_fname = export_project_to_bytes(zh_proj, EngineType.V4)
    zh_xml = zh_raw.decode("utf-8")
    assert "<bs>4</bs>" in zh_xml
    assert "\x00" not in zh_xml and "\x0b" not in zh_xml and "\x1f" not in zh_xml
    reimp_zh = import_project_from_bytes(zh_fname, zh_raw)
    assert reimp_zh.tracks and len(reimp_zh.tracks[0].notes) == 2
    assert reimp_zh.tracks[0].notes[1].lyric == "啊"


# ---------------------------------------------------------------------------
# 7. Mandarin concatenated pinyin, OpenUtau syntax, full Hanzi & linear perf
# ---------------------------------------------------------------------------

def test_chinese_valid_pinyin_inventory_and_concat_splitting():
    # Complete 410+ standard Mandarin toneless valid pinyin set
    assert len(VALID_MANDARIN_PINYIN) >= 410
    for required in ("lv", "nv", "lve", "nve", "er", "ng", "zhuang", "guang", "xian", "yue"):
        assert required in VALID_MANDARIN_PINYIN

    # Concatenated, tone-numbered, tone-marked & apostrophe-separated pinyin
    assert normalize_chinese_pinyin("nihao") == ["ni", "hao"]
    assert normalize_chinese_pinyin("woaini") == ["wo", "ai", "ni"]
    assert normalize_chinese_pinyin("yueguang") == ["yue", "guang"]
    assert normalize_chinese_pinyin("zhuangtai") == ["zhuang", "tai"]
    assert normalize_chinese_pinyin("ni3hao3") == ["ni", "hao"]
    assert normalize_chinese_pinyin("wo3aini") == ["wo", "ai", "ni"]
    assert normalize_chinese_pinyin("xi'an") == ["xi", "an"]
    assert normalize_chinese_pinyin("tian'an") == ["tian", "an"]
    assert normalize_chinese_pinyin("nv'er") == ["nv", "er"]
    assert normalize_chinese_pinyin("nǐhǎo") == ["ni", "hao"]
    assert normalize_chinese_pinyin("lüèwēi") == ["lve", "wei"]

    # Single valid Mandarin pinyin MUST NOT be falsely split
    assert split_mandarin_pinyin_sequence("xian") == ["xian"]
    assert split_mandarin_pinyin_sequence("guang") == ["guang"]
    assert split_mandarin_pinyin_sequence("zhuang") == ["zhuang"]
    assert split_mandarin_pinyin_sequence("yue") == ["yue"]
    assert normalize_chinese_pinyin("xian") == ["xian"]
    assert normalize_chinese_pinyin("guang") == ["guang"]

    # Unsplittable Latin / English words and contractions remain intact
    assert split_mandarin_pinyin_sequence("love") == ["love"]
    assert split_mandarin_pinyin_sequence("hello") == ["hello"]
    assert normalize_chinese_pinyin("love") == ["love"]

    rules_zh = VocalRulesConfig(lyric_language="zh", target_engine=EngineType.DIFFSINGER)
    line = "nihao woaini yueguang zhuangtai ni3hao3 xi'an tian'an nv'er xian guang love don't"
    res = analyze_lyrics_by_language(line, rules_zh)
    expected_pairs = [
        ("ni", "ni"), ("hao", "hao"),
        ("wo", "wo"), ("ai", "ai"), ("ni", "ni"),
        ("yue", "yue"), ("guang", "guang"),
        ("zhuang", "zhuang"), ("tai", "tai"),
        ("ni", "ni"), ("hao", "hao"),
        ("xi", "xi"), ("an", "an"),
        ("tian", "tian"), ("an", "an"),
        ("nv", "nv"), ("er", "er"),
        ("xian", "xian"),
        ("guang", "guang"),
        ("love", "love"),
        ("don't", "dont"),
    ]
    assert [(m.display, m.kana) for m in res.morae] == expected_pairs

    notes = _make_notes(len(expected_pairs))
    rep = align_lyrics_to_notes(notes, line, rules_zh)
    assert [(n.lyric, n.phoneme) for n in rep.notes] == expected_pairs


def test_openutau_cross_lingual_prefixes_and_explicit_phoneme_blocks():
    # Chinese mode: cross-lingual prefixes + explicit [phonemes] + standalone skip '/'
    rules_zh = VocalRulesConfig(lyric_language="zh", target_engine=EngineType.DIFFSINGER)
    zh_line = "你 zh/ba ja/to en/hello zh/你 ja/と / [sh ir] [zh/sh zh/ir] [hh ae l ow] 好"
    zh_res = analyze_lyrics_by_language(zh_line, rules_zh)
    assert [(m.kind, m.display, m.kana) for m in zh_res.morae] == [
        ("normal", "你", "ni"),
        ("normal", "zh/ba", "zh/ba"),
        ("normal", "ja/to", "ja/to"),
        ("normal", "en/hello", "en/hello"),
        ("normal", "zh/你", "zh/ni"),
        ("normal", "ja/と", "ja/to"),
        ("skip", "/", "/"),
        ("normal", "[sh ir]", "sh ir"),
        ("normal", "[zh/sh zh/ir]", "zh/sh zh/ir"),
        ("normal", "[hh ae l ow]", "hh ae l ow"),
        ("normal", "好", "hao"),
    ]

    zh_rep = align_lyrics_to_notes(_make_notes(11), zh_line, rules_zh)
    assert zh_rep.notes[1].lyric == "zh/ba" and zh_rep.notes[1].phoneme == "zh/ba"
    assert zh_rep.notes[2].lyric == "ja/to" and zh_rep.notes[2].phoneme == "ja/to"
    assert zh_rep.notes[3].lyric == "en/hello" and zh_rep.notes[3].phoneme == "en/hello"
    assert zh_rep.notes[6].is_skipped is True and zh_rep.notes[6].lyric == ""
    assert zh_rep.notes[7].lyric == "[sh ir]" and zh_rep.notes[7].phoneme == "sh ir"
    assert zh_rep.notes[8].lyric == "[zh/sh zh/ir]" and zh_rep.notes[8].phoneme == "zh/sh zh/ir"
    assert zh_rep.notes[9].lyric == "[hh ae l ow]" and zh_rep.notes[9].phoneme == "hh ae l ow"

    # Non-language-prefix slashes MUST still parse as skip
    skip_cases = [
        ("你/好", [("normal", "你"), ("skip", "/"), ("normal", "好")]),
        ("ni/hao", [("normal", "ni"), ("skip", "/"), ("normal", "hao")]),
        ("zh / ba", [("normal", "zh"), ("skip", "/"), ("normal", "ba")]),
    ]
    for raw_in, exp_seq in skip_cases:
        r = analyze_lyrics_by_language(raw_in, rules_zh)
        assert [(m.kind, m.display) for m in r.morae] == exp_seq

    # Inline CJK ruby vs space-separated standalone phoneme block
    ruby_vs_ph = analyze_lyrics_by_language("银行[hang] [sh ir]", rules_zh)
    assert [(m.display, m.kana) for m in ruby_vs_ph.morae] == [
        ("银", "yin"),
        ("行", "hang"),
        ("[sh ir]", "sh ir"),
    ]

    # Round-trip preservation of [sh ir] boundary in auto_detect_structure
    rt_rep = align_lyrics_to_notes(_make_notes(4), "你 [sh ir] zh/ba 好", rules_zh)
    _, rt_slots = auto_detect_structure(rt_rep.notes, preserve_lyrics=True)
    assert rt_slots[0].lyric_text == "你 [sh ir] zh/ba 好"

    # English mode: cross-lingual prefixes + explicit [phonemes] + standalone skip '/'
    rules_en = VocalRulesConfig(lyric_language="en", target_engine=EngineType.DIFFSINGER)
    en_line = "hello zh/ba ja/to en/hello / [hh ae l ow] [zh/sh zh/ir] [sh ir]"
    en_res = analyze_lyrics_by_language(en_line, rules_en)
    assert [(m.kind, m.display, m.kana) for m in en_res.morae] == [
        ("normal", "hel", "hh eh"),
        ("normal", "lo", "l ow"),
        ("normal", "zh/ba", "zh/ba"),
        ("normal", "ja/to", "ja/to"),
        ("normal", "en/hello", "en/hello"),
        ("skip", "/", "/"),
        ("normal", "[hh ae l ow]", "hh ae l ow"),
        ("normal", "[zh/sh zh/ir]", "zh/sh zh/ir"),
        ("normal", "[sh ir]", "sh ir"),
    ]


def test_chinese_full_hanzi_ranges_polyphone_alignment_and_custom_lyric_phonemes():
    rules_zh = VocalRulesConfig(lyric_language="zh", target_engine=EngineType.DIFFSINGER)

    # Simplified, Traditional, CJK Ext A, Compatibility Ideographs, lyric variants, iteration mark
    hanzi_text = "你好世界妳為愛夢樂銀行㐀㐁㐂㶚䶮豈更﨑𠮷夜々嗯哼欸〇"
    res = analyze_lyrics_by_language(hanzi_text, rules_zh)
    assert res.total_morae == len(hanzi_text)
    for ch, m in zip(hanzi_text, res.morae):
        assert m.display == ch
        assert m.kana in VALID_MANDARIN_PINYIN, f"Invalid pinyin for {ch!r}: {m.kana!r}"

    # Verify specific Ext A, compatibility, variant, and iteration readings
    by_idx = {i: m.kana for i, m in enumerate(res.morae)}
    assert by_idx[hanzi_text.index("㐂")] == "xi"
    assert by_idx[hanzi_text.index("䶮")] == "yan"
    assert by_idx[hanzi_text.index("豈")] == "qi"
    assert by_idx[hanzi_text.index("更")] == "geng"
    assert by_idx[hanzi_text.index("﨑")] == "qi"
    assert by_idx[hanzi_text.index("𠮷")] == "ji"
    assert by_idx[hanzi_text.index("々")] == "ye"

    # Polyphone override writes target_note.phoneme even when auto_fill_phonemes=False
    rules_no_auto = VocalRulesConfig(
        lyric_language="zh",
        target_engine=EngineType.DIFFSINGER,
        auto_fill_phonemes=False,
    )
    rep_poly = align_lyrics_to_notes(
        _make_notes(4),
        "银行 [sh ir] zh/ba",
        rules_no_auto,
        reading_overrides={"t_1": "xing"},
    )
    assert rep_poly.notes[0].lyric == "银" and rep_poly.notes[0].phoneme is None
    assert rep_poly.notes[1].lyric == "行" and rep_poly.notes[1].phoneme == "xing"
    assert rep_poly.notes[2].lyric == "[sh ir]" and rep_poly.notes[2].phoneme == "sh ir"
    assert rep_poly.notes[3].lyric == "zh/ba" and rep_poly.notes[3].phoneme == "zh/ba"

    # Single-note custom_lyric derivation for [sh ir], zh/ba, Hanzi, and inline ruby
    assert resolve_custom_lyric_phoneme("[sh ir]", "zh", True) == "sh ir"
    assert resolve_custom_lyric_phoneme("[zh/sh zh/ir]", "zh", True) == "zh/sh zh/ir"
    assert resolve_custom_lyric_phoneme("[hh ae l ow]", "en", True) == "hh ae l ow"
    assert resolve_custom_lyric_phoneme("zh/ba", "zh", True) == "zh/ba"
    assert resolve_custom_lyric_phoneme("ja/to", "zh", True) == "ja/to"
    assert resolve_custom_lyric_phoneme("en/hello", "zh", True) == "en/hello"
    assert resolve_custom_lyric_phoneme("zh/你", "zh", True) == "zh/ni"
    assert resolve_custom_lyric_phoneme("梦", "zh", True) == "meng"
    assert resolve_custom_lyric_phoneme("䶮", "zh", True) == "yan"
    assert resolve_custom_lyric_phoneme("﨑", "zh", True) == "qi"
    assert resolve_custom_lyric_phoneme("行(hang)", "zh", True) == "hang"

    custom_notes = _make_notes(6)
    custom_notes[0].custom_lyric = "[sh ir]"
    custom_notes[1].custom_lyric = "[zh/sh zh/ir]"
    custom_notes[2].custom_lyric = "zh/ba"
    custom_notes[3].custom_lyric = "ja/to"
    custom_notes[4].custom_lyric = "梦"
    custom_notes[5].custom_lyric = "行(hang)"
    rep_custom = align_lyrics_to_notes(custom_notes, "", rules_zh)
    assert [(n.lyric, n.phoneme) for n in rep_custom.notes] == [
        ("[sh ir]", "sh ir"),
        ("[zh/sh zh/ir]", "zh/sh zh/ir"),
        ("zh/ba", "zh/ba"),
        ("ja/to", "ja/to"),
        ("梦", "meng"),
        ("行(hang)", "hang"),
    ]


def test_chinese_concat_pinyin_and_openutau_linear_performance():
    rules_zh = VocalRulesConfig(lyric_language="zh", target_engine=EngineType.DIFFSINGER)

    # Boundary at 64 chars: <= 64 splits cleanly, > 64 skips DP without explosion
    res_64 = analyze_lyrics_by_language("a" * 64, rules_zh)
    assert res_64.total_morae == 64
    res_65 = analyze_lyrics_by_language("a" * 65, rules_zh)
    assert res_65.total_morae == 1

    t0 = time.perf_counter()
    r_long_concat = analyze_lyrics_by_language("nihao" * 2000, rules_zh)
    r_long_words = analyze_lyrics_by_language("nihao " * 1000, rules_zh)
    r_long_tones = analyze_lyrics_by_language("ni3hao3" * 500, rules_zh)
    r_long_apos = analyze_lyrics_by_language("xi'an'" * 500, rules_zh)
    r_bracket_flood = analyze_lyrics_by_language("[" * 6000 + "a" * 6000, rules_zh)
    r_unclosed_ph = analyze_lyrics_by_language("[" + ("a " * 3000) + "]", rules_zh)
    r_slash_flood = analyze_lyrics_by_language("zh/" * 2000, rules_zh)
    elapsed = time.perf_counter() - t0

    assert r_long_concat.total_morae == 1
    assert r_long_words.total_morae == 2000
    assert r_long_tones.total_morae == 1000
    assert r_long_apos.total_morae == 1000
    assert r_bracket_flood.total_morae == 1
    assert r_unclosed_ph.total_morae == 3000
    assert r_slash_flood.total_morae >= 1000
    assert elapsed < 1.5, f"Adversarial Mandarin/OpenUtau parsing too slow: {elapsed:.3f}s"


# ---------------------------------------------------------------------------
# 8. Four-level render language (note > slot > track > project) alignment & export
# ---------------------------------------------------------------------------

def test_four_level_slot_and_note_language_alignment():
    from app.core.models import PhraseSlot
    from app.japanese.aligner import align_structured_slots

    # Backward compatibility: PhraseSlot & NoteItem default lyric_language=None
    legacy_slot = PhraseSlot.model_validate({"id": "sl_old", "start_tick": 0, "end_tick": 960})
    legacy_note = NoteItem.model_validate({"id": "n_old", "start_pos": 0, "length": 480, "key_number": 60})
    assert legacy_slot.lyric_language is None
    assert legacy_note.lyric_language is None

    # Single track with 3 phrase slots: Slot 1 = zh, Slot 2 = ja, Slot 3 = en (project default = ja)
    notes = _make_notes(9, gap_at={4: 600, 7: 600})
    secs, slots = auto_detect_structure(notes, phrase_gap_ticks=360, section_gap_ticks=2400, preserve_lyrics=False)
    assert len(slots) == 3

    slots[0].lyric_language = "zh"
    slots[0].lyric_text = "月光洒在"
    slots[1].lyric_language = "ja"
    slots[1].lyric_text = "さくら"
    slots[2].lyric_language = "en"
    slots[2].lyric_text = "starlight"

    rules_ds = VocalRulesConfig(lyric_language="ja", target_engine=EngineType.DIFFSINGER)
    rep = align_structured_slots(notes, secs, slots, rules_ds)

    assert [n.lyric for n in rep.notes[:4]] == ["月", "光", "洒", "在"]
    assert [n.phoneme for n in rep.notes[:4]] == ["yue", "guang", "sa", "zai"]
    assert [n.lyric for n in rep.notes[4:7]] == ["さ", "く", "ら"]
    assert [n.phoneme for n in rep.notes[4:7]] == [None, None, None]
    assert [n.lyric for n in rep.notes[7:9]] == ["star", "light"]
    assert [n.phoneme for n in rep.notes[7:9]] == ["s t aa r", "l ay t"]
    assert [sl.lyric_language for sl in rep.slots] == ["zh", "ja", "en"]

    # Same 3-slot track under V4 derives VOCALOID X-SAMPA for the ja slot
    rules_v4 = VocalRulesConfig(lyric_language="ja", target_engine=EngineType.V4)
    rep_v4 = align_structured_slots(notes, secs, slots, rules_v4)
    assert [n.phoneme for n in rep_v4.notes[4:7]] == ["s a", "k M", "4 a"]

    # Single-note explicit lyric_language override within the same slot (normal, custom_lyric, locked, custom_phoneme)
    mix_notes = _make_notes(5)
    mix_secs, mix_slots = auto_detect_structure(mix_notes, phrase_gap_ticks=360, preserve_lyrics=False)
    mix_slots[0].lyric_language = "zh"
    mix_slots[0].lyric_text = "月月star"

    mix_notes[0].lyric_language = "zh"
    mix_notes[1].lyric_language = "ja"  # auto-aligned Hanzi '月' overridden to Japanese
    mix_notes[2].lyric_language = "en"  # auto-aligned 'star' overridden to English
    mix_notes[3].custom_lyric = "月"
    mix_notes[3].lyric_language = "zh"
    mix_notes[4].locked = True
    mix_notes[4].lyric = "star"
    mix_notes[4].lyric_language = "en"

    rep_mix_ds = align_structured_slots(mix_notes, mix_secs, mix_slots, rules_ds)
    assert rep_mix_ds.notes[0].lyric == "月" and rep_mix_ds.notes[0].phoneme == "yue"
    assert rep_mix_ds.notes[0].lyric_language == "zh"
    assert rep_mix_ds.notes[1].lyric == "月" and rep_mix_ds.notes[1].phoneme == "つき"
    assert rep_mix_ds.notes[1].lyric_language == "ja"
    assert rep_mix_ds.notes[2].lyric == "star" and rep_mix_ds.notes[2].phoneme == "s t aa r"
    assert rep_mix_ds.notes[2].lyric_language == "en"
    assert rep_mix_ds.notes[3].lyric == "月" and rep_mix_ds.notes[3].phoneme == "yue"
    assert rep_mix_ds.notes[3].lyric_language == "zh"
    assert rep_mix_ds.notes[4].lyric == "star" and rep_mix_ds.notes[4].phoneme == "s t aa r"
    assert rep_mix_ds.notes[4].lyric_language == "en"

    # Under V4, Hanzi '月' with lyric_language='ja' derives VOCALOID Japanese X-SAMPA
    rep_mix_v4 = align_structured_slots(mix_notes, mix_secs, mix_slots, rules_v4)
    assert rep_mix_v4.notes[1].phoneme == "ts M k' i"
    assert rep_mix_v4.notes[1].lyric_language == "ja"

    # Japanese track/slot with single-note custom_lyric='月' and lyric_language='zh' -> 'yue',
    # plus custom_phoneme always wins, plus emptying slot text MUST preserve n.lyric_language,
    # plus orphan note outside slot preserves lyric_language and derives phoneme
    ja_notes = _make_notes(4, gap_at={3: 960})
    ja_secs, ja_slots = auto_detect_structure(ja_notes[:3], phrase_gap_ticks=360, preserve_lyrics=False)
    ja_slots[0].lyric_language = "ja"
    ja_slots[0].lyric_text = "さくら"
    ja_notes[0].custom_lyric = "月"
    ja_notes[0].lyric_language = "zh"
    ja_notes[1].lyric_language = "en"
    ja_notes[1].custom_phoneme = "k ae t"
    ja_notes[3].custom_lyric = "月"
    ja_notes[3].lyric_language = "zh"  # orphan note outside slot 0

    rep_ja_ov = align_structured_slots(ja_notes, ja_secs, ja_slots, rules_ds)
    assert rep_ja_ov.notes[0].lyric == "月" and rep_ja_ov.notes[0].phoneme == "yue"
    assert rep_ja_ov.notes[0].lyric_language == "zh"
    assert rep_ja_ov.notes[1].phoneme == "k ae t" and rep_ja_ov.notes[1].lyric_language == "en"
    assert rep_ja_ov.notes[3].slot_id is None
    assert rep_ja_ov.notes[3].phoneme == "yue" and rep_ja_ov.notes[3].lyric_language == "zh"

    # Clearing slot text must NEVER wipe out explicit note.lyric_language
    ja_slots[0].lyric_text = ""
    ja_notes[2].lyric_language = "zh"
    rep_empty = align_structured_slots(ja_notes, ja_secs, ja_slots, rules_ds)
    assert rep_empty.notes[2].lyric == ""
    assert rep_empty.notes[2].lyric_language == "zh"


def test_four_level_language_cross_engine_export(tmp_path: Path):
    from libresvip.plugins.acep import acep_io
    from app.japanese.aligner import align_structured_slots

    notes = _make_notes(7, gap_at={2: 600, 5: 600})
    secs, slots = auto_detect_structure(notes, phrase_gap_ticks=360, section_gap_ticks=2400, preserve_lyrics=False)
    assert len(slots) == 3

    # Track default = zh (overriding project default = ja), Slot 0 inherits zh, Slot 1 = ja, Slot 2 = en
    slots[0].lyric_language = None
    slots[0].lyric_text = "你好"
    slots[1].lyric_language = "ja"
    slots[1].lyric_text = "さくら"
    slots[2].lyric_language = "en"
    slots[2].lyric_text = "starlight"

    rules_zh = VocalRulesConfig(lyric_language="zh", target_engine=EngineType.DIFFSINGER)
    aligned = align_structured_slots(notes, secs, slots, rules_zh)

    proj = create_empty_project()
    proj.name = "MixedFourLevel"
    proj.rules = VocalRulesConfig(lyric_language="ja", target_engine=EngineType.SYNTHV)
    proj.tracks[0].lyric_language = "zh"
    proj.tracks[0].notes = aligned.notes
    proj.tracks[0].sections = aligned.sections
    proj.tracks[0].slots = aligned.slots

    # 1. SynthV (.svp): track database uses mandarin; ja/en slot notes receive note-level languageOverride
    svp_raw, svp_name = export_project_to_bytes(proj, EngineType.SYNTHV)
    svp = json.loads(svp_raw.rstrip(b"\x00").decode("utf-8"))
    assert svp["tracks"][0]["mainRef"]["database"]["languageOverride"] == "mandarin"
    svp_notes = svp["tracks"][0]["mainGroup"]["notes"]
    assert len(svp_notes) == 7
    assert "languageOverride" not in svp_notes[0]["attributes"]
    assert svp_notes[2]["attributes"]["languageOverride"] == "japanese"
    assert svp_notes[2]["attributes"]["phonesetOverride"] == "romaji"
    assert svp_notes[5]["attributes"]["languageOverride"] == "english"
    assert svp_notes[5]["attributes"]["phonesetOverride"] == "arpabet"
    assert len(import_project_from_bytes(svp_name, svp_raw).tracks[0].notes) == 7

    # 2. VOCALOID 4 (.vsqx): track bs=4 (zh), per-note native phonemes for zh/ja/en
    vsqx_raw, vsqx_name = export_project_to_bytes(proj, EngineType.V4)
    vsqx_xml = vsqx_raw.decode("utf-8")
    assert "<bs>4</bs>" in vsqx_xml
    assert "<y><![CDATA[你]]></y>" in vsqx_xml
    assert "<p><![CDATA[s a]]></p>" in vsqx_xml
    assert "<p><![CDATA[k M]]></p>" in vsqx_xml
    assert "<p><![CDATA[4 a]]></p>" in vsqx_xml
    assert "<p><![CDATA[s t aa r]]></p>" in vsqx_xml
    assert len(import_project_from_bytes(vsqx_name, vsqx_raw).tracks[0].notes) == 7

    # 3. VOCALOID 6 (.vpr): per-note langID (4=zh, 0=ja, 1=en)
    vpr_raw, vpr_name = export_project_to_bytes(proj, EngineType.V6)
    vpr_path = tmp_path / vpr_name
    vpr_path.write_bytes(vpr_raw)
    with zipfile.ZipFile(vpr_path) as zf:
        seq = json.loads(zf.read("Project/sequence.json").decode("utf-8"))
    vpr_notes = seq["tracks"][0]["parts"][0]["notes"]
    assert [n["langID"] for n in vpr_notes] == [4, 4, 0, 0, 0, 1, 1]
    assert vpr_notes[2]["phoneme"] == "s a"
    assert vpr_notes[5]["phoneme"] == "s t aa r"
    assert len(import_project_from_bytes(vpr_name, vpr_raw).tracks[0].notes) == 7

    # 4. ACE Studio (.acep): per-note CHN / JPN / ENG language attributes
    acep_raw, acep_name = export_project_to_bytes(proj, EngineType.ACE)
    acep_path = tmp_path / acep_name
    acep_path.write_bytes(acep_raw)
    acep_data = acep_io.decompress_ace_studio_project(acep_path)
    ace_notes = [
        n
        for pat in acep_data["tracks"][0]["patterns"]
        for n in pat["notes"]
    ]
    assert [n["language"] for n in ace_notes] == ["CHN", "CHN", "JPN", "JPN", "JPN", "ENG", "ENG"]
    assert len(import_project_from_bytes(acep_name, acep_raw).tracks[0].notes) == 7

    # 5. DiffSinger (.ds): mixed zh + ja + en phonemes
    ds_raw, ds_name = export_project_to_bytes(proj, EngineType.DIFFSINGER)
    ds_items = json.loads(ds_raw.decode("utf-8"))
    all_ph_seq = " ".join(item["ph_seq"] for item in ds_items)
    assert "n i" in all_ph_seq
    assert "s a" in all_ph_seq
    assert "s t aa r" in all_ph_seq
    assert len(import_project_from_bytes(ds_name, ds_raw).tracks[0].notes) == 7
