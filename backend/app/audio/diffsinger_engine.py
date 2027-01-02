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
import weakref
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional

import yaml

from app.audio.compute_config import get_compute_config, gpu_worker
from app.audio.diffsinger_catalog import (
    DEFAULT_VOCODER_ID,
    normalize_lang_code,
    validate_bank_id,
    voicebank_manager,
)
from app.audio.expression_curves import (
    CURVE_CHANNEL_SPECS,
    apply_vocal_expression_dsp,
    compute_absolute_pitch_blend_mask,
    compute_params_signature,
    evaluate_control_points,
    evaluate_freehand_curve,
    evaluate_vibrato_cents,
    has_active_expression,
)
from app.core.models import NoteItem, TempoPoint, TrackParams
from app.core.runtime_paths import _is_reparse_or_symlink
from app.i18n import t
from app.japanese.multilang import _CJK_CHAR_RE as _ZH_CJK_RE, normalize_chinese_pinyin
from app.japanese.phonemes import KANA_TO_ROMAJI, katakana_to_hiragana

logger = logging.getLogger("utatan.diffsinger_engine")

_MAX_RENDER_SECONDS = 75.0
_MAX_NOTES = 600
_MAX_TICK = 10**9
_HEAD_FRAMES = 8
_LEAD_IN_FRAMES = _HEAD_FRAMES  # OpenUtau DiffSingerUtils.headFrames = 8
_TAIL_OUT_FRAMES = 8  # OpenUtau DiffSingerUtils.tailFrames = 8
_DSDUR_PADDING_MS = 500.0  # OpenUtau DiffSingerBasePhonemizer 500ms lead SP padding for dsdur
_MIN_REST_SP_FRAMES = 12
_MAX_SESSION_BANKS = 2
_MAX_SESSION_VOCODERS = 2
_MAX_WAV_CACHE_ENTRIES = 96
_MAX_WAV_CACHE_BYTES = 24 * 1024 * 1024  # 24 MiB
_MAX_STAGE13_CACHE_ENTRIES = 64
_MAX_STAGE13_CACHE_BYTES = 64 * 1024 * 1024  # 64 MiB
_MAX_VARIANCE_CACHE_ENTRIES = 64
_MAX_RETAKE_CACHE_ENTRIES = 256
_MAX_PREVIEW_CURVE_POINTS = 6000
_DEFAULT_PREVIEW_STEP_TICKS = 15
_MAX_TEXT_FILE_BYTES = 2 * 1024 * 1024  # 2 MiB bounded text read
_MAX_YAML_FILE_BYTES = 4 * 1024 * 1024  # 4 MiB bounded YAML read
_MAX_DSDICT_FILE_BYTES = 36 * 1024 * 1024  # 36 MiB streaming dsdict ceiling
_SUPPORTED_DSDICT_LANGS = frozenset({"zh", "ja", "en"})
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

_MEL_10_TO_E = 2.3025851
_MEL_E_TO_10 = 0.43429448
_REST_PHONEME_NAMES = frozenset({"SP", "sp", "pau", "sil", "PAD", "<pad>"})
_AP_PHONEME_NAMES = frozenset({"AP", "ap", "br", "BR"})
_CROSS_LANG_PREFIX_RE = re.compile(r"^([a-zA-Z]{2,3})/(.+)$")

# Mandarin pinyin initials ordered longest-first
_ZH_INITIALS = (
    "zh", "ch", "sh",
    "b", "p", "m", "f", "d", "t", "n", "l",
    "g", "k", "h", "j", "q", "x", "r", "z", "c", "s", "y", "w",
)
_ZH_APICAL_I0_INITIALS = frozenset({"z", "c", "s"})
_ZH_APICAL_IR_INITIALS = frozenset({"zh", "ch", "sh", "r"})
_ZH_APICAL_I_INITIALS = _ZH_APICAL_I0_INITIALS | _ZH_APICAL_IR_INITIALS
_ZH_VOWEL_FINALS = {
    "a", "o", "e", "i", "u", "v", "ai", "ei", "ao", "ou", "an", "en", "ang", "eng", "ong",
    "ia", "ie", "iao", "iu", "iou", "ian", "in", "iang", "ing", "iong",
    "ua", "uo", "uai", "ui", "uei", "uan", "un", "uen", "uang", "ueng",
    "ve", "ue", "van", "vn", "er", "ir", "i0", "ii", "iii", "E",
    "yu", "yue", "yuan", "yun",
}

# Vocab-adaptive OpenCPOP / OpenUtau candidate decompositions for zero-initial & glide syllables
_ZH_SPECIAL_SYLLABLE_CANDIDATES: dict[str, tuple[tuple[str, ...], ...]] = {
    "yi": (("y", "i"), ("i",)),
    "yin": (("y", "in"), ("in",), ("y", "i", "n")),
    "ying": (("y", "ing"), ("ing",), ("y", "i", "ng")),
    "wu": (("w", "u"), ("u",)),
    "yu": (("y", "v"), ("v",), ("yu",), ("y", "u")),
    "yue": (("y", "ve"), ("ve",), ("y", "E"), ("y", "ue"), ("y", "ie"), ("y", "v", "e"), ("y", "e")),
    "yuan": (("y", "van"), ("van",), ("y", "uan"), ("y", "v", "an"), ("y", "an")),
    "yun": (("y", "vn"), ("vn",), ("y", "un"), ("y", "v", "n"), ("y", "in")),
    "ya": (("y", "a"), ("y", "ia"), ("ia",), ("i", "a")),
    "ye": (("y", "E"), ("y", "e"), ("y", "ie"), ("ie",), ("E",), ("i", "e")),
    "yao": (("y", "ao"), ("y", "iao"), ("iao",), ("i", "ao")),
    "you": (("y", "ou"), ("y", "iu"), ("y", "iou"), ("iu",), ("iou",), ("i", "ou")),
    "yan": (("y", "an"), ("y", "ian"), ("ian",), ("i", "an")),
    "yang": (("y", "ang"), ("y", "iang"), ("iang",), ("i", "ang")),
    "yong": (("y", "ong"), ("y", "iong"), ("iong",), ("i", "ong")),
    "wa": (("w", "a"), ("w", "ua"), ("ua",), ("u", "a")),
    "wo": (("w", "o"), ("w", "uo"), ("uo",), ("u", "o")),
    "wai": (("w", "ai"), ("w", "uai"), ("uai",), ("u", "ai")),
    "wei": (("w", "ei"), ("w", "ui"), ("w", "uei"), ("ui",), ("uei",), ("u", "ei")),
    "wan": (("w", "an"), ("w", "uan"), ("uan",), ("u", "an")),
    "wen": (("w", "en"), ("w", "un"), ("w", "uen"), ("un",), ("uen",), ("u", "en")),
    "wang": (("w", "ang"), ("w", "uang"), ("uang",), ("u", "ang")),
    "weng": (("w", "eng"), ("w", "ong"), ("ueng",), ("eng",)),
}

# Japanese Hepburn romaji consonants ordered longest-first
_JA_CONSONANTS = (
    "ky", "gy", "sh", "ch", "ts", "ty", "dy", "ny", "hy", "by", "py", "my", "ry", "fy", "vy",
    "kw", "gw", "sw", "zw",
    "k", "g", "s", "z", "j", "t", "d", "n", "h", "f", "b", "p", "m", "y", "r", "w", "v",
)
_JA_VOWELS = {"a", "i", "u", "e", "o"}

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
    "S": ("sh", "s"),
    "J": ("ny", "n"),
    "C": ("hy", "h"),
    "tS": ("ch", "q"),
    "dZ": ("j", "zh"),
    "N": ("n", "ng"),
    "v": ("u", "yu", "y"),
    "ve": ("ue", "ie", "e", "v"),
    "van": ("uan", "ian", "an", "v"),
    "vn": ("un", "in", "v"),
    "iu": ("iou", "ou", "u"),
    "iou": ("iu", "ou", "u"),
    "ui": ("uei", "ei", "i"),
    "uei": ("ui", "ei", "i"),
    "un": ("uen", "en", "u"),
    "uen": ("un", "en", "u"),
    "ir": ("i", "i0", "e"),
    "i0": ("i", "ir", "e"),
    "ii": ("i0", "i", "ir"),
    "iii": ("ir", "i", "i0"),
    "E": ("e", "ie", "eh"),
    "u": ("M", "uw", "o"),
    "M": ("u", "uw"),
    "a": ("aa", "ah", "ae"),
    "e": ("eh", "ey", "a"),
    "i": ("iy", "ih", "a"),
    "o": ("ow", "ao", "a"),
}


def _parse_mel_base(raw_val: Any) -> str:
    """Parse OpenUtau mel_base ('10' or 'e'); OpenUtau defaults both acoustic and vocoder to '10'."""
    if raw_val is None or isinstance(raw_val, bool):
        return "10"
    low = str(raw_val).strip().lower()
    if not low:
        return "10"
    if low in ("e", "ln", "loge"):
        return "e"
    return "10"


def _parse_max_depth(raw_val: Any, use_continuous_acceleration: bool) -> float:
    """Scale and clamp max_depth strictly following OpenUtau DiffSingerConfig.cs."""
    if isinstance(raw_val, bool) or raw_val is None:
        return 1.0
    try:
        raw = float(raw_val)
    except (TypeError, ValueError, OverflowError):
        return 1.0
    if not math.isfinite(raw):
        return 1.0
    if raw <= 0.0:
        return 0.01
    if use_continuous_acceleration:
        scaled = raw
    else:
        scaled = (raw / 1000.0) if raw > 1.0 else raw
    return max(0.01, min(1.0, scaled))


# Dedicated GPU session registry strictly owned (created/executed/destroyed) on gpu_worker
_GPU_SESSIONS: dict[int, Any] = {}
_GPU_SESSION_NEXT_ID: int = 1
_GPU_FALLBACK_LOCK = threading.Lock()
_GPU_FALLBACK_PATHS: set[str] = set()


def _build_dml_sentinel_onnx() -> bytes:
    """Build a minimal 65-byte valid ONNX Identity model (IR v8, opset 15) in memory."""
    def _vi(n: int) -> bytes:
        out = bytearray()
        while True:
            b = n & 0x7F
            n >>= 7
            if n:
                out.append(b | 0x80)
            else:
                out.append(b)
                return bytes(out)

    def _fld_i(num: int, v: int) -> bytes:
        return _vi((num << 3) | 0) + _vi(v)

    def _fld_b(num: int, b: bytes) -> bytes:
        return _vi((num << 3) | 2) + _vi(len(b)) + b

    dim1 = _fld_i(1, 1)
    shape1 = _fld_b(1, dim1)
    tensor_t = _fld_i(1, 1) + _fld_b(2, shape1)
    type_p = _fld_b(1, tensor_t)
    vi_x = _fld_b(1, b"x") + _fld_b(2, type_p)
    vi_y = _fld_b(1, b"y") + _fld_b(2, type_p)
    node = _fld_b(1, b"x") + _fld_b(2, b"y") + _fld_b(4, b"Identity")
    graph = _fld_b(1, node) + _fld_b(2, b"s") + _fld_b(11, vi_x) + _fld_b(12, vi_y)
    opset = _fld_b(1, b"") + _fld_i(2, 15)
    return _fld_i(1, 8) + _fld_b(7, graph) + _fld_b(8, opset)


_DML_SENTINEL_ONNX_BYTES: bytes = _build_dml_sentinel_onnx()
_DML_SENTINEL_SESSION: Any = None


def _refresh_dml_sentinel_on_worker() -> None:
    """Keep a tiny DML sentinel newer than all live sessions to avoid ORT-DML 1.24.4 teardown UAF.

    Destroying the most recently created DmlExecutionProvider session triggers a 0xc0000005
    access violation on subsequent runs of older live sessions in onnxruntime-directml 1.24.4.
    """
    global _DML_SENTINEL_SESSION
    try:
        import onnxruntime as ort

        if not str(getattr(ort.InferenceSession, "__module__", "")).startswith("onnxruntime"):
            return
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        opts.enable_mem_pattern = False
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
        opts.log_severity_level = 3
        new_sentinel = ort.InferenceSession(
            _DML_SENTINEL_ONNX_BYTES,
            sess_options=opts,
            providers=["DmlExecutionProvider", "CPUExecutionProvider"],
        )
        old_sentinel = _DML_SENTINEL_SESSION
        _DML_SENTINEL_SESSION = new_sentinel
        del old_sentinel
    except Exception as exc:
        logger.debug("DML sentinel refresh skipped: %s", exc)


class _DmlSessionClosedError(RuntimeError):
    """Internal sentinel raised when a remote GPU session handle has already been released."""


def _create_remote_gpu_session_on_worker(
    model_path_str: str,
    gpu_provider: str,
) -> tuple[int, list[str], list[Any], list[Any]]:
    global _GPU_SESSION_NEXT_ID
    import onnxruntime as ort

    gpu_opts = ort.SessionOptions()
    # Keep internal ORT threads at 1 on GPU worker to avoid competing DXGI command submissions.
    gpu_opts.intra_op_num_threads = 1
    gpu_opts.inter_op_num_threads = 1
    gpu_opts.log_severity_level = 3
    if gpu_provider == "DmlExecutionProvider":
        # Required for DirectML stability on dynamic-shape DiffSinger graphs;
        # ORT_ENABLE_BASIC avoids aggressive Conv/layout fusions that trigger 80070057 / driver faults.
        gpu_opts.enable_mem_pattern = False
        gpu_opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        gpu_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    try:
        sess = ort.InferenceSession(
            model_path_str,
            sess_options=gpu_opts,
            providers=[gpu_provider, "CPUExecutionProvider"],
        )
        hid = _GPU_SESSION_NEXT_ID
        _GPU_SESSION_NEXT_ID += 1
        _GPU_SESSIONS[hid] = sess
        return hid, list(sess.get_providers()), list(sess.get_inputs()), list(sess.get_outputs())
    finally:
        if gpu_provider == "DmlExecutionProvider" and _GPU_SESSIONS:
            _refresh_dml_sentinel_on_worker()


def _run_remote_gpu_session_on_worker(
    hid: int,
    output_names: Any,
    input_feed: Any,
    run_options: Any = None,
) -> Any:
    sess = _GPU_SESSIONS.get(hid)
    if sess is None:
        raise _DmlSessionClosedError("GPU session handle closed")
    return sess.run(output_names, input_feed, run_options)


def _destroy_remote_gpu_session_on_worker(hid: int) -> None:
    global _DML_SENTINEL_SESSION
    sess = _GPU_SESSIONS.pop(hid, None)
    del sess
    if not _GPU_SESSIONS and _DML_SENTINEL_SESSION is not None:
        _DML_SENTINEL_SESSION = None


def _create_cpu_ort_session(model_path: Path, cpu_threads: int) -> Any:
    import onnxruntime as ort

    cpu_opts = ort.SessionOptions()
    cpu_opts.intra_op_num_threads = max(1, int(cpu_threads))
    cpu_opts.inter_op_num_threads = 1
    cpu_opts.log_severity_level = 3
    return ort.InferenceSession(
        str(model_path),
        sess_options=cpu_opts,
        providers=["CPUExecutionProvider"],
    )


class _RemoteGpuOrtSession:
    """Thread-safe proxy binding a GPU ONNX session to gpu_worker with automatic CPU fallback."""

    def __init__(
        self,
        hid: int,
        providers: list[str],
        inputs: list[Any],
        outputs: list[Any],
        model_path: Path,
        cpu_threads: int,
    ) -> None:
        self._hid = hid
        self._providers = list(providers)
        self._inputs = list(inputs)
        self._outputs = list(outputs)
        self._model_path = model_path
        self._cpu_threads = max(1, int(cpu_threads))
        self._cpu_session: Any = None
        self._fallback_lock = threading.Lock()
        self._finalizer = weakref.finalize(
            self,
            gpu_worker.submit_nowait,
            lambda h=hid: _destroy_remote_gpu_session_on_worker(h),
        )

    def _ensure_cpu_fallback(self) -> Any:
        with self._fallback_lock:
            if self._cpu_session is None:
                resolved = str(self._model_path.resolve())
                with _GPU_FALLBACK_LOCK:
                    _GPU_FALLBACK_PATHS.add(resolved)
                if self._finalizer.alive:
                    self._finalizer()
                self._cpu_session = _create_cpu_ort_session(self._model_path, self._cpu_threads)
            return self._cpu_session

    def run(self, output_names: Any, input_feed: Any, run_options: Any = None) -> Any:
        cpu_sess = self._cpu_session
        if cpu_sess is not None:
            return cpu_sess.run(output_names, input_feed, run_options)
        try:
            return gpu_worker.submit(
                lambda: _run_remote_gpu_session_on_worker(
                    self._hid, output_names, input_feed, run_options
                )
            )
        except _DmlSessionClosedError:
            return self._ensure_cpu_fallback().run(output_names, input_feed, run_options)
        except Exception as exc:
            # Note: ONNX Runtime DML on localized Windows may even raise UnicodeDecodeError on HRESULT messages.
            logger.warning(
                "GPU inference failed for %s (%s); automatically falling back to CPU",
                self._model_path.name,
                type(exc).__name__,
            )
            return self._ensure_cpu_fallback().run(output_names, input_feed, run_options)

    def get_inputs(self) -> list[Any]:
        return self._inputs

    def get_outputs(self) -> list[Any]:
        return self._outputs

    def get_providers(self) -> list[str]:
        cpu_sess = self._cpu_session
        if cpu_sess is not None:
            return list(cpu_sess.get_providers())
        return list(self._providers)


def _select_gpu_provider(avail: list[str]) -> Optional[str]:
    for cand in ("DmlExecutionProvider", "CUDAExecutionProvider", "ROCMExecutionProvider", "CoreMLExecutionProvider"):
        if cand in avail:
            return cand
    return None


def get_onnx_runtime_info() -> dict[str, Any]:
    """Return ONNX Runtime availability, local execution providers, and active compute target."""
    cfg = get_compute_config()
    mode = cfg["mode"]
    try:
        import numpy as _np  # noqa: F401
        import onnxruntime as ort

        raw = [str(p) for p in ort.get_available_providers()]
        avail = [p for p in raw if p not in _EXCLUDED_ORT_PROVIDERS]
        order_rank = {name: idx for idx, name in enumerate(_PREFERRED_ORT_ORDER)}
        avail.sort(key=lambda name: (order_rank.get(name, len(_PREFERRED_ORT_ORDER)), name))
        gpu_provider = _select_gpu_provider(avail)
        gpu_available = gpu_provider is not None

        if mode != "cpu" and gpu_provider is not None:
            selected = [gpu_provider, "CPUExecutionProvider"]
            active_device = "gpu"
            active_provider = gpu_provider
        else:
            selected = ["CPUExecutionProvider"]
            active_device = "cpu"
            active_provider = "CPUExecutionProvider"

        return {
            "onnx_ready": True,
            "onnx_providers": avail,
            "selected_providers": selected,
            "mode": mode,
            "gpu_available": gpu_available,
            "active_device": active_device,
            "active_provider": active_provider,
            "cpu_threads": cfg["cpu_threads"],
            "effective_cpu_threads": cfg["effective_cpu_threads"],
            "cpu_count": cfg["cpu_count"],
        }
    except Exception:
        return {
            "onnx_ready": False,
            "onnx_providers": [],
            "selected_providers": [],
            "mode": mode,
            "gpu_available": False,
            "active_device": "cpu",
            "active_provider": "",
            "cpu_threads": cfg["cpu_threads"],
            "effective_cpu_threads": cfg["effective_cpu_threads"],
            "cpu_count": cfg["cpu_count"],
        }


def _create_ort_session(model_path: Path) -> Any:
    """Create an ONNX Runtime session honoring shared compute device & thread config."""
    import onnxruntime as ort

    cfg = get_compute_config()
    mode = cfg["mode"]
    threads = int(cfg["effective_cpu_threads"])

    raw_avail = [str(p) for p in ort.get_available_providers()]
    avail = [p for p in raw_avail if p not in _EXCLUDED_ORT_PROVIDERS]
    gpu_provider = _select_gpu_provider(avail)

    resolved_key = str(model_path.resolve())
    with _GPU_FALLBACK_LOCK:
        is_blacklisted = resolved_key in _GPU_FALLBACK_PATHS

    if mode != "cpu" and gpu_provider is not None and not is_blacklisted:
        try:
            hid, active_provs, ins, outs = gpu_worker.submit(
                lambda: _create_remote_gpu_session_on_worker(str(model_path), gpu_provider)
            )
            if active_provs and active_provs[0] == gpu_provider:
                return _RemoteGpuOrtSession(hid, active_provs, ins, outs, model_path, threads)
            gpu_worker.submit_nowait(lambda h=hid: _destroy_remote_gpu_session_on_worker(h))
        except Exception as exc:
            logger.info("%s session init fell back to CPU for %s: %s", gpu_provider, model_path.name, exc)

    return _create_cpu_ort_session(model_path, threads)


def _safe_resolve_inside(base_dir: Path, rel_path: str, bank_root: Path) -> Optional[Path]:
    if not isinstance(rel_path, str) or not rel_path.strip():
        return None
    raw_stripped = rel_path.strip()
    if "\x00" in raw_stripped:
        logger.warning("Rejected voicebank config path containing NUL byte")
        return None
    cleaned = raw_stripped.replace("\\", "/")
    # Reject absolute paths, UNC paths (\\host\share or //host/share), and drive prefixes BEFORE .resolve()
    # so Windows never issues outbound SMB probes on attacker-controlled config paths.
    if (
        cleaned.startswith("/")
        or cleaned.startswith("//")
        or ":" in cleaned
        or Path(raw_stripped).is_absolute()
        or Path(cleaned).is_absolute()
    ):
        logger.warning("Rejected absolute/UNC/drive-prefixed voicebank config path: %s", rel_path)
        return None

    bank_resolved = bank_root.resolve()
    base_resolved = base_dir.resolve()
    try:
        base_resolved.relative_to(bank_resolved)
    except ValueError:
        logger.warning("Rejected voicebank config base_dir outside bank_root")
        return None

    # Pre-check each segment along the relative path chain for symlinks / reparse points before .resolve()
    cur = base_resolved
    for part in cleaned.split("/"):
        if not part or part == ".":
            continue
        if part == "..":
            cur = cur.parent
            try:
                cur.relative_to(bank_resolved)
            except ValueError:
                logger.warning("Rejected out-of-bounds voicebank config path: %s", rel_path)
                return None
            if _is_reparse_or_symlink(cur):
                logger.warning("Rejected symlink/reparse segment in voicebank config path: %s", rel_path)
                return None
            continue
        cur = cur / part
        if not os.path.lexists(cur) or _is_reparse_or_symlink(cur):
            return None

    cand = cur.resolve()
    try:
        cand.relative_to(bank_resolved)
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


def _parse_dsdict_yaml(
    path: Path,
) -> tuple[dict[str, list[str]], set[str], set[str], dict[str, str], dict[str, str]]:
    """Safe PyYAML fallback parser for complex dsdict*.yaml files strictly within _MAX_YAML_FILE_BYTES."""
    data = _read_yaml(path)
    entries: dict[str, list[str]] = {}
    vowels: set[str] = set()
    glides: set[str] = set()
    symbol_types: dict[str, str] = {}
    replacements: dict[str, str] = {}
    ph_intern: dict[str, str] = {}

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
                ph_list = [ph_intern.setdefault(s, s) for p in phs if (s := str(p).strip())]
            elif isinstance(phs, str):
                ph_list = [ph_intern.setdefault(p, p) for p in phs.strip().split() if p]
            else:
                continue
            if ph_list:
                entries[grapheme.lower()] = ph_list
    elif isinstance(raw_entries, dict):
        for k, v in raw_entries.items():
            grapheme = str(k).strip()
            if not grapheme:
                continue
            if isinstance(v, list):
                ph_list = [ph_intern.setdefault(s, s) for p in v if (s := str(p).strip())]
            elif isinstance(v, str):
                ph_list = [ph_intern.setdefault(p, p) for p in v.strip().split() if p]
            else:
                continue
            if ph_list:
                entries[grapheme.lower()] = ph_list

    raw_symbols = data.get("symbols")
    if isinstance(raw_symbols, list):
        for sym in raw_symbols:
            if not isinstance(sym, dict):
                continue
            name = str(sym.get("symbol", "")).strip()
            stype = str(sym.get("type", "")).strip().lower()
            if not name or not stype:
                continue
            symbol_types[name] = stype
            if "/" in name:
                symbol_types.setdefault(name.split("/", 1)[1], stype)
            if stype in ("vowel", "nucleus"):
                vowels.add(name)
                if "/" in name:
                    vowels.add(name.split("/", 1)[1])
            elif stype in ("glide", "semivowel"):
                glides.add(name)
                if "/" in name:
                    glides.add(name.split("/", 1)[1])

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

    return entries, vowels, glides, symbol_types, replacements


_QUOTE_OPEN_PREV = frozenset((" ", "\t", ":", "-", "[", "{", ","))


def _check_yaml_alias_line(line: str) -> None:
    """Immediately raise _YamlAliasError if an unquoted YAML anchor (&name) or alias (*name) appears."""
    in_single = False
    in_double = False
    n = len(line)
    i = 0
    while i < n:
        ch = line[i]
        if in_double:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                if i + 1 < n and line[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
        else:
            if ch == '"' and (i == 0 or line[i - 1] in _QUOTE_OPEN_PREV):
                in_double = True
            elif ch == "'" and (i == 0 or line[i - 1] in _QUOTE_OPEN_PREV):
                in_single = True
            elif ch == "#" and (i == 0 or line[i - 1] in (" ", "\t")):
                return
            elif ch in ("&", "*"):
                prev_ok = i == 0 or line[i - 1] in _QUOTE_OPEN_PREV
                next_ok = i + 1 < n and line[i + 1] not in (" ", "\t", "\r", "\n", ",", "]", "}", "[", "{")
                if prev_ok and next_ok:
                    raise _YamlAliasError("YAML aliases are forbidden")
        i += 1


def _unquote_yaml_scalar(raw: str) -> Optional[str]:
    """Decode a single-line YAML scalar; returns None on complex/multi-line syntax requiring fallback."""
    s = raw.strip()
    if not s:
        return ""
    ch0 = s[0]
    if ch0 == '"':
        n = len(s)
        i = 1
        out_chars: list[str] = []
        has_esc = False
        while i < n:
            ch = s[i]
            if ch == "\\":
                if not has_esc:
                    out_chars.append(s[1:i])
                    has_esc = True
                if i + 1 >= n:
                    return None
                nxt = s[i + 1]
                if nxt == '"':
                    out_chars.append('"')
                    i += 2
                elif nxt == "\\":
                    out_chars.append("\\")
                    i += 2
                elif nxt == "/":
                    out_chars.append("/")
                    i += 2
                elif nxt == "n":
                    out_chars.append("\n")
                    i += 2
                elif nxt == "r":
                    out_chars.append("\r")
                    i += 2
                elif nxt == "t":
                    out_chars.append("\t")
                    i += 2
                elif nxt == "u" and i + 6 <= n:
                    try:
                        out_chars.append(chr(int(s[i + 2 : i + 6], 16)))
                        i += 6
                    except ValueError:
                        return None
                else:
                    return None
            elif ch == '"':
                rest = s[i + 1 :].lstrip(" \t")
                if rest and not rest.startswith("#"):
                    return None
                return "".join(out_chars) if has_esc else s[1:i]
            else:
                if has_esc:
                    out_chars.append(ch)
                i += 1
        return None
    if ch0 == "'":
        n = len(s)
        i = 1
        parts: list[str] = []
        seg_start = 1
        while i < n:
            if s[i] == "'":
                if i + 1 < n and s[i + 1] == "'":
                    parts.append(s[seg_start : i + 1])
                    i += 2
                    seg_start = i
                    continue
                rest = s[i + 1 :].lstrip(" \t")
                if rest and not rest.startswith("#"):
                    return None
                if not parts:
                    return s[1:i]
                parts.append(s[seg_start:i])
                return "".join(parts)
            i += 1
        return None
    if ch0 in ("|", ">", "!", "?", "%", "@", "`", "{", "["):
        return None
    if "#" in s:
        idx = s.find("#")
        while idx != -1:
            if idx == 0 or s[idx - 1] in (" ", "\t"):
                s = s[:idx].rstrip()
                break
            idx = s.find("#", idx + 1)
    return s


def _split_yaml_kv(text: str) -> Optional[tuple[str, str]]:
    """Split a single-line YAML mapping entry into (raw_key, raw_val) outside quotes."""
    in_single = False
    in_double = False
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if in_double:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
        else:
            if ch == '"' and (i == 0 or text[i - 1] in _QUOTE_OPEN_PREV):
                in_double = True
            elif ch == "'" and (i == 0 or text[i - 1] in _QUOTE_OPEN_PREV):
                in_single = True
            elif ch == "#" and (i == 0 or text[i - 1] in (" ", "\t")):
                return None
            elif ch == ":":
                if (
                    i + 1 == n
                    or text[i + 1] in (" ", "\t")
                    or (i > 0 and text[i - 1] in ('"', "'"))
                ):
                    return text[:i], text[i + 1 :]
        i += 1
    return None


def _parse_flow_list(raw: str, ph_intern: dict[str, str]) -> Optional[list[str]]:
    """Parse a single-line YAML flow sequence like [zh/n, zh/i]; returns None on complex/unclosed syntax."""
    s = raw.strip()
    if not s.startswith("["):
        return None
    n = len(s)
    in_single = False
    in_double = False
    close_idx = -1
    i = 1
    while i < n:
        ch = s[i]
        if in_double:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                if i + 1 < n and s[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
        else:
            if ch == '"' and (i == 0 or s[i - 1] in _QUOTE_OPEN_PREV):
                in_double = True
            elif ch == "'" and (i == 0 or s[i - 1] in _QUOTE_OPEN_PREV):
                in_single = True
            elif ch in ("[", "{"):
                return None
            elif ch == "]":
                close_idx = i
                break
        i += 1
    if close_idx == -1:
        return None
    rest = s[close_idx + 1 :].lstrip(" \t")
    if rest and not rest.startswith("#"):
        return None

    inner = s[1:close_idx].strip()
    if not inner:
        return []

    out: list[str] = []
    start = 0
    in_single = False
    in_double = False
    m = len(inner)
    j = 0
    while j <= m:
        if j < m:
            ch = inner[j]
            if in_double:
                if ch == "\\":
                    j += 2
                    continue
                if ch == '"':
                    in_double = False
                j += 1
                continue
            if in_single:
                if ch == "'":
                    if j + 1 < m and inner[j + 1] == "'":
                        j += 2
                        continue
                    in_single = False
                j += 1
                continue
            if ch == '"' and (j == 0 or inner[j - 1] in _QUOTE_OPEN_PREV):
                in_double = True
                j += 1
                continue
            if ch == "'" and (j == 0 or inner[j - 1] in _QUOTE_OPEN_PREV):
                in_single = True
                j += 1
                continue
            if ch != ",":
                j += 1
                continue
        tok = _unquote_yaml_scalar(inner[start:j])
        if tok is None:
            return None
        tok = tok.strip()
        if tok:
            out.append(ph_intern.setdefault(tok, tok))
        start = j + 1
        j += 1
    return out


def _parse_flow_mapping(raw: str, ph_intern: dict[str, str]) -> Optional[dict[str, Any]]:
    """Parse a single-line YAML flow mapping like {grapheme: ni, phonemes: [zh/n, zh/i]}."""
    s = raw.strip()
    if not s.startswith("{"):
        return None
    n = len(s)
    in_single = False
    in_double = False
    bracket_depth = 0
    close_idx = -1
    i = 1
    while i < n:
        ch = s[i]
        if in_double:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                if i + 1 < n and s[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
        else:
            if ch == '"' and (i == 0 or s[i - 1] in _QUOTE_OPEN_PREV):
                in_double = True
            elif ch == "'" and (i == 0 or s[i - 1] in _QUOTE_OPEN_PREV):
                in_single = True
            elif ch == "{":
                return None
            elif ch == "[":
                bracket_depth += 1
            elif ch == "]":
                bracket_depth -= 1
                if bracket_depth < 0:
                    return None
            elif ch == "}" and bracket_depth == 0:
                close_idx = i
                break
        i += 1
    if close_idx == -1 or bracket_depth != 0:
        return None
    rest = s[close_idx + 1 :].lstrip(" \t")
    if rest and not rest.startswith("#"):
        return None

    inner = s[1:close_idx].strip()
    if not inner:
        return {}

    result: dict[str, Any] = {}
    start = 0
    in_single = False
    in_double = False
    bracket_depth = 0
    m = len(inner)
    j = 0
    while j <= m:
        if j < m:
            ch = inner[j]
            if in_double:
                if ch == "\\":
                    j += 2
                    continue
                if ch == '"':
                    in_double = False
                j += 1
                continue
            if in_single:
                if ch == "'":
                    if j + 1 < m and inner[j + 1] == "'":
                        j += 2
                        continue
                    in_single = False
                j += 1
                continue
            if ch == '"' and (j == 0 or inner[j - 1] in _QUOTE_OPEN_PREV):
                in_double = True
                j += 1
                continue
            if ch == "'" and (j == 0 or inner[j - 1] in _QUOTE_OPEN_PREV):
                in_single = True
                j += 1
                continue
            if ch == "[":
                bracket_depth += 1
                j += 1
                continue
            if ch == "]":
                bracket_depth -= 1
                j += 1
                continue
            if ch != "," or bracket_depth != 0:
                j += 1
                continue

        seg = inner[start:j].strip()
        if seg:
            kv = _split_yaml_kv(seg)
            if kv is None:
                return None
            k = _unquote_yaml_scalar(kv[0])
            if k is None:
                return None
            k = k.strip()
            rv = kv[1].strip()
            if rv.startswith("["):
                v: Any = _parse_flow_list(rv, ph_intern)
                if v is None:
                    return None
            else:
                v = _unquote_yaml_scalar(rv)
                if v is None:
                    return None
            result[k] = v
        start = j + 1
        j += 1
    return result


_MAX_MULTILINE_FLOW_LINES = 32
_MAX_MULTILINE_FLOW_CHARS = 4096
_YAML_SPECIAL_LEAD_CHARS = frozenset({'"', "'", "{", "[", "|", ">", "!", "?", "%", "@", "`", " ", "\t"})


def _strip_yaml_comment_outside_quotes(text: str) -> str:
    """Strip a trailing YAML comment (# preceded by whitespace or at index 0) outside quotes."""
    if "#" not in text:
        return text.strip()
    in_single = False
    in_double = False
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if in_double:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
        else:
            if ch == '"' and (i == 0 or text[i - 1] in _QUOTE_OPEN_PREV):
                in_double = True
            elif ch == "'" and (i == 0 or text[i - 1] in _QUOTE_OPEN_PREV):
                in_single = True
            elif ch == "#" and (i == 0 or text[i - 1] in (" ", "\t")):
                return text[:i].strip()
        i += 1
    return text.strip()


def _is_open_multiline_flow_list(text: str) -> bool:
    """Return True if text starts an unclosed flat YAML flow list '[' with no nested '['/'{' or closing ']'."""
    s = _strip_yaml_comment_outside_quotes(text)
    if not s.startswith("["):
        return False
    in_single = False
    in_double = False
    n = len(s)
    i = 1
    while i < n:
        ch = s[i]
        if in_double:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                if i + 1 < n and s[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
        else:
            if ch == '"' and (i == 0 or s[i - 1] in _QUOTE_OPEN_PREV):
                in_double = True
            elif ch == "'" and (i == 0 or s[i - 1] in _QUOTE_OPEN_PREV):
                in_single = True
            elif ch in ("[", "{", "]"):
                return False
        i += 1
    return not in_single and not in_double


def _parse_dsdict_fast(
    path: Path,
) -> tuple[dict[str, list[str]], set[str], set[str], dict[str, str], dict[str, str]]:
    """Streaming high-speed state-machine parser for OpenUtau dsdict*.yaml up to 36 MiB.

    Supports block list, inline/wrapped flow list, single-line flow dict, and mapping formats for
    symbols/entries/replacements. Uses C-level str.split batching on canonical entry chunks while
    preserving exact byte-offset fallback to the line state machine. Immediately raises
    _YamlAliasError on YAML anchors (&) or aliases (*), and safely falls back to _NoAliasSafeLoader
    (strictly <= _MAX_YAML_FILE_BYTES) on unknown complex YAML syntax.
    """
    if not path.is_file() or _is_reparse_or_symlink(path):
        return {}, set(), set(), {}, {}
    try:
        file_size = path.stat().st_size
    except OSError:
        return {}, set(), set(), {}, {}
    if file_size > _MAX_DSDICT_FILE_BYTES:
        logger.warning("Skipping oversized dsdict (> %d bytes): %s", _MAX_DSDICT_FILE_BYTES, path.name)
        return {}, set(), set(), {}, {}

    entries: dict[str, list[str]] = {}
    vowels: set[str] = set()
    glides: set[str] = set()
    symbol_types: dict[str, str] = {}
    replacements: dict[str, str] = {}
    ph_intern: dict[str, str] = {}
    intern_ph = ph_intern.setdefault

    section: Optional[str] = None  # "symbols" | "entries" | "replacements"
    mode: Optional[str] = None  # "list" | "map"
    item_indent = -1

    # Learned C-speed batch specs for canonical entries (block or inline flow list)
    # block_spec = (lead_g, sep_g, sep_p, sep_item, sep_spaces)
    # inline_spec = (lead_g, sep_g, sep_p_inline)
    block_spec: Optional[tuple[str, str, str, str, int]] = None
    inline_spec: Optional[tuple[str, str, str]] = None
    entry_style_hint = 0  # 1 = block, 2 = inline

    cur_grapheme: Optional[str] = None
    cur_phonemes: list[str] = []
    in_phonemes_list = False
    phonemes_key_indent = -1
    cur_ph_item_indent = -1
    in_flow_list = False
    flow_list_buf: list[str] = []
    flow_list_chars = 0

    cur_sym: Optional[str] = None
    cur_sym_type: Optional[str] = None

    cur_repl_from: Optional[str] = None
    cur_repl_to: Optional[str] = None

    def _commit_entry(grapheme: Optional[str], phs: list[str]) -> None:
        if grapheme and phs:
            entries[grapheme.lower()] = phs

    def _commit_symbol(name: Optional[str], stype_raw: Optional[str]) -> None:
        if not name or not stype_raw:
            return
        stype = stype_raw.lower()
        symbol_types[name] = stype
        if "/" in name:
            symbol_types.setdefault(name.split("/", 1)[1], stype)
        if stype in ("vowel", "nucleus"):
            vowels.add(name)
            if "/" in name:
                vowels.add(name.split("/", 1)[1])
        elif stype in ("glide", "semivowel"):
            glides.add(name)
            if "/" in name:
                glides.add(name.split("/", 1)[1])

    def _commit_repl(src: Optional[str], dst: Optional[str]) -> None:
        if src and dst:
            replacements[src] = dst

    def _flush_current() -> None:
        nonlocal cur_grapheme, cur_phonemes, in_phonemes_list, phonemes_key_indent, cur_ph_item_indent
        nonlocal in_flow_list, flow_list_buf, flow_list_chars
        nonlocal cur_sym, cur_sym_type, cur_repl_from, cur_repl_to
        if section == "entries":
            _commit_entry(cur_grapheme, cur_phonemes)
            cur_grapheme = None
            cur_phonemes = []
            in_phonemes_list = False
            phonemes_key_indent = -1
            cur_ph_item_indent = -1
            in_flow_list = False
            flow_list_buf = []
            flow_list_chars = 0
        elif section == "symbols":
            _commit_symbol(cur_sym, cur_sym_type)
            cur_sym = None
            cur_sym_type = None
        elif section == "replacements":
            _commit_repl(cur_repl_from, cur_repl_to)
            cur_repl_from = None
            cur_repl_to = None

    def _start_or_parse_flow_list(v: str) -> bool:
        nonlocal cur_phonemes, in_flow_list, flow_list_buf, flow_list_chars
        parsed = _parse_flow_list(v, ph_intern)
        if parsed is not None:
            cur_phonemes = parsed
            return True
        if _is_open_multiline_flow_list(v):
            clean_v = _strip_yaml_comment_outside_quotes(v)
            if len(clean_v) > _MAX_MULTILINE_FLOW_CHARS:
                return False
            in_flow_list = True
            flow_list_buf = [clean_v]
            flow_list_chars = len(clean_v)
            cur_phonemes = []
            return True
        return False

    def _apply_entry_kv(key: str, val_raw: str, key_indent: int) -> bool:
        nonlocal cur_grapheme, cur_phonemes, in_phonemes_list, phonemes_key_indent, cur_ph_item_indent
        nonlocal inline_spec, entry_style_hint
        v = val_raw.strip()
        if key == "grapheme":
            in_phonemes_list = False
            if v and v[0] not in _YAML_SPECIAL_LEAD_CHARS and "#" not in v:
                cur_grapheme = v
            else:
                dec = _unquote_yaml_scalar(v)
                if dec is None:
                    return False
                cur_grapheme = dec.strip()
            return True
        if key == "phonemes":
            if not v or v.startswith("#"):
                in_phonemes_list = True
                phonemes_key_indent = key_indent
                cur_ph_item_indent = -1
                cur_phonemes = []
                return True
            in_phonemes_list = False
            if v.startswith("["):
                if inline_spec is None and mode == "list" and item_indent >= 0:
                    lead_g = (" " * item_indent) + "- grapheme: "
                    inline_spec = (lead_g, "\n" + lead_g, "\n" + (" " * key_indent) + "phonemes: [")
                    entry_style_hint = 2
                return _start_or_parse_flow_list(v)
            dec = _unquote_yaml_scalar(v)
            if dec is None:
                return False
            cur_phonemes = [intern_ph(p, p) for p in dec.split() if p]
            return True
        in_phonemes_list = False
        if not v or v.startswith("#") or v[0] in ("{", "[", "|", ">", "!", "?"):
            return False
        return _unquote_yaml_scalar(v) is not None

    def _apply_symbol_kv(key: str, val_raw: str) -> bool:
        nonlocal cur_sym, cur_sym_type
        v = val_raw.strip()
        if not v or v.startswith("#"):
            return key in ("symbol", "type")
        dec = _unquote_yaml_scalar(v)
        if dec is None:
            return False
        dec = dec.strip()
        if key == "symbol":
            cur_sym = dec
        elif key == "type":
            cur_sym_type = dec
        return True

    def _apply_repl_kv(key: str, val_raw: str) -> bool:
        nonlocal cur_repl_from, cur_repl_to
        v = val_raw.strip()
        if not v or v.startswith("#"):
            return key in ("from", "to")
        dec = _unquote_yaml_scalar(v)
        if dec is None:
            return False
        dec = dec.strip()
        if key == "from":
            cur_repl_from = dec
        elif key == "to":
            cur_repl_to = dec
        return True

    needs_fallback = False
    first_chunk = True
    bytes_read = 0
    special_leads = _YAML_SPECIAL_LEAD_CHARS

    try:
        with path.open("rb") as fh:
            carry = b""
            eof = False
            while not eof:
                chunk = fh.read(512 * 1024)
                if not chunk:
                    eof = True
                    if not carry:
                        break
                    block_text = carry.decode("utf-8", errors="replace")
                    if not block_text.endswith("\n"):
                        block_text += "\n"
                    carry = b""
                else:
                    bytes_read += len(chunk)
                    if bytes_read > _MAX_DSDICT_FILE_BYTES:
                        logger.warning(
                            "Aborted oversized streaming dsdict (> %d bytes): %s",
                            _MAX_DSDICT_FILE_BYTES,
                            path.name,
                        )
                        return {}, set(), set(), {}, {}
                    data = carry + chunk
                    last_nl = data.rfind(b"\n")
                    if last_nl == -1:
                        carry = data
                        continue
                    block_text = data[: last_nl + 1].decode("utf-8", errors="replace")
                    carry = data[last_nl + 1 :]

                if first_chunk:
                    first_chunk = False
                    if block_text.startswith("\ufeff"):
                        block_text = block_text[1:]
                if "\r" in block_text:
                    block_text = block_text.replace("\r", "")

                # Chunk-level C-speed alias/anchor scan before any batch or line state-machine runs
                if "&" in block_text or "*" in block_text:
                    for ln in block_text.split("\n"):
                        if "&" in ln or "*" in ln:
                            _check_yaml_alias_line(ln)

                if needs_fallback:
                    continue

                pos = 0
                block_len = len(block_text)
                while pos < block_len:
                    # High-speed C str.split batch path for canonical OpenUtau entries lists
                    if section == "entries" and mode == "list" and not in_flow_list and entry_style_hint:
                        if entry_style_hint == 1 and block_spec is not None and block_text.startswith(block_spec[0], pos):
                            lead_g, sep_g, sep_p, sep_item, sep_spaces = block_spec
                            if cur_grapheme is not None or in_phonemes_list:
                                _commit_entry(cur_grapheme, cur_phonemes)
                                cur_grapheme = None
                                cur_phonemes = []
                                in_phonemes_list = False
                                phonemes_key_indent = -1
                                cur_ph_item_indent = -1
                            batch_end = block_len if eof else (block_text.rfind(sep_g, pos) + 1)
                            if batch_end > pos + len(lead_g):
                                region = block_text[pos + len(lead_g) : batch_end - 1]
                                sep_g_len = len(sep_g)
                                cur_pos = pos
                                # Pre-check region once for rare chars so clean 512 KiB chunks skip per-item scans
                                region_clean = (
                                    '"' not in region
                                    and "#" not in region
                                    and "\t" not in region
                                    and "{" not in region
                                    and "[" not in region
                                    and "|" not in region
                                    and ">" not in region
                                    and "!" not in region
                                    and "?" not in region
                                    and "%" not in region
                                    and "@" not in region
                                    and "`" not in region
                                )
                                for item in region.split(sep_g):
                                    g_raw, sep_ok, p_raw = item.partition(sep_p)
                                    if (
                                        not sep_ok
                                        or not g_raw
                                        or "\n" in g_raw
                                        or g_raw[0] in special_leads
                                        or (not region_clean and ("#" in g_raw or "\t" in g_raw))
                                    ):
                                        break
                                    raw_list = p_raw.split(sep_item)
                                    n_sub = len(raw_list) - 1
                                    if p_raw.count("\n") != n_sub:
                                        break
                                    if "'" in p_raw or (
                                        not region_clean
                                        and (
                                            '"' in p_raw
                                            or "#" in p_raw
                                            or "\t" in p_raw
                                            or "{" in p_raw
                                            or "[" in p_raw
                                            or "|" in p_raw
                                            or ">" in p_raw
                                            or "!" in p_raw
                                            or "?" in p_raw
                                            or "%" in p_raw
                                            or "@" in p_raw
                                            or "`" in p_raw
                                        )
                                    ):
                                        break
                                    if p_raw.count(" ") != n_sub * sep_spaces:
                                        raw_list = [tok.strip() for tok in raw_list if tok.strip()]
                                        if not raw_list:
                                            break
                                    entries[g_raw.rstrip(" ").lower()] = raw_list
                                    cur_pos += sep_g_len + len(item)
                                if cur_pos > pos:
                                    pos = cur_pos
                                    if pos >= block_len:
                                        break
                        elif entry_style_hint == 2 and inline_spec is not None and block_text.startswith(inline_spec[0], pos):
                            lead_g, sep_g, sep_p_in = inline_spec
                            if cur_grapheme is not None or in_phonemes_list:
                                _commit_entry(cur_grapheme, cur_phonemes)
                                cur_grapheme = None
                                cur_phonemes = []
                                in_phonemes_list = False
                                phonemes_key_indent = -1
                                cur_ph_item_indent = -1
                            batch_end = block_len if eof else (block_text.rfind(sep_g, pos) + 1)
                            if batch_end > pos + len(lead_g):
                                region = block_text[pos + len(lead_g) : batch_end - 1]
                                sep_g_len = len(sep_g)
                                cur_pos = pos
                                region_clean = (
                                    '"' not in region
                                    and "#" not in region
                                    and "\t" not in region
                                    and "{" not in region
                                    and "|" not in region
                                    and ">" not in region
                                    and "!" not in region
                                    and "?" not in region
                                    and "%" not in region
                                    and "@" not in region
                                    and "`" not in region
                                )
                                for item in region.split(sep_g):
                                    g_raw, sep_ok, p_raw = item.partition(sep_p_in)
                                    if (
                                        not sep_ok
                                        or not g_raw
                                        or "\n" in g_raw
                                        or g_raw[0] in special_leads
                                        or (not region_clean and ("#" in g_raw or "\t" in g_raw))
                                    ):
                                        break
                                    p_trim = p_raw.rstrip(" ")
                                    if not p_trim.endswith("]"):
                                        break
                                    inner = p_trim[:-1]
                                    if (
                                        "]" in inner
                                        or "[" in inner
                                        or "'" in inner
                                        or (
                                            not region_clean
                                            and (
                                                '"' in inner
                                                or "#" in inner
                                                or "\t" in inner
                                                or "{" in inner
                                                or "|" in inner
                                                or ">" in inner
                                                or "!" in inner
                                                or "?" in inner
                                                or "%" in inner
                                                or "@" in inner
                                                or "`" in inner
                                            )
                                        )
                                    ):
                                        break
                                    if "\n" not in inner:
                                        if not inner:
                                            cur_pos += sep_g_len + len(item)
                                            continue
                                        if (
                                            inner.count(", ") == inner.count(",")
                                            and inner.count(" ") == inner.count(",")
                                            and not inner.endswith(", ")
                                        ):
                                            phs = inner.split(", ")
                                        else:
                                            phs = [t for p in inner.split(",") if (t := p.strip())]
                                    else:
                                        if inner.count("\n") > 16:
                                            break
                                        # Ensure every wrapped newline follows a comma separator
                                        lines_in = inner.split("\n")
                                        if any(not ln.rstrip(" ").endswith(",") for ln in lines_in[:-1]):
                                            break
                                        phs = [t for p in inner.split(",") if (t := p.strip())]
                                    if phs:
                                        entries[g_raw.rstrip(" ").lower()] = phs
                                    cur_pos += sep_g_len + len(item)
                                if cur_pos > pos:
                                    pos = cur_pos
                                    if pos >= block_len:
                                        break

                    nl_idx = block_text.find("\n", pos)
                    if nl_idx == -1:
                        raw_line = block_text[pos:]
                        pos = block_len
                    else:
                        raw_line = block_text[pos:nl_idx]
                        pos = nl_idx + 1

                    if not raw_line:
                        continue

                    stripped = raw_line.lstrip(" ")
                    if not stripped or stripped[0] == "#":
                        continue
                    if stripped[0] == "\t":
                        needs_fallback = True
                        break

                    indent = len(raw_line) - len(stripped)

                    # Continuation line of a bounded multi-line flow list (e.g. 80-col wrapped phonemes: [...])
                    if in_flow_list:
                        clean_ln = _strip_yaml_comment_outside_quotes(stripped)
                        if not clean_ln:
                            continue
                        if (
                            len(flow_list_buf) >= _MAX_MULTILINE_FLOW_LINES
                            or flow_list_chars + len(clean_ln) > _MAX_MULTILINE_FLOW_CHARS
                        ):
                            needs_fallback = True
                            break
                        if indent == 0 and not clean_ln.startswith("]"):
                            needs_fallback = True
                            break
                        flow_list_buf.append(clean_ln)
                        flow_list_chars += len(clean_ln)
                        joined = " ".join(flow_list_buf)
                        if "]" in clean_ln:
                            parsed = _parse_flow_list(joined, ph_intern)
                            if parsed is not None:
                                cur_phonemes = parsed
                                in_flow_list = False
                                flow_list_buf = []
                                flow_list_chars = 0
                                continue
                            if not _is_open_multiline_flow_list(joined):
                                needs_fallback = True
                                break
                        elif not _is_open_multiline_flow_list(joined):
                            needs_fallback = True
                            break
                        continue

                    # Phoneme block sequence item inside entries
                    if (
                        in_phonemes_list
                        and indent >= phonemes_key_indent
                        and stripped.startswith("- ")
                        and not (mode == "list" and indent == item_indent)
                    ):
                        if cur_ph_item_indent == -1:
                            cur_ph_item_indent = indent
                            if block_spec is None and mode == "list" and item_indent >= 0:
                                lead_g = (" " * item_indent) + "- grapheme: "
                                sep_i = "\n" + (" " * indent) + "- "
                                sep_p = "\n" + (" " * phonemes_key_indent) + "phonemes:" + sep_i
                                block_spec = (lead_g, "\n" + lead_g, sep_p, sep_i, sep_i.count(" "))
                                entry_style_hint = 1
                        ph_raw = stripped[2:].strip()
                        if ph_raw and ph_raw[0] not in special_leads and "#" not in ph_raw:
                            cur_phonemes.append(intern_ph(ph_raw, ph_raw))
                        else:
                            dec_ph = _unquote_yaml_scalar(ph_raw)
                            if dec_ph is None:
                                needs_fallback = True
                                break
                            dec_ph = dec_ph.strip()
                            if dec_ph:
                                cur_phonemes.append(intern_ph(dec_ph, dec_ph))
                        continue

                    # Block list entry item inside entries
                    if section == "entries" and mode == "list" and indent == item_indent and (stripped.startswith("- ") or stripped == "-"):
                        _commit_entry(cur_grapheme, cur_phonemes)
                        cur_grapheme = None
                        cur_phonemes = []
                        in_phonemes_list = False
                        phonemes_key_indent = -1
                        cur_ph_item_indent = -1
                        if stripped == "-":
                            continue
                        after = stripped[2:].lstrip(" ")
                        if not after or after[0] == "#":
                            continue
                        if after.startswith("grapheme:"):
                            val = after[9:].strip()
                            if val and val[0] not in special_leads and "#" not in val:
                                cur_grapheme = val
                            else:
                                dec = _unquote_yaml_scalar(val)
                                if dec is None:
                                    needs_fallback = True
                                    break
                                cur_grapheme = dec.strip()
                            continue
                        if after[0] == "{":
                            flow = _parse_flow_mapping(after, ph_intern)
                            if flow is None:
                                needs_fallback = True
                                break
                            g_val = str(flow.get("grapheme", "")).strip()
                            p_val = flow.get("phonemes")
                            if isinstance(p_val, list):
                                p_list = [intern_ph(s, s) for p in p_val if (s := str(p).strip())]
                            elif isinstance(p_val, str):
                                p_list = [intern_ph(p, p) for p in p_val.split() if p]
                            else:
                                p_list = []
                            _commit_entry(g_val, p_list)
                            continue
                        kv = _split_yaml_kv(after)
                        if kv is None:
                            needs_fallback = True
                            break
                        key_s = _unquote_yaml_scalar(kv[0])
                        if key_s is None or not _apply_entry_kv(key_s.strip(), kv[1], indent + 2):
                            needs_fallback = True
                            break
                        continue

                    # Entry property lines (phonemes: / grapheme:)
                    if section == "entries" and mode == "list" and indent > item_indent:
                        if stripped == "phonemes:":
                            in_phonemes_list = True
                            phonemes_key_indent = indent
                            cur_ph_item_indent = -1
                            cur_phonemes = []
                            continue
                        if stripped.startswith("phonemes:"):
                            if not _apply_entry_kv("phonemes", stripped[9:], indent):
                                needs_fallback = True
                                break
                            continue
                        if stripped.startswith("grapheme:"):
                            if not _apply_entry_kv("grapheme", stripped[9:], indent):
                                needs_fallback = True
                                break
                            continue
                        kv = _split_yaml_kv(stripped)
                        if kv is None:
                            needs_fallback = True
                            break
                        key_s = _unquote_yaml_scalar(kv[0])
                        if key_s is None or not _apply_entry_kv(key_s.strip(), kv[1], indent):
                            needs_fallback = True
                            break
                        continue

                    # Top-level lines (indent == 0, excluding sequence items belonging to current section)
                    is_seq_dash = stripped.startswith("- ") or stripped == "-"
                    if indent == 0 and not is_seq_dash:
                        if stripped in ("---", "..."):
                            _flush_current()
                            section = None
                            mode = None
                            item_indent = -1
                            continue
                        _flush_current()
                        section = None
                        mode = None
                        item_indent = -1

                        kv = _split_yaml_kv(stripped)
                        if kv is None:
                            needs_fallback = True
                            break
                        top_key = _unquote_yaml_scalar(kv[0])
                        if top_key is None:
                            needs_fallback = True
                            break
                        top_key = top_key.strip()
                        rest_v = kv[1].strip()
                        if rest_v.startswith("#"):
                            rest_v = ""
                        if top_key in ("symbols", "entries", "replacements"):
                            if not rest_v:
                                section = top_key
                                mode = None
                                item_indent = -1
                            elif rest_v in ("[]", "{}"):
                                section = None
                            else:
                                needs_fallback = True
                                break
                        else:
                            if not rest_v or rest_v[0] in ("{", "[", "|", ">", "!", "?") or _unquote_yaml_scalar(rest_v) is None:
                                needs_fallback = True
                                break
                        continue

                    if section is None:
                        needs_fallback = True
                        break

                    # Determine list vs map mode from the first child line of the active section
                    if mode is None:
                        if is_seq_dash:
                            mode = "list"
                            item_indent = indent
                        elif indent > 0 and section in ("entries", "replacements"):
                            mode = "map"
                            item_indent = indent
                        else:
                            needs_fallback = True
                            break

                    # First list item of entries (just transitioned mode -> "list")
                    if section == "entries" and mode == "list":
                        if indent == item_indent and is_seq_dash:
                            _commit_entry(cur_grapheme, cur_phonemes)
                            cur_grapheme = None
                            cur_phonemes = []
                            in_phonemes_list = False
                            phonemes_key_indent = -1
                            cur_ph_item_indent = -1
                            if stripped == "-":
                                continue
                            after = stripped[2:].lstrip(" ")
                            if not after or after[0] == "#":
                                continue
                            if after[0] == "{":
                                flow = _parse_flow_mapping(after, ph_intern)
                                if flow is None:
                                    needs_fallback = True
                                    break
                                g_val = str(flow.get("grapheme", "")).strip()
                                p_val = flow.get("phonemes")
                                if isinstance(p_val, list):
                                    p_list = [intern_ph(s, s) for p in p_val if (s := str(p).strip())]
                                elif isinstance(p_val, str):
                                    p_list = [intern_ph(p, p) for p in p_val.split() if p]
                                else:
                                    p_list = []
                                _commit_entry(g_val, p_list)
                                continue
                            kv = _split_yaml_kv(after)
                            if kv is None:
                                needs_fallback = True
                                break
                            key_s = _unquote_yaml_scalar(kv[0])
                            if key_s is None or not _apply_entry_kv(key_s.strip(), kv[1], indent + 2):
                                needs_fallback = True
                                break
                        else:
                            needs_fallback = True
                            break
                        continue

                    # Mapping mode for entries: grapheme -> [ph1, ph2] | "ph1 ph2" | block list
                    if section == "entries" and mode == "map":
                        if indent == item_indent and not is_seq_dash:
                            _commit_entry(cur_grapheme, cur_phonemes)
                            cur_grapheme = None
                            cur_phonemes = []
                            in_phonemes_list = False
                            phonemes_key_indent = -1
                            cur_ph_item_indent = -1
                            kv = _split_yaml_kv(stripped)
                            if kv is None:
                                needs_fallback = True
                                break
                            g_dec = _unquote_yaml_scalar(kv[0])
                            if g_dec is None:
                                needs_fallback = True
                                break
                            cur_grapheme = g_dec.strip()
                            rv = kv[1].strip()
                            if not rv or rv.startswith("#"):
                                in_phonemes_list = True
                                phonemes_key_indent = indent
                            elif rv.startswith("["):
                                if not _start_or_parse_flow_list(rv):
                                    needs_fallback = True
                                    break
                            else:
                                dec_v = _unquote_yaml_scalar(rv)
                                if dec_v is None:
                                    needs_fallback = True
                                    break
                                cur_phonemes = [intern_ph(p, p) for p in dec_v.split() if p]
                        else:
                            needs_fallback = True
                            break
                        continue

                    # Symbols section (list mode: block or single-line flow dict)
                    if section == "symbols" and mode == "list":
                        if indent == item_indent and is_seq_dash:
                            _commit_symbol(cur_sym, cur_sym_type)
                            cur_sym = None
                            cur_sym_type = None
                            if stripped == "-":
                                continue
                            after = stripped[2:].lstrip(" ")
                            if not after or after[0] == "#":
                                continue
                            if after[0] == "{":
                                flow = _parse_flow_mapping(after, ph_intern)
                                if flow is None:
                                    needs_fallback = True
                                    break
                                _commit_symbol(
                                    str(flow.get("symbol", "")).strip(),
                                    str(flow.get("type", "")).strip(),
                                )
                                continue
                            kv = _split_yaml_kv(after)
                            if kv is None:
                                needs_fallback = True
                                break
                            key_s = _unquote_yaml_scalar(kv[0])
                            if key_s is None or not _apply_symbol_kv(key_s.strip(), kv[1]):
                                needs_fallback = True
                                break
                        elif indent > item_indent and not is_seq_dash:
                            kv = _split_yaml_kv(stripped)
                            if kv is None:
                                needs_fallback = True
                                break
                            key_s = _unquote_yaml_scalar(kv[0])
                            if key_s is None or not _apply_symbol_kv(key_s.strip(), kv[1]):
                                needs_fallback = True
                                break
                        else:
                            needs_fallback = True
                            break
                        continue

                    # Replacements section (list mode or map mode)
                    if section == "replacements":
                        if mode == "list":
                            if indent == item_indent and is_seq_dash:
                                _commit_repl(cur_repl_from, cur_repl_to)
                                cur_repl_from = None
                                cur_repl_to = None
                                if stripped == "-":
                                    continue
                                after = stripped[2:].lstrip(" ")
                                if not after or after[0] == "#":
                                    continue
                                if after[0] == "{":
                                    flow = _parse_flow_mapping(after, ph_intern)
                                    if flow is None:
                                        needs_fallback = True
                                        break
                                    _commit_repl(
                                        str(flow.get("from", "")).strip(),
                                        str(flow.get("to", "")).strip(),
                                    )
                                    continue
                                kv = _split_yaml_kv(after)
                                if kv is None:
                                    needs_fallback = True
                                    break
                                key_s = _unquote_yaml_scalar(kv[0])
                                if key_s is None or not _apply_repl_kv(key_s.strip(), kv[1]):
                                    needs_fallback = True
                                    break
                            elif indent > item_indent and not is_seq_dash:
                                kv = _split_yaml_kv(stripped)
                                if kv is None:
                                    needs_fallback = True
                                    break
                                key_s = _unquote_yaml_scalar(kv[0])
                                if key_s is None or not _apply_repl_kv(key_s.strip(), kv[1]):
                                    needs_fallback = True
                                    break
                            else:
                                needs_fallback = True
                                break
                        elif mode == "map" and indent == item_indent and not is_seq_dash:
                            kv = _split_yaml_kv(stripped)
                            if kv is None:
                                needs_fallback = True
                                break
                            k_dec = _unquote_yaml_scalar(kv[0])
                            v_dec = _unquote_yaml_scalar(kv[1])
                            if k_dec is None or v_dec is None:
                                needs_fallback = True
                                break
                            _commit_repl(k_dec.strip(), v_dec.strip())
                        else:
                            needs_fallback = True
                            break
                        continue

                if needs_fallback and file_size <= _MAX_YAML_FILE_BYTES:
                    break
    except _YamlAliasError:
        raise
    except OSError:
        return {}, set(), set(), {}, {}

    if in_flow_list:
        needs_fallback = True

    if needs_fallback:
        if file_size <= _MAX_YAML_FILE_BYTES:
            return _parse_dsdict_yaml(path)
        logger.warning(
            "Skipping unsupported complex YAML structure in oversized dsdict (> %d bytes): %s",
            _MAX_YAML_FILE_BYTES,
            path.name,
        )
        return {}, set(), set(), {}, {}

    _flush_current()
    return entries, vowels, glides, symbol_types, replacements


def _parse_dsdict(
    path: Path,
) -> tuple[dict[str, list[str]], set[str], set[str], dict[str, str], dict[str, str]]:
    """Parse an OpenUtau dsdict*.yaml into (entries, vowel_symbols, glide_symbols, symbol_types, replacements)."""
    return _parse_dsdict_fast(path)


def _read_embed_file(fpath: Path) -> Optional[Any]:
    """Read a single bounded float32 .emb or .npy speaker embedding file safely."""
    import numpy as np

    if not fpath.is_file() or _is_reparse_or_symlink(fpath):
        return None
    suffix = fpath.suffix.lower()
    if suffix == ".emb":
        try:
            if fpath.stat().st_size > _MAX_EMB_BYTES:
                return None
            with fpath.open("rb") as fh:
                raw = fh.read(_MAX_EMB_BYTES + 1)
            if 4 <= len(raw) <= _MAX_EMB_BYTES and len(raw) % 4 == 0:
                vec = np.frombuffer(raw, dtype="<f4").copy()
                if vec.size > 0 and np.all(np.isfinite(vec)):
                    return vec
        except OSError:
            return None
    elif suffix == ".npy":
        try:
            if fpath.stat().st_size > _MAX_NPY_EMBED_BYTES:
                return None
            arr = np.load(fpath, allow_pickle=False).astype(np.float32).reshape(-1)
            if 0 < arr.size <= 65536 and np.all(np.isfinite(arr)):
                return arr
        except Exception:
            return None
    return None


def _load_module_speaker_embeddings(
    mod_dir: Path,
    bank_root: Path,
    raw_cfg: dict[str, Any],
    *,
    extra_fallback_dir: Optional[Path] = None,
) -> tuple[list[str], dict[str, Any]]:
    """Load speakers and isolated float32 .emb/.npy vectors strictly belonging to a single module."""
    speakers: list[str] = []
    embeds: dict[str, Any] = {}
    bank_resolved = bank_root.resolve()

    def _add_speaker_name(name: str) -> None:
        clean = name.strip()
        if clean and clean not in speakers:
            speakers.append(clean)

    # 1. Explicit speakers list declared in this module's dsconfig.yaml
    raw_spks = raw_cfg.get("speakers")
    if isinstance(raw_spks, list):
        for item in raw_spks:
            if isinstance(item, str):
                spk_name = item.strip()
                spk_ref = spk_name
            elif isinstance(item, dict):
                spk_name = str(item.get("name") or "").strip()
                spk_ref = str(item.get("path") or spk_name).strip()
            else:
                continue
            if not spk_name:
                continue
            _add_speaker_name(spk_name)
            rel_candidates = (
                (spk_ref,)
                if spk_ref.lower().endswith((".emb", ".npy"))
                else (f"{spk_ref}.emb", f"{spk_ref}.npy")
            )
            vec = None
            for rel in rel_candidates:
                cand = _safe_resolve_inside(mod_dir, rel, bank_root)
                if cand is not None:
                    vec = _read_embed_file(cand)
                    if vec is not None:
                        break
            if vec is None and extra_fallback_dir is not None and extra_fallback_dir != mod_dir:
                stem_ref = Path(spk_ref).name
                for rel in (f"{stem_ref}.emb", f"{stem_ref}.npy"):
                    cand = _safe_resolve_inside(extra_fallback_dir, rel, bank_root)
                    if cand is not None:
                        vec = _read_embed_file(cand)
                        if vec is not None:
                            break
            if vec is not None:
                embeds[spk_name] = vec
                stem = Path(spk_name).stem
                if stem and stem not in embeds:
                    embeds[stem] = vec

    # 2. Local *.emb / *.npy directly inside this module's directory (and extra_fallback_dir for main only)
    scan_dirs: list[Path] = [mod_dir]
    if extra_fallback_dir is not None and extra_fallback_dir != mod_dir:
        scan_dirs.append(extra_fallback_dir)

    for sub in scan_dirs:
        if not sub.is_dir() or _is_reparse_or_symlink(sub):
            continue
        try:
            sub.resolve().relative_to(bank_resolved)
        except ValueError:
            continue
        for pattern in ("*.emb", "*.npy"):
            for fpath in sorted(sub.glob(pattern)):
                if not fpath.is_file() or _is_reparse_or_symlink(fpath):
                    continue
                try:
                    fpath.resolve().relative_to(bank_resolved)
                except ValueError:
                    continue
                name = fpath.stem
                if name in embeds:
                    continue
                vec = _read_embed_file(fpath)
                if vec is not None:
                    embeds[name] = vec
                    _add_speaker_name(name)

    return speakers, embeds


_CASE_SENSITIVE_PHONEME_TOKENS = frozenset({
    "M", "S", "J", "N", "E", "C", "Z", "dZ", "tS",
})


def _is_case_sensitive_phoneme(bare: str, language: str) -> bool:
    """Return True when uppercase symbol carries distinct IPA/X-SAMPA meaning and must not blindly .lower()."""
    if bare in _CASE_SENSITIVE_PHONEME_TOKENS:
        if language == "en" and bare in ("S", "Z", "M", "N"):
            return False
        return True
    return False


def _get_lang_replacements(config: "DiffSingerBankConfig", language: str) -> dict[str, str]:
    """Return phoneme replacements scoped strictly to `language` + non-conflicting 'default' entries."""
    norm_lang = normalize_lang_code(language) or language
    if config.replacements_by_lang:
        lang_repl = config.replacements_by_lang.get(norm_lang) or {}
        def_repl = config.replacements_by_lang.get("default") or {}
    else:
        lang_repl = {}
        def_repl = config.replacements or {}

    if not lang_repl and not def_repl:
        return {}

    merged: dict[str, str] = {}
    for rk, rv in def_repl.items():
        if "/" in rv:
            rv_pfx = normalize_lang_code(rv.split("/", 1)[0])
            if rv_pfx in _SUPPORTED_DSDICT_LANGS and rv_pfx != norm_lang:
                continue
        merged[rk] = rv
    if lang_repl:
        merged.update(lang_repl)
    return merged


def _exact_phoneme_in_vocab(
    tok: str,
    language: str,
    vocab: dict[str, int],
    lang_prefixes: dict[str, list[str]],
    replacements: Optional[dict[str, str]] = None,
) -> Optional[tuple[str, int]]:
    """Exact vocabulary match without fuzzy alias substitution (for vocab-adaptive G2P probing)."""
    if not vocab:
        return None
    ph = replacements.get(tok, tok) if replacements else tok
    eff_lang = language
    raw_pfx = ""
    if "/" in ph:
        raw_pfx, bare_t = ph.split("/", 1)
        pfx_norm = normalize_lang_code(raw_pfx)
        if pfx_norm in _SUPPORTED_DSDICT_LANGS:
            eff_lang = pfx_norm
    else:
        bare_t = ph

    prefixes = list(lang_prefixes.get(eff_lang, []))
    if not prefixes and any("/" in k for k in vocab):
        prefixes = [eff_lang]

    no_lower = _is_case_sensitive_phoneme(bare_t, eff_lang)
    no_upper = bare_t.islower() and _is_case_sensitive_phoneme(bare_t.upper(), eff_lang)

    candidates: list[str] = []
    if "/" in ph:
        candidates.append(ph)
        if not no_lower:
            candidates.append(ph.lower())
        if not no_upper:
            candidates.append(f"{raw_pfx}/{bare_t.upper()}")
        for pfx in prefixes:
            candidates.append(f"{pfx}/{bare_t}")
            if not no_lower:
                candidates.append(f"{pfx}/{bare_t.lower()}")
            if not no_upper:
                candidates.append(f"{pfx}/{bare_t.upper()}")
        candidates.append(bare_t)
        if not no_lower:
            candidates.append(bare_t.lower())
        if not no_upper:
            candidates.append(bare_t.upper())
    else:
        for pfx in prefixes:
            candidates.append(f"{pfx}/{ph}")
            if not no_lower:
                candidates.append(f"{pfx}/{ph.lower()}")
            if not no_upper:
                candidates.append(f"{pfx}/{ph.upper()}")
        candidates.append(ph)
        if not no_lower:
            candidates.append(ph.lower())
        if not no_upper:
            candidates.append(ph.upper())
    for cand in candidates:
        if cand in vocab:
            return cand, vocab[cand]
    return None


def _pick_vocab_candidate(
    candidates: tuple[tuple[str, ...], ...] | list[list[str]],
    *,
    config: Optional["DiffSingerBankConfig"] = None,
    language: str = "zh",
) -> list[str]:
    """Return the first candidate whose phonemes all hit config's vocabulary, or the primary candidate."""
    if not candidates:
        return ["a"]
    if config is not None and config.phoneme_to_id:
        lang_repls = _get_lang_replacements(config, language)
        for cand in candidates:
            if all(
                _exact_phoneme_in_vocab(
                    ph,
                    language,
                    config.phoneme_to_id,
                    config.lang_prefixes,
                    lang_repls,
                )
                is not None
                for ph in cand
            ):
                return list(cand)
    return list(candidates[0])


def _split_mandarin_pinyin(
    pinyin_str: str,
    *,
    config: Optional["DiffSingerBankConfig"] = None,
    language: str = "zh",
) -> list[str]:
    """Decompose a tone-stripped Mandarin pinyin syllable with vocab-adaptive OpenCPOP/OpenUtau probing."""
    s = (pinyin_str or "").strip().lower().replace("ü", "v").replace("u:", "v")
    s = re.sub(r"[0-9]+$", "", s)
    if not s:
        return ["a"]
    if s in ("er", "a", "o", "e", "ai", "ei", "ao", "ou", "an", "en", "ang", "eng"):
        return [s]

    # Vocab-adaptive zero-initial & glide syllables (yi/yin/ying, wu, yu/yue/yuan/yun, ya..yong, wa..weng)
    special = _ZH_SPECIAL_SYLLABLE_CANDIDATES.get(s)
    if special is not None:
        return _pick_vocab_candidate(special, config=config, language=language)

    initial = ""
    final = s
    for cand in _ZH_INITIALS:
        if s.startswith(cand) and len(s) > len(cand):
            initial = cand
            final = s[len(cand) :]
            break

    # Distinguish alveolar apical z/c/s + i -> i0 vs retroflex apical zh/ch/sh/r + i -> ir
    if initial in _ZH_APICAL_I0_INITIALS and final == "i":
        return _pick_vocab_candidate(
            ((initial, "i0"), (initial, "ii"), (initial, "ir"), (initial, "i")),
            config=config,
            language=language,
        )
    if initial in _ZH_APICAL_IR_INITIALS and final == "i":
        return _pick_vocab_candidate(
            ((initial, "ir"), (initial, "iii"), (initial, "i0"), (initial, "i")),
            config=config,
            language=language,
        )

    # Handle j/q/x + u -> v (ü) and n/l + ve/ue variants
    if initial in ("j", "q", "x") and final.startswith("u"):
        final = "v" + final[1:]
    if initial in ("n", "l") and final == "ue":
        final = "ve"

    if initial == "y":
        if final.startswith("u"):
            final = "v" + final[1:]
        if final in ("i", "in", "ing"):
            return _pick_vocab_candidate((("y", final), (final,)), config=config, language=language)
        if final == "v":
            return _pick_vocab_candidate((("y", "v"), ("v",), ("yu",)), config=config, language=language)
        if final.startswith("v"):
            return _pick_vocab_candidate((("y", final), (final,)), config=config, language=language)
        return _pick_vocab_candidate((("y", final), (final,)), config=config, language=language)

    if initial == "w":
        if final == "u":
            return _pick_vocab_candidate((("w", "u"), ("u",)), config=config, language=language)
        return _pick_vocab_candidate((("w", final), (final,)), config=config, language=language)

    if initial and final:
        # Vocab-adaptive variants for common OpenCPOP/OpenUtau final spellings
        variant_map: dict[str, tuple[tuple[str, ...], ...]] = {
            "ve": ((initial, "ve"), (initial, "ue"), (initial, "v", "e"), (initial, "E")),
            "van": ((initial, "van"), (initial, "uan"), (initial, "v", "an")),
            "vn": ((initial, "vn"), (initial, "un"), (initial, "v", "n")),
            "iu": ((initial, "iu"), (initial, "iou"), (initial, "i", "ou")),
            "iou": ((initial, "iu"), (initial, "iou"), (initial, "i", "ou")),
            "ui": ((initial, "ui"), (initial, "uei"), (initial, "u", "ei")),
            "uei": ((initial, "ui"), (initial, "uei"), (initial, "u", "ei")),
            "un": ((initial, "un"), (initial, "uen"), (initial, "u", "en")),
            "uen": ((initial, "un"), (initial, "uen"), (initial, "u", "en")),
            "o": ((initial, "o"), (initial, "uo")),
        }
        if final in variant_map:
            return _pick_vocab_candidate(variant_map[final], config=config, language=language)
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
    mel_base: str = "10"
    infer_lock: threading.Lock = field(default_factory=threading.Lock)


@dataclass
class DiffSingerModuleConfig:
    """Independent OpenUtau configuration and embedding/vocab namespace for one DiffSinger sub-module."""

    name: str  # "main", "dur", "pitch", "variance"
    module_dir: Path
    sample_rate: int = 44100
    hop_size: int = 512
    num_mel_bins: int = 128
    hidden_size: int = 256
    mel_base: str = "10"
    dur_type: str = "rel"  # "rel" or "abs"
    use_continuous_acceleration: bool = False
    use_shallow_diffusion: bool = False
    use_variable_depth: bool = False
    max_depth: float = 1.0
    k_step: int = 1000
    predict_dur: bool = True
    predict_energy: bool = False
    predict_breathiness: bool = False
    predict_voicing: bool = False
    predict_tension: bool = False
    has_explicit_predict_energy: bool = False
    has_explicit_predict_breathiness: bool = False
    has_explicit_predict_voicing: bool = False
    has_explicit_predict_tension: bool = False
    use_expr: bool = False
    use_note_rest: bool = False
    use_lang_id: bool = False
    phoneme_to_id: dict[str, int] = field(default_factory=dict)
    languages_map: dict[str, int] = field(default_factory=dict)
    lang_prefixes: dict[str, list[str]] = field(default_factory=dict)
    speakers: list[str] = field(default_factory=list)
    speaker_embeds: dict[str, Any] = field(default_factory=dict)


@dataclass
class DiffSingerBankConfig:
    bank_id: str
    root_dir: Path
    mtime_sig: str
    sample_rate: int = 44100
    hop_size: int = 512
    num_mel_bins: int = 128
    hidden_size: int = 256
    mel_base: str = "10"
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
    glide_symbols: set[str] = field(default_factory=set)
    symbol_types: dict[str, str] = field(default_factory=dict)
    replacements: dict[str, str] = field(default_factory=dict)
    replacements_by_lang: dict[str, dict[str, str]] = field(default_factory=dict)
    speakers: list[str] = field(default_factory=list)
    speaker_embeds: dict[str, Any] = field(default_factory=dict)
    main_config: Optional[DiffSingerModuleConfig] = None
    dur_config: Optional[DiffSingerModuleConfig] = None
    pitch_config: Optional[DiffSingerModuleConfig] = None
    variance_config: Optional[DiffSingerModuleConfig] = None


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


def _extract_lang_prefixes(vocab: dict[str, int]) -> dict[str, list[str]]:
    lang_prefixes: dict[str, list[str]] = {"zh": [], "ja": [], "en": []}
    for ph in vocab:
        if "/" in ph:
            pfx = ph.split("/", 1)[0]
            norm = normalize_lang_code(pfx)
            if norm in lang_prefixes and pfx not in lang_prefixes[norm]:
                lang_prefixes[norm].append(pfx)
    return lang_prefixes


def _parse_module_config(
    *,
    name: str,
    mod_dir: Path,
    bank_root: Path,
    raw_cfg: dict[str, Any],
    default_predict_dur: bool,
    fallback_vocab: Optional[dict[str, int]] = None,
    fallback_languages: Optional[dict[str, int]] = None,
    extra_vocab_dirs: tuple[Path, ...] = (),
    extra_embed_dir: Optional[Path] = None,
    default_sample_rate: int = 44100,
    default_hop_size: int = 512,
    default_hidden_size: int = 256,
) -> DiffSingerModuleConfig:
    """Parse an independent OpenUtau module dsconfig.yaml with strict .emb and vocab isolation."""
    sample_rate = _safe_int(raw_cfg.get("sample_rate"), default_sample_rate, 8000, 96000)
    hop_size = _safe_int(raw_cfg.get("hop_size"), default_hop_size, 32, 4096)
    num_mel_bins = _safe_int(
        raw_cfg.get("num_mel_bins") if raw_cfg.get("num_mel_bins") is not None else raw_cfg.get("audio_num_mel_bins"),
        128,
        16,
        512,
    )
    hidden_size = _safe_int(raw_cfg.get("hidden_size"), default_hidden_size, 16, 4096)
    mel_base = _parse_mel_base(raw_cfg.get("mel_base"))
    dur_type_raw = str(raw_cfg.get("dur_type") or "rel").strip().lower()
    dur_type = "abs" if dur_type_raw == "abs" else "rel"

    use_continuous_accel = bool(raw_cfg.get("use_continuous_acceleration", False))
    use_shallow_diff = bool(raw_cfg.get("use_shallow_diffusion", False))
    use_var_depth = bool(raw_cfg.get("use_variable_depth", False))
    max_depth = _parse_max_depth(raw_cfg.get("max_depth"), use_continuous_accel)
    k_step_raw = raw_cfg.get("k_step") if raw_cfg.get("k_step") is not None else raw_cfg.get("K_step")
    k_step = _safe_int(k_step_raw, 1000, 10, 10000)

    predict_dur = bool(raw_cfg.get("predict_dur", default_predict_dur))
    has_exp_e = "predict_energy" in raw_cfg
    has_exp_b = "predict_breathiness" in raw_cfg
    has_exp_v = "predict_voicing" in raw_cfg
    has_exp_t = "predict_tension" in raw_cfg
    predict_energy = bool(raw_cfg.get("predict_energy", False))
    predict_breathiness = bool(raw_cfg.get("predict_breathiness", False))
    predict_voicing = bool(raw_cfg.get("predict_voicing", False))
    predict_tension = bool(raw_cfg.get("predict_tension", False))
    use_expr = bool(raw_cfg.get("use_expr", False))
    use_note_rest = bool(raw_cfg.get("use_note_rest", False))
    use_lang_id = bool(raw_cfg.get("use_lang_id", False))

    # Module-local phoneme vocabulary
    ph_file: Optional[Path] = None
    if isinstance(raw_cfg.get("phonemes"), str):
        ph_file = _safe_resolve_inside(mod_dir, raw_cfg["phonemes"], bank_root)
    if ph_file is None:
        for base in (mod_dir, *extra_vocab_dirs):
            if not base.is_dir() or _is_reparse_or_symlink(base):
                continue
            for fname in ("phonemes.txt", "phonemes.json"):
                cand = base / fname
                if cand.is_file() and not _is_reparse_or_symlink(cand):
                    try:
                        cand.resolve().relative_to(bank_root.resolve())
                        ph_file = cand
                        break
                    except ValueError:
                        continue
            if ph_file is not None:
                break
    phoneme_to_id = _load_phoneme_vocab(ph_file) if ph_file is not None else {}
    if not phoneme_to_id and fallback_vocab:
        phoneme_to_id = dict(fallback_vocab)

    # Module-local languages.json
    lang_file: Optional[Path] = None
    if isinstance(raw_cfg.get("languages"), str):
        lang_file = _safe_resolve_inside(mod_dir, raw_cfg["languages"], bank_root)
    if lang_file is None:
        for base in (mod_dir, *extra_vocab_dirs):
            if not base.is_dir() or _is_reparse_or_symlink(base):
                continue
            cand = base / "languages.json"
            if cand.is_file() and not _is_reparse_or_symlink(cand):
                try:
                    cand.resolve().relative_to(bank_root.resolve())
                    lang_file = cand
                    break
                except ValueError:
                    continue
    languages_map = _load_languages_map(lang_file) if lang_file is not None else {}
    if not languages_map and fallback_languages:
        languages_map = dict(fallback_languages)

    # Module-isolated speakers and .emb vectors (never cross-fed from other modules)
    speakers, speaker_embeds = _load_module_speaker_embeddings(
        mod_dir,
        bank_root,
        raw_cfg,
        extra_fallback_dir=extra_embed_dir,
    )

    return DiffSingerModuleConfig(
        name=name,
        module_dir=mod_dir,
        sample_rate=sample_rate,
        hop_size=hop_size,
        num_mel_bins=num_mel_bins,
        hidden_size=hidden_size,
        mel_base=mel_base,
        dur_type=dur_type,
        use_continuous_acceleration=use_continuous_accel,
        use_shallow_diffusion=use_shallow_diff,
        use_variable_depth=use_var_depth,
        max_depth=max_depth,
        k_step=k_step,
        predict_dur=predict_dur,
        predict_energy=predict_energy,
        predict_breathiness=predict_breathiness,
        predict_voicing=predict_voicing,
        predict_tension=predict_tension,
        has_explicit_predict_energy=has_exp_e,
        has_explicit_predict_breathiness=has_exp_b,
        has_explicit_predict_voicing=has_exp_v,
        has_explicit_predict_tension=has_exp_t,
        use_expr=use_expr,
        use_note_rest=use_note_rest,
        use_lang_id=use_lang_id,
        phoneme_to_id=phoneme_to_id,
        languages_map=languages_map,
        lang_prefixes=_extract_lang_prefixes(phoneme_to_id),
        speakers=speakers,
        speaker_embeds=speaker_embeds,
    )


def _dsdict_lang_bucket(fpath: Path) -> Optional[str]:
    """Return normalized Utatan language bucket ('zh'|'ja'|'en') for dsdict-*.yaml, or None if unsupported."""
    stem = fpath.stem.lower()
    if not stem.startswith("dsdict-"):
        return None
    tag = stem[len("dsdict-") :].replace("_", "-")
    norm = normalize_lang_code(tag) or normalize_lang_code(tag.split("-", 1)[0])
    return norm if norm in _SUPPORTED_DSDICT_LANGS else None


def _dsdict_sort_key(fpath: Path) -> tuple[int, str]:
    """Order canonical language dsdicts (e.g. dsdict-zh.yaml) ahead of dialect variants (dsdict-yue/zh-yue)."""
    stem = fpath.stem.lower()
    if stem.startswith("dsdict-"):
        tag = stem[len("dsdict-") :]
        if tag in ("zh", "zh-cn", "cmn", "ja", "jp", "en", "en-us"):
            return (0, stem)
        if "yue" in tag or "cantonese" in tag:
            return (2, stem)
    return (1, stem)


def _collect_dsdict_files_by_priority(root: Path) -> list[tuple[Path, bool]]:
    """Collect Utatan-relevant dsdict*.yaml files in OpenUtau priority order (highest priority first).

    Only loads dsdict.yaml and dsdict-*.yaml whose normalized language is in {'zh', 'ja', 'en'},
    skipping unrelated languages (ar/be/bg/ko/vi/etc.).
    Priority:
      1. dsdur/dsdict-{lang}.yaml
      2. root/dsdict-{lang}.yaml
      3. dsdur/dsdict.yaml
      4. root/dsdict.yaml
      5. dsmain / dspitch / dsvariance (lang-specific then default)
    Returns list of (path, is_lang_specific).
    """
    root_resolved = root.resolve()
    ordered: list[tuple[Path, bool]] = []
    seen: set[Path] = set()

    def _add_file(cand: Path, is_lang_specific: bool) -> None:
        if not cand.is_file() or _is_reparse_or_symlink(cand):
            return
        try:
            res = cand.resolve()
            res.relative_to(root_resolved)
        except ValueError:
            return
        if res not in seen:
            seen.add(res)
            ordered.append((res, is_lang_specific))

    def _add_lang_dicts(sub: Path) -> None:
        if not sub.is_dir() or _is_reparse_or_symlink(sub):
            return
        for fpath in sorted(sub.glob("dsdict-*.yaml"), key=_dsdict_sort_key):
            if _dsdict_lang_bucket(fpath) is None:
                continue
            _add_file(fpath, True)

    def _add_default_dict(sub: Path) -> None:
        if not sub.is_dir() or _is_reparse_or_symlink(sub):
            return
        _add_file(sub / "dsdict.yaml", False)

    dsdur = root / "dsdur"
    _add_lang_dicts(dsdur)
    _add_lang_dicts(root)
    _add_default_dict(dsdur)
    _add_default_dict(root)
    for mod_name in ("dsmain", "dspitch", "dsvariance"):
        sub = root / mod_name
        _add_lang_dicts(sub)
        _add_default_dict(sub)

    configs = root / "configs"
    if configs.is_dir() and not _is_reparse_or_symlink(configs):
        try:
            configs.resolve().relative_to(root_resolved)
        except ValueError:
            pass
        else:
            c_dur = configs / "dsdur"
            _add_lang_dicts(c_dur)
            _add_lang_dicts(configs)
            _add_default_dict(c_dur)
            _add_default_dict(configs)
            for mod_name in ("dspitch", "dsvariance"):
                sub = configs / mod_name
                _add_lang_dicts(sub)
                _add_default_dict(sub)

    return ordered


def _file_blake2b_bounded(path: Path, max_bytes: int = _MAX_DSDICT_FILE_BYTES) -> Optional[str]:
    """Compute a fast streaming blake2b digest for deduplicating identical large dsdict files."""
    if not path.is_file() or _is_reparse_or_symlink(path):
        return None
    h = hashlib.blake2b(digest_size=16)
    total = 0
    try:
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(512 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    return None
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _is_safe_config_file(path: Path, bank_root: Path) -> bool:
    """Verify a dsconfig.yaml file and its parent subdir are regular, non-reparse paths strictly inside bank_root."""
    parent = path.parent
    if not parent.is_dir() or _is_reparse_or_symlink(parent):
        return False
    if not path.is_file() or _is_reparse_or_symlink(path):
        return False
    try:
        parent.resolve().relative_to(bank_root)
        path.resolve().relative_to(bank_root)
    except ValueError:
        logger.warning("Rejected out-of-bounds voicebank dsconfig path: %s", path)
        return False
    return True


def parse_bank_config(bank_dir: Path, bank_id: str) -> DiffSingerBankConfig:
    """Parse OpenUtau DiffSinger dsconfig.yaml, 4 modular subdirs, vocabularies, speakers, and dsdicts."""
    root = bank_dir.resolve()

    # OpenUtau main acoustic config priority: root/dsconfig.yaml first, fallback to dsmain/dsconfig.yaml
    root_cfg_path = root / "dsconfig.yaml"
    dsmain_dir = root / "dsmain"
    has_dsmain_dir = dsmain_dir.is_dir() and not _is_reparse_or_symlink(dsmain_dir)
    if has_dsmain_dir:
        try:
            dsmain_dir.resolve().relative_to(root)
        except ValueError:
            has_dsmain_dir = False
    dsmain_cfg_path = dsmain_dir / "dsconfig.yaml"
    configs_dir = root / "configs"
    has_configs_dir = configs_dir.is_dir() and not _is_reparse_or_symlink(configs_dir)
    if has_configs_dir:
        try:
            configs_dir.resolve().relative_to(root)
        except ValueError:
            has_configs_dir = False
    configs_cfg_path = configs_dir / "dsconfig.yaml"

    has_root_cfg = _is_safe_config_file(root_cfg_path, root)
    has_dsmain_cfg = has_dsmain_dir and _is_safe_config_file(dsmain_cfg_path, root)
    has_configs_cfg = has_configs_dir and _is_safe_config_file(configs_cfg_path, root)

    cfg_base = root
    if has_root_cfg:
        main_dir = root
        main_cfg = _read_yaml(root_cfg_path)
        if not main_cfg and has_dsmain_cfg:
            main_dir = dsmain_dir
            main_cfg = _read_yaml(dsmain_cfg_path)
        elif not main_cfg and has_configs_cfg:
            main_dir = configs_dir
            main_cfg = _read_yaml(configs_cfg_path)
            cfg_base = configs_dir
    elif has_dsmain_cfg:
        main_dir = dsmain_dir
        main_cfg = _read_yaml(dsmain_cfg_path)
    elif has_configs_cfg:
        main_dir = configs_dir
        main_cfg = _read_yaml(configs_cfg_path)
        cfg_base = configs_dir
    else:
        main_dir = root
        main_cfg = {}

    has_dur_dir = (cfg_base / "dsdur").is_dir() and not _is_reparse_or_symlink(cfg_base / "dsdur")
    has_pitch_dir = (cfg_base / "dspitch").is_dir() and not _is_reparse_or_symlink(cfg_base / "dspitch")
    has_var_dir = (cfg_base / "dsvariance").is_dir() and not _is_reparse_or_symlink(cfg_base / "dsvariance")

    dur_dir = (cfg_base / "dsdur") if has_dur_dir else main_dir
    dur_cfg_path = dur_dir / "dsconfig.yaml"
    dur_cfg_raw = (
        (_read_yaml(dur_cfg_path) if _is_safe_config_file(dur_cfg_path, root) else {})
        if dur_dir != main_dir
        else main_cfg
    )

    pitch_dir = (cfg_base / "dspitch") if has_pitch_dir else main_dir
    pitch_cfg_path = pitch_dir / "dsconfig.yaml"
    pitch_cfg_raw = (
        (_read_yaml(pitch_cfg_path) if _is_safe_config_file(pitch_cfg_path, root) else {})
        if pitch_dir != main_dir
        else main_cfg
    )

    var_dir = (cfg_base / "dsvariance") if has_var_dir else main_dir
    var_cfg_path = var_dir / "dsconfig.yaml"
    var_cfg_raw = (
        (_read_yaml(var_cfg_path) if _is_safe_config_file(var_cfg_path, root) else {})
        if var_dir != main_dir
        else main_cfg
    )

    # Resolve ONNX model paths per module
    acoustic_path = _find_onnx_file(
        main_dir,
        root,
        main_cfg.get("acoustic") or main_cfg.get("model"),
        ("acoustic.onnx", "model.onnx"),
    )
    if acoustic_path is None and main_dir != root:
        acoustic_path = _find_onnx_file(root, root, None, ("acoustic.onnx", "model.onnx"))
    if acoustic_path is None and has_dsmain_dir:
        acoustic_path = _find_onnx_file(dsmain_dir, root, None, ("acoustic.onnx", "model.onnx"))

    linguistic_path = _find_onnx_file(
        dur_dir,
        root,
        dur_cfg_raw.get("linguistic") if dur_dir != main_dir else main_cfg.get("linguistic"),
        ("linguistic.onnx",),
    )
    if linguistic_path is None and dur_dir != main_dir:
        linguistic_path = _find_onnx_file(main_dir, root, main_cfg.get("linguistic"), ("linguistic.onnx",))

    dur_path = _find_onnx_file(
        dur_dir,
        root,
        dur_cfg_raw.get("dur") if dur_dir != main_dir else main_cfg.get("dur"),
        ("dur.onnx",),
    )
    if dur_path is None and dur_dir != main_dir:
        dur_path = _find_onnx_file(main_dir, root, main_cfg.get("dur"), ("dur.onnx",))

    pitch_path = _find_onnx_file(
        pitch_dir,
        root,
        pitch_cfg_raw.get("pitch") if pitch_dir != main_dir else main_cfg.get("pitch"),
        ("pitch.onnx",),
    )
    if pitch_path is None and pitch_dir != main_dir:
        pitch_path = _find_onnx_file(main_dir, root, main_cfg.get("pitch"), ("pitch.onnx",))

    pitch_ling_path = (
        _find_onnx_file(pitch_dir, root, pitch_cfg_raw.get("linguistic"), ("linguistic.onnx",))
        if pitch_dir != dur_dir
        else linguistic_path
    )

    var_path = _find_onnx_file(
        var_dir,
        root,
        var_cfg_raw.get("variance") if var_dir != main_dir else main_cfg.get("variance"),
        ("variance.onnx",),
    )
    if var_path is None and var_dir != main_dir:
        var_path = _find_onnx_file(main_dir, root, main_cfg.get("variance"), ("variance.onnx",))

    var_ling_path = (
        _find_onnx_file(var_dir, root, var_cfg_raw.get("linguistic"), ("linguistic.onnx",))
        if var_dir != dur_dir
        else linguistic_path
    )

    # Parse 4 independent module configurations
    main_extra_vocab: list[Path] = []
    main_extra_embed: Optional[Path] = None
    if acoustic_path is not None and acoustic_path.parent != main_dir:
        main_extra_vocab.append(acoustic_path.parent)
        main_extra_embed = acoustic_path.parent
    if main_dir != root:
        main_extra_vocab.append(root)
    if has_dur_dir:
        main_extra_vocab.append(cfg_base / "dsdur")

    main_mod = _parse_module_config(
        name="main",
        mod_dir=main_dir,
        bank_root=root,
        raw_cfg=main_cfg,
        default_predict_dur=False,
        extra_vocab_dirs=tuple(main_extra_vocab),
        extra_embed_dir=main_extra_embed,
    )

    dur_mod = _parse_module_config(
        name="dur",
        mod_dir=dur_dir,
        bank_root=root,
        raw_cfg=dur_cfg_raw,
        default_predict_dur=True,
        fallback_vocab=main_mod.phoneme_to_id,
        fallback_languages=main_mod.languages_map,
        default_sample_rate=main_mod.sample_rate,
        default_hop_size=main_mod.hop_size,
        default_hidden_size=main_mod.hidden_size,
    )

    pitch_mod = _parse_module_config(
        name="pitch",
        mod_dir=pitch_dir,
        bank_root=root,
        raw_cfg=pitch_cfg_raw,
        default_predict_dur=False,
        fallback_vocab=main_mod.phoneme_to_id,
        fallback_languages=main_mod.languages_map,
        default_sample_rate=main_mod.sample_rate,
        default_hop_size=main_mod.hop_size,
        default_hidden_size=main_mod.hidden_size,
    )

    var_mod = _parse_module_config(
        name="variance",
        mod_dir=var_dir,
        bank_root=root,
        raw_cfg=var_cfg_raw,
        default_predict_dur=False,
        fallback_vocab=main_mod.phoneme_to_id,
        fallback_languages=main_mod.languages_map,
        default_sample_rate=main_mod.sample_rate,
        default_hop_size=main_mod.hop_size,
        default_hidden_size=main_mod.hidden_size,
    )

    if not main_mod.phoneme_to_id and dur_mod.phoneme_to_id:
        main_mod.phoneme_to_id = dict(dur_mod.phoneme_to_id)
        main_mod.lang_prefixes = _extract_lang_prefixes(main_mod.phoneme_to_id)
    if not main_mod.languages_map and dur_mod.languages_map:
        main_mod.languages_map = dict(dur_mod.languages_map)

    dur_mode = dur_mod.dur_type if dur_cfg_raw.get("dur_type") else main_mod.dur_type
    use_lang_id = bool(main_mod.use_lang_id or dur_mod.use_lang_id or pitch_mod.use_lang_id or var_mod.use_lang_id)

    # Load Utatan-relevant dsdict*.yaml files in OpenUtau priority order (higher priority wins)
    dsdicts: dict[str, dict[str, list[str]]] = {"default": {}, "zh": {}, "ja": {}, "en": {}}
    vowel_symbols: set[str] = set()
    glide_symbols: set[str] = set()
    symbol_types: dict[str, str] = {}
    replacements_by_lang: dict[str, dict[str, str]] = {"default": {}, "zh": {}, "ja": {}, "en": {}}

    parsed_by_size: dict[
        int,
        list[
            tuple[
                Path,
                Optional[str],
                str,
                tuple[dict[str, list[str]], set[str], set[str], dict[str, str], dict[str, str]],
            ]
        ],
    ] = {}
    shared_buckets: set[str] = set()

    for dict_path, is_lang_specific in _collect_dsdict_files_by_priority(root):
        try:
            fsize = dict_path.stat().st_size
        except OSError:
            continue
        bucket_key = "default" if not is_lang_specific else (_dsdict_lang_bucket(dict_path) or "default")
        parsed_tuple: Optional[
            tuple[dict[str, list[str]], set[str], set[str], dict[str, str], dict[str, str]]
        ] = None
        reused_from_bucket: Optional[str] = None
        same_size_group = parsed_by_size.get(fsize)
        if same_size_group and fsize >= 65536:
            cur_digest = _file_blake2b_bounded(dict_path)
            if cur_digest is not None:
                for idx_s, (prev_path, prev_digest, prev_bucket, prev_parsed) in enumerate(same_size_group):
                    if prev_digest is None:
                        prev_digest = _file_blake2b_bounded(prev_path)
                        same_size_group[idx_s] = (prev_path, prev_digest, prev_bucket, prev_parsed)
                    if prev_digest is not None and prev_digest == cur_digest:
                        parsed_tuple = prev_parsed
                        reused_from_bucket = prev_bucket
                        break

        if parsed_tuple is None:
            parsed_tuple = _parse_dsdict_fast(dict_path)
            if fsize >= 65536:
                parsed_by_size.setdefault(fsize, []).append((dict_path, None, bucket_key, parsed_tuple))

        entries, _vowels, _glides, sym_types, repls = parsed_tuple
        for sk, sv in sym_types.items():
            symbol_types.setdefault(sk, sv)
        target_repls = replacements_by_lang[bucket_key]
        for rk, rv in repls.items():
            target_repls.setdefault(rk, rv)
        target_bucket = dsdicts[bucket_key]
        if not target_bucket:
            dsdicts[bucket_key] = entries
            if fsize >= 65536 or reused_from_bucket is not None:
                shared_buckets.add(bucket_key)
            if reused_from_bucket is not None:
                shared_buckets.add(reused_from_bucket)
        else:
            if bucket_key in shared_buckets:
                target_bucket = dict(target_bucket)
                dsdicts[bucket_key] = target_bucket
                shared_buckets.discard(bucket_key)
            for gk, gphs in entries.items():
                target_bucket.setdefault(gk, gphs)

    for sk, sv in symbol_types.items():
        if sv in ("vowel", "nucleus"):
            vowel_symbols.add(sk)
        elif sv in ("glide", "semivowel"):
            glide_symbols.add(sk)

    # Local bundled vocoder check (strictly non-reparse and inside root)
    local_voc_dir: Optional[Path] = None
    voc_candidates: list[Path] = []
    for raw_cand in (root / "dsvocoder", cfg_base / "dsvocoder", root):
        if raw_cand not in voc_candidates:
            voc_candidates.append(raw_cand)
    for cand_dir in voc_candidates:
        if not cand_dir.is_dir() or _is_reparse_or_symlink(cand_dir):
            continue
        try:
            cand_resolved = cand_dir.resolve()
            cand_resolved.relative_to(root)
        except ValueError:
            continue
        voc_yaml = cand_resolved / "vocoder.yaml"
        safe_onnx = [
            fn
            for fn in cand_resolved.glob("*.onnx")
            if fn.is_file() and not _is_reparse_or_symlink(fn)
        ]
        if voc_yaml.is_file() and not _is_reparse_or_symlink(voc_yaml):
            if safe_onnx:
                local_voc_dir = cand_resolved
                break
            voc_cfg = _read_yaml(voc_yaml)
            if isinstance(voc_cfg.get("model"), str):
                if _safe_resolve_inside(cand_resolved, voc_cfg["model"], root) is not None:
                    local_voc_dir = cand_resolved
                    break
        for fn in safe_onnx:
            if "hifigan" in fn.name.lower() or "vocoder" in fn.name.lower():
                local_voc_dir = cand_resolved
                break
        if local_voc_dir is not None:
            break

    voc_ref = str(main_cfg.get("vocoder") or "").strip().lower()
    pref_voc = "chiaki_vocoder" if "chiaki" in voc_ref else DEFAULT_VOCODER_ID

    sig_parts = [str(bank_id)]
    for p in (
        acoustic_path,
        linguistic_path,
        dur_path,
        pitch_path,
        pitch_ling_path,
        var_path,
        var_ling_path,
    ):
        if p is not None and p.is_file():
            st = p.stat()
            sig_parts.append(f"{p.name}:{st.st_size}:{int(st.st_mtime)}")
    mtime_sig = "|".join(sig_parts)

    return DiffSingerBankConfig(
        bank_id=bank_id,
        root_dir=root,
        mtime_sig=mtime_sig,
        sample_rate=main_mod.sample_rate,
        hop_size=main_mod.hop_size,
        num_mel_bins=main_mod.num_mel_bins,
        hidden_size=main_mod.hidden_size,
        mel_base=main_mod.mel_base,
        dur_mode=dur_mode,
        use_continuous_acceleration=main_mod.use_continuous_acceleration,
        use_shallow_diffusion=main_mod.use_shallow_diffusion,
        use_variable_depth=main_mod.use_variable_depth,
        max_depth=main_mod.max_depth,
        k_step=main_mod.k_step,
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
        phoneme_to_id=main_mod.phoneme_to_id,
        dur_phoneme_to_id=dur_mod.phoneme_to_id,
        languages_map=main_mod.languages_map,
        lang_prefixes=main_mod.lang_prefixes,
        dsdicts=dsdicts,
        vowel_symbols=vowel_symbols,
        glide_symbols=glide_symbols,
        symbol_types=symbol_types,
        replacements=dict(replacements_by_lang["default"]),
        replacements_by_lang=replacements_by_lang,
        speakers=list(main_mod.speakers),
        speaker_embeds=dict(main_mod.speaker_embeds),
        main_config=main_mod,
        dur_config=dur_mod,
        pitch_config=pitch_mod,
        variance_config=var_mod,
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


def _is_rest_or_ap_phoneme(ph: str) -> bool:
    bare = ph.split("/", 1)[1] if "/" in ph else ph
    return ph in _REST_PHONEME_NAMES or bare in _REST_PHONEME_NAMES or ph in _AP_PHONEME_NAMES or bare in _AP_PHONEME_NAMES


def _is_sp_phoneme(ph: str) -> bool:
    bare = ph.split("/", 1)[1] if "/" in ph else ph
    return ph in _REST_PHONEME_NAMES or bare in _REST_PHONEME_NAMES


def _is_vowel_phoneme(ph: str, config: DiffSingerBankConfig) -> bool:
    if _is_rest_or_ap_phoneme(ph):
        return False
    bare = ph.split("/", 1)[1] if "/" in ph else ph
    if ph in config.vowel_symbols:
        return True
    if ph in config.symbol_types:
        return config.symbol_types[ph] in ("vowel", "nucleus")
    if bare in config.vowel_symbols:
        return True
    if bare in config.symbol_types:
        return config.symbol_types[bare] in ("vowel", "nucleus")
    if bare in ("a", "i", "u", "e", "o", "M", "N", "E"):
        return True
    low = bare.lower()
    if low in _JA_VOWELS or low in _ARPABET_VOWELS or low in _ZH_VOWEL_FINALS:
        return True
    return False


def _is_glide_phoneme(ph: str, config: DiffSingerBankConfig) -> bool:
    bare = ph.split("/", 1)[1] if "/" in ph else ph
    if ph in config.glide_symbols or bare in config.glide_symbols:
        return True
    if config.symbol_types.get(ph) in ("glide", "semivowel"):
        return True
    if config.symbol_types.get(bare) in ("glide", "semivowel"):
        return True
    return False


def _resolve_phoneme_in_vocab_dict(
    raw_ph: str,
    language: str,
    vocab: dict[str, int],
    lang_prefixes: dict[str, list[str]],
    replacements: Optional[dict[str, str]] = None,
    *,
    allow_alias: bool = True,
) -> Optional[tuple[str, int]]:
    if not vocab:
        return raw_ph, 1

    hit = _exact_phoneme_in_vocab(raw_ph, language, vocab, lang_prefixes, replacements)
    if hit is not None:
        return hit

    if not allow_alias:
        return None

    ph = replacements.get(raw_ph, raw_ph) if replacements else raw_ph
    eff_lang = language
    if "/" in ph:
        raw_pfx, bare = ph.split("/", 1)
        pfx_norm = normalize_lang_code(raw_pfx)
        if pfx_norm in _SUPPORTED_DSDICT_LANGS:
            eff_lang = pfx_norm
    else:
        bare = ph
    aliases = _PHONEME_FALLBACK_ALIASES.get(bare, ())
    if not _is_case_sensitive_phoneme(bare, eff_lang):
        aliases = aliases + _PHONEME_FALLBACK_ALIASES.get(bare.lower(), ())
    for alias in aliases:
        hit = _exact_phoneme_in_vocab(alias, eff_lang, vocab, lang_prefixes, replacements)
        if hit is not None:
            return hit

    return None


def _resolve_phoneme_in_vocab(
    raw_ph: str,
    language: str,
    config: DiffSingerBankConfig,
    *,
    allow_alias: bool = True,
) -> Optional[tuple[str, int]]:
    return _resolve_phoneme_in_vocab_dict(
        raw_ph,
        language,
        config.phoneme_to_id,
        config.lang_prefixes,
        _get_lang_replacements(config, language),
        allow_alias=allow_alias,
    )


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
    norm_lang = normalize_lang_code(language) or language
    lang_dict = config.dsdicts.get(norm_lang, {})
    def_dict = config.dsdicts.get("default", {})
    for table, is_default in ((lang_dict, False), (def_dict, True)):
        hit: Optional[list[str]] = None
        if key in table:
            hit = list(table[key])
        else:
            low = key.lower()
            if low in table:
                hit = list(table[low])
        if hit is None:
            continue
        if is_default and lang_dict:
            # Guard against a default dsdict.yaml copy belonging to another language hijacking `norm_lang`
            cross_lang = False
            for ph in hit:
                if "/" in ph:
                    pfx = normalize_lang_code(ph.split("/", 1)[0])
                    if pfx in _SUPPORTED_DSDICT_LANGS and pfx != norm_lang:
                        cross_lang = True
                        break
            if cross_lang:
                continue
        return hit
    return None


def _cjk_to_pinyin(text: str) -> list[str]:
    try:
        res = normalize_chinese_pinyin(text)
        if res:
            return res
    except Exception:
        pass
    try:
        from pypinyin import Style, lazy_pinyin

        res = lazy_pinyin(text, style=Style.NORMAL, errors="ignore")
        cleaned = [r.strip().lower().replace("ü", "v") for r in res if r and r.strip()]
        if cleaned:
            return cleaned
    except Exception:
        pass
    return []


def _extract_bracketed_phonemes(text: str) -> Optional[str]:
    if len(text) >= 2 and text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return inner if inner else None
    return None


def _resolve_raw_phoneme_list(
    raw_phonemes: Optional[list[str]],
    language: str,
    config: DiffSingerBankConfig,
) -> list[tuple[str, int]]:
    resolved: list[tuple[str, int]] = []
    for ph in raw_phonemes or []:
        hit = _resolve_phoneme_in_vocab(ph, language, config)
        if hit is not None:
            resolved.append(hit)
    return resolved


def _g2p_surface_for_language(
    text: str,
    language: str,
    config: DiffSingerBankConfig,
) -> list[tuple[str, int]]:
    """Run dictionary + rule G2P for a single note surface text in a specific language."""
    raw_phonemes = _lookup_dict_phonemes(text, language, config)
    if raw_phonemes is None:
        if language == "zh":
            has_cjk = bool(_ZH_CJK_RE.search(text))
            if has_cjk:
                pinyin_list = _cjk_to_pinyin(text)
            else:
                norm_ascii = text.lower().replace("ü", "v").replace("u:", "v")
                norm_ascii = re.sub(r"[^a-zv0-9]", "", norm_ascii)
                norm_ascii = re.sub(r"[0-9]+$", "", norm_ascii)
                pinyin_list = [norm_ascii] if norm_ascii else []
            py = pinyin_list[0] if pinyin_list else ""
            if py:
                raw_phonemes = (
                    _lookup_dict_phonemes(py, "zh", config)
                    or _lookup_dict_phonemes(py.replace("v", "u"), "zh", config)
                    or _split_mandarin_pinyin(py, config=config, language="zh")
                )
        elif language == "ja":
            hira = katakana_to_hiragana(text)
            raw_phonemes = _lookup_dict_phonemes(hira, "ja", config)
            if raw_phonemes is None:
                if _ZH_CJK_RE.search(hira):
                    try:
                        from app.core.models import VocalRulesConfig
                        from app.japanese.analyzer import analyze_japanese_lyrics

                        ja_res = analyze_japanese_lyrics(hira, VocalRulesConfig(lyric_language="ja"))
                        converted = "".join(
                            m.kana for m in ja_res.morae if m.kind not in ("newline", "skip")
                        )
                        if converted:
                            hira = converted
                            raw_phonemes = _lookup_dict_phonemes(hira, "ja", config)
                    except Exception:
                        pass
            if raw_phonemes is None:
                rom = KANA_TO_ROMAJI.get(hira, "")
                if rom:
                    raw_phonemes = (
                        _lookup_dict_phonemes(rom, "ja", config)
                        or _split_japanese_romaji(rom)
                    )
                elif text.isascii():
                    rom = text.lower()
                    raw_phonemes = (
                        _lookup_dict_phonemes(rom, "ja", config)
                        or _split_japanese_romaji(rom)
                    )
                elif hira:
                    try:
                        from app.japanese.analyzer import split_hiragana_to_morae

                        mora_list = split_hiragana_to_morae(hira)[:6]
                    except Exception:
                        mora_list = [hira[:2]] if len(hira) >= 2 and hira[:2] in KANA_TO_ROMAJI else [hira[0]]
                    multi_phs: list[str] = []
                    for m_kana in mora_list:
                        m_rom = KANA_TO_ROMAJI.get(m_kana, "")
                        m_phs = (
                            _lookup_dict_phonemes(m_kana, "ja", config)
                            or (_lookup_dict_phonemes(m_rom, "ja", config) if m_rom else None)
                            or (_split_japanese_romaji(m_rom) if m_rom else None)
                        )
                        if m_phs:
                            multi_phs.extend(m_phs)
                    if multi_phs:
                        raw_phonemes = multi_phs
        else:  # "en"
            low = re.sub(r"^[^a-zA-Z']+|[^a-zA-Z']+$", "", text).lower()
            raw_phonemes = _lookup_dict_phonemes(low, "en", config) or _english_rule_g2p(low)
    return _resolve_raw_phoneme_list(raw_phonemes, language, config)


def _bank_supported_langs(config: DiffSingerBankConfig) -> list[str]:
    """Return ordered ('zh'|'ja'|'en') codes explicitly declared by a bank's languages_map or lang_prefixes."""
    supported: list[str] = []
    for k in config.languages_map:
        norm = normalize_lang_code(k)
        if norm in _SUPPORTED_DSDICT_LANGS and norm not in supported:
            supported.append(norm)
    for lcode in ("zh", "ja", "en"):
        if config.lang_prefixes.get(lcode) and lcode not in supported:
            supported.append(lcode)
    return supported


def _resolve_note_effective_language(
    note: NoteItem,
    default_lang: str,
    config: DiffSingerBankConfig,
) -> str:
    """
    Resolve effective rendering language for a single note with bank compatibility guard:
      1) Explicit cross-language prefix in custom_phoneme/phoneme/custom_lyric/lyric (e.g. zh/ba, ja/to, en/hello)
      2) Explicit note.lyric_language ('zh' | 'ja' | 'en')
      3) Request default_lang
    If the bank explicitly declares supported languages (languages_map or lang_prefixes) and the resolved
    language is unsupported by the bank, safely fall back to default_lang (if supported) or the first supported lang.
    """
    norm_default = normalize_lang_code(default_lang) or "ja"
    if norm_default not in _SUPPORTED_DSDICT_LANGS:
        norm_default = "ja"

    raw_lyr = note.custom_lyric if note.custom_lyric is not None else note.lyric
    explicit_ph = note.custom_phoneme if note.custom_phoneme is not None else note.phoneme
    resolved: Optional[str] = None

    for probe in (explicit_ph, raw_lyr):
        if isinstance(probe, str):
            p_str = probe.strip()[:_MAX_NOTE_TEXT_CHARS]
            if not p_str:
                continue
            bracketed = _extract_bracketed_phonemes(p_str)
            check_str = bracketed if bracketed is not None else p_str
            parts = check_str.split()
            if parts:
                m_pfx = _CROSS_LANG_PREFIX_RE.fullmatch(parts[0])
                if m_pfx:
                    norm_p = normalize_lang_code(m_pfx.group(1))
                    if norm_p in _SUPPORTED_DSDICT_LANGS:
                        resolved = norm_p
                        break

    if resolved is None and note.lyric_language:
        norm_note_lang = normalize_lang_code(str(note.lyric_language))
        if norm_note_lang in _SUPPORTED_DSDICT_LANGS:
            resolved = norm_note_lang

    if resolved is None:
        resolved = norm_default

    supported = _bank_supported_langs(config)
    if supported and resolved not in supported:
        if norm_default in supported:
            return norm_default
        return supported[0]
    return resolved


def _resolve_effective_explicit_phoneme(
    note: NoteItem,
    note_lang: str,
    raw_lyr: str,
) -> Optional[str]:
    """
    Return the explicit phoneme hint to pass to DiffSinger G2P.
    Always honors user-entered `note.custom_phoneme`.
    For Japanese notes without `custom_phoneme`, ignores auto-generated VOCALOID X-SAMPA
    (e.g. 'k M', 'S i', 'J i', 'j a', '4 a') when `raw_lyr` is present so DiffSinger
    resolves directly via `dsdict-ja` and Japanese G2P, while preserving explicit `[...]`
    phoneme blocks, `xx/...` cross-language prefixes, and non-ASCII kana readings (e.g. 'つき').
    """
    if note.custom_phoneme is not None:
        return note.custom_phoneme
    auto_ph = note.phoneme
    if not auto_ph:
        return None
    if note_lang == "ja" and (raw_lyr or "").strip():
        ph_s = auto_ph.strip()[:_MAX_NOTE_TEXT_CHARS]
        if not ph_s:
            return None
        if _extract_bracketed_phonemes(ph_s) is not None:
            return auto_ph
        parts = ph_s.split()
        if parts:
            m_pfx = _CROSS_LANG_PREFIX_RE.fullmatch(parts[0])
            if m_pfx and normalize_lang_code(m_pfx.group(1)) in _SUPPORTED_DSDICT_LANGS:
                return auto_ph
        if not ph_s.isascii():
            return auto_ph
        return None
    return auto_ph


def _resolve_cross_lang_token(
    text: str,
    config: DiffSingerBankConfig,
) -> Optional[list[tuple[str, int]]]:
    """Handle OpenUtau single-note cross-language prefix syntax like zh/ba, ja/to, en/hello."""
    if not text or any(ch.isspace() for ch in text):
        return None
    match = _CROSS_LANG_PREFIX_RE.fullmatch(text)
    if not match:
        return None
    pfx_lang = normalize_lang_code(match.group(1))
    rest = match.group(2).strip()
    if pfx_lang not in ("zh", "ja", "en") or not rest:
        return None

    # 1. Explicit dictionary lookup in the target language (e.g. zh/ni, en/hello, ja/さ)
    dict_hit = _lookup_dict_phonemes(rest, pfx_lang, config)
    if dict_hit is not None:
        res = _resolve_raw_phoneme_list(dict_hit, pfx_lang, config)
        if res:
            return res

    # 2. Direct single phoneme token in vocab (e.g. zh/a, ja/N, zh/ao)
    if text in config.phoneme_to_id:
        return [(text, config.phoneme_to_id[text])]

    # 3. Language-specific G2P on the suffix under pfx_lang (e.g. zh/ba, ja/to, en/hello)
    g2p_res = _g2p_surface_for_language(rest, pfx_lang, config)
    if g2p_res:
        return g2p_res

    direct = _resolve_phoneme_in_vocab(text, pfx_lang, config)
    return [direct] if direct is not None else None


def _resolve_explicit_override(
    explicit_text: str,
    language: str,
    config: DiffSingerBankConfig,
) -> list[tuple[str, int]]:
    """Resolve explicit phoneme or polyphone pinyin override (e.g. '[sh ir]', 'zh/ba', 'hang')."""
    text = explicit_text.strip()
    if not text:
        return []

    # 1. Bracketed explicit phoneme block: [ph1 ph2]
    bracketed = _extract_bracketed_phonemes(text)
    if bracketed is not None:
        parts = [p for p in re.split(r"[\s,]+", bracketed) if p]
        if parts:
            direct = [
                hit for p in parts
                if (hit := _resolve_phoneme_in_vocab(p, language, config)) is not None
            ]
            if len(direct) == len(parts):
                return direct
            if len(parts) > 1 and direct:
                return direct
        text = bracketed

    # 2. Cross-language single-note prefix (e.g. zh/ba, ja/to, en/hello)
    cross_hit = _resolve_cross_lang_token(text, config)
    if cross_hit:
        return cross_hit

    parts = [p for p in text.split() if p]
    if not parts:
        return []

    # 3. Multi-token space-separated phonemes (e.g. "sh ir", "zh/h zh/ang", "hh ae l ow")
    if len(parts) > 1:
        resolved_multi = [
            hit for p in parts
            if (hit := _resolve_phoneme_in_vocab(p, language, config)) is not None
        ]
        if len(resolved_multi) == len(parts):
            return resolved_multi
        return []

    # 4. Single-token explicit override (could be a direct phoneme OR a Mandarin polyphone pinyin like "hang")
    tok = parts[0]
    if language == "zh":
        py = re.sub(r"[0-9]+$", "", tok.lower().replace("ü", "v").replace("u:", "v"))
        # Prefer dsdict-zh entry first so pinyin like "hang" / "yu" maps to full syllable phonemes
        if py and "/" not in tok:
            dict_phs = _lookup_dict_phonemes(py, "zh", config) or _lookup_dict_phonemes(py.replace("v", "u"), "zh", config)
            if dict_phs:
                res = _resolve_raw_phoneme_list(dict_phs, "zh", config)
                if res:
                    return res
        # Exact single phoneme in vocabulary (no fuzzy alias substitution)
        exact_hit = _resolve_phoneme_in_vocab(tok, "zh", config, allow_alias=False)
        if exact_hit is not None:
            return [exact_hit]
        # Polyphone Mandarin pinyin fallback (e.g. aligner wrote "hang" for "行")
        if py and py.isalpha():
            split_phs = _split_mandarin_pinyin(py, config=config, language="zh")
            res = _resolve_raw_phoneme_list(split_phs, "zh", config)
            if res:
                return res
        fuzzy_hit = _resolve_phoneme_in_vocab(tok, "zh", config, allow_alias=True)
        return [fuzzy_hit] if fuzzy_hit is not None else []

    exact_hit = _resolve_phoneme_in_vocab(tok, language, config, allow_alias=False)
    if exact_hit is not None:
        return [exact_hit]

    if language == "ja":
        ja_res = _g2p_surface_for_language(tok, "ja", config)
        if ja_res:
            return ja_res
    elif language == "en":
        dict_phs = _lookup_dict_phonemes(tok.lower(), "en", config)
        if dict_phs:
            res = _resolve_raw_phoneme_list(dict_phs, "en", config)
            if res:
                return res

    fuzzy_hit = _resolve_phoneme_in_vocab(tok, language, config, allow_alias=True)
    if fuzzy_hit is not None:
        return [fuzzy_hit]
    if language == "en" and tok.isalpha():
        return _resolve_raw_phoneme_list(_english_rule_g2p(tok), "en", config)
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
    if clean.lower() in ("br", "<br>", "ap") and (not explicit_clean or explicit_clean.lower() in ("br", "<br>", "ap")):
        ap = _find_ap_token(config.phoneme_to_id)
        return [ap], last_vowel_token

    # Handle slur / sustain
    if is_slur or clean in ("-", "ー", "−", "—", "~", "～"):
        return [last_vowel_token], last_vowel_token

    # Empty note slot sings gentle vowel "a" when no explicit phoneme override is given
    if not clean and not explicit_clean:
        dv = _default_vowel_token(lang, config)
        return [dv], dv

    # 1. Explicit phoneme / polyphone pinyin override
    if explicit_clean:
        resolved_explicit = _resolve_explicit_override(explicit_clean, lang, config)
        if resolved_explicit:
            v_tok = next(
                (t for t in reversed(resolved_explicit) if _is_vowel_phoneme(t[0], config)),
                resolved_explicit[-1],
            )
            return resolved_explicit, v_tok

    # 2. Bracketed explicit phoneme sequence in surface lyric: [ph1 ph2]
    bracketed = _extract_bracketed_phonemes(clean)
    if bracketed is not None:
        resolved_bracket = _resolve_explicit_override(clean, lang, config)
        if resolved_bracket:
            v_tok = next(
                (t for t in reversed(resolved_bracket) if _is_vowel_phoneme(t[0], config)),
                resolved_bracket[-1],
            )
            return resolved_bracket, v_tok

    # 3. Single-note cross-language prefix in surface lyric: zh/ba, ja/to, en/hello
    cross_resolved = _resolve_cross_lang_token(clean, config)
    if cross_resolved:
        v_tok = next(
            (t for t in reversed(cross_resolved) if _is_vowel_phoneme(t[0], config)),
            last_vowel_token,
        )
        return cross_resolved, v_tok

    # 4. Standard surface dictionary + language G2P
    resolved = _g2p_surface_for_language(clean, lang, config)
    if not resolved:
        dv = _default_vowel_token(lang, config)
        return [dv], dv

    last_vowel = next(
        (t for t in reversed(resolved) if _is_vowel_phoneme(t[0], config)),
        last_vowel_token,
    )
    return resolved, last_vowel


def _encode_phonemes_for_module(
    ph_names: list[str],
    ph_is_rest: list[bool],
    default_lang: str,
    mod_cfg: DiffSingerModuleConfig,
    bank_cfg: DiffSingerBankConfig,
    ph_langs: Optional[list[str]] = None,
) -> tuple[Any, Any]:
    """Encode phoneme name sequence into module-local (tokens[1,P], languages[1,P]) arrays."""
    import numpy as np

    vocab = mod_cfg.phoneme_to_id
    langs = mod_cfg.languages_map
    prefixes = mod_cfg.lang_prefixes
    default_lang_id = langs.get(default_lang, 0)
    sp_name, sp_id = _find_sp_token(vocab)
    ap_name, ap_id = _find_ap_token(vocab)

    tokens_out: list[int] = []
    langs_out: list[int] = []

    for idx, (ph_name, is_rest) in enumerate(zip(ph_names, ph_is_rest)):
        if is_rest or _is_sp_phoneme(ph_name):
            tokens_out.append(sp_id)
            langs_out.append(0)
            continue
        bare = ph_name.split("/", 1)[1] if "/" in ph_name else ph_name
        if ph_name in _AP_PHONEME_NAMES or bare in _AP_PHONEME_NAMES:
            tokens_out.append(ap_id)
            langs_out.append(0)
            continue

        ph_lang = ph_langs[idx] if (ph_langs is not None and idx < len(ph_langs)) else default_lang
        if "/" in ph_name:
            pfx_norm = normalize_lang_code(ph_name.split("/", 1)[0])
            if pfx_norm in ("zh", "ja", "en"):
                ph_lang = pfx_norm

        lang_repls = _get_lang_replacements(bank_cfg, ph_lang)
        hit = _resolve_phoneme_in_vocab_dict(
            ph_name,
            ph_lang,
            vocab,
            prefixes,
            lang_repls,
            allow_alias=True,
        )
        if hit is None:
            # Fallback to default vowel inside this module's vocabulary
            for cand_v in ("a", "aa", "ah", "e", "o", "i", "u"):
                hit = _resolve_phoneme_in_vocab_dict(
                    cand_v,
                    ph_lang,
                    vocab,
                    prefixes,
                    lang_repls,
                    allow_alias=True,
                )
                if hit is not None:
                    break
        if hit is None:
            mapped_name, tid = sp_name, sp_id
        else:
            mapped_name, tid = hit

        tokens_out.append(tid)
        if mapped_name == sp_name or _is_rest_or_ap_phoneme(mapped_name):
            langs_out.append(0)
        elif "/" in mapped_name:
            raw_pfx = mapped_name.split("/", 1)[0].lower()
            lid = langs.get(raw_pfx)
            if lid is None:
                norm_p = normalize_lang_code(raw_pfx)
                lid = langs.get(norm_p, default_lang_id) if norm_p else default_lang_id
            langs_out.append(lid)
        else:
            langs_out.append(langs.get(ph_lang, default_lang_id))

    return np.array([tokens_out], dtype=np.int64), np.array([langs_out], dtype=np.int64)


def _select_module_speaker_embed(
    mod_cfg: DiffSingerModuleConfig,
    chosen_speaker: Optional[str],
) -> Optional[Any]:
    """Select speaker embedding strictly from mod_cfg's own isolated embedding namespace."""
    embeds = mod_cfg.speaker_embeds
    if not embeds:
        return None
    if chosen_speaker:
        if chosen_speaker in embeds:
            return embeds[chosen_speaker]
        stem = Path(chosen_speaker).stem
        if stem in embeds:
            return embeds[stem]
        for k, vec in embeds.items():
            if Path(k).stem == stem:
                return vec
    return next(iter(embeds.values()))


def build_diffusion_sampling_inputs(
    mod_cfg: DiffSingerModuleConfig,
    *,
    target_steps: int,
    depth_override: Optional[float] = None,
    needs_depth: bool = False,
    continuous_override: Optional[bool] = None,
    respect_config_depth_flags: bool = True,
) -> dict[str, Any]:
    """Build OpenUtau-compliant diffusion sampling inputs strictly respecting use_continuous_acceleration."""
    import numpy as np

    use_cont = (
        mod_cfg.use_continuous_acceleration
        if continuous_override is None
        else bool(continuous_override)
    )
    steps = _safe_int(target_steps, 20, 1, 1000)
    max_depth = _safe_float(mod_cfg.max_depth, 1.0, 0.01, 1.0)
    req_depth = max_depth if depth_override is None else _safe_float(depth_override, max_depth, 0.01, max_depth)
    depth_ratio = max(0.01, min(max_depth, req_depth))
    want_depth = (
        bool(needs_depth or mod_cfg.use_variable_depth or mod_cfg.use_shallow_diffusion)
        if respect_config_depth_flags
        else bool(needs_depth)
    )

    if use_cont:
        out: dict[str, Any] = {"steps": np.array(steps, dtype=np.int64)}
        if want_depth:
            out["depth"] = np.array(float(depth_ratio), dtype=np.float32)
        return out

    # Discrete diffusion (use_continuous_acceleration=False): pass speedup (int64) and optional int64 depth, no steps
    if want_depth:
        raw_depth_int = max(1, int(round(depth_ratio * 1000.0)))
        speedup = max(1, raw_depth_int // steps)
        int64_depth = (raw_depth_int // speedup) * speedup
        if int64_depth < speedup:
            speedup = max(1, raw_depth_int)
            int64_depth = speedup
        return {
            "speedup": np.array(int(speedup), dtype=np.int64),
            "depth": np.array(int(int64_depth), dtype=np.int64),
        }

    speedup = max(1, 1000 // steps)
    while speedup > 1 and (1000 % speedup) != 0:
        speedup -= 1
    return {"speedup": np.array(int(speedup), dtype=np.int64)}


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
        if exp_rank == 2 and (getattr(inp, "name", "") == "spk_embed" or exp_shape[0] == 1):
            if out.shape[1] > 0:
                out = np.mean(out, axis=1, keepdims=False)
            else:
                out = np.zeros((1, out.shape[2]), dtype=dtype)
        else:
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


def _split_note_onset_and_body(
    ph_names: list[str],
    config: DiffSingerBankConfig,
) -> tuple[list[str], list[str]]:
    """Split a note's phonemes into (onset_consonants, nucleus_body) per OpenUtau DiffSingerBasePhonemizer."""
    if not ph_names or all(_is_rest_or_ap_phoneme(p) for p in ph_names):
        return [], list(ph_names)

    first_vowel = next((idx for idx, p in enumerate(ph_names) if _is_vowel_phoneme(p, config)), None)
    if first_vowel is None:
        return [], list(ph_names)

    # OpenUtau CGV rule: in Consonant-Glide-Vowel, the glide starts at the note's beat boundary
    if (
        first_vowel >= 2
        and _is_glide_phoneme(ph_names[first_vowel - 1], config)
        and not _is_vowel_phoneme(ph_names[first_vowel - 2], config)
    ):
        start_idx = first_vowel - 1
    else:
        start_idx = first_vowel

    return list(ph_names[:start_idx]), list(ph_names[start_idx:])


def _fill_rest_note_midis(
    note_midis: list[float],
    note_durs: list[int],
    note_rests: list[bool],
) -> list[float]:
    """Fill PaddedNoteTimeline rest segment MIDI values from the nearest voiced note."""
    n = len(note_midis)
    out = list(note_midis)
    real_indices = [i for i in range(n) if not note_rests[i]]
    if not real_indices:
        return out

    starts: list[int] = []
    ends: list[int] = []
    cur = 0
    for d in note_durs:
        starts.append(cur)
        cur += d
        ends.append(cur)

    for i in range(n):
        if not note_rests[i]:
            continue
        if i < real_indices[0]:
            out[i] = out[real_indices[0]]
        elif i > real_indices[-1]:
            out[i] = out[real_indices[-1]]
        else:
            prev_r = max(r for r in real_indices if r < i)
            next_r = min(r for r in real_indices if r > i)
            mid_f = 0.5 * (starts[i] + ends[i])
            dist_prev = abs(mid_f - ends[prev_r])
            dist_next = abs(starts[next_r] - mid_f)
            out[i] = out[prev_r] if dist_prev <= dist_next else out[next_r]
    return out


def _quantize_proportional_ints(weights: list[float], target: int) -> list[int]:
    """Quantize positive weights into positive integers summing exactly to target."""
    n = len(weights)
    if n == 0:
        return []
    if n == 1:
        return [max(1, target)]
    total_w = sum(weights)
    if total_w <= 0.0 or not math.isfinite(total_w):
        weights = [1.0] * n
        total_w = float(n)
    scaled = [max(1.0, (w / total_w) * target) for w in weights]
    ints = [max(1, int(math.floor(x))) for x in scaled]
    diff = target - sum(ints)
    if diff > 0:
        order = sorted(range(n), key=lambda i: scaled[i] - ints[i], reverse=True)
        for k in range(diff):
            ints[order[k % n]] += 1
    elif diff < 0:
        for _ in range(-diff):
            longest = max(range(n), key=lambda i: ints[i])
            if ints[longest] > 1:
                ints[longest] -= 1
    return ints


def _allocate_word_durations(
    word_phonemes: list[list[tuple[str, int]]] | list[list[str]],
    word_frame_durs: list[int],
    config: DiffSingerBankConfig,
    predicted_ph_dur: Optional[Any] = None,
    *,
    dur_mode: str = "rel",
) -> list[int]:
    """Allocate integer frame durations per phoneme so each word sums exactly to its musical frame length.

    For rest-headed words (e.g. [SP, c1, ...]) produced by OpenUtau Consonant Anticipation,
    onset consonants are strictly capped so they are never stretched proportionally with SP silence.
    """
    all_durs: list[int] = []
    ph_offset = 0

    for raw_phs, target_frames in zip(word_phonemes, word_frame_durs):
        phs: list[str] = [p[0] if isinstance(p, tuple) else str(p) for p in raw_phs]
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

        # Rest-headed word with anticipated onset consonants: [SP/AP, c1, ...]
        if _is_rest_or_ap_phoneme(phs[0]):
            num_cons = n - 1
            if target <= n:
                word_durs = [1] * n
                word_durs[0] += target - n
                all_durs.extend(word_durs)
                ph_offset += n
                continue

            max_total_cons = min(target - 1, num_cons * 8)
            if target <= 18:
                max_total_cons = min(max_total_cons, max(num_cons, int(round(target * 0.45))))

            if weights is None:
                per_c = max(1, min(4, max_total_cons // max(1, num_cons)))
                cons_durs = [per_c] * num_cons
            elif dur_mode == "abs":
                raw_cons = [max(1.0, w) for w in weights[1:]]
                raw_sum = sum(raw_cons)
                if raw_sum > max_total_cons:
                    cons_durs = _quantize_proportional_ints(raw_cons, max_total_cons)
                else:
                    cons_durs = [max(1, int(round(x))) for x in raw_cons]
                    while sum(cons_durs) > max_total_cons:
                        longest = max(range(num_cons), key=lambda i: cons_durs[i])
                        if cons_durs[longest] > 1:
                            cons_durs[longest] -= 1
                        else:
                            break
            else:
                prop = _quantize_proportional_ints(weights, target)
                cons_durs = prop[1:]
                if sum(cons_durs) > max_total_cons:
                    cons_durs = _quantize_proportional_ints([float(x) for x in cons_durs], max_total_cons)

            sp_dur = max(1, target - sum(cons_durs))
            word_durs = [sp_dur] + cons_durs
            all_durs.extend(word_durs)
            ph_offset += n
            continue

        if weights is None:
            # Heuristic weights: consonants get compact onset (~4 frames), vowels absorb note sustain
            vowel_indices = [i for i, p in enumerate(phs) if _is_vowel_phoneme(p, config)]
            if not vowel_indices:
                vowel_indices = [n - 1]
            cons_count = n - len(vowel_indices)
            max_cons_budget = max(cons_count, int(round(target * 0.35)))
            per_cons = max(1, min(5, max_cons_budget // max(1, cons_count))) if cons_count > 0 else 0
            rem = max(len(vowel_indices), target - per_cons * cons_count)
            base_v = rem // len(vowel_indices)
            extra = rem - base_v * len(vowel_indices)
            word_durs = []
            v_seen = 0
            for idx in range(n):
                if idx in vowel_indices:
                    add = 1 if v_seen < extra else 0
                    word_durs.append(base_v + add)
                    v_seen += 1
                else:
                    word_durs.append(per_cons)
            diff = target - sum(word_durs)
            word_durs[vowel_indices[-1]] = max(1, word_durs[vowel_indices[-1]] + diff)
            all_durs.extend(word_durs)
            ph_offset += n
            continue

        ints = _quantize_proportional_ints(weights, target)
        all_durs.extend(ints)
        ph_offset += n

    return all_durs


def _scale_frame_durations(durations: list[int], src_fps: float, dst_fps: float) -> list[int]:
    """Rescale integer frame durations across differing sample_rate/hop_size without cumulative drift."""
    if not durations or abs(src_fps - dst_fps) <= 1e-6 or src_fps <= 0.0 or dst_fps <= 0.0:
        return list(durations)
    ratio = dst_fps / src_fps
    n = len(durations)
    target_total = max(n, int(round(sum(durations) * ratio)))
    out: list[int] = []
    cum_src = 0
    prev_dst = 0
    for idx, d in enumerate(durations):
        cum_src += d
        remaining = n - idx - 1
        ideal_dst = int(round(cum_src * ratio))
        clamped_dst = max(prev_dst + 1, min(target_total - remaining, ideal_dst))
        if idx == n - 1:
            clamped_dst = target_total
        out.append(clamped_dst - prev_dst)
        prev_dst = clamped_dst
    return out


def _interp_1d_curve(arr: Any, target_len: int) -> Any:
    """Linearly interpolate a 1D curve to target_len frames."""
    import numpy as np

    flat = np.asarray(arr, dtype=np.float32).reshape(-1)
    if target_len <= 0:
        return np.zeros((0,), dtype=np.float32)
    if flat.size == target_len:
        return flat.copy()
    if flat.size == 0:
        return np.zeros((target_len,), dtype=np.float32)
    if flat.size == 1 or target_len == 1:
        return np.full((target_len,), float(flat[0]), dtype=np.float32)
    x_old = np.linspace(0.0, 1.0, flat.size, dtype=np.float64)
    x_new = np.linspace(0.0, 1.0, target_len, dtype=np.float64)
    return np.interp(x_new, x_old, flat.astype(np.float64)).astype(np.float32)


def _build_safe_variance_fallback(
    ph_names: list[str],
    ph_is_rest: list[bool],
    durations_list: list[int],
    total_frames: int,
    config: DiffSingerBankConfig,
) -> dict[str, Any]:
    """Build physically safe default dBFS variance curves (never 0.0 dB full-scale clipping)."""
    import numpy as np

    energy = np.full((total_frames,), -80.0, dtype=np.float32)
    voicing = np.full((total_frames,), -80.0, dtype=np.float32)
    breathiness = np.full((total_frames,), -80.0, dtype=np.float32)
    tension = np.zeros((total_frames,), dtype=np.float32)

    pos = 0
    for ph_name, is_rest, dur in zip(ph_names, ph_is_rest, durations_list):
        end = min(total_frames, pos + max(0, int(dur)))
        if end <= pos:
            continue
        if is_rest or _is_sp_phoneme(ph_name):
            energy[pos:end] = -80.0
            voicing[pos:end] = -80.0
            breathiness[pos:end] = -80.0
        elif _is_vowel_phoneme(ph_name, config):
            energy[pos:end] = -16.0
            voicing[pos:end] = -16.0
            breathiness[pos:end] = -48.0
        else:
            energy[pos:end] = -28.0
            voicing[pos:end] = -42.0
            breathiness[pos:end] = -42.0
        pos = end

    return {
        "energy": energy[None, :],
        "voicing": voicing[None, :],
        "breathiness": breathiness[None, :],
        "tension": tension[None, :],
    }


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


def _derive_vocoder_cache_key(voc_dir: Path, fallback_name: str) -> str:
    """Derive a stable vocoder cache key matching evict_bank() for both vocoders/<id> and singers/<id>/dsvocoder."""
    res = voc_dir.resolve()
    parts = res.parts
    for idx in range(len(parts) - 2, -1, -1):
        p_low = parts[idx].lower()
        if p_low == "singers":
            return f"local:{parts[idx + 1]}"
        if p_low == "vocoders":
            return parts[idx + 1]
    return res.name or fallback_name


def _is_cached_bank_fresh(cached_cfg: DiffSingerBankConfig, bank_dir: Path) -> bool:
    """Fast O(1) stat freshness check so warm renders skip re-parsing 36 MiB dsdicts."""
    try:
        root = bank_dir.resolve()
    except OSError:
        return False
    if cached_cfg.root_dir != root:
        return False
    sig_parts = [str(cached_cfg.bank_id)]
    for p in (
        cached_cfg.acoustic_path,
        cached_cfg.linguistic_path,
        cached_cfg.dur_path,
        cached_cfg.pitch_path,
        cached_cfg.pitch_linguistic_path,
        cached_cfg.variance_path,
        cached_cfg.variance_linguistic_path,
    ):
        if p is not None:
            if not p.is_file() or _is_reparse_or_symlink(p):
                return False
            try:
                st = p.stat()
            except OSError:
                return False
            sig_parts.append(f"{p.name}:{st.st_size}:{int(st.st_mtime)}")
    return "|".join(sig_parts) == cached_cfg.mtime_sig


def _tukey_window(length: int, alpha: float = 0.35) -> Any:
    """Smooth flat-top Tukey taper window that is strictly 0 at both endpoints for click-free retake splices."""
    import numpy as np

    n = int(length)
    if n <= 0:
        return np.zeros((0,), dtype=np.float32)
    if n <= 2:
        return np.ones((n,), dtype=np.float32)
    if n <= 6:
        return np.hanning(n).astype(np.float32)
    a = max(0.05, min(1.0, float(alpha)))
    x = np.linspace(0.0, 1.0, n, dtype=np.float64)
    w = np.ones((n,), dtype=np.float64)
    left = x < (a * 0.5)
    right = x > (1.0 - a * 0.5)
    w[left] = 0.5 * (1.0 - np.cos(2.0 * np.pi * x[left] / a))
    w[right] = 0.5 * (1.0 - np.cos(2.0 * np.pi * (1.0 - x[right]) / a))
    w[0] = 0.0
    w[-1] = 0.0
    return w.astype(np.float32)


def _seeded_smooth_phrase_offset(
    length: int,
    fps: float,
    seed: int,
    amplitude: float,
    *,
    voiced_mask: Optional[Any] = None,
) -> Any:
    """Deterministic smooth musical phrase variation curve (zero at region edges via Tukey taper)."""
    import numpy as np

    n = int(length)
    if n <= 0 or amplitude <= 0.0:
        return np.zeros((max(0, n),), dtype=np.float32)
    rng = np.random.default_rng(int(seed) & 0x7FFFFFFF)
    t = np.arange(n, dtype=np.float64) / max(1.0, float(fps))
    dur_s = max(0.05, n / max(1.0, float(fps)))
    curve = np.zeros((n,), dtype=np.float64)
    # Combine 3 low-frequency musical contour harmonics
    for freq_lo, freq_hi, weight in ((0.45 / dur_s, 1.4 / dur_s, 0.55), (1.1, 2.6, 0.30), (2.2, 4.2, 0.15)):
        f = float(rng.uniform(min(freq_lo, freq_hi), max(freq_lo, freq_hi)))
        phi = float(rng.uniform(0.0, 2.0 * math.pi))
        sign = 1.0 if rng.random() >= 0.5 else -1.0
        curve += sign * weight * np.sin(2.0 * np.pi * f * t + phi)
    peak = float(np.max(np.abs(curve))) if n else 0.0
    if peak > 1e-6:
        curve = curve / peak
    win = _tukey_window(n, alpha=0.38).astype(np.float64)
    out = curve * win * float(amplitude)
    if voiced_mask is not None:
        vm = np.asarray(voiced_mask, dtype=np.float64).reshape(-1)
        if vm.size == n:
            out = out * vm
    return out.astype(np.float32)


def _build_module_speaker_tensor(
    mod_cfg: DiffSingerModuleConfig,
    chosen_speaker: Optional[str],
    morph_target_speaker: Optional[str],
    morph_curve_ac: Optional[Any],
    target_len: int,
) -> Optional[Any]:
    """Return either a static 1D speaker vector or a frame-wise [1, T, H] morphed speaker embedding."""
    import numpy as np

    spk_a = _select_module_speaker_embed(mod_cfg, chosen_speaker)
    if spk_a is None:
        return None
    if not morph_target_speaker or morph_curve_ac is None or len(mod_cfg.speaker_embeds) < 2:
        return spk_a
    if morph_target_speaker == chosen_speaker:
        return spk_a
    # Verify morph_target_speaker actually resolves in this module's embedding table
    spk_b: Optional[Any] = None
    if morph_target_speaker in mod_cfg.speaker_embeds:
        spk_b = mod_cfg.speaker_embeds[morph_target_speaker]
    else:
        stem = Path(morph_target_speaker).stem
        if stem in mod_cfg.speaker_embeds:
            spk_b = mod_cfg.speaker_embeds[stem]
        else:
            for k, vec in mod_cfg.speaker_embeds.items():
                if Path(k).stem == stem:
                    spk_b = vec
                    break
    if spk_b is None:
        return spk_a
    a_arr = np.asarray(spk_a, dtype=np.float32).reshape(-1)
    b_arr = np.asarray(spk_b, dtype=np.float32).reshape(-1)
    if a_arr.shape != b_arr.shape:
        return spk_a
    w_arr = np.clip(_interp_1d_curve(morph_curve_ac, max(1, int(target_len))), 0.0, 1.0)
    if not np.any(w_arr > 1e-4):
        return spk_a
    blended = (1.0 - w_arr[:, None]) * a_arr[None, :] + w_arr[:, None] * b_arr[None, :]
    return np.ascontiguousarray(blended[None, :, :], dtype=np.float32)


def _apply_phoneme_timing_overrides(
    durations_list: list[int],
    word_entries: list[list[tuple[str, float, bool, str, Optional[str], bool]]],
    word_frame_durs: list[int],
    note_dur_list: list[int],
    config: DiffSingerBankConfig,
    ac_fps: float,
    params: Optional[TrackParams],
) -> tuple[list[int], list[int], list[int]]:
    """Adjust consonant/vowel frame counts per note while preserving total timeline frame count."""
    if params is None or not params.phoneme_overrides:
        return durations_list, word_frame_durs, note_dur_list

    overrides = params.phoneme_overrides
    durs = list(durations_list)
    w_durs = list(word_frame_durs)
    n_durs = list(note_dur_list)
    num_words = len(word_entries)

    # Precompute word phoneme start indices
    w_starts: list[int] = []
    off = 0
    for entries in word_entries:
        w_starts.append(off)
        off += len(entries)

    def _rescale_subset(idxs: list[int], new_total: int) -> None:
        if not idxs:
            return
        weights = [float(max(1, durs[i])) for i in idxs]
        quant = _quantize_proportional_ints(weights, max(len(idxs), int(new_total)))
        for idx_i, qv in zip(idxs, quant):
            durs[idx_i] = qv

    for w_idx in range(num_words):
        entries = word_entries[w_idx]
        base = w_starts[w_idx]
        if not entries:
            continue

        # Case A: Anticipated onset consonants sitting at the tail of word w_idx (belonging to next note)
        tail_onset: list[int] = []
        tail_nid: Optional[str] = None
        for local_i in range(len(entries) - 1, -1, -1):
            _ph, _m, _r, _l, nid, is_onset = entries[local_i]
            if is_onset and nid is not None:
                if tail_nid is None:
                    tail_nid = nid
                    tail_onset.append(base + local_i)
                elif nid == tail_nid:
                    tail_onset.append(base + local_i)
                else:
                    break
            else:
                break
        tail_onset.reverse()

        if tail_onset and tail_nid and tail_nid in overrides:
            ov = overrides[tail_nid]
            if abs(ov.consonant_scale - 1.0) > 1e-4 or abs(ov.vowel_offset_ms) > 1e-3:
                head_idxs = [base + i for i in range(len(entries) - len(tail_onset))]
                orig_c = sum(durs[i] for i in tail_onset)
                scaled_c = max(len(tail_onset), int(round(orig_c * float(ov.consonant_scale))))
                shift_f = int(round((float(ov.vowel_offset_ms) / 1000.0) * ac_fps))

                # Identify next word's vowel nucleus (same note) for vowel_offset_ms and overflow borrow
                next_vowel_idx: Optional[int] = None
                if w_idx + 1 < num_words:
                    nxt_entries = word_entries[w_idx + 1]
                    nxt_base = w_starts[w_idx + 1]
                    for li, ent in enumerate(nxt_entries):
                        if ent[4] == tail_nid and _is_vowel_phoneme(ent[0], config):
                            next_vowel_idx = nxt_base + li
                            break
                    if next_vowel_idx is None and nxt_entries and nxt_entries[0][4] == tail_nid:
                        next_vowel_idx = nxt_base

                # 1. Apply consonant_scale preferentially against head_idxs (keeps beat boundary stable)
                delta_scale = scaled_c - orig_c
                cur_c = orig_c
                if delta_scale != 0:
                    head_avail = sum(max(0, durs[i] - 1) for i in head_idxs)
                    if delta_scale > 0:
                        from_head = min(delta_scale, head_avail)
                        rem = delta_scale - from_head
                        if from_head > 0 and head_idxs:
                            _rescale_subset(head_idxs, sum(durs[i] for i in head_idxs) - from_head)
                            cur_c += from_head
                        if rem > 0 and next_vowel_idx is not None and durs[next_vowel_idx] > 1:
                            from_next = min(rem, durs[next_vowel_idx] - 1)
                            durs[next_vowel_idx] -= from_next
                            w_durs[w_idx] += from_next
                            w_durs[w_idx + 1] -= from_next
                            if w_idx + 1 < len(n_durs):
                                n_durs[w_idx] += from_next
                                n_durs[w_idx + 1] -= from_next
                            cur_c += from_next
                    else:
                        shrink = min(-delta_scale, max(0, cur_c - len(tail_onset)))
                        if shrink > 0 and head_idxs:
                            _rescale_subset(head_idxs, sum(durs[i] for i in head_idxs) + shrink)
                            cur_c -= shrink

                # 2. Apply vowel_offset_ms across the boundary between onset consonant and its vowel nucleus
                if shift_f != 0 and next_vowel_idx is not None:
                    if shift_f > 0:
                        take = min(shift_f, max(0, durs[next_vowel_idx] - 1))
                        if take > 0:
                            durs[next_vowel_idx] -= take
                            w_durs[w_idx] += take
                            w_durs[w_idx + 1] -= take
                            if w_idx + 1 < len(n_durs):
                                n_durs[w_idx] += take
                                n_durs[w_idx + 1] -= take
                            cur_c += take
                    else:
                        give = min(-shift_f, max(0, cur_c - len(tail_onset)))
                        if give > 0:
                            durs[next_vowel_idx] += give
                            w_durs[w_idx] -= give
                            w_durs[w_idx + 1] += give
                            if w_idx + 1 < len(n_durs):
                                n_durs[w_idx] -= give
                                n_durs[w_idx + 1] += give
                            cur_c -= give

                _rescale_subset(tail_onset, cur_c)

        # Case B: Non-anticipated consonants remaining inside the note's own word
        own_head_len = len(entries) - len(tail_onset)
        if own_head_len >= 2:
            own_nid = entries[0][4]
            if own_nid and own_nid in overrides:
                ov = overrides[own_nid]
                if abs(ov.consonant_scale - 1.0) > 1e-4 or abs(ov.vowel_offset_ms) > 1e-3:
                    cons_idxs = [
                        base + i
                        for i in range(own_head_len)
                        if not _is_vowel_phoneme(entries[i][0], config) and not _is_rest_or_ap_phoneme(entries[i][0])
                    ]
                    vowel_idxs = [
                        base + i
                        for i in range(own_head_len)
                        if _is_vowel_phoneme(entries[i][0], config)
                    ]
                    if cons_idxs and vowel_idxs:
                        orig_c = sum(durs[i] for i in cons_idxs)
                        orig_v = sum(durs[i] for i in vowel_idxs)
                        shift_f = int(round((float(ov.vowel_offset_ms) / 1000.0) * ac_fps))
                        desired_c = max(len(cons_idxs), int(round(orig_c * float(ov.consonant_scale))) + shift_f)
                        max_c = orig_c + orig_v - len(vowel_idxs)
                        new_c = max(len(cons_idxs), min(max_c, desired_c))
                        new_v = orig_c + orig_v - new_c
                        _rescale_subset(cons_idxs, new_c)
                        _rescale_subset(vowel_idxs, new_v)

    return durs, w_durs, n_durs


@dataclass
class _PreparedTimeline:
    lang: str
    tpb: int
    frame_rate: float
    base_sec: float
    start_tick: int
    end_tick: int
    lead_in_word_frames: int
    note_ids_rendered: list[str]
    word_entries: list[list[tuple[str, float, bool, str, Optional[str], bool]]]
    word_frame_durs: list[int]
    note_midi_list: list[float]
    note_dur_list: list[int]
    note_rest_list: list[bool]
    cache_sig_notes: list[tuple[int, int, int, str, tuple[str, ...]]]
    tempo_segments: list[tuple[int, float, float]]

    def tick_to_sec(self, tick: float) -> float:
        clamped = max(0.0, min(float(_MAX_TICK), float(tick)))
        lo, hi = 0, len(self.tempo_segments) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.tempo_segments[mid][0] <= clamped:
                lo = mid
            else:
                hi = mid - 1
        seg_tick, seg_bpm, seg_sec = self.tempo_segments[lo]
        return seg_sec + (clamped - seg_tick) * (60.0 / (seg_bpm * self.tpb))

    def sec_to_tick(self, sec: float) -> float:
        s = float(sec)
        if s <= self.tempo_segments[0][2]:
            seg_tick, seg_bpm, seg_sec = self.tempo_segments[0]
            t = seg_tick + (s - seg_sec) * (seg_bpm * self.tpb / 60.0)
            return max(0.0, min(float(_MAX_TICK), t))
        lo, hi = 0, len(self.tempo_segments) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.tempo_segments[mid][2] <= s:
                lo = mid
            else:
                hi = mid - 1
        seg_tick, seg_bpm, seg_sec = self.tempo_segments[lo]
        t = seg_tick + (s - seg_sec) * (seg_bpm * self.tpb / 60.0)
        return max(0.0, min(float(_MAX_TICK), t))


def _soft_clamp_acoustic_midi(
    midi_arr: Any,
    *,
    hi_knee: float = 86.0,
    hi_ceil: float = 89.5,
    lo_knee: float = 36.0,
    lo_floor: float = 33.0,
) -> Any:
    """Bit-exact identity in [36, 86] MIDI; smooth C1 asymptote only at extreme out-of-range pitches."""
    import numpy as np

    arr = np.asarray(midi_arr, dtype=np.float32)
    if arr.size == 0:
        return arr.copy()
    has_hi = bool(np.any(arr > hi_knee))
    has_lo = bool(np.any(arr < lo_knee))
    if not has_hi and not has_lo:
        return arr.copy()
    out = arr.astype(np.float64, copy=True)
    if has_hi:
        hi_span = max(0.5, hi_ceil - hi_knee)
        m_hi = out > hi_knee
        out[m_hi] = hi_knee + hi_span * np.tanh((out[m_hi] - hi_knee) / hi_span)
    if has_lo:
        lo_span = max(0.5, lo_knee - lo_floor)
        m_lo = out < lo_knee
        out[m_lo] = lo_knee - lo_span * np.tanh((lo_knee - out[m_lo]) / lo_span)
    return out.astype(np.float32)


def _apply_high_f0_vocoder_rescue(
    waveform: Any,
    sample_rate: int,
    final_midi: Any,
    voiced_mask: Any,
) -> Any:
    """Compensate NSF-HiFiGAN high-register energy rolloff above C6 (MIDI 84); bit-exact passthrough <= 84."""
    import numpy as np

    if waveform.size == 0 or final_midi.size == 0:
        return waveform
    midi_f64 = np.nan_to_num(
        np.asarray(final_midi, dtype=np.float64).reshape(-1),
        nan=60.0,
        posinf=115.0,
        neginf=20.0,
    )
    if not np.any(midi_f64 > 84.0):
        return waveform

    vm = np.asarray(voiced_mask, dtype=np.float64).reshape(-1)
    if vm.size != midi_f64.size:
        vm = _interp_1d_curve(vm.astype(np.float32), midi_f64.size).astype(np.float64)
    excess = np.maximum(0.0, midi_f64 - 84.0)
    gain_db_frames = np.minimum(14.0, 2.0 * excess) * np.clip(vm, 0.0, 1.0)
    if not np.any(gain_db_frames > 0.05):
        return waveform

    n = waveform.size
    x_old = np.linspace(0.0, 1.0, gain_db_frames.size, dtype=np.float64)
    x_new = np.linspace(0.0, 1.0, n, dtype=np.float64)
    gain_db_s = np.interp(x_new, x_old, gain_db_frames)
    y = np.nan_to_num(waveform.astype(np.float64), nan=0.0, posinf=1.0, neginf=-1.0)
    y = y * np.power(10.0, gain_db_s / 20.0)
    abs_y = np.abs(y)
    over = abs_y > 0.94
    if np.any(over):
        y[over] = np.sign(y[over]) * (0.94 + 0.05 * np.tanh((abs_y[over] - 0.94) / 0.05))
    return y.astype(np.float32)


def _estimate_stage13_entry_bytes(entry: dict[str, Any]) -> int:
    """Estimate memory footprint (bytes) of a cached Stage 1-3 entry, deduplicating shared ndarrays."""
    import numpy as np

    seen: set[int] = set()

    def _walk(obj: Any) -> int:
        if obj is None:
            return 0
        if isinstance(obj, np.ndarray):
            oid = id(obj)
            if oid in seen:
                return 0
            seen.add(oid)
            return int(obj.nbytes)
        if isinstance(obj, dict):
            oid = id(obj)
            if oid in seen:
                return 0
            seen.add(oid)
            return sum(_walk(v) for v in obj.values())
        if isinstance(obj, (list, tuple)):
            return len(obj) * 8 + sum(_walk(v) for v in obj if isinstance(v, (np.ndarray, dict, list, tuple)))
        return 0

    return max(64, _walk(entry))


class DiffSingerEngine:
    """Thread-safe universal OpenUtau DiffSinger ONNX inference engine with LRU session & WAV caches."""

    def __init__(self) -> None:
        self._session_lock = threading.Lock()
        self._cache_lock = threading.Lock()
        self._bank_load_locks: dict[str, threading.Lock] = {}
        self._vocoder_load_locks: dict[str, threading.Lock] = {}
        self._tls = threading.local()
        self._bank_cache: OrderedDict[str, LoadedDiffSingerBank] = OrderedDict()
        self._vocoder_cache: OrderedDict[str, LoadedVocoder] = OrderedDict()
        self._bank_gen: dict[str, int] = {}
        self._vocoder_gen: dict[str, int] = {}
        self._compute_epoch: int = 0
        self._wav_cache: OrderedDict[str, bytes] = OrderedDict()
        self._wav_lead_in_cache: dict[str, float] = {}
        self._wav_cache_bytes: int = 0
        self._bank_cache_keys: dict[str, set[str]] = {}
        self._stage13_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._stage13_entry_bytes: dict[str, int] = {}
        self._stage13_cache_bytes: int = 0
        self._bank_stage13_keys: dict[str, set[str]] = {}
        self._variance_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._bank_variance_keys: dict[str, set[str]] = {}
        self._retake_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._bank_retake_keys: dict[str, set[str]] = {}

    def get_runtime_info(self) -> dict[str, Any]:
        return get_onnx_runtime_info()

    def reconfigure_compute(self) -> dict[str, Any]:
        """Drop cached ONNX sessions so subsequent renders recreate them on the new device/thread config."""
        with self._session_lock:
            self._compute_epoch += 1
            for bid in list(self._bank_cache.keys()):
                self._bank_gen[bid] = self._bank_gen.get(bid, 0) + 1
            for vid in list(self._vocoder_cache.keys()):
                self._vocoder_gen[vid] = self._vocoder_gen.get(vid, 0) + 1
            self._bank_cache.clear()
            self._vocoder_cache.clear()
        return self.get_runtime_info()

    def _extract_bank_expression_capabilities(self, loaded_bank: LoadedDiffSingerBank) -> dict[str, Any]:
        ac_in = {inp.name for inp in loaded_bank.acoustic_session.get_inputs()}
        p_in = (
            {inp.name for inp in loaded_bank.pitch_session.get_inputs()}
            if loaded_bank.pitch_session is not None
            else set()
        )
        speakers = list(loaded_bank.config.speakers)

        native_channels: list[str] = ["pitch_dev", "pitch_abs"]
        if "expr" in p_in:
            native_channels.append("expr")
        if "energy" in ac_in:
            native_channels.append("dynamics")
        if "tension" in ac_in:
            native_channels.append("tension")
        if "breathiness" in ac_in:
            native_channels.append("breathiness")
        if "voicing" in ac_in:
            native_channels.append("voicing")
        if "gender" in ac_in:
            native_channels.append("gender")
        if "velocity" in ac_in:
            native_channels.append("velocity")
        if len(speakers) >= 2 and "spk_embed" in ac_in:
            native_channels.append("timbre_morph")

        dsp_channels: list[str] = ["vibrato_depth", "vibrato_rate"]
        if "dynamics" not in native_channels:
            dsp_channels.append("dynamics")
        for ch in ("tension", "breathiness", "voicing", "gender"):
            if ch not in native_channels:
                dsp_channels.append(ch)
        dsp_channels.append("growl")

        return {
            "native_channels": native_channels,
            "dsp_channels": dsp_channels,
            "speakers": speakers,
            "supports_retake": bool(
                loaded_bank.pitch_session is not None or loaded_bank.variance_session is not None
            ),
            "supports_phoneme_timing": True,
        }

    def get_bank_expression_capabilities(self, bank_id: str) -> dict[str, Any]:
        """Inspect real acoustic/pitch/variance ONNX inputs and speakers to report native vs DSP channels."""
        validate_bank_id(bank_id)
        loaded_bank, _ = self._get_or_load_bank(bank_id)
        return self._extract_bank_expression_capabilities(loaded_bank)

    def evict_bank(self, bank_id: str) -> None:
        """Evict cached ONNX sessions (including local/shared vocoders) and rendered WAV entries."""
        local_voc_key = f"local:{bank_id}"
        # Strict lock ordering: _session_lock -> _cache_lock (never reversed)
        with self._session_lock:
            self._bank_gen[bank_id] = self._bank_gen.get(bank_id, 0) + 1
            self._bank_cache.pop(bank_id, None)

            self._vocoder_gen[local_voc_key] = self._vocoder_gen.get(local_voc_key, 0) + 1
            had_local_voc = self._vocoder_cache.pop(local_voc_key, None) is not None

            self._vocoder_gen[bank_id] = self._vocoder_gen.get(bank_id, 0) + 1
            had_shared_voc = self._vocoder_cache.pop(bank_id, None) is not None

            with self._cache_lock:
                keys = self._bank_cache_keys.pop(bank_id, set())
                for k in keys:
                    removed = self._wav_cache.pop(k, None)
                    self._wav_lead_in_cache.pop(k, None)
                    if removed is not None:
                        self._wav_cache_bytes = max(0, self._wav_cache_bytes - len(removed))
                for s_key in self._bank_stage13_keys.pop(bank_id, set()):
                    if self._stage13_cache.pop(s_key, None) is not None:
                        ev_b = self._stage13_entry_bytes.pop(s_key, 0)
                        self._stage13_cache_bytes = max(0, self._stage13_cache_bytes - ev_b)
                for v_key in self._bank_variance_keys.pop(bank_id, set()):
                    self._variance_cache.pop(v_key, None)
                for r_key in self._bank_retake_keys.pop(bank_id, set()):
                    self._retake_cache.pop(r_key, None)
                if had_local_voc or had_shared_voc or bank_id in (DEFAULT_VOCODER_ID, "chiaki_vocoder"):
                    self._wav_cache.clear()
                    self._wav_lead_in_cache.clear()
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
                self._wav_lead_in_cache.clear()
                self._wav_cache_bytes = 0
                self._bank_cache_keys.clear()
                self._stage13_cache.clear()
                self._stage13_entry_bytes.clear()
                self._stage13_cache_bytes = 0
                self._bank_stage13_keys.clear()
                self._variance_cache.clear()
                self._bank_variance_keys.clear()
                self._retake_cache.clear()
                self._bank_retake_keys.clear()

    def _get_bank_load_lock(self, bank_id: str) -> threading.Lock:
        with self._session_lock:
            lock = self._bank_load_locks.get(bank_id)
            if lock is None:
                lock = threading.Lock()
                self._bank_load_locks[bank_id] = lock
            return lock

    def _get_vocoder_load_lock(self, voc_key: str) -> threading.Lock:
        with self._session_lock:
            lock = self._vocoder_load_locks.get(voc_key)
            if lock is None:
                lock = threading.Lock()
                self._vocoder_load_locks[voc_key] = lock
            return lock

    def _get_or_load_bank(self, bank_id: str) -> tuple[LoadedDiffSingerBank, int]:
        validate_bank_id(bank_id)
        with self._session_lock:
            gen_before = self._bank_gen.get(bank_id, 0)

        bank_dir = voicebank_manager.get_installed_bank_dir(bank_id)
        if bank_dir is None:
            raise FileNotFoundError(t("audio.ds.bank_not_installed", bank_id=bank_id))

        with self._session_lock:
            if self._bank_gen.get(bank_id, 0) == gen_before:
                cached = self._bank_cache.get(bank_id)
                if cached is not None and _is_cached_bank_fresh(cached.config, bank_dir):
                    self._bank_cache.move_to_end(bank_id)
                    return cached, gen_before

        # Lock order: bank_load_lock -> _session_lock -> _cache_lock (never reversed)
        bank_lock = self._get_bank_load_lock(bank_id)
        with bank_lock:
            with self._session_lock:
                gen_before = self._bank_gen.get(bank_id, 0)
                epoch_before = self._compute_epoch
                cached = self._bank_cache.get(bank_id)
                if cached is not None and _is_cached_bank_fresh(cached.config, bank_dir):
                    self._bank_cache.move_to_end(bank_id)
                    return cached, gen_before

            config = parse_bank_config(bank_dir, bank_id)
            if config.acoustic_path is None:
                raise RuntimeError(t("audio.ds.missing_acoustic_model", bank_id=bank_id))

            with self._session_lock:
                if self._bank_gen.get(bank_id, 0) == gen_before:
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
                if config.dur_config is not None:
                    config.dur_config.dur_type = config.dur_mode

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
                if self._bank_gen.get(bank_id, 0) == gen_before and self._compute_epoch == epoch_before:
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
                raise RuntimeError(t("audio.ds.missing_shared_vocoder"))
            voc_key = _derive_vocoder_cache_key(voc_dir, voc_dir.name)

        with self._session_lock:
            voc_gen_before = self._vocoder_gen.get(voc_key, 0)
            cached = self._vocoder_cache.get(voc_key)
            if cached is not None and cached.root_dir == voc_dir.resolve():
                self._vocoder_cache.move_to_end(voc_key)
                return cached, voc_gen_before

        # Lock order: vocoder_load_lock -> _session_lock -> _cache_lock (never reversed)
        voc_lock = self._get_vocoder_load_lock(voc_key)
        with voc_lock:
            with self._session_lock:
                voc_gen_before = self._vocoder_gen.get(voc_key, 0)
                epoch_before = self._compute_epoch
                cached = self._vocoder_cache.get(voc_key)
                if cached is not None and cached.root_dir == voc_dir.resolve():
                    self._vocoder_cache.move_to_end(voc_key)
                    return cached, voc_gen_before

            voc_cfg = _read_yaml(voc_dir / "vocoder.yaml") or _read_yaml(voc_dir / "config.yaml")
            voc_boundary = config.root_dir if config.local_vocoder_dir is not None else voc_dir
            model_path: Optional[Path] = None
            if isinstance(voc_cfg.get("model"), str):
                model_path = _safe_resolve_inside(voc_dir, voc_cfg["model"], voc_boundary)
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
                raise RuntimeError(t("audio.ds.vocoder_missing_onnx"))

            sess = _create_ort_session(model_path)
            sr = _safe_int(voc_cfg.get("sample_rate"), config.sample_rate or 44100, 8000, 96000)
            hop = _safe_int(voc_cfg.get("hop_size"), config.hop_size or 512, 32, 4096)
            mels = _safe_int(voc_cfg.get("num_mel_bins"), config.num_mel_bins or 128, 16, 512)
            mbase = _parse_mel_base(voc_cfg.get("mel_base"))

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
                if self._vocoder_gen.get(voc_key, 0) == voc_gen_before and self._compute_epoch == epoch_before:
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
        first_lang = _resolve_note_effective_language(notes[0], lang, cfg) if notes else lang
        last_vowel = _default_vowel_token(first_lang, cfg)
        out: list[list[str]] = []
        for n in notes:
            raw_lyr = n.custom_lyric if n.custom_lyric is not None else n.lyric
            note_lang = _resolve_note_effective_language(n, lang, cfg)
            explicit_ph = _resolve_effective_explicit_phoneme(n, note_lang, raw_lyr or "")
            phs, last_vowel = resolve_note_phonemes(
                raw_lyr or "",
                language=note_lang,
                is_slur=bool(n.is_slur),
                explicit_phoneme=explicit_ph,
                last_vowel_token=last_vowel,
                config=cfg,
            )
            out.append([name for name, _ in phs])
        return out

    def _prepare_note_timeline(
        self,
        config: DiffSingerBankConfig,
        notes: list[NoteItem],
        tempos: list[TempoPoint],
        *,
        language: Literal["ja", "zh", "en"] = "ja",
        ticks_per_beat: int = 480,
    ) -> _PreparedTimeline:
        lang = normalize_lang_code(language) or "ja"
        valid_notes = sorted(
            [n for n in notes if not n.is_skipped and n.length > 0],
            key=lambda x: (x.start_pos, x.key_number),
        )[:_MAX_NOTES]
        if not valid_notes:
            raise ValueError(t("audio.ds.no_active_notes"))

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
        frame_ms = 1000.0 / frame_rate
        base_sec = _tick_to_sec(valid_notes[0].start_pos)
        max_frames = int(_MAX_RENDER_SECONDS * frame_rate)

        sp_name = _find_sp_token(config.phoneme_to_id)[0]
        first_note_lang = _resolve_note_effective_language(valid_notes[0], lang, config)
        last_vowel = _default_vowel_token(first_note_lang, config)
        last_vowel_lang = first_note_lang

        # Step 1: Collect musical timeline items using OpenUtau cumulative frame rounding (zero drift)
        # Each entry: [onset_phs, body_phs, dur_frames, midi_val, is_rest, item_lang, note_id]
        raw_items: list[list[Any]] = [
            [[], [sp_name], _HEAD_FRAMES, float(max(24, min(108, int(valid_notes[0].key_number)))), True, lang, None]
        ]
        cache_sig_notes: list[tuple[int, int, int, str, tuple[str, ...]]] = []
        note_ids_rendered: list[str] = []
        start_tick = max(0, int(valid_notes[0].start_pos))
        end_tick = start_tick

        cursor_frame = 0
        for n in valid_notes:
            n_start = max(0, min(_MAX_TICK, int(n.start_pos)))
            n_end = min(_MAX_TICK, n_start + max(1, int(n.length)))
            s_sec = _tick_to_sec(n_start) - base_sec
            e_sec = _tick_to_sec(n_end) - base_sec
            if not (math.isfinite(s_sec) and math.isfinite(e_sec)):
                continue
            # Cumulative frame quantization from phrase origin (zero cumulative drift)
            start_f = max(0, int(round((s_sec * 1000.0) / frame_ms)))
            end_f = max(start_f + 2, int(round((e_sec * 1000.0) / frame_ms)))
            if start_f >= max_frames:
                break
            end_f = min(end_f, max_frames)
            if start_f < cursor_frame:
                start_f = cursor_frame
            if end_f - start_f < 2:
                continue

            gap = start_f - cursor_frame
            midi_val = float(max(24, min(108, int(n.key_number))))
            if gap >= _MIN_REST_SP_FRAMES:
                raw_items.append([[], [sp_name], gap, midi_val, True, lang, None])
                cursor_frame = start_f
            elif gap > 0:
                if len(raw_items) > 1:
                    raw_items[-1][2] += gap
                    cursor_frame = start_f
                else:
                    start_f = cursor_frame

            dur_f = max(2, end_f - start_f)
            raw_lyr = n.custom_lyric if n.custom_lyric is not None else n.lyric
            note_lang = _resolve_note_effective_language(n, lang, config)
            explicit_ph = _resolve_effective_explicit_phoneme(n, note_lang, raw_lyr or "")
            clean_lyr = (raw_lyr or "").strip()[:_MAX_NOTE_TEXT_CHARS]
            is_slur_note = bool(n.is_slur) or clean_lyr in ("-", "ー", "−", "—", "~", "～")
            phs, last_vowel = resolve_note_phonemes(
                raw_lyr or "",
                language=note_lang,
                is_slur=bool(n.is_slur),
                explicit_phoneme=explicit_ph,
                last_vowel_token=last_vowel,
                config=config,
            )
            ph_names_note = [p for p, _ in phs]
            note_is_rest = all(_is_rest_or_ap_phoneme(p) for p in ph_names_note)
            if is_slur_note and not note_is_rest:
                item_lang = last_vowel_lang
            else:
                item_lang = note_lang
                if not note_is_rest and any(_is_vowel_phoneme(p, config) for p in ph_names_note):
                    last_vowel_lang = note_lang
            if note_is_rest:
                onset_phs: list[str] = []
                body_phs = ph_names_note[:dur_f]
            else:
                onset_phs, body_phs = _split_note_onset_and_body(ph_names_note, config)
                if not body_phs:
                    body_phs = ph_names_note[-1:]
                    onset_phs = ph_names_note[:-1]
                if len(body_phs) > dur_f:
                    body_phs = body_phs[:dur_f]

            raw_items.append([onset_phs, body_phs, dur_f, midi_val, note_is_rest, item_lang, n.id])
            cache_sig_notes.append((start_f, dur_f, int(midi_val), item_lang, tuple(ph_names_note)))
            note_ids_rendered.append(n.id)
            if n_end > end_tick:
                end_tick = n_end
            cursor_frame = start_f + dur_f

        if not cache_sig_notes:
            raise ValueError(t("audio.ds.no_renderable_notes_in_window"))

        # Initial head word budget (refined after dsdur predicts exact unstretched Note 0 onset consonants)
        first_onset_count = len(raw_items[1][0]) if len(raw_items) > 1 else 0
        raw_items[0][2] = _HEAD_FRAMES + (4 * first_onset_count if first_onset_count > 0 else 0)
        lead_in_word_frames = int(raw_items[0][2])

        raw_items.append([[], [sp_name], _TAIL_OUT_FRAMES, float(raw_items[-1][3]), True, lang, None])

        # Step 2: Build PaddedNoteTimeline (fill rest MIDI from nearest voiced note, mark SP/AP rest=True)
        note_dur_list: list[int] = [int(it[2]) for it in raw_items]
        note_rest_list: list[bool] = [bool(it[4]) for it in raw_items]
        note_midi_list: list[float] = _fill_rest_note_midis(
            [float(it[3]) for it in raw_items],
            note_dur_list,
            note_rest_list,
        )
        for idx_it, m_val in enumerate(note_midi_list):
            raw_items[idx_it][3] = m_val

        # Step 3: Apply OpenUtau Consonant Anticipation to form WordDivAndDur groups
        # Per OpenUtau DiffSingerBasePhonemizer.cs:456, ph_midi of every phoneme in a word
        # carries the owning word's tone (word_entries[-1] tone for anticipated consonants).
        # Each phoneme entry: (ph_name, owning_word_midi, ph_is_rest, ph_lang, source_note_id, is_onset)
        word_entries: list[list[tuple[str, float, bool, str, Optional[str], bool]]] = [
            [(p, note_midi_list[0], True, lang, None, False) for p in raw_items[0][1]]
        ]
        word_frame_durs: list[int] = [note_dur_list[0]]

        for idx_it in range(1, len(raw_items)):
            onset_phs, body_phs, dur_f, m_val, is_rest, item_lang, nid = raw_items[idx_it]
            leftover_onset: list[str] = []
            if onset_phs:
                owning_midi = word_entries[-1][0][1] if word_entries[-1] else m_val
                if idx_it == 1:
                    # Word 0 has 500ms dsdur headroom in OpenUtau: anticipate all Note 0 onset consonants
                    for c_ph in onset_phs:
                        word_entries[-1].append((c_ph, owning_midi, False, item_lang, nid, True))
                else:
                    spare = word_frame_durs[-1] - len(word_entries[-1])
                    move_n = min(len(onset_phs), max(0, spare))
                    for c_ph in onset_phs[:move_n]:
                        word_entries[-1].append((c_ph, owning_midi, False, item_lang, nid, True))
                    leftover_onset = onset_phs[move_n:]

            cur_phs: list[tuple[str, float, bool, str, Optional[str], bool]] = [
                (p, m_val, False, item_lang, nid, True) for p in leftover_onset
            ] + [(p, m_val, is_rest, item_lang, nid, False) for p in body_phs]
            if len(cur_phs) > dur_f:
                cur_phs = cur_phs[:dur_f]
            word_entries.append(cur_phs)
            word_frame_durs.append(dur_f)

        return _PreparedTimeline(
            lang=lang,
            tpb=tpb,
            frame_rate=frame_rate,
            base_sec=base_sec,
            start_tick=start_tick,
            end_tick=max(start_tick + 1, end_tick),
            lead_in_word_frames=lead_in_word_frames,
            note_ids_rendered=note_ids_rendered,
            word_entries=word_entries,
            word_frame_durs=word_frame_durs,
            note_midi_list=note_midi_list,
            note_dur_list=note_dur_list,
            note_rest_list=note_rest_list,
            cache_sig_notes=cache_sig_notes,
            tempo_segments=tempo_segments,
        )

    def _compute_frame_axis(
        self,
        timeline: _PreparedTimeline,
        total_frames: int,
        lead_in_word_frames: Optional[int] = None,
    ) -> tuple[Any, Any]:
        """Return (frame_times_sec_rel_base, frame_ticks) arrays of length total_frames."""
        import numpy as np

        anchor = timeline.lead_in_word_frames if lead_in_word_frames is None else int(lead_in_word_frames)
        idx = np.arange(total_frames, dtype=np.float64)
        rel_sec = (idx - float(anchor)) / float(timeline.frame_rate)
        abs_sec = timeline.base_sec + rel_sec
        frame_ticks = np.array([timeline.sec_to_tick(float(s)) for s in abs_sec], dtype=np.float64)
        return rel_sec, frame_ticks

    def _evaluate_expression_channels(
        self,
        params: Optional[TrackParams],
        frame_ticks: Any,
        frame_times_sec: Any,
        ai_predicted_midi: Any,
        chosen_speaker: Optional[str],
        config: DiffSingerBankConfig,
    ) -> dict[str, Any]:
        """Evaluate all 13 expression channels + final MIDI pitch curve at acoustic frame resolution."""
        import numpy as np

        n = int(ai_predicted_midi.size)
        if not has_active_expression(params) or params is None:
            return {
                "active": False,
                "final_midi": ai_predicted_midi.astype(np.float32, copy=True),
                "expr": np.ones((n,), dtype=np.float32),
                "dynamics": np.zeros((n,), dtype=np.float32),
                "tension": np.zeros((n,), dtype=np.float32),
                "breathiness": np.zeros((n,), dtype=np.float32),
                "voicing": np.ones((n,), dtype=np.float32),
                "gender": np.zeros((n,), dtype=np.float32),
                "velocity": np.ones((n,), dtype=np.float32),
                "growl": np.zeros((n,), dtype=np.float32),
                "timbre_morph": np.zeros((n,), dtype=np.float32),
                "morph_target_speaker": None,
            }

        curves = params.curves or {}

        def _eval_ch(ch: str) -> Any:
            spec = CURVE_CHANNEL_SPECS[ch]
            pts = curves.get(ch, [])
            return evaluate_freehand_curve(
                pts, frame_ticks, spec["default"], spec["min"], spec["max"]
            )

        vib_depth = _eval_ch("vibrato_depth")
        vib_rate = _eval_ch("vibrato_rate")
        vib_cents = evaluate_vibrato_cents(vib_depth, vib_rate, frame_times_sec)

        base_midi_f64 = ai_predicted_midi.astype(np.float64)
        if params.pitch_mode == "absolute":
            abs_pts = curves.get("pitch_abs", [])
            has_ctrl = bool(params.pitch_points)
            has_abs = bool(abs_pts)
            if has_ctrl and has_abs:
                ctrl_cents = evaluate_control_points(
                    params.pitch_points, frame_ticks, 6000.0, mode="absolute"
                )
                ctrl_mask = compute_absolute_pitch_blend_mask(frame_ticks, params.pitch_points)
                abs_cents = evaluate_freehand_curve(
                    abs_pts, frame_ticks, 6000.0, 2400.0, 10800.0, outside_mode="hold"
                )
                abs_mask = compute_absolute_pitch_blend_mask(frame_ticks, abs_pts)
                merged_midi = (1.0 - ctrl_mask) * base_midi_f64 + ctrl_mask * (ctrl_cents / 100.0)
                merged_midi = (1.0 - abs_mask) * merged_midi + abs_mask * (abs_cents / 100.0)
                final_midi = np.clip(merged_midi + vib_cents / 100.0, 20.0, 115.0)
            elif has_abs:
                abs_cents = evaluate_freehand_curve(
                    abs_pts, frame_ticks, 6000.0, 2400.0, 10800.0, outside_mode="hold"
                )
                abs_mask = compute_absolute_pitch_blend_mask(frame_ticks, abs_pts)
                merged_midi = (1.0 - abs_mask) * base_midi_f64 + abs_mask * (abs_cents / 100.0)
                final_midi = np.clip(merged_midi + vib_cents / 100.0, 20.0, 115.0)
            elif has_ctrl:
                ctrl_cents = evaluate_control_points(
                    params.pitch_points, frame_ticks, 6000.0, mode="absolute"
                )
                ctrl_mask = compute_absolute_pitch_blend_mask(frame_ticks, params.pitch_points)
                merged_midi = (1.0 - ctrl_mask) * base_midi_f64 + ctrl_mask * (ctrl_cents / 100.0)
                final_midi = np.clip(merged_midi + vib_cents / 100.0, 20.0, 115.0)
            else:
                final_midi = np.clip(base_midi_f64 + vib_cents / 100.0, 20.0, 115.0)
        else:
            pts_cents = (
                evaluate_control_points(params.pitch_points, frame_ticks, 0.0, mode="offset")
                if params.pitch_points
                else np.zeros((n,), dtype=np.float64)
            )
            dev_cents = _eval_ch("pitch_dev") if curves.get("pitch_dev") else np.zeros((n,), dtype=np.float64)
            final_midi = np.clip(base_midi_f64 + (pts_cents + dev_cents + vib_cents) / 100.0, 20.0, 115.0)

        morph_target: Optional[str] = None
        if (
            params.morph_target_speaker
            and len(config.speakers) >= 2
            and params.morph_target_speaker != chosen_speaker
            and (
                params.morph_target_speaker in config.speaker_embeds
                or params.morph_target_speaker in config.speakers
            )
        ):
            morph_target = params.morph_target_speaker

        return {
            "active": True,
            "final_midi": final_midi.astype(np.float32),
            "expr": _eval_ch("expr").astype(np.float32),
            "dynamics": _eval_ch("dynamics").astype(np.float32),
            "tension": _eval_ch("tension").astype(np.float32),
            "breathiness": _eval_ch("breathiness").astype(np.float32),
            "voicing": _eval_ch("voicing").astype(np.float32),
            "gender": _eval_ch("gender").astype(np.float32),
            "velocity": _eval_ch("velocity").astype(np.float32),
            "growl": _eval_ch("growl").astype(np.float32),
            "timbre_morph": _eval_ch("timbre_morph").astype(np.float32),
            "morph_target_speaker": morph_target,
        }

    def _run_stage13_prediction(
        self,
        *,
        loaded_bank: LoadedDiffSingerBank,
        bank_gen_before: int,
        timeline: _PreparedTimeline,
        chosen_speaker: Optional[str],
        fast_preview: bool,
        params: Optional[TrackParams],
    ) -> dict[str, Any]:
        """Run (or fetch cached) Stages 1-3 (dsdur + dspitch + dsvariance) and apply local AI Retake regions."""
        import numpy as np

        config = loaded_bank.config
        main_mod = config.main_config or DiffSingerModuleConfig(
            name="main",
            module_dir=config.root_dir,
            sample_rate=config.sample_rate,
            hop_size=config.hop_size,
            num_mel_bins=config.num_mel_bins,
            hidden_size=config.hidden_size,
            mel_base=config.mel_base,
            dur_type=config.dur_mode,
            use_continuous_acceleration=config.use_continuous_acceleration,
            use_shallow_diffusion=config.use_shallow_diffusion,
            use_variable_depth=config.use_variable_depth,
            max_depth=config.max_depth,
            k_step=config.k_step,
            use_lang_id=config.use_lang_id,
            phoneme_to_id=config.phoneme_to_id,
            languages_map=config.languages_map,
            lang_prefixes=config.lang_prefixes,
            speakers=config.speakers,
            speaker_embeds=config.speaker_embeds,
        )
        dur_mod = config.dur_config or main_mod
        pitch_mod = config.pitch_config or main_mod
        var_mod = config.variance_config or main_mod

        ac_fps = float(main_mod.sample_rate) / float(main_mod.hop_size)
        dur_fps = float(dur_mod.sample_rate) / float(dur_mod.hop_size)
        pitch_fps = float(pitch_mod.sample_rate) / float(pitch_mod.hop_size)
        var_fps = float(var_mod.sample_rate) / float(var_mod.hop_size)

        # Build Stage 1-3 cache key (excludes post-pitch bends/vibrato/DSP/retake_regions so base stays locked!)
        relevant_ov: list[list[Any]] = []
        if params is not None and params.phoneme_overrides:
            id_set = set(timeline.note_ids_rendered)
            for nid in sorted(params.phoneme_overrides.keys()):
                if nid in id_set:
                    ov = params.phoneme_overrides[nid]
                    if abs(ov.consonant_scale - 1.0) > 1e-4 or abs(ov.vowel_offset_ms) > 1e-3:
                        relevant_ov.append([nid, round(ov.consonant_scale, 4), round(ov.vowel_offset_ms, 3)])

        expr_pts_sig: list[list[Any]] = []
        morph_pts_sig: list[list[Any]] = []
        morph_target_spk: Optional[str] = None
        active_seed = int(params.active_seed) if params is not None else 0

        if params is not None:
            raw_expr = params.curves.get("expr", [])
            if any(abs(p.value - 1.0) > 1e-4 for p in raw_expr):
                expr_pts_sig = [[int(p.tick), round(float(p.value), 4)] for p in raw_expr]
            if (
                params.morph_target_speaker
                and len(config.speakers) >= 2
                and params.morph_target_speaker != chosen_speaker
                and (
                    params.morph_target_speaker in config.speaker_embeds
                    or params.morph_target_speaker in config.speakers
                )
            ):
                raw_morph = params.curves.get("timbre_morph", [])
                if any(p.value > 1e-4 for p in raw_morph):
                    morph_target_spk = params.morph_target_speaker
                    morph_pts_sig = [[int(p.tick), round(float(p.value), 4)] for p in raw_morph]

        stage13_key_payload = json.dumps(
            {
                "b": config.bank_id,
                "sig": config.mtime_sig,
                "sess": [
                    id(loaded_bank.linguistic_session),
                    id(loaded_bank.dur_session),
                    id(loaded_bank.pitch_session),
                    id(loaded_bank.variance_session),
                ],
                "spk": chosen_speaker or "",
                "lang": timeline.lang,
                "fast": bool(fast_preview),
                "t0": int(timeline.start_tick),
                "tpb": int(timeline.tpb),
                "tempos": [[int(p), round(float(b), 3)] for p, b, _ in timeline.tempo_segments],
                "n": timeline.cache_sig_notes,
                "ov": relevant_ov,
                "expr": expr_pts_sig,
                "morph": morph_target_spk or "",
                "mc": morph_pts_sig,
                "seed": active_seed,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        stage13_key = hashlib.sha256(stage13_key_payload).hexdigest()

        cached_base: Optional[dict[str, Any]] = None
        with self._cache_lock:
            hit = self._stage13_cache.get(stage13_key)
            if hit is not None:
                self._stage13_cache.move_to_end(stage13_key)
                cached_base = hit

        # Flatten phoneme-level timeline arrays
        ph_names_list: list[str] = []
        ph_midi_list: list[float] = []
        ph_is_rest_list: list[bool] = []
        ph_langs_list: list[str] = []
        word_div_list: list[int] = []
        word_phonemes_names: list[list[str]] = []

        for entries in timeline.word_entries:
            word_div_list.append(len(entries))
            word_phonemes_names.append([e[0] for e in entries])
            for ph_name, p_midi, p_rest, p_lang, _nid, _is_onset in entries:
                ph_names_list.append(ph_name)
                ph_midi_list.append(p_midi)
                ph_is_rest_list.append(p_rest)
                ph_langs_list.append(p_lang)

        num_phonemes = len(ph_names_list)
        word_div_arr = np.array([word_div_list], dtype=np.int64)
        ph_midi_arr = np.array([ph_midi_list], dtype=np.float32)

        def _eval_morph_ac(frame_ticks_arr: Any) -> Optional[Any]:
            if morph_target_spk is None or params is None:
                return None
            pts = params.curves.get("timbre_morph", [])
            if not pts:
                return None
            return evaluate_freehand_curve(pts, frame_ticks_arr, 0.0, 0.0, 1.0).astype(np.float32)

        def _eval_expr_ac(frame_ticks_arr: Any) -> Any:
            if params is None or not params.curves.get("expr"):
                return np.ones((frame_ticks_arr.size,), dtype=np.float32)
            return evaluate_freehand_curve(
                params.curves["expr"], frame_ticks_arr, 1.0, 0.0, 2.0
            ).astype(np.float32)

        if cached_base is None:
            # Stage 1 (OpenUtau DiffSingerBasePhonemizer): Linguistic encoder + Duration predictor
            # OpenUtau pads dsdur with 500ms leading SP, omits tail SP, keeps Note 0 onset consonants
            # unstretched, and assigns ph_midi from each phoneme's owning word.
            word_frame_durs_cur = list(timeline.word_frame_durs)
            note_dur_cur = list(timeline.note_dur_list)
            has_tail_sp = (
                len(word_phonemes_names) >= 2
                and len(word_phonemes_names[-1]) == 1
                and _is_sp_phoneme(word_phonemes_names[-1][0])
            )
            dur_w_end = len(word_phonemes_names) - 1 if has_tail_sp else len(word_phonemes_names)
            dur_p_end = num_phonemes - 1 if has_tail_sp else num_phonemes

            dur_ph_names = ph_names_list[:dur_p_end]
            dur_ph_is_rest = ph_is_rest_list[:dur_p_end]
            dur_ph_langs = ph_langs_list[:dur_p_end]
            dur_word_div_arr = np.array([word_div_list[:dur_w_end]], dtype=np.int64)
            dur_ph_midi_arr = np.array([ph_midi_list[:dur_p_end]], dtype=np.float32)

            dur_tokens_arr, dur_languages_arr = _encode_phonemes_for_module(
                dur_ph_names, dur_ph_is_rest, timeline.lang, dur_mod, config, ph_langs=dur_ph_langs
            )
            dur_spk_vec = _select_module_speaker_embed(dur_mod, chosen_speaker)

            dsdur_pad_dur_frames = max(
                len(word_phonemes_names[0]),
                int(round((_DSDUR_PADDING_MS * dur_fps) / 1000.0)),
            )
            dur_body_durs_scaled = _scale_frame_durations(word_frame_durs_cur[1:dur_w_end], ac_fps, dur_fps)
            dur_word_durs_scaled = [dsdur_pad_dur_frames] + dur_body_durs_scaled
            dur_word_dur_arr = np.array([dur_word_durs_scaled], dtype=np.int64)
            dur_total_frames = int(sum(dur_word_durs_scaled))
            dur_num_phonemes = len(dur_ph_names)

            dur_ling_outputs: dict[str, Any] = {}
            predicted_ph_dur: Optional[Any] = None
            if loaded_bank.linguistic_session is not None:
                try:
                    dur_ling_outputs = self._run_linguistic_session(
                        loaded_bank.linguistic_session,
                        tokens_arr=dur_tokens_arr,
                        languages_arr=dur_languages_arr,
                        word_div_arr=dur_word_div_arr,
                        word_dur_arr=dur_word_dur_arr,
                        spk_vec=dur_spk_vec,
                        num_phonemes=dur_num_phonemes,
                        num_frames=dur_total_frames,
                        hidden_size=dur_mod.hidden_size,
                    )
                except Exception as exc:
                    logger.warning("Linguistic ONNX stage failed, falling back to heuristic durations: %s", exc)

            if loaded_bank.dur_session is not None:
                try:
                    dur_feed: dict[str, Any] = {}
                    for inp in loaded_bank.dur_session.get_inputs():
                        name = inp.name
                        if name in dur_ling_outputs:
                            dur_feed[name] = _adapt_array(dur_ling_outputs[name], inp)
                        elif name == "tokens":
                            dur_feed[name] = _adapt_array(dur_tokens_arr, inp)
                        elif name in ("languages", "lang_id"):
                            dur_feed[name] = _adapt_array(dur_languages_arr, inp)
                        elif name == "word_div":
                            dur_feed[name] = _adapt_array(dur_word_div_arr, inp)
                        elif name == "word_dur":
                            dur_feed[name] = _adapt_array(dur_word_dur_arr, inp)
                        elif name in ("ph_midi", "midi"):
                            dur_feed[name] = _adapt_array(dur_ph_midi_arr, inp)
                        elif name == "spk_embed":
                            vec = dur_spk_vec if dur_spk_vec is not None else np.zeros((dur_mod.hidden_size,), dtype=np.float32)
                            dur_feed[name] = _adapt_array(vec, inp, prefer_axis1=dur_num_phonemes)
                        else:
                            dur_feed[name] = _build_default_tensor(
                                inp,
                                num_phonemes=dur_num_phonemes,
                                num_frames=dur_total_frames,
                                hidden_size=dur_mod.hidden_size,
                            )
                    dur_out_names = [o.name for o in loaded_bank.dur_session.get_outputs()]
                    dur_outputs = dict(zip(dur_out_names, loaded_bank.dur_session.run(dur_out_names, dur_feed)))
                    raw_dur = dur_outputs.get("ph_dur")
                    if raw_dur is None and dur_outputs:
                        raw_dur = next(iter(dur_outputs.values()))
                    if raw_dur is not None:
                        predicted_ph_dur = np.asarray(raw_dur, dtype=np.float32).reshape(-1)
                        if config.dur_mode == "abs" and abs(dur_fps - ac_fps) > 1e-6:
                            predicted_ph_dur = predicted_ph_dur * np.float32(ac_fps / dur_fps)
                except Exception as exc:
                    logger.warning("Duration ONNX stage failed, using heuristic durations: %s", exc)

            # OpenUtau alignment:
            # 1) Word 0 = [SP (_HEAD_FRAMES=8), unstretched Note 0 onset consonants...]
            w0_len = len(word_phonemes_names[0])
            if w0_len <= 1:
                w0_durs = [_HEAD_FRAMES]
            else:
                num_init_cons = w0_len - 1
                cons_durs: list[int] = []
                if predicted_ph_dur is not None and predicted_ph_dur.size >= w0_len:
                    raw_w0 = [float(predicted_ph_dur[i]) for i in range(w0_len)]
                    if all(math.isfinite(x) and x > 0.0 for x in raw_w0):
                        if config.dur_mode == "abs":
                            raw_c = raw_w0[1:]
                        else:
                            ds_pad_ac = (_DSDUR_PADDING_MS * ac_fps) / 1000.0
                            w0_sum = max(1e-6, sum(raw_w0))
                            raw_c = [(x / w0_sum) * ds_pad_ac for x in raw_w0[1:]]
                        cons_durs = [max(1, min(12, int(round(x)))) for x in raw_c]
                        if sum(cons_durs) > 24:
                            cons_durs = _quantize_proportional_ints([float(x) for x in cons_durs], 24)
                if not cons_durs:
                    cons_durs = [4] * num_init_cons
                w0_durs = [_HEAD_FRAMES] + cons_durs
            word_frame_durs_cur[0] = int(sum(w0_durs))
            note_dur_cur[0] = word_frame_durs_cur[0]

            # 2) Words 1..dur_w_end-1: stretch proportionally to exact note frame budgets
            body_pred_slice = (
                predicted_ph_dur[w0_len:]
                if (predicted_ph_dur is not None and predicted_ph_dur.size > w0_len)
                else None
            )
            body_durs = _allocate_word_durations(
                word_phonemes=word_phonemes_names[1:dur_w_end],
                word_frame_durs=word_frame_durs_cur[1:dur_w_end],
                config=config,
                predicted_ph_dur=body_pred_slice,
                dur_mode=config.dur_mode,
            )

            # 3) Tail SP = _TAIL_OUT_FRAMES (8)
            if has_tail_sp:
                word_frame_durs_cur[-1] = _TAIL_OUT_FRAMES
                note_dur_cur[-1] = _TAIL_OUT_FRAMES
                durations_list = w0_durs + body_durs + [_TAIL_OUT_FRAMES]
            else:
                durations_list = w0_durs + body_durs

            # Apply per-note phoneme timing overrides (consonant_scale / vowel_offset_ms)
            durations_list, word_frame_durs_cur, note_dur_cur = _apply_phoneme_timing_overrides(
                durations_list,
                timeline.word_entries,
                word_frame_durs_cur,
                note_dur_cur,
                config,
                ac_fps,
                params,
            )
            total_frames = int(sum(durations_list))
            eff_lead_in_word_frames = int(word_frame_durs_cur[0]) if word_frame_durs_cur else _HEAD_FRAMES
            sp_lead_frames = int(durations_list[0]) if durations_list and _is_sp_phoneme(ph_names_list[0]) else 0
            onset_lead_frames = max(0, eff_lead_in_word_frames - sp_lead_frames)

            frame_times_sec, frame_ticks = self._compute_frame_axis(
                timeline, total_frames, lead_in_word_frames=eff_lead_in_word_frames
            )
            expr_curve_ac = _eval_expr_ac(frame_ticks)
            morph_curve_ac = _eval_morph_ac(frame_ticks)

            # Build exact step-function base pitch MIDI curve and voiced frame mask
            base_midi_ac = np.zeros((total_frames,), dtype=np.float32)
            voiced_frame_mask = np.zeros((total_frames,), dtype=np.float32)
            pos = 0
            for n_dur, n_midi, n_rest in zip(note_dur_cur, timeline.note_midi_list, timeline.note_rest_list):
                end = min(total_frames, pos + n_dur)
                base_midi_ac[pos:end] = n_midi
                if not n_rest:
                    voiced_frame_mask[pos:end] = 1.0
                pos = end
            if pos < total_frames and timeline.note_midi_list:
                base_midi_ac[pos:] = timeline.note_midi_list[-1]

            ai_midi_pred = base_midi_ac.copy()
            pitch_predicted_ok = False
            pitch_output_mode = "absolute"  # "residual" | "absolute" | "hz"

            # Stage 2 (OpenUtau DiffSingerPitch): Linguistic encoder on PaddedSegments (head=8, tail=8) + Pitch predictor
            p_ling_saved: dict[str, Any] = {}
            if loaded_bank.pitch_session is not None:
                try:
                    pitch_tokens_arr, pitch_languages_arr = _encode_phonemes_for_module(
                        ph_names_list, ph_is_rest_list, timeline.lang, pitch_mod, config, ph_langs=ph_langs_list
                    )
                    pitch_durs_list = _scale_frame_durations(durations_list, ac_fps, pitch_fps)
                    pitch_durs_arr = np.array([pitch_durs_list], dtype=np.int64)
                    pitch_total_frames = int(sum(pitch_durs_list))
                    pitch_spk_tensor = _build_module_speaker_tensor(
                        pitch_mod, chosen_speaker, morph_target_spk, morph_curve_ac, pitch_total_frames
                    )
                    pitch_spk_for_ling = _select_module_speaker_embed(pitch_mod, chosen_speaker)

                    pitch_word_durs: list[int] = []
                    w_off = 0
                    for w_cnt in word_div_arr[0]:
                        cnt = int(w_cnt)
                        pitch_word_durs.append(int(sum(pitch_durs_list[w_off : w_off + cnt])))
                        w_off += cnt
                    pitch_word_dur_arr = np.array([pitch_word_durs], dtype=np.int64)
                    pitch_note_dur_arr = np.array([pitch_word_durs], dtype=np.int64)
                    pitch_note_midi_arr = np.array([timeline.note_midi_list], dtype=np.float32)
                    pitch_note_rest_arr = np.array([timeline.note_rest_list], dtype=np.bool_)

                    pitch_base_midi = np.zeros((pitch_total_frames,), dtype=np.float32)
                    p_pos = 0
                    for p_nd, p_nm in zip(pitch_word_durs, timeline.note_midi_list):
                        p_end = min(pitch_total_frames, p_pos + p_nd)
                        pitch_base_midi[p_pos:p_end] = p_nm
                        p_pos = p_end
                    if p_pos < pitch_total_frames and timeline.note_midi_list:
                        pitch_base_midi[p_pos:] = timeline.note_midi_list[-1]
                    pitch_base_2d = pitch_base_midi[None, :]
                    # OpenUtau DiffSingerPitch.cs:186 passes constant 60.0 MIDI for fresh pitch prediction
                    pitch_const60_2d = np.full((1, pitch_total_frames), 60.0, dtype=np.float32)

                    if loaded_bank.pitch_linguistic_session is not None:
                        p_ling_saved = self._run_linguistic_session(
                            loaded_bank.pitch_linguistic_session,
                            tokens_arr=pitch_tokens_arr,
                            languages_arr=pitch_languages_arr,
                            word_div_arr=word_div_arr,
                            word_dur_arr=pitch_word_dur_arr,
                            ph_dur_arr=pitch_durs_arr,
                            spk_vec=pitch_spk_for_ling,
                            num_phonemes=num_phonemes,
                            num_frames=pitch_total_frames,
                            hidden_size=pitch_mod.hidden_size,
                        )

                    p_steps = 8 if fast_preview else 16
                    p_inp_names = {inp.name for inp in loaded_bank.pitch_session.get_inputs()}
                    has_note_midi_in = "note_midi" in p_inp_names
                    p_eff_cont: Optional[bool] = None
                    if "steps" in p_inp_names and "speedup" not in p_inp_names:
                        p_eff_cont = True
                    elif "speedup" in p_inp_names and "steps" not in p_inp_names:
                        p_eff_cont = False
                    p_sampling = build_diffusion_sampling_inputs(
                        pitch_mod,
                        target_steps=p_steps,
                        needs_depth=("depth" in p_inp_names),
                        continuous_override=p_eff_cont,
                        respect_config_depth_flags=False,
                    )

                    expr_for_pitch = (
                        expr_curve_ac
                        if pitch_total_frames == total_frames
                        else _interp_1d_curve(expr_curve_ac, pitch_total_frames)
                    )
                    expr_for_pitch = np.clip(expr_for_pitch, 0.0, 2.0)[None, :]

                    p_feed: dict[str, Any] = {}
                    for inp in loaded_bank.pitch_session.get_inputs():
                        name = inp.name
                        if name in p_ling_saved:
                            p_feed[name] = _adapt_array(p_ling_saved[name], inp)
                        elif name == "tokens":
                            p_feed[name] = _adapt_array(pitch_tokens_arr, inp)
                        elif name in ("languages", "lang_id"):
                            p_feed[name] = _adapt_array(pitch_languages_arr, inp)
                        elif name in ("ph_dur", "durations"):
                            p_feed[name] = _adapt_array(pitch_durs_arr, inp)
                        elif name == "note_midi":
                            p_feed[name] = _adapt_array(pitch_note_midi_arr, inp)
                        elif name == "note_rest":
                            p_feed[name] = _adapt_array(pitch_note_rest_arr, inp)
                        elif name == "note_dur":
                            p_feed[name] = _adapt_array(pitch_note_dur_arr, inp)
                        elif name == "pitch":
                            p_feed[name] = _adapt_array(
                                pitch_const60_2d if has_note_midi_in else pitch_base_2d, inp
                            )
                        elif name == "base_pitch":
                            p_feed[name] = _adapt_array(pitch_base_2d, inp)
                        elif name == "expr":
                            p_feed[name] = _adapt_array(expr_for_pitch, inp)
                        elif name == "retake":
                            p_feed[name] = _adapt_array(np.ones((1, pitch_total_frames), dtype=np.bool_), inp)
                        elif name == "spk_embed":
                            vec = (
                                pitch_spk_tensor
                                if pitch_spk_tensor is not None
                                else np.zeros((pitch_mod.hidden_size,), dtype=np.float32)
                            )
                            p_feed[name] = _adapt_array(vec, inp, prefer_axis1=pitch_total_frames)
                        elif name in p_sampling:
                            p_feed[name] = _shape_scalar(p_sampling[name].item(), inp)
                        else:
                            p_feed[name] = _build_default_tensor(
                                inp,
                                num_phonemes=num_phonemes,
                                num_frames=pitch_total_frames,
                                hidden_size=pitch_mod.hidden_size,
                            )
                    p_out_names = [o.name for o in loaded_bank.pitch_session.get_outputs()]
                    p_outs = dict(zip(p_out_names, loaded_bank.pitch_session.run(p_out_names, p_feed)))
                    pred_p = p_outs.get("pitch_pred")
                    if pred_p is None and p_outs:
                        pred_p = next(iter(p_outs.values()))
                    if pred_p is not None:
                        p_arr = np.asarray(pred_p, dtype=np.float32).reshape(-1)
                        if p_arr.size > 0 and np.all(np.isfinite(p_arr)):
                            if p_arr.size != total_frames:
                                p_arr = _interp_1d_curve(p_arr, total_frames)
                            med = float(np.median(p_arr))
                            if -24.0 <= med <= 24.0:
                                ai_midi_pred = np.clip(base_midi_ac + p_arr, 20.0, 115.0).astype(np.float32)
                                pitch_output_mode = "residual"
                                pitch_predicted_ok = True
                            elif 20.0 <= med <= 115.0:
                                ai_midi_pred = np.clip(p_arr, 20.0, 115.0).astype(np.float32)
                                pitch_output_mode = "absolute"
                                pitch_predicted_ok = True
                            elif med > 115.0:
                                f0_clipped = np.clip(p_arr, 50.0, 2200.0).astype(np.float32)
                                ai_midi_pred = np.clip(69.0 + 12.0 * np.log2(f0_clipped / 440.0), 20.0, 115.0).astype(np.float32)
                                pitch_output_mode = "hz"
                                pitch_predicted_ok = True
                except Exception as exc:
                    logger.warning("Pitch ONNX stage failed, falling back to note pitch contour: %s", exc)
            elif loaded_bank.pitch_linguistic_session is not None:
                try:
                    pitch_tokens_arr, pitch_languages_arr = _encode_phonemes_for_module(
                        ph_names_list, ph_is_rest_list, timeline.lang, pitch_mod, config, ph_langs=ph_langs_list
                    )
                    pitch_durs_list = _scale_frame_durations(durations_list, ac_fps, pitch_fps)
                    pitch_durs_arr = np.array([pitch_durs_list], dtype=np.int64)
                    pitch_total_frames = int(sum(pitch_durs_list))
                    pitch_spk_for_ling = _select_module_speaker_embed(pitch_mod, chosen_speaker)
                    pitch_word_durs_fb: list[int] = []
                    w_off_fb = 0
                    for w_cnt in word_div_arr[0]:
                        cnt = int(w_cnt)
                        pitch_word_durs_fb.append(int(sum(pitch_durs_list[w_off_fb : w_off_fb + cnt])))
                        w_off_fb += cnt
                    p_ling_saved = self._run_linguistic_session(
                        loaded_bank.pitch_linguistic_session,
                        tokens_arr=pitch_tokens_arr,
                        languages_arr=pitch_languages_arr,
                        word_div_arr=word_div_arr,
                        word_dur_arr=np.array([pitch_word_durs_fb], dtype=np.int64),
                        ph_dur_arr=pitch_durs_arr,
                        spk_vec=pitch_spk_for_ling,
                        num_phonemes=num_phonemes,
                        num_frames=pitch_total_frames,
                        hidden_size=pitch_mod.hidden_size,
                    )
                except Exception as exc:
                    logger.warning("Linguistic encoder fallback failed without pitch session: %s", exc)

            if not pitch_predicted_ok and total_frames >= 5:
                kernel = np.array([0.2, 0.6, 0.2], dtype=np.float32)
                padded = np.pad(base_midi_ac, (1, 1), mode="edge")
                ai_midi_pred = np.convolve(padded, kernel, mode="valid").astype(np.float32)

            if active_seed > 0:
                seed_delta = _seeded_smooth_phrase_offset(
                    total_frames, ac_fps, active_seed ^ 0x31A9C2D, 0.28, voiced_mask=voiced_frame_mask
                )
                ai_midi_pred = np.clip(ai_midi_pred + seed_delta, 20.0, 115.0).astype(np.float32)

            cached_base = {
                "stage13_key": stage13_key,
                "durations_list": list(durations_list),
                "word_frame_durs": list(word_frame_durs_cur),
                "note_dur_list": list(note_dur_cur),
                "total_frames": total_frames,
                "eff_lead_in_word_frames": eff_lead_in_word_frames,
                "sp_lead_frames": sp_lead_frames,
                "onset_lead_frames": onset_lead_frames,
                "frame_times_sec": frame_times_sec,
                "frame_ticks": frame_ticks,
                "base_midi_ac": base_midi_ac,
                "voiced_frame_mask": voiced_frame_mask,
                "ai_midi_pred": ai_midi_pred,
                "pitch_output_mode": pitch_output_mode,
                "ling_outputs": p_ling_saved,
                "p_ling_saved": p_ling_saved,
                "expr_curve_ac": expr_curve_ac,
                "morph_curve_ac": morph_curve_ac,
                "morph_target_spk": morph_target_spk,
            }

            entry_bytes = _estimate_stage13_entry_bytes(cached_base)
            if entry_bytes <= _MAX_STAGE13_CACHE_BYTES:
                with self._session_lock:
                    if self._bank_gen.get(config.bank_id, 0) == bank_gen_before:
                        with self._cache_lock:
                            if self._stage13_cache.pop(stage13_key, None) is not None:
                                prev_b = self._stage13_entry_bytes.pop(stage13_key, 0)
                                self._stage13_cache_bytes = max(0, self._stage13_cache_bytes - prev_b)
                            self._stage13_cache[stage13_key] = cached_base
                            self._stage13_entry_bytes[stage13_key] = entry_bytes
                            self._stage13_cache_bytes += entry_bytes
                            self._stage13_cache.move_to_end(stage13_key)
                            self._bank_stage13_keys.setdefault(config.bank_id, set()).add(stage13_key)
                            while self._stage13_cache and (
                                len(self._stage13_cache) > _MAX_STAGE13_CACHE_ENTRIES
                                or self._stage13_cache_bytes > _MAX_STAGE13_CACHE_BYTES
                            ):
                                ev_k, _ = self._stage13_cache.popitem(last=False)
                                ev_b = self._stage13_entry_bytes.pop(ev_k, 0)
                                self._stage13_cache_bytes = max(0, self._stage13_cache_bytes - ev_b)
                                for ks in self._bank_stage13_keys.values():
                                    ks.discard(ev_k)

        # Copy mutable arrays so cached Stage 1-2 base is never mutated by local retakes
        ai_midi_cur = cached_base["ai_midi_pred"].copy()
        durations_list = cached_base["durations_list"]
        total_frames = int(cached_base["total_frames"])
        frame_ticks = cached_base["frame_ticks"]
        frame_times_sec = cached_base["frame_times_sec"]
        voiced_frame_mask = cached_base["voiced_frame_mask"]
        base_midi_ac = cached_base["base_midi_ac"]

        # Apply regional AI Pitch Retakes (strictly locking all frames outside each region!)
        if params is not None and params.retake_regions:
            for reg in params.retake_regions:
                if reg.end_tick <= reg.start_tick or reg.target not in ("pitch", "both"):
                    continue
                in_reg = (frame_ticks >= float(reg.start_tick)) & (frame_ticks <= float(reg.end_tick))
                idxs = np.nonzero(in_reg)[0]
                if idxs.size < 2:
                    continue
                s_f = int(idxs[0])
                e_f = int(idxs[-1]) + 1
                seg_len = e_f - s_f

                rk = hashlib.sha256(
                    f"{stage13_key}|p|{s_f}|{e_f}|{int(reg.seed)}|{int(reg.take_index)}".encode("utf-8")
                ).hexdigest()

                cached_take: Optional[dict[str, Any]] = None
                with self._cache_lock:
                    rt_hit = self._retake_cache.get(rk)
                    if rt_hit is not None:
                        self._retake_cache.move_to_end(rk)
                        cached_take = rt_hit

                if cached_take is None:
                    seed_mix = ((int(reg.seed) * 1000003) ^ (int(reg.take_index) * 9176) ^ 0x5A3C9E1B) & 0x7FFFFFFF
                    take_payload: dict[str, Any] = {}
                    win_seg = _tukey_window(seg_len, alpha=0.35)
                    vm_seg = voiced_frame_mask[s_f:e_f]

                    if loaded_bank.pitch_session is not None:
                        p_slice = ai_midi_cur[s_f:e_f].copy()
                        try:
                            pitch_tokens_arr, pitch_languages_arr = _encode_phonemes_for_module(
                                ph_names_list, ph_is_rest_list, timeline.lang, pitch_mod, config, ph_langs=ph_langs_list
                            )
                            pitch_durs_list = _scale_frame_durations(durations_list, ac_fps, pitch_fps)
                            pitch_durs_arr = np.array([pitch_durs_list], dtype=np.int64)
                            pitch_total_frames = int(sum(pitch_durs_list))
                            pitch_spk_tensor = _build_module_speaker_tensor(
                                pitch_mod, chosen_speaker, morph_target_spk, cached_base["morph_curve_ac"], pitch_total_frames
                            )
                            pitch_word_durs = []
                            w_off = 0
                            for w_cnt in word_div_arr[0]:
                                cnt = int(w_cnt)
                                pitch_word_durs.append(int(sum(pitch_durs_list[w_off : w_off + cnt])))
                                w_off += cnt
                            pitch_note_dur_arr = np.array([pitch_word_durs], dtype=np.int64)
                            pitch_note_midi_arr = np.array([timeline.note_midi_list], dtype=np.float32)
                            pitch_note_rest_arr = np.array([timeline.note_rest_list], dtype=np.bool_)

                            p_sf = max(0, min(pitch_total_frames - 1, int(round(s_f * pitch_total_frames / max(1, total_frames)))))
                            p_ef = max(p_sf + 1, min(pitch_total_frames, int(round(e_f * pitch_total_frames / max(1, total_frames)))))
                            retake_mask = np.zeros((1, pitch_total_frames), dtype=np.bool_)
                            retake_mask[0, p_sf:p_ef] = True

                            if cached_base["pitch_output_mode"] == "residual":
                                p_in_base = (ai_midi_cur - base_midi_ac).astype(np.float32)
                            else:
                                p_in_base = ai_midi_cur.astype(np.float32)
                            p_in_curve = (
                                p_in_base[None, :]
                                if pitch_total_frames == total_frames
                                else _interp_1d_curve(p_in_base, pitch_total_frames)[None, :]
                            )

                            # Perturb regional expr gently with deterministic seed to steer pitch diffusion
                            expr_rt = _interp_1d_curve(cached_base["expr_curve_ac"], pitch_total_frames).copy()
                            expr_jitter = _seeded_smooth_phrase_offset(p_ef - p_sf, pitch_fps, seed_mix ^ 0x1111, 0.40)
                            expr_rt[p_sf:p_ef] = np.clip(expr_rt[p_sf:p_ef] * (1.0 + expr_jitter), 0.15, 2.0)

                            p_steps = 8 if fast_preview else 16
                            p_inp_names = {inp.name for inp in loaded_bank.pitch_session.get_inputs()}
                            p_eff_cont = (
                                True if ("steps" in p_inp_names and "speedup" not in p_inp_names)
                                else (False if ("speedup" in p_inp_names and "steps" not in p_inp_names) else None)
                            )
                            p_sampling = build_diffusion_sampling_inputs(
                                pitch_mod,
                                target_steps=p_steps,
                                needs_depth=("depth" in p_inp_names),
                                continuous_override=p_eff_cont,
                                respect_config_depth_flags=False,
                            )
                            p_ling_use = cached_base["p_ling_saved"] or cached_base["ling_outputs"]
                            p_feed = {}
                            for inp in loaded_bank.pitch_session.get_inputs():
                                name = inp.name
                                if name in p_ling_use:
                                    p_feed[name] = _adapt_array(p_ling_use[name], inp)
                                elif name == "tokens":
                                    p_feed[name] = _adapt_array(pitch_tokens_arr, inp)
                                elif name in ("languages", "lang_id"):
                                    p_feed[name] = _adapt_array(pitch_languages_arr, inp)
                                elif name in ("ph_dur", "durations"):
                                    p_feed[name] = _adapt_array(pitch_durs_arr, inp)
                                elif name == "note_midi":
                                    p_feed[name] = _adapt_array(pitch_note_midi_arr, inp)
                                elif name == "note_rest":
                                    p_feed[name] = _adapt_array(pitch_note_rest_arr, inp)
                                elif name == "note_dur":
                                    p_feed[name] = _adapt_array(pitch_note_dur_arr, inp)
                                elif name in ("pitch", "base_pitch"):
                                    p_feed[name] = _adapt_array(p_in_curve, inp)
                                elif name == "expr":
                                    p_feed[name] = _adapt_array(expr_rt[None, :], inp)
                                elif name == "retake":
                                    p_feed[name] = _adapt_array(retake_mask, inp)
                                elif name == "spk_embed":
                                    vec = (
                                        pitch_spk_tensor
                                        if pitch_spk_tensor is not None
                                        else np.zeros((pitch_mod.hidden_size,), dtype=np.float32)
                                    )
                                    p_feed[name] = _adapt_array(vec, inp, prefer_axis1=pitch_total_frames)
                                elif name in p_sampling:
                                    p_feed[name] = _shape_scalar(p_sampling[name].item(), inp)
                                else:
                                    p_feed[name] = _build_default_tensor(
                                        inp,
                                        num_phonemes=num_phonemes,
                                        num_frames=pitch_total_frames,
                                        hidden_size=pitch_mod.hidden_size,
                                    )
                            p_out_names = [o.name for o in loaded_bank.pitch_session.get_outputs()]
                            p_outs = dict(zip(p_out_names, loaded_bank.pitch_session.run(p_out_names, p_feed)))
                            pred_p = p_outs.get("pitch_pred")
                            if pred_p is None and p_outs:
                                pred_p = next(iter(p_outs.values()))
                            if pred_p is not None:
                                p_arr = np.asarray(pred_p, dtype=np.float32).reshape(-1)
                                if p_arr.size > 0 and np.all(np.isfinite(p_arr)):
                                    if p_arr.size != total_frames:
                                        p_arr = _interp_1d_curve(p_arr, total_frames)
                                    seg_raw = p_arr[s_f:e_f]
                                    med = float(np.median(seg_raw))
                                    if cached_base["pitch_output_mode"] == "residual" or (-24.0 <= med <= 24.0):
                                        cand = np.clip(base_midi_ac[s_f:e_f] + seg_raw, 20.0, 115.0)
                                    elif med > 115.0:
                                        cand = np.clip(69.0 + 12.0 * np.log2(np.clip(seg_raw, 50.0, 2200.0) / 440.0), 20.0, 115.0)
                                    else:
                                        cand = np.clip(seg_raw, 20.0, 115.0)
                                    p_slice = (1.0 - win_seg) * ai_midi_cur[s_f:e_f] + win_seg * cand
                        except Exception as exc:
                            logger.warning("Regional pitch retake ONNX stage failed, using seeded variation: %s", exc)

                        delta_p = _seeded_smooth_phrase_offset(
                            seg_len, ac_fps, seed_mix, 0.42, voiced_mask=vm_seg
                        )
                        take_payload["pitch"] = np.clip(p_slice + delta_p, 20.0, 115.0).astype(np.float32)

                    cached_take = take_payload
                    with self._session_lock:
                        if self._bank_gen.get(config.bank_id, 0) == bank_gen_before:
                            with self._cache_lock:
                                self._retake_cache[rk] = cached_take
                                self._retake_cache.move_to_end(rk)
                                self._bank_retake_keys.setdefault(config.bank_id, set()).add(rk)
                                while len(self._retake_cache) > _MAX_RETAKE_CACHE_ENTRIES:
                                    ev_rk, _ = self._retake_cache.popitem(last=False)
                                    for rks in self._bank_retake_keys.values():
                                        rks.discard(ev_rk)

                if "pitch" in cached_take and cached_take["pitch"].size == seg_len:
                    ai_midi_cur[s_f:e_f] = cached_take["pitch"]

        return {
            "stage13_key": stage13_key,
            "ph_names": ph_names_list,
            "ph_is_rest": ph_is_rest_list,
            "ph_langs": ph_langs_list,
            "word_div_arr": word_div_arr,
            "durations_list": durations_list,
            "total_frames": total_frames,
            "eff_lead_in_word_frames": int(cached_base["eff_lead_in_word_frames"]),
            "sp_lead_frames": int(cached_base["sp_lead_frames"]),
            "onset_lead_frames": int(cached_base["onset_lead_frames"]),
            "frame_times_sec": frame_times_sec,
            "frame_ticks": frame_ticks,
            "voiced_frame_mask": voiced_frame_mask,
            "ai_midi_pred": ai_midi_cur,
            "ling_outputs": cached_base["ling_outputs"],
            "p_ling_saved": cached_base["p_ling_saved"],
            "morph_curve_ac": cached_base["morph_curve_ac"],
            "morph_target_spk": cached_base["morph_target_spk"],
        }

    def _run_stage3_variance(
        self,
        *,
        loaded_bank: LoadedDiffSingerBank,
        bank_gen_before: int,
        timeline: _PreparedTimeline,
        stage12: dict[str, Any],
        target_midi: Any,
        chosen_speaker: Optional[str],
        fast_preview: bool,
        params: Optional[TrackParams],
    ) -> dict[str, Any]:
        """Run OpenUtau Stage 3 (DiffSingerVariance) conditioned on final user-edited pitch."""
        import numpy as np

        if loaded_bank.variance_session is None:
            return {}

        config = loaded_bank.config
        main_mod = config.main_config or DiffSingerModuleConfig(
            name="main",
            module_dir=config.root_dir,
            sample_rate=config.sample_rate,
            hop_size=config.hop_size,
            num_mel_bins=config.num_mel_bins,
            hidden_size=config.hidden_size,
            mel_base=config.mel_base,
            dur_type=config.dur_mode,
            use_continuous_acceleration=config.use_continuous_acceleration,
            use_shallow_diffusion=config.use_shallow_diffusion,
            use_variable_depth=config.use_variable_depth,
            max_depth=config.max_depth,
            k_step=config.k_step,
            use_lang_id=config.use_lang_id,
            phoneme_to_id=config.phoneme_to_id,
            languages_map=config.languages_map,
            lang_prefixes=config.lang_prefixes,
            speakers=config.speakers,
            speaker_embeds=config.speaker_embeds,
        )
        pitch_mod = config.pitch_config or main_mod
        var_mod = config.variance_config or main_mod
        ac_fps = float(main_mod.sample_rate) / float(main_mod.hop_size)
        pitch_fps = float(pitch_mod.sample_rate) / float(pitch_mod.hop_size)
        var_fps = float(var_mod.sample_rate) / float(var_mod.hop_size)

        ph_names_list = stage12["ph_names"]
        ph_is_rest_list = stage12["ph_is_rest"]
        ph_langs_list = stage12["ph_langs"]
        word_div_arr = stage12["word_div_arr"]
        durations_list = stage12["durations_list"]
        total_frames = int(stage12["total_frames"])
        frame_ticks = stage12["frame_ticks"]
        voiced_frame_mask = stage12["voiced_frame_mask"]
        num_phonemes = len(ph_names_list)

        safe_midi = _soft_clamp_acoustic_midi(target_midi)
        pitch_sig = hashlib.sha256(np.round(safe_midi * 20.0).astype(np.int32).tobytes()).hexdigest()[:24]
        var_cache_key = hashlib.sha256(
            f"{stage12['stage13_key']}|v|{pitch_sig}|{int(bool(fast_preview))}".encode("utf-8")
        ).hexdigest()

        base_variance: Optional[dict[str, Any]] = None
        with self._cache_lock:
            hit = self._variance_cache.get(var_cache_key)
            if hit is not None:
                self._variance_cache.move_to_end(var_cache_key)
                base_variance = hit

        if base_variance is None:
            computed: dict[str, Any] = {}
            try:
                var_tokens_arr, var_languages_arr = _encode_phonemes_for_module(
                    ph_names_list, ph_is_rest_list, timeline.lang, var_mod, config, ph_langs=ph_langs_list
                )
                var_durs_list = _scale_frame_durations(durations_list, ac_fps, var_fps)
                var_durs_arr = np.array([var_durs_list], dtype=np.int64)
                var_total_frames = int(sum(var_durs_list))
                var_spk_tensor = _build_module_speaker_tensor(
                    var_mod,
                    chosen_speaker,
                    stage12["morph_target_spk"],
                    stage12["morph_curve_ac"],
                    var_total_frames,
                )
                var_spk_for_ling = _select_module_speaker_embed(var_mod, chosen_speaker)

                var_word_durs: list[int] = []
                w_off = 0
                for w_cnt in word_div_arr[0]:
                    cnt = int(w_cnt)
                    var_word_durs.append(int(sum(var_durs_list[w_off : w_off + cnt])))
                    w_off += cnt
                var_word_dur_arr = np.array([var_word_durs], dtype=np.int64)

                var_f0_hz = (440.0 * np.power(2.0, (safe_midi - 69.0) / 12.0)).astype(np.float32)
                var_pitch_2d = (
                    safe_midi[None, :]
                    if var_total_frames == total_frames
                    else _interp_1d_curve(safe_midi, var_total_frames)[None, :]
                )
                var_f0_2d = (
                    var_f0_hz[None, :]
                    if var_total_frames == total_frames
                    else _interp_1d_curve(var_f0_hz, var_total_frames)[None, :]
                )

                v_ling_saved: dict[str, Any] = {}
                p_ling_saved = stage12.get("p_ling_saved") or {}
                if loaded_bank.variance_linguistic_session is not None:
                    v_ling_inp_names = {i.name for i in loaded_bank.variance_linguistic_session.get_inputs()}
                    can_reuse_p_ling = (
                        bool(p_ling_saved)
                        and loaded_bank.variance_linguistic_session is loaded_bank.pitch_linguistic_session
                        and "ph_dur" not in v_ling_inp_names
                        and "durations" not in v_ling_inp_names
                        and var_mod.phoneme_to_id == pitch_mod.phoneme_to_id
                        and var_mod.languages_map == pitch_mod.languages_map
                        and abs(var_fps - pitch_fps) <= 1e-6
                    )
                    if can_reuse_p_ling:
                        v_ling_saved = p_ling_saved
                    else:
                        v_ling_saved = self._run_linguistic_session(
                            loaded_bank.variance_linguistic_session,
                            tokens_arr=var_tokens_arr,
                            languages_arr=var_languages_arr,
                            word_div_arr=word_div_arr,
                            word_dur_arr=var_word_dur_arr,
                            ph_dur_arr=var_durs_arr,
                            spk_vec=var_spk_for_ling,
                            num_phonemes=num_phonemes,
                            num_frames=var_total_frames,
                            hidden_size=var_mod.hidden_size,
                        )
                else:
                    v_ling_saved = p_ling_saved

                v_steps = 8 if fast_preview else 16
                v_inp_names = {inp.name for inp in loaded_bank.variance_session.get_inputs()}
                v_eff_cont: Optional[bool] = None
                if "steps" in v_inp_names and "speedup" not in v_inp_names:
                    v_eff_cont = True
                elif "speedup" in v_inp_names and "steps" not in v_inp_names:
                    v_eff_cont = False
                v_sampling = build_diffusion_sampling_inputs(
                    var_mod,
                    target_steps=v_steps,
                    needs_depth=("depth" in v_inp_names),
                    continuous_override=v_eff_cont,
                    respect_config_depth_flags=False,
                )

                zeros_var = np.zeros((1, var_total_frames), dtype=np.float32)
                v_feed: dict[str, Any] = {}
                for inp in loaded_bank.variance_session.get_inputs():
                    name = inp.name
                    if name in v_ling_saved:
                        v_feed[name] = _adapt_array(v_ling_saved[name], inp)
                    elif name == "tokens":
                        v_feed[name] = _adapt_array(var_tokens_arr, inp)
                    elif name in ("languages", "lang_id"):
                        v_feed[name] = _adapt_array(var_languages_arr, inp)
                    elif name in ("ph_dur", "durations"):
                        v_feed[name] = _adapt_array(var_durs_arr, inp)
                    elif name == "pitch":
                        v_feed[name] = _adapt_array(var_pitch_2d, inp)
                    elif name == "f0":
                        v_feed[name] = _adapt_array(var_f0_2d, inp)
                    elif name in ("energy", "breathiness", "voicing", "tension"):
                        # OpenUtau DiffSingerVariance.cs:197-220 feeds explicit 0.0 tensors with retake=True
                        v_feed[name] = _adapt_array(zeros_var, inp)
                    elif name == "retake":
                        rank = len(inp.shape or ())
                        if rank == 3:
                            if isinstance(inp.shape[-1], int) and inp.shape[-1] > 0:
                                ch = inp.shape[-1]
                            else:
                                ch = sum(
                                    1
                                    for flag in (
                                        var_mod.predict_energy,
                                        var_mod.predict_breathiness,
                                        var_mod.predict_voicing,
                                        var_mod.predict_tension,
                                    )
                                    if flag
                                ) or 4
                            v_feed[name] = np.ones((1, var_total_frames, ch), dtype=np.bool_)
                        else:
                            v_feed[name] = _adapt_array(np.ones((1, var_total_frames), dtype=np.bool_), inp)
                    elif name == "spk_embed":
                        vec = (
                            var_spk_tensor
                            if var_spk_tensor is not None
                            else np.zeros((var_mod.hidden_size,), dtype=np.float32)
                        )
                        v_feed[name] = _adapt_array(vec, inp, prefer_axis1=var_total_frames)
                    elif name in v_sampling:
                        v_feed[name] = _shape_scalar(v_sampling[name].item(), inp)
                    else:
                        v_feed[name] = _build_default_tensor(
                            inp,
                            num_phonemes=num_phonemes,
                            num_frames=var_total_frames,
                            hidden_size=var_mod.hidden_size,
                        )
                v_out_names = [o.name for o in loaded_bank.variance_session.get_outputs()]
                v_outs = dict(zip(v_out_names, loaded_bank.variance_session.run(v_out_names, v_feed)))
                explicit_disabled = {
                    "energy": var_mod.has_explicit_predict_energy and not var_mod.predict_energy,
                    "breathiness": var_mod.has_explicit_predict_breathiness and not var_mod.predict_breathiness,
                    "voicing": var_mod.has_explicit_predict_voicing and not var_mod.predict_voicing,
                    "tension": var_mod.has_explicit_predict_tension and not var_mod.predict_tension,
                }
                var_ok = True
                for key in ("energy", "breathiness", "voicing", "tension"):
                    if explicit_disabled[key]:
                        continue
                    val = v_outs.get(f"{key}_pred")
                    if val is None:
                        val = v_outs.get(key)
                    if val is not None:
                        arr = np.asarray(val, dtype=np.float32).reshape(-1)
                        if arr.size > 0 and np.all(np.isfinite(arr)):
                            if arr.size != total_frames:
                                arr = _interp_1d_curve(arr, total_frames)
                            if key == "tension":
                                arr = np.clip(arr, -10.0, 10.0)
                            else:
                                arr = np.clip(arr, -96.0, 0.0)
                            computed[key] = arr.astype(np.float32)
            except Exception as exc:
                var_ok = False
                logger.warning("Variance ONNX stage failed, using safe physical fallback curves: %s", exc)

            base_variance = computed
            if var_ok:
                with self._session_lock:
                    if self._bank_gen.get(config.bank_id, 0) == bank_gen_before:
                        with self._cache_lock:
                            self._variance_cache[var_cache_key] = base_variance
                            self._variance_cache.move_to_end(var_cache_key)
                            self._bank_variance_keys.setdefault(config.bank_id, set()).add(var_cache_key)
                            while len(self._variance_cache) > _MAX_VARIANCE_CACHE_ENTRIES:
                                ev_vk, _ = self._variance_cache.popitem(last=False)
                                for vks in self._bank_variance_keys.values():
                                    vks.discard(ev_vk)

        var_cur: dict[str, Any] = {k: v.copy() for k, v in base_variance.items()}

        # Apply regional Variance Retakes (strictly zero outside region boundaries)
        if params is not None and params.retake_regions and var_cur:
            for reg in params.retake_regions:
                if reg.end_tick <= reg.start_tick or reg.target not in ("variance", "both"):
                    continue
                in_reg = (frame_ticks >= float(reg.start_tick)) & (frame_ticks <= float(reg.end_tick))
                idxs = np.nonzero(in_reg)[0]
                if idxs.size < 2:
                    continue
                s_f = int(idxs[0])
                e_f = int(idxs[-1]) + 1
                seg_len = e_f - s_f
                seed_mix = ((int(reg.seed) * 1000003) ^ (int(reg.take_index) * 9176) ^ 0x5A3C9E1B) & 0x7FFFFFFF
                vm_seg = voiced_frame_mask[s_f:e_f]
                for k_idx, (vk, full_v) in enumerate(var_cur.items()):
                    amp = 1.6 if vk == "tension" else 4.5
                    delta_v = _seeded_smooth_phrase_offset(
                        seg_len, ac_fps, seed_mix ^ (0x2001 * (k_idx + 1)), amp, voiced_mask=vm_seg
                    )
                    lo_v, hi_v = (-10.0, 10.0) if vk == "tension" else (-96.0, 0.0)
                    full_v[s_f:e_f] = np.clip(full_v[s_f:e_f] + delta_v, lo_v, hi_v).astype(np.float32)

        return var_cur

    def predict_expression_curves(
        self,
        bank_id: str,
        notes: list[NoteItem],
        tempos: list[TempoPoint],
        *,
        speaker: Optional[str] = None,
        language: Literal["ja", "zh", "en"] = "ja",
        ticks_per_beat: int = 480,
        params: Optional[TrackParams] = None,
    ) -> dict[str, Any]:
        """Lightweight Stage 1-3 expression curve prediction (never executes acoustic or vocoder ONNX)."""
        if not get_onnx_runtime_info()["onnx_ready"]:
            raise RuntimeError(t("audio.ds.ort_unavailable_curves"))

        import numpy as np

        validate_bank_id(bank_id)
        loaded_bank, bank_gen_before = self._get_or_load_bank(bank_id)
        config = loaded_bank.config
        capabilities = self._extract_bank_expression_capabilities(loaded_bank)

        timeline = self._prepare_note_timeline(
            config, notes, tempos, language=language, ticks_per_beat=ticks_per_beat
        )
        chosen_speaker = (
            speaker
            if speaker and (speaker in config.speaker_embeds or speaker in config.speakers)
            else (config.speakers[0] if config.speakers else None)
        )

        with loaded_bank.infer_lock:
            stage12 = self._run_stage13_prediction(
                loaded_bank=loaded_bank,
                bank_gen_before=bank_gen_before,
                timeline=timeline,
                chosen_speaker=chosen_speaker,
                fast_preview=True,
                params=params,
            )
            frame_ticks = stage12["frame_ticks"]
            frame_times_sec = stage12["frame_times_sec"]
            ai_midi_pred = stage12["ai_midi_pred"]
            eval_ch = self._evaluate_expression_channels(
                params, frame_ticks, frame_times_sec, ai_midi_pred, chosen_speaker, config
            )
            final_midi = eval_ch["final_midi"]
            variance_curves = self._run_stage3_variance(
                loaded_bank=loaded_bank,
                bank_gen_before=bank_gen_before,
                timeline=timeline,
                stage12=stage12,
                target_midi=final_midi,
                chosen_speaker=chosen_speaker,
                fast_preview=True,
                params=params,
            )

        # Sample uniformly every 15 ticks (auto-widened to stay strictly <= 6000 points)
        span = max(1, timeline.end_tick - timeline.start_tick)
        step = max(
            _DEFAULT_PREVIEW_STEP_TICKS,
            int(math.ceil(span / float(_MAX_PREVIEW_CURVE_POINTS - 1))),
        )
        sample_ticks = np.arange(timeline.start_tick, timeline.end_tick + 1, step, dtype=np.int64)
        if sample_ticks.size == 0 or int(sample_ticks[-1]) < timeline.end_tick:
            if sample_ticks.size < _MAX_PREVIEW_CURVE_POINTS:
                sample_ticks = np.append(sample_ticks, np.int64(timeline.end_tick))
        if sample_ticks.size > _MAX_PREVIEW_CURVE_POINTS:
            sample_ticks = sample_ticks[:_MAX_PREVIEW_CURVE_POINTS]

        sample_ticks_f = sample_ticks.astype(np.float64)
        base_midi_sampled = np.interp(sample_ticks_f, frame_ticks, ai_midi_pred.astype(np.float64))
        final_midi_sampled = np.interp(sample_ticks_f, frame_ticks, final_midi.astype(np.float64))

        base_pitch_cents = [
            [int(t), round(float(m * 100.0), 2)] for t, m in zip(sample_ticks, base_midi_sampled)
        ]
        final_pitch_cents = [
            [int(t), round(float(m * 100.0), 2)] for t, m in zip(sample_ticks, final_midi_sampled)
        ]

        base_variance: dict[str, list[list[Any]]] = {}
        for vk, v_arr in variance_curves.items():
            sampled_v = np.interp(sample_ticks_f, frame_ticks, v_arr.astype(np.float64))
            if vk == "tension":
                norm_v = np.clip(sampled_v / 5.0, -1.0, 1.0)
                out_key = "tension"
            elif vk == "breathiness":
                norm_v = np.clip((sampled_v + 48.0) / 30.0, -1.0, 1.0)
                out_key = "breathiness"
            elif vk == "voicing":
                norm_v = np.clip((sampled_v + 60.0) / 48.0, 0.0, 1.0)
                out_key = "voicing"
            else:
                norm_v = np.clip(sampled_v + 16.0, -24.0, 12.0)
                out_key = "dynamics"
            base_variance[out_key] = [
                [int(t), round(float(val), 4)] for t, val in zip(sample_ticks, norm_v)
            ]

        return {
            "sample_step_ticks": int(step),
            "start_tick": int(timeline.start_tick),
            "end_tick": int(timeline.end_tick),
            "base_pitch_cents": base_pitch_cents,
            "final_pitch_cents": final_pitch_cents,
            "base_variance": base_variance,
            "capabilities": capabilities,
        }

    def reset_thread_render_meta(self) -> None:
        self._tls.last_lead_in_sec = 0.0

    def get_thread_lead_in_sec(self) -> float:
        val = getattr(self._tls, "last_lead_in_sec", 0.0)
        return float(val) if isinstance(val, (int, float)) and math.isfinite(val) and val >= 0.0 else 0.0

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
        params: Optional[TrackParams] = None,
    ) -> bytes:
        """Synthesize Utatan notes to mono 16-bit PCM WAV via OpenUtau DiffSinger ONNX models."""
        wav_bytes, _meta = self.render_notes_to_wav_with_meta(
            bank_id=bank_id,
            notes=notes,
            tempos=tempos,
            speaker=speaker,
            language=language,
            ticks_per_beat=ticks_per_beat,
            fast_preview=fast_preview,
            params=params,
        )
        return wav_bytes

    def render_notes_to_wav_with_meta(
        self,
        bank_id: str,
        notes: list[NoteItem],
        tempos: list[TempoPoint],
        *,
        speaker: Optional[str] = None,
        language: Literal["ja", "zh", "en"] = "ja",
        ticks_per_beat: int = 480,
        fast_preview: bool = False,
        params: Optional[TrackParams] = None,
    ) -> tuple[bytes, dict[str, Any]]:
        """Synthesize WAV and return exact acoustic alignment metadata (including Note 0 onset lead_in_sec)."""
        if not get_onnx_runtime_info()["onnx_ready"]:
            raise RuntimeError(t("audio.ds.ort_unavailable_render"))

        import numpy as np

        validate_bank_id(bank_id)
        loaded_bank, bank_gen_before = self._get_or_load_bank(bank_id)
        config = loaded_bank.config
        loaded_vocoder, voc_gen_before = self._get_or_load_vocoder(config)

        timeline = self._prepare_note_timeline(
            config, notes, tempos, language=language, ticks_per_beat=ticks_per_beat
        )

        chosen_speaker = (
            speaker
            if speaker and (speaker in config.speaker_embeds or speaker in config.speakers)
            else (config.speakers[0] if config.speakers else None)
        )

        # Build bounded LRU WAV cache key (strictly unchanged when params is None or all neutral)
        expr_sig = compute_params_signature(
            params,
            timeline.start_tick,
            timeline.end_tick,
            relevant_note_ids=timeline.note_ids_rendered,
        )
        cache_obj: dict[str, Any] = {
            "b": bank_id,
            "sig": config.mtime_sig,
            "voc": loaded_vocoder.vocoder_id,
            "spk": chosen_speaker or "",
            "lang": timeline.lang,
            "fast": bool(fast_preview),
            "n": timeline.cache_sig_notes,
        }
        if expr_sig:
            cache_obj["expr"] = expr_sig
        cache_payload = json.dumps(cache_obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        cache_key = hashlib.sha256(cache_payload).hexdigest()

        with self._cache_lock:
            cached_wav = self._wav_cache.get(cache_key)
            if cached_wav is not None:
                self._wav_cache.move_to_end(cache_key)
                cached_lead = float(self._wav_lead_in_cache.get(cache_key, 0.0))
                self._tls.last_lead_in_sec = cached_lead
                return cached_wav, {"lead_in_sec": cached_lead, "sample_rate": loaded_vocoder.sample_rate}

        # Run Stages 1-4 under bank infer_lock (never holding _session_lock!)
        dsp_curves: dict[str, Any] = {}
        infer_meta: dict[str, Any] = {}
        with loaded_bank.infer_lock:
            mel, f0_hz, sp_lead_frames = self._run_bank_inference(
                loaded_bank=loaded_bank,
                bank_gen_before=bank_gen_before,
                timeline=timeline,
                chosen_speaker=chosen_speaker,
                fast_preview=fast_preview,
                params=params,
                dsp_curves_out=dsp_curves,
                render_meta_out=infer_meta,
            )
        final_midi = infer_meta.get("final_midi")
        voiced_mask = infer_meta.get("voiced_mask")
        onset_lead_frames = int(infer_meta.get("onset_lead_frames", 0))

        # Convert mel log base using exact OpenUtau constants when acoustic and vocoder differ
        if config.mel_base != loaded_vocoder.mel_base:
            if config.mel_base == "10" and loaded_vocoder.mel_base == "e":
                mel = mel * np.float32(_MEL_10_TO_E)
            elif config.mel_base == "e" and loaded_vocoder.mel_base == "10":
                mel = mel * np.float32(_MEL_E_TO_10)

        # Run vocoder under vocoder infer_lock using TRUE f0_hz for exact pitch faithfulness
        with loaded_vocoder.infer_lock:
            waveform = self._run_vocoder_inference(loaded_vocoder, mel, f0_hz)

        # Compensate NSF-HiFiGAN extreme high-register (> C6 / MIDI 84) energy collapse (bit-exact no-op <= 84)
        if final_midi is not None and voiced_mask is not None:
            waveform = _apply_high_f0_vocoder_rescue(
                waveform,
                loaded_vocoder.sample_rate,
                final_midi,
                voiced_mask,
            )

        # Apply post-vocoder physical glottal & expression DSP (100% bit-exact passthrough when neutral)
        if dsp_curves:
            mel_frames = int(mel.shape[1])

            def _align_dsp(arr: Optional[Any]) -> Optional[Any]:
                if arr is None:
                    return None
                a = np.asarray(arr, dtype=np.float32).reshape(-1)
                if a.size == mel_frames:
                    return a
                return _interp_1d_curve(a, mel_frames)

            waveform = apply_vocal_expression_dsp(
                waveform,
                loaded_vocoder.sample_rate,
                loaded_vocoder.hop_size,
                f0_hz.reshape(-1),
                dynamics_db=_align_dsp(dsp_curves.get("dynamics_db")),
                growl=_align_dsp(dsp_curves.get("growl")),
                tension_dsp=_align_dsp(dsp_curves.get("tension_dsp")),
                breathiness_dsp=_align_dsp(dsp_curves.get("breathiness_dsp")),
                voicing_dsp=_align_dsp(dsp_curves.get("voicing_dsp")),
                gender_dsp=_align_dsp(dsp_curves.get("gender_dsp")),
            )

        # Trim ONLY leading SP silence frames (_HEAD_FRAMES=8) so Note 0's anticipated onset consonant is preserved
        sp_lead_sec = (max(0, int(sp_lead_frames)) * float(config.hop_size)) / float(config.sample_rate)
        onset_lead_sec = (max(0, int(onset_lead_frames)) * float(config.hop_size)) / float(config.sample_rate)
        lead_in_samples = int(round(sp_lead_sec * float(loaded_vocoder.sample_rate)))
        if lead_in_samples > 0 and waveform.size > lead_in_samples + loaded_vocoder.hop_size:
            waveform = waveform[lead_in_samples:].copy()
            fade_len = min(waveform.size, max(16, int(loaded_vocoder.sample_rate * 0.002)))
            waveform[:fade_len] *= np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
        else:
            onset_lead_sec = sp_lead_sec + onset_lead_sec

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
                        self._wav_lead_in_cache[cache_key] = onset_lead_sec
                        self._wav_cache_bytes += len(wav_bytes)
                        self._wav_cache.move_to_end(cache_key)
                        self._bank_cache_keys.setdefault(bank_id, set()).add(cache_key)
                        while (
                            self._wav_cache
                            and (
                                len(self._wav_cache) > _MAX_WAV_CACHE_ENTRIES
                                or self._wav_cache_bytes > _MAX_WAV_CACHE_BYTES
                            )
                        ):
                            evicted_k, evicted_v = self._wav_cache.popitem(last=False)
                            self._wav_lead_in_cache.pop(evicted_k, None)
                            self._wav_cache_bytes = max(0, self._wav_cache_bytes - len(evicted_v))
                            for key_set in self._bank_cache_keys.values():
                                key_set.discard(evicted_k)

        self._tls.last_lead_in_sec = onset_lead_sec
        return wav_bytes, {"lead_in_sec": onset_lead_sec, "sample_rate": loaded_vocoder.sample_rate}

    def _run_linguistic_session(
        self,
        sess: Any,
        *,
        tokens_arr: Any,
        languages_arr: Any,
        word_div_arr: Any,
        word_dur_arr: Any,
        ph_dur_arr: Optional[Any] = None,
        spk_vec: Optional[Any] = None,
        num_phonemes: int,
        num_frames: int,
        hidden_size: int,
    ) -> dict[str, Any]:
        import numpy as np

        feed: dict[str, Any] = {}
        for inp in sess.get_inputs():
            name = inp.name
            if name == "tokens":
                feed[name] = _adapt_array(tokens_arr, inp)
            elif name in ("languages", "lang_id", "lang"):
                feed[name] = _adapt_array(languages_arr, inp)
            elif name in ("ph_dur", "durations"):
                if ph_dur_arr is not None:
                    feed[name] = _adapt_array(ph_dur_arr, inp)
                else:
                    feed[name] = _adapt_array(np.ones((1, max(1, num_phonemes)), dtype=np.int64), inp)
            elif name == "word_div":
                feed[name] = _adapt_array(word_div_arr, inp)
            elif name == "word_dur":
                feed[name] = _adapt_array(word_dur_arr, inp)
            elif name == "spk_embed":
                vec = spk_vec if spk_vec is not None else np.zeros((hidden_size,), dtype=np.float32)
                feed[name] = _adapt_array(vec, inp, prefer_axis1=num_phonemes)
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
        bank_gen_before: int,
        timeline: _PreparedTimeline,
        chosen_speaker: Optional[str],
        fast_preview: bool,
        params: Optional[TrackParams],
        dsp_curves_out: Optional[dict[str, Any]] = None,
        render_meta_out: Optional[dict[str, Any]] = None,
    ) -> tuple[Any, Any, int]:
        import numpy as np

        config = loaded_bank.config
        main_mod = config.main_config or DiffSingerModuleConfig(
            name="main",
            module_dir=config.root_dir,
            sample_rate=config.sample_rate,
            hop_size=config.hop_size,
            num_mel_bins=config.num_mel_bins,
            hidden_size=config.hidden_size,
            mel_base=config.mel_base,
            dur_type=config.dur_mode,
            use_continuous_acceleration=config.use_continuous_acceleration,
            use_shallow_diffusion=config.use_shallow_diffusion,
            use_variable_depth=config.use_variable_depth,
            max_depth=config.max_depth,
            k_step=config.k_step,
            use_lang_id=config.use_lang_id,
            phoneme_to_id=config.phoneme_to_id,
            languages_map=config.languages_map,
            lang_prefixes=config.lang_prefixes,
            speakers=config.speakers,
            speaker_embeds=config.speaker_embeds,
        )

        # Stages 1-2: dsdur (500ms SP) + dspitch (constant 60.0) + regional pitch retakes
        stage12 = self._run_stage13_prediction(
            loaded_bank=loaded_bank,
            bank_gen_before=bank_gen_before,
            timeline=timeline,
            chosen_speaker=chosen_speaker,
            fast_preview=fast_preview,
            params=params,
        )

        ph_names = stage12["ph_names"]
        ph_is_rest = stage12["ph_is_rest"]
        ph_langs = stage12["ph_langs"]
        durations_list = stage12["durations_list"]
        durations_arr = np.array([durations_list], dtype=np.int64)
        total_frames = int(stage12["total_frames"])
        sp_lead_frames = int(stage12["sp_lead_frames"])
        onset_lead_frames = int(stage12["onset_lead_frames"])
        voiced_frame_mask = stage12["voiced_frame_mask"]
        num_phonemes = len(ph_names)
        ling_outputs = stage12["ling_outputs"]

        eval_ch = self._evaluate_expression_channels(
            params,
            stage12["frame_ticks"],
            stage12["frame_times_sec"],
            stage12["ai_midi_pred"],
            chosen_speaker,
            config,
        )
        final_midi = eval_ch["final_midi"]
        # True F0 for vocoder; soft-clamped MIDI only for extreme out-of-range acoustic stability (> MIDI 86)
        f0_hz_true = (440.0 * np.power(2.0, (final_midi - 69.0) / 12.0)).astype(np.float32)[None, :]
        acoustic_midi = _soft_clamp_acoustic_midi(final_midi)
        pitch_midi_2d = acoustic_midi[None, :]
        ac_f0_hz = (440.0 * np.power(2.0, (acoustic_midi - 69.0) / 12.0)).astype(np.float32)[None, :]

        # Stage 3 (OpenUtau DiffSingerVariance): run AFTER user pitch edits so voicing/breathiness track final pitch!
        variance_curves = self._run_stage3_variance(
            loaded_bank=loaded_bank,
            bank_gen_before=bank_gen_before,
            timeline=timeline,
            stage12=stage12,
            target_midi=final_midi,
            chosen_speaker=chosen_speaker,
            fast_preview=fast_preview,
            params=params,
        )

        # Stage 4: Acoustic model with full native variance + gender/velocity/timbre_morph injection
        ac_tokens_arr, ac_languages_arr = _encode_phonemes_for_module(
            ph_names, ph_is_rest, timeline.lang, main_mod, config, ph_langs=ph_langs
        )
        ac_spk_tensor = _build_module_speaker_tensor(
            main_mod,
            chosen_speaker,
            eval_ch["morph_target_speaker"],
            eval_ch["timbre_morph"] if eval_ch["active"] else None,
            total_frames,
        )
        fallback_variance = _build_safe_variance_fallback(
            ph_names, ph_is_rest, durations_list, total_frames, config
        )

        steps_val = 8 if fast_preview else 20
        req_depth = min(main_mod.max_depth, 0.7) if fast_preview else main_mod.max_depth
        ac_inp_names = {inp.name for inp in loaded_bank.acoustic_session.get_inputs()}
        ac_eff_cont: Optional[bool] = None
        if "steps" in ac_inp_names and "speedup" not in ac_inp_names:
            ac_eff_cont = True
        elif "speedup" in ac_inp_names and "steps" not in ac_inp_names:
            ac_eff_cont = False
        ac_sampling = build_diffusion_sampling_inputs(
            main_mod,
            target_steps=steps_val,
            depth_override=req_depth,
            needs_depth=("depth" in ac_inp_names),
            continuous_override=ac_eff_cont,
            respect_config_depth_flags=False,
        )

        # Prepare variance inputs and DSP fallback routing
        var_base: dict[str, Any] = {}
        for vk in ("energy", "breathiness", "voicing", "tension"):
            raw_v = variance_curves.get(vk)
            if raw_v is not None and raw_v.size == total_frames:
                var_base[vk] = raw_v.astype(np.float32, copy=True)[None, :]
            else:
                var_base[vk] = fallback_variance[vk].copy()

        dsp_curves: dict[str, Any] = {}
        gender_2d = np.zeros((1, total_frames), dtype=np.float32)
        velocity_2d = np.ones((1, total_frames), dtype=np.float32)

        if eval_ch["active"]:
            # Tension (-1..1): native +5.0 scale or DSP fallback
            t_curve = eval_ch["tension"]
            if "tension" in ac_inp_names:
                if np.any(np.abs(t_curve) > 1e-4):
                    var_base["tension"] = np.clip(var_base["tension"] + t_curve[None, :] * 5.0, -10.0, 10.0)
            else:
                dsp_curves["tension_dsp"] = t_curve

            # Breathiness (-1..1): native +18.0 dB scale or DSP fallback
            b_curve = eval_ch["breathiness"]
            if "breathiness" in ac_inp_names:
                if np.any(np.abs(b_curve) > 1e-4):
                    var_base["breathiness"] = np.clip(var_base["breathiness"] + b_curve[None, :] * 18.0, -96.0, 0.0)
            else:
                dsp_curves["breathiness_dsp"] = b_curve

            # Voicing (0..1): native (v - 1.0) * 36.0 dB or DSP whisper fallback
            v_curve = eval_ch["voicing"]
            if "voicing" in ac_inp_names:
                if np.any(v_curve < 1.0 - 1e-4):
                    var_base["voicing"] = np.clip(
                        var_base["voicing"] + (v_curve[None, :] - 1.0) * 36.0, -96.0, 0.0
                    )
            else:
                dsp_curves["voicing_dsp"] = v_curve

            # Dynamics (-24..+12 dB): 50% native energy + 50% post DSP when energy exists, else 100% DSP
            d_curve = eval_ch["dynamics"]
            if "energy" in ac_inp_names:
                if np.any(np.abs(d_curve) > 1e-4):
                    var_base["energy"] = np.clip(var_base["energy"] + 0.5 * d_curve[None, :], -96.0, 0.0)
                    dsp_curves["dynamics_db"] = 0.5 * d_curve
            else:
                dsp_curves["dynamics_db"] = d_curve

            # Gender (-1..1): native acoustic input or DSP formant shift fallback
            g_curve = eval_ch["gender"]
            if "gender" in ac_inp_names:
                gender_2d = np.clip(g_curve, -1.0, 1.0)[None, :].astype(np.float32)
            else:
                dsp_curves["gender_dsp"] = g_curve

            # Velocity (0.25..3.0): native acoustic input
            if "velocity" in ac_inp_names:
                velocity_2d = np.clip(eval_ch["velocity"], 0.25, 3.0)[None, :].astype(np.float32)

            # Growl (0..1): always rendered by physical false-vocal-fold DSP
            dsp_curves["growl"] = eval_ch["growl"]

        ac_feed: dict[str, Any] = {}
        for inp in loaded_bank.acoustic_session.get_inputs():
            name = inp.name
            if name == "tokens":
                ac_feed[name] = _adapt_array(ac_tokens_arr, inp)
            elif name in ("languages", "lang_id"):
                ac_feed[name] = _adapt_array(ac_languages_arr, inp)
            elif name in ("durations", "ph_dur"):
                ac_feed[name] = _adapt_array(durations_arr, inp)
            elif name == "f0":
                ac_feed[name] = _adapt_array(ac_f0_hz, inp)
            elif name == "pitch":
                ac_feed[name] = _adapt_array(pitch_midi_2d, inp)
            elif name == "spk_embed":
                vec = ac_spk_tensor if ac_spk_tensor is not None else np.zeros((main_mod.hidden_size,), dtype=np.float32)
                ac_feed[name] = _adapt_array(vec, inp, prefer_axis1=total_frames)
            elif name == "gender":
                ac_feed[name] = _adapt_array(gender_2d, inp)
            elif name == "velocity":
                ac_feed[name] = _adapt_array(velocity_2d, inp)
            elif name in ("energy", "breathiness", "voicing", "tension"):
                ac_feed[name] = _adapt_array(var_base[name], inp)
            elif name in ac_sampling:
                ac_feed[name] = _shape_scalar(ac_sampling[name].item(), inp)
            elif name in ling_outputs:
                ac_feed[name] = _adapt_array(ling_outputs[name], inp)
            else:
                ac_feed[name] = _build_default_tensor(
                    inp,
                    num_phonemes=num_phonemes,
                    num_frames=total_frames,
                    hidden_size=main_mod.hidden_size,
                )

        ac_out_names = [o.name for o in loaded_bank.acoustic_session.get_outputs()]
        ac_outs = dict(zip(ac_out_names, loaded_bank.acoustic_session.run(ac_out_names, ac_feed)))
        mel_raw = ac_outs.get("mel")
        if mel_raw is None and ac_outs:
            mel_raw = next(iter(ac_outs.values()))
        if mel_raw is None:
            raise RuntimeError(t("audio.ds.acoustic_no_mel"))

        mel = np.asarray(mel_raw, dtype=np.float32)
        if mel.ndim == 2:
            mel = mel[None, :, :]
        if mel.ndim != 3 or mel.shape[0] <= 0 or mel.shape[1] <= 0 or mel.shape[2] <= 0:
            raise RuntimeError(
                t("audio.ds.acoustic_invalid_mel_shape", shape=str(tuple(mel.shape)))
            )
        if mel.shape[1] == main_mod.num_mel_bins and mel.shape[2] != main_mod.num_mel_bins:
            mel = np.transpose(mel, (0, 2, 1))
        mel = np.nan_to_num(mel, nan=0.0, posinf=0.0, neginf=0.0)

        mel_frames = int(mel.shape[1])
        if f0_hz_true.shape[1] > mel_frames:
            f0_hz_true = f0_hz_true[:, :mel_frames]
        elif f0_hz_true.shape[1] < mel_frames:
            pad_n = mel_frames - f0_hz_true.shape[1]
            f0_hz_true = np.pad(f0_hz_true, ((0, 0), (0, pad_n)), mode="edge")

        if dsp_curves_out is not None:
            dsp_curves_out.clear()
            dsp_curves_out.update(dsp_curves)
        if render_meta_out is not None:
            render_meta_out["final_midi"] = final_midi
            render_meta_out["voiced_mask"] = voiced_frame_mask
            render_meta_out["onset_lead_frames"] = onset_lead_frames

        return (
            np.ascontiguousarray(mel, dtype=np.float32),
            np.ascontiguousarray(f0_hz_true, dtype=np.float32),
            sp_lead_frames,
        )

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
            raise RuntimeError(t("audio.ds.vocoder_no_waveform"))
        wav = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
        return wav


diffsinger_engine = DiffSingerEngine()
voicebank_manager.set_bank_changed_callback(diffsinger_engine.evict_bank)
