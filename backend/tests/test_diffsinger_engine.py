"""Comprehensive tests for DiffSinger catalog, security guards, G2P, and real ONNX inference."""

from __future__ import annotations

import io
import json
import math
import socket
import struct
import threading
import time
import urllib.parse
import wave
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from app.audio.diffsinger_catalog import (
    BUILTIN_SINGER_CATALOG,
    DEFAULT_VOCODER_ID,
    VOCODER_CATALOG,
    VoicebankManager,
    build_candidate_urls,
    safe_extract_zip,
    validate_bank_id,
    validate_public_download_url,
)
from app.audio.diffsinger_engine import (
    DiffSingerEngine,
    get_onnx_runtime_info,
    parse_bank_config,
)
from app.audio.embedded_singer import embedded_singer
from app.core import runtime_paths
from app.core.models import NoteItem, TempoPoint


# ---------------------------------------------------------------------------
# Pure-Python minimal ONNX protobuf encoder (zero dependency on `onnx` pkg)
# ---------------------------------------------------------------------------

def _pb_varint(value: int) -> bytes:
    if value < 0:
        value &= (1 << 64) - 1
    out = bytearray()
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def _pb_key(field_no: int, wire_type: int) -> bytes:
    return _pb_varint((field_no << 3) | wire_type)


def _pb_varint_field(field_no: int, value: int) -> bytes:
    return _pb_key(field_no, 0) + _pb_varint(value)


def _pb_bytes_field(field_no: int, payload: bytes) -> bytes:
    return _pb_key(field_no, 2) + _pb_varint(len(payload)) + payload


def _pb_str_field(field_no: int, text: str) -> bytes:
    return _pb_bytes_field(field_no, text.encode("utf-8"))


def _onnx_tensor_proto(name: str, arr: np.ndarray) -> bytes:
    dtype_map = {
        np.dtype(np.float32): 1,
        np.dtype(np.int32): 6,
        np.dtype(np.int64): 7,
        np.dtype(np.bool_): 9,
    }
    dt = dtype_map[arr.dtype]
    parts = [
        *(_pb_varint_field(1, int(d)) for d in arr.shape),
        _pb_varint_field(2, dt),
        _pb_str_field(8, name),
        _pb_bytes_field(9, np.ascontiguousarray(arr).tobytes()),
    ]
    return b"".join(parts)


def _onnx_value_info(name: str, elem_type: int, dims: list[int | str]) -> bytes:
    dim_msgs: list[bytes] = []
    for d in dims:
        if isinstance(d, int):
            dim_msgs.append(_pb_bytes_field(1, _pb_varint_field(1, d)))
        else:
            dim_msgs.append(_pb_bytes_field(1, _pb_str_field(2, d)))
    shape_msg = b"".join(dim_msgs)
    tensor_type_msg = _pb_varint_field(1, elem_type) + _pb_bytes_field(2, shape_msg)
    type_proto = _pb_bytes_field(1, tensor_type_msg)
    return _pb_str_field(1, name) + _pb_bytes_field(2, type_proto)


def _onnx_attr_int(name: str, value: int) -> bytes:
    return _pb_str_field(1, name) + _pb_varint_field(3, value) + _pb_varint_field(20, 2)


def _onnx_node(
    op_type: str,
    inputs: list[str],
    outputs: list[str],
    name: str,
    attrs: list[bytes] | None = None,
) -> bytes:
    parts = [
        *(_pb_str_field(1, i) for i in inputs),
        *(_pb_str_field(2, o) for o in outputs),
        _pb_str_field(3, name),
        _pb_str_field(4, op_type),
        *(_pb_bytes_field(5, a) for a in (attrs or [])),
    ]
    return b"".join(parts)


def _onnx_model(
    graph_name: str,
    nodes: list[bytes],
    inputs: list[bytes],
    outputs: list[bytes],
    initializers: list[bytes] | None = None,
    opset: int = 17,
) -> bytes:
    graph_parts = [
        *(_pb_bytes_field(1, n) for n in nodes),
        _pb_str_field(2, graph_name),
        *(_pb_bytes_field(5, init) for init in (initializers or [])),
        *(_pb_bytes_field(11, inp) for inp in inputs),
        *(_pb_bytes_field(12, out) for out in outputs),
    ]
    graph_msg = b"".join(graph_parts)
    opset_msg = _pb_str_field(1, "") + _pb_varint_field(2, opset)
    return (
        _pb_varint_field(1, 8)  # ir_version = 8
        + _pb_bytes_field(7, graph_msg)
        + _pb_bytes_field(8, opset_msg)
    )


def _build_linguistic_onnx() -> bytes:
    # tokens[1,P], languages[1,P], word_div[1,W], word_dur[1,W] -> encoder_out[1,P,16], x_masks[1,P]
    init_axis2 = _onnx_tensor_proto("axis2", np.array([2], dtype=np.int64))
    init_proj = _onnx_tensor_proto("proj", np.linspace(0.05, 0.2, 16, dtype=np.float32).reshape(1, 1, 16))
    init_zero = _onnx_tensor_proto("zero_i64", np.array(0, dtype=np.int64))
    nodes = [
        _onnx_node("Cast", ["tokens"], ["tok_f"], "cast_tok", [_onnx_attr_int("to", 1)]),
        _onnx_node("Unsqueeze", ["tok_f", "axis2"], ["tok_3d"], "unsq_tok"),
        _onnx_node("Mul", ["tok_3d", "proj"], ["encoder_out"], "proj_mul"),
        _onnx_node("Equal", ["tokens", "zero_i64"], ["x_masks"], "eq_mask"),
    ]
    return _onnx_model(
        "linguistic",
        nodes=nodes,
        inputs=[
            _onnx_value_info("tokens", 7, [1, "P"]),
            _onnx_value_info("languages", 7, [1, "P"]),
            _onnx_value_info("word_div", 7, [1, "W"]),
            _onnx_value_info("word_dur", 7, [1, "W"]),
        ],
        outputs=[
            _onnx_value_info("encoder_out", 1, [1, "P", 16]),
            _onnx_value_info("x_masks", 9, [1, "P"]),
        ],
        initializers=[init_axis2, init_proj, init_zero],
    )


def _build_dur_onnx(mode: str = "rel") -> bytes:
    init_scale = _onnx_tensor_proto("dur_scale", np.array(0.01, dtype=np.float32))
    init_bias = _onnx_tensor_proto("dur_bias", np.array(1.0, dtype=np.float32))
    nodes = [
        _onnx_node("Mul", ["ph_midi", "dur_scale"], ["d_scaled"], "mul_midi"),
        _onnx_node("Add", ["d_scaled", "dur_bias"], ["ph_dur"], "add_bias"),
    ]
    inputs = [
        _onnx_value_info("encoder_out", 1, [1, "P", 16]),
        _onnx_value_info("x_masks", 9, [1, "P"]),
        _onnx_value_info("ph_midi", 1, [1, "P"]),
    ]
    if mode == "rel":
        inputs.extend(
            [
                _onnx_value_info("word_div", 7, [1, "W"]),
                _onnx_value_info("word_dur", 7, [1, "W"]),
            ]
        )
    return _onnx_model(
        f"dur_{mode}",
        nodes=nodes,
        inputs=inputs,
        outputs=[_onnx_value_info("ph_dur", 1, [1, "P"])],
        initializers=[init_scale, init_bias],
    )


def _build_pitch_onnx() -> bytes:
    init_delta = _onnx_tensor_proto("p_delta", np.array(0.15, dtype=np.float32))
    nodes = [_onnx_node("Add", ["pitch", "p_delta"], ["pitch_pred"], "add_pitch")]
    return _onnx_model(
        "pitch",
        nodes=nodes,
        inputs=[
            _onnx_value_info("pitch", 1, [1, "T"]),
            _onnx_value_info("retake", 9, [1, "T"]),
            _onnx_value_info("steps", 7, []),
        ],
        outputs=[_onnx_value_info("pitch_pred", 1, [1, "T"])],
        initializers=[init_delta],
    )


def _build_variance_onnx() -> bytes:
    init_z = _onnx_tensor_proto("v_zero", np.array(0.0, dtype=np.float32))
    nodes = [
        _onnx_node("Mul", ["pitch", "v_zero"], ["energy_pred"], "m_e"),
        _onnx_node("Mul", ["pitch", "v_zero"], ["breathiness_pred"], "m_b"),
        _onnx_node("Mul", ["pitch", "v_zero"], ["voicing_pred"], "m_v"),
        _onnx_node("Mul", ["pitch", "v_zero"], ["tension_pred"], "m_t"),
    ]
    return _onnx_model(
        "variance",
        nodes=nodes,
        inputs=[
            _onnx_value_info("pitch", 1, [1, "T"]),
            _onnx_value_info("retake", 9, [1, "T", 4]),
            _onnx_value_info("steps", 7, []),
        ],
        outputs=[
            _onnx_value_info("energy_pred", 1, [1, "T"]),
            _onnx_value_info("breathiness_pred", 1, [1, "T"]),
            _onnx_value_info("voicing_pred", 1, [1, "T"]),
            _onnx_value_info("tension_pred", 1, [1, "T"]),
        ],
        initializers=[init_z],
    )


def _build_acoustic_onnx(*, use_continuous_acceleration: bool = True) -> bytes:
    init_axis2 = _onnx_tensor_proto("ac_axis2", np.array([2], dtype=np.int64))
    init_mel_w = _onnx_tensor_proto("mel_w", np.linspace(0.001, 0.005, 128, dtype=np.float32).reshape(1, 1, 128))
    init_e_w = _onnx_tensor_proto("e_w", np.array(0.1, dtype=np.float32))
    nodes = [
        _onnx_node("Unsqueeze", ["f0", "ac_axis2"], ["f0_3d"], "unsq_f0"),
        _onnx_node("Mul", ["f0_3d", "mel_w"], ["mel_base"], "mul_mel"),
        _onnx_node("Unsqueeze", ["energy", "ac_axis2"], ["e_3d"], "unsq_e"),
        _onnx_node("Mul", ["e_3d", "e_w"], ["e_scaled"], "mul_e"),
        _onnx_node("Add", ["mel_base", "e_scaled"], ["mel"], "add_mel"),
    ]
    inputs = [
        _onnx_value_info("tokens", 7, [1, "P"]),
        _onnx_value_info("languages", 7, [1, "P"]),
        _onnx_value_info("durations", 7, [1, "P"]),
        _onnx_value_info("f0", 1, [1, "T"]),
        _onnx_value_info("spk_embed", 1, [1, "T", 16]),
        _onnx_value_info("gender", 1, [1, "T"]),
        _onnx_value_info("velocity", 1, [1, "T"]),
        _onnx_value_info("energy", 1, [1, "T"]),
        _onnx_value_info("breathiness", 1, [1, "T"]),
        _onnx_value_info("voicing", 1, [1, "T"]),
        _onnx_value_info("tension", 1, [1, "T"]),
    ]
    if use_continuous_acceleration:
        inputs.extend([
            _onnx_value_info("steps", 7, []),
            _onnx_value_info("depth", 1, []),
        ])
    else:
        inputs.extend([
            _onnx_value_info("speedup", 7, []),
            _onnx_value_info("depth", 7, []),
        ])
    return _onnx_model(
        "acoustic",
        nodes=nodes,
        inputs=inputs,
        outputs=[_onnx_value_info("mel", 1, [1, "T", 128])],
        initializers=[init_axis2, init_mel_w, init_e_w],
    )


def _build_vocoder_onnx(hop_size: int = 512, sample_rate: int = 44100) -> bytes:
    # Synthesize a real audible sine burst per frame controlled by f0 and mel
    init_axis2 = _onnx_tensor_proto("v_axis2", np.array([2], dtype=np.int64))
    phase_ramp = (2.0 * math.pi * np.arange(hop_size, dtype=np.float32) / float(sample_rate)).reshape(1, 1, hop_size)
    init_ramp = _onnx_tensor_proto("phase_ramp", phase_ramp)
    init_gain = _onnx_tensor_proto("gain", np.array(0.35, dtype=np.float32))
    init_shape = _onnx_tensor_proto("out_shape", np.array([1, -1], dtype=np.int64))
    nodes = [
        _onnx_node("Unsqueeze", ["f0", "v_axis2"], ["f0_3d"], "unsq_vf0"),
        _onnx_node("Mul", ["f0_3d", "phase_ramp"], ["phase"], "mul_phase"),
        _onnx_node("Sin", ["phase"], ["wave_3d"], "sin_wave"),
        _onnx_node("Mul", ["wave_3d", "gain"], ["wave_scaled"], "mul_gain"),
        _onnx_node("Reshape", ["wave_scaled", "out_shape"], ["waveform"], "reshape_wave"),
    ]
    return _onnx_model(
        "pc_nsf_hifigan",
        nodes=nodes,
        inputs=[
            _onnx_value_info("mel", 1, [1, "T", 128]),
            _onnx_value_info("f0", 1, [1, "T"]),
        ],
        outputs=[_onnx_value_info("waveform", 1, [1, "S"])],
        initializers=[init_axis2, init_ramp, init_gain, init_shape],
    )


def _create_synthetic_diffsinger_bank(
    bank_dir: Path,
    *,
    name: str = "SynthTriBank",
    dur_mode: str = "rel",
    prefixed: bool = True,
    with_pitch_and_variance: bool = True,
) -> Path:
    bank_dir.mkdir(parents=True, exist_ok=True)
    (bank_dir / "character.yaml").write_text(
        f"name: {name}\nauthor: UtatanTest\ndefault_phonemizer: OpenUtau.Core.DiffSinger.DiffSingerMultiLanguagePhonemizer\n",
        encoding="utf-8",
    )

    if prefixed:
        phonemes = [
            "SP", "AP",
            "zh/a", "zh/n", "zh/i", "zh/h", "zh/ao", "zh/l", "zh/v", "zh/zh", "zh/ir", "zh/x", "zh/ing",
            "ja/a", "ja/i", "ja/u", "ja/e", "ja/o", "ja/s", "ja/k", "ja/r", "ja/ky", "ja/N", "ja/cl",
            "en/aa", "en/eh", "en/hh", "en/l", "en/ow", "en/s", "en/t", "en/r", "en/ay",
        ]
    else:
        phonemes = ["SP", "AP", "a", "i", "u", "e", "o", "k", "s", "r", "n", "N", "h", "ao", "l", "eh", "ow"]

    (bank_dir / "phonemes.txt").write_text("\n".join(phonemes) + "\n", encoding="utf-8")
    if prefixed:
        (bank_dir / "languages.json").write_text(
            json.dumps({"zh": 1, "ja": 2, "en": 3}, ensure_ascii=False),
            encoding="utf-8",
        )
        (bank_dir / "dsdict-zh.yaml").write_text(
            "entries:\n"
            "  - grapheme: ni\n    phonemes: [zh/n, zh/i]\n"
            "  - grapheme: hao\n    phonemes: [zh/h, zh/ao]\n"
            "symbols:\n"
            "  - symbol: zh/i\n    type: vowel\n"
            "  - symbol: zh/ao\n    type: vowel\n",
            encoding="utf-8",
        )
        (bank_dir / "dsdict-ja.yaml").write_text(
            "entries:\n"
            "  - grapheme: さ\n    phonemes: [ja/s, ja/a]\n"
            "  - grapheme: く\n    phonemes: [ja/k, ja/u]\n"
            "  - grapheme: ら\n    phonemes: [ja/r, ja/a]\n",
            encoding="utf-8",
        )
        (bank_dir / "dsdict-en.yaml").write_text(
            "entries:\n"
            "  - grapheme: hello\n    phonemes: [en/hh, en/eh, en/l, en/ow]\n"
            "  - grapheme: star\n    phonemes: [en/s, en/t, en/aa, en/r]\n",
            encoding="utf-8",
        )

    # Speaker embedding (.emb)
    emb = np.linspace(0.1, 0.5, 16, dtype="<f4")
    (bank_dir / "soft.emb").write_bytes(emb.tobytes())
    (bank_dir / "power.emb").write_bytes((emb * 1.5).tobytes())

    # dsmain
    dsmain = bank_dir / "dsmain"
    dsmain.mkdir(exist_ok=True)
    (dsmain / "acoustic.onnx").write_bytes(_build_acoustic_onnx())
    (bank_dir / "dsconfig.yaml").write_text(
        "acoustic: dsmain/acoustic.onnx\n"
        "phonemes: phonemes.txt\n"
        + ("languages: languages.json\n" if prefixed else "")
        + "sample_rate: 44100\n"
        "hop_size: 512\n"
        "num_mel_bins: 128\n"
        "hidden_size: 16\n"
        "use_continuous_acceleration: true\n"
        "use_shallow_diffusion: true\n"
        "max_depth: 0.8\n"
        "speakers:\n"
        "  - soft\n"
        "  - power\n",
        encoding="utf-8",
    )

    # dsdur
    dsdur = bank_dir / "dsdur"
    dsdur.mkdir(exist_ok=True)
    (dsdur / "linguistic.onnx").write_bytes(_build_linguistic_onnx())
    (dsdur / "dur.onnx").write_bytes(_build_dur_onnx(mode=dur_mode))
    (dsdur / "dsconfig.yaml").write_text(
        f"linguistic: linguistic.onnx\ndur: dur.onnx\ndur_type: {dur_mode}\n",
        encoding="utf-8",
    )

    if with_pitch_and_variance:
        dspitch = bank_dir / "dspitch"
        dspitch.mkdir(exist_ok=True)
        (dspitch / "pitch.onnx").write_bytes(_build_pitch_onnx())
        (dspitch / "dsconfig.yaml").write_text("pitch: pitch.onnx\n", encoding="utf-8")

        dsvariance = bank_dir / "dsvariance"
        dsvariance.mkdir(exist_ok=True)
        (dsvariance / "variance.onnx").write_bytes(_build_variance_onnx())
        (dsvariance / "dsconfig.yaml").write_text("variance: variance.onnx\n", encoding="utf-8")

    return bank_dir


def _install_synthetic_vocoder(vb_root: Path, vocoder_id: str = DEFAULT_VOCODER_ID) -> Path:
    vdir = vb_root / "vocoders" / vocoder_id
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / "vocoder.yaml").write_text(
        "name: pc_nsf_hifigan\nmodel: model.onnx\nsample_rate: 44100\nhop_size: 512\nnum_mel_bins: 128\nmel_base: e\n",
        encoding="utf-8",
    )
    (vdir / "model.onnx").write_bytes(_build_vocoder_onnx())
    return vdir


# ---------------------------------------------------------------------------
# 1. Catalog structure, runtime paths, and embedded VOICEVOX language tags
# ---------------------------------------------------------------------------

def test_curated_catalog_entries_and_voicevox_language_tags():
    expected_ids = [
        "qixuan", "alemon", "chiaki", "yining", "ria",
        "nishiren", "tiger", "canary", "pururu", "kyoumishii", "apollo",
        "atena", "evelyn", "reo", "umidaji", "yohji", "yoko",
        "shisakune_demo", "liee",
        "gahata_meiji", "aka_subaru", "amaboshi_cipher", "karasu_yuutsukoe",
        "kuro_bousuku", "natsume_juli", "ohne_kuno", "albus_korde",
        "allen_crow", "denka_shaa", "katyusha", "keiro_revenant",
        "liam_thorne", "llane_crow", "m1nt0", "memoka_ater",
        "monone", "nero", "nessie", "saifa",
    ]
    assert [entry["id"] for entry in BUILTIN_SINGER_CATALOG] == expected_ids
    assert len(BUILTIN_SINGER_CATALOG) == 39

    required_keys = {
        "id", "name", "author", "languages", "primary_language",
        "voice_style", "size_bytes", "version", "license_summary",
        "homepage", "download_url", "mirror_kind", "requires_vocoder",
    }
    by_id = {e["id"]: e for e in BUILTIN_SINGER_CATALOG}
    for entry in BUILTIN_SINGER_CATALOG:
        assert required_keys.issubset(entry.keys())
        assert validate_bank_id(entry["id"]) == entry["id"]
        assert entry["download_url"].startswith("https://")
        assert entry["size_bytes"] > 100_000_000
        assert entry["primary_language"] in entry["languages"]
        assert entry["mirror_kind"] in ("github", "huggingface")

    assert by_id["chiaki"]["mirror_kind"] == "huggingface"
    assert by_id["qixuan"]["languages"] == ["zh", "ja", "en"]
    assert by_id["qixuan"]["size_bytes"] == 420707627
    ext_voc_ids = {"qixuan", "yining", "ria", "liee"}
    for entry in BUILTIN_SINGER_CATALOG:
        if entry["id"] in ext_voc_ids:
            assert entry["requires_vocoder"] is True
        else:
            assert entry["requires_vocoder"] is False
            assert entry["vocoder_id"] is None
    assert by_id["apollo"]["languages"] == ["en", "ja", "zh"]

    voc_ids = [v["id"] for v in VOCODER_CATALOG]
    assert "pc_nsf_hifigan" in voc_ids
    assert "chiaki_vocoder" in voc_ids

    # VOICEVOX built-in singers (VVM 0.17.1: s0.vvm) must expose languages: ["ja"] and >= 82 styles
    status = embedded_singer.get_status(block_if_unloaded=True)
    assert status["ready"] is True
    assert len(status["singers"]) >= 82
    singer_ids = {s["id"] for s in status["singers"]}
    assert 6000 in singer_ids and 3046 in singer_ids
    assert all(s.get("languages") == ["ja"] for s in status["singers"])


def test_runtime_paths_get_voicebanks_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    # Dev mode
    monkeypatch.setattr(runtime_paths, "is_frozen", lambda: False)
    monkeypatch.setattr(runtime_paths, "get_app_root", lambda: tmp_path / "repo")
    dev_dir = runtime_paths.get_voicebanks_dir(create=False)
    assert dev_dir == tmp_path / "repo" / "data" / "voicebanks"
    assert not dev_dir.exists()

    # Portable mode
    port_root = tmp_path / "portable"
    port_root.mkdir()
    monkeypatch.setattr(runtime_paths, "is_frozen", lambda: True)
    monkeypatch.setattr(runtime_paths, "get_app_root", lambda: port_root)
    port_dir = runtime_paths.get_voicebanks_dir(create=True)
    assert port_dir == port_root / "data" / "voicebanks"
    assert port_dir.is_dir()

    # Installed mode (reuses ensure_owned_user_data_dir)
    inst_root = tmp_path / "installed_app"
    inst_root.mkdir()
    (inst_root / "installed.json").write_text('{"installed": true}', encoding="utf-8")
    owned_data = tmp_path / "localappdata" / "Utatan"
    monkeypatch.setattr(runtime_paths, "get_app_root", lambda: inst_root)
    monkeypatch.setattr(
        runtime_paths,
        "get_install_paths",
        lambda: (inst_root, owned_data),
    )
    inst_vb = runtime_paths.get_voicebanks_dir(create=True)
    assert inst_vb == owned_data / "voicebanks"
    assert inst_vb.is_dir()
    assert (owned_data / runtime_paths.OWNED_MARKER).is_file()


# ---------------------------------------------------------------------------
# 2. SSRF protection, mirror fallback, Zip Slip, nested PACK.zip, uninstall
# ---------------------------------------------------------------------------

def test_ssrf_url_validation_and_mirror_fallback(monkeypatch: pytest.MonkeyPatch):
    # Reject HTTP, loopback, metadata IP, private IPs, credentials, non-443 ports, untrusted domains
    for bad_url in (
        "http://github.com/a/b.zip",
        "https://127.0.0.1/bank.zip",
        "https://169.254.169.254/latest/meta-data",
        "https://10.0.0.8/bank.zip",
        "https://localhost/bank.zip",
        "https://host.local/bank.zip",
        "https://user:pass@github.com/a/b.zip",
        "https://github.com:8443/a/b.zip",
        "https://untrusted-attacker.example.com/bank.zip",
    ):
        with pytest.raises(ValueError):
            validate_public_download_url(bad_url)

    # DNS rebinding / private IP resolution must be blocked even for github.com
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.10", 443))],
    )
    with pytest.raises(ValueError, match="非公网"):
        validate_public_download_url("https://github.com/openvpi/vocoders/releases/download/x/y.zip")

    # Public IP passes validation
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("140.82.121.4", 443))],
    )
    parsed = validate_public_download_url("https://github.com/openvpi/vocoders/releases/download/x/y.zip")
    assert parsed.hostname == "github.com"

    # Mirror URL builder checks
    gh_urls = build_candidate_urls("https://github.com/a/b.zip", "github", use_mirrors=True)
    assert gh_urls[0] == "https://github.com/a/b.zip"
    assert len(gh_urls) > 2
    assert all(u.endswith("/https://github.com/a/b.zip") for u in gh_urls[1:])

    hf_urls = build_candidate_urls("https://huggingface.co/org/repo/resolve/main/a.zip", "huggingface", use_mirrors=True)
    assert hf_urls == [
        "https://huggingface.co/org/repo/resolve/main/a.zip",
        "https://hf-mirror.com/org/repo/resolve/main/a.zip",
    ]
    assert build_candidate_urls("https://huggingface.co/org/repo/resolve/main/a.zip", "huggingface", use_mirrors=False) == [
        "https://huggingface.co/org/repo/resolve/main/a.zip"
    ]


def test_zip_slip_symlink_and_bomb_rejection(tmp_path: Path):
    # 1. Zip Slip ../ traversal
    z_slip = tmp_path / "slip.zip"
    with zipfile.ZipFile(z_slip, "w") as zf:
        zf.writestr("../escaped.txt", "boom")
    with pytest.raises(ValueError, match="路径穿越"):
        safe_extract_zip(z_slip, tmp_path / "out_slip")

    # 2. Windows backslash traversal
    z_bslip = tmp_path / "bslip.zip"
    with zipfile.ZipFile(z_bslip, "w") as zf:
        zf.writestr("sub\\..\\..\\escaped.txt", "boom")
    with pytest.raises(ValueError, match="路径穿越"):
        safe_extract_zip(z_bslip, tmp_path / "out_bslip")

    # 3. Reserved Windows device name
    z_res = tmp_path / "reserved.zip"
    with zipfile.ZipFile(z_res, "w") as zf:
        zf.writestr("dir/CON.txt", "nope")
    with pytest.raises(ValueError, match="保留设备名"):
        safe_extract_zip(z_res, tmp_path / "out_res")

    # 4. Symlink entry in ZIP
    z_sym = tmp_path / "sym.zip"
    with zipfile.ZipFile(z_sym, "w") as zf:
        info = zipfile.ZipInfo("link.txt")
        info.external_attr = (0o120777 << 16)
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(ValueError, match="符号链接"):
        safe_extract_zip(z_sym, tmp_path / "out_sym")

    # 5. Actual extracted size ceiling (zip bomb)
    z_bomb = tmp_path / "bomb.zip"
    with zipfile.ZipFile(z_bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.bin", b"A" * 4096)
    with pytest.raises(ValueError, match="安全上限"):
        safe_extract_zip(z_bomb, tmp_path / "out_bomb", max_bytes=1024)


def test_nested_pack_zip_import_queue_cancel_and_uninstall_security(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    vb_root = tmp_path / "voicebanks"
    monkeypatch.setattr("app.audio.diffsinger_catalog.get_voicebanks_dir", lambda create=False: (vb_root.mkdir(parents=True, exist_ok=True) or vb_root) if create else vb_root)

    mgr = VoicebankManager()

    # Build a synthetic bank inside a nested PACK.zip (simulating TIGER_DS_v106_PACK.zip)
    raw_bank_src = _create_synthetic_diffsinger_bank(tmp_path / "src_tiger", name="TIGER Test")
    inner_zip = tmp_path / "TIGER_DS_v106.zip"
    with zipfile.ZipFile(inner_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in raw_bank_src.rglob("*"):
            if f.is_file():
                zf.write(f, f"TIGER_DS_v106/{f.relative_to(raw_bank_src).as_posix()}")

    outer_pack = tmp_path / "TIGER_DS_v106_PACK.zip"
    with zipfile.ZipFile(outer_pack, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("README.txt", "nested pack")
        zf.write(inner_zip, "TIGER_DS_v106.zip")

    # Import nested PACK.zip locally
    imported = mgr.import_local_bank(outer_pack)
    assert imported["name"] == "TIGER Test"
    assert set(imported["languages"]) == {"zh", "ja", "en"}
    assert "soft" in imported["speakers"] and "power" in imported["speakers"]
    assert imported["is_local"] is True
    assert (vb_root / "singers" / imported["id"] / "dsconfig.yaml").is_file()

    # Uninstall must strictly reject traversal/invalid bank_ids
    for bad_id in ("../qixuan", "a/b", "Qixuan", "", ".hidden", "bank;rm", "-lead"):
        with pytest.raises(ValueError):
            mgr.uninstall_bank(bad_id)

    assert mgr.uninstall_bank(imported["id"]) is True
    assert not (vb_root / "singers" / imported["id"]).exists()
    assert mgr.uninstall_bank(imported["id"]) is False

    # Build synthetic vocoder zip for mocked queue download (verify auto-prepend of pc_nsf_hifigan!)
    voc_zip_buf = io.BytesIO()
    with zipfile.ZipFile(voc_zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("pc_nsf_hifigan/vocoder.yaml", "model: model.onnx\nsample_rate: 44100\nhop_size: 512\n")
        zf.writestr("pc_nsf_hifigan/model.onnx", _build_vocoder_onnx())
    voc_zip_bytes = voc_zip_buf.getvalue()
    singer_zip_bytes = outer_pack.read_bytes()

    requested_urls: list[str] = []

    class _FakeResp:
        def __init__(self, data: bytes) -> None:
            self._bio = io.BytesIO(data)
            self.headers = {"Content-Length": str(len(data))}
            self.status = 200

        def read(self, n: int = -1) -> bytes:
            return self._bio.read(n)

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    def _fake_open(url: str, *, timeout: float = 45.0, allow_any_public_cdn: bool = False):
        requested_urls.append(url)
        if "pc_nsf_hifigan" in url:
            return _FakeResp(voc_zip_bytes)
        return _FakeResp(singer_zip_bytes)

    monkeypatch.setattr("app.audio.diffsinger_catalog._open_public_https", _fake_open)

    # 1. Bundled-vocoder singer (tiger, requires_vocoder=False) downloads nested PACK.zip without forcing pc_nsf_hifigan
    state_tiger = mgr.enqueue_downloads(["tiger"], use_mirrors=False)
    assert "tiger" in state_tiger["downloads"]
    assert "pc_nsf_hifigan" not in state_tiger["downloads"]

    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        st = mgr.get_catalog_state()
        if st["downloads"].get("tiger", {}).get("status") == "completed":
            break
        time.sleep(0.05)

    assert any(b["id"] == "tiger" for b in mgr.get_catalog_state()["installed_banks"])
    assert "TIGER_DS_v106_PACK.zip" in requested_urls[0]

    # 2. Singer requiring shared vocoder (qixuan, requires_vocoder=True) auto-prepends pc_nsf_hifigan
    requested_urls.clear()
    state0 = mgr.enqueue_downloads(["qixuan"], use_mirrors=False)
    assert "pc_nsf_hifigan" in state0["downloads"]
    assert "qixuan" in state0["downloads"]

    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        st = mgr.get_catalog_state()
        if (
            st["downloads"].get("pc_nsf_hifigan", {}).get("status") == "completed"
            and st["downloads"].get("qixuan", {}).get("status") == "completed"
        ):
            break
        time.sleep(0.05)

    final_st = mgr.get_catalog_state()
    assert final_st["vocoder"]["installed"] is True
    assert any(b["id"] == "qixuan" for b in final_st["installed_banks"])
    # Verify pc_nsf_hifigan was downloaded BEFORE qixuan
    assert "pc_nsf_hifigan" in requested_urls[0]
    assert "Qixuan_v2.7.0_DiffSinger_OpenUtau.zip" in requested_urls[1]

    # Cancel download cleans up .part files
    gate = threading.Event()

    class _SlowResp:
        def __init__(self) -> None:
            self.headers = {"Content-Length": "1000000"}
            self.status = 200
            self._sent = 0

        def read(self, n: int = -1) -> bytes:
            if self._sent == 0:
                self._sent = 1
                gate.set()
                return b"PK\x03\x04" + b"\x00" * 1024
            time.sleep(0.05)
            return b"\x00" * 1024

        def __enter__(self) -> "_SlowResp":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    monkeypatch.setattr("app.audio.diffsinger_catalog._open_public_https", lambda *a, **k: _SlowResp())
    mgr.enqueue_downloads(["apollo"], use_mirrors=False)
    assert gate.wait(timeout=3.0)
    mgr.cancel_download("apollo")
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        st = mgr.get_catalog_state()
        if st["downloads"].get("apollo", {}).get("status") == "cancelled":
            break
        time.sleep(0.05)
    assert mgr.get_catalog_state()["downloads"]["apollo"]["status"] == "cancelled"
    assert list((vb_root / ".downloads").glob("apollo.*.part")) == []

    # Remote catalog refresh failure must silently keep built-in catalog
    def _failing_open(*args: Any, **kwargs: Any):
        raise OSError("network offline")

    monkeypatch.setattr("app.audio.diffsinger_catalog._open_public_https", _failing_open)
    refreshed = mgr.refresh_remote_catalog(use_mirrors=False)
    assert refreshed["refreshed"] is False
    assert len(refreshed["catalog"]) == len(BUILTIN_SINGER_CATALOG)


# ---------------------------------------------------------------------------
# 3. dsconfig.yaml + multi-language dsdict parsing and trilingual G2P
# ---------------------------------------------------------------------------

def test_dsconfig_and_trilingual_g2p_mapping(tmp_path: Path):
    engine = DiffSingerEngine()

    # Multilingual prefixed model (zh/, ja/, en/)
    multi_dir = _create_synthetic_diffsinger_bank(tmp_path / "multi_bank", prefixed=True)
    cfg = parse_bank_config(multi_dir, "multi_bank")
    assert cfg.sample_rate == 44100
    assert cfg.hop_size == 512
    assert cfg.languages_map["zh"] == 1
    assert cfg.languages_map["ja"] == 2
    assert cfg.languages_map["en"] == 3
    assert set(cfg.speaker_embeds.keys()) == {"soft", "power"}

    zh_notes = [
        NoteItem(id="z1", start_pos=0, length=480, key_number=64, lyric="你"),
        NoteItem(id="z2", start_pos=480, length=480, key_number=67, lyric="好"),
        NoteItem(id="z3", start_pos=960, length=480, key_number=69, lyric="-", is_slur=True),
        NoteItem(id="z4", start_pos=1440, length=480, key_number=67, lyric="绿"),
        NoteItem(id="z5", start_pos=1920, length=480, key_number=65, lyric="br"),
        NoteItem(id="z6", start_pos=2400, length=480, key_number=64, lyric=""),
    ]
    zh_phs = engine.resolve_bank_g2p(multi_dir, zh_notes, language="zh")
    assert zh_phs[0] == ["zh/n", "zh/i"]
    assert zh_phs[1] == ["zh/h", "zh/ao"]
    assert zh_phs[2] == ["zh/ao"]  # slur sustains previous vowel
    assert zh_phs[3] == ["zh/l", "zh/v"]
    assert zh_phs[4] == ["AP"]
    assert zh_phs[5] == ["zh/a"]

    ja_notes = [
        NoteItem(id="j1", start_pos=0, length=480, key_number=64, lyric="さ"),
        NoteItem(id="j2", start_pos=480, length=480, key_number=64, lyric="ク"),  # katakana
        NoteItem(id="j3", start_pos=960, length=480, key_number=67, lyric="ら"),
        NoteItem(id="j4", start_pos=1440, length=480, key_number=69, lyric="きょ"),
        NoteItem(id="j5", start_pos=1920, length=480, key_number=67, lyric="ん"),
    ]
    ja_phs = engine.resolve_bank_g2p(multi_dir, ja_notes, language="ja")
    assert ja_phs[0] == ["ja/s", "ja/a"]
    assert ja_phs[1] == ["ja/k", "ja/u"]
    assert ja_phs[2] == ["ja/r", "ja/a"]
    assert ja_phs[3] == ["ja/ky", "ja/o"]
    assert ja_phs[4] == ["ja/N"]

    en_notes = [
        NoteItem(id="e1", start_pos=0, length=480, key_number=64, lyric="Hello"),
        NoteItem(id="e2", start_pos=480, length=480, key_number=67, lyric="star"),
        NoteItem(id="e3", start_pos=960, length=480, key_number=69, lyric="???unmapped???"),
    ]
    en_phs = engine.resolve_bank_g2p(multi_dir, en_notes, language="en")
    assert en_phs[0] == ["en/hh", "en/eh", "en/l", "en/ow"]
    assert en_phs[1] == ["en/s", "en/t", "en/aa", "en/r"]
    assert len(en_phs[2]) >= 1  # Safe fallback, never crashes

    # Unprefixed monolingual model must also map cleanly without prefix errors
    mono_dir = _create_synthetic_diffsinger_bank(tmp_path / "mono_bank", prefixed=False)
    mono_phs = engine.resolve_bank_g2p(
        mono_dir,
        [NoteItem(id="m1", start_pos=0, length=480, key_number=64, lyric="か")],
        language="ja",
    )
    assert mono_phs[0] == ["k", "a"]


# ---------------------------------------------------------------------------
# 4. End-to-end real ONNX rendering, audio validation, tempo scaling & caches
# ---------------------------------------------------------------------------

def test_end_to_end_real_onnx_render_wav_and_caching(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    rt = get_onnx_runtime_info()
    assert rt["onnx_ready"] is True
    assert "CPUExecutionProvider" in rt["onnx_providers"]

    vb_root = tmp_path / "voicebanks"
    _install_synthetic_vocoder(vb_root, DEFAULT_VOCODER_ID)
    _create_synthetic_diffsinger_bank(vb_root / "singers" / "bank_rel", name="RelBank", dur_mode="rel")
    _create_synthetic_diffsinger_bank(vb_root / "singers" / "bank_abs", name="AbsBank", dur_mode="abs")
    _create_synthetic_diffsinger_bank(vb_root / "singers" / "bank_extra", name="ExtraBank", dur_mode="rel", with_pitch_and_variance=False)

    monkeypatch.setattr("app.audio.diffsinger_catalog.get_voicebanks_dir", lambda create=False: vb_root)

    engine = DiffSingerEngine()
    notes_zh = [
        NoteItem(id="n1", start_pos=0, length=480, key_number=60, lyric="你"),
        NoteItem(id="n2", start_pos=480, length=480, key_number=64, lyric="好"),
        NoteItem(id="n3", start_pos=960, length=480, key_number=67, lyric="-", is_slur=True),
    ]
    tempos_normal = [TempoPoint(position=0, bpm=120.0)]

    # Render full pipeline (linguistic + rel dur + pitch + variance + acoustic + pc_nsf_hifigan)
    wav1 = engine.render_notes_to_wav(
        bank_id="bank_rel",
        notes=notes_zh,
        tempos=tempos_normal,
        speaker="soft",
        language="zh",
        ticks_per_beat=480,
        fast_preview=False,
    )
    assert wav1[:4] == b"RIFF"
    with wave.open(io.BytesIO(wav1), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 44100
        n_frames = wf.getnframes()
        raw_pcm = wf.readframes(n_frames)
    assert n_frames > 44100  # 1.5s notes + tail-out (lead-in trimmed to start at t=0s)
    # 1.5s notes (~66150 samples) + anticipated onset (~3072 samples) + 14 tail-out frames (~7168 samples)
    assert 66000 <= n_frames <= 78000
    samples = struct.unpack(f"<{n_frames}h", raw_pcm)
    assert max(abs(x) for x in samples) > 1000  # Non-silent real waveform

    # Identical request must hit LRU WAV cache byte-for-byte
    wav1_cached = engine.render_notes_to_wav(
        bank_id="bank_rel",
        notes=notes_zh,
        tempos=tempos_normal,
        speaker="soft",
        language="zh",
        ticks_per_beat=480,
        fast_preview=False,
    )
    assert wav1_cached is wav1

    # Fast preview mode and abs-duration mode bank
    wav_abs = engine.render_notes_to_wav(
        bank_id="bank_abs",
        notes=[
            NoteItem(id="e1", start_pos=0, length=480, key_number=64, lyric="hello"),
            NoteItem(id="e2", start_pos=480, length=480, key_number=69, lyric="star"),
        ],
        tempos=tempos_normal,
        speaker="power",
        language="en",
        ticks_per_beat=480,
        fast_preview=True,
    )
    assert wav_abs[:4] == b"RIFF"

    # Faster tempo curve produces noticeably shorter audio
    wav_fast_tempo = engine.render_notes_to_wav(
        bank_id="bank_rel",
        notes=notes_zh,
        tempos=[TempoPoint(position=0, bpm=240.0)],
        speaker="soft",
        language="zh",
        ticks_per_beat=480,
        fast_preview=True,
    )
    assert len(wav_fast_tempo) < len(wav1) * 0.72

    # Session cache LRU ceiling must stay <= 2 voicebanks after loading a 3rd bank
    wav_extra = engine.render_notes_to_wav(
        bank_id="bank_extra",
        notes=[NoteItem(id="j1", start_pos=0, length=480, key_number=64, lyric="さ")],
        tempos=tempos_normal,
        language="ja",
    )
    assert wav_extra[:4] == b"RIFF"
    assert len(engine._bank_cache) <= 2

    # Evicting a bank clears its session & WAV cache cleanly
    engine.evict_bank("bank_extra")
    assert "bank_extra" not in engine._bank_cache

    # Non-existent bank raises FileNotFoundError
    with pytest.raises(FileNotFoundError):
        engine.render_notes_to_wav(
            bank_id="missing_bank",
            notes=notes_zh,
            tempos=tempos_normal,
            language="zh",
        )


# ---------------------------------------------------------------------------
# 5. Security audit regression tests (nested zip quotas, YAML bombs, consensus,
#    generation eviction, active stream close, hard-linked ZIP, provider filter)
# ---------------------------------------------------------------------------

def test_nested_archive_shared_entry_quota_and_archive_limit(tmp_path: Path):
    from app.audio.diffsinger_catalog import _extract_archive_with_nesting

    # Verify safe_extract_zip returns (extracted_bytes, entry_count)
    simple_zip = tmp_path / "simple.zip"
    with zipfile.ZipFile(simple_zip, "w") as zf:
        zf.writestr("a.txt", "hello")
        zf.writestr("b.txt", "world")
    nbytes, nentries = safe_extract_zip(simple_zip, tmp_path / "out_simple")
    assert nbytes == 10
    assert nentries == 2

    # 1. Shared 0-byte entry quota across nested zips must block entry bomb
    outer_entries_bomb = tmp_path / "entries_bomb.zip"
    with zipfile.ZipFile(outer_entries_bomb, "w") as outer:
        for i in range(3):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as inner:
                for j in range(5):
                    inner.writestr(f"empty_{j}.txt", b"")
            outer.writestr(f"part_{i}.zip", buf.getvalue())
    with pytest.raises(ValueError, match="文件数量超过安全上限"):
        _extract_archive_with_nesting(
            outer_entries_bomb,
            tmp_path / "stage_entries",
            kind="singer",
            max_entries=10,
        )

    # 2. Nested archive count ceiling (<= 16)
    outer_many = tmp_path / "many_nested.zip"
    with zipfile.ZipFile(outer_many, "w") as outer:
        for i in range(18):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as inner:
                inner.writestr("x.txt", "x")
            outer.writestr(f"nest_{i:02d}.zip", buf.getvalue())
    with pytest.raises(ValueError, match="嵌套压缩包数量超过安全上限"):
        _extract_archive_with_nesting(
            outer_many,
            tmp_path / "stage_many",
            kind="singer",
            max_nested_archives=16,
        )


def test_yaml_alias_bomb_config_clamping_bounded_reads_and_note_truncation(tmp_path: Path):
    from app.audio.diffsinger_catalog import _read_yaml_safe

    # 1. YAML Billion Laughs alias bomb must be rejected by both catalog and engine loaders
    bomb_yaml = tmp_path / "bomb.yaml"
    bomb_yaml.write_text(
        "a: &a [lol, lol, lol, lol]\n"
        "b: &b [*a, *a, *a, *a]\n"
        "c: [*b, *b]\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="YAML aliases are forbidden"):
        _read_yaml_safe(bomb_yaml)

    bomb_bank = tmp_path / "bomb_bank"
    bomb_bank.mkdir()
    (bomb_bank / "dsconfig.yaml").write_text(bomb_yaml.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(ValueError, match="YAML aliases are forbidden"):
        parse_bank_config(bomb_bank, "bomb_bank")

    # 2. Extreme / malformed dsconfig.yaml values clamp safely without crashing or spinning
    bad_cfg_bank = tmp_path / "clamped_bank"
    bad_cfg_bank.mkdir()
    (bad_cfg_bank / "dsconfig.yaml").write_text(
        "sample_rate: not_a_number\n"
        "hop_size: 99999999\n"
        "num_mel_bins: -50\n"
        "hidden_size: true\n"
        "k_step: 1000000000\n"
        "max_depth: 5000.0\n",
        encoding="utf-8",
    )
    # Oversized .npy (> 256 KiB) must be ignored safely
    huge_npy = bad_cfg_bank / "huge.npy"
    np.save(huge_npy, np.zeros((80000,), dtype=np.float32))
    assert huge_npy.stat().st_size > 256 * 1024

    # Oversized phonemes.txt (> 2 MiB) must be skipped by bounded read
    (bad_cfg_bank / "phonemes.txt").write_bytes(b"a\n" * (1_100_000))
    cfg = parse_bank_config(bad_cfg_bank, "clamped_bank")
    assert cfg.sample_rate == 44100
    assert cfg.hop_size == 4096
    assert cfg.num_mel_bins == 16
    assert cfg.hidden_size == 256
    assert cfg.k_step == 10000
    assert cfg.max_depth == 1.0
    assert "huge" not in cfg.speaker_embeds
    assert cfg.phoneme_to_id == {}

    # 3. Overlong lyric & explicit_phoneme are safely truncated to <= 128 chars
    from app.audio.diffsinger_engine import resolve_note_phonemes

    normal_dir = _create_synthetic_diffsinger_bank(tmp_path / "trunc_bank", prefixed=True)
    normal_cfg = parse_bank_config(normal_dir, "trunc_bank")
    phs_lyric, _ = resolve_note_phonemes(
        "a" * 4000,
        language="en",
        is_slur=False,
        explicit_phoneme=None,
        last_vowel_token=("en/aa", normal_cfg.phoneme_to_id["en/aa"]),
        config=normal_cfg,
    )
    assert 1 <= len(phs_lyric) <= 128

    phs_explicit, _ = resolve_note_phonemes(
        "hello",
        language="en",
        is_slur=False,
        explicit_phoneme=("aa " * 500),
        last_vowel_token=("en/aa", normal_cfg.phoneme_to_id["en/aa"]),
        config=normal_cfg,
    )
    assert 1 <= len(phs_explicit) <= 64


def test_remote_catalog_canonical_origin_whitelist_and_mirror_consensus(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from app.audio.diffsinger_catalog import _validate_remote_catalog_payload

    valid_singer = {
        "id": "demo_bank",
        "name": "Demo Bank",
        "author": "Author",
        "languages": ["zh"],
        "primary_language": "zh",
        "voice_style": "Clear",
        "size_bytes": 123456,
        "version": "1.0.0",
        "license_summary": "MIT",
        "homepage": "https://github.com/org/demo",
        "download_url": "https://github.com/org/demo/releases/download/v1.0.0/demo.zip",
        "mirror_kind": "github",
        "requires_vocoder": True,
    }

    # Mirror host inside remote catalog download_url must be strictly rejected
    bad_mirror_singer = dict(
        valid_singer,
        download_url="https://hk.gh-proxy.org/https://github.com/org/demo/releases/download/v1.0.0/demo.zip",
    )
    with pytest.raises(ValueError, match="官方源站白名单"):
        _validate_remote_catalog_payload({"singers": [bad_mirror_singer]})

    # Vocoder with mirror host or non-https homepage must be dropped
    singers_ok, vocoders_filtered = _validate_remote_catalog_payload(
        {
            "singers": [valid_singer],
            "vocoders": [
                {
                    "id": "bad_voc1",
                    "name": "Bad1",
                    "size_bytes": 1000,
                    "download_url": "https://hk.gh-proxy.org/https://github.com/openvpi/vocoders/releases/download/x/y.zip",
                    "homepage": "https://github.com/openvpi/vocoders",
                },
                {
                    "id": "bad_voc2",
                    "name": "Bad2",
                    "size_bytes": 1000,
                    "download_url": "https://github.com/openvpi/vocoders/releases/download/x/y.zip",
                    "homepage": "http://insecure.example.com",
                },
            ],
        }
    )
    assert len(singers_ok) == 1
    assert vocoders_filtered is None

    vb_root = tmp_path / "vb_consensus"
    monkeypatch.setattr("app.audio.diffsinger_catalog.get_voicebanks_dir", lambda create=False: vb_root)

    class _JsonResp:
        def __init__(self, text: str) -> None:
            self._bio = io.BytesIO(text.encode("utf-8"))
            self.status = 200
            self.headers = {}

        def read(self, n: int = -1) -> bytes:
            return self._bio.read(n)

        def __enter__(self) -> "_JsonResp":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    # Only 1 mirror succeeds -> no consensus -> built-in catalog preserved
    mgr1 = VoicebankManager()

    def _one_mirror_only(url: str, *, timeout: float = 12.0, allow_any_public_cdn: bool = False):
        if "hk.gh-proxy.org" in url:
            return _JsonResp(json.dumps({"singers": [valid_singer]}))
        raise OSError("blocked")

    monkeypatch.setattr("app.audio.diffsinger_catalog._open_public_https", _one_mirror_only)
    st_no_consensus = mgr1.refresh_remote_catalog(use_mirrors=True)
    assert st_no_consensus["refreshed"] is False
    assert len(st_no_consensus["catalog"]) == len(BUILTIN_SINGER_CATALOG)

    # Two distinct apex-domain mirrors agree on identical canonical payload -> accepted
    mgr2 = VoicebankManager()

    def _two_mirrors_agree(url: str, *, timeout: float = 12.0, allow_any_public_cdn: bool = False):
        if "hk.gh-proxy.org" in url:
            return _JsonResp(json.dumps({"singers": [valid_singer]}, sort_keys=False))
        if "ghproxy.icu" in url:
            return _JsonResp(json.dumps({"singers": [valid_singer]}, sort_keys=True))
        raise OSError("direct blocked")

    monkeypatch.setattr("app.audio.diffsinger_catalog._open_public_https", _two_mirrors_agree)
    st_consensus = mgr2.refresh_remote_catalog(use_mirrors=True)
    assert st_consensus["refreshed"] is True
    assert st_consensus["catalog_source"] == "remote_mirrors"
    assert [c["id"] for c in st_consensus["catalog"]] == ["demo_bank"]


def test_local_vocoder_eviction_generation_guard_hardlink_import_and_cancel_close(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    vb_root = tmp_path / "vb_conc"
    monkeypatch.setattr(
        "app.audio.diffsinger_catalog.get_voicebanks_dir",
        lambda create=False: (vb_root.mkdir(parents=True, exist_ok=True) or vb_root) if create else vb_root,
    )

    # Create a singer with a local bundled dsvocoder/
    bank_dir = _create_synthetic_diffsinger_bank(vb_root / "singers" / "local_voc_bank", name="LocalVocBank")
    local_voc = bank_dir / "dsvocoder"
    local_voc.mkdir()
    (local_voc / "vocoder.yaml").write_text("model: model.onnx\nsample_rate: 44100\nhop_size: 512\n", encoding="utf-8")
    (local_voc / "model.onnx").write_bytes(_build_vocoder_onnx())

    engine = DiffSingerEngine()
    mgr = VoicebankManager()
    evict_order: list[str] = []

    def _tracked_evict(bid: str) -> None:
        evict_order.append(f"evict:{bid}:exists={(vb_root / 'singers' / bid).exists()}")
        engine.evict_bank(bid)

    mgr.set_bank_changed_callback(_tracked_evict)
    notes = [NoteItem(id="n1", start_pos=0, length=480, key_number=64, lyric="你")]
    tempos = [TempoPoint(position=0, bpm=120.0)]

    wav = engine.render_notes_to_wav("local_voc_bank", notes, tempos, language="zh")
    assert wav[:4] == b"RIFF"
    assert "local_voc_bank" in engine._bank_cache
    assert "local:local_voc_bank" in engine._vocoder_cache

    # Uninstall must call evict BEFORE deleting files and clear both bank & local vocoder caches
    assert mgr.uninstall_bank("local_voc_bank") is True
    assert evict_order[0] == "evict:local_voc_bank:exists=True"
    assert "local_voc_bank" not in engine._bank_cache
    assert "local:local_voc_bank" not in engine._vocoder_cache
    assert engine._bank_gen["local_voc_bank"] >= 1
    assert engine._vocoder_gen["local:local_voc_bank"] >= 1

    # Stale render evicted mid-flight must NOT populate _wav_cache
    _create_synthetic_diffsinger_bank(vb_root / "singers" / "race_bank", name="RaceBank")
    _install_synthetic_vocoder(vb_root, DEFAULT_VOCODER_ID)
    orig_voc_infer = engine._run_vocoder_inference

    def _evicting_voc_infer(loaded_voc: Any, mel: Any, f0_hz: Any) -> Any:
        engine.evict_bank("race_bank")
        return orig_voc_infer(loaded_voc, mel, f0_hz)

    monkeypatch.setattr(engine, "_run_vocoder_inference", _evicting_voc_infer)
    wav_race = engine.render_notes_to_wav("race_bank", notes, tempos, language="zh")
    assert wav_race[:4] == b"RIFF"
    assert len(engine._wav_cache) == 0

    # Hard-linked local ZIP archive (st_nlink > 1) must be accepted by import_local_bank
    src_bank = _create_synthetic_diffsinger_bank(tmp_path / "hl_src", name="HardLinkBank")
    zip1 = tmp_path / "hl_bank.zip"
    with zipfile.ZipFile(zip1, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in src_bank.rglob("*"):
            if f.is_file():
                zf.write(f, f"HardLinkBank/{f.relative_to(src_bank).as_posix()}")
    zip2 = tmp_path / "hl_bank_link.zip"
    import os
    os.link(zip1, zip2)
    assert zip2.lstat().st_nlink >= 2
    imported = mgr.import_local_bank(zip2)
    assert imported["name"] == "HardLinkBank"

    # cancel_download must close active HTTP response stream immediately
    started = threading.Event()
    closed = threading.Event()

    class _BlockingResp:
        def __init__(self) -> None:
            self.headers = {"Content-Length": "1000000"}
            self.status = 200
            self.closed = False

        def read(self, n: int = -1) -> bytes:
            started.set()
            closed.wait(timeout=3.0)
            raise OSError("stream closed")

        def close(self) -> None:
            self.closed = True
            closed.set()

        def __enter__(self) -> "_BlockingResp":
            return self

        def __exit__(self, *args: Any) -> None:
            self.close()

    resp_obj = _BlockingResp()
    monkeypatch.setattr("app.audio.diffsinger_catalog._open_public_https", lambda *a, **k: resp_obj)
    mgr.enqueue_downloads(["apollo"], use_mirrors=False)
    assert started.wait(timeout=3.0)
    mgr.cancel_download("apollo")
    assert closed.wait(timeout=2.0)
    assert resp_obj.closed is True


def test_onnx_provider_filtering_excludes_azure_and_prefers_dml(monkeypatch: pytest.MonkeyPatch):
    import onnxruntime as ort

    monkeypatch.setattr(ort, "get_available_providers", lambda: ["AzureExecutionProvider", "CPUExecutionProvider"])
    rt1 = get_onnx_runtime_info()
    assert rt1["onnx_providers"] == ["CPUExecutionProvider"]
    assert "AzureExecutionProvider" not in rt1["onnx_providers"]

    mgr = VoicebankManager()
    st1 = mgr.get_catalog_state()
    assert st1["onnx_providers"] == ["CPUExecutionProvider"]

    monkeypatch.setattr(
        ort,
        "get_available_providers",
        lambda: ["AzureExecutionProvider", "CPUExecutionProvider", "DmlExecutionProvider"],
    )
    rt2 = get_onnx_runtime_info()
    assert rt2["onnx_providers"] == ["DmlExecutionProvider", "CPUExecutionProvider"]
    st2 = mgr.get_catalog_state()
    assert st2["onnx_providers"] == ["DmlExecutionProvider", "CPUExecutionProvider"]


# ---------------------------------------------------------------------------
# 6. OpenUtau DiffSinger spec alignment tests (all 7 core fixes + 5-stage E2E)
# ---------------------------------------------------------------------------

def _build_ph_dur_linguistic_onnx(hidden_size: int = 12) -> bytes:
    """Build a realistic predict_dur=False linguistic.onnx that consumes tokens, languages, ph_dur, spk_embed."""
    init_axis2 = _onnx_tensor_proto("pdl_axis2", np.array([2], dtype=np.int64))
    init_proj = _onnx_tensor_proto(
        "pdl_proj",
        np.linspace(0.05, 0.25, hidden_size, dtype=np.float32).reshape(1, 1, hidden_size),
    )
    init_zero = _onnx_tensor_proto("pdl_zero_i64", np.array(0, dtype=np.int64))
    nodes = [
        _onnx_node("Cast", ["tokens"], ["tok_f"], "cast_tok", [_onnx_attr_int("to", 1)]),
        _onnx_node("Cast", ["ph_dur"], ["dur_f"], "cast_dur", [_onnx_attr_int("to", 1)]),
        _onnx_node("Add", ["tok_f", "dur_f"], ["tok_dur"], "add_tok_dur"),
        _onnx_node("Unsqueeze", ["tok_dur", "pdl_axis2"], ["tok_3d"], "unsq_tok"),
        _onnx_node("Mul", ["tok_3d", "pdl_proj"], ["encoder_out"], "proj_mul"),
        _onnx_node("Equal", ["tokens", "pdl_zero_i64"], ["x_masks"], "eq_mask"),
    ]
    return _onnx_model(
        "linguistic_predict_dur_false",
        nodes=nodes,
        inputs=[
            _onnx_value_info("tokens", 7, [1, "P"]),
            _onnx_value_info("languages", 7, [1, "P"]),
            _onnx_value_info("ph_dur", 7, [1, "P"]),
        ],
        outputs=[
            _onnx_value_info("encoder_out", 1, [1, "P", hidden_size]),
            _onnx_value_info("x_masks", 9, [1, "P"]),
        ],
        initializers=[init_axis2, init_proj, init_zero],
    )


def _build_modular_pitch_onnx(
    *,
    hidden_size: int = 8,
    output_mode: str = "residual",  # "residual" (+0.25) or "absolute" (65.0)
    use_continuous_acceleration: bool = True,
) -> bytes:
    init_zero = _onnx_tensor_proto("mp_zero", np.array(0.0, dtype=np.float32))
    if output_mode == "residual":
        init_val = _onnx_tensor_proto("mp_val", np.array(0.25, dtype=np.float32))
        nodes = [
            _onnx_node("Mul", ["pitch", "mp_zero"], ["p_zeroed"], "zero_p"),
            _onnx_node("Add", ["p_zeroed", "mp_val"], ["pitch_pred"], "const_res"),
        ]
    else:
        init_val = _onnx_tensor_proto("mp_val", np.array(65.0, dtype=np.float32))
        nodes = [
            _onnx_node("Mul", ["pitch", "mp_zero"], ["p_zeroed"], "zero_p"),
            _onnx_node("Add", ["p_zeroed", "mp_val"], ["pitch_pred"], "const_abs"),
        ]
    inputs = [
        _onnx_value_info("encoder_out", 1, [1, "P", hidden_size]),
        _onnx_value_info("x_masks", 9, [1, "P"]),
        _onnx_value_info("ph_dur", 7, [1, "P"]),
        _onnx_value_info("note_midi", 1, [1, "N"]),
        _onnx_value_info("note_rest", 9, [1, "N"]),
        _onnx_value_info("note_dur", 7, [1, "N"]),
        _onnx_value_info("pitch", 1, [1, "T"]),
        _onnx_value_info("expr", 1, [1, "T"]),
        _onnx_value_info("retake", 9, [1, "T"]),
        _onnx_value_info("spk_embed", 1, [1, "T", hidden_size]),
    ]
    if use_continuous_acceleration:
        inputs.append(_onnx_value_info("steps", 7, []))
    else:
        inputs.append(_onnx_value_info("speedup", 7, []))
    return _onnx_model(
        "modular_pitch",
        nodes=nodes,
        inputs=inputs,
        outputs=[_onnx_value_info("pitch_pred", 1, [1, "T"])],
        initializers=[init_zero, init_val],
    )


def _build_modular_variance_onnx(
    *,
    hidden_size: int = 10,
    use_continuous_acceleration: bool = False,
    with_depth: bool = True,
    energy_val: float = -18.0,
    breathiness_val: float = -45.0,
    voicing_val: float | None = -16.0,
    tension_val: float = 1.5,
) -> bytes:
    init_zero = _onnx_tensor_proto("mv_zero", np.array(0.0, dtype=np.float32))
    init_e = _onnx_tensor_proto("mv_e", np.array(energy_val, dtype=np.float32))
    init_b = _onnx_tensor_proto("mv_b", np.array(breathiness_val, dtype=np.float32))
    init_t = _onnx_tensor_proto("mv_t", np.array(tension_val, dtype=np.float32))
    inits = [init_zero, init_e, init_b, init_t]
    nodes = [
        _onnx_node("Mul", ["pitch", "mv_zero"], ["v_base"], "mv_base"),
        _onnx_node("Add", ["v_base", "mv_e"], ["energy_pred"], "mv_add_e"),
        _onnx_node("Add", ["v_base", "mv_b"], ["breathiness_pred"], "mv_add_b"),
        _onnx_node("Add", ["v_base", "mv_t"], ["tension_pred"], "mv_add_t"),
    ]
    outputs = [
        _onnx_value_info("energy_pred", 1, [1, "T"]),
        _onnx_value_info("breathiness_pred", 1, [1, "T"]),
        _onnx_value_info("tension_pred", 1, [1, "T"]),
    ]
    channels = 3
    if voicing_val is not None:
        inits.append(_onnx_tensor_proto("mv_v", np.array(voicing_val, dtype=np.float32)))
        nodes.append(_onnx_node("Add", ["v_base", "mv_v"], ["voicing_pred"], "mv_add_v"))
        outputs.append(_onnx_value_info("voicing_pred", 1, [1, "T"]))
        channels = 4

    inputs = [
        _onnx_value_info("encoder_out", 1, [1, "P", hidden_size]),
        _onnx_value_info("x_masks", 9, [1, "P"]),
        _onnx_value_info("ph_dur", 7, [1, "P"]),
        _onnx_value_info("pitch", 1, [1, "T"]),
        _onnx_value_info("retake", 9, [1, "T", channels]),
        _onnx_value_info("spk_embed", 1, [1, "T", hidden_size]),
    ]
    if use_continuous_acceleration:
        inputs.append(_onnx_value_info("steps", 7, []))
        if with_depth:
            inputs.append(_onnx_value_info("depth", 1, []))
    else:
        inputs.append(_onnx_value_info("speedup", 7, []))
        if with_depth:
            inputs.append(_onnx_value_info("depth", 7, []))

    return _onnx_model(
        "modular_variance",
        nodes=nodes,
        inputs=inputs,
        outputs=outputs,
        initializers=inits,
    )


def _wrap_session_capture(sess: Any, store: list[dict[str, Any]]) -> Any:
    """Wrap an ONNX InferenceSession so every run() call records its input feed dict."""
    class _SpySession:
        def __init__(self, inner: Any) -> None:
            self._inner = inner

        def get_inputs(self) -> Any:
            return self._inner.get_inputs()

        def get_outputs(self) -> Any:
            return self._inner.get_outputs()

        def run(self, out_names: Any, feed: dict[str, Any]) -> Any:
            store.append({k: np.array(v, copy=True) for k, v in feed.items()})
            return self._inner.run(out_names, feed)

    return _SpySession(sess)


def test_mel_base_default_10_and_exact_log_conversion(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    vb_root = tmp_path / "vb_mel"
    monkeypatch.setattr("app.audio.diffsinger_catalog.get_voicebanks_dir", lambda create=False: vb_root)

    # Bank omitting mel_base must default to "10"
    bank10 = _create_synthetic_diffsinger_bank(vb_root / "singers" / "bank_mel10", name="Mel10", with_pitch_and_variance=False)
    cfg10 = parse_bank_config(bank10, "bank_mel10")
    assert cfg10.mel_base == "10"

    # Bank with explicit mel_base: e
    bank_e = _create_synthetic_diffsinger_bank(vb_root / "singers" / "bank_mele", name="MelE", with_pitch_and_variance=False)
    (bank_e / "dsconfig.yaml").write_text(
        (bank_e / "dsconfig.yaml").read_text(encoding="utf-8") + "mel_base: e\n",
        encoding="utf-8",
    )
    cfg_e = parse_bank_config(bank_e, "bank_mele")
    assert cfg_e.mel_base == "e"

    # Vocoder omitting mel_base must also default to "10"
    vdir_default = vb_root / "vocoders" / DEFAULT_VOCODER_ID
    vdir_default.mkdir(parents=True, exist_ok=True)
    (vdir_default / "vocoder.yaml").write_text(
        "name: pc_nsf_hifigan\nmodel: model.onnx\nsample_rate: 44100\nhop_size: 512\nnum_mel_bins: 128\n",
        encoding="utf-8",
    )
    (vdir_default / "model.onnx").write_bytes(_build_vocoder_onnx())

    engine = DiffSingerEngine()
    loaded_voc, _ = engine._get_or_load_vocoder(cfg10)
    assert loaded_voc.mel_base == "10"

    notes = [NoteItem(id="n1", start_pos=0, length=480, key_number=64, lyric="你")]
    tempos = [TempoPoint(position=0, bpm=120.0)]

    # 1. Both default "10": no conversion scaling
    raw_mels: list[np.ndarray] = []
    voc_mels: list[np.ndarray] = []
    orig_bank_infer = engine._run_bank_inference
    orig_voc_infer = engine._run_vocoder_inference

    def _spy_bank(*args: Any, **kwargs: Any) -> Any:
        mel, f0, sp_lead = orig_bank_infer(*args, **kwargs)
        raw_mels.append(mel.copy())
        return mel, f0, sp_lead

    def _spy_voc(loaded_vocoder: Any, mel: Any, f0_hz: Any) -> Any:
        voc_mels.append(mel.copy())
        return orig_voc_infer(loaded_vocoder, mel, f0_hz)

    monkeypatch.setattr(engine, "_run_bank_inference", _spy_bank)
    monkeypatch.setattr(engine, "_run_vocoder_inference", _spy_voc)

    engine.render_notes_to_wav("bank_mel10", notes, tempos, language="zh")
    assert np.allclose(voc_mels[-1], raw_mels[-1], rtol=1e-6)

    # 2. Acoustic "e" -> Vocoder "10": multiply by exact 0.43429448
    engine.render_notes_to_wav("bank_mele", notes, tempos, language="zh")
    assert np.allclose(voc_mels[-1], raw_mels[-1] * np.float32(0.43429448), rtol=1e-5)

    # 3. Acoustic "10" -> Vocoder "e": multiply by exact 2.3025851
    (vdir_default / "vocoder.yaml").write_text(
        "name: pc_nsf_hifigan\nmodel: model.onnx\nsample_rate: 44100\nhop_size: 512\nnum_mel_bins: 128\nmel_base: e\n",
        encoding="utf-8",
    )
    engine.clear_caches()
    engine.render_notes_to_wav("bank_mel10", notes, tempos, language="zh")
    assert np.allclose(voc_mels[-1], raw_mels[-1] * np.float32(2.3025851), rtol=1e-5)


def test_dsdict_scan_priority_symbols_and_catalog_language_discovery(tmp_path: Path):
    from app.audio.diffsinger_catalog import _discover_bank_languages

    bank_dir = tmp_path / "modular_dict_bank"
    for sub in (bank_dir, bank_dir / "dsdur", bank_dir / "dsmain", bank_dir / "dspitch", bank_dir / "dsvariance"):
        sub.mkdir(parents=True, exist_ok=True)

    (bank_dir / "phonemes.txt").write_text("SP\nAP\nn\ni\nh\nao\ny\na\nk\ne\n", encoding="utf-8")
    (bank_dir / "dsconfig.yaml").write_text("phonemes: phonemes.txt\n", encoding="utf-8")

    # Priority 1: dsdur/dsdict-zh.yaml beats root/dsdict-zh.yaml
    (bank_dir / "dsdur" / "dsdict-zh.yaml").write_text(
        "entries:\n"
        "  - grapheme: ni\n    phonemes: [n, i]\n"
        "  - grapheme: override_test\n    phonemes: [h, ao]\n"
        "symbols:\n"
        "  - symbol: i\n    type: vowel\n"
        "  - symbol: y\n    type: glide\n"
        "  - symbol: n\n    type: nasal\n",
        encoding="utf-8",
    )
    # Priority 2: root/dsdict-zh.yaml (lower than dsdur/dsdict-zh.yaml)
    (bank_dir / "dsdict-zh.yaml").write_text(
        "entries:\n"
        "  - grapheme: override_test\n    phonemes: [n, a]\n"
        "  - grapheme: root_only\n    phonemes: [k, e]\n"
        "symbols:\n"
        "  - symbol: y\n    type: vowel\n",  # must NOT overwrite higher-priority glide!
        encoding="utf-8",
    )
    # Priority 3 vs 4: dsdur/dsdict.yaml beats root/dsdict.yaml
    (bank_dir / "dsdur" / "dsdict.yaml").write_text(
        "entries:\n"
        "  - grapheme: def_key\n    phonemes: [h, a]\n",
        encoding="utf-8",
    )
    (bank_dir / "dsdict.yaml").write_text(
        "entries:\n"
        "  - grapheme: def_key\n    phonemes: [k, a]\n"
        "  - grapheme: root_def\n    phonemes: [n, a]\n",
        encoding="utf-8",
    )
    # Lower priority subdirs: dsmain, dspitch, dsvariance
    (bank_dir / "dsmain" / "dsdict-ja.yaml").write_text(
        "entries:\n"
        "  - grapheme: か\n    phonemes: [k, a]\n",
        encoding="utf-8",
    )
    (bank_dir / "dspitch" / "dsdict-en.yaml").write_text(
        "entries:\n"
        "  - grapheme: key\n    phonemes: [k, i]\n",
        encoding="utf-8",
    )
    (bank_dir / "dsvariance" / "dsdict.yaml").write_text(
        "entries:\n"
        "  - grapheme: var_only\n    phonemes: [n, e]\n",
        encoding="utf-8",
    )

    cfg = parse_bank_config(bank_dir, "modular_dict_bank")
    assert cfg.dsdicts["zh"]["override_test"] == ["h", "ao"]
    assert cfg.dsdicts["zh"]["root_only"] == ["k", "e"]
    assert cfg.dsdicts["default"]["def_key"] == ["h", "a"]
    assert cfg.dsdicts["default"]["root_def"] == ["n", "a"]
    assert cfg.dsdicts["default"]["var_only"] == ["n", "e"]
    assert cfg.dsdicts["ja"]["か"] == ["k", "a"]
    assert cfg.dsdicts["en"]["key"] == ["k", "i"]
    assert "i" in cfg.vowel_symbols
    assert "y" in cfg.glide_symbols
    assert "y" not in cfg.vowel_symbols
    assert cfg.symbol_types["n"] == "nasal"
    assert cfg.symbol_types["y"] == "glide"

    # Catalog language discovery must detect zh from dsdur/dsdict-zh.yaml and ja from dsmain/dsdict-ja.yaml
    cat_bank = tmp_path / "cat_lang_bank"
    (cat_bank / "dsdur").mkdir(parents=True)
    (cat_bank / "dsmain").mkdir(parents=True)
    (cat_bank / "phonemes.txt").write_text("SP\na\ni\n", encoding="utf-8")
    (cat_bank / "dsdur" / "dsdict-zh.yaml").write_text("entries: []\n", encoding="utf-8")
    (cat_bank / "dsmain" / "dsdict-ja.yaml").write_text("entries: []\n", encoding="utf-8")
    discovered = _discover_bank_languages(cat_bank)
    assert discovered == ["zh", "ja"]


def test_four_submodule_isolation_and_config_priority(tmp_path: Path):
    bank = tmp_path / "iso_bank"
    for sub in (bank, bank / "dsmain", bank / "dsdur", bank / "dspitch", bank / "dsvariance"):
        sub.mkdir(parents=True, exist_ok=True)

    # root/dsconfig.yaml MUST take priority over dsmain/dsconfig.yaml
    (bank / "dsconfig.yaml").write_text(
        "acoustic: dsmain/acoustic.onnx\n"
        "phonemes: dsmain/phonemes.txt\n"
        "languages: dsmain/languages.json\n"
        "hidden_size: 16\n"
        "sample_rate: 44100\n"
        "hop_size: 512\n"
        "use_continuous_acceleration: false\n"
        "use_variable_depth: true\n"
        "max_depth: 600\n"
        "use_lang_id: true\n"
        "speakers:\n"
        "  - dsmain/singer_a\n",
        encoding="utf-8",
    )
    (bank / "dsmain" / "dsconfig.yaml").write_text(
        "hidden_size: 999\nhop_size: 1024\n",
        encoding="utf-8",
    )
    (bank / "dsmain" / "phonemes.txt").write_text("SP\nzh/n\nzh/i\n", encoding="utf-8")
    (bank / "dsmain" / "languages.json").write_text(json.dumps({"zh": 11}), encoding="utf-8")
    (bank / "dsmain" / "singer_a.emb").write_bytes(np.full((16,), 1.0, dtype="<f4").tobytes())

    (bank / "dsdur" / "dsconfig.yaml").write_text(
        "phonemes: phonemes.txt\n"
        "languages: languages.json\n"
        "hidden_size: 12\n"
        "sample_rate: 44100\n"
        "hop_size: 512\n"
        "dur_type: abs\n"
        "predict_dur: true\n"
        "use_lang_id: true\n"
        "speakers: [singer_a]\n",
        encoding="utf-8",
    )
    (bank / "dsdur" / "phonemes.txt").write_text("SP\nAP\nzh/i\nzh/n\n", encoding="utf-8")
    (bank / "dsdur" / "languages.json").write_text(json.dumps({"zh": 21}), encoding="utf-8")
    (bank / "dsdur" / "singer_a.emb").write_bytes(np.full((12,), 2.0, dtype="<f4").tobytes())

    # dspitch has NO .emb -> must NOT inherit dsmain's .emb!
    (bank / "dspitch" / "dsconfig.yaml").write_text(
        "phonemes: phonemes.txt\n"
        "languages: languages.json\n"
        "hidden_size: 8\n"
        "sample_rate: 44100\n"
        "hop_size: 512\n"
        "predict_dur: false\n"
        "use_expr: true\n"
        "use_note_rest: true\n"
        "use_continuous_acceleration: true\n"
        "max_depth: 0.75\n",
        encoding="utf-8",
    )
    (bank / "dspitch" / "phonemes.txt").write_text("SP\nzh/n 7\nzh/i 9\n", encoding="utf-8")
    (bank / "dspitch" / "languages.json").write_text(json.dumps({"zh": 31}), encoding="utf-8")

    (bank / "dsvariance" / "dsconfig.yaml").write_text(
        "phonemes: phonemes.txt\n"
        "languages: languages.json\n"
        "hidden_size: 10\n"
        "sample_rate: 44100\n"
        "hop_size: 256\n"
        "predict_dur: false\n"
        "predict_energy: true\n"
        "predict_breathiness: true\n"
        "predict_voicing: false\n"
        "predict_tension: true\n"
        "use_continuous_acceleration: false\n"
        "max_depth: 500\n"
        "speakers: [singer_a]\n",
        encoding="utf-8",
    )
    (bank / "dsvariance" / "phonemes.txt").write_text("SP\nzh/n 14\nzh/i 15\n", encoding="utf-8")
    (bank / "dsvariance" / "languages.json").write_text(json.dumps({"zh": 41}), encoding="utf-8")
    (bank / "dsvariance" / "singer_a.emb").write_bytes(np.full((10,), 4.0, dtype="<f4").tobytes())

    cfg = parse_bank_config(bank, "iso_bank")
    assert cfg.main_config is not None and cfg.dur_config is not None
    assert cfg.pitch_config is not None and cfg.variance_config is not None

    # root/dsconfig.yaml won over dsmain/dsconfig.yaml
    assert cfg.hidden_size == 16
    assert cfg.max_depth == pytest.approx(0.6)
    assert cfg.main_config.phoneme_to_id["zh/n"] == 1
    assert cfg.dur_config.phoneme_to_id["zh/n"] == 3
    assert cfg.pitch_config.phoneme_to_id["zh/n"] == 7
    assert cfg.variance_config.phoneme_to_id["zh/n"] == 14

    assert cfg.main_config.languages_map["zh"] == 11
    assert cfg.dur_config.languages_map["zh"] == 21
    assert cfg.pitch_config.languages_map["zh"] == 31
    assert cfg.variance_config.languages_map["zh"] == 41

    assert np.allclose(cfg.main_config.speaker_embeds["singer_a"], 1.0)
    assert np.allclose(cfg.dur_config.speaker_embeds["singer_a"], 2.0)
    assert cfg.pitch_config.speaker_embeds == {}  # Strictly isolated from dsmain!
    assert np.allclose(cfg.variance_config.speaker_embeds["singer_a"], 4.0)

    assert cfg.dur_config.dur_type == "abs"
    assert cfg.dur_config.predict_dur is True
    assert cfg.pitch_config.predict_dur is False
    assert cfg.pitch_config.use_expr is True
    assert cfg.pitch_config.use_note_rest is True
    assert cfg.pitch_config.max_depth == pytest.approx(0.75)
    assert cfg.variance_config.hop_size == 256
    assert cfg.variance_config.predict_energy is True
    assert cfg.variance_config.predict_voicing is False
    assert cfg.variance_config.max_depth == pytest.approx(0.5)

    # Fallback to dsmain/dsconfig.yaml when root/dsconfig.yaml is absent
    (bank / "dsconfig.yaml").unlink()
    cfg_fb = parse_bank_config(bank, "iso_bank")
    assert cfg_fb.hidden_size == 999
    assert cfg_fb.hop_size == 1024


def test_max_depth_scaling_and_diffusion_sampling_params(tmp_path: Path):
    from app.audio.diffsinger_engine import (
        DiffSingerModuleConfig,
        _parse_max_depth,
        build_diffusion_sampling_inputs,
    )

    assert _parse_max_depth(600, False) == pytest.approx(0.6)
    assert _parse_max_depth(500.0, False) == pytest.approx(0.5)
    assert _parse_max_depth(0.4, False) == pytest.approx(0.4)
    assert _parse_max_depth(5000.0, False) == pytest.approx(1.0)
    assert _parse_max_depth(0.0, False) == pytest.approx(0.01)
    assert _parse_max_depth(0.6, True) == pytest.approx(0.6)
    assert _parse_max_depth(600, True) == pytest.approx(1.0)

    # Continuous acceleration: steps + float depth, NO speedup
    cont_mod = DiffSingerModuleConfig(
        name="main",
        module_dir=tmp_path,
        use_continuous_acceleration=True,
        use_variable_depth=True,
        max_depth=0.65,
    )
    c_params = build_diffusion_sampling_inputs(cont_mod, target_steps=20, needs_depth=True)
    assert "steps" in c_params and "depth" in c_params and "speedup" not in c_params
    assert c_params["steps"].dtype == np.int64 and int(c_params["steps"]) == 20
    assert c_params["depth"].dtype == np.float32 and float(c_params["depth"]) == pytest.approx(0.65)

    # Discrete acceleration with variable depth: speedup divides int64_depth, NO steps
    disc_var = DiffSingerModuleConfig(
        name="main",
        module_dir=tmp_path,
        use_continuous_acceleration=False,
        use_variable_depth=True,
        max_depth=0.55,
    )
    d_params = build_diffusion_sampling_inputs(disc_var, target_steps=20, needs_depth=True)
    assert "speedup" in d_params and "depth" in d_params and "steps" not in d_params
    assert d_params["speedup"].dtype == np.int64 and d_params["depth"].dtype == np.int64
    assert int(d_params["depth"]) > 0 and int(d_params["depth"]) <= 550
    assert int(d_params["depth"]) % int(d_params["speedup"]) == 0

    # Discrete acceleration without depth: speedup divides 1000, NO steps, NO depth
    disc_full = DiffSingerModuleConfig(
        name="pitch",
        module_dir=tmp_path,
        use_continuous_acceleration=False,
        use_variable_depth=False,
        max_depth=1.0,
    )
    f_params = build_diffusion_sampling_inputs(disc_full, target_steps=16, needs_depth=False)
    assert "speedup" in f_params and "steps" not in f_params and "depth" not in f_params
    assert 1000 % int(f_params["speedup"]) == 0


def test_variance_clamping_resampling_and_safe_non_zero_db_fallback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from app.audio.diffsinger_engine import _build_safe_variance_fallback

    vb_root = tmp_path / "vb_var"
    _install_synthetic_vocoder(vb_root, DEFAULT_VOCODER_ID)
    monkeypatch.setattr("app.audio.diffsinger_catalog.get_voicebanks_dir", lambda create=False: vb_root)

    # 1. Bank WITHOUT variance.onnx must feed physically safe non-0dB fallback curves
    no_var_dir = _create_synthetic_diffsinger_bank(
        vb_root / "singers" / "novar_bank",
        name="NoVarBank",
        with_pitch_and_variance=False,
    )
    cfg = parse_bank_config(no_var_dir, "novar_bank")
    fb = _build_safe_variance_fallback(
        ["SP", "zh/n", "zh/i", "SP"],
        [True, False, False, True],
        [6, 4, 20, 14],
        44,
        cfg,
    )
    assert np.all(fb["energy"][0, :6] == -80.0)
    assert np.all(fb["voicing"][0, :6] == -80.0)
    assert np.all(fb["breathiness"][0, :6] == -80.0)
    assert np.all(fb["energy"][0, 6:10] == -28.0)
    assert np.all(fb["voicing"][0, 6:10] == -42.0)
    assert np.all(fb["breathiness"][0, 6:10] == -42.0)
    assert np.all(fb["energy"][0, 10:30] == -16.0)
    assert np.all(fb["voicing"][0, 10:30] == -16.0)
    assert np.all(fb["breathiness"][0, 10:30] == -48.0)
    assert np.all(fb["tension"][0, :] == 0.0)

    engine = DiffSingerEngine()
    loaded_novar, _ = engine._get_or_load_bank("novar_bank")
    ac_feeds: list[dict[str, Any]] = []
    loaded_novar.acoustic_session = _wrap_session_capture(loaded_novar.acoustic_session, ac_feeds)

    notes = [
        NoteItem(id="n1", start_pos=0, length=480, key_number=60, lyric="你"),
        NoteItem(id="n2", start_pos=480, length=480, key_number=64, lyric="好"),
    ]
    engine.render_notes_to_wav("novar_bank", notes, [TempoPoint(position=0, bpm=120.0)], language="zh")
    assert len(ac_feeds) == 1
    feed0 = ac_feeds[0]
    assert float(np.max(feed0["energy"])) <= -16.0  # Never 0.0 dB clipping!
    assert float(np.max(feed0["voicing"])) <= -16.0
    assert float(np.max(feed0["breathiness"])) <= -42.0
    assert np.all(feed0["tension"] == 0.0)

    # 2. Bank with dsvariance at DIFFERENT hop_size (256 vs acoustic 512), out-of-range outputs, and missing voicing
    resamp_dir = _create_synthetic_diffsinger_bank(
        vb_root / "singers" / "resamp_var_bank",
        name="ResampVar",
        with_pitch_and_variance=False,
    )
    dsv = resamp_dir / "dsvariance"
    dsv.mkdir(exist_ok=True)
    (dsv / "linguistic.onnx").write_bytes(_build_ph_dur_linguistic_onnx(hidden_size=10))
    (dsv / "variance.onnx").write_bytes(
        _build_modular_variance_onnx(
            hidden_size=10,
            use_continuous_acceleration=True,
            with_depth=False,
            energy_val=12.0,       # out of range -> must clamp to 0.0
            breathiness_val=-150.0, # out of range -> must clamp to -96.0
            voicing_val=None,      # omitted -> must fall back to safe non-0dB curve!
            tension_val=25.0,      # out of range -> must clamp to 10.0
        )
    )
    (dsv / "dsconfig.yaml").write_text(
        "linguistic: linguistic.onnx\n"
        "variance: variance.onnx\n"
        "sample_rate: 44100\n"
        "hop_size: 256\n"
        "hidden_size: 10\n"
        "predict_dur: false\n"
        "use_continuous_acceleration: true\n",
        encoding="utf-8",
    )

    loaded_resamp, _ = engine._get_or_load_bank("resamp_var_bank")
    var_feeds: list[dict[str, Any]] = []
    ac_feeds2: list[dict[str, Any]] = []
    loaded_resamp.variance_session = _wrap_session_capture(loaded_resamp.variance_session, var_feeds)
    loaded_resamp.acoustic_session = _wrap_session_capture(loaded_resamp.acoustic_session, ac_feeds2)

    engine.render_notes_to_wav("resamp_var_bank", notes, [TempoPoint(position=0, bpm=120.0)], language="zh")
    assert len(var_feeds) == 1 and len(ac_feeds2) == 1
    var_t = int(var_feeds[0]["pitch"].shape[1])
    ac_t = int(ac_feeds2[0]["f0"].shape[1])
    assert var_t == ac_t * 2  # hop_size 256 produces 2x frames vs acoustic hop_size 512
    assert np.allclose(ac_feeds2[0]["energy"], 0.0)
    assert np.allclose(ac_feeds2[0]["breathiness"], -96.0)
    assert np.allclose(ac_feeds2[0]["tension"], 10.0)
    # Missing voicing fell back to physically safe curve (NOT 0.0 dB!)
    assert float(np.max(ac_feeds2[0]["voicing"])) <= -16.0
    assert float(np.min(ac_feeds2[0]["voicing"])) == -80.0


def test_consonant_anticipation_word_div_dur_and_padded_note_timeline(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from app.audio.diffsinger_engine import (
        _allocate_word_durations,
        _fill_rest_note_midis,
        _split_note_onset_and_body,
    )

    vb_root = tmp_path / "vb_align"
    _install_synthetic_vocoder(vb_root, DEFAULT_VOCODER_ID)
    monkeypatch.setattr("app.audio.diffsinger_catalog.get_voicebanks_dir", lambda create=False: vb_root)

    bank_dir = _create_synthetic_diffsinger_bank(vb_root / "singers" / "align_bank", name="AlignBank")
    # Add glide symbol to verify OpenUtau CGV split
    (bank_dir / "dsdict-zh.yaml").write_text(
        (bank_dir / "dsdict-zh.yaml").read_text(encoding="utf-8")
        + "  - symbol: zh/y\n    type: glide\n",
        encoding="utf-8",
    )
    cfg = parse_bank_config(bank_dir, "align_bank")

    # 1. CV, CCV, and CGV consonant anticipation split
    assert _split_note_onset_and_body(["zh/n", "zh/i"], cfg) == (["zh/n"], ["zh/i"])
    assert _split_note_onset_and_body(["en/s", "en/t", "en/aa", "en/r"], cfg) == (["en/s", "en/t"], ["en/aa", "en/r"])
    assert _split_note_onset_and_body(["zh/l", "zh/y", "zh/a"], cfg) == (["zh/l"], ["zh/y", "zh/a"])

    # 2. Rest-headed word [SP, zh/h] must NEVER stretch onset consonant proportionally with long SP
    long_rest_durs = _allocate_word_durations(
        [["SP", "zh/h"], ["zh/ao"]],
        [120, 43],
        cfg,
        predicted_ph_dur=np.array([1.6, 1.6, 1.6], dtype=np.float32),
        dur_mode="rel",
    )
    assert sum(long_rest_durs[:2]) == 120
    assert long_rest_durs[1] <= 8  # onset consonant stays compact (~<=93ms)
    assert long_rest_durs[0] >= 112  # SP absorbs the rest silence

    # 3. Rest MIDI inheritance on PaddedNoteTimeline
    filled = _fill_rest_note_midis(
        [60.0, 60.0, 62.0, 60.0, 69.0, 60.0],
        [10, 20, 40, 30, 40, 14],
        [True, True, False, True, False, True],
    )
    assert filled[0] == 62.0 and filled[1] == 62.0  # leading SP & AP inherit first voiced note
    assert filled[3] in (62.0, 69.0)               # inter-note rest inherits nearest voiced note
    assert filled[5] == 69.0                       # trailing SP inherits last voiced note

    # 4. End-to-end verification of WordDivAndDur, Note 0 onset preservation, PaddedNoteTimeline,
    #    and dspitch residual vs absolute MIDI outputs
    # Replace dspitch with modular residual pitch model (+0.25 semitones)
    (bank_dir / "dspitch" / "linguistic.onnx").write_bytes(_build_ph_dur_linguistic_onnx(hidden_size=8))
    (bank_dir / "dspitch" / "pitch.onnx").write_bytes(
        _build_modular_pitch_onnx(hidden_size=8, output_mode="residual", use_continuous_acceleration=True)
    )
    (bank_dir / "dspitch" / "dsconfig.yaml").write_text(
        "linguistic: linguistic.onnx\npitch: pitch.onnx\nhidden_size: 8\npredict_dur: false\nuse_continuous_acceleration: true\n",
        encoding="utf-8",
    )

    engine = DiffSingerEngine()
    loaded, _ = engine._get_or_load_bank("align_bank")
    dur_feeds: list[dict[str, Any]] = []
    pitch_feeds: list[dict[str, Any]] = []
    ac_feeds: list[dict[str, Any]] = []
    loaded.dur_session = _wrap_session_capture(loaded.dur_session, dur_feeds)
    loaded.pitch_session = _wrap_session_capture(loaded.pitch_session, pitch_feeds)
    loaded.acoustic_session = _wrap_session_capture(loaded.acoustic_session, ac_feeds)

    # Note 0 = "你" (n + i, 480t = 43f), Note 1 = "好" (h + ao, 480t = 43f), Note 2 = "br" (AP, 240t = 22f)
    notes = [
        NoteItem(id="n1", start_pos=0, length=480, key_number=60, lyric="你"),
        NoteItem(id="n2", start_pos=480, length=480, key_number=64, lyric="好"),
        NoteItem(id="n3", start_pos=960, length=240, key_number=72, lyric="br"),
    ]
    wav = engine.render_notes_to_wav("align_bank", notes, [TempoPoint(position=0, bpm=120.0)], language="zh")
    assert wav[:4] == b"RIFF"

    # Verify OpenUtau DiffSingerBasePhonemizer WordDivAndDur Consonant Anticipation layout:
    # dsdur omits tail SP and pads Word 0 with 500ms (~43 frames at 44100/512):
    # Word 0: [SP, zh/n] (div=2, dur=43), Word 1: [zh/i, zh/h] (div=2, dur=43),
    # Word 2: [zh/ao] (div=1, dur=43), Word 3: [AP] (div=1, dur=22)
    w_div = dur_feeds[0]["word_div"][0].tolist()
    w_dur = dur_feeds[0]["word_dur"][0].tolist()
    assert w_div == [2, 2, 1, 1]
    assert w_dur[0] == 43 and w_dur[1] == 43 and w_dur[2] == 43

    ac_durs = ac_feeds[0]["durations"][0].tolist()
    # OpenUtau headFrames=8, tailFrames=8, unstretched Note 0 onset zh/n preserved, zh/i + zh/h == 43
    assert ac_durs[0] == 8
    assert ac_durs[-1] == 8
    assert 1 <= ac_durs[1] <= 12
    assert ac_durs[2] + ac_durs[3] == 43
    # Verify trimmed WAV length kept zh/n (total_frames - ac_durs[0], NOT total_frames - (8 + zh/n))
    with wave.open(io.BytesIO(wav), "rb") as wf:
        expected_samples = (sum(ac_durs) - ac_durs[0]) * 512
        assert wf.getnframes() == expected_samples

    # Verify PaddedNoteTimeline & OpenUtau constant 60.0 pitch input fed to dspitch
    p_feed = pitch_feeds[0]
    assert int(np.sum(p_feed["note_dur"])) == int(np.sum(ac_durs))
    assert p_feed["note_rest"][0].tolist() == [True, False, False, True, True]  # AP is marked rest=True!
    assert p_feed["note_midi"][0].tolist() == [60.0, 60.0, 64.0, 64.0, 64.0]   # AP inherits nearest real note (64), NOT 72!
    assert bool(np.all(p_feed["retake"])) is True
    assert np.allclose(p_feed["pitch"], 60.0, atol=1e-5)

    # Residual pitch (+0.25 semitones on MIDI 60 -> 60.25)
    note0_body_idx = ac_durs[0] + ac_durs[1] + 2
    expected_f0_note0 = 440.0 * (2.0 ** ((60.25 - 69.0) / 12.0))
    assert float(ac_feeds[0]["f0"][0, note0_body_idx]) == pytest.approx(expected_f0_note0, rel=1e-4)

    # Also verify absolute MIDI pitch output (65.0)
    (bank_dir / "dspitch" / "pitch.onnx").write_bytes(
        _build_modular_pitch_onnx(hidden_size=8, output_mode="absolute", use_continuous_acceleration=True)
    )
    engine.clear_caches()
    loaded_abs, _ = engine._get_or_load_bank("align_bank")
    ac_feeds_abs: list[dict[str, Any]] = []
    loaded_abs.acoustic_session = _wrap_session_capture(loaded_abs.acoustic_session, ac_feeds_abs)
    engine.render_notes_to_wav("align_bank", notes, [TempoPoint(position=0, bpm=120.0)], language="zh")
    expected_f0_abs = 440.0 * (2.0 ** ((65.0 - 69.0) / 12.0))
    assert float(ac_feeds_abs[0]["f0"][0, note0_body_idx]) == pytest.approx(expected_f0_abs, rel=1e-4)


def test_chinese_g2p_polyphone_override_openutau_syntax_and_vocab_adaptive_pinyin(tmp_path: Path):
    from app.audio.diffsinger_engine import _split_mandarin_pinyin

    # 1. Full OpenCPOP-style multilingual bank (with y, w, E, i0, ir, v, ve, van, vn, iong)
    full_dir = tmp_path / "opencpop_bank"
    full_dir.mkdir()
    full_vocab = [
        "SP", "AP",
        "zh/b", "zh/p", "zh/m", "zh/f", "zh/d", "zh/t", "zh/n", "zh/l",
        "zh/g", "zh/k", "zh/h", "zh/j", "zh/q", "zh/x",
        "zh/zh", "zh/ch", "zh/sh", "zh/r", "zh/z", "zh/c", "zh/s", "zh/y", "zh/w",
        "zh/a", "zh/o", "zh/e", "zh/E", "zh/i", "zh/u", "zh/v",
        "zh/i0", "zh/ir", "zh/er",
        "zh/ai", "zh/ei", "zh/ao", "zh/ou", "zh/an", "zh/en", "zh/ang", "zh/eng", "zh/ong",
        "zh/ia", "zh/ie", "zh/iao", "zh/iu", "zh/ian", "zh/in", "zh/iang", "zh/ing", "zh/iong",
        "zh/ua", "zh/uo", "zh/uai", "zh/ui", "zh/uan", "zh/un", "zh/uang",
        "zh/ve", "zh/van", "zh/vn",
        "ja/t", "ja/o", "ja/a", "ja/s",
        "en/hh", "en/eh", "en/l", "en/ow", "en/aa",
    ]
    (full_dir / "phonemes.txt").write_text("\n".join(full_vocab) + "\n", encoding="utf-8")
    (full_dir / "dsconfig.yaml").write_text("phonemes: phonemes.txt\n", encoding="utf-8")
    (full_dir / "dsdur").mkdir()
    (full_dir / "dsdur" / "dsdict-zh.yaml").write_text(
        "entries:\n"
        "  - grapheme: hang\n    phonemes: [zh/h, zh/ang]\n",
        encoding="utf-8",
    )

    engine = DiffSingerEngine()
    full_cfg = parse_bank_config(full_dir, "opencpop_bank")

    # OpenUtau [ph1 ph2] explicit sequence, cross-language prefixes (zh/ba, ja/to, en/hello),
    # and polyphone pinyin override ("行" with explicit_phoneme="hang" vs default "xing", and "重" with "chong" not in dsdict)
    notes = [
        NoteItem(id="p1", start_pos=0, length=480, key_number=60, lyric="[sh ir]"),
        NoteItem(id="p2", start_pos=480, length=480, key_number=60, lyric="[zh/z zh/i0]"),
        NoteItem(id="p3", start_pos=960, length=480, key_number=60, lyric="zh/ba"),
        NoteItem(id="p4", start_pos=1440, length=480, key_number=60, lyric="ja/to"),
        NoteItem(id="p5", start_pos=1920, length=480, key_number=60, lyric="en/hello"),
        NoteItem(id="p6", start_pos=2400, length=480, key_number=60, lyric="行", phoneme="hang"),
        NoteItem(id="p7", start_pos=2880, length=480, key_number=60, lyric="行"),
        NoteItem(id="p8", start_pos=3360, length=480, key_number=60, lyric="重", phoneme="chong"),
    ]
    resolved = engine.resolve_bank_g2p(full_dir, notes, language="zh")
    assert resolved[0] == ["zh/sh", "zh/ir"]
    assert resolved[1] == ["zh/z", "zh/i0"]
    assert resolved[2] == ["zh/b", "zh/a"]
    assert resolved[3] == ["ja/t", "ja/o"]
    assert resolved[4] == ["en/hh", "en/eh", "en/l", "en/ow"]
    assert resolved[5] == ["zh/h", "zh/ang"]   # polyphone override honored via dsdict-zh!
    assert resolved[6] == ["zh/x", "zh/ing"]   # default reading of "行"
    assert resolved[7] == ["zh/ch", "zh/ong"]  # polyphone override honored via _split_mandarin_pinyin!

    # Cross-language prefix zh/ba also works when track language is "ja"
    ja_track_res = engine.resolve_bank_g2p(
        full_dir,
        [NoteItem(id="c1", start_pos=0, length=480, key_number=60, lyric="zh/ba")],
        language="ja",
    )
    assert ja_track_res[0] == ["zh/b", "zh/a"]

    # CJK Extension A / compatibility / variant Hanzi without explicit_phoneme must resolve via full CJK G2P
    ext_cjk_res = engine.resolve_bank_g2p(
        full_dir,
        [
            NoteItem(id="x1", start_pos=0, length=480, key_number=60, lyric="䶮"),
            NoteItem(id="x2", start_pos=480, length=480, key_number=60, lyric="㐂"),
            NoteItem(id="x3", start_pos=960, length=480, key_number=60, lyric="﨑"),
            NoteItem(id="x4", start_pos=1440, length=480, key_number=60, lyric="𠮷"),
        ],
        language="zh",
    )
    assert ext_cjk_res[0] == ["zh/y", "zh/an"]
    assert ext_cjk_res[1] == ["zh/x", "zh/i"]
    assert ext_cjk_res[2] == ["zh/q", "zh/i"]
    assert ext_cjk_res[3] == ["zh/j", "zh/i"]

    # Apical i0 vs ir distinction and zero-initial / medial decomposition on OpenCPOP vocab
    assert _split_mandarin_pinyin("zi", config=full_cfg) == ["z", "i0"]
    assert _split_mandarin_pinyin("ci", config=full_cfg) == ["c", "i0"]
    assert _split_mandarin_pinyin("si", config=full_cfg) == ["s", "i0"]
    assert _split_mandarin_pinyin("zhi", config=full_cfg) == ["zh", "ir"]
    assert _split_mandarin_pinyin("chi", config=full_cfg) == ["ch", "ir"]
    assert _split_mandarin_pinyin("shi", config=full_cfg) == ["sh", "ir"]
    assert _split_mandarin_pinyin("ri", config=full_cfg) == ["r", "ir"]

    assert _split_mandarin_pinyin("yu", config=full_cfg) == ["y", "v"]
    assert _split_mandarin_pinyin("yue", config=full_cfg) == ["y", "ve"]
    assert _split_mandarin_pinyin("yuan", config=full_cfg) == ["y", "van"]
    assert _split_mandarin_pinyin("yun", config=full_cfg) == ["y", "vn"]
    assert _split_mandarin_pinyin("yi", config=full_cfg) == ["y", "i"]
    assert _split_mandarin_pinyin("yin", config=full_cfg) == ["y", "in"]
    assert _split_mandarin_pinyin("ying", config=full_cfg) == ["y", "ing"]
    assert _split_mandarin_pinyin("wu", config=full_cfg) == ["w", "u"]
    assert _split_mandarin_pinyin("ya", config=full_cfg) == ["y", "a"]
    assert _split_mandarin_pinyin("ye", config=full_cfg) == ["y", "E"]
    assert _split_mandarin_pinyin("yao", config=full_cfg) == ["y", "ao"]
    assert _split_mandarin_pinyin("you", config=full_cfg) == ["y", "ou"]
    assert _split_mandarin_pinyin("yan", config=full_cfg) == ["y", "an"]
    assert _split_mandarin_pinyin("yang", config=full_cfg) == ["y", "ang"]
    assert _split_mandarin_pinyin("yong", config=full_cfg) == ["y", "ong"]
    assert _split_mandarin_pinyin("wa", config=full_cfg) == ["w", "a"]
    assert _split_mandarin_pinyin("wo", config=full_cfg) == ["w", "o"]
    assert _split_mandarin_pinyin("wai", config=full_cfg) == ["w", "ai"]
    assert _split_mandarin_pinyin("wei", config=full_cfg) == ["w", "ei"]
    assert _split_mandarin_pinyin("wan", config=full_cfg) == ["w", "an"]
    assert _split_mandarin_pinyin("wen", config=full_cfg) == ["w", "en"]
    assert _split_mandarin_pinyin("wang", config=full_cfg) == ["w", "ang"]
    assert _split_mandarin_pinyin("weng", config=full_cfg) == ["w", "eng"]

    # 2. Vocab WITHOUT y/w/i0/ir/E adapts automatically to existing pure medial/vowel tokens
    compact_dir = tmp_path / "compact_zh_bank"
    compact_dir.mkdir()
    compact_vocab = [
        "SP", "AP", "z", "c", "s", "zh", "ch", "sh", "r",
        "a", "o", "e", "i", "u", "v", "ve", "van", "vn",
        "in", "ing", "ia", "ie", "iao", "iu", "ian", "iang", "iong",
        "ua", "uo", "uai", "ui", "uan", "un", "uang", "eng",
    ]
    (compact_dir / "phonemes.txt").write_text("\n".join(compact_vocab) + "\n", encoding="utf-8")
    (compact_dir / "dsconfig.yaml").write_text("phonemes: phonemes.txt\n", encoding="utf-8")
    compact_cfg = parse_bank_config(compact_dir, "compact_zh_bank")

    assert _split_mandarin_pinyin("si", config=compact_cfg) == ["s", "i"]
    assert _split_mandarin_pinyin("shi", config=compact_cfg) == ["sh", "i"]
    assert _split_mandarin_pinyin("yu", config=compact_cfg) == ["v"]
    assert _split_mandarin_pinyin("yue", config=compact_cfg) == ["ve"]
    assert _split_mandarin_pinyin("yuan", config=compact_cfg) == ["van"]
    assert _split_mandarin_pinyin("yun", config=compact_cfg) == ["vn"]
    assert _split_mandarin_pinyin("yi", config=compact_cfg) == ["i"]
    assert _split_mandarin_pinyin("wu", config=compact_cfg) == ["u"]
    assert _split_mandarin_pinyin("ya", config=compact_cfg) == ["ia"]
    assert _split_mandarin_pinyin("ye", config=compact_cfg) == ["ie"]
    assert _split_mandarin_pinyin("yong", config=compact_cfg) == ["iong"]
    assert _split_mandarin_pinyin("wa", config=compact_cfg) == ["ua"]
    assert _split_mandarin_pinyin("wo", config=compact_cfg) == ["uo"]
    assert _split_mandarin_pinyin("wei", config=compact_cfg) == ["ui"]
    assert _split_mandarin_pinyin("weng", config=compact_cfg) == ["eng"]


def test_five_stage_modular_openutau_bank_e2e_onnx_render(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    """Full 5-stage ONNX E2E test: dsmain + dsdur + dspitch + dsvariance + vocoder,
    dsdur/dsdict-zh.yaml, predict_dur=false with ph_dur, isolated .emb & vocab IDs,
    discrete/continuous sampling params, and mel_base default 10 -> e conversion.
    """
    vb_root = tmp_path / "vb_e2e5"
    _install_synthetic_vocoder(vb_root, DEFAULT_VOCODER_ID)  # mel_base: e
    monkeypatch.setattr("app.audio.diffsinger_catalog.get_voicebanks_dir", lambda create=False: vb_root)

    bank = vb_root / "singers" / "qixuan_mod"
    for sub in (bank, bank / "dsmain", bank / "dsdur", bank / "dspitch", bank / "dsvariance"):
        sub.mkdir(parents=True, exist_ok=True)

    (bank / "character.yaml").write_text("name: QixuanModTest\nauthor: Utatan\n", encoding="utf-8")

    # Stage 4 (dsmain): discrete acceleration, max_depth=600, mel_base omitted (defaults "10"), vocab IDs 1..9
    (bank / "dsmain" / "acoustic.onnx").write_bytes(_build_acoustic_onnx(use_continuous_acceleration=False))
    (bank / "dsmain" / "phonemes.txt").write_text(
        "SP 0\nAP 1\nzh/n 2\nzh/i 3\nzh/h 4\nzh/ao 5\nzh/ang 6\nzh/x 7\nzh/ing 8\nzh/a 9\n",
        encoding="utf-8",
    )
    (bank / "dsmain" / "languages.json").write_text(json.dumps({"zh": 11}), encoding="utf-8")
    (bank / "dsmain" / "qixuan.emb").write_bytes(np.full((16,), 0.11, dtype="<f4").tobytes())
    (bank / "dsconfig.yaml").write_text(
        "acoustic: dsmain/acoustic.onnx\n"
        "phonemes: dsmain/phonemes.txt\n"
        "languages: dsmain/languages.json\n"
        "sample_rate: 44100\n"
        "hop_size: 512\n"
        "num_mel_bins: 128\n"
        "hidden_size: 16\n"
        "use_continuous_acceleration: false\n"
        "use_variable_depth: true\n"
        "max_depth: 600\n"
        "use_lang_id: true\n"
        "speakers:\n"
        "  - dsmain/qixuan\n",
        encoding="utf-8",
    )

    # Stage 1 (dsdur): dsdict-zh.yaml inside dsdur/, distinct vocab IDs 10..19, distinct lang_id 21, .emb 0.22
    (bank / "dsdur" / "linguistic.onnx").write_bytes(_build_linguistic_onnx())
    (bank / "dsdur" / "dur.onnx").write_bytes(_build_dur_onnx(mode="rel"))
    (bank / "dsdur" / "phonemes.txt").write_text(
        "SP 0\nAP 10\nzh/n 12\nzh/i 13\nzh/h 14\nzh/ao 15\nzh/ang 16\nzh/x 17\nzh/ing 18\nzh/a 19\n",
        encoding="utf-8",
    )
    (bank / "dsdur" / "languages.json").write_text(json.dumps({"zh": 21}), encoding="utf-8")
    (bank / "dsdur" / "qixuan.emb").write_bytes(np.full((16,), 0.22, dtype="<f4").tobytes())
    (bank / "dsdur" / "dsdict-zh.yaml").write_text(
        "entries:\n"
        "  - grapheme: ni\n    phonemes: [zh/n, zh/i]\n"
        "  - grapheme: hao\n    phonemes: [zh/h, zh/ao]\n"
        "  - grapheme: hang\n    phonemes: [zh/h, zh/ang]\n"
        "symbols:\n"
        "  - symbol: zh/i\n    type: vowel\n"
        "  - symbol: zh/ao\n    type: vowel\n"
        "  - symbol: zh/ang\n    type: vowel\n"
        "  - symbol: zh/n\n    type: nasal\n",
        encoding="utf-8",
    )
    (bank / "dsdur" / "dsconfig.yaml").write_text(
        "linguistic: linguistic.onnx\n"
        "dur: dur.onnx\n"
        "phonemes: phonemes.txt\n"
        "languages: languages.json\n"
        "dur_type: rel\n"
        "predict_dur: true\n"
        "hidden_size: 16\n"
        "use_lang_id: true\n"
        "speakers: [qixuan]\n",
        encoding="utf-8",
    )

    # Stage 2 (dspitch): predict_dur=false, linguistic.onnx consumes ph_dur, continuous accel, distinct vocab & .emb 0.33
    (bank / "dspitch" / "linguistic.onnx").write_bytes(_build_ph_dur_linguistic_onnx(hidden_size=8))
    (bank / "dspitch" / "pitch.onnx").write_bytes(
        _build_modular_pitch_onnx(hidden_size=8, output_mode="residual", use_continuous_acceleration=True)
    )
    (bank / "dspitch" / "phonemes.txt").write_text(
        "SP 0\nAP 20\nzh/n 22\nzh/i 23\nzh/h 24\nzh/ao 25\nzh/ang 26\nzh/x 27\nzh/ing 28\nzh/a 29\n",
        encoding="utf-8",
    )
    (bank / "dspitch" / "languages.json").write_text(json.dumps({"zh": 31}), encoding="utf-8")
    (bank / "dspitch" / "qixuan.emb").write_bytes(np.full((8,), 0.33, dtype="<f4").tobytes())
    (bank / "dspitch" / "dsconfig.yaml").write_text(
        "linguistic: linguistic.onnx\n"
        "pitch: pitch.onnx\n"
        "phonemes: phonemes.txt\n"
        "languages: languages.json\n"
        "hidden_size: 8\n"
        "predict_dur: false\n"
        "use_expr: true\n"
        "use_note_rest: true\n"
        "use_continuous_acceleration: true\n"
        "use_lang_id: true\n"
        "speakers: [qixuan]\n",
        encoding="utf-8",
    )

    # Stage 3 (dsvariance): predict_dur=false, hop_size=256 (2x acoustic), discrete accel max_depth=500, distinct vocab & .emb 0.44
    (bank / "dsvariance" / "linguistic.onnx").write_bytes(_build_ph_dur_linguistic_onnx(hidden_size=10))
    (bank / "dsvariance" / "variance.onnx").write_bytes(
        _build_modular_variance_onnx(
            hidden_size=10,
            use_continuous_acceleration=False,
            with_depth=True,
            energy_val=-18.0,
            breathiness_val=-45.0,
            voicing_val=-16.0,
            tension_val=1.5,
        )
    )
    (bank / "dsvariance" / "phonemes.txt").write_text(
        "SP 0\nAP 30\nzh/n 32\nzh/i 33\nzh/h 34\nzh/ao 35\nzh/ang 36\nzh/x 37\nzh/ing 38\nzh/a 39\n",
        encoding="utf-8",
    )
    (bank / "dsvariance" / "languages.json").write_text(json.dumps({"zh": 41}), encoding="utf-8")
    (bank / "dsvariance" / "qixuan.emb").write_bytes(np.full((10,), 0.44, dtype="<f4").tobytes())
    (bank / "dsvariance" / "dsconfig.yaml").write_text(
        "linguistic: linguistic.onnx\n"
        "variance: variance.onnx\n"
        "phonemes: phonemes.txt\n"
        "languages: languages.json\n"
        "sample_rate: 44100\n"
        "hop_size: 256\n"
        "hidden_size: 10\n"
        "predict_dur: false\n"
        "predict_energy: true\n"
        "predict_breathiness: true\n"
        "predict_voicing: true\n"
        "predict_tension: true\n"
        "use_continuous_acceleration: false\n"
        "use_variable_depth: true\n"
        "max_depth: 500\n"
        "use_lang_id: true\n"
        "speakers: [qixuan]\n",
        encoding="utf-8",
    )

    engine = DiffSingerEngine()
    loaded, _ = engine._get_or_load_bank("qixuan_mod")

    feeds: dict[str, list[dict[str, Any]]] = {
        "dur_ling": [],
        "dur": [],
        "pitch_ling": [],
        "pitch": [],
        "var_ling": [],
        "variance": [],
        "acoustic": [],
    }
    loaded.linguistic_session = _wrap_session_capture(loaded.linguistic_session, feeds["dur_ling"])
    loaded.dur_session = _wrap_session_capture(loaded.dur_session, feeds["dur"])
    loaded.pitch_linguistic_session = _wrap_session_capture(loaded.pitch_linguistic_session, feeds["pitch_ling"])
    loaded.pitch_session = _wrap_session_capture(loaded.pitch_session, feeds["pitch"])
    loaded.variance_linguistic_session = _wrap_session_capture(loaded.variance_linguistic_session, feeds["var_ling"])
    loaded.variance_session = _wrap_session_capture(loaded.variance_session, feeds["variance"])
    loaded.acoustic_session = _wrap_session_capture(loaded.acoustic_session, feeds["acoustic"])

    notes = [
        NoteItem(id="n1", start_pos=0, length=480, key_number=60, lyric="你"),
        NoteItem(id="n2", start_pos=480, length=480, key_number=64, lyric="行", phoneme="hang"),
        NoteItem(id="n3", start_pos=960, length=480, key_number=67, lyric="-", is_slur=True),
        NoteItem(id="n4", start_pos=1440, length=240, key_number=60, lyric="br"),
    ]
    wav = engine.render_notes_to_wav(
        "qixuan_mod",
        notes,
        [TempoPoint(position=0, bpm=120.0)],
        speaker="qixuan",
        language="zh",
    )

    # All 7 ONNX models across the 4 singer sub-modules executed
    for stage_name, stage_feeds in feeds.items():
        assert len(stage_feeds) == 1, f"stage {stage_name} did not run"

    # Independent phoneme IDs & language IDs per sub-module (zh/n is 12 in dsdur, 22 in dspitch, 32 in dsvariance, 2 in dsmain)
    assert feeds["dur_ling"][0]["tokens"][0, 1] == 12
    assert feeds["pitch_ling"][0]["tokens"][0, 1] == 22
    assert feeds["var_ling"][0]["tokens"][0, 1] == 32
    assert feeds["acoustic"][0]["tokens"][0, 1] == 2
    # Polyphone "行" with phoneme="hang" resolved to zh/h + zh/ang (NOT zh/x + zh/ing!)
    assert 6 in feeds["acoustic"][0]["tokens"][0].tolist()  # zh/ang
    assert 8 not in feeds["acoustic"][0]["tokens"][0].tolist()  # zh/ing absent

    assert feeds["dur_ling"][0]["languages"][0, 1] == 21
    assert feeds["pitch_ling"][0]["languages"][0, 1] == 31
    assert feeds["var_ling"][0]["languages"][0, 1] == 41
    assert feeds["acoustic"][0]["languages"][0, 1] == 11

    # Isolated speaker embeddings per sub-module (never cross-fed!)
    assert np.allclose(feeds["pitch"][0]["spk_embed"], 0.33, atol=1e-5)
    assert np.allclose(feeds["variance"][0]["spk_embed"], 0.44, atol=1e-5)
    assert np.allclose(feeds["acoustic"][0]["spk_embed"], 0.11, atol=1e-5)

    # predict_dur=false linguistic models received exact non-zero ph_dur
    p_ph_dur = feeds["pitch_ling"][0]["ph_dur"][0]
    v_ph_dur = feeds["var_ling"][0]["ph_dur"][0]
    ac_durs = feeds["acoustic"][0]["durations"][0]
    assert np.all(p_ph_dur >= 1) and np.array_equal(p_ph_dur, ac_durs)
    assert np.all(v_ph_dur >= 1) and int(np.sum(v_ph_dur)) == int(np.sum(ac_durs)) * 2

    # Sampling parameters strictly respect each module's use_continuous_acceleration
    assert "steps" in feeds["pitch"][0] and "speedup" not in feeds["pitch"][0]
    assert "speedup" in feeds["variance"][0] and "depth" in feeds["variance"][0] and "steps" not in feeds["variance"][0]
    assert int(feeds["variance"][0]["depth"]) % int(feeds["variance"][0]["speedup"]) == 0
    assert int(feeds["variance"][0]["depth"]) <= 500
    assert "speedup" in feeds["acoustic"][0] and "depth" in feeds["acoustic"][0] and "steps" not in feeds["acoustic"][0]
    assert int(feeds["acoustic"][0]["depth"]) % int(feeds["acoustic"][0]["speedup"]) == 0
    assert int(feeds["acoustic"][0]["depth"]) <= 600

    # Variance curves resampled & passed cleanly into acoustic
    assert np.allclose(feeds["acoustic"][0]["energy"], -18.0)
    assert np.allclose(feeds["acoustic"][0]["breathiness"], -45.0)
    assert np.allclose(feeds["acoustic"][0]["voicing"], -16.0)
    assert np.allclose(feeds["acoustic"][0]["tension"], 1.5)

    # Valid non-silent 16-bit mono 44.1kHz PCM WAV output
    assert wav[:4] == b"RIFF"
    with wave.open(io.BytesIO(wav), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 44100
        n_frames = wf.getnframes()
        pcm = struct.unpack(f"<{n_frames}h", wf.readframes(n_frames))
    assert n_frames > 44100
    assert max(abs(x) for x in pcm) > 1000


def test_dsmain_reparse_escape_and_unc_path_blocking(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from app.audio import diffsinger_engine as ds_mod
    from app.audio.diffsinger_engine import (
        DiffSingerModuleConfig,
        _safe_resolve_inside,
        build_diffusion_sampling_inputs,
    )

    bank_dir = tmp_path / "junc_bank"
    dsmain_dir = bank_dir / "dsmain"
    dsmain_dir.mkdir(parents=True)
    (dsmain_dir / "dsconfig.yaml").write_text("hidden_size: 777\nacoustic: acoustic.onnx\n", encoding="utf-8")
    (dsmain_dir / "acoustic.onnx").write_bytes(_build_acoustic_onnx())

    # 1. Simulate Windows NTFS Junction / symlink on dsmain directory:
    #    parse_bank_config and _safe_resolve_inside must both refuse to traverse into dsmain!
    orig_is_reparse = ds_mod._is_reparse_or_symlink
    dsmain_res = dsmain_dir.resolve()
    monkeypatch.setattr(
        ds_mod,
        "_is_reparse_or_symlink",
        lambda p: True if Path(p).resolve() == dsmain_res else orig_is_reparse(p),
    )

    cfg = parse_bank_config(bank_dir, "junc_bank")
    assert cfg.hidden_size == 256  # Must NOT read dsmain/dsconfig.yaml (777)!
    assert cfg.acoustic_path is None
    assert _safe_resolve_inside(bank_dir, "dsmain/acoustic.onnx", bank_dir) is None

    # Restore reparse check and test normal dsmain resolves cleanly
    monkeypatch.setattr(ds_mod, "_is_reparse_or_symlink", orig_is_reparse)
    assert _safe_resolve_inside(bank_dir, "dsmain/acoustic.onnx", bank_dir) == (dsmain_dir / "acoustic.onnx").resolve()

    # 2. Pre-resolve rejection of UNC shares, drive-prefixed, absolute, NUL, and parent-escaping paths
    resolve_calls: list[str] = []
    orig_resolve = Path.resolve

    def _guarded_resolve(self: Path, *args: Any, **kwargs: Any) -> Path:
        s = str(self)
        if "attacker.invalid" in s or s.startswith("\\\\") or s.startswith("//"):
            resolve_calls.append(s)
        return orig_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", _guarded_resolve)
    for bad_rel in (
        r"\\attacker.invalid\share\acoustic.onnx",
        "//attacker.invalid/share/acoustic.onnx",
        r"C:\Windows\System32\cmd.exe",
        "/etc/passwd",
        "../outside.onnx",
        "dsmain/acoustic.onnx\x00.txt",
    ):
        assert _safe_resolve_inside(bank_dir, bad_rel, bank_dir) is None
    assert resolve_calls == []  # Never invoked .resolve() on UNC targets (no SMB probe!)

    # 3. Guardrails on build_diffusion_sampling_inputs with extreme/NaN values
    bad_mod = DiffSingerModuleConfig(
        name="main",
        module_dir=bank_dir,
        use_continuous_acceleration=True,
        use_variable_depth=True,
        max_depth=float("nan"),
    )
    clamped = build_diffusion_sampling_inputs(bad_mod, target_steps=99999, depth_override=float("inf"), needs_depth=True)
    assert int(clamped["steps"]) == 1000
    assert 0.01 <= float(clamped["depth"]) <= 1.0


# ---------------------------------------------------------------------------
# 7. v1.1.2 fixes: .oudep vocoder + dsvocoder fallback, short-gap consonant
#    preservation, and streaming 36 MiB dsdict parser with language filtering
# ---------------------------------------------------------------------------

def test_pc_nsf_hifigan_oudep_url_and_compatible_dsvocoder_fallback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from app.audio import diffsinger_catalog as cat_mod

    # 1. Verify official OpenVPI ONNX .oudep URL and exact size_bytes
    voc_by_id = {v["id"]: v for v in VOCODER_CATALOG}
    pc_voc = voc_by_id["pc_nsf_hifigan"]
    assert pc_voc["download_url"] == (
        "https://github.com/openvpi/vocoders/releases/download/"
        "pc-nsf-hifigan-44.1k-hop512-128bin-2025.02/"
        "pc_nsf_hifigan_44.1k_hop512_128bin_2025.02.oudep"
    )
    assert pc_voc["size_bytes"] == 52760610

    # 2. Compatible singer dsvocoder fallback (44.1kHz / hop512 / 128-bin)
    vb_root = tmp_path / "vb_fallback"
    monkeypatch.setattr("app.audio.diffsinger_catalog.get_voicebanks_dir", lambda create=False: vb_root)

    # Singer A (qixuan) has NO local vocoder; Singer B (chiaki) has an INCOMPATIBLE 80-bin dsvocoder first
    _create_synthetic_diffsinger_bank(vb_root / "singers" / "qixuan", name="QixuanNoVoc")
    chiaki_dir = _create_synthetic_diffsinger_bank(vb_root / "singers" / "chiaki", name="ChiakiVoc")
    chiaki_voc = chiaki_dir / "dsvocoder"
    chiaki_voc.mkdir()
    (chiaki_voc / "model.onnx").write_bytes(_build_vocoder_onnx())
    (chiaki_voc / "vocoder.yaml").write_text(
        "name: bad80\nmodel: model.onnx\nsample_rate: 44100\nhop_size: 512\nnum_mel_bins: 80\n",
        encoding="utf-8",
    )

    mgr = VoicebankManager()
    assert mgr.get_installed_vocoder_dir() is None
    st_incompat = mgr.get_catalog_state()
    assert st_incompat["vocoder"]["installed"] is False
    qixuan_info = next(b for b in st_incompat["installed_banks"] if b["id"] == "qixuan")
    assert qixuan_info["vocoder_ready"] is False

    # Traversal model path in dsvocoder/vocoder.yaml must be strictly rejected
    (chiaki_dir / "outside.onnx").write_bytes(_build_vocoder_onnx())
    (chiaki_voc / "vocoder.yaml").write_text(
        "name: escape\nmodel: ../outside.onnx\nsample_rate: 44100\nhop_size: 512\nnum_mel_bins: 128\n",
        encoding="utf-8",
    )
    assert mgr.get_installed_vocoder_dir() is None

    # Valid 44.1kHz / hop512 / 128-bin dsvocoder enables shared fallback AND sets vocoder_ready=True,
    # while catalog_state["vocoder"]["installed"] still truthfully reports False (pc_nsf_hifigan not in vocoders/)
    (chiaki_voc / "vocoder.yaml").write_text(
        "name: chiaki_44k\nmodel: model.onnx\nsample_rate: 44100\nhop_size: 512\nnum_mel_bins: 128\nmel_base: e\n",
        encoding="utf-8",
    )
    found_voc = mgr.get_installed_vocoder_dir()
    assert found_voc == chiaki_voc.resolve()

    st_compat = mgr.get_catalog_state()
    assert st_compat["vocoder"]["installed"] is False
    qixuan_info2 = next(b for b in st_compat["installed_banks"] if b["id"] == "qixuan")
    assert qixuan_info2["vocoder_ready"] is True

    # Reparse point / symlink on dsvocoder must be rejected
    orig_is_reparse = cat_mod._is_reparse_or_symlink
    chiaki_voc_res = chiaki_voc.resolve()
    monkeypatch.setattr(
        cat_mod,
        "_is_reparse_or_symlink",
        lambda p: True if Path(p).resolve() == chiaki_voc_res else orig_is_reparse(p),
    )
    assert mgr.get_installed_vocoder_dir() is None
    monkeypatch.setattr(cat_mod, "_is_reparse_or_symlink", orig_is_reparse)

    # End-to-end render of qixuan using chiaki/dsvocoder fallback + clean eviction on uninstall
    engine = DiffSingerEngine()
    notes = [NoteItem(id="n1", start_pos=0, length=480, key_number=64, lyric="你")]
    wav = engine.render_notes_to_wav("qixuan", notes, [TempoPoint(position=0, bpm=120.0)], language="zh")
    assert wav[:4] == b"RIFF"
    assert "local:chiaki" in engine._vocoder_cache

    engine.evict_bank("chiaki")
    assert "local:chiaki" not in engine._vocoder_cache
    assert len(engine._wav_cache) == 0


def test_short_gap_merges_without_sp_and_preserves_onset_consonants_zero_drift(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from app.audio.diffsinger_engine import _HEAD_FRAMES, _LEAD_IN_FRAMES, _MIN_REST_SP_FRAMES, _TAIL_OUT_FRAMES

    assert _HEAD_FRAMES == 8
    assert _LEAD_IN_FRAMES == 8
    assert _TAIL_OUT_FRAMES == 8
    assert _MIN_REST_SP_FRAMES == 12

    vb_root = tmp_path / "vb_shortgap"
    _install_synthetic_vocoder(vb_root, DEFAULT_VOCODER_ID)
    monkeypatch.setattr("app.audio.diffsinger_catalog.get_voicebanks_dir", lambda create=False: vb_root)

    bank_dir = _create_synthetic_diffsinger_bank(vb_root / "singers" / "gap_bank", name="GapBank")
    # Add Mandarin syllables for "月光洒在海" (y/ve, g/uang, s/a, z/ai, h/ai)
    extra_ph = [
        "zh/y", "zh/ve", "zh/g", "zh/uang", "zh/s", "zh/z", "zh/ai",
    ]
    ph_txt = (bank_dir / "phonemes.txt").read_text(encoding="utf-8")
    (bank_dir / "phonemes.txt").write_text(ph_txt + "\n".join(extra_ph) + "\n", encoding="utf-8")
    (bank_dir / "dsdict-zh.yaml").write_text(
        "entries:\n"
        "  - grapheme: yue\n    phonemes: [zh/y, zh/ve]\n"
        "  - grapheme: guang\n    phonemes: [zh/g, zh/uang]\n"
        "  - grapheme: sa\n    phonemes: [zh/s, zh/a]\n"
        "  - grapheme: zai\n    phonemes: [zh/z, zh/ai]\n"
        "  - grapheme: hai\n    phonemes: [zh/h, zh/ai]\n"
        "symbols:\n"
        "  - symbol: zh/ve\n    type: vowel\n"
        "  - symbol: zh/uang\n    type: vowel\n"
        "  - symbol: zh/a\n    type: vowel\n"
        "  - symbol: zh/ai\n    type: vowel\n",
        encoding="utf-8",
    )

    engine = DiffSingerEngine()
    loaded, _ = engine._get_or_load_bank("gap_bank")
    dur_feeds: list[dict[str, Any]] = []
    ac_feeds: list[dict[str, Any]] = []
    loaded.dur_session = _wrap_session_capture(loaded.dur_session, dur_feeds)
    loaded.acoustic_session = _wrap_session_capture(loaded.acoustic_session, ac_feeds)

    # 120 BPM, 480 TPB -> 1 beat = 0.5s = 43.066 frames.
    # Notes at 0, 480, 960, 1440 with length=460 -> 20 tick gap (~2 frames < 12)!
    # Then a real musical rest before Note 4 at tick 2400 (gap = 2400 - 1900 = 500 ticks ~ 45 frames >= 12)!
    notes = [
        NoteItem(id="g0", start_pos=0, length=460, key_number=64, lyric="月"),
        NoteItem(id="g1", start_pos=480, length=460, key_number=66, lyric="光"),
        NoteItem(id="g2", start_pos=960, length=460, key_number=68, lyric="洒"),
        NoteItem(id="g3", start_pos=1440, length=460, key_number=66, lyric="在"),
        NoteItem(id="g4", start_pos=2400, length=460, key_number=64, lyric="海"),
    ]
    wav = engine.render_notes_to_wav("gap_bank", notes, [TempoPoint(position=0, bpm=120.0)], language="zh")
    assert wav[:4] == b"RIFF"

    w_div = dur_feeds[0]["word_div"][0].tolist()
    w_dur = dur_feeds[0]["word_dur"][0].tolist()
    ac_tokens = ac_feeds[0]["tokens"][0].tolist()
    ac_durs = ac_feeds[0]["durations"][0].tolist()

    id_to_ph = {tid: ph for ph, tid in loaded.config.phoneme_to_id.items()}
    ph_seq = [id_to_ph[t] for t in ac_tokens]

    # Expected dsdur words (OpenUtau: 500ms lead SP, NO tail SP, NO short SP between g0..g3, real SP before g4):
    # W0: [SP, zh/y] (500ms=43f in dsdur; 8 + unstretched onset in acoustic)
    # W1: [zh/ve, zh/g] (43)   <-- merged gap!
    # W2: [zh/uang, zh/s] (43) <-- merged gap!
    # W3: [zh/a, zh/z] (43)    <-- merged gap!
    # W4: [zh/ai] (41)
    # W5: [SP, zh/h] (45)      <-- real rest >= 12 frames!
    # W6: [zh/ai] (41)
    assert w_div == [2, 2, 2, 2, 1, 2, 1]
    assert ph_seq == [
        "SP", "zh/y",
        "zh/ve", "zh/g",
        "zh/uang", "zh/s",
        "zh/a", "zh/z",
        "zh/ai",
        "SP", "zh/h",
        "zh/ai",
        "SP",
    ]

    # Every merged onset consonant g/s/z gets generous natural duration (far above 1 frame!)
    ph_dur_pairs = list(zip(ph_seq, ac_durs))
    for cons in ("zh/g", "zh/s", "zh/z"):
        c_dur = next(d for p, d in ph_dur_pairs if p == cons)
        assert c_dur >= 6, f"onset consonant {cons} was crushed to {c_dur} frames"
    # Real rest SP before zh/h is preserved with >= 12 total frames and generous zh/h onset
    assert w_dur[5] >= 12
    h_dur = next(d for p, d in ph_dur_pairs if p == "zh/h")
    assert 4 <= h_dur <= 8

    # Verify exact zero-drift vowel onset positions using OpenUtau DurationsMsToFrames cumulative rounding
    frame_ms = (512.0 * 1000.0) / 44100.0
    lead = ac_durs[0] + ac_durs[1]  # SP (8) + zh/y onset frames before Note 0's vowel
    cum = 0
    vowel_starts: list[int] = []
    for p, d in ph_dur_pairs:
        if p in ("zh/ve", "zh/uang", "zh/a", "zh/ai"):
            vowel_starts.append(cum - lead)
        cum += d

    expected_starts = [
        int(round((tick / 480.0 * 500.0) / frame_ms))
        for tick in (0, 480, 960, 1440, 2400)
    ]
    assert vowel_starts == expected_starts


def test_streaming_dsdict_fast_parser_formats_large_file_alias_reject_and_lang_filter(tmp_path: Path):
    from app.audio.diffsinger_engine import (
        _MAX_DSDICT_FILE_BYTES,
        _YamlAliasError,
        _collect_dsdict_files_by_priority,
        _parse_dsdict_fast,
    )

    assert _MAX_DSDICT_FILE_BYTES == 36 * 1024 * 1024

    # 1. Block format (indent 0 & indent 2), single-line flow dict, mapping format, quotes, comments, symbols, replacements
    mixed_dict = tmp_path / "dsdict-en.yaml"
    mixed_dict.write_text(
        "# Header comment with *star and &amp\n"
        "symbols:\n"
        "- symbol: en/aa\n"
        "  type: vowel\n"
        "- {symbol: en/y, type: glide}\n"
        "- symbol: SP\n"
        "  type:\n"
        "entries:\n"
        "- grapheme: abandon\n"
        "  phonemes:\n"
        "  - en/ah\n"
        "  - en/b\n"
        "- grapheme: 'don''t'\n"
        "  phonemes: [en/d, en/ow, en/n, en/t]\n"
        "- {grapheme: \"r&b\", phonemes: [\"en/aa\", \"en/r\"]}\n"
        "- phonemes:\n"
        "  - en/s\n"
        "  - en/t\n"
        "  grapheme: st\n"
        "- grapheme: spaced\n"
        "  phonemes: en/s en/p\n"
        "replacements:\n"
        "  - {from: en/ax, to: en/ah}\n"
        "  - from: en/dx\n"
        "    to: en/t\n",
        encoding="utf-8",
    )
    entries, vowels, glides, sym_types, repls = _parse_dsdict_fast(mixed_dict)
    assert entries["abandon"] == ["en/ah", "en/b"]
    assert entries["don't"] == ["en/d", "en/ow", "en/n", "en/t"]
    assert entries["r&b"] == ["en/aa", "en/r"]
    assert entries["st"] == ["en/s", "en/t"]
    assert entries["spaced"] == ["en/s", "en/p"]
    assert "en/aa" in vowels and "aa" in vowels
    assert "en/y" in glides and "y" in glides
    assert sym_types["en/aa"] == "vowel"
    assert repls == {"en/ax": "en/ah", "en/dx": "en/t"}

    # Mapping format for entries & replacements
    map_dict = tmp_path / "dsdict-map.yaml"
    map_dict.write_text(
        "entries:\n"
        "  ni: [zh/n, zh/i]\n"
        "  hao: zh/h zh/ao\n"
        "  yue:\n"
        "    - zh/y\n"
        "    - zh/ve\n"
        "replacements:\n"
        "  zh/v: zh/u\n",
        encoding="utf-8",
    )
    m_entries, _, _, _, m_repls = _parse_dsdict_fast(map_dict)
    assert m_entries["ni"] == ["zh/n", "zh/i"]
    assert m_entries["hao"] == ["zh/h", "zh/ao"]
    assert m_entries["yue"] == ["zh/y", "zh/ve"]
    assert m_repls == {"zh/v": "zh/u"}

    # Wrapped 80-col multi-line flow lists (Alemon dsdict-en.yaml style), including quoted grapheme & chunk-split
    wrapped_dict = tmp_path / "dsdict-wrapped.yaml"
    wrapped_dict.write_text(
        "entries:\n"
        "- grapheme: a42128\n"
        "  phonemes: [en/ey, en/f, en/ao, en/r, en/t, en/uw, en/w, en/ah, en/n, en/t, en/uw,\n"
        "    en/ey, en/t]\n"
        "- grapheme: 'don''t-wrap'\n"
        "  phonemes: [en/d, en/ow, en/n, en/t,\n"
        "    en/w, en/r, en/ae, en/p]\n"
        "- grapheme: multi\n"
        "  phonemes: [\n"
        "    zh/m,\n"
        "    zh/a\n"
        "  ]\n",
        encoding="utf-8",
    )
    w_entries, _, _, _, _ = _parse_dsdict_fast(wrapped_dict)
    assert w_entries["a42128"] == [
        "en/ey", "en/f", "en/ao", "en/r", "en/t", "en/uw", "en/w", "en/ah", "en/n", "en/t", "en/uw",
        "en/ey", "en/t",
    ]
    assert w_entries["don't-wrap"] == ["en/d", "en/ow", "en/n", "en/t", "en/w", "en/r", "en/ae", "en/p"]
    assert w_entries["multi"] == ["zh/m", "zh/a"]

    # YAML alias inside a wrapped multi-line flow list must still immediately raise _YamlAliasError
    wrapped_alias = tmp_path / "dsdict-wrapped-alias.yaml"
    wrapped_alias.write_text(
        "entries:\n"
        "- grapheme: bad\n"
        "  phonemes: [en/ey,\n"
        "    *evil]\n",
        encoding="utf-8",
    )
    with pytest.raises(_YamlAliasError, match="YAML aliases are forbidden"):
        _parse_dsdict_fast(wrapped_alias)

    # Complex top-level inline YAML <= 4 MiB safely falls back to _NoAliasSafeLoader
    complex_dict = tmp_path / "dsdict-complex.yaml"
    complex_dict.write_text(
        "entries: [{grapheme: fb_inline, phonemes: [zh/m, zh/a]}]\n",
        encoding="utf-8",
    )
    c_entries, _, _, _, _ = _parse_dsdict_fast(complex_dict)
    assert c_entries["fb_inline"] == ["zh/m", "zh/a"]

    # 2. > 8 MiB official-scale dsdict (mixing block & wrapped inline lists across chunk boundaries) parses fast
    big_dict = tmp_path / "dsdict-big.yaml"
    lines = ["symbols:\n", "- symbol: zh/a\n", "  type: vowel\n", "entries:\n"]
    for i in range(150_000):
        if i % 50 == 0:
            lines.append(
                f"- grapheme: w{i}\n"
                "  phonemes: [zh/n, zh/i,\n"
                "    zh/a]\n"
            )
        else:
            lines.append(f"- grapheme: w{i}\n  phonemes:\n  - zh/n\n  - zh/i\n  - zh/a\n")
    big_dict.write_text("".join(lines), encoding="utf-8")
    assert big_dict.stat().st_size > 8 * 1024 * 1024

    t0 = time.perf_counter()
    big_entries, big_vowels, _, _, _ = _parse_dsdict_fast(big_dict)
    elapsed = time.perf_counter() - t0
    assert len(big_entries) == 150_000
    assert big_entries["w0"] == ["zh/n", "zh/i", "zh/a"]
    assert big_entries["w75000"] == ["zh/n", "zh/i", "zh/a"]
    assert big_entries["w149999"] == ["zh/n", "zh/i", "zh/a"]
    assert "zh/a" in big_vowels
    assert elapsed < 1.5, f"Streaming parser too slow for >8 MiB dsdict: {elapsed:.2f}s"

    # 3. YAML anchor & alias bombs must immediately raise _YamlAliasError (even in > 8 MiB files)
    alias_dict = tmp_path / "dsdict-alias.yaml"
    alias_dict.write_text(
        "entries:\n"
        "  - grapheme: ok\n"
        "    phonemes: &p [zh/n, zh/i]\n"
        "  - grapheme: boom\n"
        "    phonemes: *p\n",
        encoding="utf-8",
    )
    with pytest.raises(_YamlAliasError, match="YAML aliases are forbidden"):
        _parse_dsdict_fast(alias_dict)

    alias_star_only = tmp_path / "dsdict-star.yaml"
    alias_star_only.write_text("entries:\n  - *evil\n", encoding="utf-8")
    with pytest.raises(_YamlAliasError, match="YAML aliases are forbidden"):
        _parse_dsdict_fast(alias_star_only)

    # 4. Language filter skips ar/be/bg/ko/vi while keeping zh/ja/en and monolingual dsdict.yaml
    lang_bank = tmp_path / "lang_filter_bank"
    (lang_bank / "dsdur").mkdir(parents=True)
    (lang_bank / "phonemes.txt").write_text("SP\nzh/a\nja/a\nen/aa\n", encoding="utf-8")
    (lang_bank / "dsconfig.yaml").write_text("phonemes: phonemes.txt\n", encoding="utf-8")

    # Unsupported languages (should NEVER be collected or parsed; even an alias bomb in skipped ar dict isn't loaded)
    for skip_lang in ("ar", "be", "bg", "ko", "vi", "ru", "fr"):
        (lang_bank / "dsdur" / f"dsdict-{skip_lang}.yaml").write_text(
            "entries:\n  - grapheme: ignored\n    phonemes: [a]\n",
            encoding="utf-8",
        )
    # Supported languages + monolingual dsdict.yaml
    (lang_bank / "dsdur" / "dsdict-zh.yaml").write_text("entries:\n  - grapheme: ni\n    phonemes: [zh/a]\n", encoding="utf-8")
    (lang_bank / "dsdur" / "dsdict-ja.yaml").write_text("entries:\n  - grapheme: あ\n    phonemes: [ja/a]\n", encoding="utf-8")
    (lang_bank / "dsdur" / "dsdict-en.yaml").write_text("entries:\n  - grapheme: hi\n    phonemes: [en/aa]\n", encoding="utf-8")
    (lang_bank / "dsdict.yaml").write_text("entries:\n  - grapheme: mono\n    phonemes: [zh/a]\n", encoding="utf-8")

    collected_names = [p.name for p, _ in _collect_dsdict_files_by_priority(lang_bank)]
    assert "dsdict-zh.yaml" in collected_names
    assert "dsdict-ja.yaml" in collected_names
    assert "dsdict-en.yaml" in collected_names
    assert "dsdict.yaml" in collected_names
    for skip_lang in ("ar", "be", "bg", "ko", "vi", "ru", "fr"):
        assert f"dsdict-{skip_lang}.yaml" not in collected_names

    cfg = parse_bank_config(lang_bank, "lang_filter_bank")
    assert cfg.dsdicts["zh"]["ni"] == ["zh/a"]
    assert cfg.dsdicts["ja"]["あ"] == ["ja/a"]
    assert cfg.dsdicts["en"]["hi"] == ["en/aa"]
    assert cfg.dsdicts["default"]["mono"] == ["zh/a"]
    assert "ignored" not in cfg.dsdicts["default"]


def test_discover_bank_languages_no_openutau_en_false_positive_and_opencpop_probe(tmp_path: Path):
    from app.audio.diffsinger_catalog import _discover_bank_languages

    # 1. Monolingual Chinese bank (YiNing style): generic DiffSingerPhonemizer + custom phonemes filename in dsconfig.yaml
    yining_dir = tmp_path / "yining_like"
    yining_dir.mkdir()
    (yining_dir / "dsconfig.yaml").write_text("phonemes: Yining2Acu.phonemes.txt\n", encoding="utf-8")
    (yining_dir / "Yining2Acu.phonemes.txt").write_text(
        "SP\nAP\na\no\ne\ni\nu\nv\nang\neng\nong\niang\nuang\niong\nve\ni0\nir\n",
        encoding="utf-8",
    )
    assert _discover_bank_languages(
        yining_dir,
        phonemizer="OpenUtau.Core.DiffSinger.DiffSingerPhonemizer",
    ) == ["zh"]

    # 2. Chinese phonemizer class name must NOT pick up 'en' from 'OpenUtau'
    empty_dir = tmp_path / "zh_cls_only"
    empty_dir.mkdir()
    assert _discover_bank_languages(
        empty_dir,
        phonemizer="OpenUtau.Core.DiffSinger.DiffSingerChinesePhonemizer",
    ) == ["zh"]

    # 3. English phonemizer class name still detects 'en'
    assert _discover_bank_languages(
        empty_dir,
        phonemizer="OpenUtau.Core.DiffSinger.DiffSingerEnglishPhonemizer",
    ) == ["en"]

    # 4. Unprefixed Japanese bank with generic DiffSingerPhonemizer detects 'ja', not 'en'
    ja_dir = tmp_path / "ja_mono"
    ja_dir.mkdir()
    (ja_dir / "phonemes.txt").write_text(
        "SP\nAP\na\ni\nu\ne\no\ncl\nN\nky\nsh\nts\nry\n",
        encoding="utf-8",
    )
    assert _discover_bank_languages(
        ja_dir,
        phonemizer="OpenUtau.Core.DiffSinger.DiffSingerPhonemizer",
    ) == ["ja"]


def test_security_audit_v112_unc_pre_resolve_apostrophe_alias_and_hardening(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from app.audio import diffsinger_catalog as cat_mod
    from app.audio.diffsinger_catalog import _discover_bank_languages
    from app.audio.diffsinger_engine import _YamlAliasError, _parse_dsdict_fast

    # 1. [High #1] _discover_bank_languages must reject UNC/absolute/drive paths BEFORE .resolve()
    unc_bank = tmp_path / "unc_lang_bank"
    unc_bank.mkdir()
    (unc_bank / "dsconfig.yaml").write_text(
        'languages: "\\\\\\\\attacker.invalid\\\\share\\\\languages.json"\n'
        'phonemes: "//attacker.invalid/share/phonemes.txt"\n',
        encoding="utf-8",
    )

    resolve_hits: list[str] = []
    orig_resolve = Path.resolve

    def _spy_resolve(self: Path, *args: Any, **kwargs: Any) -> Path:
        s = str(self)
        if "attacker.invalid" in s or s.startswith("\\\\") or s.startswith("//"):
            resolve_hits.append(s)
        return orig_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", _spy_resolve)
    assert _discover_bank_languages(unc_bank) == ["ja"]
    assert resolve_hits == []  # Zero .resolve() calls on UNC targets!
    monkeypatch.setattr(Path, "resolve", orig_resolve)

    # Symlink/reparse dsmain/dsdur subdirs are ignored by _discover_bank_languages
    junc_bank = tmp_path / "junc_lang_bank"
    (junc_bank / "dsdur").mkdir(parents=True)
    (junc_bank / "dsdur" / "languages.json").write_text('{"zh": 1}', encoding="utf-8")
    (junc_bank / "dsdur" / "phonemes.txt").write_text("zh/a\n", encoding="utf-8")
    dsdur_res = (junc_bank / "dsdur").resolve()
    orig_is_reparse = cat_mod._is_reparse_or_symlink
    monkeypatch.setattr(
        cat_mod,
        "_is_reparse_or_symlink",
        lambda p: True if Path(p).resolve() == dsdur_res else orig_is_reparse(p),
    )
    assert _discover_bank_languages(junc_bank) == ["ja"]
    monkeypatch.setattr(cat_mod, "_is_reparse_or_symlink", orig_is_reparse)

    # Invalid preferred_id in get_installed_vocoder_dir must be safely skipped
    vb_root = tmp_path / "vb_voc_id"
    _install_synthetic_vocoder(vb_root, DEFAULT_VOCODER_ID)
    monkeypatch.setattr("app.audio.diffsinger_catalog.get_voicebanks_dir", lambda create=False: vb_root)
    mgr = VoicebankManager()
    found_v = mgr.get_installed_vocoder_dir(preferred_id="../evil")
    assert found_v == (vb_root / "vocoders" / DEFAULT_VOCODER_ID).resolve()

    # 2. [High #2] Mid-word apostrophes (don't / t') must NOT suppress YAML alias checks or break flow lists
    apostrophe_alias_1 = tmp_path / "ap_alias1.yaml"
    apostrophe_alias_1.write_text(
        "entries:\n"
        "- {grapheme: don't, phonemes: &p [en/d, en/ow]}\n"
        "- {grapheme: boom, phonemes: *p}\n",
        encoding="utf-8",
    )
    with pytest.raises(_YamlAliasError, match="YAML aliases are forbidden"):
        _parse_dsdict_fast(apostrophe_alias_1)

    apostrophe_alias_2 = tmp_path / "ap_alias2.yaml"
    apostrophe_alias_2.write_text(
        "entries:\n"
        "- grapheme: don't\n"
        "  phonemes: [t', *evil]\n",
        encoding="utf-8",
    )
    with pytest.raises(_YamlAliasError, match="YAML aliases are forbidden"):
        _parse_dsdict_fast(apostrophe_alias_2)

    # Flow list with palatalized/ejective apostrophe phonemes [t', d'] must parse cleanly into 2 phonemes
    ap_ok = tmp_path / "ap_ok.yaml"
    ap_ok.write_text(
        "entries:\n"
        "- grapheme: don't\n"
        "  phonemes: [t', d']\n"
        "- {grapheme: can't, phonemes: [k', t']}\n"
        "- grapheme: trailing_comma_space\n"
        "  phonemes: [zh/n, zh/i, ]\n"
        "- grapheme: odd_space\n"
        "  phonemes: [zh/n ,zh/i]\n",
        encoding="utf-8",
    )
    ap_entries, _, _, _, _ = _parse_dsdict_fast(ap_ok)
    assert ap_entries["don't"] == ["t'", "d'"]
    assert ap_entries["can't"] == ["k'", "t'"]
    assert ap_entries["trailing_comma_space"] == ["zh/n", "zh/i"]
    assert ap_entries["odd_space"] == ["zh/n", "zh/i"]

    # 3. [Medium #2/#4] Deduplicated large dsdict must NOT be polluted by a subsequent small lang override,
    #    and evict_bank must unconditionally bump _vocoder_gen[bank_id] for custom vocoder IDs
    dedup_bank = tmp_path / "dedup_cow_bank"
    (dedup_bank / "dsdur").mkdir(parents=True)
    (dedup_bank / "phonemes.txt").write_text("SP\nen/aa\n", encoding="utf-8")
    (dedup_bank / "dsconfig.yaml").write_text("phonemes: phonemes.txt\n", encoding="utf-8")
    large_body = "entries:\n" + "".join(f"- grapheme: item{i}\n  phonemes: [en/aa]\n" for i in range(2200))
    assert len(large_body.encode("utf-8")) >= 65536
    (dedup_bank / "dsdur" / "dsdict-en.yaml").write_text(large_body, encoding="utf-8")
    (dedup_bank / "dsdur" / "dsdict.yaml").write_text(large_body, encoding="utf-8")
    (dedup_bank / "dsdict-en.yaml").write_text(
        "entries:\n- grapheme: root_extra_en_only\n  phonemes: [en/aa]\n",
        encoding="utf-8",
    )
    dedup_cfg = parse_bank_config(dedup_bank, "dedup_cow_bank")
    assert "root_extra_en_only" in dedup_cfg.dsdicts["en"]
    assert "root_extra_en_only" not in dedup_cfg.dsdicts["default"]

    eng = DiffSingerEngine()
    eng.evict_bank("custom_vocoder_v2")
    assert eng._vocoder_gen["custom_vocoder_v2"] == 1


def _build_lang_sensitive_acoustic_onnx() -> bytes:
    """Acoustic ONNX where mel depends directly on languages & tokens so language switches change acoustic output."""
    init_axis2 = _onnx_tensor_proto("ls_axis2", np.array([2], dtype=np.int64))
    init_mel_w = _onnx_tensor_proto("ls_mel_w", np.linspace(0.001, 0.005, 128, dtype=np.float32).reshape(1, 1, 128))
    init_lang_scale = _onnx_tensor_proto("ls_lang_scale", np.array(0.15, dtype=np.float32))
    init_tok_scale = _onnx_tensor_proto("ls_tok_scale", np.array(0.005, dtype=np.float32))
    init_reduce_axes = _onnx_tensor_proto("ls_red_axes", np.array([1], dtype=np.int64))
    nodes = [
        _onnx_node("Unsqueeze", ["f0", "ls_axis2"], ["f0_3d"], "unsq_f0"),
        _onnx_node("Mul", ["f0_3d", "ls_mel_w"], ["mel_base"], "mul_mel"),
        _onnx_node("Cast", ["languages"], ["lang_f"], "cast_lang", [_onnx_attr_int("to", 1)]),
        _onnx_node("ReduceMean", ["lang_f", "ls_red_axes"], ["lang_mean"], "mean_lang"),
        _onnx_node("Mul", ["lang_mean", "ls_lang_scale"], ["lang_bias_2d"], "scale_lang"),
        _onnx_node("Unsqueeze", ["lang_bias_2d", "ls_axis2"], ["lang_bias_3d"], "unsq_lang"),
        _onnx_node("Cast", ["tokens"], ["tok_f"], "cast_tok", [_onnx_attr_int("to", 1)]),
        _onnx_node("ReduceMean", ["tok_f", "ls_red_axes"], ["tok_mean"], "mean_tok"),
        _onnx_node("Mul", ["tok_mean", "ls_tok_scale"], ["tok_bias_2d"], "scale_tok"),
        _onnx_node("Unsqueeze", ["tok_bias_2d", "ls_axis2"], ["tok_bias_3d"], "unsq_tok"),
        _onnx_node("Add", ["mel_base", "lang_bias_3d"], ["mel_1"], "add_lang"),
        _onnx_node("Add", ["mel_1", "tok_bias_3d"], ["mel"], "add_tok"),
    ]
    return _onnx_model(
        "acoustic_lang_sensitive",
        nodes=nodes,
        inputs=[
            _onnx_value_info("tokens", 7, [1, "P"]),
            _onnx_value_info("languages", 7, [1, "P"]),
            _onnx_value_info("durations", 7, [1, "P"]),
            _onnx_value_info("f0", 1, [1, "T"]),
            _onnx_value_info("spk_embed", 1, [1, "T", 16]),
            _onnx_value_info("energy", 1, [1, "T"]),
            _onnx_value_info("breathiness", 1, [1, "T"]),
            _onnx_value_info("voicing", 1, [1, "T"]),
            _onnx_value_info("tension", 1, [1, "T"]),
            _onnx_value_info("steps", 7, []),
            _onnx_value_info("depth", 1, []),
        ],
        outputs=[_onnx_value_info("mel", 1, [1, "T", 128])],
        initializers=[init_axis2, init_mel_w, init_lang_scale, init_tok_scale, init_reduce_axes],
        opset=18,
    )


def _build_mel_sensitive_vocoder_onnx(hop_size: int = 512, sample_rate: int = 44100) -> bytes:
    """Vocoder ONNX whose waveform amplitude scales with mel energy so acoustic differences show in WAV bytes."""
    init_axis2 = _onnx_tensor_proto("mv_axis2", np.array([2], dtype=np.int64))
    init_red2 = _onnx_tensor_proto("mv_red2", np.array([2], dtype=np.int64))
    phase_ramp = (2.0 * math.pi * np.arange(hop_size, dtype=np.float32) / float(sample_rate)).reshape(1, 1, hop_size)
    init_ramp = _onnx_tensor_proto("mv_ramp", phase_ramp)
    init_base_gain = _onnx_tensor_proto("mv_base_gain", np.array(0.2, dtype=np.float32))
    init_mel_gain = _onnx_tensor_proto("mv_mel_gain", np.array(0.25, dtype=np.float32))
    init_shape = _onnx_tensor_proto("mv_out_shape", np.array([1, -1], dtype=np.int64))
    nodes = [
        _onnx_node("Unsqueeze", ["f0", "mv_axis2"], ["f0_3d"], "unsq_vf0"),
        _onnx_node("Mul", ["f0_3d", "mv_ramp"], ["phase"], "mul_phase"),
        _onnx_node("Sin", ["phase"], ["sin_3d"], "sin_wave"),
        _onnx_node("ReduceMean", ["mel", "mv_red2"], ["mel_mean_3d"], "mean_mel"),
        _onnx_node("Mul", ["mel_mean_3d", "mv_mel_gain"], ["mel_amp"], "mul_mel_gain"),
        _onnx_node("Add", ["mel_amp", "mv_base_gain"], ["total_gain"], "add_gain"),
        _onnx_node("Mul", ["sin_3d", "total_gain"], ["wave_scaled"], "mul_gain"),
        _onnx_node("Reshape", ["wave_scaled", "mv_out_shape"], ["waveform"], "reshape_wave"),
    ]
    return _onnx_model(
        "mel_sensitive_vocoder",
        nodes=nodes,
        inputs=[
            _onnx_value_info("mel", 1, [1, "T", 128]),
            _onnx_value_info("f0", 1, [1, "T"]),
        ],
        outputs=[_onnx_value_info("waveform", 1, [1, "S"])],
        initializers=[init_axis2, init_red2, init_ramp, init_base_gain, init_mel_gain, init_shape],
        opset=18,
    )


def test_diffsinger_per_note_mixed_language_g2p_lang_id_and_cache_isolation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from app.audio.diffsinger_engine import _resolve_note_effective_language

    vb_root = tmp_path / "vb_mixed_lang"
    voc_dir = vb_root / "vocoders" / DEFAULT_VOCODER_ID
    voc_dir.mkdir(parents=True, exist_ok=True)
    (voc_dir / "vocoder.yaml").write_text(
        "name: mel_voc\nmodel: model.onnx\nsample_rate: 44100\nhop_size: 512\nnum_mel_bins: 128\nmel_base: e\n",
        encoding="utf-8",
    )
    (voc_dir / "model.onnx").write_bytes(_build_mel_sensitive_vocoder_onnx())
    monkeypatch.setattr("app.audio.diffsinger_catalog.get_voicebanks_dir", lambda create=False: vb_root)

    # Trilingual bank (zh=1, ja=2, en=3) with extra phonemes for 月 (zh/y zh/ve, ja/ts ja/u ja/k ja/i) & ka
    tri_dir = _create_synthetic_diffsinger_bank(
        vb_root / "singers" / "tri_mix",
        name="TriMix",
        prefixed=True,
        with_pitch_and_variance=False,
    )
    (tri_dir / "dsmain" / "acoustic.onnx").write_bytes(_build_lang_sensitive_acoustic_onnx())
    extra_phs = ["zh/y", "zh/ve", "zh/k", "ja/ts", "en/k"]
    (tri_dir / "phonemes.txt").write_text(
        (tri_dir / "phonemes.txt").read_text(encoding="utf-8") + "\n".join(extra_phs) + "\n",
        encoding="utf-8",
    )
    (tri_dir / "dsdict-zh.yaml").write_text(
        "entries:\n"
        "  - grapheme: ni\n    phonemes: [zh/n, zh/i]\n"
        "  - grapheme: yue\n    phonemes: [zh/y, zh/ve]\n"
        "  - grapheme: ka\n    phonemes: [zh/k, zh/a]\n"
        "symbols:\n"
        "  - symbol: zh/i\n    type: vowel\n"
        "  - symbol: zh/ve\n    type: vowel\n"
        "  - symbol: zh/a\n    type: vowel\n",
        encoding="utf-8",
    )
    (tri_dir / "dsdict-ja.yaml").write_text(
        "entries:\n"
        "  - grapheme: さ\n    phonemes: [ja/s, ja/a]\n"
        "  - grapheme: つ\n    phonemes: [ja/ts, ja/u]\n"
        "  - grapheme: き\n    phonemes: [ja/k, ja/i]\n"
        "  - grapheme: か\n    phonemes: [ja/k, ja/a]\n"
        "  - grapheme: ka\n    phonemes: [ja/k, ja/a]\n",
        encoding="utf-8",
    )
    (tri_dir / "dsdict-en.yaml").write_text(
        "entries:\n"
        "  - grapheme: star\n    phonemes: [en/s, en/t, en/aa, en/r]\n"
        "  - grapheme: ka\n    phonemes: [en/k, en/aa]\n",
        encoding="utf-8",
    )

    # Japanese-only prefixed bank to test safety compatibility fallback
    ja_only_dir = vb_root / "singers" / "ja_only_prefixed"
    ja_only_dir.mkdir(parents=True, exist_ok=True)
    (ja_only_dir / "phonemes.txt").write_text("SP\nAP\nja/a\nja/s\nja/k\nja/u\nja/r\n", encoding="utf-8")
    (ja_only_dir / "languages.json").write_text(json.dumps({"ja": 2}), encoding="utf-8")
    (ja_only_dir / "dsconfig.yaml").write_text(
        "phonemes: phonemes.txt\nlanguages: languages.json\nsample_rate: 44100\nhop_size: 512\n",
        encoding="utf-8",
    )

    # Unprefixed multilingual bank with languages.json (zh=1, ja=2) to verify note_lang cache separation
    unpref_dir = _create_synthetic_diffsinger_bank(
        vb_root / "singers" / "unpref_multi",
        name="UnprefMulti",
        prefixed=False,
        with_pitch_and_variance=False,
    )
    (unpref_dir / "dsmain" / "acoustic.onnx").write_bytes(_build_lang_sensitive_acoustic_onnx())
    (unpref_dir / "languages.json").write_text(json.dumps({"zh": 1, "ja": 2}), encoding="utf-8")
    (unpref_dir / "dsconfig.yaml").write_text(
        (unpref_dir / "dsconfig.yaml").read_text(encoding="utf-8") + "languages: languages.json\n",
        encoding="utf-8",
    )

    tri_cfg = parse_bank_config(tri_dir, "tri_mix")
    ja_only_cfg = parse_bank_config(ja_only_dir, "ja_only_prefixed")

    # 1. Priority & bank compatibility guard in _resolve_note_effective_language
    assert _resolve_note_effective_language(
        NoteItem(id="p1", start_pos=0, length=480, key_number=64, lyric="en/star", lyric_language="zh"),
        "ja",
        tri_cfg,
    ) == "en"
    assert _resolve_note_effective_language(
        NoteItem(id="p2", start_pos=0, length=480, key_number=64, lyric="你", lyric_language="zh"),
        "ja",
        tri_cfg,
    ) == "zh"
    assert _resolve_note_effective_language(
        NoteItem(id="p3", start_pos=0, length=480, key_number=64, lyric="さ", lyric_language=None),
        "ja",
        tri_cfg,
    ) == "ja"
    # Unsupported language on a ja-only prefixed bank safely falls back to 'ja'
    assert _resolve_note_effective_language(
        NoteItem(id="p4", start_pos=0, length=480, key_number=64, lyric="你", lyric_language="zh"),
        "zh",
        ja_only_cfg,
    ) == "ja"

    # 2. resolve_bank_g2p resolves zh + slur + ja + en + empty-en + Hanzi 月 (zh vs ja) in one sequence
    engine = DiffSingerEngine()
    mixed_g2p_notes = [
        NoteItem(id="m0", start_pos=0, length=480, key_number=64, lyric="你", lyric_language="zh"),
        NoteItem(id="m1", start_pos=480, length=480, key_number=64, lyric="-", is_slur=True),
        NoteItem(id="m2", start_pos=960, length=480, key_number=66, lyric="さ", lyric_language="ja"),
        NoteItem(id="m3", start_pos=1440, length=480, key_number=67, lyric="star", lyric_language="en"),
        NoteItem(id="m4", start_pos=1920, length=480, key_number=69, lyric="", lyric_language="en"),
        NoteItem(id="m5", start_pos=2400, length=480, key_number=64, lyric="月", lyric_language="zh"),
        NoteItem(id="m6", start_pos=2880, length=480, key_number=64, lyric="月", lyric_language="ja"),
    ]
    g2p_out = engine.resolve_bank_g2p(tri_dir, mixed_g2p_notes, language="ja")
    assert g2p_out == [
        ["zh/n", "zh/i"],
        ["zh/i"],
        ["ja/s", "ja/a"],
        ["en/s", "en/t", "en/aa", "en/r"],
        ["en/aa"],
        ["zh/y", "zh/ve"],
        ["ja/ts", "ja/u", "ja/k", "ja/i"],
    ]

    # 3. Single render_notes_to_wav call mixing zh + ja + en via NoteItem.lyric_language (no zh/ prefix)
    loaded, _ = engine._get_or_load_bank("tri_mix")
    ling_feeds: list[dict[str, Any]] = []
    ac_feeds: list[dict[str, Any]] = []
    loaded.linguistic_session = _wrap_session_capture(loaded.linguistic_session, ling_feeds)
    loaded.acoustic_session = _wrap_session_capture(loaded.acoustic_session, ac_feeds)

    tri_notes = [
        NoteItem(id="r0", start_pos=0, length=480, key_number=64, lyric="你", lyric_language="zh"),
        NoteItem(id="r1", start_pos=480, length=480, key_number=66, lyric="さ", lyric_language="ja"),
        NoteItem(id="r2", start_pos=960, length=480, key_number=67, lyric="star", lyric_language="en"),
    ]
    wav_mix = engine.render_notes_to_wav(
        "tri_mix",
        tri_notes,
        [TempoPoint(position=0, bpm=120.0)],
        language="ja",
    )
    assert wav_mix[:4] == b"RIFF"

    id_to_ph = {tid: ph for ph, tid in loaded.config.phoneme_to_id.items()}
    ac_tok_phs = [id_to_ph[t] for t in ac_feeds[0]["tokens"][0].tolist()]
    ac_langs = ac_feeds[0]["languages"][0].tolist()
    ling_langs = ling_feeds[0]["languages"][0].tolist()

    assert ac_tok_phs == [
        "SP", "zh/n", "zh/i", "ja/s", "ja/a", "en/s", "en/t", "en/aa", "en/r", "SP",
    ]
    assert ac_langs == [0, 1, 1, 2, 2, 3, 3, 3, 3, 0]
    # Stage 1 dsdur linguistic call omits tail SP per OpenUtau DiffSingerBasePhonemizer;
    # Stage 2/3 linguistic calls (if present) include tail SP.
    assert ling_langs == [0, 1, 1, 2, 2, 3, 3, 3, 3]
    if len(ling_feeds) > 1:
        assert ling_feeds[-1]["languages"][0].tolist() == [0, 1, 1, 2, 2, 3, 3, 3, 3, 0]

    # 4. Same note switching lyric_language produces distinct cache entries and distinct acoustic WAV output
    engine.clear_caches()
    ka_zh = [NoteItem(id="k1", start_pos=0, length=480, key_number=64, lyric="ka", lyric_language="zh")]
    ka_ja = [NoteItem(id="k1", start_pos=0, length=480, key_number=64, lyric="ka", lyric_language="ja")]
    ka_en = [NoteItem(id="k1", start_pos=0, length=480, key_number=64, lyric="ka", lyric_language="en")]
    tempos = [TempoPoint(position=0, bpm=120.0)]

    wav_ka_zh = engine.render_notes_to_wav("tri_mix", ka_zh, tempos, language="zh")
    wav_ka_ja = engine.render_notes_to_wav("tri_mix", ka_ja, tempos, language="zh")
    wav_ka_en = engine.render_notes_to_wav("tri_mix", ka_en, tempos, language="zh")
    assert wav_ka_zh != wav_ka_ja
    assert wav_ka_ja != wav_ka_en
    assert wav_ka_zh != wav_ka_en
    assert len(engine._wav_cache) == 3

    # Identical Hanzi '月' rendered as zh vs ja produces different WAV bytes
    yue_zh = [NoteItem(id="y1", start_pos=0, length=480, key_number=64, lyric="月", lyric_language="zh")]
    yue_ja = [NoteItem(id="y1", start_pos=0, length=480, key_number=64, lyric="月", lyric_language="ja")]
    wav_yue_zh = engine.render_notes_to_wav("tri_mix", yue_zh, tempos, language="zh")
    wav_yue_ja = engine.render_notes_to_wav("tri_mix", yue_ja, tempos, language="zh")
    assert wav_yue_zh != wav_yue_ja

    # Unprefixed multilingual bank where 'ka' maps to identical phonemes ('k', 'a') in both zh and ja:
    # cache_sig_notes includes note_lang so zh vs ja never collides in WAV cache and yields different WAV!
    wav_unpref_zh = engine.render_notes_to_wav("unpref_multi", ka_zh, tempos, language="zh")
    wav_unpref_ja = engine.render_notes_to_wav("unpref_multi", ka_ja, tempos, language="zh")
    assert wav_unpref_zh != wav_unpref_ja


def test_diffsinger_v4_xsampa_non_pollution_case_guard_and_lang_isolated_replacements(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from app.audio.diffsinger_engine import _exact_phoneme_in_vocab, resolve_note_phonemes
    from app.core.models import EngineType, VocalRulesConfig
    from app.japanese.aligner import align_structured_slots, auto_detect_structure

    vb_root = tmp_path / "vb_chiaki_regression"
    _install_synthetic_vocoder(vb_root, DEFAULT_VOCODER_ID)
    monkeypatch.setattr("app.audio.diffsinger_catalog.get_voicebanks_dir", lambda create=False: vb_root)

    # Simulate a Chiaki-like multilingual bank where dsdict-en.yaml declares 40+ bare-consonant
    # replacements (`s -> en/s`, `k -> en/k`, `m -> en/m`, `n -> en/n`, `r -> en/r`, etc.),
    # while ja/zh vocab has its own `ja/s`, `ja/k`, `ja/m`, `ja/n`, `ja/sh`, `ja/ny`, `ja/y`, `ja/j`, `ja/u`, `zh/s`, `zh/k`.
    bank_dir = _create_synthetic_diffsinger_bank(
        vb_root / "singers" / "chiaki_like",
        name="ChiakiLike",
        prefixed=True,
        with_pitch_and_variance=False,
    )
    extra_phs = [
        "ja/m", "ja/n", "ja/sh", "ja/ny", "ja/y", "ja/j", "ja/ts", "ja/h", "ja/hy",
        "zh/s", "zh/k", "zh/y", "zh/ve",
        "en/k", "en/m", "en/n",
    ]
    (bank_dir / "phonemes.txt").write_text(
        (bank_dir / "phonemes.txt").read_text(encoding="utf-8") + "\n".join(extra_phs) + "\n",
        encoding="utf-8",
    )
    (bank_dir / "dsdict-en.yaml").write_text(
        "entries:\n"
        "  - grapheme: star\n    phonemes: [s, t, aa, r]\n"
        "replacements:\n"
        "  - {from: s, to: en/s}\n"
        "  - {from: k, to: en/k}\n"
        "  - {from: m, to: en/m}\n"
        "  - {from: n, to: en/n}\n"
        "  - {from: r, to: en/r}\n",
        encoding="utf-8",
    )
    (bank_dir / "dsdict-ja.yaml").write_text(
        "entries:\n"
        "  - grapheme: さ\n    phonemes: [s, a]\n"
        "  - grapheme: か\n    phonemes: [k, a]\n"
        "  - grapheme: く\n    phonemes: [k, u]\n"
        "  - grapheme: ら\n    phonemes: [r, a]\n"
        "  - grapheme: う\n    phonemes: [u]\n"
        "  - grapheme: す\n    phonemes: [s, u]\n"
        "  - grapheme: つ\n    phonemes: [ts, u]\n"
        "  - grapheme: ぬ\n    phonemes: [n, u]\n"
        "  - grapheme: む\n    phonemes: [m, u]\n"
        "  - grapheme: し\n    phonemes: [sh, i]\n"
        "  - grapheme: や\n    phonemes: [y, a]\n"
        "  - grapheme: ゆ\n    phonemes: [y, u]\n"
        "  - grapheme: に\n    phonemes: [ny, i]\n"
        "  - grapheme: き\n    phonemes: [k, i]\n",
        encoding="utf-8",
    )
    (bank_dir / "dsdict-zh.yaml").write_text(
        "entries:\n"
        "  - grapheme: sa\n    phonemes: [s, a]\n"
        "  - grapheme: yue\n    phonemes: [zh/y, zh/ve]\n",
        encoding="utf-8",
    )

    cfg = parse_bank_config(bank_dir, "chiaki_like")
    # 1. Replacements must be strictly isolated by language bucket
    assert cfg.replacements_by_lang["en"]["s"] == "en/s"
    assert "s" not in cfg.replacements_by_lang["ja"]
    assert "s" not in cfg.replacements_by_lang["zh"]

    # 2. _exact_phoneme_in_vocab must NEVER fold uppercase X-SAMPA M/S/J/C into lowercase m/s/j/c
    assert _exact_phoneme_in_vocab("M", "ja", cfg.phoneme_to_id, cfg.lang_prefixes) is None
    assert _exact_phoneme_in_vocab("S", "ja", cfg.phoneme_to_id, cfg.lang_prefixes) is None
    assert _exact_phoneme_in_vocab("J", "ja", cfg.phoneme_to_id, cfg.lang_prefixes) is None
    assert _exact_phoneme_in_vocab("N", "ja", cfg.phoneme_to_id, cfg.lang_prefixes) == ("ja/N", cfg.phoneme_to_id["ja/N"])

    # Explicit custom_phoneme with uppercase X-SAMPA still falls back to true phonetic equivalents (M->u, S->sh, J->ny)
    lv = ("ja/a", cfg.phoneme_to_id["ja/a"])
    phs_m, _ = resolve_note_phonemes("く", language="ja", is_slur=False, explicit_phoneme="k M", last_vowel_token=lv, config=cfg)
    assert [p for p, _ in phs_m] == ["ja/k", "ja/u"]
    phs_s, _ = resolve_note_phonemes("し", language="ja", is_slur=False, explicit_phoneme="S i", last_vowel_token=lv, config=cfg)
    assert [p for p, _ in phs_s] == ["ja/sh", "ja/i"]
    phs_j, _ = resolve_note_phonemes("に", language="ja", is_slur=False, explicit_phoneme="J i", last_vowel_token=lv, config=cfg)
    assert [p for p, _ in phs_j] == ["ja/ny", "ja/i"]

    # 3. End-to-end align_structured_slots (default V4 rules!) -> resolve_bank_g2p -> render_notes_to_wav
    #    Verify none of the 12 common kana get polluted by V4 X-SAMPA ('k M', 'S i', 'j a', 'J i', '4 a')
    #    AND none of ja/zh consonants get hijacked by dsdict-en.yaml's `s->en/s`, `k->en/k`, `r->en/r`!
    kana_list = ["さ", "く", "ら", "か", "う", "す", "つ", "ぬ", "む", "し", "や", "ゆ", "に"]
    all_notes = [
        NoteItem(id=f"c_{i}", start_pos=i * 480, length=460, key_number=64, velocity=88)
        for i in range(len(kana_list) + 2)
    ]
    # Put zh '洒' and en 'star' after a phrase gap so we test 3 slots together
    all_notes[-2].start_pos = (len(kana_list) + 1) * 480
    all_notes[-1].start_pos = (len(kana_list) + 3) * 480
    secs, slots = auto_detect_structure(all_notes, phrase_gap_ticks=360, section_gap_ticks=4000, preserve_lyrics=False)
    assert len(slots) == 3
    slots[0].lyric_language = "ja"
    slots[0].lyric_text = "".join(kana_list)
    slots[1].lyric_language = "zh"
    slots[1].lyric_text = "洒"
    slots[2].lyric_language = "en"
    slots[2].lyric_text = "star"

    v4_rules = VocalRulesConfig(lyric_language="ja", target_engine=EngineType.V4)
    aligned = align_structured_slots(all_notes, secs, slots, v4_rules)
    # Confirm V4 aligner indeed produced X-SAMPA phonemes on Japanese notes (e.g. 'k M', 'S i', 'J i', '4 a')
    assert aligned.notes[1].phoneme == "k M"
    assert aligned.notes[2].phoneme == "4 a"
    assert aligned.notes[9].phoneme == "S i"
    assert aligned.notes[10].phoneme == "j a"
    assert aligned.notes[12].phoneme == "J i"

    # Materialize slot languages onto notes (as frontend/verifier does before DiffSinger render)
    slot_lang_map = {sl.id: sl.lyric_language for sl in aligned.slots}
    render_notes = [
        n.model_copy(update={"lyric_language": n.lyric_language or slot_lang_map.get(n.slot_id or "") or "ja"})
        for n in aligned.notes
    ]

    engine = DiffSingerEngine()
    g2p_res = engine.resolve_bank_g2p(bank_dir, render_notes, language="ja")
    assert g2p_res == [
        ["ja/s", "ja/a"],   # さ (NOT en/s!)
        ["ja/k", "ja/u"],   # く (NOT ja/m, NOT en/k!)
        ["ja/r", "ja/a"],   # ら (NOT en/r!)
        ["ja/k", "ja/a"],   # か (NOT en/k!)
        ["ja/u"],           # う (NOT ja/m!)
        ["ja/s", "ja/u"],   # す (NOT ja/m, NOT en/s!)
        ["ja/ts", "ja/u"],  # つ (NOT ja/m!)
        ["ja/n", "ja/u"],   # ぬ (NOT ja/m, NOT en/n!)
        ["ja/m", "ja/u"],   # む (NOT ja/m ja/m!)
        ["ja/sh", "ja/i"],  # し (NOT ja/s!)
        ["ja/y", "ja/a"],   # や (NOT ja/j!)
        ["ja/y", "ja/u"],   # ゆ (NOT ja/j ja/m!)
        ["ja/ny", "ja/i"],  # に (NOT ja/j!)
        ["zh/s", "zh/a"],   # 洒 (NOT en/s!)
        ["en/s", "en/t", "en/aa", "en/r"],  # star (uses dsdict-en replacements!)
    ]

    # Verify acoustic session receives pure ja lang_id=2 for all ja notes, zh=1 for 洒, en=3 for star
    loaded, _ = engine._get_or_load_bank("chiaki_like")
    ac_feeds: list[dict[str, Any]] = []
    loaded.acoustic_session = _wrap_session_capture(loaded.acoustic_session, ac_feeds)
    wav = engine.render_notes_to_wav("chiaki_like", render_notes, [TempoPoint(position=0, bpm=120.0)], language="ja")
    assert wav[:4] == b"RIFF"

    id_to_ph = {tid: ph for ph, tid in loaded.config.phoneme_to_id.items()}
    ac_phs = [id_to_ph[t] for t in ac_feeds[0]["tokens"][0].tolist()]
    ac_lids = ac_feeds[0]["languages"][0].tolist()
    for ph, lid in zip(ac_phs, ac_lids):
        if ph.startswith("ja/"):
            assert lid == 2, f"Expected ja lang_id=2 for {ph}, got {lid}"
        elif ph.startswith("zh/"):
            assert lid == 1, f"Expected zh lang_id=1 for {ph}, got {lid}"
        elif ph.startswith("en/"):
            assert lid == 3, f"Expected en lang_id=3 for {ph}, got {lid}"
        else:
            assert ph == "SP" and lid == 0

    # User explicit custom_phoneme on a Japanese note is STILL respected even when raw_lyr is present
    custom_ja = [
        NoteItem(id="cp1", start_pos=0, length=480, key_number=64, lyric="さ", custom_phoneme="ja/k ja/a", lyric_language="ja"),
        NoteItem(id="cp2", start_pos=480, length=480, key_number=64, lyric="月", phoneme="ts M k' i", lyric_language="ja"),
    ]
    assert engine.resolve_bank_g2p(bank_dir, custom_ja, language="ja") == [
        ["ja/k", "ja/a"],
        ["ja/ts", "ja/u", "ja/k", "ja/i"],
    ]


def test_diffsinger_uppercase_arpabet_english_vocab_preserves_s_z_m_n(tmp_path: Path):
    from app.audio.diffsinger_engine import _exact_phoneme_in_vocab, _resolve_phoneme_in_vocab_dict

    engine = DiffSingerEngine()
    en_words = [
        NoteItem(id="u0", start_pos=0, length=480, key_number=64, lyric="say", lyric_language="en"),
        NoteItem(id="u1", start_pos=480, length=480, key_number=64, lyric="me", lyric_language="en"),
        NoteItem(id="u2", start_pos=960, length=480, key_number=64, lyric="sun", lyric_language="en"),
        NoteItem(id="u3", start_pos=1440, length=480, key_number=64, lyric="eyes", lyric_language="en"),
        NoteItem(id="u4", start_pos=1920, length=480, key_number=64, lyric="no", lyric_language="en"),
    ]

    # 1. Prefixed multilingual bank with uppercase English ARPABET (en/S, en/Z, en/M, en/N)
    #    coexisting with lowercase Japanese consonants (ja/s, ja/m, ja/n, ja/u)
    pref_dir = tmp_path / "en_upper_pref"
    pref_dir.mkdir(parents=True)
    (pref_dir / "phonemes.txt").write_text(
        "\n".join([
            "SP", "AP",
            "en/S", "en/Z", "en/M", "en/N", "en/EY", "en/IY", "en/AH", "en/AY", "en/OW",
            "ja/s", "ja/m", "ja/n", "ja/u", "ja/a", "ja/k",
        ]) + "\n",
        encoding="utf-8",
    )
    (pref_dir / "languages.json").write_text(json.dumps({"en": 1, "ja": 2}), encoding="utf-8")
    (pref_dir / "dsconfig.yaml").write_text(
        "phonemes: phonemes.txt\nlanguages: languages.json\nsample_rate: 44100\nhop_size: 512\n",
        encoding="utf-8",
    )

    pref_phs = engine.resolve_bank_g2p(pref_dir, en_words, language="en")
    assert pref_phs == [
        ["en/S", "en/EY"],
        ["en/M", "en/IY"],
        ["en/S", "en/AH", "en/N"],
        ["en/AY", "en/Z"],
        ["en/N", "en/OW"],
    ]

    # Cross-language prefixed tokens (en/s, en/z, en/m, en/n) passed under default language='ja'
    # must extract eff_lang='en' and resolve to en/S, en/Z, en/M, en/N (NOT ja/s or None!)
    pref_cfg = parse_bank_config(pref_dir, "en_upper_pref")
    for raw_tok, exp in (("en/s", "en/S"), ("en/z", "en/Z"), ("en/m", "en/M"), ("en/n", "en/N")):
        hit = _exact_phoneme_in_vocab(raw_tok, "ja", pref_cfg.phoneme_to_id, pref_cfg.lang_prefixes)
        assert hit is not None and hit[0] == exp
        hit_dict = _resolve_phoneme_in_vocab_dict(raw_tok, "ja", pref_cfg.phoneme_to_id, pref_cfg.lang_prefixes)
        assert hit_dict is not None and hit_dict[0] == exp

    # Cross-language prefixed token ja/M passed under language='en' must still respect ja case guard (M -> ja/u, NOT ja/m)
    hit_ja_m = _resolve_phoneme_in_vocab_dict("ja/M", "en", pref_cfg.phoneme_to_id, pref_cfg.lang_prefixes)
    assert hit_ja_m is not None and hit_ja_m[0] == "ja/u"

    # Cross-language prefixed lyrics inside a Japanese-default track
    cross_notes = [
        NoteItem(id="c0", start_pos=0, length=480, key_number=64, lyric="en/say"),
        NoteItem(id="c1", start_pos=480, length=480, key_number=64, lyric="en/me"),
        NoteItem(id="c2", start_pos=960, length=480, key_number=64, lyric="[en/s en/ah en/n]"),
        NoteItem(id="c3", start_pos=1440, length=480, key_number=64, lyric="[en/ay en/z]"),
    ]
    assert engine.resolve_bank_g2p(pref_dir, cross_notes, language="ja") == [
        ["en/S", "en/EY"],
        ["en/M", "en/IY"],
        ["en/S", "en/AH", "en/N"],
        ["en/AY", "en/Z"],
    ]

    # 2. Unprefixed English bank with bare uppercase ARPABET (S, Z, M, N, EY, IY, AH, AY, OW)
    bare_dir = tmp_path / "en_upper_bare"
    bare_dir.mkdir(parents=True)
    (bare_dir / "phonemes.txt").write_text(
        "\n".join(["SP", "AP", "S", "Z", "M", "N", "EY", "IY", "AH", "AY", "OW"]) + "\n",
        encoding="utf-8",
    )
    (bare_dir / "dsconfig.yaml").write_text(
        "phonemes: phonemes.txt\nsample_rate: 44100\nhop_size: 512\n",
        encoding="utf-8",
    )
    bare_phs = engine.resolve_bank_g2p(bare_dir, en_words, language="en")
    assert bare_phs == [
        ["S", "EY"],
        ["M", "IY"],
        ["S", "AH", "N"],
        ["AY", "Z"],
        ["N", "OW"],
    ]


def test_lunai_configs_layout_discovery_and_vocoder_security(tmp_path: Path):
    from app.audio.diffsinger_catalog import (
        _has_local_vocoder,
        _locate_voicebank_root,
        inspect_voicebank_dir,
    )

    bank = tmp_path / "lunai_bank"
    files_dir = bank / "files"
    voc_bin_dir = bank / "tgm_hifigan"
    cfg_dir = bank / "configs"
    dur_dir = cfg_dir / "dsdur"
    emb_dir = cfg_dir / "embeds"
    dsvoc_dir = cfg_dir / "dsvocoder"
    for d in (files_dir, voc_bin_dir, cfg_dir, dur_dir, emb_dir, dsvoc_dir):
        d.mkdir(parents=True)

    (files_dir / "acoustic.onnx").write_bytes(b"fake-acoustic")
    (files_dir / "dur.onnx").write_bytes(b"fake-dur")
    (files_dir / "phonemes.json").write_text(json.dumps({"SP": 0, "ja/a": 1, "ja/k": 2}), encoding="utf-8")
    (files_dir / "languages.json").write_text(json.dumps({"ja": 0}), encoding="utf-8")
    (voc_bin_dir / "tgm_hifigan_v110.onnx").write_bytes(b"fake-vocoder")
    (cfg_dir / "character.yaml").write_text(
        "name: Test Lunai v170\nauthor: LUNAI Project\n",
        encoding="utf-8",
    )
    (cfg_dir / "dsconfig.yaml").write_text(
        "acoustic: ../files/acoustic.onnx\n"
        "phonemes: ../files/phonemes.json\n"
        "languages: ../files/languages.json\n"
        "vocoder: dsvocoder\n"
        "sample_rate: 44100\n"
        "hop_size: 512\n"
        "speakers:\n"
        "  - embeds/standard\n",
        encoding="utf-8",
    )
    (dur_dir / "dsconfig.yaml").write_text(
        "dur: ../../files/dur.onnx\n"
        "phonemes: ../../files/phonemes.json\n",
        encoding="utf-8",
    )
    (dur_dir / "dsdict-ja.yaml").write_text(
        "entries:\n"
        "  - grapheme: a\n"
        "    phonemes: [ja/a]\n",
        encoding="utf-8",
    )
    (emb_dir / "standard.emb").write_bytes(b"\x00" * 16)
    (dsvoc_dir / "vocoder.yaml").write_text(
        "name: tgm_hifigan_v110\n"
        "model: ../../tgm_hifigan/tgm_hifigan_v110.onnx\n"
        "sample_rate: 44100\n"
        "hop_size: 512\n"
        "num_mel_bins: 128\n",
        encoding="utf-8",
    )

    assert _locate_voicebank_root(bank) == bank
    meta = inspect_voicebank_dir(bank, "test_lunai")
    assert meta["name"] == "Test Lunai v170"
    assert meta["has_local_vocoder"] is True
    assert meta["requires_vocoder"] is False
    assert "standard" in meta["speakers"]
    assert "ja" in meta["languages"]

    cfg = parse_bank_config(bank, "test_lunai")
    assert cfg.acoustic_path == (files_dir / "acoustic.onnx").resolve()
    assert cfg.dur_path == (files_dir / "dur.onnx").resolve()
    assert cfg.local_vocoder_dir == dsvoc_dir.resolve()
    assert "a" in cfg.dsdicts["ja"]

    # Security check: path traversal escaping bank root must be strictly blocked
    outside = tmp_path / "outside.onnx"
    outside.write_bytes(b"evil")
    (dsvoc_dir / "vocoder.yaml").write_text(
        "name: escape\n"
        "model: ../../../outside.onnx\n"
        "sample_rate: 44100\n"
        "hop_size: 512\n"
        "num_mel_bins: 128\n",
        encoding="utf-8",
    )
    assert _has_local_vocoder(bank) is False
    cfg_evil = parse_bank_config(bank, "test_lunai")
    assert cfg_evil.local_vocoder_dir is None









