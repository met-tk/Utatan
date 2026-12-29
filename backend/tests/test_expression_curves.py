"""Comprehensive tests for expression curve math, physical vocal DSP, DiffSinger & VOICEVOX extensions."""

from __future__ import annotations

import io
import math
import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from app.audio.diffsinger_engine import DiffSingerEngine
from app.audio.embedded_singer import embedded_singer
from app.audio.expression_curves import (
    CURVE_CHANNEL_SPECS,
    apply_vocal_expression_dsp,
    compute_params_signature,
    evaluate_control_points,
    evaluate_freehand_curve,
    evaluate_vibrato_cents,
    has_active_expression,
)
from app.core.models import (
    AiRetakeRegion,
    CurvePoint,
    NoteItem,
    PhonemeTimingOverride,
    PitchControlPoint,
    TempoPoint,
    TrackItem,
    TrackParams,
)
from tests.test_diffsinger_engine import (
    _create_synthetic_diffsinger_bank,
    _install_synthetic_vocoder,
)


def _decode_wav_f32(wav_bytes: bytes) -> tuple[np.ndarray, int]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    return pcm, sr


def _wrap_session_spy(sess: Any, records: list[dict[str, Any]]) -> Any:
    class _SpySession:
        def get_inputs(self) -> Any:
            return sess.get_inputs()

        def get_outputs(self) -> Any:
            return sess.get_outputs()

        def run(self, output_names: Any, input_feed: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
            records.append({k: np.array(v, copy=True) for k, v in input_feed.items()})
            return sess.run(output_names, input_feed, *args, **kwargs)

    return _SpySession()


def _make_harmonic_voice_signal(
    sr: int = 44100,
    dur_sec: float = 1.4,
    f0_hz: float = 220.0,
    lead_sil_sec: float = 0.2,
    tail_sil_sec: float = 0.2,
) -> tuple[np.ndarray, np.ndarray]:
    n = int(round(sr * dur_sec))
    t = np.arange(n, dtype=np.float64) / float(sr)
    sig = np.zeros((n,), dtype=np.float64)
    for k, amp in ((1, 0.36), (2, 0.24), (3, 0.16), (4, 0.10), (5, 0.06), (6, 0.04)):
        sig += amp * np.sin(2.0 * np.pi * (k * f0_hz) * t)

    lead_n = int(round(sr * lead_sil_sec))
    tail_n = int(round(sr * tail_sil_sec))
    env = np.ones((n,), dtype=np.float64)
    env[:lead_n] = 0.0
    env[n - tail_n :] = 0.0
    fade = int(round(sr * 0.02))
    env[lead_n : lead_n + fade] = np.linspace(0.0, 1.0, fade)
    env[n - tail_n - fade : n - tail_n] = np.linspace(1.0, 0.0, fade)
    sig *= env

    hop = 512
    n_frames = max(1, int(math.ceil(n / hop)))
    f0_frames = np.full((n_frames,), f0_hz, dtype=np.float32)
    f0_frames[: max(1, lead_n // hop)] = 0.0
    f0_frames[max(0, (n - tail_n) // hop) :] = 0.0
    return sig.astype(np.float32), f0_frames


# ---------------------------------------------------------------------------
# 1. Data model validation, DoS ceilings, NaN/Inf rejection, compatibility
# ---------------------------------------------------------------------------

def test_models_validation_ceilings_nan_inf_and_backward_compat():
    # Backwards compatibility: TrackItem without params loads cleanly as None
    legacy_track = TrackItem(id="t1", index=0, name="Vocal")
    assert legacy_track.params is None

    # All 13 channel specs present with valid ranges
    expected_channels = {
        "pitch_dev", "pitch_abs", "vibrato_depth", "vibrato_rate",
        "expr", "dynamics", "tension", "breathiness", "voicing",
        "gender", "velocity", "growl", "timbre_morph",
    }
    assert set(CURVE_CHANNEL_SPECS.keys()) == expected_channels

    # Reject NaN and Inf across all float fields
    for bad_float in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValidationError):
            PitchControlPoint(id="p1", tick=0, value=bad_float)
        with pytest.raises(ValidationError):
            CurvePoint(tick=0, value=bad_float)
        with pytest.raises(ValidationError):
            PhonemeTimingOverride(note_id="n1", consonant_scale=bad_float)
        with pytest.raises(ValidationError):
            PhonemeTimingOverride(note_id="n1", vowel_offset_ms=bad_float)

    # Reject out-of-range values
    with pytest.raises(ValidationError):
        PitchControlPoint(id="p1", tick=-1, value=0.0)
    with pytest.raises(ValidationError):
        PitchControlPoint(id="p1", tick=0, value=-1300.0)
    with pytest.raises(ValidationError):
        PhonemeTimingOverride(note_id="n1", consonant_scale=0.2)
    with pytest.raises(ValidationError):
        PhonemeTimingOverride(note_id="n1", consonant_scale=2.6)
    with pytest.raises(ValidationError):
        PhonemeTimingOverride(note_id="n1", vowel_offset_ms=150.0)

    # DoS ceilings: control points > 4000, curve points > 8000, retake > 64, overrides > 2000
    with pytest.raises(ValidationError):
        TrackParams(
            pitch_points=[PitchControlPoint(id=f"p{i}", tick=i, value=0.0) for i in range(4001)]
        )
    with pytest.raises(ValidationError):
        TrackParams(
            curves={"pitch_dev": [CurvePoint(tick=i, value=0.0) for i in range(8001)]}
        )
    with pytest.raises(ValidationError):
        TrackParams(
            retake_regions=[
                AiRetakeRegion(id=f"r{i}", start_tick=0, end_tick=480, seed=i + 1)
                for i in range(65)
            ]
        )
    with pytest.raises(ValidationError):
        TrackParams(
            phoneme_overrides={
                f"n{i}": PhonemeTimingOverride(note_id=f"n{i}", consonant_scale=1.1)
                for i in range(2001)
            }
        )

    # Valid TrackParams round-trips cleanly through JSON serialization
    tp = TrackParams(
        pitch_mode="offset",
        pitch_points=[PitchControlPoint(id="p1", tick=240, value=450.0, interp="pchip")],
        curves={"growl": [CurvePoint(tick=0, value=0.5), CurvePoint(tick=480, value=0.8)]},
        morph_target_speaker="power",
        phoneme_overrides={"n1": PhonemeTimingOverride(note_id="n1", consonant_scale=1.6, vowel_offset_ms=25.0)},
        retake_regions=[AiRetakeRegion(id="r1", start_tick=0, end_tick=480, target="both", seed=7, take_index=1)],
        active_seed=3,
    )
    t_with_params = TrackItem(id="t2", index=1, params=tp)
    restored = TrackItem.model_validate_json(t_with_params.model_dump_json())
    assert restored.params == tp


# ---------------------------------------------------------------------------
# 2. PCHIP monotonicity (zero overshoot), linear/ease modes, freehand & vibrato
# ---------------------------------------------------------------------------

def test_pchip_monotonicity_no_overshoot_and_interpolation_modes():
    # Classic step function where cubic splines wildly overshoot but PCHIP must stay strictly bounded
    step_pts = [
        PitchControlPoint(id="a", tick=0, value=0.0, interp="pchip"),
        PitchControlPoint(id="b", tick=240, value=0.0, interp="pchip"),
        PitchControlPoint(id="c", tick=480, value=600.0, interp="pchip"),
        PitchControlPoint(id="d", tick=720, value=600.0, interp="pchip"),
        PitchControlPoint(id="e", tick=960, value=-400.0, interp="pchip"),
        PitchControlPoint(id="f", tick=1200, value=-400.0, interp="pchip"),
    ]
    sample_ticks = np.linspace(0.0, 1200.0, 1201)
    y = evaluate_control_points(step_pts, sample_ticks, default_value=0.0, mode="offset")

    # Zero overshoot on every flat plateau and monotonic ramp
    assert np.all(y[:241] == pytest.approx(0.0, abs=1e-9))
    assert np.all((y[240:481] >= -1e-9) & (y[240:481] <= 600.0 + 1e-9))
    assert np.all(np.diff(y[240:481]) >= -1e-9)  # Strictly non-decreasing on upward step
    assert np.all(y[480:721] == pytest.approx(600.0, abs=1e-9))
    assert np.all((y[720:961] >= -400.0 - 1e-9) & (y[720:961] <= 600.0 + 1e-9))
    assert np.all(np.diff(y[720:961]) <= 1e-9)  # Strictly non-increasing on downward step
    assert np.all(y[960:] == pytest.approx(-400.0, abs=1e-9))

    # Linear and Ease modes
    lin_pts = [
        PitchControlPoint(id="l1", tick=0, value=0.0, interp="linear"),
        PitchControlPoint(id="l2", tick=100, value=200.0, interp="linear"),
    ]
    y_lin = evaluate_control_points(lin_pts, [0, 25, 50, 75, 100])
    assert y_lin == pytest.approx([0.0, 50.0, 100.0, 150.0, 200.0], abs=1e-6)

    ease_pts = [
        PitchControlPoint(id="e1", tick=0, value=0.0, interp="ease"),
        PitchControlPoint(id="e2", tick=100, value=200.0, interp="ease"),
    ]
    y_ease = evaluate_control_points(ease_pts, [0, 25, 50, 75, 100])
    assert y_ease[2] == pytest.approx(100.0, abs=1e-6)
    assert y_ease[1] < 50.0 and y_ease[3] > 150.0  # S-curve inflection

    # Outside endpoints: offset mode fades smoothly back to default, absolute mode holds boundary
    edge_ticks = np.array([-300.0, -60.0, 0.0, 100.0, 160.0, 400.0])
    y_off = evaluate_control_points(lin_pts, edge_ticks, default_value=0.0, mode="offset", edge_fade_ticks=120.0)
    assert y_off[0] == pytest.approx(0.0, abs=1e-9)
    assert y_off[-1] == pytest.approx(0.0, abs=1e-9)
    assert 0.0 < y_off[4] < 200.0  # smooth cosine fade

    y_abs = evaluate_control_points(
        [
            PitchControlPoint(id="a1", tick=100, value=6000.0),
            PitchControlPoint(id="a2", tick=300, value=6700.0),
        ],
        [0.0, 100.0, 200.0, 300.0, 500.0],
        default_value=6000.0,
        mode="absolute",
    )
    assert y_abs[0] == pytest.approx(6000.0)
    assert y_abs[-1] == pytest.approx(6700.0)


def test_freehand_curve_sorting_dedup_clamping_and_vibrato_phase_continuity():
    # Unsorted + duplicate ticks + out-of-range values
    pts = [
        CurvePoint(tick=480, value=2.5),
        CurvePoint(tick=0, value=-2.0),
        CurvePoint(tick=240, value=0.2),
        CurvePoint(tick=240, value=0.8),  # last wins on duplicate tick
    ]
    vals = evaluate_freehand_curve(pts, [0, 120, 240, 360, 480], default_value=0.0, lo=-1.0, hi=1.0)
    assert vals[0] == pytest.approx(-1.0)
    assert vals[2] == pytest.approx(0.8)
    assert vals[4] == pytest.approx(1.0)
    assert vals[1] == pytest.approx(-0.1)

    # Empty returns default
    empty_vals = evaluate_freehand_curve([], [0, 100, 200], default_value=5.5, lo=2.0, hi=12.0)
    assert np.all(empty_vals == pytest.approx(5.5))

    # Vibrato instantaneous phase integration: sweep depth 0 -> 90c and rate 4.5 -> 9.0 Hz over 2s
    dt = 0.005  # 200 Hz frame grid
    times = np.arange(0.0, 2.0, dt)
    depth = np.linspace(0.0, 90.0, times.size)
    rate = np.linspace(4.5, 9.0, times.size)
    vib = evaluate_vibrato_cents(depth, rate, times)

    assert vib.shape == times.shape
    assert np.all(np.isfinite(vib))
    assert float(np.max(np.abs(vib[:10]))) < 3.0  # gentle fade-in
    assert float(np.max(np.abs(vib[-80:]))) > 75.0  # strong full vibrato at tail

    # Phase continuity check: max step |d(vib)| must stay within analytical bound |d(depth)| + depth * 2*pi*rate*dt
    diffs = np.abs(np.diff(vib))
    max_allowed = np.abs(np.diff(depth)) + np.maximum(depth[:-1], depth[1:]) * 2.0 * np.pi * rate[1:] * dt + 1e-6
    assert np.all(diffs <= max_allowed)

    # Zero depth -> exact zero output
    zero_vib = evaluate_vibrato_cents(np.zeros_like(times), rate, times)
    assert np.all(zero_vib == 0.0)


def test_has_active_expression_and_windowed_params_signature():
    assert has_active_expression(None) is False
    assert has_active_expression(TrackParams()) is False

    # All neutral explicit curves must still count as inactive & yield empty signature
    neutral = TrackParams(
        curves={
            "pitch_dev": [CurvePoint(tick=0, value=0.0), CurvePoint(tick=960, value=0.0)],
            "growl": [CurvePoint(tick=0, value=0.0), CurvePoint(tick=960, value=0.0)],
            "expr": [CurvePoint(tick=0, value=1.0), CurvePoint(tick=960, value=1.0)],
            "voicing": [CurvePoint(tick=0, value=1.0), CurvePoint(tick=960, value=1.0)],
            "dynamics": [CurvePoint(tick=0, value=0.0)],
            "vibrato_rate": [CurvePoint(tick=0, value=8.0)],  # depth=0 so inactive
        }
    )
    assert has_active_expression(neutral) is False
    assert compute_params_signature(neutral, 0, 1920) == ""

    # Phrase-local edit only affects overlapping window signature
    edited = TrackParams(
        curves={
            "growl": [
                CurvePoint(tick=0, value=0.0),
                CurvePoint(tick=2400, value=0.0),
                CurvePoint(tick=2880, value=0.8),
                CurvePoint(tick=3360, value=0.0),
            ]
        }
    )
    assert has_active_expression(edited) is True
    sig_phrase1 = compute_params_signature(edited, 0, 960)
    sig_phrase3 = compute_params_signature(edited, 2400, 3840)
    assert sig_phrase1 == ""
    assert len(sig_phrase3) == 24


# ---------------------------------------------------------------------------
# 3. Physical glottal & vocal-tract DSP: bit-exact passthrough, growl, whisper, clip safety
# ---------------------------------------------------------------------------

def test_vocal_dsp_zero_coloration_passthrough_and_physical_effects():
    sr = 44100
    hop = 512
    wav, f0_frames = _make_harmonic_voice_signal(sr=sr, dur_sec=1.4, f0_hz=220.0)
    n_f = f0_frames.size

    # 1. Zero-coloration rule: neutral arrays return exact original waveform object (0.0 max diff)
    out_neutral = apply_vocal_expression_dsp(
        wav,
        sr,
        hop,
        f0_frames,
        dynamics_db=np.zeros(n_f, dtype=np.float32),
        growl=np.zeros(n_f, dtype=np.float32),
        tension_dsp=np.zeros(n_f, dtype=np.float32),
        breathiness_dsp=np.zeros(n_f, dtype=np.float32),
        voicing_dsp=np.ones(n_f, dtype=np.float32),
        gender_dsp=np.zeros(n_f, dtype=np.float32),
    )
    assert out_neutral is wav
    assert float(np.max(np.abs(out_neutral - wav))) == 0.0

    # Helper to compute narrowband FFT power around a frequency on the voiced core [0.35s, 1.05s]
    s0, s1 = int(0.35 * sr), int(1.05 * sr)

    def _band_power(sig: np.ndarray, f_lo: float, f_hi: float) -> float:
        seg = sig[s0:s1].astype(np.float64) * np.hanning(s1 - s0)
        spec = np.abs(np.fft.rfft(seg)) ** 2
        freqs = np.fft.rfftfreq(seg.size, d=1.0 / sr)
        m = (freqs >= f_lo) & (freqs <= f_hi)
        return float(np.sum(spec[m]))

    def _spectral_centroid(sig: np.ndarray) -> float:
        seg = sig[s0:s1].astype(np.float64) * np.hanning(s1 - s0)
        mag = np.abs(np.fft.rfft(seg))
        freqs = np.fft.rfftfreq(seg.size, d=1.0 / sr)
        return float(np.sum(freqs * mag) / max(1e-9, np.sum(mag)))

    # 2. Growl: 0.45 (raspy) vs 0.85 (rock roar) introduces F0/2 subharmonic (110 Hz) & upper harmonics
    out_g45 = apply_vocal_expression_dsp(wav, sr, hop, f0_frames, growl=np.full(n_f, 0.45, dtype=np.float32))
    out_g85 = apply_vocal_expression_dsp(wav, sr, hop, f0_frames, growl=np.full(n_f, 0.85, dtype=np.float32))

    for out_arr in (out_g45, out_g85):
        assert np.all(np.isfinite(out_arr))
        assert float(np.max(np.abs(out_arr))) < 1.0
        # Silence lead-in must stay silent (zero noise leak)
        assert float(np.sqrt(np.mean(out_arr[: int(0.15 * sr)] ** 2))) < 1e-4

    sub_base = _band_power(wav, 95.0, 125.0)
    sub_g45 = _band_power(out_g45, 95.0, 125.0)
    sub_g85 = _band_power(out_g85, 95.0, 125.0)
    assert sub_g45 > sub_base * 5.0
    assert sub_g85 > sub_g45 * 1.2

    hf_base = _band_power(wav, 2200.0, 5000.0)
    hf_g85 = _band_power(out_g85, 2200.0, 5000.0)
    assert hf_g85 > hf_base * 10.0

    # 3. Tension DSP: +0.85 brighter spectral centroid than -0.85
    out_t_neg = apply_vocal_expression_dsp(wav, sr, hop, f0_frames, tension_dsp=np.full(n_f, -0.85, dtype=np.float32))
    out_t_pos = apply_vocal_expression_dsp(wav, sr, hop, f0_frames, tension_dsp=np.full(n_f, 0.85, dtype=np.float32))
    assert _spectral_centroid(out_t_pos) > _spectral_centroid(out_t_neg) * 1.15

    # 4. Breathiness DSP: increases airy HF band while keeping silence strictly gated
    out_br = apply_vocal_expression_dsp(wav, sr, hop, f0_frames, breathiness_dsp=np.full(n_f, 0.85, dtype=np.float32))
    assert _band_power(out_br, 2500.0, 8000.0) > _band_power(wav, 2500.0, 8000.0) * 5.0
    assert float(np.sqrt(np.mean(out_br[: int(0.15 * sr)] ** 2))) < 1e-4

    # 5. Voicing DSP (whisper = 0.08): strongly suppresses fundamental 220 Hz tone while keeping vocal energy
    out_whisp = apply_vocal_expression_dsp(wav, sr, hop, f0_frames, voicing_dsp=np.full(n_f, 0.08, dtype=np.float32))
    assert _band_power(out_whisp, 205.0, 235.0) < _band_power(wav, 205.0, 235.0) * 0.12
    assert float(np.sqrt(np.mean(out_whisp[s0:s1] ** 2))) > 0.03
    assert float(np.sqrt(np.mean(out_whisp[: int(0.15 * sr)] ** 2))) < 1e-4

    # 6. Gender DSP: -0.7 vs +0.7 shifts spectral formant centroid cleanly
    out_g_lo = apply_vocal_expression_dsp(wav, sr, hop, f0_frames, gender_dsp=np.full(n_f, -0.7, dtype=np.float32))
    out_g_hi = apply_vocal_expression_dsp(wav, sr, hop, f0_frames, gender_dsp=np.full(n_f, 0.7, dtype=np.float32))
    assert _spectral_centroid(out_g_hi) > _spectral_centroid(out_g_lo) * 1.05

    # 7. Dynamics & soft-clipping guard at extreme +12 dB gain
    out_quiet = apply_vocal_expression_dsp(wav, sr, hop, f0_frames, dynamics_db=np.full(n_f, -12.0, dtype=np.float32))
    out_loud = apply_vocal_expression_dsp(wav, sr, hop, f0_frames, dynamics_db=np.full(n_f, 12.0, dtype=np.float32))
    rms_base = float(np.sqrt(np.mean(wav[s0:s1] ** 2)))
    rms_quiet = float(np.sqrt(np.mean(out_quiet[s0:s1] ** 2)))
    assert rms_quiet == pytest.approx(rms_base * (10.0 ** (-12.0 / 20.0)), rel=0.05)
    assert np.all(np.isfinite(out_loud))
    assert float(np.max(np.abs(out_loud))) < 1.0  # zero hard clipping!


# ---------------------------------------------------------------------------
# 4. DiffSingerEngine expression capabilities, Stage 1-3 prediction, full params, retake
# ---------------------------------------------------------------------------

def test_diffsinger_capabilities_lightweight_predict_and_full_expression_render(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    vb_root = tmp_path / "vb_expr"
    bank_dir = _create_synthetic_diffsinger_bank(vb_root / "singers" / "expr_bank", name="ExprBank", prefixed=True)
    _install_synthetic_vocoder(vb_root)

    monkeypatch.setattr(
        "app.audio.diffsinger_catalog.get_voicebanks_dir",
        lambda create=False: (vb_root.mkdir(parents=True, exist_ok=True) or vb_root) if create else vb_root,
    )

    engine = DiffSingerEngine()
    caps = engine.get_bank_expression_capabilities("expr_bank")
    assert "pitch_dev" in caps["native_channels"]
    assert "pitch_abs" in caps["native_channels"]
    assert "tension" in caps["native_channels"]
    assert "breathiness" in caps["native_channels"]
    assert "voicing" in caps["native_channels"]
    assert "gender" in caps["native_channels"]
    assert "velocity" in caps["native_channels"]
    assert "dynamics" in caps["native_channels"]  # synthetic acoustic has `energy`
    assert "timbre_morph" in caps["native_channels"]  # 2 speakers: soft, power
    assert "growl" in caps["dsp_channels"]
    assert "vibrato_depth" in caps["dsp_channels"]
    assert caps["speakers"] == ["soft", "power"]
    assert caps["supports_retake"] is True
    assert caps["supports_phoneme_timing"] is True

    notes = [
        NoteItem(id="n1", start_pos=0, length=480, key_number=60, lyric="你"),
        NoteItem(id="n2", start_pos=480, length=480, key_number=64, lyric="好"),
        NoteItem(id="n3", start_pos=960, length=480, key_number=67, lyric="你"),
        NoteItem(id="n4", start_pos=1440, length=480, key_number=69, lyric="好"),
    ]
    tempos = [TempoPoint(position=0, bpm=120.0)]

    # Verify predict_expression_curves NEVER touches acoustic_session or vocoder
    loaded, _ = engine._get_or_load_bank("expr_bank")
    ac_calls: list[dict[str, Any]] = []
    loaded.acoustic_session = _wrap_session_spy(loaded.acoustic_session, ac_calls)

    preview_base = engine.predict_expression_curves(
        "expr_bank", notes, tempos, speaker="soft", language="zh", params=None
    )
    assert len(ac_calls) == 0  # Strictly Stage 1-3 only!
    assert preview_base["sample_step_ticks"] == 15
    assert preview_base["start_tick"] == 0
    assert preview_base["end_tick"] == 1920
    assert len(preview_base["base_pitch_cents"]) == len(preview_base["final_pitch_cents"])
    assert len(preview_base["base_pitch_cents"]) <= 6000
    assert preview_base["capabilities"]["supports_retake"] is True

    # Offset pitch bend + vibrato moves final_pitch_cents while preserving base_pitch_cents
    bend_params = TrackParams(
        pitch_mode="offset",
        pitch_points=[
            PitchControlPoint(id="p1", tick=480, value=0.0, interp="pchip"),
            PitchControlPoint(id="p2", tick=960, value=500.0, interp="pchip"),
        ],
        curves={
            "vibrato_depth": [CurvePoint(tick=960, value=80.0), CurvePoint(tick=1920, value=80.0)],
            "vibrato_rate": [CurvePoint(tick=960, value=6.0), CurvePoint(tick=1920, value=6.0)],
        },
    )
    preview_bend = engine.predict_expression_curves(
        "expr_bank", notes, tempos, speaker="soft", language="zh", params=bend_params
    )
    assert len(ac_calls) == 0
    idx_960 = next(i for i, pair in enumerate(preview_bend["final_pitch_cents"]) if pair[0] == 960)
    diff_at_960 = preview_bend["final_pitch_cents"][idx_960][1] - preview_bend["base_pitch_cents"][idx_960][1]
    assert diff_at_960 == pytest.approx(500.0, abs=85.0)

    # Absolute mode overrides pitch inside edited span
    abs_params = TrackParams(
        pitch_mode="absolute",
        curves={"pitch_abs": [CurvePoint(tick=480, value=7200.0), CurvePoint(tick=960, value=7200.0)]},
    )
    preview_abs = engine.predict_expression_curves(
        "expr_bank", notes, tempos, speaker="soft", language="zh", params=abs_params
    )
    idx_720 = next(i for i, pair in enumerate(preview_abs["final_pitch_cents"]) if pair[0] == 720)
    assert preview_abs["final_pitch_cents"][idx_720][1] == pytest.approx(7200.0, abs=25.0)

    # Regional AI Retake: different seeds produce distinct deterministic curves inside [480, 1440]
    # while frames strictly outside [480, 1440] remain bit-exact locked to baseline!
    rt_seed1 = TrackParams(
        retake_regions=[AiRetakeRegion(id="r1", start_tick=480, end_tick=1440, target="pitch", seed=11, take_index=0)]
    )
    rt_seed2 = TrackParams(
        retake_regions=[AiRetakeRegion(id="r1", start_tick=480, end_tick=1440, target="pitch", seed=29, take_index=1)]
    )
    p_rt1_a = engine.predict_expression_curves("expr_bank", notes, tempos, speaker="soft", language="zh", params=rt_seed1)
    p_rt2 = engine.predict_expression_curves("expr_bank", notes, tempos, speaker="soft", language="zh", params=rt_seed2)
    p_rt1_b = engine.predict_expression_curves("expr_bank", notes, tempos, speaker="soft", language="zh", params=rt_seed1)

    c_base = np.array([v for _, v in preview_base["base_pitch_cents"]])
    c_rt1_a = np.array([v for _, v in p_rt1_a["base_pitch_cents"]])
    c_rt1_b = np.array([v for _, v in p_rt1_b["base_pitch_cents"]])
    c_rt2 = np.array([v for _, v in p_rt2["base_pitch_cents"]])
    ticks_arr = np.array([t for t, _ in preview_base["base_pitch_cents"]])

    # Deterministic repeat for same seed
    assert np.allclose(c_rt1_a, c_rt1_b, atol=1e-6)
    # Distinct curves inside retake region between seed 11 and seed 29
    inside = (ticks_arr >= 540) & (ticks_arr <= 1380)
    assert float(np.max(np.abs(c_rt1_a[inside] - c_rt2[inside]))) > 10.0
    # Outside retake region strictly locked to baseline (allow 1-frame interpolation margin at boundary)
    outside = (ticks_arr <= 420) | (ticks_arr >= 1500)
    assert float(np.max(np.abs(c_rt1_a[outside] - c_base[outside]))) == pytest.approx(0.0, abs=1e-4)
    assert float(np.max(np.abs(c_rt2[outside] - c_base[outside]))) == pytest.approx(0.0, abs=1e-4)

    # Full render tests: neutral params share exact WAV cache key with params=None
    wav_none = engine.render_notes_to_wav("expr_bank", notes, tempos, speaker="soft", language="zh", params=None)
    assert len(ac_calls) == 1
    wav_neutral = engine.render_notes_to_wav(
        "expr_bank",
        notes,
        tempos,
        speaker="soft",
        language="zh",
        params=TrackParams(curves={"growl": [CurvePoint(tick=0, value=0.0), CurvePoint(tick=1920, value=0.0)]}),
    )
    assert len(ac_calls) == 1  # Hit exact same WAV cache!
    assert wav_neutral == wav_none

    # Full channel injection: gender, velocity, tension, breathiness, voicing, timbre_morph, phoneme_overrides, growl
    full_params = TrackParams(
        pitch_mode="offset",
        curves={
            "pitch_dev": [CurvePoint(tick=0, value=300.0), CurvePoint(tick=1920, value=300.0)],
            "tension": [CurvePoint(tick=0, value=0.8), CurvePoint(tick=1920, value=0.8)],
            "breathiness": [CurvePoint(tick=0, value=0.5), CurvePoint(tick=1920, value=0.5)],
            "voicing": [CurvePoint(tick=0, value=0.2), CurvePoint(tick=1920, value=0.2)],
            "dynamics": [CurvePoint(tick=0, value=6.0), CurvePoint(tick=1920, value=6.0)],
            "gender": [CurvePoint(tick=0, value=0.6), CurvePoint(tick=1920, value=0.6)],
            "velocity": [CurvePoint(tick=0, value=1.8), CurvePoint(tick=1920, value=1.8)],
            "growl": [CurvePoint(tick=0, value=0.7), CurvePoint(tick=1920, value=0.7)],
            "timbre_morph": [CurvePoint(tick=0, value=0.0), CurvePoint(tick=1920, value=1.0)],
        },
        morph_target_speaker="power",
        phoneme_overrides={
            "n2": PhonemeTimingOverride(note_id="n2", consonant_scale=2.2, vowel_offset_ms=30.0),
        },
    )
    wav_full = engine.render_notes_to_wav("expr_bank", notes, tempos, speaker="soft", language="zh", params=full_params)
    assert len(ac_calls) == 2  # Cache isolated from neutral
    assert wav_full != wav_none

    ac_base_feed = ac_calls[0]
    ac_full_feed = ac_calls[1]

    # Verify acoustic tensors received exact physical mappings across voiced body frames
    # (tail 8 SP frames lie past tick 1920 and cleanly revert to neutral defaults)
    body_sl = slice(12, -9)
    assert float(np.mean(ac_full_feed["gender"][0, body_sl])) == pytest.approx(0.6, abs=1e-3)
    assert float(np.mean(ac_full_feed["velocity"][0, body_sl])) == pytest.approx(1.8, abs=1e-3)
    assert float(np.mean(ac_full_feed["tension"][0, body_sl])) > float(np.mean(ac_base_feed["tension"][0, body_sl])) + 3.5
    assert float(np.mean(ac_full_feed["voicing"][0, body_sl])) < float(np.mean(ac_base_feed["voicing"][0, body_sl])) - 20.0
    # Outside painted curve (tail SP), gender must return cleanly to 0.0 instead of holding edge value!
    assert float(ac_full_feed["gender"][0, -1]) == pytest.approx(0.0, abs=1e-4)

    # Verify frame-wise timbre_morph interpolated spk_embed from soft.emb to power.emb across [0, 1920]
    spk_tensor = ac_full_feed["spk_embed"][0]  # (T, 16)
    soft_emb = np.linspace(0.1, 0.5, 16, dtype=np.float32)
    power_emb = soft_emb * 1.5
    assert np.allclose(spk_tensor[0], soft_emb, atol=1e-3)
    assert np.allclose(spk_tensor[-10], power_emb, atol=0.05)

    # Verify phoneme_overrides changed consonant duration while preserving total frame count & >=1 per phoneme
    durs_base = ac_base_feed["durations"][0]
    durs_full = ac_full_feed["durations"][0]
    assert int(np.sum(durs_full)) == int(np.sum(durs_base))
    assert bool(np.all(durs_full >= 1))
    assert not np.array_equal(durs_full, durs_base)

    # Also verify predict_expression_curves works even when NO vocoder is installed and caps <= 6000 points
    no_voc_root = tmp_path / "vb_novoc"
    _create_synthetic_diffsinger_bank(no_voc_root / "singers" / "novoc_bank", name="NoVoc", prefixed=True)
    monkeypatch.setattr(
        "app.audio.diffsinger_catalog.get_voicebanks_dir",
        lambda create=False: (no_voc_root.mkdir(parents=True, exist_ok=True) or no_voc_root) if create else no_voc_root,
    )
    long_notes = [
        NoteItem(id="ln1", start_pos=0, length=480, key_number=60, lyric="你"),
        NoteItem(id="ln2", start_pos=120000, length=480, key_number=64, lyric="好"),
    ]
    engine_novoc = DiffSingerEngine()
    prev_long = engine_novoc.predict_expression_curves("novoc_bank", long_notes, tempos, language="zh")
    assert len(prev_long["base_pitch_cents"]) <= 6000
    assert prev_long["sample_step_ticks"] >= 15

    # Verify decoded output WAV is valid, finite, and clip-free
    pcm_full, sr_full = _decode_wav_f32(wav_full)
    assert sr_full == 44100
    assert pcm_full.size > 1000
    assert np.all(np.isfinite(pcm_full))
    assert float(np.max(np.abs(pcm_full))) < 1.0


# ---------------------------------------------------------------------------
# 5. Embedded VOICEVOX singer expression curves and synthesis
# ---------------------------------------------------------------------------

def test_embedded_voicevox_expression_curves_and_render(monkeypatch: pytest.MonkeyPatch):
    assert embedded_singer.ensure_loaded()

    notes = [
        NoteItem(id="v1", start_pos=0, length=480, key_number=64, lyric="さ"),
        NoteItem(id="v2", start_pos=480, length=480, key_number=67, lyric="く"),
        NoteItem(id="v3", start_pos=960, length=480, key_number=69, lyric="ら"),
    ]
    tempos = [TempoPoint(position=0, bpm=120.0)]

    # Verify predict_expression_curves NEVER invokes frame_synthesis (using proxy around Rust synthesizer)
    synth_calls = 0
    orig_synth = embedded_singer._synthesizer

    class _SynthProxy:
        def create_sing_frame_audio_query(self, *args: Any, **kwargs: Any) -> Any:
            return orig_synth.create_sing_frame_audio_query(*args, **kwargs)

        def frame_synthesis(self, *args: Any, **kwargs: Any) -> Any:
            nonlocal synth_calls
            synth_calls += 1
            return orig_synth.frame_synthesis(*args, **kwargs)

    monkeypatch.setattr(embedded_singer, "_synthesizer", _SynthProxy())

    # Predict baseline and edited curves
    prev_base = embedded_singer.predict_expression_curves(notes, tempos, params=None)
    assert synth_calls == 0
    assert prev_base["capabilities"]["native_channels"] == ["pitch_dev", "pitch_abs", "dynamics"]
    assert "growl" in prev_base["capabilities"]["dsp_channels"]
    assert prev_base["capabilities"]["supports_retake"] is False
    assert prev_base["capabilities"]["supports_phoneme_timing"] is True
    assert "dynamics" in prev_base["base_variance"]
    assert len(prev_base["base_pitch_cents"]) > 10

    expr_params = TrackParams(
        pitch_mode="offset",
        curves={
            "pitch_dev": [CurvePoint(tick=0, value=300.0), CurvePoint(tick=1440, value=300.0)],
            "vibrato_depth": [CurvePoint(tick=480, value=70.0), CurvePoint(tick=1440, value=70.0)],
            "vibrato_rate": [CurvePoint(tick=480, value=6.0), CurvePoint(tick=1440, value=6.0)],
            "dynamics": [CurvePoint(tick=0, value=-6.0), CurvePoint(tick=1440, value=-6.0)],
            "growl": [CurvePoint(tick=0, value=0.6), CurvePoint(tick=1440, value=0.6)],
        },
        phoneme_overrides={
            "v2": PhonemeTimingOverride(note_id="v2", consonant_scale=1.8, vowel_offset_ms=15.0),
        },
    )
    prev_edit = embedded_singer.predict_expression_curves(notes, tempos, params=expr_params)
    assert synth_calls == 0
    assert prev_edit["final_pitch_cents"][0][1] > prev_base["base_pitch_cents"][0][1] + 200.0

    # Render baseline, neutral, and edited WAVs
    wav_base = embedded_singer.render_notes_to_wav(notes, tempos, params=None)
    assert synth_calls == 1
    wav_neutral = embedded_singer.render_notes_to_wav(
        notes,
        tempos,
        params=TrackParams(curves={"growl": [CurvePoint(tick=0, value=0.0)]}),
    )
    assert synth_calls == 1  # Hit exact same LRU WAV cache!
    assert wav_neutral == wav_base  # Exact cache key & passthrough compatibility

    wav_edit = embedded_singer.render_notes_to_wav(notes, tempos, params=expr_params)
    assert synth_calls == 2
    assert wav_edit != wav_base
    pcm_edit, sr_edit = _decode_wav_f32(wav_edit)
    assert sr_edit == 24000
    assert pcm_edit.size > 1000
    assert np.all(np.isfinite(pcm_edit))
    assert float(np.max(np.abs(pcm_edit))) < 1.0


# ---------------------------------------------------------------------------
# 6. Audit regression tests (cache isolation, 2D spk_embed, byte budget, NaN safety)
# ---------------------------------------------------------------------------

def test_stage13_cache_isolation_on_shifted_phrases_and_byte_budget(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    import app.audio.diffsinger_engine as ds_mod

    vb_root = tmp_path / "vb_shift"
    _create_synthetic_diffsinger_bank(vb_root / "singers" / "shift_bank", name="ShiftBank", prefixed=True)
    _install_synthetic_vocoder(vb_root)
    monkeypatch.setattr(
        "app.audio.diffsinger_catalog.get_voicebanks_dir",
        lambda create=False: (vb_root.mkdir(parents=True, exist_ok=True) or vb_root) if create else vb_root,
    )

    engine = DiffSingerEngine()
    tempos = [TempoPoint(position=0, bpm=120.0)]

    phrase_a = [
        NoteItem(id="a1", start_pos=0, length=480, key_number=60, lyric="你"),
        NoteItem(id="a2", start_pos=480, length=480, key_number=64, lyric="好"),
    ]
    phrase_b = [
        NoteItem(id="b1", start_pos=1920, length=480, key_number=60, lyric="你"),
        NoteItem(id="b2", start_pos=2400, length=480, key_number=64, lyric="好"),
    ]

    # Pitch bend applies ONLY on phrase B [1920, 2880]
    params = TrackParams(
        pitch_mode="offset",
        curves={
            "pitch_dev": [
                CurvePoint(tick=0, value=0.0),
                CurvePoint(tick=1440, value=0.0),
                CurvePoint(tick=1920, value=500.0),
                CurvePoint(tick=2880, value=500.0),
            ],
            "growl": [
                CurvePoint(tick=0, value=0.0),
                CurvePoint(tick=1920, value=0.0),
                CurvePoint(tick=2880, value=0.8),
            ],
        },
    )

    # First evaluate phrase A [0, 960] -> populates _stage13_cache
    prev_a = engine.predict_expression_curves("shift_bank", phrase_a, tempos, speaker="soft", language="zh", params=params)
    # Then evaluate identical melody shifted to phrase B [1920, 2880] -> MUST NOT reuse phrase A's frame_ticks!
    prev_b = engine.predict_expression_curves("shift_bank", phrase_b, tempos, speaker="soft", language="zh", params=params)

    assert len(engine._stage13_cache) == 2
    assert engine._stage13_cache_bytes > 0
    assert prev_a["start_tick"] == 0 and prev_a["end_tick"] == 960
    assert prev_b["start_tick"] == 1920 and prev_b["end_tick"] == 2880

    # Phrase A has 0 cents deviation; phrase B must receive the full +500 cents bend!
    diff_a = np.mean([f - b for (_, b), (_, f) in zip(prev_a["base_pitch_cents"], prev_a["final_pitch_cents"])])
    diff_b = np.mean([f - b for (_, b), (_, f) in zip(prev_b["base_pitch_cents"], prev_b["final_pitch_cents"])])
    assert abs(diff_a) < 10.0
    assert diff_b == pytest.approx(500.0, abs=25.0)

    # Render WAVs for identical melodies at [0, 960] vs [1920, 2880] under a cross-phrase ramp -> zero WAV collision
    ramp_params = TrackParams(
        curves={
            "pitch_dev": [CurvePoint(tick=0, value=0.0), CurvePoint(tick=3840, value=600.0)],
        }
    )
    wav_a = engine.render_notes_to_wav("shift_bank", phrase_a, tempos, speaker="soft", language="zh", params=ramp_params)
    wav_b = engine.render_notes_to_wav("shift_bank", phrase_b, tempos, speaker="soft", language="zh", params=ramp_params)
    assert wav_a != wav_b

    # Verify byte budget eviction caps _stage13_cache_bytes and evict_bank / clear_caches zero it out
    one_entry_bytes = next(iter(engine._stage13_entry_bytes.values()))
    monkeypatch.setattr(ds_mod, "_MAX_STAGE13_CACHE_BYTES", max(128, int(one_entry_bytes * 1.5)))
    phrase_c = [
        NoteItem(id="c1", start_pos=3840, length=480, key_number=60, lyric="你"),
        NoteItem(id="c2", start_pos=4320, length=480, key_number=64, lyric="好"),
    ]
    engine.predict_expression_curves("shift_bank", phrase_c, tempos, speaker="soft", language="zh", params=params)
    assert len(engine._stage13_cache) == 1
    assert engine._stage13_cache_bytes <= int(one_entry_bytes * 1.5)

    engine.evict_bank("shift_bank")
    assert len(engine._stage13_cache) == 0
    assert engine._stage13_cache_bytes == 0


def test_cross_phrase_ramp_signature_distinct_per_window():
    ramp_params = TrackParams(
        curves={
            "dynamics": [CurvePoint(tick=0, value=-12.0), CurvePoint(tick=3840, value=6.0)],
            "pitch_dev": [CurvePoint(tick=0, value=0.0), CurvePoint(tick=3840, value=400.0)],
        }
    )
    sig_1 = compute_params_signature(ramp_params, 0, 1920)
    sig_2 = compute_params_signature(ramp_params, 1920, 3840)
    assert len(sig_1) == 24
    assert len(sig_2) == 24
    assert sig_1 != sig_2
    # Deterministic for identical window
    assert sig_1 == compute_params_signature(ramp_params, 0, 1920)


def test_adapt_array_3d_morphed_spk_embed_to_2d_onnx_input():
    from types import SimpleNamespace
    from app.audio.diffsinger_engine import _adapt_array

    morphed = np.linspace(0.0, 2.0, 200 * 16, dtype=np.float32).reshape(1, 200, 16)
    expected_mean = np.mean(morphed, axis=1, keepdims=False)

    # Case 1: 2D ONNX input [1, 16] named spk_embed -> temporal mean (1, 16)
    inp_2d_static = SimpleNamespace(name="spk_embed", type="tensor(float)", shape=[1, 16])
    out1 = _adapt_array(morphed, inp_2d_static)
    assert out1.shape == (1, 16)
    assert np.allclose(out1, expected_mean, atol=1e-6)

    # Case 2: 2D ONNX input ["batch", 16] named spk_embed -> temporal mean (1, 16)
    inp_2d_dyn = SimpleNamespace(name="spk_embed", type="tensor(float)", shape=["batch", 16])
    out2 = _adapt_array(morphed, inp_2d_dyn)
    assert out2.shape == (1, 16)
    assert np.allclose(out2, expected_mean, atol=1e-6)

    # Case 3: Empty time axis (1, 0, 16) -> safe zero (1, 16) without NaN
    empty_morphed = np.zeros((1, 0, 16), dtype=np.float32)
    out_empty = _adapt_array(empty_morphed, inp_2d_static)
    assert out_empty.shape == (1, 16)
    assert np.all(np.isfinite(out_empty))

    # Case 4: Unbatched 2D non-spk_embed [T, 16] still slices out[0] -> (200, 16)
    inp_unbatched = SimpleNamespace(name="encoder_out", type="tensor(float)", shape=["T", 16])
    out_unbatched = _adapt_array(morphed, inp_unbatched)
    assert out_unbatched.shape == (200, 16)
    assert np.allclose(out_unbatched, morphed[0])


def test_upsample_curve_and_dsp_nan_inf_resilience():
    from app.audio.expression_curves import _upsample_curve

    dirty = np.array([0.0, np.nan, np.inf, -np.inf, 1.0], dtype=np.float64)
    up_default = _upsample_curve(dirty, 25)
    assert up_default.shape == (25,)
    assert np.all(np.isfinite(up_default))

    up_bounded = _upsample_curve(dirty, 25, default_value=1.0, lo=0.0, hi=1.0)
    assert np.all(np.isfinite(up_bounded))
    assert float(np.min(up_bounded)) >= 0.0
    assert float(np.max(up_bounded)) <= 1.0

    # Direct apply_vocal_expression_dsp call with mixed NaN/Inf curves must never output NaN/Inf
    wav, f0_frames = _make_harmonic_voice_signal(sr=44100, dur_sec=0.8, f0_hz=220.0)
    n_f = f0_frames.size
    nan_growl = np.full(n_f, 0.5, dtype=np.float32)
    nan_growl[n_f // 2] = np.nan
    nan_voicing = np.full(n_f, 0.4, dtype=np.float32)
    nan_voicing[n_f // 3] = np.nan
    inf_dyn = np.full(n_f, 3.0, dtype=np.float32)
    inf_dyn[n_f // 4] = np.inf
    inf_dyn[n_f // 2] = -np.inf

    out = apply_vocal_expression_dsp(
        wav,
        44100,
        512,
        f0_frames,
        dynamics_db=inf_dyn,
        growl=nan_growl,
        voicing_dsp=nan_voicing,
    )
    assert out.shape == wav.shape
    assert np.all(np.isfinite(out))
    assert float(np.max(np.abs(out))) < 1.0


def test_openutau_parity_post_pitch_variance_lead_in_meta_freehand_bounds_and_high_f0_rescue(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from app.audio.diffsinger_engine import _apply_high_f0_vocoder_rescue

    # 1. evaluate_freehand_curve outside_mode="default" never leaks stroke edge value onto neighbors
    pts = [CurvePoint(tick=480, value=300.0), CurvePoint(tick=960, value=450.0)]
    vals_def = evaluate_freehand_curve(pts, [0, 479, 480, 720, 960, 961, 1920], 0.0, -1200.0, 1200.0)
    assert vals_def[0] == pytest.approx(0.0)
    assert vals_def[1] == pytest.approx(0.0)
    assert vals_def[2] == pytest.approx(300.0)
    assert vals_def[3] == pytest.approx(375.0)
    assert vals_def[4] == pytest.approx(450.0)
    assert vals_def[5] == pytest.approx(0.0)
    assert vals_def[6] == pytest.approx(0.0)

    vals_hold = evaluate_freehand_curve(
        pts, [0, 480, 960, 1920], 0.0, -1200.0, 1200.0, outside_mode="hold"
    )
    assert vals_hold[0] == pytest.approx(300.0)
    assert vals_hold[-1] == pytest.approx(450.0)

    # 2. High-F0 vocoder rescue: bit-exact identity <= MIDI 84, smooth bounded boost > MIDI 84
    raw_wav = np.full((4096,), 0.02, dtype=np.float32)
    voiced = np.ones((8,), dtype=np.float32)
    mid_normal = np.full((8,), 83.5, dtype=np.float32)
    out_normal = _apply_high_f0_vocoder_rescue(raw_wav, 44100, mid_normal, voiced)
    assert out_normal is raw_wav

    mid_high = np.full((8,), 91.0, dtype=np.float32)
    out_high = _apply_high_f0_vocoder_rescue(raw_wav, 44100, mid_high, voiced)
    assert np.all(np.isfinite(out_high))
    assert float(np.sqrt(np.mean(out_high ** 2))) > float(np.sqrt(np.mean(raw_wav ** 2))) * 3.5
    assert float(np.max(np.abs(out_high))) < 1.0

    # 3. OpenUtau Stage 3 dsvariance receives FINAL user-edited pitch & lead_in_sec reflects Note 0 onset
    vb_root = tmp_path / "vb_ou_parity"
    _create_synthetic_diffsinger_bank(vb_root / "singers" / "ou_bank", name="OUBank", prefixed=True)
    _install_synthetic_vocoder(vb_root)
    monkeypatch.setattr(
        "app.audio.diffsinger_catalog.get_voicebanks_dir",
        lambda create=False: (vb_root.mkdir(parents=True, exist_ok=True) or vb_root) if create else vb_root,
    )

    engine = DiffSingerEngine()
    loaded, _ = engine._get_or_load_bank("ou_bank")
    var_calls: list[dict[str, Any]] = []
    loaded.variance_session = _wrap_session_spy(loaded.variance_session, var_calls)

    tempos = [TempoPoint(position=0, bpm=120.0)]
    cons_notes = [NoteItem(id="c1", start_pos=0, length=480, key_number=64, lyric="你")]
    vowel_notes = [NoteItem(id="v1", start_pos=0, length=480, key_number=64, lyric="あ")]

    wav_c, meta_c = engine.render_notes_to_wav_with_meta("ou_bank", cons_notes, tempos, language="zh")
    wav_v, meta_v = engine.render_notes_to_wav_with_meta("ou_bank", vowel_notes, tempos, language="ja")
    assert wav_c[:4] == b"RIFF" and wav_v[:4] == b"RIFF"
    assert meta_c["lead_in_sec"] > 0.01  # Consonant-initial Note 0 preserves anticipated onset lead-in
    assert meta_v["lead_in_sec"] == pytest.approx(0.0, abs=1e-6)  # Vowel-initial Note 0 has 0 onset lead-in

    # Verify variance_session pitch input reflects user +500c pitch_dev (OpenUtau post-pitch conditioning!)
    engine.clear_caches()
    loaded2, _ = engine._get_or_load_bank("ou_bank")
    var_calls.clear()
    loaded2.variance_session = _wrap_session_spy(loaded2.variance_session, var_calls)
    engine.render_notes_to_wav_with_meta("ou_bank", cons_notes, tempos, language="zh", params=None)
    engine.render_notes_to_wav_with_meta(
        "ou_bank",
        cons_notes,
        tempos,
        language="zh",
        params=TrackParams(
            curves={"pitch_dev": [CurvePoint(tick=0, value=500.0), CurvePoint(tick=480, value=500.0)]}
        ),
    )
    assert len(var_calls) == 2
    # Median pitch fed to variance must shift up by ~5 semitones on the voiced body
    base_vp = var_calls[0]["pitch"][0, 12:-10]
    bend_vp = var_calls[1]["pitch"][0, 12:-10]
    assert float(np.median(bend_vp - base_vp)) == pytest.approx(5.0, abs=0.25)
