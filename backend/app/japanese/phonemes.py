"""Complete Japanese kana -> VOCALOID X-SAMPA phoneme table and vowel utilities."""

from __future__ import annotations

from typing import Optional

from app.core.models import EngineType

# Complete Hiragana -> VOCALOID4 / VOCALOID6 Japanese X-SAMPA phoneme table
KANA_TO_VOCALOID_XSAMPA: dict[str, str] = {
    # Vowels
    "あ": "a", "い": "i", "う": "M", "え": "e", "お": "o",
    "ぁ": "a", "ぃ": "i", "ぅ": "M", "ぇ": "e", "ぉ": "o",
    # K-row
    "か": "k a", "き": "k' i", "く": "k M", "け": "k e", "こ": "k o",
    "きゃ": "k' a", "きぃ": "k' i", "きゅ": "k' M", "きぇ": "k' e", "きょ": "k' o",
    "くぁ": "k w a", "くぃ": "k w i", "くぇ": "k w e", "くぉ": "k w o",
    # G-row
    "が": "g a", "ぎ": "g' i", "ぐ": "g M", "げ": "g e", "ご": "g o",
    "ぎゃ": "g' a", "ぎぃ": "g' i", "ぎゅ": "g' M", "ぎぇ": "g' e", "ぎょ": "g' o",
    "ぐぁ": "g w a", "ぐぃ": "g w i", "ぐぇ": "g w e", "ぐぉ": "g w o",
    # S-row
    "さ": "s a", "し": "S i", "す": "s M", "せ": "s e", "そ": "s o",
    "しゃ": "S a", "しぃ": "S i", "しゅ": "S M", "しぇ": "S e", "しょ": "S o",
    "すぃ": "s i",
    # Z-row
    "ざ": "dz a", "じ": "dZ i", "ず": "dz M", "ぜ": "dz e", "ぞ": "dz o",
    "じゃ": "dZ a", "じぃ": "dZ i", "じゅ": "dZ M", "じぇ": "dZ e", "じょ": "dZ o",
    "ずぃ": "dz i",
    # T-row
    "た": "t a", "ち": "tS i", "つ": "ts M", "て": "t e", "と": "t o",
    "ちゃ": "tS a", "ちぃ": "tS i", "ちゅ": "tS M", "ちぇ": "tS e", "ちょ": "tS o",
    "つぁ": "ts a", "つぃ": "ts i", "つぇ": "ts e", "つぉ": "ts o",
    "てゃ": "t' a", "てぃ": "t' i", "てゅ": "t' M", "てぇ": "t' e", "てょ": "t' o",
    "とぅ": "t M",
    # D-row
    "だ": "d a", "ぢ": "dZ i", "づ": "dz M", "で": "d e", "ど": "d o",
    "ぢゃ": "dZ a", "ぢゅ": "dZ M", "ぢょ": "dZ o",
    "でゃ": "d' a", "でぃ": "d' i", "でゅ": "d' M", "でぇ": "d' e", "でょ": "d' o",
    "どぅ": "d M",
    # N-row
    "な": "n a", "に": "J i", "ぬ": "n M", "ね": "n e", "の": "n o",
    "にゃ": "J a", "にぃ": "J i", "にゅ": "J M", "にぇ": "J e", "にょ": "J o",
    # H-row
    "は": "h a", "ひ": "C i", "ふ": "p\\ M", "へ": "h e", "ほ": "h o",
    "ひゃ": "C a", "ひぃ": "C i", "ひゅ": "C M", "ひぇ": "C e", "ひょ": "C o",
    "ふぁ": "p\\ a", "ふぃ": "p\\ i", "ふぇ": "p\\ e", "ふぉ": "p\\ o",
    "ふゃ": "p\\' a", "ふゅ": "p\\' M", "ふょ": "p\\' o",
    # B-row
    "ば": "b a", "び": "b' i", "ぶ": "b M", "べ": "b e", "ぼ": "b o",
    "びゃ": "b' a", "びぃ": "b' i", "びゅ": "b' M", "びぇ": "b' e", "びょ": "b' o",
    # P-row
    "ぱ": "p a", "ぴ": "p' i", "ぷ": "p M", "ぺ": "p e", "ぽ": "p o",
    "ぴゃ": "p' a", "ぴぃ": "p' i", "ぴゅ": "p' M", "ぴぇ": "p' e", "ぴょ": "p' o",
    # M-row
    "ま": "m a", "み": "m' i", "む": "m M", "め": "m e", "も": "m o",
    "みゃ": "m' a", "みぃ": "m' i", "みゅ": "m' M", "みぇ": "m' e", "みょ": "m' o",
    # Y-row
    "や": "j a", "ゆ": "j M", "いぇ": "j e", "よ": "j o",
    "ゃ": "j a", "ゅ": "j M", "ょ": "j o",
    # R-row
    "ら": "4 a", "り": "4' i", "る": "4 M", "れ": "4 e", "ろ": "4 o",
    "りゃ": "4' a", "りぃ": "4' i", "りゅ": "4' M", "りぇ": "4' e", "りょ": "4' o",
    # W-row
    "わ": "w a", "ゐ": "i", "うぃ": "w i", "うぇ": "w e", "ゑ": "e", "を": "o", "うぉ": "w o",
    # V-row (modern Japanese loanwords)
    "ゔ": "b M", "ゔぁ": "b a", "ゔぃ": "b' i", "ゔぇ": "b e", "ゔぉ": "b o", "ゔゅ": "b' M",
    # Moraic nasal & special symbols
    "ん": "N\\",
    "っ": "cl",
    "-": "-",
    "ー": "-",
    "br": "Br1",
}

# Hiragana -> Hepburn Romaji mapping
KANA_TO_ROMAJI: dict[str, str] = {
    "あ": "a", "い": "i", "う": "u", "え": "e", "お": "o",
    "ぁ": "a", "ぃ": "i", "ぅ": "u", "ぇ": "e", "ぉ": "o",
    "か": "ka", "き": "ki", "く": "ku", "け": "ke", "こ": "ko",
    "きゃ": "kya", "きぃ": "kyi", "きゅ": "kyu", "きぇ": "kye", "きょ": "kyo",
    "くぁ": "kwa", "くぃ": "kwi", "くぇ": "kwe", "くぉ": "kwo",
    "が": "ga", "ぎ": "gi", "ぐ": "gu", "げ": "ge", "ご": "go",
    "ぎゃ": "gya", "ぎぃ": "gyi", "ぎゅ": "gyu", "ぎぇ": "gye", "ぎょ": "gyo",
    "ぐぁ": "gwa", "ぐぃ": "gwi", "ぐぇ": "gwe", "ぐぉ": "gwo",
    "さ": "sa", "し": "shi", "す": "su", "せ": "se", "そ": "so",
    "しゃ": "sha", "しぃ": "syi", "しゅ": "shu", "しぇ": "she", "しょ": "sho",
    "すぃ": "swi",
    "ざ": "za", "じ": "ji", "ず": "zu", "ぜ": "ze", "ぞ": "zo",
    "じゃ": "ja", "じぃ": "jyi", "じゅ": "ju", "じぇ": "je", "じょ": "jo",
    "ずぃ": "zwi",
    "た": "ta", "ち": "chi", "つ": "tsu", "て": "te", "と": "to",
    "ちゃ": "cha", "ちぃ": "tyi", "ちゅ": "chu", "ちぇ": "che", "ちょ": "cho",
    "つぁ": "tsa", "つぃ": "tsi", "つぇ": "tse", "つぉ": "tso",
    "てゃ": "tya", "てぃ": "ti", "てゅ": "tyu", "てぇ": "tye", "てょ": "tyo",
    "とぅ": "tu",
    "だ": "da", "ぢ": "ji", "づ": "zu", "で": "de", "ど": "do",
    "ぢゃ": "ja", "ぢゅ": "ju", "ぢょ": "jo",
    "でゃ": "dya", "でぃ": "di", "でゅ": "dyu", "でぇ": "dye", "でょ": "dyo",
    "どぅ": "du",
    "な": "na", "に": "ni", "ぬ": "nu", "ね": "ne", "の": "no",
    "にゃ": "nya", "にぃ": "nyi", "にゅ": "nyu", "にぇ": "nye", "にょ": "nyo",
    "は": "ha", "ひ": "hi", "ふ": "fu", "へ": "he", "ほ": "ho",
    "ひゃ": "hya", "ひぃ": "hyi", "ひゅ": "hyu", "ひぇ": "hye", "ひょ": "hyo",
    "ふぁ": "fa", "ふぃ": "fi", "ふぇ": "fe", "ふぉ": "fo",
    "ふゃ": "fya", "ふゅ": "fyu", "ふょ": "fyo",
    "ば": "ba", "び": "bi", "ぶ": "bu", "べ": "be", "ぼ": "bo",
    "びゃ": "bya", "びぃ": "byi", "びゅ": "byu", "びぇ": "bye", "びょ": "byo",
    "ぱ": "pa", "ぴ": "pi", "ぷ": "pu", "ぺ": "pe", "ぽ": "po",
    "ぴゃ": "pya", "ぴぃ": "pyi", "ぴゅ": "pyu", "ぴぇ": "pye", "ぴょ": "pyo",
    "ま": "ma", "み": "mi", "む": "mu", "め": "me", "も": "mo",
    "みゃ": "mya", "みぃ": "myi", "みゅ": "myu", "みぇ": "mye", "みょ": "myo",
    "や": "ya", "ゆ": "yu", "いぇ": "ye", "よ": "yo",
    "ら": "ra", "り": "ri", "る": "ru", "れ": "re", "ろ": "ro",
    "りゃ": "rya", "りぃ": "ryi", "りゅ": "ryu", "りぇ": "rye", "りょ": "ryo",
    "わ": "wa", "ゐ": "wi", "うぃ": "wi", "うぇ": "we", "ゑ": "we", "を": "wo", "うぉ": "wo",
    "ゔ": "vu", "ゔぁ": "va", "ゔぃ": "vi", "ゔぇ": "ve", "ゔぉ": "vo", "ゔゅ": "vyu",
    "ん": "n",
    "っ": "cl",
    "-": "-",
    "ー": "-",
    "br": "br",
}

# Vowel row classification for long-vowel expansion (ー -> preceding vowel)
_VOWEL_A = set("あかさたなはまやらわがざだばぱぁゃ")
_VOWEL_I = set("いきしちにひみりぎじぢびぴぃゐ")
_VOWEL_U = set("うくすつぬふむゆるぐずづぶぷぅゅゔ")
_VOWEL_E = set("えけせてねへめれげぜでべぺぇゑ")
_VOWEL_O = set("おこそとのほもよろをごぞどぼぽぉょ")


def katakana_to_hiragana(text: str) -> str:
    """Convert full-width katakana to hiragana while preserving ー and non-katakana."""
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if 0x30A1 <= code <= 0x30F6:
            out.append(chr(code - 0x60))
        else:
            out.append(ch)
    return "".join(out)


def hiragana_to_katakana(text: str) -> str:
    """Convert hiragana to full-width katakana."""
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if 0x3041 <= code <= 0x3096:
            out.append(chr(code + 0x60))
        else:
            out.append(ch)
    return "".join(out)


def trailing_vowel_hiragana(prev_kana: str) -> str:
    """Return the sustaining vowel hiragana for a preceding mora (used to expand ー)."""
    if not prev_kana:
        return "あ"
    hira = katakana_to_hiragana(prev_kana)
    last_char = hira[-1]
    if last_char == "ん":
        return "ん"
    if last_char in _VOWEL_A:
        return "あ"
    if last_char in _VOWEL_I:
        return "い"
    if last_char in _VOWEL_U:
        return "う"
    if last_char in _VOWEL_E:
        return "え"
    if last_char in _VOWEL_O:
        return "お"
    return "あ"


def kana_to_romaji(kana: str) -> str:
    hira = katakana_to_hiragana(kana)
    return KANA_TO_ROMAJI.get(hira, kana)


def resolve_vocaloid_phoneme(lyric: str, prev_lyric: Optional[str] = None) -> str:
    """Resolve a Japanese lyric token to VOCALOID X-SAMPA phoneme string."""
    if not lyric:
        return "a"
    hira = katakana_to_hiragana(lyric.strip())
    if hira in ("-", "ー"):
        return "-"
    if hira in KANA_TO_VOCALOID_XSAMPA:
        return KANA_TO_VOCALOID_XSAMPA[hira]
    # Fallback: decompose multi-kana string into space-separated phonemes
    if len(hira) > 1:
        parts: list[str] = []
        i = 0
        while i < len(hira):
            if i + 1 < len(hira) and hira[i : i + 2] in KANA_TO_VOCALOID_XSAMPA:
                parts.append(KANA_TO_VOCALOID_XSAMPA[hira[i : i + 2]])
                i += 2
            elif hira[i] in KANA_TO_VOCALOID_XSAMPA:
                parts.append(KANA_TO_VOCALOID_XSAMPA[hira[i]])
                i += 1
            else:
                i += 1
        if parts:
            return " ".join(parts)
    if prev_lyric and hira in ("-", "ー"):
        vowel = trailing_vowel_hiragana(prev_lyric)
        return KANA_TO_VOCALOID_XSAMPA.get(vowel, "a")
    return "a"


def slur_symbol_for_engine(engine: EngineType) -> str:
    """Return the canonical slur lyric symbol for a given singing synthesis engine."""
    if engine in (EngineType.CEVIO, EngineType.VOISONA):
        return "ー"
    return "-"


def resolve_engine_phoneme(
    engine: EngineType,
    lyric: str,
    prev_lyric: Optional[str] = None,
    auto_fill: bool = True,
) -> Optional[str]:
    """Return engine-appropriate explicit phoneme override, or None to let AI engine infer."""
    if not auto_fill:
        return None
    if engine in (EngineType.V4, EngineType.V6):
        return resolve_vocaloid_phoneme(lyric, prev_lyric=prev_lyric)
    # CeVIO AI, VoiSona, SynthV, OpenUtau infer natural Japanese phonemes directly from lyric;
    # returning None clears stale phonetic overrides during in-place patching.
    if engine == EngineType.SYNTHV and lyric == "っ":
        return "cl"
    return None
