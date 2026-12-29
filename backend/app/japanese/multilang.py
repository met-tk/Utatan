"""Multilingual (Chinese Mandarin & English) lyric analyzers, syllable splitters, and G2P utilities."""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

from pypinyin import Style, pinyin as pypinyin_convert

from app.core.models import (
    KanaOutputMode,
    LyricAnalysisResult,
    LyricToken,
    MoraUnit,
    VocalRulesConfig,
)

# ---------------------------------------------------------------------------
# Shared utilities & character classes
# ---------------------------------------------------------------------------

_CJK_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff々〇]")
_ZH_RUBY_BRACKET_RE = re.compile(
    r"[\(（\[]([A-Za-z0-9üÜvV:\sāáǎàēéěèêīíǐìōóǒòūúǔùǖǘǚǜńňǹḿ']+)[\)）\]]"
)
_EN_RUBY_BRACKET_RE = re.compile(
    r"[\(（\[]([A-Za-z0-2\s,\-|]+)[\)）\]]"
)

_IGNORED_PUNCT = set(
    "、。，．！？!?「」『』（）()[]【】《》〈〉…・〜~—–·　 \t\r,;:\"`’‘”“|\\@#$%^&*+=<>{}"
)

# Standard 39 stressless lowercase ARPABET phonemes (universal for SynthV EN & OpenUtau DiffSinger EN)
ARPABET_VOWELS: frozenset[str] = frozenset(
    {
        "aa", "ae", "ah", "ao", "aw", "ay", "eh", "er", "ey",
        "ih", "iy", "ow", "oy", "uh", "uw",
    }
)
ARPABET_CONSONANTS: frozenset[str] = frozenset(
    {
        "b", "ch", "d", "dh", "f", "g", "hh", "jh", "k", "l", "m", "n",
        "ng", "p", "r", "s", "sh", "t", "th", "v", "w", "y", "z", "zh",
    }
)
VALID_ARPABET_PHONEMES: frozenset[str] = ARPABET_VOWELS | ARPABET_CONSONANTS

# Tone-marked Latin vowel normalization table for Chinese pinyin input
_PINYIN_TONE_MAP: dict[str, str] = {
    "ā": "a", "á": "a", "ǎ": "a", "à": "a",
    "ē": "e", "é": "e", "ě": "e", "è": "e", "ê": "e",
    "ī": "i", "í": "i", "ǐ": "i", "ì": "i",
    "ō": "o", "ó": "o", "ǒ": "o", "ò": "o",
    "ū": "u", "ú": "u", "ǔ": "u", "ù": "u",
    "ǖ": "v", "ǘ": "v", "ǚ": "v", "ǜ": "v", "ü": "v",
    "ń": "n", "ň": "n", "ǹ": "n", "ḿ": "m", "m̀": "m",
}

_PINYIN_SPECIAL_MAP: dict[str, str] = {
    "lue": "lve",
    "nue": "nve",
    "jv": "ju",
    "qv": "qu",
    "xv": "xu",
    "yv": "yu",
    "jve": "jue",
    "qve": "que",
    "xve": "xue",
    "yve": "yue",
    "jvan": "juan",
    "qvan": "quan",
    "xvan": "xuan",
    "yvan": "yuan",
    "jvn": "jun",
    "qvn": "qun",
    "xvn": "xun",
    "yvn": "yun",
    "ng": "en",
    "n": "en",
    "m": "en",
    "hm": "heng",
    "hng": "heng",
}

_LATIN_PINYIN_CHAR_RE = re.compile(r"[A-Za-z0-9'āáǎàēéěèêīíǐìōóǒòūúǔùǖǘǚǜüńňǹḿ]")


def _dedupe_keep_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    res: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            res.append(item)
    return res


def _is_cjk_char(ch: str) -> bool:
    return bool(_CJK_CHAR_RE.match(ch))


# ---------------------------------------------------------------------------
# Chinese Mandarin Pinyin Normalization & Analyzer
# ---------------------------------------------------------------------------

def normalize_single_pinyin(raw: str) -> str:
    """Normalize a single Chinese pinyin syllable to clean lowercase toneless form (lv/nv/lve/nve)."""
    s = raw.strip().lower()
    if not s:
        return ""
    s = s.replace("u:", "v")
    out_chars: list[str] = []
    for ch in unicodedata.normalize("NFC", s):
        mapped = _PINYIN_TONE_MAP.get(ch, ch)
        if "a" <= mapped <= "z":
            out_chars.append(mapped)
    cleaned = "".join(out_chars)
    if not cleaned:
        return ""
    return _PINYIN_SPECIAL_MAP.get(cleaned, cleaned)


def _has_pinyin_diacritic_or_tone(raw: str) -> bool:
    if any(ch in _PINYIN_TONE_MAP for ch in raw.lower()):
        return True
    if "u:" in raw.lower():
        return True
    return bool(re.fullmatch(r"[A-Za-züÜ]+[1-5]", raw))


def normalize_chinese_pinyin(text: str) -> list[str]:
    """
    Convert Chinese text, toneless/tone-marked/numbered pinyin, or mixed text
    into a list of standardized lowercase toneless Mandarin pinyin syllables.
    Used by DiffSinger inference, format_hub export, and Mandarin alignment.
    """
    if not text or not text.strip():
        return []

    results: list[str] = []
    pos = 0
    n = len(text)
    while pos < n:
        ch = text[pos]
        if _is_cjk_char(ch):
            start = pos
            while pos < n and _is_cjk_char(text[pos]):
                pos += 1
            chunk = text[start:pos]
            py_list = pypinyin_convert(chunk, style=Style.NORMAL, heteronym=False, errors="default")
            for item in py_list:
                if item:
                    norm = normalize_single_pinyin(item[0])
                    if norm:
                        results.append(norm)
        elif _LATIN_PINYIN_CHAR_RE.match(ch):
            start = pos
            while pos < n and _LATIN_PINYIN_CHAR_RE.match(text[pos]):
                pos += 1
            token = text[start:pos]
            # Handle concatenated numbered pinyin like "ni3hao3"
            if re.search(r"[1-5]", token) and re.search(r"[A-Za-z]", token):
                parts = re.findall(r"[A-Za-züÜvV:]+[1-5]?", token)
                for part in parts:
                    norm = normalize_single_pinyin(part)
                    if norm:
                        results.append(norm)
            else:
                norm = normalize_single_pinyin(token)
                if norm:
                    results.append(norm)
        else:
            pos += 1
    return results


def _split_zh_line_segments(line: str) -> list[tuple[str, str, Optional[str], int, int]]:
    """
    Parse a Chinese lyric line into ordered segments:
    (kind, surface, explicit_ruby, start_col, end_col)
    kind in {"slur", "skip", "breath", "ruby", "cjk", "latin"}
    """
    segments: list[tuple[str, str, Optional[str], int, int]] = []
    pos = 0
    n = len(line)
    while pos < n:
        ch = line[pos]
        if ch in (" ", "\t", "\u3000"):
            pos += 1
            continue
        if ch in ("-", "ー"):
            segments.append(("slur", ch, "-", pos, pos + 1))
            pos += 1
            continue
        if ch == "/":
            segments.append(("skip", "/", "/", pos, pos + 1))
            pos += 1
            continue
        if line[pos : pos + 4].lower() == "<br>":
            segments.append(("breath", "<br>", "br", pos, pos + 4))
            pos += 4
            continue

        if _is_cjk_char(ch):
            start = pos
            while pos < n and _is_cjk_char(line[pos]):
                pos += 1
            surf = line[start:pos]
            # Check for trailing inline ruby bracket once at the end of the CJK run (strictly O(N))
            if pos < n and line[pos] in ("(", "（", "["):
                bracket_match = _ZH_RUBY_BRACKET_RE.match(line, pos)
                if bracket_match:
                    ruby_raw = bracket_match.group(1).strip()
                    ruby_parts = normalize_chinese_pinyin(ruby_raw)
                    annot_len = max(1, len(ruby_parts))
                    ruby_end = bracket_match.end()
                    if len(surf) > annot_len:
                        prefix_len = len(surf) - annot_len
                        segments.append(("cjk", surf[:prefix_len], None, start, start + prefix_len))
                        segments.append(("ruby", surf[prefix_len:], ruby_raw, start + prefix_len, ruby_end))
                    else:
                        segments.append(("ruby", surf, ruby_raw, start, ruby_end))
                    pos = ruby_end
                    continue
            segments.append(("cjk", surf, None, start, pos))
            continue

        if _LATIN_PINYIN_CHAR_RE.match(ch):
            start = pos
            while pos < n and _LATIN_PINYIN_CHAR_RE.match(line[pos]):
                pos += 1
            segments.append(("latin", line[start:pos], None, start, pos))
            continue

        # Ignore Chinese/English punctuation and unknown non-sung symbols
        pos += 1

    return segments


def analyze_chinese_lyrics(
    raw_text: str,
    rules: VocalRulesConfig,
    reading_overrides: Optional[dict[str, str]] = None,
) -> LyricAnalysisResult:
    """Analyze Chinese Mandarin lyrics into per-character/per-pinyin tokens and singable morae."""
    overrides = reading_overrides or {}
    tokens: list[LyricToken] = []
    morae: list[MoraUnit] = []
    token_counter = 0
    mora_counter = 0

    lines = raw_text.splitlines()
    line_offset = 0

    for line_idx, line in enumerate(lines):
        if line_idx > 0:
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

        segments = _split_zh_line_segments(line)
        for seg_kind, seg_surface, explicit_ruby, seg_start, seg_end in segments:
            abs_start = line_offset + seg_start
            abs_end = line_offset + seg_end

            if seg_kind in ("slur", "skip", "breath"):
                t_id = f"t_{token_counter}"
                token_counter += 1
                m_id = f"m_{mora_counter}"
                mora_counter += 1
                kana_val = "-" if seg_kind == "slur" else ("/" if seg_kind == "skip" else "br")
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
                        kind=seg_kind,  # type: ignore[arg-type]
                        surface=seg_surface,
                        line_index=line_idx,
                        char_start=abs_start,
                        char_end=abs_end,
                    )
                )
                continue

            if seg_kind == "ruby" and explicit_ruby is not None:
                explicit_parts = normalize_chinese_pinyin(explicit_ruby)
                if not explicit_parts:
                    fallback = normalize_single_pinyin(explicit_ruby)
                    explicit_parts = [fallback] if fallback else ["a"]

                if len(seg_surface) == 1:
                    t_id = f"t_{token_counter}"
                    token_counter += 1
                    m_id = f"m_{mora_counter}"
                    mora_counter += 1
                    explicit_py = explicit_parts[0]
                    char_heteronyms = [
                        normalize_single_pinyin(p)
                        for p in pypinyin_convert(seg_surface, style=Style.NORMAL, heteronym=True)[0]
                    ]
                    candidates = _dedupe_keep_order([explicit_py] + char_heteronyms)
                    override_raw = overrides.get(t_id)
                    chosen = normalize_single_pinyin(override_raw) if override_raw else explicit_py
                    if not chosen:
                        chosen = explicit_py
                    if chosen not in candidates:
                        candidates = _dedupe_keep_order([chosen] + candidates)
                    display_val = chosen if rules.kana_mode == KanaOutputMode.ROMAJI else seg_surface
                    morae.append(
                        MoraUnit(
                            id=m_id,
                            token_id=t_id,
                            kana=chosen,
                            display=display_val,
                            kind="normal",
                            surface=seg_surface,
                            reading_candidates=candidates if len(candidates) > 1 else [],
                            line_index=line_idx,
                            char_start=abs_start,
                            char_end=abs_end,
                        )
                    )
                    tokens.append(
                        LyricToken(
                            id=t_id,
                            surface=seg_surface,
                            reading=chosen,
                            candidates=candidates,
                            pos="RUBY",
                            char_start=abs_start,
                            char_end=abs_end,
                            line_index=line_idx,
                            mora_ids=[m_id],
                        )
                    )
                else:
                    # Multi-character inline ruby, e.g., 音乐(yin yue)
                    t_id = f"t_{token_counter}"
                    token_counter += 1
                    override_raw = overrides.get(t_id)
                    active_parts = (
                        normalize_chinese_pinyin(override_raw) if override_raw else explicit_parts
                    ) or explicit_parts
                    reading_joined = " ".join(active_parts)
                    ctx_default = " ".join(normalize_chinese_pinyin(seg_surface))
                    candidates = _dedupe_keep_order([reading_joined, ctx_default])
                    m_ids: list[str] = []
                    for idx_p, py_val in enumerate(active_parts):
                        m_id = f"m_{mora_counter}"
                        mora_counter += 1
                        m_ids.append(m_id)
                        char_disp = (
                            seg_surface[idx_p]
                            if (len(active_parts) == len(seg_surface) and rules.kana_mode != KanaOutputMode.ROMAJI)
                            else py_val
                        )
                        morae.append(
                            MoraUnit(
                                id=m_id,
                                token_id=t_id,
                                kana=py_val,
                                display=char_disp,
                                kind="normal",
                                surface=seg_surface[idx_p] if idx_p < len(seg_surface) else seg_surface,
                                reading_candidates=candidates if len(candidates) > 1 else [],
                                line_index=line_idx,
                                char_start=abs_start,
                                char_end=abs_end,
                            )
                        )
                    tokens.append(
                        LyricToken(
                            id=t_id,
                            surface=seg_surface,
                            reading=reading_joined,
                            candidates=candidates,
                            pos="RUBY",
                            char_start=abs_start,
                            char_end=abs_end,
                            line_index=line_idx,
                            mora_ids=m_ids,
                        )
                    )
                continue

            if seg_kind == "cjk":
                # Phrase-level disambiguation keeps the contextually right reading first,
                # while per-character heteronym lookup preserves all polyphonic candidates.
                phrase_pys = pypinyin_convert(
                    seg_surface, style=Style.NORMAL, heteronym=True, errors="default"
                )
                for idx_c, ch in enumerate(seg_surface):
                    t_id = f"t_{token_counter}"
                    token_counter += 1
                    m_id = f"m_{mora_counter}"
                    mora_counter += 1

                    ctx_raw = phrase_pys[idx_c] if idx_c < len(phrase_pys) else []
                    ctx_norm = [normalize_single_pinyin(p) for p in ctx_raw if normalize_single_pinyin(p)]
                    char_raw = pypinyin_convert(ch, style=Style.NORMAL, heteronym=True, errors="default")[0]
                    char_norm = [normalize_single_pinyin(p) for p in char_raw if normalize_single_pinyin(p)]
                    candidates = _dedupe_keep_order(ctx_norm + char_norm) or ["a"]
                    base_reading = candidates[0]

                    override_raw = overrides.get(t_id)
                    chosen = normalize_single_pinyin(override_raw) if override_raw else base_reading
                    if not chosen:
                        chosen = base_reading
                    if chosen not in candidates:
                        candidates = _dedupe_keep_order([chosen] + candidates)

                    display_val = chosen if rules.kana_mode == KanaOutputMode.ROMAJI else ch
                    c_start = abs_start + idx_c
                    c_end = c_start + 1

                    tokens.append(
                        LyricToken(
                            id=t_id,
                            surface=ch,
                            reading=chosen,
                            candidates=candidates,
                            pos="HANZI",
                            char_start=c_start,
                            char_end=c_end,
                            line_index=line_idx,
                            mora_ids=[m_id],
                        )
                    )
                    morae.append(
                        MoraUnit(
                            id=m_id,
                            token_id=t_id,
                            kana=chosen,
                            display=display_val,
                            kind="normal",
                            surface=ch,
                            reading_candidates=candidates if len(candidates) > 1 else [],
                            line_index=line_idx,
                            char_start=c_start,
                            char_end=c_end,
                        )
                    )
                continue

            if seg_kind == "latin":
                t_id = f"t_{token_counter}"
                token_counter += 1
                m_id = f"m_{mora_counter}"
                mora_counter += 1
                norm_py = normalize_single_pinyin(seg_surface) or seg_surface.lower()
                override_raw = overrides.get(t_id)
                chosen = normalize_single_pinyin(override_raw) if override_raw else norm_py
                if not chosen:
                    chosen = norm_py
                candidates = _dedupe_keep_order([chosen, norm_py])
                if rules.kana_mode == KanaOutputMode.ROMAJI or _has_pinyin_diacritic_or_tone(seg_surface):
                    display_val = chosen
                else:
                    display_val = seg_surface
                tokens.append(
                    LyricToken(
                        id=t_id,
                        surface=seg_surface,
                        reading=chosen,
                        candidates=candidates,
                        pos="LATIN",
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
                        kana=chosen,
                        display=display_val,
                        kind="normal",
                        surface=seg_surface,
                        reading_candidates=candidates if len(candidates) > 1 else [],
                        line_index=line_idx,
                        char_start=abs_start,
                        char_end=abs_end,
                    )
                )

        line_offset += len(line) + 1

    singable_count = sum(1 for m in morae if m.kind != "newline")
    return LyricAnalysisResult(tokens=tokens, morae=morae, total_morae=singable_count)


# ---------------------------------------------------------------------------
# English Singing Dictionary, Syllable Splitter & ARPABET G2P Fallback
# ---------------------------------------------------------------------------

# High-frequency English singing vocabulary: lowercase word -> [(syllable, arpabet), ...]
_ENGLISH_SINGING_DICT: dict[str, list[tuple[str, str]]] = {
    # Pronouns, articles, conjunctions, prepositions, auxiliaries
    "a": [("a", "ah")],
    "an": [("an", "ae n")],
    "the": [("the", "dh ah")],
    "i": [("i", "ay")],
    "me": [("me", "m iy")],
    "my": [("my", "m ay")],
    "mine": [("mine", "m ay n")],
    "you": [("you", "y uw")],
    "your": [("your", "y ao r")],
    "yours": [("yours", "y ao r z")],
    "we": [("we", "w iy")],
    "us": [("us", "ah s")],
    "our": [("our", "aw r")],
    "ours": [("ours", "aw r z")],
    "he": [("he", "hh iy")],
    "him": [("him", "hh ih m")],
    "his": [("his", "hh ih z")],
    "she": [("she", "sh iy")],
    "her": [("her", "hh er")],
    "hers": [("hers", "hh er z")],
    "it": [("it", "ih t")],
    "its": [("its", "ih t s")],
    "they": [("they", "dh ey")],
    "them": [("them", "dh eh m")],
    "their": [("their", "dh eh r")],
    "theirs": [("theirs", "dh eh r z")],
    "this": [("this", "dh ih s")],
    "that": [("that", "dh ae t")],
    "these": [("these", "dh iy z")],
    "those": [("those", "dh ow z")],
    "who": [("who", "hh uw")],
    "whom": [("whom", "hh uw m")],
    "whose": [("whose", "hh uw z")],
    "what": [("what", "w ah t")],
    "which": [("which", "w ih ch")],
    "where": [("where", "w eh r")],
    "when": [("when", "w eh n")],
    "why": [("why", "w ay")],
    "how": [("how", "hh aw")],
    "and": [("and", "ae n d")],
    "or": [("or", "ao r")],
    "but": [("but", "b ah t")],
    "for": [("for", "f ao r")],
    "nor": [("nor", "n ao r")],
    "so": [("so", "s ow")],
    "yet": [("yet", "y eh t")],
    "in": [("in", "ih n")],
    "on": [("on", "aa n")],
    "at": [("at", "ae t")],
    "to": [("to", "t uw")],
    "of": [("of", "ah v")],
    "off": [("off", "ao f")],
    "by": [("by", "b ay")],
    "as": [("as", "ae z")],
    "with": [("with", "w ih dh")],
    "from": [("from", "f r ah m")],
    "into": [("in", "ih n"), ("to", "t uw")],
    "onto": [("on", "aa n"), ("to", "t uw")],
    "upon": [("up", "ah p"), ("on", "aa n")],
    "about": [("a", "ah"), ("bout", "b aw t")],
    "above": [("a", "ah"), ("bove", "b ah v")],
    "across": [("a", "ah"), ("cross", "k r ao s")],
    "after": [("af", "ae f"), ("ter", "t er")],
    "again": [("a", "ah"), ("gain", "g eh n")],
    "against": [("a", "ah"), ("gainst", "g eh n s t")],
    "along": [("a", "ah"), ("long", "l ao ng")],
    "alone": [("a", "ah"), ("lone", "l ow n")],
    "always": [("al", "ao l"), ("ways", "w ey z")],
    "almost": [("al", "ao l"), ("most", "m ow s t")],
    "already": [("al", "ao l"), ("read", "r eh d"), ("y", "iy")],
    "also": [("al", "ao l"), ("so", "s ow")],
    "am": [("am", "ae m")],
    "are": [("are", "aa r")],
    "is": [("is", "ih z")],
    "was": [("was", "w aa z")],
    "were": [("were", "w er")],
    "be": [("be", "b iy")],
    "been": [("been", "b ih n")],
    "being": [("be", "b iy"), ("ing", "ih ng")],
    "have": [("have", "hh ae v")],
    "has": [("has", "hh ae z")],
    "had": [("had", "hh ae d")],
    "do": [("do", "d uw")],
    "does": [("does", "d ah z")],
    "did": [("did", "d ih d")],
    "done": [("done", "d ah n")],
    "will": [("will", "w ih l")],
    "would": [("would", "w uh d")],
    "shall": [("shall", "sh ae l")],
    "should": [("should", "sh uh d")],
    "can": [("can", "k ae n")],
    "could": [("could", "k uh d")],
    "may": [("may", "m ey")],
    "might": [("might", "m ay t")],
    "must": [("must", "m ah s t")],
    "not": [("not", "n aa t")],
    "no": [("no", "n ow")],
    "yes": [("yes", "y eh s")],
    "all": [("all", "ao l")],
    "any": [("an", "eh n"), ("y", "iy")],
    "some": [("some", "s ah m")],
    "each": [("each", "iy ch")],
    "every": [("ev", "eh v"), ("ry", "r iy")],
    "more": [("more", "m ao r")],
    "most": [("most", "m ow s t")],
    "much": [("much", "m ah ch")],
    "many": [("man", "m eh n"), ("y", "iy")],
    "other": [("oth", "ah dh"), ("er", "er")],
    "another": [("an", "ah n"), ("oth", "ah dh"), ("er", "er")],
    "just": [("just", "jh ah s t")],
    "only": [("on", "ow n"), ("ly", "l iy")],
    "still": [("still", "s t ih l")],
    "even": [("e", "iy"), ("ven", "v ah n")],
    "ever": [("ev", "eh v"), ("er", "er")],
    "never": [("nev", "n eh v"), ("er", "er")],
    "now": [("now", "n aw")],
    "here": [("here", "hh ih r")],
    "there": [("there", "dh eh r")],
    "then": [("then", "dh eh n")],
    "than": [("than", "dh ae n")],
    "if": [("if", "ih f")],
    "while": [("while", "w ay l")],
    "until": [("un", "ah n"), ("til", "t ih l")],
    "up": [("up", "ah p")],
    "down": [("down", "d aw n")],
    "out": [("out", "aw t")],
    "over": [("o", "ow"), ("ver", "v er")],
    "under": [("un", "ah n"), ("der", "d er")],
    "through": [("through", "th r uw")],
    "away": [("a", "ah"), ("way", "w ey")],
    "back": [("back", "b ae k")],
    "before": [("be", "b ih"), ("fore", "f ao r")],
    "behind": [("be", "b ih"), ("hind", "hh ay n d")],
    "below": [("be", "b ih"), ("low", "l ow")],
    "beneath": [("be", "b ih"), ("neath", "n iy th")],
    "beside": [("be", "b ih"), ("side", "s ay d")],
    "between": [("be", "b ih"), ("tween", "t w iy n")],
    "beyond": [("be", "b iy"), ("yond", "aa n d")],
    "around": [("a", "ah"), ("round", "r aw n d")],
    "inside": [("in", "ih n"), ("side", "s ay d")],
    "outside": [("out", "aw t"), ("side", "s ay d")],
    "within": [("with", "w ih dh"), ("in", "ih n")],
    "without": [("with", "w ih dh"), ("out", "aw t")],
    "toward": [("to", "t ah"), ("ward", "w ao r d")],
    "very": [("ver", "v eh r"), ("y", "iy")],
    "too": [("too", "t uw")],
    "such": [("such", "s ah ch")],
    "like": [("like", "l ay k")],
    # Contractions & vocal interjections
    "i'm": [("i'm", "ay m")],
    "i'll": [("i'll", "ay l")],
    "i've": [("i've", "ay v")],
    "i'd": [("i'd", "ay d")],
    "you're": [("you're", "y uh r")],
    "you'll": [("you'll", "y uw l")],
    "you've": [("you've", "y uw v")],
    "you'd": [("you'd", "y uw d")],
    "we're": [("we're", "w ih r")],
    "we'll": [("we'll", "w iy l")],
    "we've": [("we've", "w iy v")],
    "they're": [("they're", "dh eh r")],
    "they'll": [("they'll", "dh ey l")],
    "they've": [("they've", "dh ey v")],
    "he's": [("he's", "hh iy z")],
    "she's": [("she's", "sh iy z")],
    "it's": [("it's", "ih t s")],
    "that's": [("that's", "dh ae t s")],
    "there's": [("there's", "dh eh r z")],
    "what's": [("what's", "w ah t s")],
    "who's": [("who's", "hh uw z")],
    "let's": [("let's", "l eh t s")],
    "don't": [("don't", "d ow n t")],
    "doesn't": [("does", "d ah z"), ("n't", "ah n t")],
    "didn't": [("did", "d ih d"), ("n't", "ah n t")],
    "won't": [("won't", "w ow n t")],
    "wouldn't": [("would", "w uh d"), ("n't", "ah n t")],
    "can't": [("can't", "k ae n t")],
    "couldn't": [("could", "k uh d"), ("n't", "ah n t")],
    "shouldn't": [("should", "sh uh d"), ("n't", "ah n t")],
    "isn't": [("is", "ih z"), ("n't", "ah n t")],
    "aren't": [("aren't", "aa r n t")],
    "wasn't": [("was", "w aa z"), ("n't", "ah n t")],
    "weren't": [("weren't", "w er n t")],
    "haven't": [("have", "hh ae v"), ("n't", "ah n t")],
    "hasn't": [("has", "hh ae z"), ("n't", "ah n t")],
    "ain't": [("ain't", "ey n t")],
    "gonna": [("gon", "g aa n"), ("na", "ah")],
    "wanna": [("wan", "w aa n"), ("na", "ah")],
    "gotta": [("got", "g aa t"), ("ta", "ah")],
    "yeah": [("yeah", "y ae")],
    "oh": [("oh", "ow")],
    "ah": [("ah", "aa")],
    "ooh": [("ooh", "uw")],
    "woah": [("woah", "w ow")],
    "whoa": [("whoa", "w ow")],
    "hey": [("hey", "hh ey")],
    "la": [("la", "l aa")],
    "na": [("na", "n aa")],
    "da": [("da", "d aa")],
    # Core lyric & pop singing vocabulary
    "hello": [("hel", "hh eh"), ("lo", "l ow")],
    "melody": [("mel", "m eh l"), ("o", "ah"), ("dy", "d iy")],
    "starlight": [("star", "s t aa r"), ("light", "l ay t")],
    "believe": [("be", "b ih"), ("lieve", "l iy v")],
    "world": [("world", "w er l d")],
    "read": [("read", "r iy d")],
    "live": [("live", "l ih v")],
    "wind": [("wind", "w ih n d")],
    "tear": [("tear", "t ih r")],
    "lead": [("lead", "l iy d")],
    "close": [("close", "k l ow s")],
    "bow": [("bow", "b aw")],
    "dove": [("dove", "d ah v")],
    "record": [("re", "r ih"), ("cord", "k ao r d")],
    "present": [("pres", "p r eh z"), ("ent", "ah n t")],
    "love": [("love", "l ah v")],
    "loved": [("loved", "l ah v d")],
    "lover": [("lov", "l ah v"), ("er", "er")],
    "loving": [("lov", "l ah v"), ("ing", "ih ng")],
    "heart": [("heart", "hh aa r t")],
    "hearts": [("hearts", "hh aa r t s")],
    "heartbeat": [("heart", "hh aa r t"), ("beat", "b iy t")],
    "star": [("star", "s t aa r")],
    "stars": [("stars", "s t aa r z")],
    "starry": [("star", "s t aa r"), ("ry", "iy")],
    "light": [("light", "l ay t")],
    "lights": [("lights", "l ay t s")],
    "lightning": [("light", "l ay t"), ("ning", "n ih ng")],
    "night": [("night", "n ay t")],
    "nights": [("nights", "n ay t s")],
    "nightmare": [("night", "n ay t"), ("mare", "m eh r")],
    "tonight": [("to", "t ah"), ("night", "n ay t")],
    "midnight": [("mid", "m ih d"), ("night", "n ay t")],
    "moon": [("moon", "m uw n")],
    "moonlight": [("moon", "m uw n"), ("light", "l ay t")],
    "sun": [("sun", "s ah n")],
    "sunlight": [("sun", "s ah n"), ("light", "l ay t")],
    "sunrise": [("sun", "s ah n"), ("rise", "r ay z")],
    "sunset": [("sun", "s ah n"), ("set", "s eh t")],
    "sunshine": [("sun", "s ah n"), ("shine", "sh ay n")],
    "sky": [("sky", "s k ay")],
    "skyline": [("sky", "s k ay"), ("line", "l ay n")],
    "cloud": [("cloud", "k l aw d")],
    "clouds": [("clouds", "k l aw d z")],
    "rain": [("rain", "r ey n")],
    "rainbow": [("rain", "r ey n"), ("bow", "b ow")],
    "snow": [("snow", "s n ow")],
    "storm": [("storm", "s t ao r m")],
    "thunder": [("thun", "th ah n"), ("der", "d er")],
    "dream": [("dream", "d r iy m")],
    "dreams": [("dreams", "d r iy m z")],
    "dreamer": [("dream", "d r iy m"), ("er", "er")],
    "dreaming": [("dream", "d r iy m"), ("ing", "ih ng")],
    "sing": [("sing", "s ih ng")],
    "singer": [("sing", "s ih ng"), ("er", "er")],
    "singing": [("sing", "s ih ng"), ("ing", "ih ng")],
    "song": [("song", "s ao ng")],
    "songs": [("songs", "s ao ng z")],
    "music": [("mu", "m y uw"), ("sic", "z ih k")],
    "rhythm": [("rhy", "r ih"), ("thm", "dh ah m")],
    "harmony": [("har", "hh aa r"), ("mo", "m ah"), ("ny", "n iy")],
    "symphony": [("sym", "s ih m"), ("pho", "f ah"), ("ny", "n iy")],
    "chorus": [("cho", "k ao r"), ("rus", "ah s")],
    "voice": [("voice", "v oy s")],
    "voices": [("voi", "v oy"), ("ces", "s ih z")],
    "sound": [("sound", "s aw n d")],
    "sounds": [("sounds", "s aw n d z")],
    "echo": [("ech", "eh k"), ("o", "ow")],
    "echoes": [("ech", "eh k"), ("oes", "ow z")],
    "silence": [("si", "s ay"), ("lence", "l ah n s")],
    "silent": [("si", "s ay"), ("lent", "l ah n t")],
    "whisper": [("whis", "w ih s"), ("per", "p er")],
    "forever": [("for", "f ao r"), ("ev", "eh v"), ("er", "er")],
    "together": [("to", "t ah"), ("geth", "g eh dh"), ("er", "er")],
    "tomorrow": [("to", "t ah"), ("mor", "m aa r"), ("row", "ow")],
    "today": [("to", "t ah"), ("day", "d ey")],
    "yesterday": [("yes", "y eh s"), ("ter", "t er"), ("day", "d ey")],
    "remember": [("re", "r ih"), ("mem", "m eh m"), ("ber", "b er")],
    "forget": [("for", "f er"), ("get", "g eh t")],
    "forgive": [("for", "f er"), ("give", "g ih v")],
    "forgotten": [("for", "f er"), ("got", "g aa t"), ("ten", "ah n")],
    "memory": [("mem", "m eh m"), ("o", "er"), ("ry", "iy")],
    "memories": [("mem", "m eh m"), ("o", "er"), ("ries", "iy z")],
    "everything": [("ev", "eh v"), ("ry", "r iy"), ("thing", "th ih ng")],
    "everyone": [("ev", "eh v"), ("ry", "r iy"), ("one", "w ah n")],
    "everywhere": [("ev", "eh v"), ("ry", "r iy"), ("where", "w eh r")],
    "anything": [("an", "eh n"), ("y", "iy"), ("thing", "th ih ng")],
    "something": [("some", "s ah m"), ("thing", "th ih ng")],
    "nothing": [("noth", "n ah th"), ("ing", "ih ng")],
    "someone": [("some", "s ah m"), ("one", "w ah n")],
    "somebody": [("some", "s ah m"), ("bod", "b aa d"), ("y", "iy")],
    "nobody": [("no", "n ow"), ("bod", "b aa d"), ("y", "iy")],
    "somewhere": [("some", "s ah m"), ("where", "w eh r")],
    "nowhere": [("no", "n ow"), ("where", "w eh r")],
    "beautiful": [("beau", "b y uw"), ("ti", "t ah"), ("ful", "f ah l")],
    "wonderful": [("won", "w ah n"), ("der", "d er"), ("ful", "f ah l")],
    "wonder": [("won", "w ah n"), ("der", "d er")],
    "miracle": [("mir", "m ih r"), ("a", "ah"), ("cle", "k ah l")],
    "magic": [("mag", "m ae jh"), ("ic", "ih k")],
    "magical": [("mag", "m ae jh"), ("i", "ih"), ("cal", "k ah l")],
    "angel": [("an", "ey n"), ("gel", "jh ah l")],
    "heaven": [("heav", "hh eh v"), ("en", "ah n")],
    "paradise": [("par", "p eh r"), ("a", "ah"), ("dise", "d ay s")],
    "destiny": [("des", "d eh s"), ("ti", "t ah"), ("ny", "n iy")],
    "eternal": [("e", "ih"), ("ter", "t er"), ("nal", "n ah l")],
    "eternity": [("e", "ih"), ("ter", "t er"), ("ni", "n ah"), ("ty", "t iy")],
    "infinite": [("in", "ih n"), ("fi", "f ah"), ("nite", "n ah t")],
    "infinity": [("in", "ih n"), ("fin", "f ih n"), ("i", "ih"), ("ty", "t iy")],
    "universe": [("u", "y uw"), ("ni", "n ah"), ("verse", "v er s")],
    "galaxy": [("gal", "g ae l"), ("ax", "ah k"), ("y", "s iy")],
    "planet": [("plan", "p l ae n"), ("et", "ah t")],
    "ocean": [("o", "ow"), ("cean", "sh ah n")],
    "river": [("riv", "r ih v"), ("er", "er")],
    "mountain": [("moun", "m aw n"), ("tain", "t ah n")],
    "flower": [("flow", "f l aw"), ("er", "er")],
    "flowers": [("flow", "f l aw"), ("ers", "er z")],
    "petal": [("pet", "p eh t"), ("al", "ah l")],
    "petals": [("pet", "p eh t"), ("als", "ah l z")],
    "garden": [("gar", "g aa r"), ("den", "d ah n")],
    "shadow": [("shad", "sh ae d"), ("ow", "ow")],
    "shadows": [("shad", "sh ae d"), ("ows", "ow z")],
    "mirror": [("mir", "m ih r"), ("ror", "er")],
    "crystal": [("crys", "k r ih s"), ("tal", "t ah l")],
    "diamond": [("di", "d ay"), ("a", "ah"), ("mond", "m ah n d")],
    "silver": [("sil", "s ih l"), ("ver", "v er")],
    "golden": [("gold", "g ow l d"), ("en", "ah n")],
    "gold": [("gold", "g ow l d")],
    "fire": [("fi", "f ay"), ("re", "er")],
    "flame": [("flame", "f l ey m")],
    "spark": [("spark", "s p aa r k")],
    "sparkle": [("spar", "s p aa r"), ("kle", "k ah l")],
    "shine": [("shine", "sh ay n")],
    "shining": [("shi", "sh ay"), ("ning", "n ih ng")],
    "glow": [("glow", "g l ow")],
    "glowing": [("glow", "g l ow"), ("ing", "ih ng")],
    "bright": [("bright", "b r ay t")],
    "dark": [("dark", "d aa r k")],
    "darkness": [("dark", "d aa r k"), ("ness", "n ah s")],
    "dawn": [("dawn", "d ao n")],
    "twilight": [("twi", "t w ay"), ("light", "l ay t")],
    "morning": [("morn", "m ao r n"), ("ing", "ih ng")],
    "evening": [("eve", "iy v"), ("ning", "n ih ng")],
    "day": [("day", "d ey")],
    "days": [("days", "d ey z")],
    "daylight": [("day", "d ey"), ("light", "l ay t")],
    "time": [("time", "t ay m")],
    "times": [("times", "t ay m z")],
    "moment": [("mo", "m ow"), ("ment", "m ah n t")],
    "moments": [("mo", "m ow"), ("ments", "m ah n t s")],
    "second": [("sec", "s eh k"), ("ond", "ah n d")],
    "minute": [("min", "m ih n"), ("ute", "ah t")],
    "hour": [("ou", "aw"), ("er", "er")],
    "hours": [("ou", "aw"), ("ers", "er z")],
    "year": [("year", "y ih r")],
    "years": [("years", "y ih r z")],
    "season": [("sea", "s iy"), ("son", "z ah n")],
    "seasons": [("sea", "s iy"), ("sons", "z ah n z")],
    "spring": [("spring", "s p r ih ng")],
    "summer": [("sum", "s ah m"), ("mer", "m er")],
    "autumn": [("au", "ao"), ("tumn", "t ah m")],
    "winter": [("win", "w ih n"), ("ter", "t er")],
    "life": [("life", "l ay f")],
    "living": [("liv", "l ih v"), ("ing", "ih ng")],
    "alive": [("a", "ah"), ("live", "l ay v")],
    "soul": [("soul", "s ow l")],
    "souls": [("souls", "s ow l z")],
    "spirit": [("spir", "s p ih r"), ("it", "ih t")],
    "mind": [("mind", "m ay n d")],
    "body": [("bod", "b aa d"), ("y", "iy")],
    "eye": [("eye", "ay")],
    "eyes": [("eyes", "ay z")],
    "face": [("face", "f ey s")],
    "hand": [("hand", "hh ae n d")],
    "hands": [("hands", "hh ae n d z")],
    "arm": [("arm", "aa r m")],
    "arms": [("arms", "aa r m z")],
    "wing": [("wing", "w ih ng")],
    "wings": [("wings", "w ih ng z")],
    "breath": [("breath", "b r eh th")],
    "breathe": [("breathe", "b r iy dh")],
    "tears": [("tears", "t ih r z")],
    "smile": [("smile", "s m ay l")],
    "smiling": [("smi", "s m ay"), ("ling", "l ih ng")],
    "laugh": [("laugh", "l ae f")],
    "cry": [("cry", "k r ay")],
    "crying": [("cry", "k r ay"), ("ing", "ih ng")],
    "kiss": [("kiss", "k ih s")],
    "touch": [("touch", "t ah ch")],
    "hold": [("hold", "hh ow l d")],
    "holding": [("hold", "hh ow l d"), ("ing", "ih ng")],
    "feel": [("feel", "f iy l")],
    "feeling": [("feel", "f iy l"), ("ing", "ih ng")],
    "feelings": [("feel", "f iy l"), ("ings", "ih ng z")],
    "know": [("know", "n ow")],
    "knowing": [("know", "n ow"), ("ing", "ih ng")],
    "think": [("think", "th ih ng k")],
    "thought": [("thought", "th ao t")],
    "thoughts": [("thoughts", "th ao t s")],
    "hope": [("hope", "hh ow p")],
    "wish": [("wish", "w ih sh")],
    "wishes": [("wish", "w ih sh"), ("es", "ih z")],
    "pray": [("pray", "p r ey")],
    "prayer": [("pray", "p r eh"), ("er", "r")],
    "promise": [("prom", "p r aa m"), ("ise", "ah s")],
    "truth": [("truth", "t r uw th")],
    "true": [("true", "t r uw")],
    "lie": [("lie", "l ay")],
    "lies": [("lies", "l ay z")],
    "secret": [("se", "s iy"), ("cret", "k r ah t")],
    "secrets": [("se", "s iy"), ("crets", "k r ah t s")],
    "story": [("sto", "s t ao r"), ("ry", "iy")],
    "stories": [("sto", "s t ao r"), ("ries", "iy z")],
    "word": [("word", "w er d")],
    "words": [("words", "w er d z")],
    "name": [("name", "n ey m")],
    "home": [("home", "hh ow m")],
    "road": [("road", "r ow d")],
    "path": [("path", "p ae th")],
    "way": [("way", "w ey")],
    "ways": [("ways", "w ey z")],
    "place": [("place", "p l ey s")],
    "places": [("pla", "p l ey"), ("ces", "s ih z")],
    "city": [("cit", "s ih t"), ("y", "iy")],
    "street": [("street", "s t r iy t")],
    "window": [("win", "w ih n"), ("dow", "d ow")],
    "door": [("door", "d ao r")],
    "bridge": [("bridge", "b r ih jh")],
    "tower": [("tow", "t aw"), ("er", "er")],
    "island": [("is", "ay"), ("land", "l ah n d")],
    "journey": [("jour", "jh er"), ("ney", "n iy")],
    "distance": [("dis", "d ih s"), ("tance", "t ah n s")],
    "horizon": [("ho", "hh er"), ("ri", "ay"), ("zon", "z ah n")],
    "future": [("fu", "f y uw"), ("ture", "ch er")],
    "past": [("past", "p ae s t")],
    "begin": [("be", "b ih"), ("gin", "g ih n")],
    "beginning": [("be", "b ih"), ("gin", "g ih n"), ("ning", "ih ng")],
    "start": [("start", "s t aa r t")],
    "end": [("end", "eh n d")],
    "endless": [("end", "eh n d"), ("less", "l ah s")],
    "final": [("fi", "f ay"), ("nal", "n ah l")],
    "finally": [("fi", "f ay"), ("nal", "n ah"), ("ly", "l iy")],
    "fade": [("fade", "f ey d")],
    "fading": [("fa", "f ey"), ("ding", "d ih ng")],
    "fall": [("fall", "f ao l")],
    "falling": [("fall", "f ao l"), ("ing", "ih ng")],
    "fly": [("fly", "f l ay")],
    "flying": [("fly", "f l ay"), ("ing", "ih ng")],
    "rise": [("rise", "r ay z")],
    "rising": [("ri", "r ay"), ("sing", "z ih ng")],
    "run": [("run", "r ah n")],
    "running": [("run", "r ah n"), ("ning", "ih ng")],
    "walk": [("walk", "w ao k")],
    "walking": [("walk", "w ao k"), ("ing", "ih ng")],
    "dance": [("dance", "d ae n s")],
    "dancing": [("dan", "d ae n"), ("cing", "s ih ng")],
    "wait": [("wait", "w ey t")],
    "waiting": [("wait", "w ey t"), ("ing", "ih ng")],
    "wake": [("wake", "w ey k")],
    "waking": [("wa", "w ey"), ("king", "k ih ng")],
    "awake": [("a", "ah"), ("wake", "w ey k")],
    "sleep": [("sleep", "s l iy p")],
    "sleeping": [("sleep", "s l iy p"), ("ing", "ih ng")],
    "call": [("call", "k ao l")],
    "calling": [("call", "k ao l"), ("ing", "ih ng")],
    "say": [("say", "s ey")],
    "saying": [("say", "s ey"), ("ing", "ih ng")],
    "said": [("said", "s eh d")],
    "tell": [("tell", "t eh l")],
    "speak": [("speak", "s p iy k")],
    "hear": [("hear", "hh ih r")],
    "heard": [("heard", "hh er d")],
    "listen": [("lis", "l ih s"), ("ten", "ah n")],
    "see": [("see", "s iy")],
    "seen": [("seen", "s iy n")],
    "saw": [("saw", "s ao")],
    "look": [("look", "l uh k")],
    "looking": [("look", "l uh k"), ("ing", "ih ng")],
    "watch": [("watch", "w aa ch")],
    "find": [("find", "f ay n d")],
    "found": [("found", "f aw n d")],
    "lose": [("lose", "l uw z")],
    "lost": [("lost", "l ao s t")],
    "keep": [("keep", "k iy p")],
    "give": [("give", "g ih v")],
    "giving": [("giv", "g ih v"), ("ing", "ih ng")],
    "take": [("take", "t ey k")],
    "taking": [("ta", "t ey"), ("king", "k ih ng")],
    "make": [("make", "m ey k")],
    "making": [("ma", "m ey"), ("king", "k ih ng")],
    "made": [("made", "m ey d")],
    "come": [("come", "k ah m")],
    "coming": [("com", "k ah m"), ("ing", "ih ng")],
    "came": [("came", "k ey m")],
    "go": [("go", "g ow")],
    "going": [("go", "g ow"), ("ing", "ih ng")],
    "gone": [("gone", "g ao n")],
    "went": [("went", "w eh n t")],
    "stay": [("stay", "s t ey")],
    "leave": [("leave", "l iy v")],
    "left": [("left", "l eh f t")],
    "turn": [("turn", "t er n")],
    "change": [("change", "ch ey n jh")],
    "break": [("break", "b r ey k")],
    "breaking": [("break", "b r ey k"), ("ing", "ih ng")],
    "broken": [("bro", "b r ow"), ("ken", "k ah n")],
    "burn": [("burn", "b er n")],
    "burning": [("burn", "b er n"), ("ing", "ih ng")],
    "reach": [("reach", "r iy ch")],
    "save": [("save", "s ey v")],
    "need": [("need", "n iy d")],
    "want": [("want", "w aa n t")],
    "miss": [("miss", "m ih s")],
    "try": [("try", "t r ay")],
    "trying": [("try", "t r ay"), ("ing", "ih ng")],
    "play": [("play", "p l ey")],
    "open": [("o", "ow"), ("pen", "p ah n")],
    "free": [("free", "f r iy")],
    "freedom": [("free", "f r iy"), ("dom", "d ah m")],
    "peace": [("peace", "p iy s")],
    "pain": [("pain", "p ey n")],
    "sorrow": [("sor", "s aa r"), ("row", "ow")],
    "sorry": [("sor", "s aa r"), ("ry", "iy")],
    "happy": [("hap", "hh ae p"), ("py", "iy")],
    "sad": [("sad", "s ae d")],
    "lonely": [("lone", "l ow n"), ("ly", "l iy")],
    "cold": [("cold", "k ow l d")],
    "warm": [("warm", "w ao r m")],
    "sweet": [("sweet", "s w iy t")],
    "soft": [("soft", "s ao f t")],
    "gentle": [("gen", "jh eh n"), ("tle", "t ah l")],
    "quiet": [("qui", "k w ay"), ("et", "ah t")],
    "deep": [("deep", "d iy p")],
    "high": [("high", "hh ay")],
    "low": [("low", "l ow")],
    "far": [("far", "f aa r")],
    "near": [("near", "n ih r")],
    "long": [("long", "l ao ng")],
    "new": [("new", "n uw")],
    "old": [("old", "ow l d")],
    "young": [("young", "y ah ng")],
    "good": [("good", "g uh d")],
    "goodbye": [("good", "g uh d"), ("bye", "b ay")],
    "better": [("bet", "b eh t"), ("ter", "er")],
    "best": [("best", "b eh s t")],
    "great": [("great", "g r ey t")],
    "little": [("lit", "l ih t"), ("tle", "ah l")],
    "small": [("small", "s m ao l")],
    "big": [("big", "b ih g")],
    "strong": [("strong", "s t r ao ng")],
    "brave": [("brave", "b r ey v")],
    "wild": [("wild", "w ay l d")],
    "pure": [("pure", "p y uh r")],
    "clear": [("clear", "k l ih r")],
    "blue": [("blue", "b l uw")],
    "red": [("red", "r eh d")],
    "white": [("white", "w ay t")],
    "black": [("black", "b l ae k")],
    "green": [("green", "g r iy n")],
    "color": [("col", "k ah l"), ("or", "er")],
    "colors": [("col", "k ah l"), ("ors", "er z")],
    "one": [("one", "w ah n")],
    "two": [("two", "t uw")],
    "three": [("three", "th r iy")],
    "four": [("four", "f ao r")],
    "five": [("five", "f ay v")],
    "six": [("six", "s ih k s")],
    "seven": [("sev", "s eh v"), ("en", "ah n")],
    "eight": [("eight", "ey t")],
    "nine": [("nine", "n ay n")],
    "ten": [("ten", "t eh n")],
    "hundred": [("hun", "hh ah n"), ("dred", "d r ah d")],
    "thousand": [("thou", "th aw"), ("sand", "z ah n d")],
    "million": [("mil", "m ih l"), ("lion", "y ah n")],
    "first": [("first", "f er s t")],
    "last": [("last", "l ae s t")],
    "next": [("next", "n eh k s t")],
    "once": [("once", "w ah n s")],
    "twice": [("twice", "t w ay s")],
    "people": [("peo", "p iy"), ("ple", "p ah l")],
    "friend": [("friend", "f r eh n d")],
    "friends": [("friends", "f r eh n d z")],
    "baby": [("ba", "b ey"), ("by", "b iy")],
    "girl": [("girl", "g er l")],
    "boy": [("boy", "b oy")],
    "man": [("man", "m ae n")],
    "woman": [("wom", "w uh m"), ("an", "ah n")],
    "child": [("child", "ch ay l d")],
    "mother": [("moth", "m ah dh"), ("er", "er")],
    "father": [("fa", "f aa"), ("ther", "dh er")],
    "hero": [("he", "hh ih"), ("ro", "r ow")],
    "queen": [("queen", "k w iy n")],
    "king": [("king", "k ih ng")],
    "princess": [("prin", "p r ih n"), ("cess", "s eh s")],
    "water": [("wa", "w ao"), ("ter", "t er")],
    "earth": [("earth", "er th")],
    "air": [("air", "eh r")],
    "space": [("space", "s p ey s")],
    "sea": [("sea", "s iy")],
    "wave": [("wave", "w ey v")],
    "waves": [("waves", "w ey v z")],
    "butterfly": [("but", "b ah t"), ("ter", "er"), ("fly", "f l ay")],
    "lullaby": [("lul", "l ah l"), ("la", "ah"), ("by", "b ay")],
    "gravity": [("grav", "g r ae v"), ("i", "ah"), ("ty", "t iy")],
    "illusion": [("il", "ih l"), ("lu", "uw"), ("sion", "zh ah n")],
    "emotion": [("e", "ih"), ("mo", "m ow"), ("tion", "sh ah n")],
    "energy": [("en", "eh n"), ("er", "er"), ("gy", "jh iy")],
    "radiant": [("ra", "r ey"), ("di", "d iy"), ("ant", "ah n t")],
    "serenade": [("ser", "s eh r"), ("e", "ah"), ("nade", "n ey d")],
    "solitude": [("sol", "s aa l"), ("i", "ah"), ("tude", "t uw d")],
    "velocity": [("ve", "v ah"), ("loc", "l aa s"), ("i", "ah"), ("ty", "t iy")],
    "vocal": [("vo", "v ow"), ("cal", "k ah l")],
    "piano": [("pi", "p iy"), ("an", "ae n"), ("o", "ow")],
    "guitar": [("gui", "g ih"), ("tar", "t aa r")],
    "maybe": [("may", "m ey"), ("be", "b iy")],
    "because": [("be", "b ih"), ("cause", "k ao z")],
    "please": [("please", "p l iy z")],
    "thank": [("thank", "th ae ng k")],
    "thanks": [("thanks", "th ae ng k s")],
    "welcome": [("wel", "w eh l"), ("come", "k ah m")],
    "fear": [("fear", "f ih r")],
    "faith": [("faith", "f ey th")],
    "grace": [("grace", "g r ey s")],
    "glory": [("glo", "g l ao r"), ("ry", "iy")],
    "power": [("pow", "p aw"), ("er", "er")],
    "courage": [("cour", "k er"), ("age", "ih jh")],
    "beauty": [("beau", "b y uw"), ("ty", "t iy")],
    "joy": [("joy", "jh oy")],
    "pride": [("pride", "p r ay d")],
    "fate": [("fate", "f ey t")],
    "chance": [("chance", "ch ae n s")],
    "choice": [("choice", "ch oy s")],
    "reason": [("rea", "r iy"), ("son", "z ah n")],
    "answer": [("an", "ae n"), ("swer", "s er")],
    "question": [("ques", "k w eh s"), ("tion", "ch ah n")],
    "picture": [("pic", "p ih k"), ("ture", "ch er")],
    "escape": [("es", "ih s"), ("cape", "k ey p")],
    "return": [("re", "r ih"), ("turn", "t er n")],
    "remain": [("re", "r ih"), ("main", "m ey n")],
    "release": [("re", "r ih"), ("lease", "l iy s")],
    "reflect": [("re", "r ih"), ("flect", "f l eh k t")],
    "disappear": [("dis", "d ih s"), ("ap", "ah"), ("pear", "p ih r")],
    "understand": [("un", "ah n"), ("der", "d er"), ("stand", "s t ae n d")],
    "impossible": [("im", "ih m"), ("pos", "p aa s"), ("si", "ah"), ("ble", "b ah l")],
    "invisible": [("in", "ih n"), ("vis", "v ih z"), ("i", "ah"), ("ble", "b ah l")],
}

# Common English heteronyms so users can switch readings in candidate bubbles
_ENGLISH_HETERONYMS: dict[str, list[str]] = {
    "read": ["r iy d", "r eh d"],
    "live": ["l ih v", "l ay v"],
    "wind": ["w ih n d", "w ay n d"],
    "tear": ["t ih r", "t eh r"],
    "lead": ["l iy d", "l eh d"],
    "close": ["k l ow s", "k l ow z"],
    "bow": ["b aw", "b ow"],
    "dove": ["d ah v", "d ow v"],
    "the": ["dh ah", "dh iy"],
    "a": ["ah", "ey"],
}

# Valid English syllable onsets (used for Maximal Onset Principle splitting)
_VALID_EN_ONSETS: frozenset[str] = frozenset(
    {
        "b", "c", "d", "f", "g", "h", "j", "k", "l", "m", "n", "p", "q", "r",
        "s", "t", "v", "w", "x", "y", "z",
        "bl", "br", "ch", "cl", "cr", "dr", "dw", "fl", "fr", "gh", "gl", "gr",
        "kn", "ph", "pl", "pr", "qu", "rh", "sc", "sh", "sk", "sl", "sm", "sn",
        "sp", "sq", "st", "sw", "th", "tr", "tw", "wh", "wr",
        "sch", "scr", "shr", "spl", "spr", "squ", "str", "thr",
    }
)

# Digraphs that must not be split across a syllable boundary
_INSEPARABLE_DIGRAPHS: frozenset[str] = frozenset(
    {"ch", "sh", "th", "ph", "wh", "gh", "ng", "ck", "qu"}
)

_VOWEL_DIGRAPHS: frozenset[str] = frozenset(
    {
        "ai", "ay", "au", "aw", "ea", "ee", "ei", "eu", "ew", "ey",
        "ie", "oa", "oe", "oi", "oo", "ou", "ow", "oy", "ue", "ui", "uy",
    }
)

_VOWEL_TRIGRAPHS: frozenset[str] = frozenset({"eau", "iou", "igh", "eigh", "augh", "ough"})


def _normalize_arpabet_string(raw: str) -> str:
    """Normalize an explicit ARPABET annotation (e.g., 'R EH1 D' -> 'r eh d')."""
    tokens = re.split(r"[\s,]+", raw.strip())
    cleaned: list[str] = []
    for tok in tokens:
        if not tok:
            continue
        t = re.sub(r"[0-2]$", "", tok.lower())
        t = re.sub(r"[^a-z]", "", t)
        if not t:
            continue
        if t in VALID_ARPABET_PHONEMES:
            cleaned.append(t)
        elif t == "h":
            cleaned.append("hh")
        elif t == "ax" or t == "axr":
            cleaned.append("ah" if t == "ax" else "er")
        elif t == "dx":
            cleaned.append("d")
        elif t == "nx":
            cleaned.append("n")
        else:
            cleaned.append(t)
    return " ".join(cleaned)


def _preserve_case_slices(original: str, lower_parts: list[str]) -> list[str]:
    """Slice original word matching lengths of lowercase syllable parts (falls back cleanly)."""
    if sum(len(p) for p in lower_parts) != len(original):
        if original.isupper():
            return [p.upper() for p in lower_parts]
        if original[:1].isupper() and original[1:].islower():
            return [lower_parts[0].capitalize()] + lower_parts[1:]
        return list(lower_parts)
    out: list[str] = []
    idx = 0
    for p in lower_parts:
        out.append(original[idx : idx + len(p)])
        idx += len(p)
    return out


def _is_vowel_at(word: str, idx: int) -> bool:
    ch = word[idx]
    if ch in "aeiou":
        # 'u' after 'q' acts as consonantal glide /w/ when followed by another vowel
        if ch == "u" and idx > 0 and word[idx - 1] == "q" and idx + 1 < len(word) and word[idx + 1] in "aeiouy":
            return False
        return True
    if ch == "y":
        # Initial 'y' before a vowel is consonant /j/ (e.g. yes, you, year)
        if idx == 0 and idx + 1 < len(word) and word[idx + 1] in "aeiou":
            return False
        return True
    return False


def _find_vowel_nuclei(word: str) -> list[tuple[int, int]]:
    """Return (start, end) spans of vowel nuclei in a lowercase alphabetic English word."""
    n = len(word)
    nuclei: list[tuple[int, int]] = []
    i = 0
    while i < n:
        if not _is_vowel_at(word, i):
            i += 1
            continue
        # Check vowel trigraphs like eau / iou
        if i + 3 <= n and word[i : i + 3] in ("eau", "iou"):
            nuclei.append((i, i + 3))
            i += 3
            continue
        # Check vowel digraphs (excluding vowel hiatuses like ia/io/eo/ua/uo)
        if i + 2 <= n and word[i : i + 2] in _VOWEL_DIGRAPHS:
            # Split 'ia'/'io' never in _VOWEL_DIGRAPHS; 'ie' at end of 'quiet'/'diet' or after 'c'/'t'
            nuclei.append((i, i + 2))
            i += 2
            continue
        nuclei.append((i, i + 1))
        i += 1

    # Remove silent final 'e' when there is an earlier nucleus and not syllabic C+le
    if len(nuclei) >= 2:
        last_s, last_e = nuclei[-1]
        if last_e == n and word[last_s:last_e] == "e":
            is_syllabic_le = (
                last_s >= 2
                and word[last_s - 1] == "l"
                and not _is_vowel_at(word, last_s - 2)
            )
            if not is_syllabic_le:
                nuclei.pop()
        # Handle silent '-es' (non-sibilant stem) and '-ed' (non-t/d stem)
        elif last_e == n - 1 and word[last_s:n] == "es":
            stem_end = word[:last_s]
            if not stem_end.endswith(("s", "x", "z", "ch", "sh", "c", "g")):
                nuclei.pop()
        elif last_e == n - 1 and word[last_s:n] == "ed":
            stem_end = word[:last_s]
            if not stem_end.endswith(("t", "d")) and not (
                len(stem_end) >= 2 and stem_end[-1] == "l" and not _is_vowel_at(stem_end, len(stem_end) - 2)
            ):
                nuclei.pop()

    return nuclei


def split_english_syllables(word: str) -> list[str]:
    """
    Split an English word into singable syllables using:
    1. Manual hyphenation if present (e.g. 'be-lieve' -> ['be', 'lieve']);
    2. Curated singing dictionary lookup;
    3. Compound dictionary decomposition (e.g. 'starlight' -> 'star' + 'light');
    4. Phonotactic vowel-nucleus + Maximal Onset Principle algorithm.
    """
    raw = word.strip()
    if not raw:
        return []

    # Manual hyphen specification
    if "-" in raw:
        parts = [p for p in raw.split("-") if p]
        return parts or [raw]

    lower = raw.lower()
    if lower in _ENGLISH_SINGING_DICT:
        dict_parts = [syl for syl, _ in _ENGLISH_SINGING_DICT[lower]]
        return _preserve_case_slices(raw, dict_parts)

    # Pure letters check (keep apostrophe contractions intact if short)
    alpha_only = re.sub(r"[^a-z]", "", lower)
    if not alpha_only or len(alpha_only) <= 3:
        return [raw]

    # Try clean compound split against known dictionary roots (bounded word length to stay O(N))
    if "'" not in lower and 6 <= len(lower) <= 32:
        for split_i in range(3, len(lower) - 2):
            left = lower[:split_i]
            right = lower[split_i:]
            if left in _ENGLISH_SINGING_DICT and right in _ENGLISH_SINGING_DICT:
                combined = [s for s, _ in _ENGLISH_SINGING_DICT[left]] + [
                    s for s, _ in _ENGLISH_SINGING_DICT[right]
                ]
                return _preserve_case_slices(raw, combined)

    # Algorithmic vowel-nucleus + Maximal Onset Principle split
    nuclei = _find_vowel_nuclei(lower)
    if len(nuclei) <= 1:
        return [raw]

    cuts: list[int] = [0]
    for idx in range(len(nuclei) - 1):
        left_end = nuclei[idx][1]
        right_start = nuclei[idx + 1][0]
        cluster = lower[left_end:right_start]

        if not cluster:
            # Vowel hiatus (e.g. ne-on, po-em, ra-di-o)
            cut = right_start
        elif len(cluster) == 1:
            # Single consonant: 'x' stays in coda (ex-it), else V-CV (ti-ger, o-pen)
            cut = right_start if cluster == "x" else left_end
        elif len(cluster) == 2:
            if cluster[0] == cluster[1]:
                # Split geminate double consonants (hel-lo, glim-mer, sum-mer)
                cut = left_end + 1
            elif cluster in _INSEPARABLE_DIGRAPHS:
                # Keep ch/sh/th/ph/wh/qu together; keep ck/ng in coda
                cut = right_start if cluster in ("ck", "ng") else left_end
            elif cluster in _VALID_EN_ONSETS:
                # Keep valid onset cluster on right unless common coda+onset like st/sp after short vowel
                if right_start + 1 < len(lower) and lower[right_start:] in ("le",):
                    cut = left_end
                elif cluster in ("st", "sp", "sk", "nt", "nd", "mp", "lt", "rt", "rk", "rn", "rm", "ld", "lf", "lm", "ln", "lp", "pt", "ct", "ft", "xt"):
                    cut = left_end + 1
                else:
                    cut = left_end
            else:
                cut = left_end + 1
        else:
            # 3+ consonants: Maximal Onset Principle without tearing inseparable digraphs
            cut = left_end + 1
            for offset in range(1, len(cluster)):
                cand_onset = cluster[offset:]
                if cand_onset in _VALID_EN_ONSETS:
                    # Do not split an inseparable digraph across boundary
                    if offset > 0 and cluster[offset - 1 : offset + 1] in _INSEPARABLE_DIGRAPHS:
                        continue
                    cut = left_end + offset
                    break

        if cut > cuts[-1]:
            cuts.append(cut)

    cuts.append(len(lower))
    parts = [lower[cuts[i] : cuts[i + 1]] for i in range(len(cuts) - 1) if cuts[i + 1] > cuts[i]]
    if not parts:
        return [raw]
    return _preserve_case_slices(raw, parts)


def english_syllable_to_arpabet(
    syllable: str,
    *,
    is_word_final: bool = True,
    is_word_initial: bool = True,
    is_monosyllabic: bool = False,
) -> str:
    """
    Rule-based English syllable -> stressless lowercase ARPABET G2P fallback.
    Guaranteed to output only valid ARPABET phonemes with at least one vowel.
    """
    s = re.sub(r"[^a-z]", "", syllable.lower())
    if not s:
        return "ah"

    # Direct single-syllable dictionary hit when monosyllabic or clean root
    if s in _ENGLISH_SINGING_DICT and len(_ENGLISH_SINGING_DICT[s]) == 1:
        return _ENGLISH_SINGING_DICT[s][0][1]

    # Common fixed suffix syllables
    _SUFFIX_MAP: dict[str, str] = {
        "tion": "sh ah n",
        "sion": "zh ah n",
        "cious": "sh ah s",
        "tious": "sh ah s",
        "ment": "m ah n t",
        "ness": "n ah s",
        "less": "l ah s",
        "ful": "f ah l",
        "ing": "ih ng",
        "ings": "ih ng z",
        "ble": "b ah l",
        "ple": "p ah l",
        "tle": "t ah l",
        "dle": "d ah l",
        "gle": "g ah l",
        "kle": "k ah l",
        "cle": "k ah l",
        "fle": "f ah l",
        "zle": "z ah l",
        "naut": "n ao t",
        "light": "l ay t",
        "night": "n ay t",
        "sight": "s ay t",
        "right": "r ay t",
        "bright": "b r ay t",
        "flight": "f l ay t",
        "might": "m ay t",
        "lieve": "l iy v",
        "ceive": "s iy v",
        "ture": "ch er",
        "sure": "sh uh r",
        "ous": "ah s",
        "ious": "iy ah s",
        "eous": "iy ah s",
        "er": "er",
        "ers": "er z",
        "or": "ao r",
        "ar": "aa r",
        "ur": "er",
        "ir": "er",
    }
    if is_word_final and s in _SUFFIX_MAP:
        return _SUFFIX_MAP[s]

    # Detect silent magic-e pattern (V + single consonant + final 'e', e.g., cape, shine, note, tune)
    magic_e_vowel_idx = -1
    if len(s) >= 3 and s.endswith("e") and s[-2] not in "aeiouy" and s[-3] in "aeiou":
        # Avoid 'le' syllabic endings
        if not (s.endswith("le") and len(s) >= 3 and s[-3] not in "aeiou"):
            magic_e_vowel_idx = len(s) - 3

    phones: list[str] = []
    i = 0
    n = len(s)

    while i < n:
        rem = s[i : i + 4]

        # Skip final silent magic-e
        if magic_e_vowel_idx >= 0 and i == n - 1 and s[i] == "e":
            i += 1
            continue

        # Multi-letter grapheme patterns (longest match first)
        if rem.startswith("eigh"):
            phones.append("ey")
            i += 4
            continue
        if rem.startswith("augh"):
            phones.append("ao")
            i += 4
            continue
        if rem.startswith("ough"):
            phones.append("ow")
            i += 4
            continue
        if rem.startswith("igh"):
            phones.append("ay")
            i += 3
            continue
        if rem.startswith("dge"):
            phones.append("jh")
            i += 3
            continue
        if rem.startswith("tch"):
            phones.append("ch")
            i += 3
            continue
        if rem.startswith("sch"):
            phones.extend(["s", "k"])
            i += 3
            continue
        if rem.startswith(("air", "are")) and (i + 3 == n or s[i + 3] not in "aeiou"):
            phones.extend(["eh", "r"])
            i += 3
            continue
        if rem.startswith(("ear", "eer", "ier")) and (i + 3 == n or s[i + 3] not in "aeiou"):
            phones.extend(["ih", "r"])
            i += 3
            continue
        if rem.startswith(("ore", "oar", "oor", "our")) and (i + 3 == n or s[i + 3] not in "aeiou"):
            phones.extend(["ao", "r"])
            i += 3
            continue
        if rem.startswith("ire") and (i + 3 == n or s[i + 3] not in "aeiou"):
            phones.extend(["ay", "r"])
            i += 3
            continue
        if rem.startswith("ure") and (i + 3 == n or s[i + 3] not in "aeiou"):
            phones.extend(["uh", "r"])
            i += 3
            continue
        if rem.startswith("eau"):
            phones.append("ow")
            i += 3
            continue

        # 2-letter consonant digraphs
        if rem.startswith("qu"):
            phones.extend(["k", "w"])
            i += 2
            continue
        if rem.startswith("ch"):
            phones.append("ch")
            i += 2
            continue
        if rem.startswith("sh"):
            phones.append("sh")
            i += 2
            continue
        if rem.startswith("th"):
            if s in ("the", "this", "that", "they", "them", "their", "there", "then", "though", "with"):
                phones.append("dh")
            else:
                phones.append("th")
            i += 2
            continue
        if rem.startswith("ph"):
            phones.append("f")
            i += 2
            continue
        if rem.startswith("wh"):
            phones.append("w")
            i += 2
            continue
        if rem.startswith("ck"):
            phones.append("k")
            i += 2
            continue
        if rem.startswith("ng"):
            phones.append("ng")
            i += 2
            continue
        if rem.startswith("nk"):
            phones.extend(["ng", "k"])
            i += 2
            continue
        if rem.startswith("kn") and i == 0:
            phones.append("n")
            i += 2
            continue
        if rem.startswith("wr") and i == 0:
            phones.append("r")
            i += 2
            continue
        if rem.startswith("gh"):
            if i == 0:
                phones.append("g")
            i += 2
            continue
        if rem.startswith("mb") and i + 2 == n:
            phones.append("m")
            i += 2
            continue

        # R-controlled vowels
        if rem.startswith("ar") and (i + 2 == n or s[i + 2] not in "aeiou"):
            phones.extend(["aa", "r"])
            i += 2
            continue
        if rem.startswith(("er", "ir", "ur")) and (i + 2 == n or s[i + 2] not in "aeiou"):
            phones.append("er")
            i += 2
            continue
        if rem.startswith("or") and (i + 2 == n or s[i + 2] not in "aeiou"):
            phones.extend(["ao", "r"])
            i += 2
            continue

        # 2-letter vowel digraphs
        if rem.startswith(("ee", "ea", "ie")):
            phones.append("iy")
            i += 2
            continue
        if rem.startswith(("oo", "ue", "ui", "eu", "ew")):
            phones.append("uw")
            i += 2
            continue
        if rem.startswith(("ai", "ay", "ei", "ey")):
            phones.append("ey")
            i += 2
            continue
        if rem.startswith(("oi", "oy")):
            phones.append("oy")
            i += 2
            continue
        if rem.startswith(("au", "aw")):
            phones.append("ao")
            i += 2
            continue
        if rem.startswith(("oa", "oe")):
            phones.append("ow")
            i += 2
            continue
        if rem.startswith("ow"):
            phones.append("ow" if i + 2 == n else "aw")
            i += 2
            continue
        if rem.startswith("ou"):
            phones.append("aw")
            i += 2
            continue

        ch = s[i]
        is_open = (i == n - 1) or (i == magic_e_vowel_idx)

        # Single vowels
        if ch == "a":
            if i == magic_e_vowel_idx:
                phones.append("ey")
            elif is_open:
                phones.append("ah" if (len(s) == 1 or not is_word_initial) else "ey")
            else:
                phones.append("ae")
            i += 1
            continue
        if ch == "e":
            if i == magic_e_vowel_idx:
                phones.append("iy")
            elif is_open:
                phones.append("iy" if (is_monosyllabic or len(s) <= 2) else "ah")
            else:
                phones.append("eh")
            i += 1
            continue
        if ch == "i":
            if i == magic_e_vowel_idx:
                phones.append("ay")
            elif is_open:
                phones.append("ay" if (is_monosyllabic or len(s) == 1) else "iy")
            else:
                phones.append("ih")
            i += 1
            continue
        if ch == "o":
            if i == magic_e_vowel_idx or is_open:
                phones.append("ow")
            else:
                phones.append("aa")
            i += 1
            continue
        if ch == "u":
            if i == magic_e_vowel_idx or is_open:
                phones.append("uw")
            else:
                phones.append("ah")
            i += 1
            continue
        if ch == "y":
            if i == 0 and n > 1 and s[1] in "aeiou":
                phones.append("y")
            elif i == n - 1:
                phones.append("ay" if is_monosyllabic else "iy")
            else:
                phones.append("ih")
            i += 1
            continue

        # Single consonants (context-sensitive for c, g, x)
        if ch == "c":
            if i + 1 < n and s[i + 1] in "eiy":
                phones.append("s")
            else:
                phones.append("k")
        elif ch == "g":
            if i + 1 < n and s[i + 1] in "eiy" and s not in ("get", "give", "girl", "gift", "gear"):
                phones.append("jh")
            else:
                phones.append("g")
        elif ch == "x":
            if i == 0 and is_word_initial:
                phones.append("z")
            else:
                phones.extend(["k", "s"])
        elif ch == "h":
            phones.append("hh")
        elif ch == "j":
            phones.append("jh")
        elif ch == "q":
            phones.append("k")
        elif ch in ARPABET_CONSONANTS:
            phones.append(ch)
        i += 1

    # Collapse adjacent duplicate consonant phonemes (e.g. 'll' -> 'l', 'tt' -> 't')
    deduped: list[str] = []
    for ph in phones:
        if deduped and deduped[-1] == ph and ph in ARPABET_CONSONANTS:
            continue
        if ph in VALID_ARPABET_PHONEMES:
            deduped.append(ph)

    # Guarantee at least one valid vowel phoneme so every singable syllable can be voiced
    if not any(ph in ARPABET_VOWELS for ph in deduped):
        deduped.append("ah")

    return " ".join(deduped)


def english_word_to_syllables_and_phonemes(word: str) -> list[tuple[str, str]]:
    """
    Convert an English word (possibly manually hyphenated like 'be-lieve')
    into a list of (syllable_display, arpabet_phonemes).
    """
    raw = word.strip()
    if not raw:
        return []

    if "-" in raw:
        manual_parts = [p for p in raw.split("-") if p]
        joined_lower = "".join(manual_parts).lower()
        if joined_lower in _ENGLISH_SINGING_DICT:
            dict_entry = _ENGLISH_SINGING_DICT[joined_lower]
            if len(dict_entry) == len(manual_parts):
                return [(manual_parts[i], dict_entry[i][1]) for i in range(len(manual_parts))]
        n_parts = len(manual_parts)
        return [
            (
                part,
                english_syllable_to_arpabet(
                    part,
                    is_word_initial=(idx == 0),
                    is_word_final=(idx == n_parts - 1),
                    is_monosyllabic=(n_parts == 1),
                ),
            )
            for idx, part in enumerate(manual_parts)
        ]

    lower = raw.lower()
    if lower in _ENGLISH_SINGING_DICT:
        entry = _ENGLISH_SINGING_DICT[lower]
        displays = _preserve_case_slices(raw, [s for s, _ in entry])
        return [(displays[i], entry[i][1]) for i in range(len(entry))]

    # Check clean compound of two dictionary words (bounded word length to prevent O(N^2) slicing)
    if "'" not in lower and 6 <= len(lower) <= 32:
        for split_i in range(3, len(lower) - 2):
            left = lower[:split_i]
            right = lower[split_i:]
            if left in _ENGLISH_SINGING_DICT and right in _ENGLISH_SINGING_DICT:
                entry = _ENGLISH_SINGING_DICT[left] + _ENGLISH_SINGING_DICT[right]
                displays = _preserve_case_slices(raw, [s for s, _ in entry])
                return [(displays[i], entry[i][1]) for i in range(len(entry))]

    syllables = split_english_syllables(raw)
    n_syl = len(syllables)
    return [
        (
            syl,
            english_syllable_to_arpabet(
                syl,
                is_word_initial=(idx == 0),
                is_word_final=(idx == n_syl - 1),
                is_monosyllabic=(n_syl == 1),
            ),
        )
        for idx, syl in enumerate(syllables)
    ]


def english_text_to_arpabet(text: str) -> str:
    """Resolve a short English lyric (single syllable or word) into space-separated ARPABET."""
    cleaned = text.strip()
    if not cleaned:
        return "ah"
    if cleaned in ("-", "ー"):
        return "-"
    pairs = english_word_to_syllables_and_phonemes(cleaned)
    if not pairs:
        return "ah"
    return " ".join(ph for _, ph in pairs)


def _split_en_line_segments(line: str) -> list[tuple[str, str, Optional[str], int, int]]:
    """
    Parse an English lyric line into ordered segments:
    (kind, surface, explicit_ruby, start_col, end_col)
    kind in {"slur", "skip", "breath", "ruby", "word", "other"}
    Preserves intra-word hyphens (e.g., 'be-lieve') for manual syllable splitting,
    while treating standalone '-', '--', trailing/leading '-', and 'ー' as slur symbols.
    """
    segments: list[tuple[str, str, Optional[str], int, int]] = []
    pos = 0
    n = len(line)

    while pos < n:
        ch = line[pos]
        if ch in (" ", "\t", "\u3000"):
            pos += 1
            continue
        if ch == "ー":
            segments.append(("slur", "ー", "-", pos, pos + 1))
            pos += 1
            continue
        if ch == "-":
            segments.append(("slur", "-", "-", pos, pos + 1))
            pos += 1
            continue
        if ch == "/":
            segments.append(("skip", "/", "/", pos, pos + 1))
            pos += 1
            continue
        if line[pos : pos + 4].lower() == "<br>":
            segments.append(("breath", "<br>", "br", pos, pos + 4))
            pos += 4
            continue

        if ch.isascii() and ch.isalpha():
            start = pos
            while pos < n:
                c = line[pos]
                if c.isascii() and c.isalpha():
                    pos += 1
                elif c in ("'", "’") and pos + 1 < n and line[pos + 1].isascii() and line[pos + 1].isalpha():
                    pos += 1
                elif c == "-" and pos + 1 < n and line[pos + 1].isascii() and line[pos + 1].isalpha():
                    # Intra-word hyphen (e.g., be-lieve)
                    pos += 1
                else:
                    break
            word = line[start:pos].replace("’", "'")
            if word:
                # Check for trailing inline ARPABET ruby once at word end (strictly O(N))
                if pos < n and line[pos] in ("(", "（", "["):
                    bracket_match = _EN_RUBY_BRACKET_RE.match(line, pos)
                    if bracket_match:
                        ruby_raw = bracket_match.group(1).strip()
                        surf_clean = word.rstrip("-")
                        if surf_clean and ruby_raw:
                            segments.append(("ruby", surf_clean, ruby_raw, start, bracket_match.end()))
                            pos = bracket_match.end()
                            continue
                segments.append(("word", word, None, start, pos))
            continue

        if _is_cjk_char(ch):
            segments.append(("other", ch, None, pos, pos + 1))
            pos += 1
            continue

        # Ignore English/Chinese punctuation and digits
        pos += 1

    return segments


def analyze_english_lyrics(
    raw_text: str,
    rules: VocalRulesConfig,
    reading_overrides: Optional[dict[str, str]] = None,
) -> LyricAnalysisResult:
    """Analyze English lyrics into word tokens and singable syllable morae with ARPABET phonemes."""
    overrides = reading_overrides or {}
    tokens: list[LyricToken] = []
    morae: list[MoraUnit] = []
    token_counter = 0
    mora_counter = 0

    lines = raw_text.splitlines()
    line_offset = 0

    for line_idx, line in enumerate(lines):
        if line_idx > 0:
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

        segments = _split_en_line_segments(line)
        for seg_kind, seg_surface, explicit_ruby, seg_start, seg_end in segments:
            abs_start = line_offset + seg_start
            abs_end = line_offset + seg_end

            if seg_kind in ("slur", "skip", "breath"):
                t_id = f"t_{token_counter}"
                token_counter += 1
                m_id = f"m_{mora_counter}"
                mora_counter += 1
                kana_val = "-" if seg_kind == "slur" else ("/" if seg_kind == "skip" else "br")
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
                        kind=seg_kind,  # type: ignore[arg-type]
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
                override_raw = overrides.get(t_id)
                active_spec = override_raw if override_raw else explicit_ruby

                # Support multi-syllable ruby split by '-' or '|' (e.g., re-cord(r ih - k ao r d))
                raw_syl_phonemes = [
                    _normalize_arpabet_string(chunk)
                    for chunk in re.split(r"[\-|]", active_spec)
                    if chunk.strip()
                ]
                raw_syl_phonemes = [p for p in raw_syl_phonemes if p] or ["ah"]

                surf_parts = [p for p in seg_surface.split("-") if p]
                if len(surf_parts) != len(raw_syl_phonemes):
                    if len(raw_syl_phonemes) == 1:
                        surf_parts = [seg_surface.replace("-", "")]
                    else:
                        split_guess = split_english_syllables(seg_surface.replace("-", ""))
                        if len(split_guess) == len(raw_syl_phonemes):
                            surf_parts = split_guess
                        else:
                            surf_parts = [seg_surface] + [seg_surface] * (len(raw_syl_phonemes) - 1)

                joined_reading = " - ".join(raw_syl_phonemes)
                base_key = seg_surface.replace("-", "").lower()
                heteronyms = _ENGLISH_HETERONYMS.get(base_key, [])
                candidates = _dedupe_keep_order([joined_reading] + heteronyms)

                m_ids: list[str] = []
                for idx_s, ph_str in enumerate(raw_syl_phonemes):
                    m_id = f"m_{mora_counter}"
                    mora_counter += 1
                    m_ids.append(m_id)
                    morae.append(
                        MoraUnit(
                            id=m_id,
                            token_id=t_id,
                            kana=ph_str,
                            display=surf_parts[idx_s],
                            kind="normal",
                            surface=seg_surface,
                            reading_candidates=candidates if len(candidates) > 1 else [],
                            line_index=line_idx,
                            char_start=abs_start,
                            char_end=abs_end,
                        )
                    )
                tokens.append(
                    LyricToken(
                        id=t_id,
                        surface=seg_surface,
                        reading=joined_reading,
                        candidates=candidates,
                        pos="RUBY",
                        char_start=abs_start,
                        char_end=abs_end,
                        line_index=line_idx,
                        mora_ids=m_ids,
                    )
                )
                continue

            if seg_kind == "word":
                t_id = f"t_{token_counter}"
                token_counter += 1
                pairs = english_word_to_syllables_and_phonemes(seg_surface)
                if not pairs:
                    pairs = [(seg_surface, "ah")]

                base_key = seg_surface.replace("-", "").lower()
                default_reading = " - ".join(ph for _, ph in pairs)
                heteronyms = _ENGLISH_HETERONYMS.get(base_key, [])
                candidates = _dedupe_keep_order([default_reading] + heteronyms)

                override_raw = overrides.get(t_id)
                if override_raw:
                    ov_parts = [
                        _normalize_arpabet_string(c)
                        for c in re.split(r"[\-|]", override_raw)
                        if c.strip()
                    ]
                    ov_parts = [p for p in ov_parts if p]
                    if ov_parts:
                        if len(ov_parts) == len(pairs):
                            pairs = [(pairs[i][0], ov_parts[i]) for i in range(len(pairs))]
                        elif len(ov_parts) == 1:
                            pairs = [(seg_surface.replace("-", ""), ov_parts[0])]
                        else:
                            pairs = [
                                (pairs[i][0] if i < len(pairs) else seg_surface, ov_parts[i])
                                for i in range(len(ov_parts))
                            ]
                        chosen_reading = " - ".join(ph for _, ph in pairs)
                        if chosen_reading not in candidates:
                            candidates = _dedupe_keep_order([chosen_reading] + candidates)
                    else:
                        chosen_reading = default_reading
                else:
                    chosen_reading = default_reading

                m_ids = []
                for syl_disp, syl_ph in pairs:
                    m_id = f"m_{mora_counter}"
                    mora_counter += 1
                    m_ids.append(m_id)
                    morae.append(
                        MoraUnit(
                            id=m_id,
                            token_id=t_id,
                            kana=syl_ph,
                            display=syl_disp,
                            kind="normal",
                            surface=seg_surface,
                            reading_candidates=candidates if len(candidates) > 1 else [],
                            line_index=line_idx,
                            char_start=abs_start,
                            char_end=abs_end,
                        )
                    )
                tokens.append(
                    LyricToken(
                        id=t_id,
                        surface=seg_surface,
                        reading=chosen_reading,
                        candidates=candidates,
                        pos="WORD",
                        char_start=abs_start,
                        char_end=abs_end,
                        line_index=line_idx,
                        mora_ids=m_ids,
                    )
                )
                continue

            if seg_kind == "other":
                # Graceful fallback for stray non-Latin characters in English mode
                t_id = f"t_{token_counter}"
                token_counter += 1
                m_id = f"m_{mora_counter}"
                mora_counter += 1
                tokens.append(
                    LyricToken(
                        id=t_id,
                        surface=seg_surface,
                        reading="ah",
                        candidates=["ah"],
                        pos="OTHER",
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
                        kana="ah",
                        display=seg_surface,
                        kind="normal",
                        surface=seg_surface,
                        line_index=line_idx,
                        char_start=abs_start,
                        char_end=abs_end,
                    )
                )

        line_offset += len(line) + 1

    singable_count = sum(1 for m in morae if m.kind != "newline")
    return LyricAnalysisResult(tokens=tokens, morae=morae, total_morae=singable_count)
