"""Tests for Japanese morphological vocal analyzer, mora splitting, phoneme mapping, and alignment."""

from app.core.models import (
    ChoonStrategy,
    EngineType,
    KanaOutputMode,
    NoteItem,
    ParticleRules,
    SokuonStrategy,
    VocalRulesConfig,
)
from app.japanese.aligner import (
    align_lyrics_to_notes,
    align_slots_to_notes,
    auto_detect_structure,
    format_clipboard_text,
)
from app.japanese.analyzer import analyze_japanese_lyrics, split_hiragana_to_morae
from app.japanese.phonemes import resolve_vocaloid_phoneme, trailing_vowel_hiragana


def _make_notes(count: int, step: int = 480, length: int = 480, gap_at: dict[int, int] | None = None) -> list[NoteItem]:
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
            )
        )
        pos += step
    return notes


def test_mora_splitting_combines_yoon_and_modern_kana():
    assert split_hiragana_to_morae("きょうふぁんたじー") == ["きょ", "う", "ふぁ", "ん", "た", "じ", "ー"]
    assert split_hiragana_to_morae("てぃーたいむずっと") == ["てぃ", "ー", "た", "い", "む", "ず", "っ", "と"]
    assert split_hiragana_to_morae("ゔぁいおりん") == ["ゔぁ", "い", "お", "り", "ん"]


def test_particle_rules_and_ateji_ruby():
    rules = VocalRulesConfig(
        target_engine=EngineType.V4,
        particles=ParticleRules(ha_to_wa=True, he_to_e=True, wo_to_o=True),
    )
    res = analyze_japanese_lyrics("今日は空へ運命(さだめ)を行く", rules)
    mora_kanas = [m.kana for m in res.morae if m.kind != "newline"]
    # 今日(きょう) は(わ) 空(そら) へ(え) 運命(さだめ) を(お) 行く(いく)
    assert mora_kanas == ["きょ", "う", "わ", "そ", "ら", "え", "さ", "だ", "め", "お", "い", "く"]
    # Check multi-reading candidates exist on 今日 and 行く
    kyou_tokens = [t for t in res.tokens if t.surface == "今日"]
    assert kyou_tokens and "きょう" in kyou_tokens[0].candidates
    iku_tokens = [t for t in res.tokens if t.surface == "行く"]
    assert iku_tokens and "ゆく" in iku_tokens[0].candidates


def test_reading_override_and_kana_modes():
    rules = VocalRulesConfig(target_engine=EngineType.V4, kana_mode=KanaOutputMode.ROMAJI)
    first = analyze_japanese_lyrics("明日行く", rules)
    asu_tok = next(t for t in first.tokens if t.surface == "明日")
    iku_tok = next(t for t in first.tokens if t.surface == "行く")

    overridden = analyze_japanese_lyrics(
        "明日行く",
        rules,
        reading_overrides={asu_tok.id: "あす", iku_tok.id: "ゆく"},
    )
    displays = [m.display for m in overridden.morae]
    assert displays == ["a", "su", "yu", "ku"]


def test_sokuon_strategies_for_v4_and_cevio():
    notes = _make_notes(6)

    # V4 shorten_prev: っ trims previous note tail without consuming a note
    v4_rules = VocalRulesConfig(
        target_engine=EngineType.V4,
        sokuon_strategy=SokuonStrategy.SHORTEN_PREV,
        shorten_sokuon_ticks=80,
    )
    rep_v4 = align_lyrics_to_notes(notes, "ずっとまって", v4_rules)
    assert [n.lyric for n in rep_v4.notes[:4]] == ["ず", "と", "ま", "て"]
    assert rep_v4.notes[0].length == 400
    assert rep_v4.notes[0].is_sokuon_trimmed is True
    assert rep_v4.notes[2].length == 400

    # CeVIO native: っ occupies its own note
    cevio_rules = VocalRulesConfig(
        target_engine=EngineType.CEVIO,
        sokuon_strategy=SokuonStrategy.NATIVE,
    )
    rep_cevio = align_lyrics_to_notes(notes, "ずっとまって", cevio_rules)
    assert [n.lyric for n in rep_cevio.notes] == ["ず", "っ", "と", "ま", "っ", "て"]


def test_choon_expand_vowel_and_slur_span_reflow():
    notes = _make_notes(7)
    # Expand ー into trailing vowel
    rules_expand = VocalRulesConfig(
        target_engine=EngineType.V4,
        choon_strategy=ChoonStrategy.EXPAND_VOWEL,
    )
    rep = align_lyrics_to_notes(notes, "らーりーるー", rules_expand)
    assert [n.lyric for n in rep.notes[:6]] == ["ら", "あ", "り", "い", "る", "う"]
    assert trailing_vowel_hiragana("きゃ") == "あ"
    assert trailing_vowel_hiragana("しゅ") == "う"

    # Dragged slur_spans on first mora extends across 2 extra notes and shifts subsequent lyrics
    rules_cevio = VocalRulesConfig(target_engine=EngineType.CEVIO)
    base_analysis = analyze_japanese_lyrics("そら", rules_cevio)
    first_mora_id = base_analysis.morae[0].id
    rep_slur = align_lyrics_to_notes(notes, "そら", rules_cevio, slur_spans={first_mora_id: 2})
    assert [n.lyric for n in rep_slur.notes[:4]] == ["そ", "ー", "ー", "ら"]
    assert rep_slur.notes[1].is_slur is True
    assert rep_slur.notes[2].is_slur is True
    assert format_clipboard_text(rep_slur.notes, EngineType.CEVIO) == "そ ー ー ら"
    assert format_clipboard_text(rep_slur.notes, EngineType.V4) == "そ - - ら"
    assert format_clipboard_text(rep_slur.notes, EngineType.OPENUTAU) == "そ + + ら"

    from app.japanese.phonemes import slur_symbol_for_engine

    assert slur_symbol_for_engine(EngineType.OPENUTAU) == "-"


def test_newline_rest_alignment():
    # Phrase 1: 4 notes, then a 480-tick rest before note index 4
    notes = _make_notes(8, step=480, length=480, gap_at={4: 480})
    rules = VocalRulesConfig(
        target_engine=EngineType.V4,
        newline_align_rest=True,
        rest_threshold_ticks=240,
    )
    # Line 1 has only 2 morae, line 2 should jump straight to note index 4
    rep = align_lyrics_to_notes(notes, "そら\nうみかぜ", rules)
    assert rep.notes[0].lyric == "そ"
    assert rep.notes[1].lyric == "ら"
    assert rep.notes[2].lyric == ""
    assert rep.notes[3].lyric == ""
    assert [n.lyric for n in rep.notes[4:8]] == ["う", "み", "か", "ぜ"]


def test_vocaloid_xsampa_phoneme_resolution():
    assert resolve_vocaloid_phoneme("あ") == "a"
    assert resolve_vocaloid_phoneme("う") == "M"
    assert resolve_vocaloid_phoneme("きゃ") == "k' a"
    assert resolve_vocaloid_phoneme("ふぁ") == "p\\ a"
    assert resolve_vocaloid_phoneme("ん") == "N\\"
    assert resolve_vocaloid_phoneme("っ") == "cl"
    assert resolve_vocaloid_phoneme("-") == "-"


def test_structured_sections_slots_isolation_and_custom_inline_override():
    # 2 phrases in Section I (480 gap), then 1440 gap -> Section II with 1 phrase
    notes = _make_notes(9, step=480, length=480, gap_at={3: 480, 6: 1440})
    sections, slots = auto_detect_structure(notes, phrase_gap_ticks=360, section_gap_ticks=1200, preserve_lyrics=False)
    assert len(sections) == 2
    assert len(slots) == 3

    # Slot 0 has 3 notes, intentionally overflow with 5 morae -> must NEVER bleed into Slot 1 or 2!
    slots[0].lyric_text = "あいうえお"
    slots[1].lyric_text = ""  # Pre-allocated blank slot stays empty!
    slots[2].lyric_text = "さしす"

    # Manually inline-override note[7] inside slot 2
    notes[7].custom_lyric = "にゃ"
    notes[7].custom_phoneme = "J a"

    rep = align_slots_to_notes(notes, sections, slots, VocalRulesConfig(target_engine=EngineType.V4))
    assert len(rep.slot_reports[slots[0].id].overflow_morae) == 2
    assert [n.lyric for n in rep.notes[0:3]] == ["あ", "い", "う"]
    assert [n.lyric for n in rep.notes[3:6]] == ["", "", ""]  # Zero bleed!
    assert rep.notes[6].lyric == "さ"
    assert rep.notes[7].lyric == "にゃ"  # Inline custom override preserved in-place!
    assert rep.notes[7].phoneme == "J a"
    assert rep.notes[8].lyric == "す"  # Subsequent note stays aligned without shifting!
    assert len(rep.slot_reports[slots[2].id].overflow_morae) == 0


def test_inline_custom_lyric_and_locked_note_replace_in_place_without_shifting():
    # 1. Inline custom_lyric replaces note 1 in-place; clearing it restores original mora
    notes = _make_notes(4)
    rules = VocalRulesConfig(target_engine=EngineType.V4)
    notes[1].custom_lyric = "え"
    rep_custom = align_lyrics_to_notes(notes, "あいして", rules)
    assert [n.lyric for n in rep_custom.notes] == ["あ", "え", "し", "て"]
    assert len(rep_custom.overflow_morae) == 0

    cleared = [n.model_copy(deep=True) for n in rep_custom.notes]
    cleared[1].custom_lyric = None
    rep_restored = align_lyrics_to_notes(cleared, "あいして", rules)
    assert [n.lyric for n in rep_restored.notes] == ["あ", "い", "し", "て"]

    # 2. Locked note preserves its lyric in-place when slot text is updated
    locked_notes = _make_notes(4)
    locked_notes[1].lyric = "お"
    locked_notes[1].locked = True
    rep_lock1 = align_lyrics_to_notes(locked_notes, "あいして", rules)
    assert [n.lyric for n in rep_lock1.notes] == ["あ", "お", "し", "て"]
    assert len(rep_lock1.overflow_morae) == 0

    rep_lock2 = align_lyrics_to_notes(rep_lock1.notes, "かきくけ", rules)
    assert [n.lyric for n in rep_lock2.notes] == ["か", "お", "く", "け"]
    assert len(rep_lock2.overflow_morae) == 0

    # 3. custom_lyric cooperates cleanly with slur_spans (on head note or slur note)
    slur_seed = align_lyrics_to_notes(_make_notes(4), "あい", rules)
    first_mora_id = slur_seed.morae[0].id
    head_custom = _make_notes(4)
    head_custom[0].custom_lyric = "お"
    rep_head_slur = align_lyrics_to_notes(
        head_custom,
        "あい",
        rules,
        slur_spans={first_mora_id: 1},
    )
    assert [n.lyric for n in rep_head_slur.notes] == ["お", "-", "い", ""]

    body_custom = _make_notes(4)
    body_custom[1].custom_lyric = "え"
    rep_body_slur = align_lyrics_to_notes(
        body_custom,
        "あい",
        rules,
        slur_spans={first_mora_id: 1},
    )
    assert [n.lyric for n in rep_body_slur.notes] == ["あ", "え", "い", ""]

    # 4. custom_lyric vowel propagates to following choon under EXPAND_VOWEL
    vowel_notes = _make_notes(3)
    vowel_notes[0].custom_lyric = "こ"
    vowel_rules = VocalRulesConfig(
        target_engine=EngineType.V4,
        choon_strategy=ChoonStrategy.EXPAND_VOWEL,
    )
    rep_vowel = align_lyrics_to_notes(vowel_notes, "あーい", vowel_rules)
    assert [n.lyric for n in rep_vowel.notes] == ["こ", "お", "い"]

    # 5. Protected notes consume '/' skip placeholders in-place and clear is_skipped
    skip_notes = _make_notes(5)
    skip_notes[0].custom_lyric = "ん"
    skip_notes[0].is_skipped = True
    skip_notes[2].custom_lyric = "え"
    skip_notes[2].is_skipped = True
    rep_skip = align_lyrics_to_notes(skip_notes, "/あ/いう", rules)
    assert [n.lyric for n in rep_skip.notes] == ["ん", "あ", "え", "い", "う"]
    assert rep_skip.notes[0].is_skipped is False
    assert rep_skip.notes[2].is_skipped is False
    assert len(rep_skip.overflow_morae) == 0


def test_align_slots_preserves_explicit_section_membership_and_manual_section_order():
    notes = _make_notes(9, step=480, length=480, gap_at={3: 480, 6: 1440})
    sections, slots = auto_detect_structure(
        notes, phrase_gap_ticks=360, section_gap_ticks=1200, preserve_lyrics=False
    )
    assert len(sections) == 2
    assert len(slots) == 3

    # Manually move slot[1] into section[1] even if section[0] still overlaps its ticks,
    # and manually swap section indices (section[1] becomes index 0, section[0] becomes index 1).
    sec0, sec1 = sections[0], sections[1]
    slots[1].section_id = sec1.id
    sec1.index = 0
    sec0.index = 1

    rep = align_slots_to_notes(notes, sections, slots, VocalRulesConfig(target_engine=EngineType.V4))
    assert [s.id for s in rep.sections] == [sec1.id, sec0.id]
    assert [s.index for s in rep.sections] == [0, 1]
    slot_map = {sl.id: sl for sl in rep.slots}
    assert slot_map[slots[1].id].section_id == sec1.id
    assert slot_map[slots[0].id].section_id == sec0.id

    # Orphan slot fallback must still resolve monotonically by tick even after manual section reorder
    orphan_slots = [sl.model_copy(deep=True) for sl in rep.slots]
    orphan_slots[0].section_id = "missing_section"
    rep_orphan = align_slots_to_notes(notes, rep.sections, orphan_slots, VocalRulesConfig(target_engine=EngineType.V4))
    orphan_map = {sl.id: sl for sl in rep_orphan.slots}
    assert orphan_map[orphan_slots[0].id].section_id == sec0.id

    # When sections is empty, invalid section_id is cleared to None
    rep_empty_sec = align_slots_to_notes(notes, [], orphan_slots, VocalRulesConfig(target_engine=EngineType.V4))
    assert all(sl.section_id is None for sl in rep_empty_sec.slots)


