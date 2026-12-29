"""Japanese morphological lyric analyzer and mora splitter powered by SudachiPy."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from app.core.models import (
    KanaOutputMode,
    LyricAnalysisResult,
    LyricToken,
    MoraUnit,
    VocalRulesConfig,
)
from app.japanese.phonemes import (
    hiragana_to_katakana,
    kana_to_romaji,
    katakana_to_hiragana,
)

# Small combining kana that merge with the preceding mora into 1 beat
_COMBINING_SMALL_KANA = set("ゃゅょぁぃぅぇぉャュョァィゥェォ")

# Inline furigana syntax supported for lyric ateji: e.g., 運命(さだめ) or 宇宙[そら]
_INLINE_RUBY_RE = re.compile(
    r"([一-龯々ヶ〆〇]+)(?:[\(（\[]([^\)\）\]\n]+?)[\)）\]])"
)

# Punctuation & non-sung symbols ignored when splitting lyrics into morae
_IGNORED_CHARS = set("、。，．！？!?「」『』（）()[]【】…・〜~　 \t\r,;:\"'`’‘”“")

# Basic ASCII/English vocal fallback for mixed Japanese/English lyrics
_LATIN_WORD_RE = re.compile(r"^[A-Za-z0-9']+$")

_VOCAL_DICT_PATH = Path(__file__).parent / "vocal_dict.json"


@lru_cache(maxsize=1)
def load_vocal_dict() -> dict[str, list[str]]:
    if _VOCAL_DICT_PATH.exists():
        return json.loads(_VOCAL_DICT_PATH.read_text(encoding="utf-8"))
    return {}


@lru_cache(maxsize=1)
def _get_sudachi_tokenizer():
    from sudachipy import dictionary

    d = dictionary.Dictionary(dict="core")
    return d.tokenizer() if hasattr(d, "tokenizer") else d.create()


def _dedupe_keep_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    res: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            res.append(item)
    return res


def split_hiragana_to_morae(hiragana: str) -> list[str]:
    """Split a normalized hiragana string into singable Japanese morae."""
    morae: list[str] = []
    i = 0
    n = len(hiragana)
    while i < n:
        ch = hiragana[i]
        if ch in _IGNORED_CHARS:
            i += 1
            continue
        if ch in ("-", "ー", "/", "っ", "ん"):
            morae.append(ch)
            i += 1
            continue
        # Combine base kana with succeeding small kana (e.g. き + ゃ -> きゃ, ふ + ぁ -> ふぁ)
        if i + 1 < n and hiragana[i + 1] in _COMBINING_SMALL_KANA:
            morae.append(ch + hiragana[i + 1])
            i += 2
            continue
        morae.append(ch)
        i += 1
    return morae


def _format_mora_display(kana: str, mode: KanaOutputMode) -> str:
    if kana in ("-", "ー", "/", "br"):
        return kana
    if mode == KanaOutputMode.KATAKANA:
        return hiragana_to_katakana(kana)
    if mode == KanaOutputMode.ROMAJI:
        return kana_to_romaji(kana)
    return kana


def _is_hiragana_or_katakana(text: str) -> bool:
    for ch in text:
        code = ord(ch)
        if not ((0x3040 <= code <= 0x30FF) or ch in ("ー", "-")):
            return False
    return bool(text)


def _is_hiragana_char(ch: str) -> bool:
    code = ord(ch)
    return 0x3041 <= code <= 0x3096


def _split_line_with_inline_controls(line: str) -> list[tuple[str, str, Optional[str], int, int]]:
    """
    Parse a single lyric line into segments:
    returns list of (segment_kind, surface, explicit_reading, start_col, end_col)
    segment_kind in {"ruby", "slur", "choon", "skip", "breath", "text"}
    """
    segments: list[tuple[str, str, Optional[str], int, int]] = []
    pos = 0
    n = len(line)

    while pos < n:
        ch = line[pos]
        if ch in (" ", "\t", "\u3000"):
            pos += 1
            continue
        if ch == "-":
            segments.append(("slur", "-", "-", pos, pos + 1))
            pos += 1
            continue
        if ch == "ー" and (pos == 0 or _is_hiragana_char(line[pos - 1]) or line[pos - 1] in ("ー", "-")):
            # Vocal prolongation mark after hiragana (e.g. 空へー / 開けてー) split cleanly from text
            segments.append(("choon", "ー", "ー", pos, pos + 1))
            pos += 1
            continue
        if ch == "/":
            segments.append(("skip", "/", "/", pos, pos + 1))
            pos += 1
            continue
        # Explicit breath marker: <br> or (br)
        lower_rem = line[pos:].lower()
        if lower_rem.startswith("<br>"):
            segments.append(("breath", "<br>", "br", pos, pos + 4))
            pos += 4
            continue
        # Check inline ruby match at current pos
        ruby_match = _INLINE_RUBY_RE.match(line, pos)
        if ruby_match:
            surf = ruby_match.group(1)
            ruby = katakana_to_hiragana(ruby_match.group(2).strip())
            segments.append(("ruby", surf, ruby, ruby_match.start(), ruby_match.end()))
            pos = ruby_match.end()
            continue

        # Accumulate plain text until next control symbol or ruby start
        start = pos
        while pos < n:
            c = line[pos]
            if c in ("-", "/", " ", "\t", "\u3000"):
                break
            if c == "ー" and pos > start and _is_hiragana_char(line[pos - 1]):
                break
            if line[pos:].lower().startswith("<br>"):
                break
            if _INLINE_RUBY_RE.match(line, pos):
                break
            pos += 1
        chunk = line[start:pos]
        if chunk:
            segments.append(("text", chunk, None, start, pos))

    return segments


def analyze_japanese_lyrics(
    raw_text: str,
    rules: VocalRulesConfig,
    reading_overrides: Optional[dict[str, str]] = None,
) -> LyricAnalysisResult:
    """Analyze raw Japanese lyrics into tokens (with candidates) and singable morae."""
    from sudachipy import tokenizer as sudachi_tokenizer

    overrides = reading_overrides or {}
    vocal_dict = load_vocal_dict()
    sudachi = _get_sudachi_tokenizer()

    tokens: list[LyricToken] = []
    morae: list[MoraUnit] = []
    token_counter = 0
    mora_counter = 0

    lines = raw_text.splitlines()
    line_offset = 0

    for line_idx, line in enumerate(lines):
        if line_idx > 0:
            # Emit newline phrase boundary unit for optional rest-aligned lyric jumping
            nl_id = f"m_{mora_counter}"
            mora_counter += 1
            morae.append(
                MoraUnit(
                    id=nl_id,
                    token_id="",
                    kana="\n",
                    display="\n",
                    kind="newline",
                    surface="\n",
                    line_index=line_idx,
                    char_start=line_offset - 1,
                    char_end=line_offset,
                )
            )

        segments = _split_line_with_inline_controls(line)
        for seg_kind, seg_surface, explicit_ruby, seg_start, seg_end in segments:
            abs_start = line_offset + seg_start
            abs_end = line_offset + seg_end

            if seg_kind in ("slur", "choon", "skip", "breath"):
                t_id = f"t_{token_counter}"
                token_counter += 1
                m_id = f"m_{mora_counter}"
                mora_counter += 1
                m_kind = (
                    "slur"
                    if seg_kind == "slur"
                    else ("choon" if seg_kind == "choon" else ("skip" if seg_kind == "skip" else "breath"))
                )
                kana_val = (
                    "-"
                    if seg_kind == "slur"
                    else ("ー" if seg_kind == "choon" else ("/" if seg_kind == "skip" else "br"))
                )
                tokens.append(
                    LyricToken(
                        id=t_id,
                        surface=seg_surface,
                        reading=kana_val,
                        candidates=[kana_val],
                        pos="CONTROL",
                        char_start=abs_start,
                        char_end=abs_end,
                        line_index=line_idx,
                        mora_ids=[m_id],
                    )
                )
                morae.append(
                    MoraUnit(
                        id=m_id,
                        token_id=t_id,
                        kana=kana_val,
                        display=kana_val,
                        kind=m_kind,
                        surface=seg_surface,
                        line_index=line_idx,
                        char_start=abs_start,
                        char_end=abs_end,
                    )
                )
                continue

            if seg_kind == "ruby" and explicit_ruby is not None:
                t_id = f"t_{token_counter}"
                token_counter += 1
                active_reading = katakana_to_hiragana(overrides.get(t_id, explicit_ruby))
                candidates = _dedupe_keep_order([explicit_ruby] + vocal_dict.get(seg_surface, []))
                mora_strings = split_hiragana_to_morae(active_reading)
                m_ids: list[str] = []
                for ms in mora_strings:
                    m_id = f"m_{mora_counter}"
                    mora_counter += 1
                    m_ids.append(m_id)
                    m_kind = "sokuon" if ms == "っ" else ("choon" if ms == "ー" else ("slur" if ms == "-" else "normal"))
                    morae.append(
                        MoraUnit(
                            id=m_id,
                            token_id=t_id,
                            kana=ms,
                            display=_format_mora_display(ms, rules.kana_mode),
                            kind=m_kind,
                            surface=seg_surface,
                            reading_candidates=candidates,
                            line_index=line_idx,
                            char_start=abs_start,
                            char_end=abs_end,
                        )
                    )
                tokens.append(
                    LyricToken(
                        id=t_id,
                        surface=seg_surface,
                        reading=active_reading,
                        candidates=candidates,
                        pos="RUBY",
                        char_start=abs_start,
                        char_end=abs_end,
                        line_index=line_idx,
                        mora_ids=m_ids,
                    )
                )
                continue

            # Standard Japanese text -> SudachiPy morphological tokenization (SplitMode.C)
            morphemes = sudachi.tokenize(seg_surface, sudachi_tokenizer.Tokenizer.SplitMode.C)
            cursor_in_seg = 0
            for m in morphemes:
                surf = m.surface()
                m_start = seg_surface.find(surf, cursor_in_seg)
                if m_start < 0:
                    m_start = cursor_in_seg
                m_end = m_start + len(surf)
                cursor_in_seg = m_end

                # Skip pure punctuation / whitespace morphemes
                stripped = "".join(c for c in surf if c not in _IGNORED_CHARS)
                if not stripped:
                    continue

                pos_tuple = m.part_of_speech()
                pos_major = pos_tuple[0] if pos_tuple else ""
                is_particle = pos_major == "助詞"

                # Derive hiragana reading from Sudachi
                raw_reading = m.reading_form()
                if _is_hiragana_or_katakana(stripped):
                    base_reading = katakana_to_hiragana(stripped)
                elif raw_reading:
                    base_reading = katakana_to_hiragana(raw_reading)
                else:
                    base_reading = katakana_to_hiragana(stripped)

                # Apply particle pronunciation rules
                candidates_list: list[str] = []
                if is_particle and stripped == "は":
                    if rules.particles.ha_to_wa:
                        candidates_list = ["わ", "は"]
                        base_reading = "わ"
                    else:
                        candidates_list = ["は", "わ"]
                        base_reading = "は"
                elif is_particle and stripped == "へ":
                    if rules.particles.he_to_e:
                        candidates_list = ["え", "へ"]
                        base_reading = "え"
                    else:
                        candidates_list = ["へ", "え"]
                        base_reading = "へ"
                elif is_particle and stripped == "を":
                    if rules.particles.wo_to_o:
                        candidates_list = ["お", "を"]
                        base_reading = "お"
                    else:
                        candidates_list = ["を", "お"]
                        base_reading = "を"
                else:
                    dict_cands = vocal_dict.get(stripped, [])
                    if not dict_cands and m.dictionary_form() in vocal_dict:
                        # For inflected stems like 行く, check exact surface match only so stems stay accurate
                        dict_cands = vocal_dict.get(surf, [])
                    candidates_list = _dedupe_keep_order([base_reading] + dict_cands)

                t_id = f"t_{token_counter}"
                token_counter += 1
                chosen_reading = katakana_to_hiragana(overrides.get(t_id, base_reading))
                if chosen_reading not in candidates_list:
                    candidates_list = _dedupe_keep_order([chosen_reading] + candidates_list)

                # Handle Latin / English word fallback as a single singable token
                if _LATIN_WORD_RE.match(stripped):
                    m_id = f"m_{mora_counter}"
                    mora_counter += 1
                    tokens.append(
                        LyricToken(
                            id=t_id,
                            surface=surf,
                            reading=stripped,
                            candidates=[stripped],
                            pos=pos_major,
                            is_particle=False,
                            char_start=abs_start + m_start,
                            char_end=abs_start + m_end,
                            line_index=line_idx,
                            mora_ids=[m_id],
                        )
                    )
                    morae.append(
                        MoraUnit(
                            id=m_id,
                            token_id=t_id,
                            kana=stripped,
                            display=stripped,
                            kind="normal",
                            surface=surf,
                            reading_candidates=[stripped],
                            line_index=line_idx,
                            char_start=abs_start + m_start,
                            char_end=abs_start + m_end,
                        )
                    )
                    continue

                mora_strings = split_hiragana_to_morae(chosen_reading)
                m_ids: list[str] = []
                for ms in mora_strings:
                    m_id = f"m_{mora_counter}"
                    mora_counter += 1
                    m_ids.append(m_id)
                    if ms == "っ":
                        m_kind = "sokuon"
                    elif ms == "ー":
                        m_kind = "choon"
                    elif ms == "-":
                        m_kind = "slur"
                    else:
                        m_kind = "normal"
                    morae.append(
                        MoraUnit(
                            id=m_id,
                            token_id=t_id,
                            kana=ms,
                            display=_format_mora_display(ms, rules.kana_mode),
                            kind=m_kind,
                            surface=surf,
                            reading_candidates=candidates_list if len(candidates_list) > 1 else [],
                            line_index=line_idx,
                            char_start=abs_start + m_start,
                            char_end=abs_start + m_end,
                        )
                    )

                tokens.append(
                    LyricToken(
                        id=t_id,
                        surface=surf,
                        reading=chosen_reading,
                        candidates=candidates_list,
                        pos=pos_major,
                        is_particle=is_particle,
                        char_start=abs_start + m_start,
                        char_end=abs_start + m_end,
                        line_index=line_idx,
                        mora_ids=m_ids,
                    )
                )

        line_offset += len(line) + 1

    singable_count = sum(1 for m in morae if m.kind not in ("newline",))
    return LyricAnalysisResult(tokens=tokens, morae=morae, total_morae=singable_count)


def analyze_lyrics_by_language(
    raw_text: str,
    rules: VocalRulesConfig,
    reading_overrides: Optional[dict[str, str]] = None,
) -> LyricAnalysisResult:
    """Unified lyric analysis dispatcher supporting Japanese ('ja'), Chinese ('zh'), and English ('en')."""
    if rules.lyric_language == "zh":
        from app.japanese.multilang import analyze_chinese_lyrics

        return analyze_chinese_lyrics(raw_text, rules, reading_overrides=reading_overrides)
    if rules.lyric_language == "en":
        from app.japanese.multilang import analyze_english_lyrics

        return analyze_english_lyrics(raw_text, rules, reading_overrides=reading_overrides)
    return analyze_japanese_lyrics(raw_text, rules, reading_overrides=reading_overrides)
