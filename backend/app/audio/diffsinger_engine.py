"""Universal OpenUtau DiffSinger ONNX singing synthesizer with trilingual G2P and bounded caches."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import math
import os
import re
import threading
import wave
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional

import yaml

from app.audio.diffsinger_catalog import (
    DEFAULT_VOCODER_ID,
    normalize_lang_code,
    validate_bank_id,
    voicebank_manager,
)
from app.core.models import NoteItem, TempoPoint
from app.core.runtime_paths import _is_reparse_or_symlink
from app.japanese.phonemes import KANA_TO_ROMAJI, katakana_to_hiragana

logger = logging.getLogger("utatan.diffsinger_engine")

_MAX_RENDER_SECONDS = 75.0
_MAX_NOTES = 600
_MAX_TICK = 10**9
_LEAD_IN_FRAMES = 10
_TAIL_OUT_FRAMES = 14
_MAX_SESSION_BANKS = 2
_MAX_SESSION_VOCODERS = 2
_MAX_WAV_CACHE_ENTRIES = 96
_MAX_WAV_CACHE_BYTES = 24 * 1024 * 1024  # 24 MiB
_MAX_TEXT_FILE_BYTES = 2 * 1024 * 1024  # 2 MiB bounded text read
_MAX_YAML_FILE_BYTES = 4 * 1024 * 1024  # 4 MiB bounded YAML read
_MAX_NPY_EMBED_BYTES = 256 * 1024  # 256 KiB ceiling for .npy speaker embeddings
_MAX_EMB_BYTES = 64 * 1024  # 64 KiB ceiling for .emb speaker embeddings
_MAX_NOTE_TEXT_CHARS = 128
_EXCLUDED_ORT_PROVIDERS = {"AzureExecutionProvider"}
_PREFERRED_ORT_ORDER = (
    "DmlExecutionProvider",
    "CUDAExecutionProvider",
    "ROCMExecutionProvider",
    "CoreMLExecutionProvider",
    "CPUExecutionProvider",
)


class _YamlAliasError(ValueError):
    """Raised when a YAML document contains forbidden aliases."""


class _NoAliasSafeLoader(yaml.SafeLoader):
    def compose_alias(self, anchor: Any) -> Any:
        raise _YamlAliasError("YAML aliases are forbidden")

    def compose_node(self, parent: Any, index: Any) -> Any:  # type: ignore[override]
        if self.check_event(yaml.AliasEvent):
            event = self.get_event()
            return self.compose_alias(event.anchor)
        return super().compose_node(parent, index)


def _safe_int(val: Any, default: int, lo: int, hi: int) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        num = int(val)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(lo, min(hi, num))


def _safe_float(val: Any, default: float, lo: float, hi: float) -> float:
    if isinstance(val, bool) or val is None:
        return default
    try:
        num = float(val)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(num):
        return default
    return max(lo, min(hi, num))

# Mandarin pinyin initials ordered longest-first
_ZH_INITIALS = (
    "zh", "ch", "sh",
    "b", "p", "m", "f", "d", "t", "n", "l",
    "g", "k", "h", "j", "q", "x", "r", "z", "c", "s", "y", "w",
)
_ZH_APICAL_I_INITIALS = {"zh", "ch", "sh", "r", "z", "c", "s"}
_ZH_VOWEL_FINALS = {
    "a", "o", "e", "i", "u", "v", "ai", "ei", "ao", "ou", "an", "en", "ang", "eng", "ong",
    "ia", "ie", "iao", "iu", "iou", "ian", "in", "iang", "ing", "iong",
    "ua", "uo", "uai", "ui", "uei", "uan", "un", "uen", "uang",
    "ve", "ue", "van", "vn", "er", "ir", "i0", "E",
}

# Japanese Hepburn romaji consonants ordered longest-first
_JA_CONSONANTS = (
    "ky", "gy", "sh", "ch", "ts", "ty", "dy", "ny", "hy", "by", "py", "my", "ry", "fy", "vy",
    "kw", "gw", "sw", "zw",
    "k", "g", "s", "z", "j", "t", "d", "n", "h", "f", "b", "p", "m", "y", "r", "w", "v",
)
_JA_VOWELS = {"a", "i", "u", "e", "o", "N", "n"}

# Common English singing vocabulary -> lowercase ARPABET phonemes (stress-free)
_EN_COMMON_LEXICON: dict[str, list[str]] = {
    "a": ["ah"], "an": ["ae", "n"], "and": ["ae", "n", "d"], "are": ["aa", "r"],
    "all": ["ao", "l"], "away": ["ah", "w", "ey"], "always": ["ao", "l", "w", "ey", "z"],
    "be": ["b", "iy"], "believe": ["b", "ih", "l", "iy", "v"], "blue": ["b", "l", "uw"],
    "bright": ["b", "r", "ay", "t"], "by": ["b", "ay"],
    "can": ["k", "ae", "n"], "close": ["k", "l", "ow", "z"], "come": ["k", "ah", "m"],
    "cry": ["k", "r", "ay"], "day": ["d", "ey"], "days": ["d", "ey", "z"],
    "deep": ["d", "iy", "p"], "do": ["d", "uw"], "don't": ["d", "ow", "n", "t"],
    "down": ["d", "aw", "n"], "dream": ["d", "r", "iy", "m"], "dreams": ["d", "r", "iy", "m", "z"],
    "end": ["eh", "n", "d"], "ever": ["eh", "v", "er"], "every": ["eh", "v", "r", "iy"],
    "eyes": ["ay", "z"], "fade": ["f", "ey", "d"], "fall": ["f", "ao", "l"],
    "far": ["f", "aa", "r"], "feel": ["f", "iy", "l"], "find": ["f", "ay", "n", "d"],
    "fire": ["f", "ay", "er"], "fly": ["f", "l", "ay"], "for": ["f", "ao", "r"],
    "forever": ["f", "ao", "r", "eh", "v", "er"], "free": ["f", "r", "iy"], "from": ["f", "r", "ah", "m"],
    "go": ["g", "ow"], "good": ["g", "uh", "d"], "goodbye": ["g", "uh", "d", "b", "ay"],
    "hand": ["hh", "ae", "n", "d"], "have": ["hh", "ae", "v"], "he": ["hh", "iy"],
    "hear": ["hh", "ih", "r"], "heart": ["hh", "aa", "r", "t"], "hello": ["hh", "eh", "l", "ow"],
    "here": ["hh", "ih", "r"], "high": ["hh", "ay"], "hold": ["hh", "ow", "l", "d"],
    "home": ["hh", "ow", "m"], "hope": ["hh", "ow", "p"],
    "i": ["ay"], "i'm": ["ay", "m"], "if": ["ih", "f"], "in": ["ih", "n"],
    "into": ["ih", "n", "t", "uw"], "is": ["ih", "z"], "it": ["ih", "t"], "it's": ["ih", "t", "s"],
    "just": ["jh", "ah", "s", "t"], "keep": ["k", "iy", "p"], "know": ["n", "ow"],
    "la": ["l", "aa"], "let": ["l", "eh", "t"], "life": ["l", "ay", "f"],
    "light": ["l", "ay", "t"], "like": ["l", "ay", "k"], "live": ["l", "ih", "v"],
    "lonely": ["l", "ow", "n", "l", "iy"], "long": ["l", "ao", "ng"], "look": ["l", "uh", "k"],
    "lost": ["l", "ao", "s", "t"], "love": ["l", "ah", "v"],
    "make": ["m", "ey", "k"], "me": ["m", "iy"], "melody": ["m", "eh", "l", "ah", "d", "iy"],
    "memory": ["m", "eh", "m", "er", "iy"], "mind": ["m", "ay", "n", "d"], "moon": ["m", "uw", "n"],
    "more": ["m", "ao", "r"], "morning": ["m", "ao", "r", "n", "ih", "ng"], "my": ["m", "ay"],
    "name": ["n", "ey", "m"], "never": ["n", "eh", "v", "er"], "new": ["n", "uw"],
    "night": ["n", "ay", "t"], "no": ["n", "ow"], "not": ["n", "aa", "t"], "now": ["n", "aw"],
    "of": ["ah", "v"], "oh": ["ow"], "on": ["aa", "n"], "one": ["w", "ah", "n"],
    "only": ["ow", "n", "l", "iy"], "open": ["ow", "p", "ah", "n"], "or": ["ao", "r"],
    "our": ["aw", "er"], "out": ["aw", "t"], "over": ["ow", "v", "er"],
    "rain": ["r", "ey", "n"], "reach": ["r", "iy", "ch"], "run": ["r", "ah", "n"],
    "say": ["s", "ey"], "sea": ["s", "iy"], "see": ["s", "iy"], "shadow": ["sh", "ae", "d", "ow"],
    "she": ["sh", "iy"], "shine": ["sh", "ay", "n"], "sing": ["s", "ih", "ng"],
    "sky": ["s", "k", "ay"], "sleep": ["s", "l", "iy", "p"], "smile": ["s", "m", "ay", "l"],
    "so": ["s", "ow"], "song": ["s", "ao", "ng"], "soul": ["s", "ow", "l"], "sound": ["s", "aw", "n", "d"],
    "star": ["s", "t", "aa", "r"], "starlight": ["s", "t", "aa", "r", "l", "ay", "t"],
    "stars": ["s", "t", "aa", "r", "z"], "stay": ["s", "t", "ey"], "still": ["s", "t", "ih", "l"],
    "sun": ["s", "ah", "n"], "sweet": ["s", "w", "iy", "t"],
    "take": ["t", "ey", "k"], "tears": ["t", "ih", "r", "z"], "tell": ["t", "eh", "l"],
    "that": ["dh", "ae", "t"], "the": ["dh", "ah"], "there": ["dh", "eh", "r"],
    "they": ["dh", "ey"], "this": ["dh", "ih", "s"], "through": ["th", "r", "uw"],
    "time": ["t", "ay", "m"], "to": ["t", "uw"], "today": ["t", "ah", "d", "ey"],
    "together": ["t", "ah", "g", "eh", "dh", "er"], "tonight": ["t", "ah", "n", "ay", "t"],
    "true": ["t", "r", "uw"], "try": ["t", "r", "ay"], "turn": ["t", "er", "n"],
    "up": ["ah", "p"], "us": ["ah", "s"],
    "voice": ["v", "oy", "s"], "wait": ["w", "ey", "t"], "wake": ["w", "ey", "k"],
    "walk": ["w", "ao", "k"], "want": ["w", "aa", "n", "t"], "way": ["w", "ey"],
    "we": ["w", "iy"], "what": ["w", "ah", "t"], "when": ["w", "eh", "n"], "where": ["w", "eh", "r"],
    "white": ["w", "ay", "t"], "who": ["hh", "uw"], "why": ["w", "ay"],
    "will": ["w", "ih", "l"], "wind": ["w", "ih", "n", "d"], "wish": ["w", "ih", "sh"],
    "with": ["w", "ih", "dh"], "without": ["w", "ih", "dh", "aw", "t"], "world": ["w", "er", "l", "d"],
    "yeah": ["y", "ae"], "you": ["y", "uw"], "you're": ["y", "uh", "r"], "your": ["y", "ao", "r"],
}

_ARPABET_VOWELS = {
    "aa", "ae", "ah", "ao", "aw", "ax", "ay", "eh", "er", "ey",
    "ih", "iy", "ow", "oy", "uh", "uw",
}

_PHONEME_FALLBACK_ALIASES: dict[str, tuple[str, ...]] = {
    "aa": ("a", "ah", "ao"),
    "ae": ("a", "eh", "e"),
    "ah": ("a", "ax", "e"),
    "ao": ("o", "aa", "a"),
    "aw": ("ao", "a", "o"),
    "ay": ("ai", "a", "i"),
    "eh": ("e", "ae", "a"),
    "er": ("e", "a", "r"),
    "ey": ("ei", "e", "i"),
    "ih": ("i", "iy", "e"),
    "iy": ("i", "ih"),
    "ow": ("o", "ou", "u"),
    "oy": ("o", "i"),
    "uh": ("u", "uw", "o"),
    "uw": ("u", "uh", "M"),
    "hh": ("h",),
    "jh": ("j", "zh", "dZ"),
    "ng": ("N", "n"),
    "dh": ("d", "z"),
    "th": ("s", "t"),
    "sh": ("S", "x", "s"),
    "ch": ("tS", "q", "c"),
    "zh": ("z", "j"),
    "N": ("n", "ng"),
    "v": ("u", "yu", "y"),
    "ir": ("i", "i0", "e"),
    "i0": ("i", "ir", "e"),
    "u": ("M", "uw", "o"),
    "M": ("u", "uw"),
    "a": ("aa", "ah", "ae"),
    "e": ("eh", "ey", "a"),
    "i": ("iy", "ih", "a"),
    "o": ("ow", "ao", "a"),
}


def get_onnx_runtime_info() -> dict[str, Any]:
    """Return ONNX Runtime availability and local execution providers (excluding cloud Azure)."""
    try:
        import numpy as _np  # noqa: F401
        import onnxruntime as ort

        raw = [str(p) for p in ort.get_available_providers()]
        avail = [p for p in raw if p not in _EXCLUDED_ORT_PROVIDERS]
        order_rank = {name: idx for idx, name in enumerate(_PREFERRED_ORT_ORDER)}
        avail.sort(key=lambda name: (order_rank.get(name, len(_PREFERRED_ORT_ORDER)), name))
        selected = (
            ["DmlExecutionProvider", "CPUExecutionProvider"]
            if "DmlExecutionProvider" in avail
            else ["CPUExecutionProvider"]
        )
        return {
            "onnx_ready": True,
            "onnx_providers": avail,
            "selected_providers": selected,
        }
    except Exception:
        return {
            "onnx_ready": False,
            "onnx_providers": [],
            "selected_providers": [],
        }


def _create_ort_session(model_path: Path) -> Any:
    """Create an ONNX Runtime session preferring DirectML when available and falling back to CPU."""
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = min(4, max(1, os.cpu_count() or 2))
    opts.inter_op_num_threads = 1
    opts.log_severity_level = 3

    avail = set(ort.get_available_providers())
    if "DmlExecutionProvider" in avail:
        try:
            return ort.InferenceSession(
                str(model_path),
                sess_options=opts,
                providers=["DmlExecutionProvider", "CPUExecutionProvider"],
            )
        except Exception as exc:
            logger.info("DirectML session init fell back to CPU for %s: %s", model_path.name, exc)

    return ort.InferenceSession(
        str(model_path),
        sess_options=opts,
        providers=["CPUExecutionProvider"],
    )


def _safe_resolve_inside(base_dir: Path, rel_path: str, bank_root: Path) -> Optional[Path]:
    if not isinstance(rel_path, str) or not rel_path.strip():
        return None
    cleaned = rel_path.strip().replace("\\", "/")
    cand = (base_dir / cleaned).resolve()
    try:
        cand.relative_to(bank_root.resolve())
    except ValueError:
        logger.warning("Rejected out-of-bounds voicebank config path: %s", rel_path)
        return None
    if not os.path.lexists(cand) or _is_reparse_or_symlink(cand):
        return None
    return cand


def _read_text_bounded(path: Path, max_bytes: int = _MAX_TEXT_FILE_BYTES) -> Optional[str]:
    if not path.is_file() or _is_reparse_or_symlink(path):
        return None
    try:
        if path.stat().st_size > max_bytes:
            return None
        with path.open("rb") as fh:
            raw = fh.read(max_bytes + 1)
        if len(raw) > max_bytes:
            return None
        return raw.decode("utf-8", errors="replace")
    except OSError:
        return None


def _read_yaml(path: Path) -> dict[str, Any]:
    text = _read_text_bounded(path, max_bytes=_MAX_YAML_FILE_BYTES)
    if text is None:
        return {}
    try:
        data = yaml.load(text, Loader=_NoAliasSafeLoader)
        return data if isinstance(data, dict) else {}
    except _YamlAliasError:
        raise
    except Exception:
        return {}


def _load_phoneme_vocab(path: Optional[Path]) -> dict[str, int]:
    if path is None:
        return {}
    text = _read_text_bounded(path, max_bytes=_MAX_TEXT_FILE_BYTES)
    if text is None:
        return {}
    vocab: dict[str, int] = {}
    try:
        if path.suffix.lower() == ".json":
            data = json.loads(text)
            if isinstance(data, dict):
                for k, v in data.items():
                    if isinstance(v, int) and not isinstance(v, bool):
                        vocab[str(k)] = v
            elif isinstance(data, list):
                for idx, item in enumerate(data):
                    vocab[str(item)] = idx
        else:
            lines = text.splitlines()
            for idx, line in enumerate(lines):
                entry = line.strip()
                if not entry:
                    continue
                parts = entry.split()
                if len(parts) == 2 and parts[1].isdigit():
                    vocab[parts[0]] = int(parts[1])
                else:
                    vocab[entry] = idx
    except Exception as exc:
        logger.warning("Failed to read phoneme vocabulary %s: %s", path, exc)
    return vocab


def _load_languages_map(path: Optional[Path]) -> dict[str, int]:
    if path is None:
        return {}
    text = _read_text_bounded(path, max_bytes=_MAX_TEXT_FILE_BYTES)
    if text is None:
        return {}
    mapping: dict[str, int] = {}
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            for k, v in data.items():
                if isinstance(v, int) and not isinstance(v, bool):
                    key = str(k).strip().lower()
                    mapping[key] = v
                    norm = normalize_lang_code(key)
                    if norm and norm not in mapping:
                        mapping[norm] = v
        elif isinstance(data, list):
            for idx, item in enumerate(data):
                key = str(item).strip().lower()
                mapping[key] = idx
                norm = normalize_lang_code(key)
                if norm and norm not in mapping:
                    mapping[norm] = idx
    except Exception:
        pass
    return mapping


def _parse_dsdict(path: Path) -> tuple[dict[str, list[str]], set[str], dict[str, str]]:
    """Parse an OpenUtau dsdict*.yaml into (entries, vowel_symbols, replacements)."""
    data = _read_yaml(path)
    entries: dict[str, list[str]] = {}
    vowels: set[str] = set()
    replacements: dict[str, str] = {}

    raw_entries = data.get("entries")
    if isinstance(raw_entries, list):
        for item in raw_entries:
            if not isinstance(item, dict):
                continue
            grapheme = str(item.get("grapheme", "")).strip()
            phs = item.get("phonemes")
            if not grapheme:
                continue
            if isinstance(phs, list):
                ph_list = [str(p).strip() for p in phs if str(p).strip()]
            elif isinstance(phs, str):
                ph_list = [p for p in phs.strip().split() if p]
            else:
                continue
            if ph_list:
                entries[grapheme.lower()] = ph_list
                entries[grapheme] = ph_list
    elif isinstance(raw_entries, dict):
        for k, v in raw_entries.items():
            grapheme = str(k).strip()
            if not grapheme:
                continue
            if isinstance(v, list):
                ph_list = [str(p).strip() for p in v if str(p).strip()]
            elif isinstance(v, str):
                ph_list = [p for p in v.strip().split() if p]
            else:
                continue
            if ph_list:
                entries[grapheme.lower()] = ph_list
                entries[grapheme] = ph_list

    raw_symbols = data.get("symbols")
    if isinstance(raw_symbols, list):
        for sym in raw_symbols:
            if not isinstance(sym, dict):
                continue
            name = str(sym.get("symbol", "")).strip()
            stype = str(sym.get("type", "")).strip().lower()
            if name and stype in ("vowel", "nucleus", "semivowel"):
                vowels.add(name)
                if "/" in name:
                    vowels.add(name.split("/", 1)[1])

    raw_repl = data.get("replacements")
    if isinstance(raw_repl, list):
        for item in raw_repl:
            if isinstance(item, dict):
                src = str(item.get("from", "")).strip()
                dst = str(item.get("to", "")).strip()
                if src and dst:
                    replacements[src] = dst
    elif isinstance(raw_repl, dict):
        for k, v in raw_repl.items():
            if str(k).strip() and str(v).strip():
                replacements[str(k).strip()] = str(v).strip()

    return entries, vowels, replacements


def _load_speaker_embeddings(bank_dir: Path, hidden_size: int) -> dict[str, Any]:
    """Load raw float32 .emb (or .npy) speaker embedding vectors."""
    import numpy as np

    embeds: dict[str, Any] = {}
    for sub in (bank_dir, bank_dir / "dsmain", bank_dir / "dsdur", bank_dir / "dspitch", bank_dir / "dsvariance"):
        if not sub.is_dir() or _is_reparse_or_symlink(sub):
            continue
        for fpath in sorted(sub.glob("*.emb")):
            if not fpath.is_file() or _is_reparse_or_symlink(fpath):
                continue
            name = fpath.stem
            if name in embeds:
                continue
            try:
                if fpath.stat().st_size > _MAX_EMB_BYTES:
                    continue
                with fpath.open("rb") as fh:
                    raw = fh.read(_MAX_EMB_BYTES + 1)
                if 4 <= len(raw) <= _MAX_EMB_BYTES and len(raw) % 4 == 0:
                    vec = np.frombuffer(raw, dtype="<f4").copy()
                    if vec.size > 0 and np.all(np.isfinite(vec)):
                        embeds[name] = vec
            except OSError:
                continue
        for fpath in sorted(sub.glob("*.npy")):
            if not fpath.is_file() or _is_reparse_or_symlink(fpath):
                continue
            name = fpath.stem
            if name in embeds:
                continue
            try:
                if fpath.stat().st_size > _MAX_NPY_EMBED_BYTES:
                    continue
                arr = np.load(fpath, allow_pickle=False).astype(np.float32).reshape(-1)
                if 0 < arr.size <= 65536 and np.all(np.isfinite(arr)):
                    embeds[name] = arr
            except Exception:
                continue
    return embeds


def _split_mandarin_pinyin(pinyin_str: str) -> list[str]:
    """Decompose a tone-stripped Mandarin pinyin syllable into standard DiffSinger phonemes."""
    s = (pinyin_str or "").strip().lower().replace("ü", "v").replace("u:", "v")
    s = re.sub(r"[0-9]+$", "", s)
    if not s:
        return ["a"]
    if s in ("er", "a", "o", "e", "ai", "ei", "ao", "ou", "an", "en", "ang", "eng"):
        return [s]

    initial = ""
    final = s
    for cand in _ZH_INITIALS:
        if s.startswith(cand) and len(s) > len(cand):
            initial = cand
            final = s[len(cand) :]
            break

    # Handle j/q/x/y + u -> v (ü) in standard Mandarin phonology
    if initial in ("j", "q", "x", "y") and final.startswith("u"):
        final = "v" + final[1:]
    if initial == "y":
        if final in ("i", "in", "ing"):
            return [final]
        if final == "v":
            return ["v"]
        if final.startswith("v"):
            return [final]
        return ["y", final]
    if initial == "w":
        if final == "u":
            return ["u"]
        return ["w", final]

    if initial in _ZH_APICAL_I_INITIALS and final == "i":
        return [initial, "ir"]
    if initial and final:
        return [initial, final]
    return [final]


def _split_japanese_romaji(romaji: str) -> list[str]:
    """Decompose a Hepburn Japanese romaji mora into DiffSinger phonemes."""
    s = (romaji or "").strip().lower()
    if not s:
        return ["a"]
    if s in ("n", "nn"):
        return ["N"]
    if s == "cl":
        return ["cl"]
    if s in ("br", "ap"):
        return ["AP"]
    if s in ("a", "i", "u", "e", "o"):
        return [s]
    for cons in _JA_CONSONANTS:
        if s.startswith(cons) and len(s) > len(cons):
            rest = s[len(cons) :]
            if rest in ("a", "i", "u", "e", "o"):
                return [cons, rest]
    # Fallback scan vowels/consonants
    out: list[str] = []
    i = 0
    while i < len(s):
        matched = False
        for cons in _JA_CONSONANTS:
            if s.startswith(cons, i) and i + len(cons) < len(s) and s[i + len(cons)] in "aiueo":
                out.append(cons)
                out.append(s[i + len(cons)])
                i += len(cons) + 1
                matched = True
                break
        if matched:
            continue
        ch = s[i]
        if ch in "aiueo":
            out.append(ch)
        elif ch == "n":
            out.append("N")
        i += 1
    return out or ["a"]


def _english_rule_g2p(word: str) -> list[str]:
    """Rule-based English grapheme-to-ARPABET fallback for out-of-vocabulary lyrics."""
    clean = re.sub(r"[^a-z']", "", (word or "").lower()).strip("'")
    if not clean:
        return ["aa"]
    if clean in _EN_COMMON_LEXICON:
        return list(_EN_COMMON_LEXICON[clean])

    # Strip silent trailing 'e' on longer words (e.g. "shine", "fade")
    silent_e = len(clean) >= 4 and clean.endswith("e") and clean[-2] not in "aeiouy"
    stem = clean[:-1] if silent_e else clean

    digraphs: dict[str, str] = {
        "tch": "ch", "igh": "ay", "ing": "ih ng", "tion": "sh ah n",
        "sh": "sh", "ch": "ch", "th": "th", "ph": "f", "wh": "w", "ng": "ng", "ck": "k", "qu": "k w",
        "ee": "iy", "ea": "iy", "oo": "uw", "ai": "ey", "ay": "ey", "oa": "ow",
        "ou": "aw", "ow": "ow", "oi": "oy", "oy": "oy", "au": "ao", "aw": "ao",
        "ar": "aa r", "er": "er", "ir": "er", "ur": "er", "or": "ao r",
    }
    single_map: dict[str, str] = {
        "a": "ey" if silent_e else "ae",
        "e": "iy" if silent_e else "eh",
        "i": "ay" if silent_e else "ih",
        "o": "ow" if silent_e else "aa",
        "u": "uw" if silent_e else "ah",
        "y": "iy",
        "b": "b", "c": "k", "d": "d", "f": "f", "g": "g", "h": "hh",
        "j": "jh", "k": "k", "l": "l", "m": "m", "n": "n", "p": "p",
        "q": "k", "r": "r", "s": "s", "t": "t", "v": "v", "w": "w",
        "x": "k s", "z": "z",
    }

    phs: list[str] = []
    i = 0
    while i < len(stem):
        matched = False
        for length in (4, 3, 2):
            seg = stem[i : i + length]
            if seg in digraphs:
                phs.extend(digraphs[seg].split())
                i += length
                matched = True
                break
        if matched:
            continue
        ch = stem[i]
        # Skip duplicate consonants
        if i + 1 < len(stem) and stem[i + 1] == ch and ch not in "aeiou":
            i += 1
            continue
        mapped = single_map.get(ch)
        if mapped:
            phs.extend(mapped.split())
        i += 1
    return phs or ["aa"]


@dataclass
class LoadedVocoder:
    vocoder_id: str
    root_dir: Path
    session: Any
    sample_rate: int = 44100
    hop_size: int = 512
    num_mel_bins: int = 128
    mel_base: str = "e"
    infer_lock: threading.Lock = field(default_factory=threading.Lock)


@dataclass
class DiffSingerBankConfig:
    bank_id: str
    root_dir: Path
    mtime_sig: str
    sample_rate: int = 44100
    hop_size: int = 512
    num_mel_bins: int = 128
    hidden_size: int = 256
    mel_base: str = "e"
    dur_mode: str = "rel"  # "rel" or "abs"
    use_continuous_acceleration: bool = False
    use_shallow_diffusion: bool = False
    use_variable_depth: bool = False
    max_depth: float = 1.0
    k_step: int = 1000
    use_lang_id: bool = False
    acoustic_path: Optional[Path] = None
    linguistic_path: Optional[Path] = None
    dur_path: Optional[Path] = None
    pitch_path: Optional[Path] = None
    pitch_linguistic_path: Optional[Path] = None
    variance_path: Optional[Path] = None
    variance_linguistic_path: Optional[Path] = None
    local_vocoder_dir: Optional[Path] = None
    preferred_vocoder_id: str = DEFAULT_VOCODER_ID
    phoneme_to_id: dict[str, int] = field(default_factory=dict)
    dur_phoneme_to_id: dict[str, int] = field(default_factory=dict)
    languages_map: dict[str, int] = field(default_factory=dict)
    lang_prefixes: dict[str, list[str]] = field(default_factory=dict)
    dsdicts: dict[str, dict[str, list[str]]] = field(default_factory=dict)
    vowel_symbols: set[str] = field(default_factory=set)
    replacements: dict[str, str] = field(default_factory=dict)
    speakers: list[str] = field(default_factory=list)
    speaker_embeds: dict[str, Any] = field(default_factory=dict)


@dataclass
class LoadedDiffSingerBank:
    config: DiffSingerBankConfig
    acoustic_session: Any
    linguistic_session: Optional[Any] = None
    dur_session: Optional[Any] = None
    pitch_session: Optional[Any] = None
    pitch_linguistic_session: Optional[Any] = None
    variance_session: Optional[Any] = None
    variance_linguistic_session: Optional[Any] = None
    infer_lock: threading.Lock = field(default_factory=threading.Lock)


def _find_onnx_file(base_dir: Path, bank_root: Path, cfg_value: Any, fallbacks: tuple[str, ...]) -> Optional[Path]:
    if isinstance(cfg_value, str) and cfg_value.strip():
        resolved = _safe_resolve_inside(base_dir, cfg_value, bank_root)
        if resolved is not None and resolved.is_file():
            return resolved
    for name in fallbacks:
        cand = base_dir / name
        if cand.is_file() and not _is_reparse_or_symlink(cand):
            try:
                cand.resolve().relative_to(bank_root.resolve())
                return cand.resolve()
            except ValueError:
                continue
    return None


def parse_bank_config(bank_dir: Path, bank_id: str) -> DiffSingerBankConfig:
    """Parse OpenUtau DiffSinger dsconfig.yaml, modular subdirs, vocabularies, speakers, and dsdicts."""
    root = bank_dir.resolve()
    main_dir = (root / "dsmain") if (root / "dsmain" / "dsconfig.yaml").is_file() else root
    main_cfg = _read_yaml(main_dir / "dsconfig.yaml")
    if not main_cfg and main_dir != root:
        main_cfg = _read_yaml(root / "dsconfig.yaml")

    dur_dir = (root / "dsdur") if (root / "dsdur").is_dir() else root
    dur_cfg = _read_yaml(dur_dir / "dsconfig.yaml") if dur_dir != main_dir else main_cfg

    pitch_dir = (root / "dspitch") if (root / "dspitch").is_dir() else root
    pitch_cfg = _read_yaml(pitch_dir / "dsconfig.yaml") if pitch_dir != main_dir else main_cfg

    var_dir = (root / "dsvariance") if (root / "dsvariance").is_dir() else root
    var_cfg = _read_yaml(var_dir / "dsconfig.yaml") if var_dir != main_dir else main_cfg

    sample_rate = _safe_int(main_cfg.get("sample_rate"), 44100, 8000, 96000)
    hop_size = _safe_int(main_cfg.get("hop_size"), 512, 32, 4096)
    num_mel_bins = _safe_int(
        main_cfg.get("num_mel_bins") if main_cfg.get("num_mel_bins") is not None else main_cfg.get("audio_num_mel_bins"),
        128,
        16,
        512,
    )
    hidden_size = _safe_int(main_cfg.get("hidden_size"), 256, 16, 4096)
    mel_base_raw = str(main_cfg.get("mel_base") or "e").strip().lower()
    mel_base = "10" if mel_base_raw in ("10", "log10") else "e"

    dur_mode_raw = str(dur_cfg.get("dur_type") or main_cfg.get("dur_type") or "rel").strip().lower()
    dur_mode = "abs" if dur_mode_raw == "abs" else "rel"

    use_continuous_accel = bool(main_cfg.get("use_continuous_acceleration", False))
    use_shallow_diff = bool(main_cfg.get("use_shallow_diffusion", False))
    use_var_depth = bool(main_cfg.get("use_variable_depth", False))
    max_depth = _safe_float(main_cfg.get("max_depth"), 1.0, 0.01, 1.0)
    k_step_raw = main_cfg.get("k_step") if main_cfg.get("k_step") is not None else main_cfg.get("K_step")
    k_step = _safe_int(k_step_raw, 1000, 10, 10000)
    use_lang_id = bool(main_cfg.get("use_lang_id") or dur_cfg.get("use_lang_id") or False)

    acoustic_path = _find_onnx_file(
        main_dir,
        root,
        main_cfg.get("acoustic") or main_cfg.get("model"),
        ("acoustic.onnx", "model.onnx"),
    )
    if acoustic_path is None and main_dir != root:
        acoustic_path = _find_onnx_file(root, root, None, ("acoustic.onnx", "model.onnx"))

    linguistic_path = _find_onnx_file(
        dur_dir,
        root,
        dur_cfg.get("linguistic") or main_cfg.get("linguistic"),
        ("linguistic.onnx",),
    )
    dur_path = _find_onnx_file(
        dur_dir,
        root,
        dur_cfg.get("dur") or main_cfg.get("dur"),
        ("dur.onnx",),
    )
    pitch_path = _find_onnx_file(
        pitch_dir,
        root,
        pitch_cfg.get("pitch") or main_cfg.get("pitch"),
        ("pitch.onnx",),
    )
    pitch_ling_path = (
        _find_onnx_file(pitch_dir, root, pitch_cfg.get("linguistic"), ("linguistic.onnx",))
        if pitch_dir != dur_dir
        else linguistic_path
    )
    var_path = _find_onnx_file(
        var_dir,
        root,
        var_cfg.get("variance") or main_cfg.get("variance"),
        ("variance.onnx",),
    )
    var_ling_path = (
        _find_onnx_file(var_dir, root, var_cfg.get("linguistic"), ("linguistic.onnx",))
        if var_dir != dur_dir
        else linguistic_path
    )

    # Phoneme vocabularies
    ph_file = None
    if isinstance(main_cfg.get("phonemes"), str):
        ph_file = _safe_resolve_inside(main_dir, main_cfg["phonemes"], root)
    if ph_file is None:
        for base in (main_dir, root, dur_dir):
            for fname in ("phonemes.txt", "phonemes.json"):
                cand = base / fname
                if cand.is_file() and not _is_reparse_or_symlink(cand):
                    ph_file = cand
                    break
            if ph_file is not None:
                break
    phoneme_to_id = _load_phoneme_vocab(ph_file)

    dur_ph_file = None
    if isinstance(dur_cfg.get("phonemes"), str):
        dur_ph_file = _safe_resolve_inside(dur_dir, dur_cfg["phonemes"], root)
    dur_phoneme_to_id = _load_phoneme_vocab(dur_ph_file) if dur_ph_file is not None else dict(phoneme_to_id)
    if not phoneme_to_id and dur_phoneme_to_id:
        phoneme_to_id = dict(dur_phoneme_to_id)

    # Languages map
    lang_file = None
    for cfg_obj, cfg_base in ((main_cfg, main_dir), (dur_cfg, dur_dir)):
        if isinstance(cfg_obj.get("languages"), str):
            lang_file = _safe_resolve_inside(cfg_base, cfg_obj["languages"], root)
            if lang_file is not None:
                break
    if lang_file is None:
        for base in (main_dir, root, dur_dir):
            cand = base / "languages.json"
            if cand.is_file() and not _is_reparse_or_symlink(cand):
                lang_file = cand
                break
    languages_map = _load_languages_map(lang_file)

    # Discover language prefixes actually present in phoneme vocabulary (e.g. zh/, ja/, jp/, en/)
    lang_prefixes: dict[str, list[str]] = {"zh": [], "ja": [], "en": []}
    for ph in phoneme_to_id:
        if "/" in ph:
            pfx = ph.split("/", 1)[0]
            norm = normalize_lang_code(pfx)
            if norm in lang_prefixes and pfx not in lang_prefixes[norm]:
                lang_prefixes[norm].append(pfx)

    # Load dsdict.yaml and dsdict-*.yaml dictionaries
    dsdicts: dict[str, dict[str, list[str]]] = {"default": {}, "zh": {}, "ja": {}, "en": {}}
    vowel_symbols: set[str] = set()
    replacements: dict[str, str] = {}

    for dict_path in sorted(root.glob("dsdict*.yaml")):
        if not dict_path.is_file() or _is_reparse_or_symlink(dict_path):
            continue
        entries, vowels, repls = _parse_dsdict(dict_path)
        vowel_symbols.update(vowels)
        replacements.update(repls)
        stem = dict_path.stem.lower()
        if stem == "dsdict":
            dsdicts["default"].update(entries)
        elif stem.startswith("dsdict-"):
            tag = stem[len("dsdict-") :]
            norm = normalize_lang_code(tag) or normalize_lang_code(tag.split("-", 1)[0])
            if norm in dsdicts:
                dsdicts[norm].update(entries)
            else:
                dsdicts["default"].update(entries)

    # Speakers & embeddings
    speaker_embeds = _load_speaker_embeddings(root, hidden_size)
    speakers: list[str] = []
    raw_spks = main_cfg.get("speakers")
    if isinstance(raw_spks, list):
        for item in raw_spks:
            name = item if isinstance(item, str) else (item.get("name") if isinstance(item, dict) else None)
            if isinstance(name, str) and name.strip() and name.strip() not in speakers:
                speakers.append(name.strip())
    for emb_name in speaker_embeds:
        if emb_name not in speakers:
            speakers.append(emb_name)

    # Local bundled vocoder check
    local_voc_dir: Optional[Path] = None
    for cand_dir in (root / "dsvocoder", root):
        if cand_dir.is_dir() and not _is_reparse_or_symlink(cand_dir):
            if (cand_dir / "vocoder.yaml").is_file() and any(cand_dir.glob("*.onnx")):
                local_voc_dir = cand_dir
                break
            for fn in cand_dir.glob("*.onnx"):
                if "hifigan" in fn.name.lower() or "vocoder" in fn.name.lower():
                    local_voc_dir = cand_dir
                    break
            if local_voc_dir is not None:
                break

    voc_ref = str(main_cfg.get("vocoder") or "").strip().lower()
    pref_voc = "chiaki_vocoder" if "chiaki" in voc_ref else DEFAULT_VOCODER_ID

    sig_parts = [str(bank_id)]
    for p in (acoustic_path, linguistic_path, dur_path, pitch_path, var_path):
        if p is not None and p.is_file():
            st = p.stat()
            sig_parts.append(f"{p.name}:{st.st_size}:{int(st.st_mtime)}")
    mtime_sig = "|".join(sig_parts)

    return DiffSingerBankConfig(
        bank_id=bank_id,
        root_dir=root,
        mtime_sig=mtime_sig,
        sample_rate=sample_rate,
        hop_size=hop_size,
        num_mel_bins=num_mel_bins,
        hidden_size=hidden_size,
        mel_base=mel_base,
        dur_mode=dur_mode,
        use_continuous_acceleration=use_continuous_accel,
        use_shallow_diffusion=use_shallow_diff,
        use_variable_depth=use_var_depth,
        max_depth=max_depth,
        k_step=k_step,
        use_lang_id=use_lang_id,
        acoustic_path=acoustic_path,
        linguistic_path=linguistic_path,
        dur_path=dur_path,
        pitch_path=pitch_path,
        pitch_linguistic_path=pitch_ling_path,
        variance_path=var_path,
        variance_linguistic_path=var_ling_path,
        local_vocoder_dir=local_voc_dir,
        preferred_vocoder_id=pref_voc,
        phoneme_to_id=phoneme_to_id,
        dur_phoneme_to_id=dur_phoneme_to_id,
        languages_map=languages_map,
        lang_prefixes=lang_prefixes,
        dsdicts=dsdicts,
        vowel_symbols=vowel_symbols,
        replacements=replacements,
        speakers=speakers,
        speaker_embeds=speaker_embeds,
    )


def _find_sp_token(vocab: dict[str, int]) -> tuple[str, int]:
    for cand in ("SP", "sp", "pau", "sil", "PAD", "<pad>"):
        if cand in vocab:
            return cand, vocab[cand]
    return "SP", 0


def _find_ap_token(vocab: dict[str, int]) -> tuple[str, int]:
    for cand in ("AP", "ap", "br", "BR"):
        if cand in vocab:
            return cand, vocab[cand]
    return _find_sp_token(vocab)


def _is_vowel_phoneme(ph: str, config: DiffSingerBankConfig) -> bool:
    bare = ph.split("/", 1)[1] if "/" in ph else ph
    low = bare.lower()
    if ph in config.vowel_symbols or bare in config.vowel_symbols:
        return True
    if low in _JA_VOWELS or low in _ARPABET_VOWELS or low in _ZH_VOWEL_FINALS:
        return True
    return bare in ("a", "i", "u", "e", "o", "M", "N", "E")


def _resolve_phoneme_in_vocab(
    raw_ph: str,
    language: str,
    config: DiffSingerBankConfig,
) -> Optional[tuple[str, int]]:
    vocab = config.phoneme_to_id
    if not vocab:
        return raw_ph, 1

    # Apply dsdict replacement if defined
    ph = config.replacements.get(raw_ph, raw_ph)
    prefixes = list(config.lang_prefixes.get(language, []))
    if not prefixes and any("/" in k for k in vocab):
        prefixes = [language]

    def _try_token(tok: str) -> Optional[tuple[str, int]]:
        candidates: list[str] = []
        if "/" in tok:
            candidates.extend([tok, tok.lower()])
            bare_t = tok.split("/", 1)[1]
            for pfx in prefixes:
                candidates.extend([f"{pfx}/{bare_t}", f"{pfx}/{bare_t.lower()}", f"{pfx}/{bare_t.upper()}"])
            candidates.extend([bare_t, bare_t.lower(), bare_t.upper()])
        else:
            for pfx in prefixes:
                candidates.extend([f"{pfx}/{tok}", f"{pfx}/{tok.lower()}", f"{pfx}/{tok.upper()}"])
            candidates.extend([tok, tok.lower(), tok.upper()])
        for cand in candidates:
            if cand in vocab:
                return cand, vocab[cand]
        return None

    hit = _try_token(ph)
    if hit is not None:
        return hit

    bare = ph.split("/", 1)[1] if "/" in ph else ph
    for alias in _PHONEME_FALLBACK_ALIASES.get(bare, ()) + _PHONEME_FALLBACK_ALIASES.get(bare.lower(), ()):
        hit = _try_token(alias)
        if hit is not None:
            return hit

    return None


def _default_vowel_token(language: str, config: DiffSingerBankConfig) -> tuple[str, int]:
    for cand in ("a", "aa", "ah", "e", "o", "i", "u"):
        hit = _resolve_phoneme_in_vocab(cand, language, config)
        if hit is not None:
            return hit
    for ph, tid in config.phoneme_to_id.items():
        if ph not in ("SP", "AP", "PAD", "<pad>") and _is_vowel_phoneme(ph, config):
            return ph, tid
    return _find_sp_token(config.phoneme_to_id)


def _lookup_dict_phonemes(key: str, language: str, config: DiffSingerBankConfig) -> Optional[list[str]]:
    if not key:
        return None
    lang_dict = config.dsdicts.get(language, {})
    def_dict = config.dsdicts.get("default", {})
    for table in (lang_dict, def_dict):
        if key in table:
            return list(table[key])
        low = key.lower()
        if low in table:
            return list(table[low])
    return None


def _cjk_to_pinyin(text: str) -> list[str]:
    try:
        from pypinyin import Style, lazy_pinyin

        res = lazy_pinyin(text, style=Style.NORMAL, errors="ignore")
        cleaned = [r.strip().lower().replace("ü", "v") for r in res if r and r.strip()]
        if cleaned:
            return cleaned
    except Exception:
        pass
    return []


def resolve_note_phonemes(
    lyric: str,
    *,
    language: str,
    is_slur: bool,
    explicit_phoneme: Optional[str],
    last_vowel_token: tuple[str, int],
    config: DiffSingerBankConfig,
) -> tuple[list[tuple[str, int]], tuple[str, int]]:
    """Resolve a single note into a non-empty list of (phoneme_name, token_id) pairs."""
    lang = normalize_lang_code(language) or "ja"
    clean = (lyric or "").strip()[:_MAX_NOTE_TEXT_CHARS]
    explicit_clean = (explicit_phoneme or "").strip()[:_MAX_NOTE_TEXT_CHARS]

    # Handle breath / aspiration markers
    if clean.lower() in ("br", "<br>", "ap"):
        ap = _find_ap_token(config.phoneme_to_id)
        return [ap], last_vowel_token

    # Handle slur / sustain
    if is_slur or clean in ("-", "ー", "−", "—", "~", "～"):
        return [last_vowel_token], last_vowel_token

    # Empty note slot sings gentle vowel "a"
    if not clean:
        dv = _default_vowel_token(lang, config)
        return [dv], dv

    # 1. Explicit phoneme override if all tokens match vocabulary
    if explicit_clean:
        parts = [p for p in explicit_clean.split() if p]
        resolved_explicit: list[tuple[str, int]] = []
        for p in parts:
            hit = _resolve_phoneme_in_vocab(p, lang, config)
            if hit is not None:
                resolved_explicit.append(hit)
        if resolved_explicit and len(resolved_explicit) == len(parts):
            v_tok = next(
                (t for t in reversed(resolved_explicit) if _is_vowel_phoneme(t[0], config)),
                resolved_explicit[-1],
            )
            return resolved_explicit, v_tok

    raw_phonemes: Optional[list[str]] = None

    # 2. Direct dictionary lookup on surface lyric
    raw_phonemes = _lookup_dict_phonemes(clean, lang, config)

    # 3. Language-specific G2P normalization
    if raw_phonemes is None:
        if lang == "zh":
            has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in clean)
            pinyin_list = _cjk_to_pinyin(clean) if has_cjk else [re.sub(r"[^a-zA-ZüÜ0-9]", "", clean).lower()]
            py = pinyin_list[0] if pinyin_list else ""
            if py:
                raw_phonemes = (
                    _lookup_dict_phonemes(py, "zh", config)
                    or _lookup_dict_phonemes(py.replace("v", "u"), "zh", config)
                    or _split_mandarin_pinyin(py)
                )
        elif lang == "ja":
            hira = katakana_to_hiragana(clean)
            rom = KANA_TO_ROMAJI.get(hira, "")
            if not rom and hira and not hira.isascii():
                # Take first 2-char yoon or 1-char kana
                if len(hira) >= 2 and hira[:2] in KANA_TO_ROMAJI:
                    rom = KANA_TO_ROMAJI[hira[:2]]
                elif hira[0] in KANA_TO_ROMAJI:
                    rom = KANA_TO_ROMAJI[hira[0]]
            elif not rom and clean.isascii():
                rom = clean.lower()
            raw_phonemes = (
                _lookup_dict_phonemes(hira, "ja", config)
                or (_lookup_dict_phonemes(rom, "ja", config) if rom else None)
                or (_split_japanese_romaji(rom) if rom else None)
            )
        else:  # "en"
            low = re.sub(r"^[^a-zA-Z']+|[^a-zA-Z']+$", "", clean).lower()
            raw_phonemes = _lookup_dict_phonemes(low, "en", config) or _english_rule_g2p(low)

    resolved: list[tuple[str, int]] = []
    for ph in raw_phonemes or []:
        hit = _resolve_phoneme_in_vocab(ph, lang, config)
        if hit is not None:
            resolved.append(hit)

    if not resolved:
        dv = _default_vowel_token(lang, config)
        return [dv], dv

    last_vowel = next(
        (t for t in reversed(resolved) if _is_vowel_phoneme(t[0], config)),
        last_vowel_token,
    )
    return resolved, last_vowel


def _onnx_dtype_to_numpy(type_str: str) -> Any:
    import numpy as np

    low = (type_str or "").lower()
    if "int64" in low:
        return np.int64
    if "int32" in low:
        return np.int32
    if "bool" in low:
        return np.bool_
    if "double" in low or "float64" in low:
        return np.float64
    if "float16" in low:
        return np.float16
    return np.float32


def _shape_scalar(val: Any, inp: Any) -> Any:
    import numpy as np

    dtype = _onnx_dtype_to_numpy(inp.type)
    rank = len(inp.shape or ())
    if rank == 0:
        return np.array(val, dtype=dtype)
    shape = tuple(int(d) if isinstance(d, int) and d > 0 else 1 for d in inp.shape)
    return np.full(shape, val, dtype=dtype)


def _adapt_array(arr: Any, inp: Any, *, prefer_axis1: Optional[int] = None) -> Any:
    import numpy as np

    dtype = _onnx_dtype_to_numpy(inp.type)
    out = np.asarray(arr, dtype=dtype)
    exp_shape = inp.shape or []
    exp_rank = len(exp_shape)

    if exp_rank == 0:
        return np.array(out.reshape(-1)[0] if out.size else 0, dtype=dtype)

    if out.ndim == exp_rank - 1:
        out = np.expand_dims(out, axis=0)
    elif out.ndim == exp_rank + 1 and out.shape[0] == 1:
        out = out[0]

    # Handle speaker embedding broadcasting: [H] or [1, H] -> [1, T, H] or [1, P, H]
    if exp_rank == 3 and out.ndim == 2:
        seq_len = prefer_axis1 or 1
        out = np.broadcast_to(out[:, None, :], (out.shape[0], seq_len, out.shape[1])).copy()
    elif exp_rank == 3 and out.ndim == 1:
        seq_len = prefer_axis1 or 1
        out = np.broadcast_to(out[None, None, :], (1, seq_len, out.shape[0])).copy()

    # Adjust last dimension if static hidden/embed size differs slightly
    if exp_rank >= 2 and isinstance(exp_shape[-1], int) and exp_shape[-1] > 0 and out.shape[-1] != exp_shape[-1]:
        target_last = exp_shape[-1]
        if out.shape[-1] > target_last:
            out = out[..., :target_last].copy()
        else:
            pad_widths = [(0, 0)] * (out.ndim - 1) + [(0, target_last - out.shape[-1])]
            out = np.pad(out, pad_widths, mode="constant")

    return np.ascontiguousarray(out, dtype=dtype)


def _build_default_tensor(inp: Any, *, num_phonemes: int, num_frames: int, hidden_size: int) -> Any:
    import numpy as np

    dtype = _onnx_dtype_to_numpy(inp.type)
    shape = inp.shape or []
    if not shape:
        return np.array(0, dtype=dtype)
    dims: list[int] = []
    for idx, d in enumerate(shape):
        if isinstance(d, int) and d > 0:
            dims.append(d)
        elif idx == 0:
            dims.append(1)
        elif idx == len(shape) - 1 and len(shape) >= 3:
            dims.append(hidden_size)
        else:
            name_low = inp.name.lower()
            if any(k in name_low for k in ("token", "lang", "ph_", "dur", "encoder", "mask")):
                dims.append(max(1, num_phonemes))
            else:
                dims.append(max(1, num_frames))
    return np.zeros(tuple(dims), dtype=dtype)


def _allocate_word_durations(
    word_phonemes: list[list[tuple[str, int]]],
    word_frame_durs: list[int],
    config: DiffSingerBankConfig,
    predicted_ph_dur: Optional[Any] = None,
) -> list[int]:
    """Allocate integer frame durations per phoneme so each word sums exactly to its musical frame length."""
    all_durs: list[int] = []
    ph_offset = 0

    for phs, target_frames in zip(word_phonemes, word_frame_durs):
        n = len(phs)
        target = max(n, int(target_frames))
        if n == 1:
            all_durs.append(target)
            ph_offset += 1
            continue

        weights: Optional[list[float]] = None
        if predicted_ph_dur is not None and ph_offset + n <= len(predicted_ph_dur):
            raw_slice = [float(predicted_ph_dur[ph_offset + i]) for i in range(n)]
            if all(math.isfinite(x) and x > 0.0 for x in raw_slice):
                weights = raw_slice

        if weights is None:
            # Heuristic weights: consonants get compact onset (~4 frames), vowels absorb note sustain
            vowel_indices = [i for i, (p, _) in enumerate(phs) if _is_vowel_phoneme(p, config)]
            if not vowel_indices:
                vowel_indices = [n - 1]
            cons_count = n - len(vowel_indices)
            max_cons_budget = max(cons_count, int(round(target * 0.35)))
            per_cons = max(1, min(5, max_cons_budget // max(1, cons_count))) if cons_count > 0 else 0
            rem = max(len(vowel_indices), target - per_cons * cons_count)
            base_v = rem // len(vowel_indices)
            extra = rem - base_v * len(vowel_indices)
            word_durs: list[int] = []
            v_seen = 0
            for idx in range(n):
                if idx in vowel_indices:
                    add = 1 if v_seen < extra else 0
                    word_durs.append(base_v + add)
                    v_seen += 1
                else:
                    word_durs.append(per_cons)
            # Reconcile exact sum
            diff = target - sum(word_durs)
            word_durs[vowel_indices[-1]] = max(1, word_durs[vowel_indices[-1]] + diff)
            all_durs.extend(word_durs)
            ph_offset += n
            continue

        total_w = sum(weights)
        if total_w <= 0:
            weights = [1.0] * n
            total_w = float(n)

        # Quantize proportional durations to positive integers summing exactly to target
        scaled = [max(1.0, (w / total_w) * target) for w in weights]
        ints = [max(1, int(math.floor(x))) for x in scaled]
        diff = target - sum(ints)
        if diff > 0:
            # Distribute remainder to entries with largest fractional parts
            order = sorted(range(n), key=lambda i: scaled[i] - ints[i], reverse=True)
            for k in range(diff):
                ints[order[k % n]] += 1
        elif diff < 0:
            # Trim excess from longest phonemes while keeping >= 1
            for _ in range(-diff):
                longest = max(range(n), key=lambda i: ints[i])
                if ints[longest] > 1:
                    ints[longest] -= 1
        all_durs.extend(ints)
        ph_offset += n

    return all_durs


def _encode_pcm16_wav(waveform: Any, sample_rate: int) -> bytes:
    """Convert a float32 1D waveform array into mono 16-bit PCM RIFF/WAV bytes."""
    import numpy as np

    arr = np.asarray(waveform, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        arr = np.zeros((max(1, sample_rate // 10),), dtype=np.float32)
    arr = np.nan_to_num(arr, nan=0.0, posinf=1.0, neginf=-1.0)
    peak = float(np.max(np.abs(arr))) if arr.size else 0.0
    if peak > 1.0:
        arr = arr / peak
    pcm = np.clip(arr * 32767.0, -32768.0, 32767.0).astype("<i2")

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


class DiffSingerEngine:
    """Thread-safe universal OpenUtau DiffSinger ONNX inference engine with LRU session & WAV caches."""

    def __init__(self) -> None:
        self._session_lock = threading.Lock()
        self._cache_lock = threading.Lock()
        self._bank_cache: OrderedDict[str, LoadedDiffSingerBank] = OrderedDict()
        self._vocoder_cache: OrderedDict[str, LoadedVocoder] = OrderedDict()
        self._bank_gen: dict[str, int] = {}
        self._vocoder_gen: dict[str, int] = {}
        self._wav_cache: OrderedDict[str, bytes] = OrderedDict()
        self._wav_cache_bytes: int = 0
        self._bank_cache_keys: dict[str, set[str]] = {}

    def get_runtime_info(self) -> dict[str, Any]:
        return get_onnx_runtime_info()

    def evict_bank(self, bank_id: str) -> None:
        """Evict cached ONNX sessions (including local/shared vocoders) and rendered WAV entries."""
        local_voc_key = f"local:{bank_id}"
        # Strict lock ordering: _session_lock -> _cache_lock (never reversed)
        with self._session_lock:
            self._bank_gen[bank_id] = self._bank_gen.get(bank_id, 0) + 1
            self._bank_cache.pop(bank_id, None)

            self._vocoder_gen[local_voc_key] = self._vocoder_gen.get(local_voc_key, 0) + 1
            self._vocoder_cache.pop(local_voc_key, None)

            had_shared_voc = bank_id in self._vocoder_cache
            if had_shared_voc or bank_id in (DEFAULT_VOCODER_ID, "chiaki_vocoder"):
                self._vocoder_gen[bank_id] = self._vocoder_gen.get(bank_id, 0) + 1
                self._vocoder_cache.pop(bank_id, None)

            with self._cache_lock:
                keys = self._bank_cache_keys.pop(bank_id, set())
                for k in keys:
                    removed = self._wav_cache.pop(k, None)
                    if removed is not None:
                        self._wav_cache_bytes = max(0, self._wav_cache_bytes - len(removed))
                if had_shared_voc or bank_id in (DEFAULT_VOCODER_ID, "chiaki_vocoder"):
                    self._wav_cache.clear()
                    self._wav_cache_bytes = 0
                    self._bank_cache_keys.clear()

    def clear_caches(self) -> None:
        with self._session_lock:
            for bid in list(self._bank_cache.keys()):
                self._bank_gen[bid] = self._bank_gen.get(bid, 0) + 1
            for vid in list(self._vocoder_cache.keys()):
                self._vocoder_gen[vid] = self._vocoder_gen.get(vid, 0) + 1
            self._bank_cache.clear()
            self._vocoder_cache.clear()
            with self._cache_lock:
                self._wav_cache.clear()
                self._wav_cache_bytes = 0
                self._bank_cache_keys.clear()

    def _get_or_load_bank(self, bank_id: str) -> tuple[LoadedDiffSingerBank, int]:
        validate_bank_id(bank_id)
        bank_dir = voicebank_manager.get_installed_bank_dir(bank_id)
        if bank_dir is None:
            raise FileNotFoundError(f"声库未安装: {bank_id}")

        config = parse_bank_config(bank_dir, bank_id)
        if config.acoustic_path is None:
            raise RuntimeError(f"声库 {bank_id} 缺少声学模型 (acoustic.onnx / model.onnx)")

        with self._session_lock:
            gen_before = self._bank_gen.get(bank_id, 0)
            cached = self._bank_cache.get(bank_id)
            if cached is not None and cached.config.mtime_sig == config.mtime_sig:
                self._bank_cache.move_to_end(bank_id)
                return cached, gen_before

        # Build ONNX sessions outside _session_lock so other banks are not stalled during load
        acoustic_sess = _create_ort_session(config.acoustic_path)
        ling_sess = _create_ort_session(config.linguistic_path) if config.linguistic_path else None
        dur_sess = _create_ort_session(config.dur_path) if config.dur_path else None
        pitch_sess = _create_ort_session(config.pitch_path) if config.pitch_path else None
        pitch_ling_sess = (
            ling_sess
            if config.pitch_linguistic_path == config.linguistic_path
            else (_create_ort_session(config.pitch_linguistic_path) if config.pitch_linguistic_path else None)
        )
        var_sess = _create_ort_session(config.variance_path) if config.variance_path else None
        var_ling_sess = (
            ling_sess
            if config.variance_linguistic_path == config.linguistic_path
            else (_create_ort_session(config.variance_linguistic_path) if config.variance_linguistic_path else None)
        )

        # Auto-detect dur mode from dur.onnx input names when available
        if dur_sess is not None:
            dur_inputs = {inp.name for inp in dur_sess.get_inputs()}
            if "word_div" in dur_inputs or "word_dur" in dur_inputs:
                config.dur_mode = "rel"
            else:
                config.dur_mode = "abs"

        loaded = LoadedDiffSingerBank(
            config=config,
            acoustic_session=acoustic_sess,
            linguistic_session=ling_sess,
            dur_session=dur_sess,
            pitch_session=pitch_sess,
            pitch_linguistic_session=pitch_ling_sess,
            variance_session=var_sess,
            variance_linguistic_session=var_ling_sess,
        )

        with self._session_lock:
            if self._bank_gen.get(bank_id, 0) == gen_before:
                self._bank_cache[bank_id] = loaded
                self._bank_cache.move_to_end(bank_id)
                while len(self._bank_cache) > _MAX_SESSION_BANKS:
                    self._bank_cache.popitem(last=False)

        return loaded, gen_before

    def _get_or_load_vocoder(self, config: DiffSingerBankConfig) -> tuple[LoadedVocoder, int]:
        voc_dir = config.local_vocoder_dir
        voc_key = f"local:{config.bank_id}"
        if voc_dir is None:
            voc_dir = voicebank_manager.get_installed_vocoder_dir(config.preferred_vocoder_id)
            if voc_dir is None:
                raise RuntimeError("尚未安装共享声码器 pc_nsf_hifigan，请先在声库中心下载")
            voc_key = voc_dir.name

        with self._session_lock:
            voc_gen_before = self._vocoder_gen.get(voc_key, 0)
            cached = self._vocoder_cache.get(voc_key)
            if cached is not None and cached.root_dir == voc_dir.resolve():
                self._vocoder_cache.move_to_end(voc_key)
                return cached, voc_gen_before

        voc_cfg = _read_yaml(voc_dir / "vocoder.yaml") or _read_yaml(voc_dir / "config.yaml")
        model_path: Optional[Path] = None
        if isinstance(voc_cfg.get("model"), str):
            model_path = _safe_resolve_inside(voc_dir, voc_cfg["model"], voc_dir)
        if model_path is None:
            for cand_name in ("model.onnx", "pc_nsf_hifigan.onnx", "nsf_hifigan.onnx", "vocoder.onnx"):
                p = voc_dir / cand_name
                if p.is_file() and not _is_reparse_or_symlink(p):
                    model_path = p.resolve()
                    break
        if model_path is None:
            onnx_files = sorted(
                p.resolve()
                for p in voc_dir.glob("*.onnx")
                if p.is_file() and not _is_reparse_or_symlink(p)
            )
            if onnx_files:
                model_path = onnx_files[0]
        if model_path is None:
            raise RuntimeError("声码器目录缺少有效 ONNX 模型")

        sess = _create_ort_session(model_path)
        sr = _safe_int(voc_cfg.get("sample_rate"), config.sample_rate or 44100, 8000, 96000)
        hop = _safe_int(voc_cfg.get("hop_size"), config.hop_size or 512, 32, 4096)
        mels = _safe_int(voc_cfg.get("num_mel_bins"), config.num_mel_bins or 128, 16, 512)
        mbase_raw = str(voc_cfg.get("mel_base") or "e").strip().lower()
        mbase = "10" if mbase_raw in ("10", "log10") else "e"

        loaded = LoadedVocoder(
            vocoder_id=voc_key,
            root_dir=voc_dir.resolve(),
            session=sess,
            sample_rate=sr,
            hop_size=hop,
            num_mel_bins=mels,
            mel_base=mbase,
        )

        with self._session_lock:
            if self._vocoder_gen.get(voc_key, 0) == voc_gen_before:
                self._vocoder_cache[voc_key] = loaded
                self._vocoder_cache.move_to_end(voc_key)
                while len(self._vocoder_cache) > _MAX_SESSION_VOCODERS:
                    self._vocoder_cache.popitem(last=False)

        return loaded, voc_gen_before

    def resolve_bank_g2p(
        self,
        bank_dir: Path,
        notes: list[NoteItem],
        language: Literal["ja", "zh", "en"] = "ja",
        bank_id: str = "preview",
    ) -> list[list[str]]:
        """Helper to resolve notes into DiffSinger phoneme lists for a voicebank directory."""
        cfg = parse_bank_config(bank_dir, bank_id)
        lang = normalize_lang_code(language) or "ja"
        last_vowel = _default_vowel_token(lang, cfg)
        out: list[list[str]] = []
        for n in notes:
            raw_lyr = n.custom_lyric if n.custom_lyric is not None else n.lyric
            explicit_ph = n.custom_phoneme if n.custom_phoneme is not None else n.phoneme
            phs, last_vowel = resolve_note_phonemes(
                raw_lyr or "",
                language=lang,
                is_slur=bool(n.is_slur),
                explicit_phoneme=explicit_ph,
                last_vowel_token=last_vowel,
                config=cfg,
            )
            out.append([name for name, _ in phs])
        return out

    def render_notes_to_wav(
        self,
        bank_id: str,
        notes: list[NoteItem],
        tempos: list[TempoPoint],
        *,
        speaker: Optional[str] = None,
        language: Literal["ja", "zh", "en"] = "ja",
        ticks_per_beat: int = 480,
        fast_preview: bool = False,
    ) -> bytes:
        """Synthesize Utatan notes to mono 16-bit PCM WAV via OpenUtau DiffSinger ONNX models."""
        if not get_onnx_runtime_info()["onnx_ready"]:
            raise RuntimeError("ONNX Runtime 或 NumPy 不可用，无法执行 DiffSinger 渲染")

        import numpy as np

        validate_bank_id(bank_id)
        lang = normalize_lang_code(language) or "ja"

        valid_notes = sorted(
            [n for n in notes if not n.is_skipped and n.length > 0],
            key=lambda x: (x.start_pos, x.key_number),
        )[:_MAX_NOTES]
        if not valid_notes:
            raise ValueError("没有可供合成的有效音符")

        loaded_bank, bank_gen_before = self._get_or_load_bank(bank_id)
        config = loaded_bank.config
        loaded_vocoder, voc_gen_before = self._get_or_load_vocoder(config)

        # Build exact piecewise-linear Tempo Map
        tpb = max(1, min(9600, int(ticks_per_beat or 480)))
        clean_tempos: list[tuple[int, float]] = []
        for tp in sorted(tempos or [], key=lambda t: t.position):
            bpm_val = max(20.0, min(400.0, float(tp.bpm))) if math.isfinite(tp.bpm) else 120.0
            pos_val = max(0, min(_MAX_TICK, int(tp.position)))
            if clean_tempos and clean_tempos[-1][0] == pos_val:
                clean_tempos[-1] = (pos_val, bpm_val)
            else:
                clean_tempos.append((pos_val, bpm_val))
        if not clean_tempos or clean_tempos[0][0] > 0:
            first_bpm = clean_tempos[0][1] if clean_tempos else 120.0
            clean_tempos.insert(0, (0, first_bpm))

        tempo_segments: list[tuple[int, float, float]] = []
        acc_sec = 0.0
        for idx_t, (pos_t, bpm_t) in enumerate(clean_tempos):
            if idx_t > 0:
                prev_pos, prev_bpm = clean_tempos[idx_t - 1]
                acc_sec += (pos_t - prev_pos) * (60.0 / (prev_bpm * tpb))
            tempo_segments.append((pos_t, bpm_t, acc_sec))

        def _tick_to_sec(tick: int) -> float:
            clamped = max(0, min(_MAX_TICK, int(tick)))
            lo, hi = 0, len(tempo_segments) - 1
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if tempo_segments[mid][0] <= clamped:
                    lo = mid
                else:
                    hi = mid - 1
            seg_tick, seg_bpm, seg_sec = tempo_segments[lo]
            return seg_sec + (clamped - seg_tick) * (60.0 / (seg_bpm * tpb))

        frame_rate = float(config.sample_rate) / float(config.hop_size)
        base_sec = _tick_to_sec(valid_notes[0].start_pos)
        max_frames = int(_MAX_RENDER_SECONDS * frame_rate)

        sp_token = _find_sp_token(config.phoneme_to_id)
        last_vowel = _default_vowel_token(lang, config)

        # Build drift-free word/note sequence with SP lead-in, inter-note rests, and tail-out
        word_phonemes: list[list[tuple[str, int]]] = [[sp_token]]
        word_frame_durs: list[int] = [_LEAD_IN_FRAMES]
        word_midis: list[float] = [float(max(24, min(108, int(valid_notes[0].key_number))))]
        word_is_rest: list[bool] = [True]
        cache_sig_notes: list[tuple[int, int, int, tuple[str, ...]]] = []

        cursor_frame = 0
        for n in valid_notes:
            s_sec = _tick_to_sec(n.start_pos) - base_sec
            e_sec = _tick_to_sec(n.start_pos + min(_MAX_TICK, max(1, int(n.length)))) - base_sec
            if not (math.isfinite(s_sec) and math.isfinite(e_sec)):
                continue
            start_f = max(0, int(round(s_sec * frame_rate)))
            end_f = max(start_f + 2, int(round(e_sec * frame_rate)))
            if start_f >= max_frames:
                break
            end_f = min(end_f, max_frames)
            if start_f < cursor_frame:
                start_f = cursor_frame
            if end_f - start_f < 2:
                continue

            gap = start_f - cursor_frame
            midi_val = float(max(24, min(108, int(n.key_number))))
            if gap >= 2:
                word_phonemes.append([sp_token])
                word_frame_durs.append(gap)
                word_midis.append(midi_val)
                word_is_rest.append(True)
            elif gap == 1:
                start_f = cursor_frame

            dur_f = max(2, end_f - start_f)
            raw_lyr = n.custom_lyric if n.custom_lyric is not None else n.lyric
            explicit_ph = n.custom_phoneme if n.custom_phoneme is not None else n.phoneme
            phs, last_vowel = resolve_note_phonemes(
                raw_lyr or "",
                language=lang,
                is_slur=bool(n.is_slur),
                explicit_phoneme=explicit_ph,
                last_vowel_token=last_vowel,
                config=config,
            )
            # If a very short note has more phonemes than frames, compact to last vowel
            if len(phs) > dur_f:
                phs = phs[-dur_f:]
            word_phonemes.append(phs)
            word_frame_durs.append(dur_f)
            word_midis.append(midi_val)
            word_is_rest.append(False)
            cache_sig_notes.append((start_f, dur_f, int(midi_val), tuple(p for p, _ in phs)))
            cursor_frame = start_f + dur_f

        if not cache_sig_notes:
            raise ValueError("有效时间窗内没有可渲染音符")

        word_phonemes.append([sp_token])
        word_frame_durs.append(_TAIL_OUT_FRAMES)
        word_midis.append(word_midis[-1])
        word_is_rest.append(True)

        # Resolve speaker name & embedding
        chosen_speaker = (
            speaker
            if speaker and (speaker in config.speaker_embeds or speaker in config.speakers)
            else (config.speakers[0] if config.speakers else None)
        )

        # Check bounded LRU WAV cache
        cache_payload = json.dumps(
            {
                "b": bank_id,
                "sig": config.mtime_sig,
                "voc": loaded_vocoder.vocoder_id,
                "spk": chosen_speaker or "",
                "lang": lang,
                "fast": bool(fast_preview),
                "n": cache_sig_notes,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        cache_key = hashlib.sha256(cache_payload).hexdigest()

        with self._cache_lock:
            cached_wav = self._wav_cache.get(cache_key)
            if cached_wav is not None:
                self._wav_cache.move_to_end(cache_key)
                return cached_wav

        # Flatten phoneme-level arrays
        tokens_list: list[int] = []
        lang_ids_list: list[int] = []
        ph_midi_list: list[float] = []
        word_div_list: list[int] = []
        word_dur_list: list[int] = []
        default_lang_id = config.languages_map.get(lang, 0)

        for phs, w_dur, w_midi, is_rest in zip(word_phonemes, word_frame_durs, word_midis, word_is_rest):
            word_div_list.append(len(phs))
            word_dur_list.append(w_dur)
            for ph_name, tid in phs:
                tokens_list.append(tid)
                if is_rest or ph_name in ("SP", "AP", "PAD"):
                    lang_ids_list.append(0)
                else:
                    if "/" in ph_name:
                        pfx = ph_name.split("/", 1)[0].lower()
                        lang_ids_list.append(config.languages_map.get(pfx, default_lang_id))
                    else:
                        lang_ids_list.append(default_lang_id)
                ph_midi_list.append(w_midi)

        num_phonemes = len(tokens_list)
        total_frames = sum(word_frame_durs)

        tokens_arr = np.array([tokens_list], dtype=np.int64)
        languages_arr = np.array([lang_ids_list], dtype=np.int64)
        word_div_arr = np.array([word_div_list], dtype=np.int64)
        word_dur_arr = np.array([word_dur_list], dtype=np.int64)
        ph_midi_arr = np.array([ph_midi_list], dtype=np.float32)
        note_midi_arr = np.array([word_midis], dtype=np.float32)
        note_rest_arr = np.array([word_is_rest], dtype=np.bool_)
        note_dur_arr = np.array([word_frame_durs], dtype=np.int64)

        spk_vec: Optional[Any] = None
        if chosen_speaker and chosen_speaker in config.speaker_embeds:
            spk_vec = config.speaker_embeds[chosen_speaker]
        elif config.speaker_embeds:
            spk_vec = next(iter(config.speaker_embeds.values()))

        # Run acoustic pipeline under bank infer_lock (never holding _session_lock!)
        with loaded_bank.infer_lock:
            mel, f0_hz = self._run_bank_inference(
                loaded_bank=loaded_bank,
                tokens_arr=tokens_arr,
                languages_arr=languages_arr,
                word_div_arr=word_div_arr,
                word_dur_arr=word_dur_arr,
                ph_midi_arr=ph_midi_arr,
                note_midi_arr=note_midi_arr,
                note_rest_arr=note_rest_arr,
                note_dur_arr=note_dur_arr,
                word_phonemes=word_phonemes,
                word_frame_durs=word_frame_durs,
                word_midis=word_midis,
                word_is_rest=word_is_rest,
                spk_vec=spk_vec,
                fast_preview=fast_preview,
            )

        # Convert mel log base if acoustic and vocoder differ
        if config.mel_base != loaded_vocoder.mel_base:
            if config.mel_base == "e" and loaded_vocoder.mel_base == "10":
                mel = mel / np.float32(math.log(10.0))
            elif config.mel_base == "10" and loaded_vocoder.mel_base == "e":
                mel = mel * np.float32(math.log(10.0))

        # Run vocoder under vocoder infer_lock
        with loaded_vocoder.infer_lock:
            waveform = self._run_vocoder_inference(loaded_vocoder, mel, f0_hz)

        # Trim acoustic SP lead-in samples so returned WAV starts exactly at note 0 (t=0s)
        lead_in_samples = _LEAD_IN_FRAMES * loaded_vocoder.hop_size
        if waveform.size > lead_in_samples + loaded_vocoder.hop_size:
            waveform = waveform[lead_in_samples:].copy()
            fade_len = min(waveform.size, max(16, int(loaded_vocoder.sample_rate * 0.002)))
            waveform[:fade_len] *= np.linspace(0.0, 1.0, fade_len, dtype=np.float32)

        wav_bytes = _encode_pcm16_wav(waveform, loaded_vocoder.sample_rate)

        # Store in bounded LRU WAV cache (<= 96 entries and <= 24 MiB) only if bank & vocoder were not evicted
        if len(wav_bytes) <= _MAX_WAV_CACHE_BYTES:
            with self._session_lock:
                still_valid = (
                    self._bank_gen.get(bank_id, 0) == bank_gen_before
                    and self._vocoder_gen.get(loaded_vocoder.vocoder_id, 0) == voc_gen_before
                )
                if still_valid:
                    with self._cache_lock:
                        old = self._wav_cache.pop(cache_key, None)
                        if old is not None:
                            self._wav_cache_bytes = max(0, self._wav_cache_bytes - len(old))
                        self._wav_cache[cache_key] = wav_bytes
                        self._wav_cache_bytes += len(wav_bytes)
                        self._wav_cache.move_to_end(cache_key)
                        self._bank_cache_keys.setdefault(bank_id, set()).add(cache_key)
                        while (
                            len(self._wav_cache) > _MAX_WAV_CACHE_ENTRIES
                            or self._wav_cache_bytes > _MAX_WAV_CACHE_BYTES
                        ):
                            evicted_k, evicted_v = self._wav_cache.popitem(last=False)
                            self._wav_cache_bytes = max(0, self._wav_cache_bytes - len(evicted_v))
                            for key_set in self._bank_cache_keys.values():
                                key_set.discard(evicted_k)

        return wav_bytes

    def _run_linguistic_session(
        self,
        sess: Any,
        *,
        tokens_arr: Any,
        languages_arr: Any,
        word_div_arr: Any,
        word_dur_arr: Any,
        num_phonemes: int,
        num_frames: int,
        hidden_size: int,
    ) -> dict[str, Any]:
        feed: dict[str, Any] = {}
        for inp in sess.get_inputs():
            name = inp.name
            if name == "tokens":
                feed[name] = _adapt_array(tokens_arr, inp)
            elif name in ("languages", "lang_id", "lang"):
                feed[name] = _adapt_array(languages_arr, inp)
            elif name == "word_div":
                feed[name] = _adapt_array(word_div_arr, inp)
            elif name == "word_dur":
                feed[name] = _adapt_array(word_dur_arr, inp)
            else:
                feed[name] = _build_default_tensor(
                    inp,
                    num_phonemes=num_phonemes,
                    num_frames=num_frames,
                    hidden_size=hidden_size,
                )
        out_names = [o.name for o in sess.get_outputs()]
        outputs = sess.run(out_names, feed)
        return dict(zip(out_names, outputs))

    def _run_bank_inference(
        self,
        *,
        loaded_bank: LoadedDiffSingerBank,
        tokens_arr: Any,
        languages_arr: Any,
        word_div_arr: Any,
        word_dur_arr: Any,
        ph_midi_arr: Any,
        note_midi_arr: Any,
        note_rest_arr: Any,
        note_dur_arr: Any,
        word_phonemes: list[list[tuple[str, int]]],
        word_frame_durs: list[int],
        word_midis: list[float],
        word_is_rest: list[bool],
        spk_vec: Optional[Any],
        fast_preview: bool,
    ) -> tuple[Any, Any]:
        import numpy as np

        config = loaded_bank.config
        num_phonemes = int(tokens_arr.shape[1])
        total_frames = int(sum(word_frame_durs))

        # Stage 1: Linguistic encoder + Duration predictor (supports abs and rel modes)
        ling_outputs: dict[str, Any] = {}
        predicted_ph_dur: Optional[Any] = None
        if loaded_bank.linguistic_session is not None:
            try:
                ling_outputs = self._run_linguistic_session(
                    loaded_bank.linguistic_session,
                    tokens_arr=tokens_arr,
                    languages_arr=languages_arr,
                    word_div_arr=word_div_arr,
                    word_dur_arr=word_dur_arr,
                    num_phonemes=num_phonemes,
                    num_frames=total_frames,
                    hidden_size=config.hidden_size,
                )
            except Exception as exc:
                logger.warning("Linguistic ONNX stage failed, falling back to heuristic durations: %s", exc)

        if loaded_bank.dur_session is not None:
            try:
                dur_feed: dict[str, Any] = {}
                for inp in loaded_bank.dur_session.get_inputs():
                    name = inp.name
                    if name in ling_outputs:
                        dur_feed[name] = _adapt_array(ling_outputs[name], inp)
                    elif name == "tokens":
                        dur_feed[name] = _adapt_array(tokens_arr, inp)
                    elif name in ("languages", "lang_id"):
                        dur_feed[name] = _adapt_array(languages_arr, inp)
                    elif name == "word_div":
                        dur_feed[name] = _adapt_array(word_div_arr, inp)
                    elif name == "word_dur":
                        dur_feed[name] = _adapt_array(word_dur_arr, inp)
                    elif name in ("ph_midi", "midi"):
                        dur_feed[name] = _adapt_array(ph_midi_arr, inp)
                    elif name == "spk_embed":
                        vec = spk_vec if spk_vec is not None else np.zeros((config.hidden_size,), dtype=np.float32)
                        dur_feed[name] = _adapt_array(vec, inp, prefer_axis1=num_phonemes)
                    else:
                        dur_feed[name] = _build_default_tensor(
                            inp,
                            num_phonemes=num_phonemes,
                            num_frames=total_frames,
                            hidden_size=config.hidden_size,
                        )
                dur_out_names = [o.name for o in loaded_bank.dur_session.get_outputs()]
                dur_outputs = dict(zip(dur_out_names, loaded_bank.dur_session.run(dur_out_names, dur_feed)))
                raw_dur = dur_outputs.get("ph_dur")
                if raw_dur is None and dur_outputs:
                    raw_dur = next(iter(dur_outputs.values()))
                if raw_dur is not None:
                    predicted_ph_dur = np.asarray(raw_dur, dtype=np.float32).reshape(-1)
            except Exception as exc:
                logger.warning("Duration ONNX stage failed, using heuristic durations: %s", exc)

        durations_list = _allocate_word_durations(
            word_phonemes=word_phonemes,
            word_frame_durs=word_frame_durs,
            config=config,
            predicted_ph_dur=predicted_ph_dur,
        )
        durations_arr = np.array([durations_list], dtype=np.int64)
        total_frames = int(np.sum(durations_arr))

        # Construct smooth frame-level MIDI pitch and F0 (Hz) contour
        midi_curve = np.zeros((total_frames,), dtype=np.float32)
        pos = 0
        for w_dur, w_midi in zip(word_frame_durs, word_midis):
            end = min(total_frames, pos + w_dur)
            midi_curve[pos:end] = w_midi
            pos = end
        if pos < total_frames and word_midis:
            midi_curve[pos:] = word_midis[-1]

        # Gentle 3-frame smoothing at pitch steps for natural portamento
        if total_frames >= 5:
            kernel = np.array([0.2, 0.6, 0.2], dtype=np.float32)
            padded = np.pad(midi_curve, (1, 1), mode="edge")
            midi_curve = np.convolve(padded, kernel, mode="valid").astype(np.float32)

        f0_hz = (440.0 * np.power(2.0, (midi_curve - 69.0) / 12.0)).astype(np.float32)[None, :]
        pitch_midi_2d = midi_curve[None, :]

        # Stage 2: Optional pitch predictor (pitch.onnx)
        if loaded_bank.pitch_session is not None:
            try:
                p_ling = ling_outputs
                if (
                    loaded_bank.pitch_linguistic_session is not None
                    and loaded_bank.pitch_linguistic_session is not loaded_bank.linguistic_session
                ):
                    p_ling = self._run_linguistic_session(
                        loaded_bank.pitch_linguistic_session,
                        tokens_arr=tokens_arr,
                        languages_arr=languages_arr,
                        word_div_arr=word_div_arr,
                        word_dur_arr=word_dur_arr,
                        num_phonemes=num_phonemes,
                        num_frames=total_frames,
                        hidden_size=config.hidden_size,
                    )
                p_steps = 8 if fast_preview else 16
                p_feed: dict[str, Any] = {}
                for inp in loaded_bank.pitch_session.get_inputs():
                    name = inp.name
                    if name in p_ling:
                        p_feed[name] = _adapt_array(p_ling[name], inp)
                    elif name == "tokens":
                        p_feed[name] = _adapt_array(tokens_arr, inp)
                    elif name in ("languages", "lang_id"):
                        p_feed[name] = _adapt_array(languages_arr, inp)
                    elif name in ("ph_dur", "durations"):
                        p_feed[name] = _adapt_array(durations_arr, inp)
                    elif name == "note_midi":
                        p_feed[name] = _adapt_array(note_midi_arr, inp)
                    elif name == "note_rest":
                        p_feed[name] = _adapt_array(note_rest_arr, inp)
                    elif name == "note_dur":
                        p_feed[name] = _adapt_array(note_dur_arr, inp)
                    elif name in ("pitch", "base_pitch"):
                        p_feed[name] = _adapt_array(pitch_midi_2d, inp)
                    elif name == "expr":
                        p_feed[name] = _adapt_array(np.ones((1, total_frames), dtype=np.float32), inp)
                    elif name == "retake":
                        p_feed[name] = _adapt_array(np.ones((1, total_frames), dtype=np.bool_), inp)
                    elif name == "spk_embed":
                        vec = spk_vec if spk_vec is not None else np.zeros((config.hidden_size,), dtype=np.float32)
                        p_feed[name] = _adapt_array(vec, inp, prefer_axis1=total_frames)
                    elif name == "steps":
                        p_feed[name] = _shape_scalar(p_steps, inp)
                    elif name == "speedup":
                        p_feed[name] = _shape_scalar(max(1, config.k_step // p_steps), inp)
                    elif name == "depth":
                        p_feed[name] = _shape_scalar(1.0 if "float" in inp.type.lower() else config.k_step, inp)
                    else:
                        p_feed[name] = _build_default_tensor(
                            inp,
                            num_phonemes=num_phonemes,
                            num_frames=total_frames,
                            hidden_size=config.hidden_size,
                        )
                p_out_names = [o.name for o in loaded_bank.pitch_session.get_outputs()]
                p_outs = dict(zip(p_out_names, loaded_bank.pitch_session.run(p_out_names, p_feed)))
                pred_p = p_outs.get("pitch_pred")
                if pred_p is None and p_outs:
                    pred_p = next(iter(p_outs.values()))
                if pred_p is not None:
                    p_arr = np.asarray(pred_p, dtype=np.float32).reshape(-1)
                    if p_arr.size == total_frames and np.all(np.isfinite(p_arr)):
                        med = float(np.median(p_arr))
                        if -24.0 <= med <= 24.0 and ("pitch" in p_feed or "base_pitch" in p_feed):
                            midi_pred = np.clip(midi_curve + p_arr, 24.0, 108.0)
                            f0_hz = (440.0 * np.power(2.0, (midi_pred - 69.0) / 12.0)).astype(np.float32)[None, :]
                            pitch_midi_2d = midi_pred[None, :]
                        elif 20.0 <= med <= 115.0:
                            midi_pred = np.clip(p_arr, 24.0, 108.0)
                            f0_hz = (440.0 * np.power(2.0, (midi_pred - 69.0) / 12.0)).astype(np.float32)[None, :]
                            pitch_midi_2d = midi_pred[None, :]
                        elif med > 115.0:
                            f0_hz = np.clip(p_arr, 50.0, 2200.0).astype(np.float32)[None, :]
            except Exception as exc:
                logger.warning("Pitch ONNX stage failed, falling back to note pitch contour: %s", exc)

        # Stage 3: Optional variance predictor (variance.onnx)
        variance_curves: dict[str, Any] = {}
        if loaded_bank.variance_session is not None:
            try:
                v_ling = ling_outputs
                if (
                    loaded_bank.variance_linguistic_session is not None
                    and loaded_bank.variance_linguistic_session is not loaded_bank.linguistic_session
                ):
                    v_ling = self._run_linguistic_session(
                        loaded_bank.variance_linguistic_session,
                        tokens_arr=tokens_arr,
                        languages_arr=languages_arr,
                        word_div_arr=word_div_arr,
                        word_dur_arr=word_dur_arr,
                        num_phonemes=num_phonemes,
                        num_frames=total_frames,
                        hidden_size=config.hidden_size,
                    )
                v_steps = 8 if fast_preview else 16
                v_feed: dict[str, Any] = {}
                for inp in loaded_bank.variance_session.get_inputs():
                    name = inp.name
                    if name in v_ling:
                        v_feed[name] = _adapt_array(v_ling[name], inp)
                    elif name == "tokens":
                        v_feed[name] = _adapt_array(tokens_arr, inp)
                    elif name in ("languages", "lang_id"):
                        v_feed[name] = _adapt_array(languages_arr, inp)
                    elif name in ("ph_dur", "durations"):
                        v_feed[name] = _adapt_array(durations_arr, inp)
                    elif name == "pitch":
                        v_feed[name] = _adapt_array(pitch_midi_2d, inp)
                    elif name == "f0":
                        v_feed[name] = _adapt_array(f0_hz, inp)
                    elif name == "retake":
                        rank = len(inp.shape or ())
                        if rank == 3:
                            ch = inp.shape[-1] if isinstance(inp.shape[-1], int) and inp.shape[-1] > 0 else 4
                            v_feed[name] = np.ones((1, total_frames, ch), dtype=np.bool_)
                        else:
                            v_feed[name] = _adapt_array(np.ones((1, total_frames), dtype=np.bool_), inp)
                    elif name == "spk_embed":
                        vec = spk_vec if spk_vec is not None else np.zeros((config.hidden_size,), dtype=np.float32)
                        v_feed[name] = _adapt_array(vec, inp, prefer_axis1=total_frames)
                    elif name == "steps":
                        v_feed[name] = _shape_scalar(v_steps, inp)
                    elif name == "speedup":
                        v_feed[name] = _shape_scalar(max(1, config.k_step // v_steps), inp)
                    elif name == "depth":
                        v_feed[name] = _shape_scalar(1.0 if "float" in inp.type.lower() else config.k_step, inp)
                    else:
                        v_feed[name] = _build_default_tensor(
                            inp,
                            num_phonemes=num_phonemes,
                            num_frames=total_frames,
                            hidden_size=config.hidden_size,
                        )
                v_out_names = [o.name for o in loaded_bank.variance_session.get_outputs()]
                v_outs = dict(zip(v_out_names, loaded_bank.variance_session.run(v_out_names, v_feed)))
                for key in ("energy", "breathiness", "voicing", "tension"):
                    val = v_outs.get(f"{key}_pred")
                    if val is None:
                        val = v_outs.get(key)
                    if val is not None:
                        arr = np.asarray(val, dtype=np.float32)
                        if np.all(np.isfinite(arr)):
                            variance_curves[key] = arr.reshape(1, -1)
            except Exception as exc:
                logger.warning("Variance ONNX stage failed, using neutral expression curves: %s", exc)

        # Stage 4: Acoustic model (acoustic.onnx)
        steps_val = 8 if fast_preview else 20
        depth_ratio = min(config.max_depth, 0.7 if fast_preview else config.max_depth)
        if config.use_shallow_diffusion:
            depth_ratio = min(depth_ratio, config.max_depth)
        depth_steps_int = max(1, int(round(config.k_step * depth_ratio)))
        # Ensure speedup cleanly divides depth_steps_int for discrete diffusion schedulers
        target_speedup = max(1, depth_steps_int // steps_val)
        while target_speedup > 1 and (depth_steps_int % target_speedup) != 0:
            target_speedup -= 1

        zeros_t = np.zeros((1, total_frames), dtype=np.float32)
        ones_t = np.ones((1, total_frames), dtype=np.float32)

        ac_feed: dict[str, Any] = {}
        for inp in loaded_bank.acoustic_session.get_inputs():
            name = inp.name
            if name == "tokens":
                ac_feed[name] = _adapt_array(tokens_arr, inp)
            elif name in ("languages", "lang_id"):
                ac_feed[name] = _adapt_array(languages_arr, inp)
            elif name in ("durations", "ph_dur"):
                ac_feed[name] = _adapt_array(durations_arr, inp)
            elif name == "f0":
                ac_feed[name] = _adapt_array(f0_hz, inp)
            elif name == "pitch":
                ac_feed[name] = _adapt_array(pitch_midi_2d, inp)
            elif name == "spk_embed":
                vec = spk_vec if spk_vec is not None else np.zeros((config.hidden_size,), dtype=np.float32)
                ac_feed[name] = _adapt_array(vec, inp, prefer_axis1=total_frames)
            elif name == "gender":
                ac_feed[name] = _adapt_array(zeros_t, inp)
            elif name == "velocity":
                ac_feed[name] = _adapt_array(ones_t, inp)
            elif name in ("energy", "breathiness", "voicing", "tension"):
                curve = variance_curves.get(name, zeros_t)
                if curve.shape[-1] != total_frames:
                    curve = zeros_t
                ac_feed[name] = _adapt_array(curve, inp)
            elif name == "steps":
                ac_feed[name] = _shape_scalar(steps_val, inp)
            elif name == "depth":
                if "float" in inp.type.lower() or "double" in inp.type.lower():
                    ac_feed[name] = _shape_scalar(float(depth_ratio), inp)
                else:
                    ac_feed[name] = _shape_scalar(depth_steps_int, inp)
            elif name == "speedup":
                ac_feed[name] = _shape_scalar(target_speedup, inp)
            elif name in ling_outputs:
                ac_feed[name] = _adapt_array(ling_outputs[name], inp)
            else:
                ac_feed[name] = _build_default_tensor(
                    inp,
                    num_phonemes=num_phonemes,
                    num_frames=total_frames,
                    hidden_size=config.hidden_size,
                )

        ac_out_names = [o.name for o in loaded_bank.acoustic_session.get_outputs()]
        ac_outs = dict(zip(ac_out_names, loaded_bank.acoustic_session.run(ac_out_names, ac_feed)))
        mel_raw = ac_outs.get("mel")
        if mel_raw is None and ac_outs:
            mel_raw = next(iter(ac_outs.values()))
        if mel_raw is None:
            raise RuntimeError("声学模型未返回梅尔频谱输出")

        mel = np.asarray(mel_raw, dtype=np.float32)
        if mel.ndim == 2:
            mel = mel[None, :, :]
        if mel.ndim == 3 and mel.shape[1] == config.num_mel_bins and mel.shape[2] != config.num_mel_bins:
            mel = np.transpose(mel, (0, 2, 1))
        mel = np.nan_to_num(mel, nan=0.0, posinf=0.0, neginf=0.0)

        # Align f0_hz frame length with mel frame length in case acoustic model padded/trimmed
        mel_frames = int(mel.shape[1])
        if f0_hz.shape[1] > mel_frames:
            f0_hz = f0_hz[:, :mel_frames]
        elif f0_hz.shape[1] < mel_frames:
            pad_n = mel_frames - f0_hz.shape[1]
            f0_hz = np.pad(f0_hz, ((0, 0), (0, pad_n)), mode="edge")

        return np.ascontiguousarray(mel, dtype=np.float32), np.ascontiguousarray(f0_hz, dtype=np.float32)

    def _run_vocoder_inference(self, loaded_vocoder: LoadedVocoder, mel: Any, f0_hz: Any) -> Any:
        import numpy as np

        voc_feed: dict[str, Any] = {}
        num_frames = int(mel.shape[1])
        num_mels = int(mel.shape[2])

        for inp in loaded_vocoder.session.get_inputs():
            name = inp.name
            if name in ("mel", "mels", "x"):
                exp_shape = inp.shape or []
                arr = mel
                if (
                    len(exp_shape) == 3
                    and isinstance(exp_shape[1], int)
                    and exp_shape[1] == num_mels
                    and arr.shape[1] != num_mels
                ):
                    arr = np.transpose(arr, (0, 2, 1))
                voc_feed[name] = _adapt_array(arr, inp)
            elif name == "f0":
                voc_feed[name] = _adapt_array(f0_hz, inp)
            else:
                voc_feed[name] = _build_default_tensor(
                    inp,
                    num_phonemes=num_frames,
                    num_frames=num_frames,
                    hidden_size=num_mels,
                )

        out_names = [o.name for o in loaded_vocoder.session.get_outputs()]
        outputs = loaded_vocoder.session.run(out_names, voc_feed)
        if not outputs:
            raise RuntimeError("声码器未返回波形输出")
        wav = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
        return wav


diffsinger_engine = DiffSingerEngine()
voicebank_manager.set_bank_changed_callback(diffsinger_engine.evict_bank)
