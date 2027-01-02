"""In-process embedded VOICEVOX Core AI Japanese singing synthesizer with LRU audio cache."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import math
import threading
import wave
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from app.audio.compute_config import get_compute_config, gpu_worker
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
from app.core.runtime_paths import get_voicevox_runtime_dir
from app.i18n import t
from app.japanese.analyzer import split_hiragana_to_morae
from app.japanese.phonemes import (
    KANA_TO_ROMAJI,
    hiragana_to_katakana,
    katakana_to_hiragana,
    trailing_vowel_hiragana,
)

logger = logging.getLogger("utatan.embedded_singer")

VOICEVOX_FRAME_RATE = 93.75  # Standard VOICEVOX singing frame rate (Hz)
LEAD_IN_FRAMES = 15  # 0.16s silent lead-in required by VOICEVOX singing score
TAIL_OUT_FRAMES = 20
_MAX_RENDER_SECONDS = 75.0
_MAX_NOTES = 600
_MAX_CACHE_ENTRIES = 128
_MAX_CACHED_WAV_BYTES = 16 * 1024 * 1024
_MAX_PREVIEW_CURVE_POINTS = 6000
_DEFAULT_PREVIEW_STEP_TICKS = 15
_VOICEVOX_VOWEL_PHONEMES = frozenset({"a", "i", "u", "e", "o", "A", "I", "U", "E", "O", "N"})
_VOICEVOX_CAPABILITIES: dict[str, Any] = {
    "native_channels": ["pitch_dev", "pitch_abs", "dynamics"],
    "dsp_channels": ["vibrato_depth", "vibrato_rate", "tension", "breathiness", "voicing", "gender", "growl"],
    "speakers": [],
    "supports_retake": False,
    "supports_phoneme_timing": True,
}

RUNTIME_ROOT = get_voicevox_runtime_dir()

# Reverse Romaji -> Katakana lookup for projects displayed in Romaji mode
_ROMAJI_TO_KATAKANA: dict[str, str] = {}
for _hira, _rom in KANA_TO_ROMAJI.items():
    if _rom not in ("-", "cl", "br") and _rom not in _ROMAJI_TO_KATAKANA:
        _ROMAJI_TO_KATAKANA[_rom] = hiragana_to_katakana(_hira)
_ROMAJI_TO_KATAKANA.update(
    {
        "wi": "ウィ",
        "we": "ウェ",
        "si": "シ",
        "ti": "チ",
        "tu": "ツ",
        "hu": "フ",
        "zi": "ジ",
        "di": "ジ",
        "du": "ズ",
        "wo": "オ",
        "nn": "ン",
    }
)

# Normalize historical or non-phonemic katakana rejected by VOICEVOX singing score
_KATAKANA_REWRITE: dict[str, str] = {
    "ヲ": "オ",
    "ヂ": "ジ",
    "ヅ": "ズ",
    "ヰ": "イ",
    "ヱ": "エ",
    "ァ": "ア",
    "ィ": "イ",
    "ゥ": "ウ",
    "ェ": "エ",
    "ォ": "オ",
    "ャ": "ヤ",
    "ュ": "ユ",
    "ョ": "ヨ",
    "ヮ": "ワ",
    "ヵ": "カ",
    "ヶ": "ケ",
}

_VALID_SMALL_SECOND = set("ァィゥェォャュョ")

# Empirically verified 2-character katakana morae accepted by VOICEVOX Core 0.17 singing score
_SUPPORTED_TWO_CHAR_KATA: set[str] = {
    "キャ", "キュ", "キェ", "キョ",
    "ギャ", "ギュ", "ギェ", "ギョ",
    "シャ", "シュ", "シェ", "ショ", "スィ",
    "ジャ", "ジュ", "ジェ", "ジョ", "ズィ",
    "チャ", "チュ", "チェ", "チョ",
    "ツァ", "ツィ", "ツェ", "ツォ",
    "テャ", "ティ", "テュ", "テョ", "トゥ",
    "デャ", "ディ", "デュ", "デョ", "ドゥ",
    "ニャ", "ニュ", "ニェ", "ニョ",
    "ヒャ", "ヒュ", "ヒェ", "ヒョ",
    "ファ", "フィ", "フェ", "フォ",
    "ビャ", "ビュ", "ビェ", "ビョ",
    "ピャ", "ピュ", "ピェ", "ピョ",
    "ミャ", "ミュ", "ミェ", "ミョ",
    "イェ",
    "リャ", "リュ", "リェ", "リョ",
    "ウィ", "ウェ", "ウォ",
    "ヴァ", "ヴィ", "ヴェ", "ヴォ",
}

_PAIR_REWRITE: dict[str, str] = {
    "キィ": "キ", "ギィ": "ギ", "シィ": "シ", "ジィ": "ジ", "チィ": "チ",
    "ニィ": "ニ", "ヒィ": "ヒ", "ビィ": "ビ", "ピィ": "ピ", "ミィ": "ミ", "リィ": "リ",
    "テェ": "テ", "デェ": "デ",
    "クァ": "カ", "クィ": "キ", "クェ": "ケ", "クォ": "コ",
    "グァ": "ガ", "グィ": "ギ", "グェ": "ゲ", "グォ": "ゴ",
    "フャ": "ヒャ", "フュ": "ヒュ", "フョ": "ヒョ",
    "ヴュ": "ビュ",
    "ヂャ": "ジャ", "ヂュ": "ジュ", "ヂョ": "ジョ",
    "ヅァ": "ザ", "ヅィ": "ズィ", "ヅェ": "ゼ", "ヅォ": "ゾ",
}


def _is_katakana_char(ch: str) -> bool:
    code = ord(ch)
    return 0x30A1 <= code <= 0x30F6


def normalize_singing_mora(raw_lyric: str, is_slur: bool, last_hiragana: str) -> tuple[str, str]:
    """
    Convert any Utatan note lyric (hiragana, katakana, romaji, slur, custom text)
    into a single katakana mora guaranteed accepted by VOICEVOX Core Score().
    Returns (katakana_mora, updated_last_hiragana).
    """
    clean = (raw_lyric or "").strip()
    if is_slur or clean in ("-", "ー", "−", "—", "~", "～", "br", "BR"):
        vowel_hira = trailing_vowel_hiragana(last_hiragana or "あ")
        return hiragana_to_katakana(vowel_hira), last_hiragana or "あ"
    if not clean:
        # Unfilled melody placeholder sings gentle "ラ" so entire track including empty slots is audible
        return "ラ", "ら"

    # Strip trailing prolongation marks if present in custom_lyric
    stripped = clean.rstrip("ー-")
    if not stripped:
        vowel_hira = trailing_vowel_hiragana(last_hiragana or "あ")
        return hiragana_to_katakana(vowel_hira), last_hiragana or "あ"

    # Resolve either ASCII Romaji or Kana into candidate katakana, then pass through unified whitelist
    if stripped.isascii():
        low = stripped.lower()
        kata = _ROMAJI_TO_KATAKANA.get(low, "")
        if not kata:
            kata = next(
                (_ROMAJI_TO_KATAKANA[ch] for ch in reversed(low) if ch in ("a", "i", "u", "e", "o", "n")),
                "ア",
            )
    else:
        # Normalize to hiragana and take strictly the first mora (VOICEVOX accepts 1 mora per note)
        hira_full = katakana_to_hiragana(stripped)
        morae = split_hiragana_to_morae(hira_full)
        first_hira = morae[0] if morae else hira_full[0]
        kata = hiragana_to_katakana(first_hira)

    # Rewrite single-char historical / standalone small kana
    if len(kata) == 1:
        kata = _KATAKANA_REWRITE.get(kata, kata)
        if _is_katakana_char(kata):
            return kata, katakana_to_hiragana(kata)
        return "ア", "あ"

    # Two-char yoon / modern combination (e.g., キョ, ヴァ, ティ)
    if len(kata) >= 2:
        c0 = _KATAKANA_REWRITE.get(kata[0], kata[0])
        c1 = kata[1]
        if _is_katakana_char(c0) and c1 in _VALID_SMALL_SECOND:
            pair = _PAIR_REWRITE.get(c0 + c1, c0 + c1)
            if pair in _SUPPORTED_TWO_CHAR_KATA:
                return pair, katakana_to_hiragana(pair)
            # Single-char rewrite result or graceful fallback to base mora
            if len(pair) == 1 and _is_katakana_char(pair):
                return pair, katakana_to_hiragana(pair)
        if _is_katakana_char(c0):
            return c0, katakana_to_hiragana(c0)

    return "ア", "あ"


@dataclass(frozen=True)
class EmbeddedSingerInfo:
    id: int
    character: str
    style: str
    name: str
    kind: str  # "sing" (dedicated singing model) or "frame_decode" (humming/singing)
    credit: str


class EmbeddedVoicevoxEngine:
    """Thread-safe in-process VOICEVOX Core singing synthesizer with bounded LRU WAV cache."""

    def __init__(self, runtime_root: Path = RUNTIME_ROOT) -> None:
        self._runtime_root = runtime_root.resolve()
        self._init_lock = threading.Lock()
        self._synth_lock = threading.Lock()
        self._cache_lock = threading.Lock()
        self._synthesizer: Any = None
        self._ort: Any = None
        self._ojt: Any = None
        self._vvm_files: list[Path] = []
        self._supported_devices: dict[str, bool] = {"cpu": True, "dml": False, "cuda": False}
        self._is_gpu_mode: bool = False
        self._applied_mode: str = ""
        self._applied_cpu_threads: int = 0
        self._singers: list[EmbeddedSingerInfo] = []
        self._valid_singer_ids: set[int] = set()
        self._sing_style_ids: set[int] = set()
        self._teacher_style_id: int = 6000
        self._default_singer_id: int = 6000
        self._loaded: bool = False
        self._warmup_started: bool = False
        self._load_error: Optional[str] = None
        self._load_error_key: Optional[str] = None
        self._wav_cache: OrderedDict[str, bytes] = OrderedDict()

    def _get_localized_load_error(self) -> Optional[str]:
        if self._load_error_key:
            return t(self._load_error_key)
        return self._load_error

    @staticmethod
    def _format_singer_name(singer: EmbeddedSingerInfo) -> str:
        if singer.kind == "sing":
            return t(
                "audio.voicevox.singer_sing_name",
                character=singer.character,
                style=singer.style,
            )
        return t(
            "audio.voicevox.singer_decode_name",
            character=singer.character,
            style=singer.style,
        )

    def _find_runtime_assets(self) -> tuple[Path, Path, list[Path]]:
        root = self._runtime_root
        if not root.is_dir():
            raise FileNotFoundError(t("audio.voicevox.runtime_dir_missing"))

        dll_candidates = sorted(
            (
                p.resolve()
                for p in (root / "onnxruntime").rglob("voicevox_onnxruntime*.dll")
                if p.is_file() and not p.is_symlink()
            ),
            key=lambda p: (0 if "dml" in str(p).lower() else 1, str(p)),
        )
        dll_path: Optional[Path] = None
        for cand in dll_candidates:
            try:
                cand.relative_to(root)
                dll_path = cand
                break
            except ValueError:
                continue
        if dll_path is None:
            raise FileNotFoundError(t("audio.voicevox.ort_dll_missing"))

        dic_dir: Optional[Path] = None
        for cand in sorted((root / "dict").glob("open_jtalk_dic_*")):
            resolved = cand.resolve()
            try:
                resolved.relative_to(root)
            except ValueError:
                continue
            if resolved.is_dir() and not cand.is_symlink():
                dic_dir = resolved
                break
        if dic_dir is None:
            raise FileNotFoundError(t("audio.voicevox.openjtalk_dic_missing"))

        vvm_files: list[Path] = []
        models_dir = root / "models"
        if models_dir.is_dir():
            # Prioritize singing model s0.vvm first, then any additional s*.vvm models
            for cand in sorted(models_dir.glob("*.vvm")):
                if cand.is_symlink() or not cand.is_file():
                    continue
                resolved = cand.resolve()
                try:
                    resolved.relative_to(root)
                except ValueError:
                    continue
                if cand.name.lower().startswith("s"):
                    vvm_files.append(resolved)
        if not vvm_files:
            raise FileNotFoundError(t("audio.voicevox.vvm_missing"))

        return dll_path, dic_dir, vvm_files

    def _build_synthesizer(
        self,
        ort: Any,
        ojt: Any,
        vvm_files: list[Path],
        mode: str,
        cpu_threads: int,
    ) -> tuple[Any, bool]:
        from voicevox_core.blocking import Synthesizer, VoiceModelFile

        vv_mode = {"auto": "AUTO", "gpu": "GPU", "cpu": "CPU"}.get(mode, "AUTO")
        threads = max(0, int(cpu_threads or 0))

        def _construct(target_mode: str) -> tuple[Any, bool]:
            s = Synthesizer(
                ort,
                ojt,
                acceleration_mode=target_mode,
                cpu_num_threads=threads,
            )
            for vvm in vvm_files:
                with VoiceModelFile.open(str(vvm)) as model:
                    s.load_voice_model(model)
            raw_gpu = getattr(s, "is_gpu_mode", False)
            return s, bool(raw_gpu() if callable(raw_gpu) else raw_gpu)

        if vv_mode != "CPU":
            try:
                # Serialize VOICEVOX DirectML initialization on the shared GPU worker thread
                return gpu_worker.submit(lambda: _construct(vv_mode))
            except Exception as exc:
                logger.warning("VOICEVOX %s init failed, falling back to CPU: %s", vv_mode, exc)
        return _construct("CPU")

    def ensure_loaded(self) -> bool:
        if self._loaded and self._synthesizer is not None:
            return True
        with self._init_lock:
            if self._loaded and self._synthesizer is not None:
                return True
            try:
                from voicevox_core.blocking import (
                    Onnxruntime,
                    OpenJtalk,
                )

                dll_path, dic_dir, vvm_files = self._find_runtime_assets()
                ort = Onnxruntime.get()
                if ort is None:
                    ort = gpu_worker.submit(lambda: Onnxruntime.load_once(filename=str(dll_path)))
                dev_info = ort.supported_devices()
                self._supported_devices = {
                    "cpu": bool(getattr(dev_info, "cpu", True)),
                    "dml": bool(getattr(dev_info, "dml", False)),
                    "cuda": bool(getattr(dev_info, "cuda", False)),
                }
                ojt = OpenJtalk(str(dic_dir))
                cfg = get_compute_config()
                # VOICEVOX uses 0 for automatic thread pool sizing
                vv_threads = int(cfg["cpu_threads"])
                synth, is_gpu = self._build_synthesizer(
                    ort,
                    ojt,
                    vvm_files,
                    cfg["mode"],
                    vv_threads,
                )

                sing_entries: list[EmbeddedSingerInfo] = []
                decode_entries: list[EmbeddedSingerInfo] = []
                for sp in synth.metas():
                    for st in sp.styles:
                        st_type = str(st.type)
                        if st_type == "sing":
                            sing_entries.append(
                                EmbeddedSingerInfo(
                                    id=int(st.id),
                                    character=str(sp.name),
                                    style=str(st.name),
                                    name=t(
                                        "audio.voicevox.singer_sing_name",
                                        character=str(sp.name),
                                        style=str(st.name),
                                    ),
                                    kind="sing",
                                    credit=f"VOICEVOX:{sp.name}",
                                )
                            )
                        elif st_type == "frame_decode":
                            decode_entries.append(
                                EmbeddedSingerInfo(
                                    id=int(st.id),
                                    character=str(sp.name),
                                    style=str(st.name),
                                    name=t(
                                        "audio.voicevox.singer_decode_name",
                                        character=str(sp.name),
                                        style=str(st.name),
                                    ),
                                    kind="frame_decode",
                                    credit=f"VOICEVOX:{sp.name}",
                                )
                            )

                combined = sing_entries + decode_entries
                if not combined:
                    raise RuntimeError(t("audio.voicevox.vvm_no_singing_styles"))

                self._ort = ort
                self._ojt = ojt
                self._vvm_files = vvm_files
                self._synthesizer = synth
                self._is_gpu_mode = is_gpu
                self._applied_mode = cfg["mode"]
                self._applied_cpu_threads = vv_threads
                self._singers = combined
                self._valid_singer_ids = {s.id for s in combined}
                self._sing_style_ids = {s.id for s in sing_entries}
                self._teacher_style_id = sing_entries[0].id if sing_entries else combined[0].id
                self._default_singer_id = combined[0].id
                self._load_error = None
                self._load_error_key = None
                self._loaded = True
                logger.info(
                    "Embedded VOICEVOX Core loaded (%d singing styles, teacher=%d, gpu=%s, mode=%s)",
                    len(combined),
                    self._teacher_style_id,
                    is_gpu,
                    cfg["mode"],
                )
                return True
            except Exception as exc:
                self._load_error_key = "audio.voicevox.init_failed"
                self._load_error = t(self._load_error_key)
                logger.warning("Embedded VOICEVOX Core unavailable: %s", exc)
                return False

    def reconfigure_compute(self) -> dict[str, Any]:
        """Rebuild the VOICEVOX synthesizer on the requested device/thread configuration."""
        with self._init_lock:
            cfg = get_compute_config()
            mode = cfg["mode"]
            vv_threads = int(cfg["cpu_threads"])
            if not self._loaded or self._ort is None or self._ojt is None:
                return self.get_compute_info()
            if mode == self._applied_mode and vv_threads == self._applied_cpu_threads:
                return self.get_compute_info()
            try:
                new_synth, is_gpu = self._build_synthesizer(
                    self._ort,
                    self._ojt,
                    self._vvm_files,
                    mode,
                    vv_threads,
                )
            except Exception as exc:
                logger.warning("Failed to reconfigure VOICEVOX synthesizer: %s", exc)
                return self.get_compute_info()

            with self._synth_lock:
                old_synth = self._synthesizer
                was_gpu = self._is_gpu_mode
                self._synthesizer = new_synth
                self._is_gpu_mode = is_gpu
                self._applied_mode = mode
                self._applied_cpu_threads = vv_threads
            if old_synth is not None and hasattr(old_synth, "close"):
                try:
                    if was_gpu:
                        gpu_worker.submit(old_synth.close)
                    else:
                        old_synth.close()
                except Exception:
                    pass
            logger.info(
                "Embedded VOICEVOX Core reconfigured (mode=%s, gpu=%s, threads=%d)",
                mode,
                is_gpu,
                vv_threads,
            )
            return self.get_compute_info()

    def get_compute_info(self) -> dict[str, Any]:
        cfg = get_compute_config()
        gpu_avail = bool(self._supported_devices.get("dml") or self._supported_devices.get("cuda"))
        return {
            "ready": self._loaded,
            "is_gpu_mode": self._is_gpu_mode,
            "gpu_available": gpu_avail,
            "supported_devices": dict(self._supported_devices),
            "acceleration_mode": self._applied_mode or cfg["mode"],
            "cpu_threads": self._applied_cpu_threads if self._loaded else int(cfg["cpu_threads"]),
            "error": self._get_localized_load_error(),
        }

    def warmup_async(self) -> None:
        """Warm up ONNX Runtime & s0.vvm in a background daemon thread without delaying startup."""
        with self._init_lock:
            if self._loaded or self._warmup_started:
                return
            self._warmup_started = True
        t_worker = threading.Thread(target=self.ensure_loaded, name="utatan-voicevox-warmup", daemon=True)
        t_worker.start()

    def get_status(self, block_if_unloaded: bool = True) -> dict[str, Any]:
        if block_if_unloaded and not self._loaded and self._load_error is None:
            self.ensure_loaded()
        return {
            "ready": self._loaded,
            "default_singer_id": self._default_singer_id,
            "lead_in_frames": LEAD_IN_FRAMES,
            "frame_rate": VOICEVOX_FRAME_RATE,
            "is_gpu_mode": self._is_gpu_mode,
            "supported_devices": dict(self._supported_devices),
            "error": self._get_localized_load_error(),
            "singers": [
                {
                    "id": s.id,
                    "character": s.character,
                    "style": s.style,
                    "name": self._format_singer_name(s),
                    "kind": s.kind,
                    "credit": s.credit,
                    "languages": ["ja"],
                }
                for s in self._singers
            ],
        }

    def _build_score_and_timeline(
        self,
        notes: list[NoteItem],
        tempos: list[TempoPoint],
        *,
        ticks_per_beat: int = 480,
    ) -> dict[str, Any]:
        from voicevox_core import Note, Score

        valid_notes = sorted(
            [n for n in notes if not n.is_skipped and n.length > 0],
            key=lambda x: (x.start_pos, x.key_number),
        )[:_MAX_NOTES]
        if not valid_notes:
            raise ValueError(t("audio.voicevox.no_active_notes"))

        tpb = max(1, min(9600, int(ticks_per_beat or 480)))

        # Build exact piecewise-linear Tempo Map with tick clamping to prevent float overflow
        _MAX_TICK = 10**9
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

        def _sec_to_tick(sec: float) -> float:
            s = float(sec)
            if s <= tempo_segments[0][2]:
                seg_tick, seg_bpm, seg_sec = tempo_segments[0]
                return max(0.0, min(float(_MAX_TICK), seg_tick + (s - seg_sec) * (seg_bpm * tpb / 60.0)))
            lo, hi = 0, len(tempo_segments) - 1
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if tempo_segments[mid][2] <= s:
                    lo = mid
                else:
                    hi = mid - 1
            seg_tick, seg_bpm, seg_sec = tempo_segments[lo]
            return max(0.0, min(float(_MAX_TICK), seg_tick + (s - seg_sec) * (seg_bpm * tpb / 60.0)))

        base_sec = _tick_to_sec(valid_notes[0].start_pos)
        max_frames = int(_MAX_RENDER_SECONDS * VOICEVOX_FRAME_RATE)

        score_notes: list[Any] = [Note(LEAD_IN_FRAMES, "")]
        cache_sig_items: list[tuple[int, int, int, str]] = []
        vv_id_to_note_id: dict[str, str] = {}
        note_ids_rendered: list[str] = []
        start_tick = max(0, int(valid_notes[0].start_pos))
        end_tick = start_tick
        cursor_frame = 0
        last_hira = "あ"
        first_key = max(12, min(108, int(valid_notes[0].key_number)))

        for idx_n, n in enumerate(valid_notes):
            n_start = max(0, min(_MAX_TICK, int(n.start_pos)))
            n_end = min(_MAX_TICK, n_start + max(1, int(n.length)))
            note_start_sec = _tick_to_sec(n_start) - base_sec
            note_end_sec = _tick_to_sec(n_end) - base_sec
            if not (math.isfinite(note_start_sec) and math.isfinite(note_end_sec)):
                continue
            start_frame = max(0, int(round(note_start_sec * VOICEVOX_FRAME_RATE)))
            end_frame = max(start_frame + 2, int(round(note_end_sec * VOICEVOX_FRAME_RATE)))
            if start_frame >= max_frames:
                break
            end_frame = min(end_frame, max_frames)

            if start_frame < cursor_frame:
                start_frame = cursor_frame
            if end_frame - start_frame < 2:
                continue

            gap_frames = start_frame - cursor_frame
            if gap_frames >= 2:
                score_notes.append(Note(gap_frames, ""))
            elif gap_frames == 1:
                start_frame = cursor_frame

            dur_frames = max(2, end_frame - start_frame)
            raw_lyr = n.custom_lyric or n.lyric or ""
            mora_kata, last_hira = normalize_singing_mora(raw_lyr, n.is_slur, last_hira)
            midi_key = max(12, min(108, int(n.key_number)))

            vv_note_id = f"u{idx_n}"
            vv_id_to_note_id[vv_note_id] = n.id
            score_notes.append(Note(dur_frames, mora_kata, key=midi_key, id=vv_note_id))
            cache_sig_items.append((start_frame, dur_frames, midi_key, mora_kata))
            note_ids_rendered.append(n.id)
            if n_end > end_tick:
                end_tick = n_end
            cursor_frame = start_frame + dur_frames

        if not cache_sig_items:
            raise ValueError(t("audio.voicevox.no_renderable_notes"))

        score_notes.append(Note(TAIL_OUT_FRAMES, ""))
        return {
            "score": Score(score_notes),
            "cache_sig_items": cache_sig_items,
            "vv_id_to_note_id": vv_id_to_note_id,
            "note_ids_rendered": note_ids_rendered,
            "base_sec": base_sec,
            "start_tick": start_tick,
            "end_tick": max(start_tick + 1, end_tick),
            "sec_to_tick": _sec_to_tick,
            "fallback_midi": float(first_key),
        }

    def _apply_expression_to_query(
        self,
        query: Any,
        params: Optional[TrackParams],
        timeline: dict[str, Any],
    ) -> dict[str, Any]:
        """Mutate VOICEVOX FrameAudioQuery in-place for phoneme timing, f0, and volume; return DSP curves."""
        import numpy as np

        f0_orig = np.asarray(list(query.f0), dtype=np.float64)
        vol_orig = np.asarray(list(query.volume), dtype=np.float64)
        n_frames = f0_orig.size

        idx = np.arange(n_frames, dtype=np.float64)
        rel_sec = (idx - float(LEAD_IN_FRAMES)) / float(VOICEVOX_FRAME_RATE)
        abs_sec = float(timeline["base_sec"]) + rel_sec
        sec_to_tick = timeline["sec_to_tick"]
        frame_ticks = np.array([sec_to_tick(float(s)) for s in abs_sec], dtype=np.float64)

        if not has_active_expression(params) or params is None:
            return {
                "active": False,
                "frame_ticks": frame_ticks,
                "f0_orig": f0_orig,
                "f0_final": f0_orig.copy(),
                "vol_orig": vol_orig,
                "dsp_curves": {},
            }

        # 1. Phoneme timing overrides (preserving total frame_length sum across each note's phonemes)
        if params.phoneme_overrides:
            vv_map: dict[str, str] = timeline["vv_id_to_note_id"]
            phs = query.phonemes
            i = 0
            while i < len(phs):
                vv_id = getattr(phs[i], "note_id", None)
                orig_nid = vv_map.get(str(vv_id)) if vv_id is not None else None
                if not orig_nid or orig_nid not in params.phoneme_overrides:
                    i += 1
                    continue
                j = i + 1
                while j < len(phs) and getattr(phs[j], "note_id", None) == vv_id:
                    j += 1
                ov = params.phoneme_overrides[orig_nid]
                if abs(ov.consonant_scale - 1.0) > 1e-4 or abs(ov.vowel_offset_ms) > 1e-3:
                    group = [phs[k] for k in range(i, j)]
                    cons = [p for p in group if str(p.phoneme) not in _VOICEVOX_VOWEL_PHONEMES and str(p.phoneme) != "pau"]
                    vowels = [p for p in group if str(p.phoneme) in _VOICEVOX_VOWEL_PHONEMES]
                    if cons and vowels:
                        orig_c = sum(int(p.frame_length) for p in cons)
                        orig_v = sum(int(p.frame_length) for p in vowels)
                        total_g = orig_c + orig_v
                        shift_f = int(round((float(ov.vowel_offset_ms) / 1000.0) * VOICEVOX_FRAME_RATE))
                        desired_c = max(len(cons), int(round(orig_c * float(ov.consonant_scale))) + shift_f)
                        new_c = max(len(cons), min(total_g - len(vowels), desired_c))
                        new_v = total_g - new_c
                        # Distribute new_c across consonants (>= 1 each)
                        rem_c = new_c
                        for ci, cp in enumerate(cons):
                            if ci == len(cons) - 1:
                                cp.frame_length = max(1, rem_c)
                            else:
                                share = max(1, min(rem_c - (len(cons) - ci - 1), int(round(new_c * int(cp.frame_length) / max(1, orig_c)))))
                                cp.frame_length = share
                                rem_c -= share
                        rem_v = new_v
                        for vi, vp in enumerate(vowels):
                            if vi == len(vowels) - 1:
                                vp.frame_length = max(1, rem_v)
                            else:
                                share = max(1, min(rem_v - (len(vowels) - vi - 1), int(round(new_v * int(vp.frame_length) / max(1, orig_v)))))
                                vp.frame_length = share
                                rem_v -= share
                i = j

        curves = params.curves or {}

        def _eval_ch(ch: str) -> Any:
            spec = CURVE_CHANNEL_SPECS[ch]
            return evaluate_freehand_curve(
                curves.get(ch, []), frame_ticks, spec["default"], spec["min"], spec["max"]
            )

        # 2. Pitch modification (strictly preserving unvoiced f0 <= 0 Hz frames!)
        voiced = f0_orig > 20.0
        f0_final = f0_orig.copy()
        if np.any(voiced):
            base_midi = np.full((n_frames,), float(timeline["fallback_midi"]), dtype=np.float64)
            base_midi[voiced] = 69.0 + 12.0 * np.log2(f0_orig[voiced] / 440.0)

            vib_depth = _eval_ch("vibrato_depth")
            vib_rate = _eval_ch("vibrato_rate")
            vib_cents = evaluate_vibrato_cents(vib_depth, vib_rate, rel_sec)

            if params.pitch_mode == "absolute":
                abs_pts = curves.get("pitch_abs", [])
                has_ctrl = bool(params.pitch_points)
                has_abs = bool(abs_pts)
                merged_midi = base_midi.copy()
                if has_ctrl:
                    ctrl_c = evaluate_control_points(params.pitch_points, frame_ticks, 6000.0, mode="absolute")
                    ctrl_m = compute_absolute_pitch_blend_mask(frame_ticks, params.pitch_points)
                    merged_midi = (1.0 - ctrl_m) * merged_midi + ctrl_m * (ctrl_c / 100.0)
                if has_abs:
                    abs_c = evaluate_freehand_curve(
                        abs_pts, frame_ticks, 6000.0, 2400.0, 10800.0, outside_mode="hold"
                    )
                    abs_m = compute_absolute_pitch_blend_mask(frame_ticks, abs_pts)
                    merged_midi = (1.0 - abs_m) * merged_midi + abs_m * (abs_c / 100.0)
                final_midi = np.clip(merged_midi + vib_cents / 100.0, 20.0, 115.0)
            else:
                pts_c = (
                    evaluate_control_points(params.pitch_points, frame_ticks, 0.0, mode="offset")
                    if params.pitch_points
                    else np.zeros((n_frames,), dtype=np.float64)
                )
                dev_c = _eval_ch("pitch_dev") if curves.get("pitch_dev") else np.zeros((n_frames,), dtype=np.float64)
                final_midi = np.clip(base_midi + (pts_c + dev_c + vib_cents) / 100.0, 20.0, 115.0)

            f0_final[voiced] = 440.0 * np.power(2.0, (final_midi[voiced] - 69.0) / 12.0)
            # Keep unvoiced frames strictly untouched (0.0 Hz)
            f0_final[~voiced] = f0_orig[~voiced]
            query.f0 = [float(x) for x in f0_final]

        # 3. Dynamics -> 50% native VOICEVOX frame volume + 50% post DSP gain for accurate dB tracking
        dyn_db = _eval_ch("dynamics")
        dsp_curves: dict[str, Any] = {}
        if np.any(np.abs(dyn_db) > 1e-4):
            vol_scale = np.power(10.0, (0.5 * dyn_db) / 20.0)
            new_vol = np.clip(vol_orig * vol_scale, 0.0, 4.0)
            query.volume = [float(x) for x in new_vol]
            dsp_curves["dynamics_db"] = (0.5 * dyn_db).astype(np.float32)

        dsp_curves["growl"] = _eval_ch("growl").astype(np.float32)
        dsp_curves["tension_dsp"] = _eval_ch("tension").astype(np.float32)
        dsp_curves["breathiness_dsp"] = _eval_ch("breathiness").astype(np.float32)
        dsp_curves["voicing_dsp"] = _eval_ch("voicing").astype(np.float32)
        dsp_curves["gender_dsp"] = _eval_ch("gender").astype(np.float32)

        return {
            "active": True,
            "frame_ticks": frame_ticks,
            "f0_orig": f0_orig,
            "f0_final": f0_final,
            "vol_orig": vol_orig,
            "dsp_curves": dsp_curves,
        }

    def predict_expression_curves(
        self,
        notes: list[NoteItem],
        tempos: list[TempoPoint],
        *,
        singer_id: Optional[int] = None,
        ticks_per_beat: int = 480,
        params: Optional[TrackParams] = None,
    ) -> dict[str, Any]:
        """Predict VOICEVOX base & final expression curves via create_sing_frame_audio_query (no frame_synthesis)."""
        if not self.ensure_loaded():
            raise RuntimeError(self._get_localized_load_error() or t("audio.voicevox.engine_unavailable"))

        import numpy as np

        chosen_singer = (
            int(singer_id)
            if singer_id is not None and int(singer_id) in self._valid_singer_ids
            else self._default_singer_id
        )
        query_teacher_id = (
            chosen_singer
            if chosen_singer in self._sing_style_ids
            else self._teacher_style_id
        )
        timeline = self._build_score_and_timeline(notes, tempos, ticks_per_beat=ticks_per_beat)
        with self._synth_lock:
            synth = self._synthesizer
            use_gpu_worker = self._is_gpu_mode
            try:
                if use_gpu_worker:
                    query = gpu_worker.submit(
                        lambda: synth.create_sing_frame_audio_query(
                            timeline["score"], query_teacher_id
                        )
                    )
                else:
                    query = synth.create_sing_frame_audio_query(
                        timeline["score"], query_teacher_id
                    )
            except Exception as exc:
                logger.exception("Embedded VOICEVOX curve query failed")
                raise RuntimeError(t("audio.voicevox.curve_predict_failed")) from exc

        applied = self._apply_expression_to_query(query, params, timeline)
        frame_ticks = applied["frame_ticks"]
        f0_orig = applied["f0_orig"]
        f0_final = applied["f0_final"]
        vol_orig = applied["vol_orig"]

        def _f0_to_continuous_midi(f0_arr: Any) -> Any:
            voiced = f0_arr > 20.0
            if not np.any(voiced):
                return np.full((f0_arr.size,), float(timeline["fallback_midi"]), dtype=np.float64)
            v_idx = np.nonzero(voiced)[0]
            v_midi = 69.0 + 12.0 * np.log2(f0_arr[v_idx] / 440.0)
            all_idx = np.arange(f0_arr.size, dtype=np.float64)
            return np.interp(all_idx, v_idx.astype(np.float64), v_midi)

        base_midi = _f0_to_continuous_midi(f0_orig)
        final_midi = _f0_to_continuous_midi(f0_final)

        start_tick = int(timeline["start_tick"])
        end_tick = int(timeline["end_tick"])
        span = max(1, end_tick - start_tick)
        step = max(
            _DEFAULT_PREVIEW_STEP_TICKS,
            int(math.ceil(span / float(_MAX_PREVIEW_CURVE_POINTS - 1))),
        )
        sample_ticks = np.arange(start_tick, end_tick + 1, step, dtype=np.int64)
        if sample_ticks.size == 0 or int(sample_ticks[-1]) < end_tick:
            if sample_ticks.size < _MAX_PREVIEW_CURVE_POINTS:
                sample_ticks = np.append(sample_ticks, np.int64(end_tick))
        if sample_ticks.size > _MAX_PREVIEW_CURVE_POINTS:
            sample_ticks = sample_ticks[:_MAX_PREVIEW_CURVE_POINTS]

        sample_ticks_f = sample_ticks.astype(np.float64)
        base_m_s = np.interp(sample_ticks_f, frame_ticks, base_midi)
        final_m_s = np.interp(sample_ticks_f, frame_ticks, final_midi)

        # Normalize VOICEVOX volume curve to relative dB in [-24, 12]
        vol_ref = max(0.05, float(np.percentile(vol_orig[vol_orig > 0.01], 85)) if np.any(vol_orig > 0.01) else 0.2)
        vol_db = np.clip(20.0 * np.log10(np.maximum(vol_orig, 1e-4) / vol_ref), -24.0, 12.0)
        dyn_s = np.interp(sample_ticks_f, frame_ticks, vol_db)

        return {
            "sample_step_ticks": int(step),
            "start_tick": start_tick,
            "end_tick": end_tick,
            "base_pitch_cents": [[int(t), round(float(m * 100.0), 2)] for t, m in zip(sample_ticks, base_m_s)],
            "final_pitch_cents": [[int(t), round(float(m * 100.0), 2)] for t, m in zip(sample_ticks, final_m_s)],
            "base_variance": {
                "dynamics": [[int(t), round(float(d), 4)] for t, d in zip(sample_ticks, dyn_s)],
            },
            "capabilities": {
                "native_channels": list(_VOICEVOX_CAPABILITIES["native_channels"]),
                "dsp_channels": list(_VOICEVOX_CAPABILITIES["dsp_channels"]),
                "speakers": [],
                "supports_retake": False,
                "supports_phoneme_timing": True,
            },
        }

    def render_notes_to_wav(
        self,
        notes: list[NoteItem],
        tempos: list[TempoPoint],
        singer_id: Optional[int] = None,
        ticks_per_beat: int = 480,
        params: Optional[TrackParams] = None,
    ) -> bytes:
        """Synthesize Utatan notes directly into a 24kHz PCM16 WAV via in-process VOICEVOX Core."""
        if not self.ensure_loaded():
            raise RuntimeError(self._get_localized_load_error() or t("audio.voicevox.engine_unavailable"))

        timeline = self._build_score_and_timeline(notes, tempos, ticks_per_beat=ticks_per_beat)
        chosen_singer = (
            int(singer_id)
            if singer_id is not None and int(singer_id) in self._valid_singer_ids
            else self._default_singer_id
        )
        query_teacher_id = (
            chosen_singer
            if chosen_singer in self._sing_style_ids
            else self._teacher_style_id
        )

        # Check bounded LRU cache first (cache key unchanged when params is None or neutral)
        expr_sig = compute_params_signature(
            params,
            timeline["start_tick"],
            timeline["end_tick"],
            relevant_note_ids=timeline["note_ids_rendered"],
        )
        cache_obj: dict[str, Any] = {
            "s": chosen_singer,
            "t": query_teacher_id,
            "n": timeline["cache_sig_items"],
        }
        if expr_sig:
            cache_obj["e"] = expr_sig
        cache_payload = json.dumps(cache_obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        cache_key = hashlib.sha256(cache_payload).hexdigest()

        with self._cache_lock:
            cached = self._wav_cache.get(cache_key)
            if cached is not None:
                self._wav_cache.move_to_end(cache_key)
                return cached

        with self._synth_lock:
            synth = self._synthesizer
            use_gpu_worker = self._is_gpu_mode
            try:
                if use_gpu_worker:
                    query = gpu_worker.submit(
                        lambda: synth.create_sing_frame_audio_query(
                            timeline["score"], query_teacher_id
                        )
                    )
                else:
                    query = synth.create_sing_frame_audio_query(
                        timeline["score"], query_teacher_id
                    )
                applied = self._apply_expression_to_query(query, params, timeline)
                if use_gpu_worker:
                    wav_bytes = bytes(
                        gpu_worker.submit(lambda: synth.frame_synthesis(query, chosen_singer))
                    )
                else:
                    wav_bytes = bytes(synth.frame_synthesis(query, chosen_singer))
            except Exception as exc:
                logger.exception("Embedded VOICEVOX singing synthesis failed")
                raise RuntimeError(t("audio.voicevox.synthesis_failed")) from exc

        # Apply post-synthesis physical glottal & expression DSP only when active
        dsp_curves = applied.get("dsp_curves") or {}
        if applied.get("active") and dsp_curves:
            import numpy as np

            with wave.open(io.BytesIO(wav_bytes), "rb") as wf_in:
                sr = wf_in.getframerate()
                n_ch = wf_in.getnchannels()
                samp_w = wf_in.getsampwidth()
                raw_pcm = wf_in.readframes(wf_in.getnframes())
            if samp_w == 2 and n_ch == 1 and raw_pcm:
                pcm_f32 = np.frombuffer(raw_pcm, dtype="<i2").astype(np.float32) / 32768.0
                hop_sz = max(1, int(round(float(sr) / VOICEVOX_FRAME_RATE)))
                processed = apply_vocal_expression_dsp(
                    pcm_f32,
                    sr,
                    hop_sz,
                    applied["f0_final"],
                    dynamics_db=dsp_curves.get("dynamics_db"),
                    growl=dsp_curves.get("growl"),
                    tension_dsp=dsp_curves.get("tension_dsp"),
                    breathiness_dsp=dsp_curves.get("breathiness_dsp"),
                    voicing_dsp=dsp_curves.get("voicing_dsp"),
                    gender_dsp=dsp_curves.get("gender_dsp"),
                )
                if processed is not pcm_f32:
                    out_pcm = np.clip(processed * 32767.0, -32768.0, 32767.0).astype("<i2")
                    out_buf = io.BytesIO()
                    with wave.open(out_buf, "wb") as wf_out:
                        wf_out.setnchannels(1)
                        wf_out.setsampwidth(2)
                        wf_out.setframerate(sr)
                        wf_out.writeframes(out_pcm.tobytes())
                    wav_bytes = out_buf.getvalue()

        if len(wav_bytes) <= _MAX_CACHED_WAV_BYTES:
            with self._cache_lock:
                self._wav_cache[cache_key] = wav_bytes
                self._wav_cache.move_to_end(cache_key)
                while len(self._wav_cache) > _MAX_CACHE_ENTRIES:
                    self._wav_cache.popitem(last=False)

        return wav_bytes


embedded_singer = EmbeddedVoicevoxEngine()
