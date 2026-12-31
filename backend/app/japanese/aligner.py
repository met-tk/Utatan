"""Alignment engine: phrase-slot auto-detection, per-slot Japanese lyric alignment, and clipboard export."""

from __future__ import annotations

import uuid
from typing import Optional

from app.core.models import (
    AlignmentReport,
    ChoonStrategy,
    EngineType,
    KanaOutputMode,
    MoraUnit,
    NoteItem,
    PhraseSlot,
    SectionItem,
    SlotAlignmentDetail,
    SokuonStrategy,
    StructuredAlignmentReport,
    VocalRulesConfig,
)
from app.japanese.analyzer import analyze_lyrics_by_language
from app.japanese.multilang import resolve_custom_lyric_phoneme
from app.japanese.phonemes import (
    hiragana_to_katakana,
    kana_to_romaji,
    resolve_engine_phoneme,
    slur_symbol_for_engine,
    trailing_vowel_hiragana,
)

SECTION_PALETTE = [
    "#2DD4BF",  # Teal
    "#38BDF8",  # Ice Blue
    "#A78BFA",  # Violet
    "#F59E0B",  # Amber
    "#FB7185",  # Rose
    "#34D399",  # Emerald
]

ROMAN_LABELS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]


def _roman(idx: int) -> str:
    return ROMAN_LABELS[idx] if idx < len(ROMAN_LABELS) else f"S{idx + 1}"


def _format_lyric(kana: str, mode: KanaOutputMode, engine: EngineType) -> str:
    if kana in ("-", "ー", "br", ""):
        return kana
    if mode == KanaOutputMode.KATAKANA:
        return hiragana_to_katakana(kana)
    if mode == KanaOutputMode.ROMAJI:
        return kana_to_romaji(kana)
    return kana


def auto_detect_structure(
    notes: list[NoteItem],
    phrase_gap_ticks: int = 360,
    section_gap_ticks: int = 1200,
    max_phrases_per_section: int = 4,
    preserve_lyrics: bool = True,
) -> tuple[list[SectionItem], list[PhraseSlot]]:
    """
    Automatically segment a melody MIDI into structured Sections (I, II, III...)
    and PhraseSlots (01, 02, 03...) based on musical rest boundaries.
    """
    if not notes:
        sec_id = f"sec_{uuid.uuid4().hex[:8]}"
        slot_id = f"slot_{uuid.uuid4().hex[:8]}"
        return (
            [SectionItem(id=sec_id, index=0, label="I", color=SECTION_PALETTE[0], start_tick=0, end_tick=1920)],
            [PhraseSlot(id=slot_id, section_id=sec_id, index=0, start_tick=0, end_tick=1920, lyric_text="")],
        )

    sorted_notes = sorted(notes, key=lambda n: (n.start_pos, n.key_number))

    # 1. Group consecutive notes into phrases whenever a rest >= phrase_gap_ticks occurs
    phrase_groups: list[list[NoteItem]] = [[sorted_notes[0]]]
    gap_before_phrase: list[int] = [0]

    for i in range(1, len(sorted_notes)):
        prev = sorted_notes[i - 1]
        curr = sorted_notes[i]
        gap = curr.start_pos - (prev.start_pos + prev.length)
        if gap >= phrase_gap_ticks:
            phrase_groups.append([curr])
            gap_before_phrase.append(gap)
        else:
            phrase_groups[-1].append(curr)

    # 2. Group phrases into musical sections by large rest gaps or phrase-count cadence
    section_groups: list[list[list[NoteItem]]] = [[phrase_groups[0]]]
    for p_idx in range(1, len(phrase_groups)):
        gap = gap_before_phrase[p_idx]
        if gap >= section_gap_ticks or len(section_groups[-1]) >= max_phrases_per_section:
            section_groups.append([phrase_groups[p_idx]])
        else:
            section_groups[-1].append(phrase_groups[p_idx])

    sections: list[SectionItem] = []
    slots: list[PhraseSlot] = []
    global_slot_idx = 0

    for s_idx, sec_phrases in enumerate(section_groups):
        sec_id = f"sec_{uuid.uuid4().hex[:8]}"
        sec_start = sec_phrases[0][0].start_pos
        sec_end = max(n.start_pos + n.length for grp in sec_phrases for n in grp)
        sections.append(
            SectionItem(
                id=sec_id,
                index=s_idx,
                label=_roman(s_idx),
                color=SECTION_PALETTE[s_idx % len(SECTION_PALETTE)],
                start_tick=sec_start,
                end_tick=sec_end,
            )
        )
        for grp in sec_phrases:
            slot_start = grp[0].start_pos
            slot_end = max(n.start_pos + n.length for n in grp)
            lyric_guess = ""
            if preserve_lyrics:
                pieces = [
                    (n.custom_lyric or n.lyric).strip()
                    for n in grp
                    if (n.custom_lyric or n.lyric) and (n.custom_lyric or n.lyric).strip() and not n.is_skipped
                ]
                # Preserve syllable boundaries when notes contain Latin/Romaji lyrics (e.g. 'ha', 'ru', 'ka')
                # so SudachiPy does not collapse an entire phrase into a single unknown word.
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
                lyric_guess = "".join(out_parts)
            slots.append(
                PhraseSlot(
                    id=f"slot_{uuid.uuid4().hex[:8]}",
                    section_id=sec_id,
                    index=global_slot_idx,
                    start_tick=slot_start,
                    end_tick=slot_end,
                    lyric_text=lyric_guess,
                )
            )
            global_slot_idx += 1

    return sections, slots


def _resolve_non_japanese_custom_phoneme(
    lyric: str,
    lyric_language: str,
    auto_fill: bool,
) -> Optional[str]:
    return resolve_custom_lyric_phoneme(
        lyric=lyric,
        lyric_language=lyric_language,
        auto_fill=auto_fill,
    )


def _contains_cjk_kanji(text: str) -> bool:
    for ch in text:
        code = ord(ch)
        if (
            0x3400 <= code <= 0x4DBF
            or 0x4E00 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF
            or 0x20000 <= code <= 0x2EBEF
        ):
            return True
    return False


def _derive_note_phoneme_for_language(
    lyric: str,
    note_lang: str,
    rules: VocalRulesConfig,
    prev_kana: Optional[str] = None,
) -> Optional[str]:
    """Derive engine-appropriate phoneme for a single note under its effective language."""
    s = (lyric or "").strip()
    if not s:
        return None
    if note_lang == "ja":
        if s.startswith("[") or (s[0].isascii() and "/" in s):
            explicit_block = resolve_custom_lyric_phoneme(s, "ja", auto_fill=False)
            if explicit_block is not None:
                return explicit_block
        if not rules.auto_fill_phonemes:
            return None
        if s in ("-", "ー", "っ", "br"):
            return resolve_engine_phoneme(
                engine=rules.target_engine,
                lyric=s,
                prev_lyric=prev_kana,
                auto_fill=True,
            )
        if _contains_cjk_kanji(s):
            ja_rules = (
                rules
                if rules.lyric_language == "ja"
                else rules.model_copy(update={"lyric_language": "ja"})
            )
            ja_analysis = analyze_lyrics_by_language(s, ja_rules)
            hira_reading = "".join(
                m.kana for m in ja_analysis.morae if m.kind not in ("newline", "skip")
            )
            if hira_reading:
                if rules.target_engine in (EngineType.V4, EngineType.V6):
                    return resolve_engine_phoneme(
                        engine=rules.target_engine,
                        lyric=hira_reading,
                        prev_lyric=prev_kana,
                        auto_fill=True,
                    )
                return hira_reading
        if s.isascii() and s.isalpha() and rules.target_engine in (EngineType.V4, EngineType.V6):
            try:
                import wanakana

                hira_rom = wanakana.to_hiragana(s.lower())
                if hira_rom and not hira_rom.isascii():
                    return resolve_engine_phoneme(
                        engine=rules.target_engine,
                        lyric=hira_rom,
                        prev_lyric=prev_kana,
                        auto_fill=True,
                    )
            except Exception:
                pass
        return resolve_engine_phoneme(
            engine=rules.target_engine,
            lyric=s,
            prev_lyric=prev_kana,
            auto_fill=True,
        )
    return _resolve_non_japanese_custom_phoneme(s, note_lang, rules.auto_fill_phonemes)


def align_lyrics_to_notes(
    notes: list[NoteItem],
    raw_lyric_text: str,
    rules: VocalRulesConfig,
    anchor_note_index: int = 0,
    slur_spans: Optional[dict[str, int]] = None,
    reading_overrides: Optional[dict[str, str]] = None,
    id_prefix: str = "",
) -> AlignmentReport:
    """
    Flow analyzed morae/syllables (Japanese, Chinese, or English) onto sorted melody notes.
    Honors locked notes and user inline custom_lyric / custom_phoneme overrides.
    """
    spans = slur_spans or {}
    analysis = analyze_lyrics_by_language(raw_lyric_text, rules, reading_overrides=reading_overrides)
    is_japanese = rules.lyric_language == "ja"

    # Optionally namespace token/mora IDs per slot so IDs are globally unique across all slots
    if id_prefix:
        for t in analysis.tokens:
            t.id = f"{id_prefix}_{t.id}"
            t.mora_ids = [f"{id_prefix}_{mid}" for mid in t.mora_ids]
        for m in analysis.morae:
            m.id = f"{id_prefix}_{m.id}"
            if m.token_id:
                m.token_id = f"{id_prefix}_{m.token_id}"

    token_pos_by_id: dict[str, str] = {t.id: t.pos for t in analysis.tokens}
    overridden_token_ids: set[str] = set()
    if reading_overrides:
        for raw_tid in reading_overrides:
            overridden_token_ids.add(f"{id_prefix}_{raw_tid}" if id_prefix else raw_tid)
            overridden_token_ids.add(raw_tid)

    sorted_notes = sorted(
        [n.model_copy(deep=True) for n in notes],
        key=lambda x: (x.start_pos, x.key_number),
    )

    for n in sorted_notes:
        if n.original_length is None:
            n.original_length = n.length
        elif n.is_sokuon_trimmed:
            n.length = n.original_length
            n.is_sokuon_trimmed = False

    engine = rules.target_engine
    slur_sym = slur_symbol_for_engine(engine)

    # Helper to apply inline custom overrides cleanly (never clobbering n.lyric_language)
    def apply_custom_if_present(n: NoteItem, prev_kana: Optional[str]) -> bool:
        if n.custom_lyric is not None:
            n.lyric = n.custom_lyric
            n.is_slur = n.custom_lyric in ("-", "ー")
            n.is_skipped = False
            note_eff_lang = n.lyric_language or rules.lyric_language
            if n.custom_phoneme is not None:
                n.phoneme = n.custom_phoneme
            else:
                n.phoneme = _derive_note_phoneme_for_language(
                    lyric=n.custom_lyric,
                    note_lang=note_eff_lang,
                    rules=rules,
                    prev_kana=prev_kana,
                )
            return True
        return False

    def apply_locked_or_custom(n: NoteItem, prev_kana: Optional[str]) -> bool:
        if apply_custom_if_present(n, prev_kana):
            return True
        if n.locked:
            if n.custom_phoneme is not None:
                n.phoneme = n.custom_phoneme
            elif n.lyric_language is not None and n.lyric:
                n.phoneme = _derive_note_phoneme_for_language(
                    lyric=n.lyric,
                    note_lang=n.lyric_language,
                    rules=rules,
                    prev_kana=prev_kana,
                )
        return False

    anchor = max(0, min(anchor_note_index, len(sorted_notes)))
    if not raw_lyric_text.strip():
        # Clear non-locked / non-custom notes cleanly when slot text is emptied
        prev_k: Optional[str] = None
        assigned = 0
        for idx in range(anchor, len(sorted_notes)):
            n = sorted_notes[idx]
            if apply_custom_if_present(n, prev_k):
                assigned += 1
                prev_k = n.lyric
                continue
            if not n.locked:
                n.lyric = ""
                n.phoneme = None
                n.is_slur = False
                n.is_skipped = False
                n.token_id = None
                n.mora_id = None
                n.surface = None
                n.reading_candidates = []
            elif n.lyric:
                if n.custom_phoneme is not None:
                    n.phoneme = n.custom_phoneme
                elif n.lyric_language is not None:
                    n.phoneme = _derive_note_phoneme_for_language(
                        lyric=n.lyric,
                        note_lang=n.lyric_language,
                        rules=rules,
                        prev_kana=prev_k,
                    )
                assigned += 1
                prev_k = n.lyric
        return AlignmentReport(
            notes=sorted_notes,
            tokens=analysis.tokens,
            morae=analysis.morae,
            assigned_count=assigned,
            overflow_morae=[],
            unfilled_note_ids=[n.id for n in sorted_notes if not n.lyric],
            mora_to_note_ids={},
        )

    for idx in range(anchor, len(sorted_notes)):
        n = sorted_notes[idx]
        if not n.locked and n.custom_lyric is None:
            n.lyric = ""
            n.phoneme = None
            n.is_slur = False
            n.is_skipped = False
            n.token_id = None
            n.mora_id = None
            n.surface = None
            n.reading_candidates = []

    note_cursor = anchor
    last_assigned_idx: Optional[int] = None
    last_sung_kana: Optional[str] = None
    overflow: list[MoraUnit] = []
    mora_to_note_ids: dict[str, list[str]] = {}
    assigned_count = 0

    def find_next_phrase_start(curr_idx: int) -> int:
        if last_assigned_idx is None or curr_idx >= len(sorted_notes):
            return curr_idx
        prev_end = sorted_notes[last_assigned_idx].start_pos + sorted_notes[last_assigned_idx].length
        if sorted_notes[curr_idx].start_pos - prev_end >= rules.rest_threshold_ticks:
            return curr_idx
        scan = curr_idx
        while scan < len(sorted_notes):
            prev_n = sorted_notes[scan - 1] if scan > 0 else None
            if prev_n is not None:
                gap = sorted_notes[scan].start_pos - (prev_n.start_pos + prev_n.length)
                if gap >= rules.rest_threshold_ticks:
                    return scan
            scan += 1
        return curr_idx

    for mora in analysis.morae:
        if mora.kind == "newline":
            if rules.newline_align_rest and last_assigned_idx is not None:
                prev_cursor = note_cursor
                note_cursor = find_next_phrase_start(note_cursor)
                for skipped_idx in range(prev_cursor, note_cursor):
                    skipped_note = sorted_notes[skipped_idx]
                    if skipped_note.custom_lyric is not None or skipped_note.locked:
                        apply_locked_or_custom(skipped_note, last_sung_kana)
                        if skipped_note.lyric:
                            assigned_count += 1
                            if not skipped_note.is_slur and skipped_note.lyric not in ("っ", "br"):
                                last_sung_kana = skipped_note.lyric
            continue

        if is_japanese and mora.kind == "sokuon":
            if rules.sokuon_strategy == SokuonStrategy.DROP:
                continue
            if rules.sokuon_strategy == SokuonStrategy.SHORTEN_PREV:
                if last_assigned_idx is not None:
                    prev_note = sorted_notes[last_assigned_idx]
                    trim = min(rules.shorten_sokuon_ticks, max(0, prev_note.length - 60))
                    if trim > 0:
                        prev_note.length -= trim
                        prev_note.is_sokuon_trimmed = True
                    mora_to_note_ids[mora.id] = [prev_note.id]
                continue

        if note_cursor >= len(sorted_notes):
            overflow.append(mora)
            continue

        target_note = sorted_notes[note_cursor]
        is_protected = target_note.locked or target_note.custom_lyric is not None

        if mora.kind == "skip":
            if is_protected:
                apply_locked_or_custom(target_note, last_sung_kana)
                target_note.mora_id = mora.id
                target_note.token_id = mora.token_id
                mora_to_note_ids[mora.id] = [target_note.id]
                if target_note.lyric:
                    assigned_count += 1
                    last_assigned_idx = note_cursor
                    if not target_note.is_slur and target_note.lyric not in ("っ", "br"):
                        last_sung_kana = target_note.lyric
                note_cursor += 1
                continue
            target_note.is_skipped = True
            target_note.lyric = ""
            target_note.phoneme = None
            target_note.mora_id = mora.id
            target_note.token_id = mora.token_id
            mora_to_note_ids[mora.id] = [target_note.id]
            note_cursor += 1
            continue

        if is_protected:
            apply_locked_or_custom(target_note, last_sung_kana)
            target_note.token_id = mora.token_id
            target_note.mora_id = mora.id
            target_note.surface = mora.surface
            target_note.reading_candidates = (
                [] if target_note.custom_lyric is not None else mora.reading_candidates
            )
            assigned_note_ids = [target_note.id]
            last_assigned_idx = note_cursor
            if target_note.lyric:
                assigned_count += 1
                if not target_note.is_slur and target_note.lyric not in ("っ", "br"):
                    last_sung_kana = target_note.lyric
            note_cursor += 1
        else:
            is_slur_note = False
            explicit_phoneme: Optional[str] = None
            if is_japanese:
                if mora.kind == "slur":
                    resolved_kana = slur_sym
                    is_slur_note = True
                elif mora.kind == "choon":
                    if rules.choon_strategy == ChoonStrategy.SLUR:
                        resolved_kana = slur_sym
                        is_slur_note = True
                    elif rules.choon_strategy == ChoonStrategy.EXPAND_VOWEL:
                        resolved_kana = trailing_vowel_hiragana(last_sung_kana or "あ")
                    else:
                        resolved_kana = "ー"
                elif mora.kind == "sokuon":
                    resolved_kana = "っ"
                    if rules.sokuon_strategy == SokuonStrategy.PHONEME_CL:
                        explicit_phoneme = "cl"
                elif mora.kind == "breath":
                    resolved_kana = "br"
                else:
                    resolved_kana = mora.kana

                display_lyric = (
                    resolved_kana
                    if is_slur_note or resolved_kana in ("っ", "ー", "-", "br")
                    else _format_lyric(resolved_kana, rules.kana_mode, engine)
                )
                resolved_phoneme = (
                    explicit_phoneme
                    if explicit_phoneme is not None
                    else resolve_engine_phoneme(
                        engine=engine,
                        lyric=resolved_kana,
                        prev_lyric=last_sung_kana,
                        auto_fill=rules.auto_fill_phonemes,
                    )
                )
            else:
                # Chinese ('zh') and English ('en'): clean 1-char / 1-syllable alignment
                # without Japanese particle, sokuon, or choon vowel-expansion rules.
                if mora.kind in ("slur", "choon"):
                    resolved_kana = slur_sym
                    display_lyric = slur_sym
                    is_slur_note = True
                    resolved_phoneme = "-" if rules.auto_fill_phonemes else None
                elif mora.kind == "breath":
                    resolved_kana = "br"
                    display_lyric = "br"
                    resolved_phoneme = "br" if rules.auto_fill_phonemes else None
                else:
                    resolved_kana = mora.kana
                    display_lyric = mora.display
                    is_explicit_reading = (
                        mora.token_id in overridden_token_ids
                        or token_pos_by_id.get(mora.token_id) in ("PHONEME", "RUBY", "LANG_PREFIX")
                    )
                    resolved_phoneme = (
                        (mora.kana or None)
                        if (rules.auto_fill_phonemes or is_explicit_reading)
                        else None
                    )

            target_note.lyric = display_lyric
            target_note.is_slur = is_slur_note
            target_note.is_skipped = False
            if target_note.custom_phoneme is not None:
                target_note.phoneme = target_note.custom_phoneme
            elif (
                target_note.lyric_language is not None
                and target_note.lyric_language != rules.lyric_language
            ):
                target_note.phoneme = _derive_note_phoneme_for_language(
                    lyric=display_lyric,
                    note_lang=target_note.lyric_language,
                    rules=rules,
                    prev_kana=last_sung_kana,
                )
            else:
                target_note.phoneme = resolved_phoneme
            target_note.token_id = mora.token_id
            target_note.mora_id = mora.id
            target_note.surface = mora.surface
            target_note.reading_candidates = mora.reading_candidates

            assigned_note_ids = [target_note.id]
            last_assigned_idx = note_cursor
            if not is_slur_note and resolved_kana not in ("っ", "br"):
                last_sung_kana = resolved_kana
            assigned_count += 1
            note_cursor += 1

        # Match slur_spans either by full namespaced mora.id or unprefixed base id
        base_mora_id = mora.id[len(id_prefix) + 1 :] if id_prefix and mora.id.startswith(id_prefix + "_") else mora.id
        extra_slurs = max(0, spans.get(mora.id, spans.get(base_mora_id, 0)))
        for _ in range(extra_slurs):
            if note_cursor >= len(sorted_notes):
                break
            slur_note = sorted_notes[note_cursor]
            if slur_note.locked or slur_note.custom_lyric is not None:
                apply_locked_or_custom(slur_note, last_sung_kana)
                slur_note.token_id = mora.token_id
                slur_note.mora_id = mora.id
                slur_note.surface = mora.surface
                if slur_note.custom_lyric is not None:
                    slur_note.reading_candidates = []
                assigned_note_ids.append(slur_note.id)
                last_assigned_idx = note_cursor
                if slur_note.lyric:
                    assigned_count += 1
                    if not slur_note.is_slur and slur_note.lyric not in ("っ", "br"):
                        last_sung_kana = slur_note.lyric
                note_cursor += 1
                continue
            slur_note.lyric = slur_sym
            slur_note.is_slur = True
            slur_note.is_skipped = False
            if slur_note.custom_phoneme is not None:
                slur_note.phoneme = slur_note.custom_phoneme
            else:
                slur_eff_lang = slur_note.lyric_language or rules.lyric_language
                slur_note.phoneme = _derive_note_phoneme_for_language(
                    lyric=slur_sym,
                    note_lang=slur_eff_lang,
                    rules=rules,
                    prev_kana=last_sung_kana,
                )
            slur_note.token_id = mora.token_id
            slur_note.mora_id = mora.id
            slur_note.surface = mora.surface
            assigned_note_ids.append(slur_note.id)
            last_assigned_idx = note_cursor
            assigned_count += 1
            note_cursor += 1

        mora_to_note_ids[mora.id] = assigned_note_ids

    # Ensure any remaining trailing custom/locked notes keep their explicit lyric & language-derived phoneme
    for idx in range(note_cursor, len(sorted_notes)):
        tail_note = sorted_notes[idx]
        if tail_note.custom_lyric is not None or tail_note.locked:
            apply_locked_or_custom(tail_note, last_sung_kana)
            if tail_note.lyric:
                assigned_count += 1
                if not tail_note.is_slur and tail_note.lyric not in ("っ", "br"):
                    last_sung_kana = tail_note.lyric

    unfilled = [n.id for n in sorted_notes[anchor:] if not n.lyric and not n.is_skipped]
    return AlignmentReport(
        notes=sorted_notes,
        tokens=analysis.tokens,
        morae=analysis.morae,
        assigned_count=assigned_count,
        overflow_morae=overflow,
        unfilled_note_ids=unfilled,
        mora_to_note_ids=mora_to_note_ids,
    )


def align_slots_to_notes(
    notes: list[NoteItem],
    sections: list[SectionItem],
    slots: list[PhraseSlot],
    rules: VocalRulesConfig,
) -> StructuredAlignmentReport:
    """
    Align each PhraseSlot independently onto the notes inside its [start_tick, end_tick] span.
    Guarantees zero lyric bleed across phrase boundaries while preserving custom inline edits.
    """
    sorted_notes = sorted(
        [n.model_copy(deep=True) for n in notes],
        key=lambda x: (x.start_pos, x.key_number),
    )
    sorted_sections = sorted(
        [s.model_copy(deep=True) for s in sections],
        key=lambda s: (s.index, s.start_tick),
    )
    for idx, sec in enumerate(sorted_sections):
        sec.index = idx

    valid_section_ids = {sec.id for sec in sorted_sections}
    sections_by_tick = sorted(sorted_sections, key=lambda s: (s.start_tick, s.index))
    sorted_slots = sorted(
        [sl.model_copy(deep=True) for sl in slots],
        key=lambda sl: (sl.start_tick, sl.index),
    )
    for idx, sl in enumerate(sorted_slots):
        sl.index = idx
        # Preserve valid explicit user section assignment; only auto-associate orphan slots
        if sl.section_id and sl.section_id in valid_section_ids:
            continue
        matched_sec = None
        for sec in sections_by_tick:
            if sec.start_tick <= sl.start_tick <= sec.end_tick:
                matched_sec = sec.id
                break
        if matched_sec is not None:
            sl.section_id = matched_sec
        elif sections_by_tick:
            # Attach to nearest preceding section in chronological tick order
            nearest = sections_by_tick[0]
            for sec in sections_by_tick:
                if sec.start_tick <= sl.start_tick:
                    nearest = sec
            sl.section_id = nearest.id
        else:
            sl.section_id = None

    # Partition notes uniquely into slots by note start_pos (note belongs to first matching slot)
    slot_note_buckets: dict[str, list[NoteItem]] = {sl.id: [] for sl in sorted_slots}
    orphan_notes: list[NoteItem] = []

    for n in sorted_notes:
        assigned_slot: Optional[str] = None
        for sl in sorted_slots:
            if sl.start_tick <= n.start_pos < sl.end_tick or (
                sl.start_tick == sl.end_tick and n.start_pos == sl.start_tick
            ):
                assigned_slot = sl.id
                break
        # Include notes sitting cleanly on the exact end boundary if inside last note start
        if assigned_slot is None:
            for sl in sorted_slots:
                if sl.start_tick <= n.start_pos <= sl.end_tick:
                    assigned_slot = sl.id
                    break
        n.slot_id = assigned_slot
        if assigned_slot is not None:
            slot_note_buckets[assigned_slot].append(n)
        else:
            # Clear unassigned orphan notes unless manually locked/customized (preserve n.lyric_language)
            if n.custom_lyric is not None:
                n.lyric = n.custom_lyric
                n.is_slur = n.custom_lyric in ("-", "ー")
                note_eff_lang = n.lyric_language or rules.lyric_language
                if n.custom_phoneme is not None:
                    n.phoneme = n.custom_phoneme
                else:
                    n.phoneme = _derive_note_phoneme_for_language(
                        lyric=n.custom_lyric,
                        note_lang=note_eff_lang,
                        rules=rules,
                        prev_kana=None,
                    )
            elif not n.locked:
                n.lyric = ""
                n.phoneme = None
                n.is_slur = False
                n.token_id = None
                n.mora_id = None
            elif n.lyric:
                if n.custom_phoneme is not None:
                    n.phoneme = n.custom_phoneme
                elif n.lyric_language is not None:
                    n.phoneme = _derive_note_phoneme_for_language(
                        lyric=n.lyric,
                        note_lang=n.lyric_language,
                        rules=rules,
                        prev_kana=None,
                    )
            orphan_notes.append(n)

    merged_notes: list[NoteItem] = list(orphan_notes)
    slot_reports: dict[str, SlotAlignmentDetail] = {}
    total_assigned = sum(1 for n in orphan_notes if n.lyric)
    total_overflow = 0

    for sl in sorted_slots:
        bucket = slot_note_buckets[sl.id]
        # Translate reading_overrides keys if stored with slot prefix
        local_overrides: dict[str, str] = {}
        prefix = f"{sl.id}_"
        for k, v in sl.reading_overrides.items():
            local_overrides[k[len(prefix) :] if k.startswith(prefix) else k] = v

        slot_lang = sl.lyric_language or rules.lyric_language
        slot_rules = (
            rules
            if slot_lang == rules.lyric_language
            else rules.model_copy(update={"lyric_language": slot_lang})
        )

        rep = align_lyrics_to_notes(
            notes=bucket,
            raw_lyric_text=sl.lyric_text,
            rules=slot_rules,
            anchor_note_index=0,
            slur_spans=sl.slur_spans,
            reading_overrides=local_overrides,
            id_prefix=sl.id,
        )
        for aligned_note in rep.notes:
            aligned_note.slot_id = sl.id
            merged_notes.append(aligned_note)

        # Compute normalized note rhythm weights (0.25 .. 2.0) for slot beat-dot visualization
        if rep.notes:
            avg_len = sum(n.length for n in rep.notes) / len(rep.notes)
            weights = [round(max(0.45, min(2.4, n.length / max(60.0, avg_len))), 2) for n in rep.notes]
        else:
            weights = []

        slot_reports[sl.id] = SlotAlignmentDetail(
            slot_id=sl.id,
            note_ids=[n.id for n in rep.notes],
            note_count=len(rep.notes),
            assigned_count=rep.assigned_count,
            tokens=rep.tokens,
            morae=rep.morae,
            overflow_morae=rep.overflow_morae,
            unfilled_note_ids=rep.unfilled_note_ids,
            mora_to_note_ids=rep.mora_to_note_ids,
            rhythm_weights=weights,
        )
        total_assigned += rep.assigned_count
        total_overflow += len(rep.overflow_morae)

    merged_notes.sort(key=lambda x: (x.start_pos, x.key_number))
    return StructuredAlignmentReport(
        notes=merged_notes,
        sections=sorted_sections,
        slots=sorted_slots,
        slot_reports=slot_reports,
        total_notes=len(merged_notes),
        total_assigned=total_assigned,
        total_overflow=total_overflow,
    )


# Canonical alias for structured slot alignment callers
align_structured_slots = align_slots_to_notes


def distribute_bulk_lyrics_to_slots(
    slots: list[PhraseSlot],
    bulk_text: str,
    rules: Optional[VocalRulesConfig] = None,
) -> list[PhraseSlot]:
    """
    Fill pre-allocated phrase slots sequentially from multi-line lyrics (1 singable line -> 1 slot).
    When rules is supplied, validates lines via analyze_lyrics_by_language so punctuation-only lines are skipped.
    """
    raw_lines = [line.strip() for line in bulk_text.splitlines() if line.strip()]
    if rules is not None:
        candidate_langs = [rules.lyric_language]
        for sl in slots:
            if sl.lyric_language and sl.lyric_language not in candidate_langs:
                candidate_langs.append(sl.lyric_language)
        lang_rules_list = [
            rules if lg == rules.lyric_language else rules.model_copy(update={"lyric_language": lg})
            for lg in candidate_langs
        ]
        lines = [
            line
            for line in raw_lines
            if any(analyze_lyrics_by_language(line, lr).total_morae > 0 for lr in lang_rules_list)
        ]
    else:
        lines = raw_lines
    updated = [sl.model_copy(deep=True) for sl in sorted(slots, key=lambda s: (s.start_tick, s.index))]
    for idx, sl in enumerate(updated):
        if idx < len(lines):
            sl.lyric_text = lines[idx]
    return updated


def format_clipboard_text(notes: list[NoteItem], engine: EngineType, separator: str = " ") -> str:
    """Format aligned note lyrics for one-click batch pasting into target vocal editors."""
    slur_sym = "+" if engine == EngineType.OPENUTAU else slur_symbol_for_engine(engine)
    items: list[str] = []
    for n in sorted(notes, key=lambda x: (x.start_pos, x.key_number)):
        if n.is_skipped or not n.lyric:
            continue
        if n.is_slur:
            items.append(slur_sym)
        else:
            items.append(n.lyric)
    return separator.join(items)
