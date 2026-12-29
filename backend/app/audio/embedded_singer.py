"""In-process embedded VOICEVOX Core AI Japanese singing synthesizer with LRU audio cache."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from app.core.models import NoteItem, TempoPoint
from app.core.runtime_paths import get_voicevox_runtime_dir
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
        self._singers: list[EmbeddedSingerInfo] = []
        self._valid_singer_ids: set[int] = set()
        self._teacher_style_id: int = 6000
        self._default_singer_id: int = 6000
        self._loaded: bool = False
        self._warmup_started: bool = False
        self._load_error: Optional[str] = None
        self._wav_cache: OrderedDict[str, bytes] = OrderedDict()

    def _find_runtime_assets(self) -> tuple[Path, Path, list[Path]]:
        root = self._runtime_root
        if not root.is_dir():
            raise FileNotFoundError("Embedded VOICEVOX runtime directory missing")

        dll_candidates = sorted(
            p.resolve()
            for p in (root / "onnxruntime").rglob("voicevox_onnxruntime*.dll")
            if p.is_file() and not p.is_symlink()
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
            raise FileNotFoundError("voicevox_onnxruntime.dll not found in embedded runtime")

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
            raise FileNotFoundError("OpenJTalk dictionary not found in embedded runtime")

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
            raise FileNotFoundError("No singing .vvm model (e.g. s0.vvm) found in embedded runtime")

        return dll_path, dic_dir, vvm_files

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
                    Synthesizer,
                    VoiceModelFile,
                )

                dll_path, dic_dir, vvm_files = self._find_runtime_assets()
                ort = Onnxruntime.load_once(filename=str(dll_path))
                ojt = OpenJtalk(str(dic_dir))
                synth = Synthesizer(ort, ojt)
                for vvm in vvm_files:
                    with VoiceModelFile.open(str(vvm)) as model:
                        synth.load_voice_model(model)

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
                                    name=f"{sp.name}（歌唱 · {st.name}）",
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
                                    name=f"{sp.name}（{st.name}）",
                                    kind="frame_decode",
                                    credit=f"VOICEVOX:{sp.name}",
                                )
                            )

                combined = sing_entries + decode_entries
                if not combined:
                    raise RuntimeError("Loaded .vvm models contain zero singing styles")

                self._synthesizer = synth
                self._singers = combined
                self._valid_singer_ids = {s.id for s in combined}
                self._teacher_style_id = sing_entries[0].id if sing_entries else combined[0].id
                self._default_singer_id = combined[0].id
                self._load_error = None
                self._loaded = True
                logger.info(
                    "Embedded VOICEVOX Core loaded (%d singing styles, teacher=%d)",
                    len(combined),
                    self._teacher_style_id,
                )
                return True
            except Exception as exc:
                self._load_error = "Embedded AI singing runtime failed to initialize"
                logger.warning("Embedded VOICEVOX Core unavailable: %s", exc)
                return False

    def warmup_async(self) -> None:
        """Warm up ONNX Runtime & s0.vvm in a background daemon thread without delaying startup."""
        with self._init_lock:
            if self._loaded or self._warmup_started:
                return
            self._warmup_started = True
        t = threading.Thread(target=self.ensure_loaded, name="utatan-voicevox-warmup", daemon=True)
        t.start()

    def get_status(self, block_if_unloaded: bool = True) -> dict[str, Any]:
        if block_if_unloaded and not self._loaded and self._load_error is None:
            self.ensure_loaded()
        return {
            "ready": self._loaded,
            "default_singer_id": self._default_singer_id,
            "lead_in_frames": LEAD_IN_FRAMES,
            "frame_rate": VOICEVOX_FRAME_RATE,
            "error": self._load_error,
            "singers": [
                {
                    "id": s.id,
                    "character": s.character,
                    "style": s.style,
                    "name": s.name,
                    "kind": s.kind,
                    "credit": s.credit,
                    "languages": ["ja"],
                }
                for s in self._singers
            ],
        }

    def render_notes_to_wav(
        self,
        notes: list[NoteItem],
        tempos: list[TempoPoint],
        singer_id: Optional[int] = None,
        ticks_per_beat: int = 480,
    ) -> bytes:
        """Synthesize Utatan notes directly into a 24kHz PCM16 WAV via in-process VOICEVOX Core."""
        if not self.ensure_loaded():
            raise RuntimeError(self._load_error or "Embedded AI singing engine is not available")

        from voicevox_core import Note, Score

        valid_notes = sorted(
            [n for n in notes if not n.is_skipped and n.length > 0],
            key=lambda x: (x.start_pos, x.key_number),
        )[:_MAX_NOTES]
        if not valid_notes:
            raise ValueError("No active notes to synthesize")

        chosen_singer = (
            int(singer_id)
            if singer_id is not None and int(singer_id) in self._valid_singer_ids
            else self._default_singer_id
        )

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

        # Precompute cumulative seconds at each tempo point: (tick, bpm, sec_at_tick)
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

        base_sec = _tick_to_sec(valid_notes[0].start_pos)
        max_frames = int(_MAX_RENDER_SECONDS * VOICEVOX_FRAME_RATE)

        # Build drift-free cumulative-frame singing score
        score_notes: list[Any] = [Note(LEAD_IN_FRAMES, "")]
        cache_sig_items: list[tuple[int, int, int, str]] = []
        cursor_frame = 0
        last_hira = "あ"

        for n in valid_notes:
            note_start_sec = _tick_to_sec(n.start_pos) - base_sec
            note_end_sec = _tick_to_sec(n.start_pos + min(_MAX_TICK, max(1, int(n.length)))) - base_sec
            if not (math.isfinite(note_start_sec) and math.isfinite(note_end_sec)):
                continue
            start_frame = max(0, int(round(note_start_sec * VOICEVOX_FRAME_RATE)))
            end_frame = max(start_frame + 2, int(round(note_end_sec * VOICEVOX_FRAME_RATE)))
            if start_frame >= max_frames:
                break
            end_frame = min(end_frame, max_frames)

            # Prevent overlap / backward frames cleanly
            if start_frame < cursor_frame:
                start_frame = cursor_frame
            if end_frame - start_frame < 2:
                continue

            gap_frames = start_frame - cursor_frame
            if gap_frames >= 2:
                score_notes.append(Note(gap_frames, ""))
            elif gap_frames == 1:
                # Absorb 1-frame micro-gap (~10ms) smoothly into the upcoming note
                start_frame = cursor_frame

            dur_frames = max(2, end_frame - start_frame)
            raw_lyr = n.custom_lyric or n.lyric or ""
            mora_kata, last_hira = normalize_singing_mora(raw_lyr, n.is_slur, last_hira)
            midi_key = max(12, min(108, int(n.key_number)))

            score_notes.append(Note(dur_frames, mora_kata, key=midi_key))
            cache_sig_items.append((start_frame, dur_frames, midi_key, mora_kata))
            cursor_frame = start_frame + dur_frames

        if not cache_sig_items:
            raise ValueError("No renderable notes inside active window")

        score_notes.append(Note(TAIL_OUT_FRAMES, ""))

        # Check bounded LRU cache first (instant replay/loop!)
        cache_payload = json.dumps(
            {"s": chosen_singer, "t": self._teacher_style_id, "n": cache_sig_items},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        cache_key = hashlib.sha256(cache_payload).hexdigest()

        with self._cache_lock:
            cached = self._wav_cache.get(cache_key)
            if cached is not None:
                self._wav_cache.move_to_end(cache_key)
                return cached

        score = Score(score_notes)
        with self._synth_lock:
            try:
                query = self._synthesizer.create_sing_frame_audio_query(score, self._teacher_style_id)
                wav_bytes = bytes(self._synthesizer.frame_synthesis(query, chosen_singer))
            except Exception as exc:
                logger.exception("Embedded VOICEVOX singing synthesis failed")
                raise RuntimeError("Embedded AI singing synthesis failed") from exc

        if len(wav_bytes) <= _MAX_CACHED_WAV_BYTES:
            with self._cache_lock:
                self._wav_cache[cache_key] = wav_bytes
                self._wav_cache.move_to_end(cache_key)
                while len(self._wav_cache) > _MAX_CACHE_ENTRIES:
                    self._wav_cache.popitem(last=False)

        return wav_bytes


embedded_singer = EmbeddedVoicevoxEngine()
