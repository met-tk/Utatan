"""Tests for UTAU oto.ini voicebank loading & pitch-shifted rendering and SSRF guard."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

from fastapi.testclient import TestClient

from app.audio.utau_voicebank import load_utau_voicebank, render_utau_audition_wav
from app.core.models import NoteItem, TempoPoint
from app.core.security import SESSION_TOKEN, authorize_voicebank_dir, clear_authorized_paths
from app.main import app

client = TestClient(app)
AUTH_HEADERS = {"X-Utatan-Token": SESSION_TOKEN}


def _write_sine_wav(path: Path, freq: float = 261.63, dur_sec: float = 0.45, sr: int = 44100) -> None:
    n = int(dur_sec * sr)
    frames = struct.pack(
        f"<{n}h",
        *(int(0.55 * 32767 * math.sin(2.0 * math.pi * freq * i / sr)) for i in range(n)),
    )
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(frames)


def _create_mini_utau_voicebank(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "character.txt").write_text("name=TestUtauJP\n", encoding="utf-8")
    _write_sine_wav(root / "a.wav", 261.63)
    _write_sine_wav(root / "ka.wav", 293.66)
    _write_sine_wav(root / "so.wav", 329.63)
    oto = (
        "a.wav=あ,10,40,-300,20,10\n"
        "ka.wav=か,10,45,-300,20,10\n"
        "so.wav=そ,10,45,-300,20,10\n"
    )
    (root / "oto.ini").write_bytes(oto.encode("cp932"))
    return root


def test_utau_voicebank_load_and_render_wav(tmp_path: Path):
    vb_dir = _create_mini_utau_voicebank(tmp_path / "mini_vb")
    vb = load_utau_voicebank(vb_dir)
    assert vb.name == "TestUtauJP"
    assert vb.entry_count >= 3

    notes = [
        NoteItem(id="n1", start_pos=0, length=480, key_number=64, lyric="あ"),
        NoteItem(id="n2", start_pos=480, length=480, key_number=67, lyric="か"),
        NoteItem(id="n3", start_pos=960, length=480, key_number=69, lyric="-", is_slur=True),
    ]
    wav_bytes = render_utau_audition_wav(vb, notes, [TempoPoint(position=0, bpm=120.0)])
    assert wav_bytes[:4] == b"RIFF"
    assert len(wav_bytes) > 44100


def test_audition_api_security(tmp_path: Path):
    clear_authorized_paths()
    vb_dir = _create_mini_utau_voicebank(tmp_path / "api_vb")

    # Unauthorized directory must be rejected (403)
    r_unauth = client.post(
        "/api/voicebank/utau/load",
        headers=AUTH_HEADERS,
        json={"dir_path": str(vb_dir)},
    )
    assert r_unauth.status_code == 403

    # Authorize and load
    authorize_voicebank_dir(str(vb_dir))
    r_load = client.post(
        "/api/voicebank/utau/load",
        headers=AUTH_HEADERS,
        json={"dir_path": str(vb_dir)},
    )
    assert r_load.status_code == 200
    vb_id = r_load.json()["voicebank_id"]
    assert r_load.json()["name"] == "TestUtauJP"

    # Render WAV via API
    r_render = client.post(
        "/api/voicebank/utau/render",
        headers=AUTH_HEADERS,
        json={
            "voicebank_id": vb_id,
            "notes": [
                {"id": "n1", "start_pos": 480, "length": 480, "key_number": 64, "lyric": "そ"},
                {"id": "n2", "start_pos": 960, "length": 480, "key_number": 67, "lyric": "あ"},
            ],
        },
    )
    assert r_render.status_code == 200
    assert r_render.content[:4] == b"RIFF"

    # SSRF guard on VOICEVOX URL must reject non-loopback hosts
    r_ssrf = client.post(
        "/api/voicebank/voicevox/singers",
        headers=AUTH_HEADERS,
        json={"base_url": "http://169.254.169.254:80"},
    )
    assert r_ssrf.status_code == 400
    clear_authorized_paths()


def test_utau_resilience_against_corrupt_wav_nan_oto_and_extreme_note_length(tmp_path: Path):
    vb_dir = _create_mini_utau_voicebank(tmp_path / "hardened_vb")
    # Inject corrupt WAV and NaN/Inf oto.ini entries
    (vb_dir / "broken.wav").write_bytes(b"NOT_A_VALID_RIFF_WAV_FILE")
    oto_extra = (
        "broken.wav=い,10,40,-300,20,10\n"
        "a.wav=う,nan,inf,-300,20,10\n"
        "..\\outside.wav=え,10,40,-300,20,10\n"
    )
    with (vb_dir / "oto.ini").open("ab") as fh:
        fh.write(oto_extra.encode("utf-8"))

    vb = load_utau_voicebank(vb_dir)
    assert "う" not in vb.entries_by_alias
    assert "え" not in vb.entries_by_alias

    # Extreme note duration + very low BPM must stay strictly clamped inside max render window
    extreme_notes = [
        NoteItem(id="b1", start_pos=0, length=480, key_number=60, lyric="い"),
        NoteItem(id="x1", start_pos=480, length=50_000_000, key_number=64, lyric="あ"),
    ]
    wav_bytes = render_utau_audition_wav(vb, extreme_notes, [TempoPoint(position=0, bpm=0.1)])
    assert wav_bytes[:4] == b"RIFF"
    # Max 90s * 44100 * 2 bytes + header (~7.94 MB)
    assert len(wav_bytes) <= 90 * 44100 * 2 + 1024


def test_embedded_builtin_ai_singer_status_and_render_with_cache():
    r_status = client.get("/api/voicebank/builtin/status", headers=AUTH_HEADERS)
    assert r_status.status_code == 200
    status = r_status.json()
    assert status["ready"] is True
    assert len(status["singers"]) >= 30
    singer_id = status["default_singer_id"]

    # Include edge cases: yoon, slur, sokuon, historical kana (を), romaji, rare combo (きぃ)
    payload = {
        "singer_id": singer_id,
        "tempos": [{"position": 0, "bpm": 128.0}],
        "ticks_per_beat": 480,
        "notes": [
            {"id": "a1", "start_pos": 0, "length": 240, "key_number": 64, "lyric": "きょ"},
            {"id": "a2", "start_pos": 240, "length": 240, "key_number": 64, "lyric": "う"},
            {"id": "a3", "start_pos": 480, "length": 240, "key_number": 67, "lyric": "を"},
            {"id": "a4", "start_pos": 720, "length": 240, "key_number": 69, "lyric": "-", "is_slur": True},
            {"id": "a5", "start_pos": 960, "length": 240, "key_number": 67, "lyric": "ka"},
            {"id": "a6", "start_pos": 1200, "length": 240, "key_number": 64, "lyric": "きぃ"},
            {"id": "a7", "start_pos": 1440, "length": 240, "key_number": 62, "lyric": "っ"},
        ],
    }

    r1 = client.post("/api/voicebank/builtin/render", headers=AUTH_HEADERS, json=payload)
    assert r1.status_code == 200
    assert r1.headers["content-type"].startswith("audio/wav")
    assert r1.content[:4] == b"RIFF"
    assert len(r1.content) > 40_000

    # Verify non-silent PCM audio samples
    pcm_samples = struct.unpack(f"<{(len(r1.content) - 44) // 2}h", r1.content[44 : 44 + ((len(r1.content) - 44) // 2) * 2])
    peak = max(abs(x) for x in pcm_samples)
    assert peak > 500

    # Second identical render must hit in-process LRU cache and match byte-for-byte
    r2 = client.post("/api/voicebank/builtin/render", headers=AUTH_HEADERS, json=payload)
    assert r2.status_code == 200
    assert r2.content == r1.content

    # Exhaustive check: every Romaji token (including wi, kwa, fyu, vyu) must normalize cleanly
    from app.audio.embedded_singer import normalize_singing_mora
    from app.japanese.phonemes import KANA_TO_ROMAJI

    romaji_notes = [
        {"id": f"r{i}", "start_pos": i * 120, "length": 100, "key_number": 64, "lyric": rom}
        for i, rom in enumerate(sorted(set(KANA_TO_ROMAJI.values())))
        if rom not in ("-", "cl", "br")
    ]
    assert normalize_singing_mora("wi", False, "あ")[0] == "ウィ"
    r_rom = client.post(
        "/api/voicebank/builtin/render",
        headers=AUTH_HEADERS,
        json={"singer_id": singer_id, "tempos": [{"position": 0, "bpm": 180.0}], "ticks_per_beat": 480, "notes": romaji_notes[:40]},
    )
    assert r_rom.status_code == 200
    assert r_rom.content[:4] == b"RIFF"
    # Verify remaining romaji tokens also normalize to VOICEVOX-accepted morae
    r_rom2 = client.post(
        "/api/voicebank/builtin/render",
        headers=AUTH_HEADERS,
        json={"singer_id": singer_id, "tempos": [{"position": 0, "bpm": 180.0}], "ticks_per_beat": 480, "notes": romaji_notes[40:]},
    )
    assert r_rom2.status_code == 200
    assert r_rom2.content[:4] == b"RIFF"

    # Multi-tempo curve synthesis: tempo speedup from 60 BPM -> 240 BPM must produce noticeably shorter WAV than flat 60 BPM
    multi_notes = [
        {"id": "t1", "start_pos": 0, "length": 480, "key_number": 64, "lyric": "あ"},
        {"id": "t2", "start_pos": 480, "length": 480, "key_number": 67, "lyric": "い"},
        {"id": "t3", "start_pos": 960, "length": 480, "key_number": 69, "lyric": "う"},
    ]
    r_slow = client.post(
        "/api/voicebank/builtin/render",
        headers=AUTH_HEADERS,
        json={"singer_id": singer_id, "tempos": [{"position": 0, "bpm": 60.0}], "ticks_per_beat": 480, "notes": multi_notes},
    )
    r_accel = client.post(
        "/api/voicebank/builtin/render",
        headers=AUTH_HEADERS,
        json={
            "singer_id": singer_id,
            "tempos": [{"position": 0, "bpm": 60.0}, {"position": 480, "bpm": 240.0}],
            "ticks_per_beat": 480,
            "notes": multi_notes,
        },
    )
    assert r_slow.status_code == 200 and r_accel.status_code == 200
    assert len(r_accel.content) < len(r_slow.content) * 0.72
