"""Pure-Python UTAU / OpenUtau voicebank (oto.ini + WAV) parser and pitch-shifted audition synthesizer."""

from __future__ import annotations

import io
import itertools
import math
import struct
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app.audio.diffsinger_catalog import (
    DEFAULT_PORTRAIT_OPACITY,
    resolve_voicebank_portrait,
)
from app.core.models import NoteItem, TempoPoint
from app.japanese.phonemes import (
    kana_to_romaji,
    katakana_to_hiragana,
    trailing_vowel_hiragana,
)

SAMPLE_RATE = 44100
DEFAULT_BASE_MIDI = 60.0  # C4 fallback reference pitch
_MAX_WAV_BYTES = 12 * 1024 * 1024
_MAX_TEXT_BYTES = 4 * 1024 * 1024
_MAX_CHAR_TXT_BYTES = 256 * 1024
_MAX_RENDER_SECONDS = 90.0


def _resolve_contained_file(path: Path, root_resolved: Path, max_bytes: int) -> Optional[Path]:
    """Ensure path resolves strictly inside root_resolved, is a regular file, and fits max_bytes."""
    try:
        resolved = path.resolve()
        resolved.relative_to(root_resolved)
        if not resolved.is_file():
            return None
        if resolved.stat().st_size > max_bytes:
            return None
        return resolved
    except (ValueError, OSError):
        return None


@dataclass
class OtoEntry:
    wav_path: Path
    alias: str
    offset_ms: float
    consonant_ms: float
    cutoff_ms: float
    preutterance_ms: float
    overlap_ms: float


@dataclass
class UtauVoicebank:
    root_dir: Path
    name: str
    entries_by_alias: dict[str, OtoEntry]
    entry_count: int
    portrait_path: Optional[Path] = None
    portrait_opacity: float = DEFAULT_PORTRAIT_OPACITY
    portrait_height: Optional[int] = None
    portrait_kind: Optional[str] = None
    portrait_mtime_ns: Optional[int] = None


def _decode_text_best_effort(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp932", "shift_jis", "latin1"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="ignore")


def _read_character_name(root_resolved: Path) -> str:
    char_txt = _resolve_contained_file(root_resolved / "character.txt", root_resolved, _MAX_CHAR_TXT_BYTES)
    if char_txt is not None:
        try:
            text = _decode_text_best_effort(char_txt.read_bytes())
        except OSError:
            return root_resolved.name
        for line in text.splitlines():
            if line.lower().startswith("name="):
                val = line.split("=", 1)[1].strip()
                if val:
                    return val
    return root_resolved.name


def load_utau_voicebank(root_dir: Path) -> UtauVoicebank:
    """Scan a UTAU / OpenUtau voicebank directory and index all oto.ini sample aliases."""
    entries: dict[str, OtoEntry] = {}
    root_resolved = root_dir.resolve()

    oto_files = list(itertools.islice(root_resolved.rglob("oto.ini"), 64))
    for oto_path in oto_files:
        oto_resolved = _resolve_contained_file(oto_path, root_resolved, _MAX_TEXT_BYTES)
        if oto_resolved is None:
            continue
        base_dir = oto_resolved.parent
        try:
            text = _decode_text_best_effort(oto_resolved.read_bytes())
        except OSError:
            continue
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            wav_name, rest = line.split("=", 1)
            parts = rest.split(",")
            if len(parts) < 6:
                continue
            wav_file = _resolve_contained_file(base_dir / wav_name.strip(), root_resolved, _MAX_WAV_BYTES)
            if wav_file is None:
                continue

            alias = parts[0].strip() or wav_file.stem
            try:
                offset = float(parts[1] or 0.0)
                consonant = float(parts[2] or 0.0)
                cutoff = float(parts[3] or 0.0)
                preutt = float(parts[4] or 0.0)
                overlap = float(parts[5] or 0.0)
            except ValueError:
                continue
            if not all(math.isfinite(v) for v in (offset, consonant, cutoff, preutt, overlap)):
                continue

            entry = OtoEntry(
                wav_path=wav_file,
                alias=alias,
                offset_ms=max(0.0, offset),
                consonant_ms=max(0.0, consonant),
                cutoff_ms=cutoff,
                preutterance_ms=max(0.0, preutt),
                overlap_ms=overlap,
            )
            if alias not in entries:
                entries[alias] = entry
            # Also register normalized hiragana alias for effortless CV matching
            hira_alias = katakana_to_hiragana(alias)
            if hira_alias and hira_alias not in entries:
                entries[hira_alias] = entry

    # Fallback: if no oto.ini exists, index top-level .wav files by filename stem
    if not entries:
        for wav_candidate in itertools.islice(root_resolved.glob("*.wav"), 500):
            wav_file = _resolve_contained_file(wav_candidate, root_resolved, _MAX_WAV_BYTES)
            if wav_file is None:
                continue
            alias = katakana_to_hiragana(wav_file.stem)
            entries[alias] = OtoEntry(
                wav_path=wav_file,
                alias=alias,
                offset_ms=0.0,
                consonant_ms=40.0,
                cutoff_ms=0.0,
                preutterance_ms=20.0,
                overlap_ms=10.0,
            )

    portrait_meta = resolve_voicebank_portrait(root_resolved)
    portrait_path = portrait_meta.get("path") if isinstance(portrait_meta.get("path"), Path) else None
    portrait_mtime_ns = portrait_meta.get("mtime_ns") if isinstance(portrait_meta.get("mtime_ns"), int) else None
    has_valid_portrait = portrait_path is not None and portrait_mtime_ns is not None

    return UtauVoicebank(
        root_dir=root_resolved,
        name=_read_character_name(root_resolved),
        entries_by_alias=entries,
        entry_count=len(entries),
        portrait_path=portrait_path if has_valid_portrait else None,
        portrait_opacity=float(portrait_meta.get("portrait_opacity", DEFAULT_PORTRAIT_OPACITY)),
        portrait_height=portrait_meta.get("portrait_height"),
        portrait_kind=portrait_meta.get("portrait_kind") if has_valid_portrait else None,
        portrait_mtime_ns=portrait_mtime_ns if has_valid_portrait else None,
    )


def _lookup_entry(vb: UtauVoicebank, lyric: str, prev_vowel_romaji: Optional[str]) -> Optional[OtoEntry]:
    hira = katakana_to_hiragana(lyric.strip())
    if not hira:
        return None
    romaji = kana_to_romaji(hira)
    candidates: list[str] = []
    if prev_vowel_romaji:
        candidates.append(f"{prev_vowel_romaji} {hira}")
        candidates.append(f"{prev_vowel_romaji} {romaji}")
    candidates.extend([f"- {hira}", hira, romaji, f"- {romaji}"])
    for cand in candidates:
        hit = vb.entries_by_alias.get(cand)
        if hit is not None:
            return hit
    # Fallback to sustaining vowel when exact consonant sample is absent
    v = trailing_vowel_hiragana(hira)
    for cand in (f"- {v}", v, kana_to_romaji(v)):
        hit = vb.entries_by_alias.get(cand)
        if hit is not None:
            return hit
    return None


def _read_wav_mono_float(wav_path: Path) -> tuple[list[float], int]:
    try:
        if wav_path.stat().st_size > _MAX_WAV_BYTES:
            return [], SAMPLE_RATE
        with wave.open(str(wav_path), "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            sr = wf.getframerate()
            if n_channels < 1 or sr < 1000 or sampwidth not in (1, 2, 3):
                return [], SAMPLE_RATE
            n_frames = min(wf.getnframes(), sr * 6)  # Cap single sample to 6s
            raw = wf.readframes(n_frames)
    except (wave.Error, OSError, EOFError, ValueError):
        return [], SAMPLE_RATE

    if not raw:
        return [], sr

    samples: list[float] = []
    if sampwidth == 2:
        total = len(raw) // 2
        ints = struct.unpack(f"<{total}h", raw[: total * 2])
        if n_channels == 1:
            samples = [x / 32768.0 for x in ints]
        else:
            samples = [
                sum(ints[i : i + n_channels]) / (n_channels * 32768.0)
                for i in range(0, len(ints) - n_channels + 1, n_channels)
            ]
    elif sampwidth == 1:
        ints = list(raw)
        if n_channels == 1:
            samples = [(x - 128) / 128.0 for x in ints]
        else:
            samples = [
                (sum(ints[i : i + n_channels]) / n_channels - 128.0) / 128.0
                for i in range(0, len(ints) - n_channels + 1, n_channels)
            ]
    elif sampwidth == 3:
        # 24-bit little-endian PCM
        step = 3 * n_channels
        for i in range(0, len(raw) - step + 1, step):
            acc = 0.0
            for c in range(n_channels):
                off = i + c * 3
                b = raw[off : off + 3]
                val = int.from_bytes(b, byteorder="little", signed=True)
                acc += val / 8388608.0
            samples.append(acc / n_channels)
    return samples, sr


def _estimate_midi_pitch(samples: list[float], sr: int) -> float:
    """Fast autocorrelation pitch estimate in singing range (85 Hz .. 900 Hz)."""
    n = len(samples)
    if n < 1024:
        return DEFAULT_BASE_MIDI
    mid = n // 2
    win = min(2048, n - mid)
    if win < 512:
        return DEFAULT_BASE_MIDI
    seg = samples[mid : mid + win]
    energy = sum(x * x for x in seg)
    if energy < 1e-6:
        return DEFAULT_BASE_MIDI

    min_lag = max(16, int(sr / 900))
    max_lag = min(win // 2, int(sr / 85))
    best_lag = 0
    best_corr = -1.0
    # Stride by 2 for snappy real-time preview speed
    for lag in range(min_lag, max_lag):
        corr = 0.0
        for i in range(0, win - lag, 2):
            corr += seg[i] * seg[i + lag]
        if corr > best_corr:
            best_corr = corr
            best_lag = lag

    if best_lag <= 0 or best_corr <= 0:
        return DEFAULT_BASE_MIDI
    freq = sr / best_lag
    return 69.0 + 12.0 * math.log2(freq / 440.0)


def _resample_pitch_and_stretch(
    seg: list[float],
    src_sr: int,
    ratio: float,
    target_samples: int,
) -> list[float]:
    """Resample segment at pitch ratio and ping-pong loop vowel tail smoothly to target_samples."""
    if not seg or target_samples <= 0:
        return [0.0] * max(0, target_samples)

    step = ratio * (src_sr / SAMPLE_RATE)
    step = max(0.25, min(4.0, step))
    src_len = len(seg)
    loop_start = min(src_len - 2, max(0, int(src_len * 0.42)))
    loop_end = max(loop_start + 1, int(src_len * 0.88))
    loop_span = max(1, loop_end - loop_start)

    out = [0.0] * target_samples
    pos = 0.0
    direction = 1.0

    for i in range(target_samples):
        idx = int(pos)
        frac = pos - idx
        if idx + 1 < src_len:
            val = seg[idx] * (1.0 - frac) + seg[idx + 1] * frac
        else:
            val = seg[-1]
        out[i] = val
        pos += step * direction
        if pos >= loop_end:
            pos = loop_end - (pos - loop_end)
            direction = -1.0
        elif direction < 0 and pos <= loop_start:
            pos = loop_start + (loop_start - pos)
            direction = 1.0
        if pos < 0:
            pos = 0.0
        elif pos >= src_len - 1:
            pos = float(max(0, src_len - 2))

    # Smooth Hann fade-in (10ms) and fade-out (22ms) to eliminate clicks
    fade_in = min(int(SAMPLE_RATE * 0.010), target_samples // 3)
    fade_out = min(int(SAMPLE_RATE * 0.022), target_samples // 2)
    for i in range(fade_in):
        out[i] *= 0.5 * (1.0 - math.cos(math.pi * i / max(1, fade_in)))
    for i in range(fade_out):
        out[target_samples - 1 - i] *= 0.5 * (1.0 - math.cos(math.pi * i / max(1, fade_out)))
    return out


def render_utau_audition_wav(
    vb: UtauVoicebank,
    notes: list[NoteItem],
    tempos: list[TempoPoint],
    ticks_per_beat: int = 480,
) -> bytes:
    """Render a sequence of notes through a loaded UTAU voicebank into a 16-bit PCM WAV."""
    valid_notes = sorted(
        [n for n in notes if not n.is_skipped and n.length > 0],
        key=lambda x: (x.start_pos, x.key_number),
    )
    if not valid_notes:
        return _encode_pcm16_wav([0.0] * int(SAMPLE_RATE * 0.1))

    tpb = max(1, min(9600, int(ticks_per_beat or 480)))
    _max_tick = 10**9
    clean_tempos: list[tuple[int, float]] = []
    for tp in sorted(tempos or [], key=lambda t: t.position):
        bpm_val = max(20.0, min(400.0, float(tp.bpm))) if math.isfinite(tp.bpm) else 120.0
        pos_val = max(0, min(_max_tick, int(tp.position)))
        if clean_tempos and clean_tempos[-1][0] == pos_val:
            clean_tempos[-1] = (pos_val, bpm_val)
        else:
            clean_tempos.append((pos_val, bpm_val))
    if not clean_tempos or clean_tempos[0][0] > 0:
        clean_tempos.insert(0, (0, clean_tempos[0][1] if clean_tempos else 120.0))

    tempo_segments: list[tuple[int, float, float]] = []
    acc_sec = 0.0
    for idx_t, (pos_t, bpm_t) in enumerate(clean_tempos):
        if idx_t > 0:
            prev_pos, prev_bpm = clean_tempos[idx_t - 1]
            acc_sec += (pos_t - prev_pos) * (60.0 / (prev_bpm * tpb))
        tempo_segments.append((pos_t, bpm_t, acc_sec))

    def _tick_to_sec(tick: int) -> float:
        clamped = max(0, min(_max_tick, int(tick)))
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
    end_tick = max(n.start_pos + min(_max_tick, max(1, int(n.length))) for n in valid_notes)
    total_sec = min(_MAX_RENDER_SECONDS, max(0.25, (_tick_to_sec(end_tick) - base_sec) + 0.2))
    total_samples = int(total_sec * SAMPLE_RATE)
    mix = [0.0] * total_samples

    sample_cache: dict[Path, tuple[list[float], int, float]] = {}
    prev_vowel_romaji: Optional[str] = None
    last_lyric = "あ"

    for n in valid_notes:
        raw_lyr = (n.custom_lyric or n.lyric or "").strip()
        if n.is_slur or raw_lyr in ("-", "ー", ""):
            lyr_for_lookup = trailing_vowel_hiragana(last_lyric)
        else:
            lyr_for_lookup = raw_lyr
            last_lyric = raw_lyr

        entry = _lookup_entry(vb, lyr_for_lookup, prev_vowel_romaji)
        if entry is None:
            continue

        cached = sample_cache.get(entry.wav_path)
        if cached is None:
            samples, sr = _read_wav_mono_float(entry.wav_path)
            if not samples:
                continue
            start_i = min(len(samples) - 1, int(entry.offset_ms * sr / 1000.0))
            if entry.cutoff_ms < 0:
                end_i = min(len(samples), start_i + int(abs(entry.cutoff_ms) * sr / 1000.0))
            elif entry.cutoff_ms > 0:
                end_i = max(start_i + 64, len(samples) - int(entry.cutoff_ms * sr / 1000.0))
            else:
                end_i = len(samples)
            sliced = samples[start_i:end_i]
            est_midi = _estimate_midi_pitch(sliced, sr)
            cached = (sliced, sr, est_midi)
            sample_cache[entry.wav_path] = cached

        sliced, sr, base_midi = cached
        clamped_key = max(0, min(127, int(n.key_number)))
        ratio = 2.0 ** ((clamped_key - base_midi) / 12.0)
        note_s_sec = _tick_to_sec(n.start_pos) - base_sec
        note_e_sec = _tick_to_sec(n.start_pos + min(_max_tick, max(1, int(n.length)))) - base_sec
        if not (math.isfinite(note_s_sec) and math.isfinite(note_e_sec)):
            continue
        start_sample = max(0, int(note_s_sec * SAMPLE_RATE))
        remaining = total_samples - start_sample
        if remaining <= 0:
            continue
        dur_samples = min(remaining, max(256, int(max(0.01, note_e_sec - note_s_sec) * SAMPLE_RATE)))

        rendered = _resample_pitch_and_stretch(sliced, sr, ratio, dur_samples)
        gain = max(0.15, min(1.0, (n.velocity or 80) / 127.0)) * 0.78
        end_idx = min(total_samples, start_sample + len(rendered))
        for i in range(start_sample, end_idx):
            mix[i] += rendered[i - start_sample] * gain

        prev_vowel_romaji = kana_to_romaji(trailing_vowel_hiragana(lyr_for_lookup))

    # Gentle soft-clip & normalize
    peak = max((abs(x) for x in mix), default=0.0)
    if peak > 0.92:
        scale = 0.9 / peak
        mix = [x * scale for x in mix]

    return _encode_pcm16_wav(mix)


def _encode_pcm16_wav(samples: list[float]) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        pcm = struct.pack(
            f"<{len(samples)}h",
            *(max(-32767, min(32767, int(s * 32767.0))) for s in samples),
        )
        wf.writeframes(pcm)
    return buf.getvalue()
