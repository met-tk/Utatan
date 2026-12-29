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


def _build_acoustic_onnx() -> bytes:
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
    return _onnx_model(
        "acoustic",
        nodes=nodes,
        inputs=[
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
            _onnx_value_info("steps", 7, []),
            _onnx_value_info("depth", 1, []),
            _onnx_value_info("speedup", 7, []),
        ],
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
    ]
    assert [entry["id"] for entry in BUILTIN_SINGER_CATALOG] == expected_ids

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
    assert by_id["apollo"]["languages"] == ["en"]

    voc_ids = [v["id"] for v in VOCODER_CATALOG]
    assert "pc_nsf_hifigan" in voc_ids
    assert "chiaki_vocoder" in voc_ids

    # VOICEVOX built-in singers must expose languages: ["ja"]
    status = embedded_singer.get_status(block_if_unloaded=True)
    assert status["ready"] is True
    assert len(status["singers"]) >= 30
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

    state0 = mgr.enqueue_downloads(["tiger"], use_mirrors=False)
    assert "pc_nsf_hifigan" in state0["downloads"]
    assert "tiger" in state0["downloads"]

    # Wait for worker thread to finish both downloads
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        st = mgr.get_catalog_state()
        if (
            st["downloads"].get("pc_nsf_hifigan", {}).get("status") == "completed"
            and st["downloads"].get("tiger", {}).get("status") == "completed"
        ):
            break
        time.sleep(0.05)

    final_st = mgr.get_catalog_state()
    assert final_st["vocoder"]["installed"] is True
    assert any(b["id"] == "tiger" for b in final_st["installed_banks"])
    # Verify pc_nsf_hifigan was downloaded BEFORE tiger
    assert "pc_nsf_hifigan" in requested_urls[0]
    assert "TIGER_DS_v106_PACK.zip" in requested_urls[1]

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
    assert len(refreshed["catalog"]) == 11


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
    # 1.5s notes (~66150 samples) + 14 tail-out frames (~7168 samples) = ~73318 samples (no 116ms extra lead-in)
    assert 66000 <= n_frames <= 76000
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
        "max_depth: 500.0\n",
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
    assert len(st_no_consensus["catalog"]) == 11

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

