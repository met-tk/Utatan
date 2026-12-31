"""Unit and API tests for voicebank standalone portrait resolution, security guardrails, and endpoints."""

from __future__ import annotations

import io
import math
import os
import socket
import struct
import wave
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api import routes as api_routes
from app.audio import diffsinger_catalog as ds_catalog
from app.audio.diffsinger_catalog import (
    BUILTIN_SINGER_CATALOG,
    DEFAULT_PORTRAIT_OPACITY,
    MAX_PORTRAIT_BYTES,
    VoicebankManager,
    detect_image_mime,
    fetch_and_cache_remote_portrait,
    inspect_voicebank_dir,
    read_safe_portrait_file,
    resolve_voicebank_portrait,
    validate_portrait_origin_url,
)
from app.audio.utau_voicebank import load_utau_voicebank
from app.core.security import SESSION_TOKEN, authorize_voicebank_dir, clear_authorized_paths
from app.main import app

client = TestClient(app)
AUTH_HEADERS = {"X-Utatan-Token": SESSION_TOKEN}


def _make_png_bytes(width: int = 16, height: int = 24, payload_pad: int = 0) -> bytes:
    """Create a minimal valid RGBA PNG byte stream with exact IHDR dimensions."""
    sig = b"\x89PNG\r\n\x1a\n"

    def _chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    raw_scanlines = b"".join(b"\x00" + b"\x00\x00\x00\xff" * width for _ in range(height))
    idat = zlib.compress(raw_scanlines)
    chunks = [sig, _chunk(b"IHDR", ihdr), _chunk(b"IDAT", idat)]
    if payload_pad > 0:
        chunks.append(_chunk(b"tEXt", b"pad\x00" + (b"x" * payload_pad)))
    chunks.append(_chunk(b"IEND", b""))
    return b"".join(chunks)


def _make_webp_bytes(width: int = 320, height: int = 640) -> bytes:
    """Create a minimal valid VP8X WebP header + payload."""
    vp8x_payload = bytearray(10)
    vp8x_payload[0] = 0x10  # alpha bit
    vp8x_payload[4:7] = (width - 1).to_bytes(3, "little")
    vp8x_payload[7:10] = (height - 1).to_bytes(3, "little")
    body = b"WEBP" + b"VP8X" + struct.pack("<I", len(vp8x_payload)) + bytes(vp8x_payload)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _make_jpeg_bytes(extra: int = 32) -> bytes:
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + (b"\x00" * extra) + b"\xff\xd9"


def _make_bmp_bytes(width: int = 64, height: int = 64) -> bytes:
    dib = struct.pack("<IiiHHIIiiII", 40, width, height, 1, 24, 0, 16, 2835, 2835, 0, 0)
    pixels = b"\x00" * 16
    total = 14 + len(dib) + len(pixels)
    hdr = b"BM" + struct.pack("<IHHI", total, 0, 0, 14 + len(dib))
    return hdr + dib + pixels


def _create_minimal_diffsinger_bank(bank_dir: Path, *, with_configs_dir: bool = False) -> Path:
    bank_dir.mkdir(parents=True, exist_ok=True)
    if with_configs_dir:
        cfg_dir = bank_dir / "configs"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        (cfg_dir / "dsconfig.yaml").write_text("phonemes: phonemes.txt\n", encoding="utf-8")
        (cfg_dir / "acoustic.onnx").write_bytes(b"ONNX_STUB")
    else:
        (bank_dir / "dsconfig.yaml").write_text("phonemes: phonemes.txt\n", encoding="utf-8")
        (bank_dir / "acoustic.onnx").write_bytes(b"ONNX_STUB")
    return bank_dir


def _write_mini_utau_bank(root: Path, *, char_txt: str = "name=MiniUtau\n") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    if char_txt is not None:
        (root / "character.txt").write_text(char_txt, encoding="utf-8")
    n = 4410
    frames = struct.pack(
        f"<{n}h",
        *(int(0.4 * 32767 * math.sin(2.0 * math.pi * 261.63 * i / 44100)) for i in range(n)),
    )
    with wave.open(str(root / "a.wav"), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(44100)
        wf.writeframes(frames)
    (root / "oto.ini").write_text("a.wav=あ,0,20,-50,10,5\n", encoding="utf-8")
    return root


def test_detect_image_mime_magic_headers():
    assert detect_image_mime(_make_png_bytes()) == "image/png"
    assert detect_image_mime(_make_webp_bytes()) == "image/webp"
    assert detect_image_mime(_make_jpeg_bytes()) == "image/jpeg"
    assert detect_image_mime(_make_bmp_bytes()) == "image/bmp"
    assert detect_image_mime(b"<html>not an image</html>") is None
    assert detect_image_mime(b"RIFF\x10\x00\x00\x00WAVEfmt ") is None
    assert detect_image_mime(b"") is None


def test_character_yaml_same_dir_and_parent_relative_portrait(tmp_path: Path):
    # 1. Root character.yaml with same-dir portrait, opacity clamping, and positive height
    bank_a = _create_minimal_diffsinger_bank(tmp_path / "bank_a")
    (bank_a / "portrait.png").write_bytes(_make_png_bytes(400, 800))
    (bank_a / "icon.png").write_bytes(_make_png_bytes(128, 128))
    (bank_a / "character.yaml").write_text(
        "name: BankA\nimage: icon.png\nportrait: portrait.png\nportrait_opacity: 1.8\nportrait_height: 720\n",
        encoding="utf-8",
    )
    meta_a = resolve_voicebank_portrait(bank_a)
    assert meta_a["has_portrait"] is True
    assert meta_a["portrait_kind"] == "portrait"
    assert meta_a["path"] == (bank_a / "portrait.png").resolve()
    assert meta_a["portrait_opacity"] == 1.0
    assert meta_a["portrait_height"] == 720

    # 2. configs/character.yaml with legal "../<file>.webp" (LUNAI karasu_yuutsukoe layout)
    bank_b = _create_minimal_diffsinger_bank(tmp_path / "karasu_yuutsukoe", with_configs_dir=True)
    webp_file = bank_b / "Karasu Yuutsukoe by rev_bmp.webp"
    webp_file.write_bytes(_make_webp_bytes(600, 1200))
    (bank_b / "configs" / "icon.png").write_bytes(_make_png_bytes(128, 128))
    (bank_b / "configs" / "character.yaml").write_text(
        'name: Karasu Yuutsukoe\n'
        'image: icon.png\n'
        'portrait: "../Karasu Yuutsukoe by rev_bmp.webp"\n'
        'portrait_opacity: 0.02\n'
        'portrait_height: 0\n',
        encoding="utf-8",
    )
    meta_b = resolve_voicebank_portrait(bank_b)
    assert meta_b["has_portrait"] is True
    assert meta_b["portrait_kind"] == "portrait"
    assert meta_b["path"] == webp_file.resolve()
    assert meta_b["portrait_opacity"] == 0.1  # clamped from 0.02 -> 0.1
    assert meta_b["portrait_height"] is None  # 0 treated as auto

    info_b = inspect_voicebank_dir(bank_b, "karasu_yuutsukoe")
    assert info_b["has_portrait"] is True
    assert info_b["portrait_kind"] == "portrait"
    assert info_b["portrait_opacity"] == 0.1
    assert info_b["portrait_height"] is None
    assert info_b["portrait_url"].startswith("/api/voicebank/diffsinger/karasu_yuutsukoe/portrait?v=")


def test_traversal_escape_forged_header_symlink_and_oversize_rejected(tmp_path: Path, monkeypatch):
    # Place a valid PNG outside bank_dir so traversal would hit a real file if unguarded
    outside_png = tmp_path / "outside_secret.png"
    outside_png.write_bytes(_make_png_bytes(500, 800))

    # 1. ../../ traversal from configs/character.yaml is strictly blocked
    bank_escape = _create_minimal_diffsinger_bank(tmp_path / "bank_escape", with_configs_dir=True)
    (bank_escape / "configs" / "character.yaml").write_text(
        'portrait: "../../outside_secret.png"\nimage: "/etc/passwd"\n',
        encoding="utf-8",
    )
    meta_esc = resolve_voicebank_portrait(bank_escape)
    assert meta_esc["has_portrait"] is False
    assert meta_esc["path"] is None
    assert meta_esc["portrait_kind"] is None
    assert meta_esc["portrait_opacity"] == DEFAULT_PORTRAIT_OPACITY

    # 2. Forged magic header (.png containing HTML or JPEG bytes) is rejected
    bank_forged = _create_minimal_diffsinger_bank(tmp_path / "bank_forged")
    (bank_forged / "fake_html.png").write_bytes(b"<!DOCTYPE html><script>alert(1)</script>")
    (bank_forged / "mismatch.png").write_bytes(_make_jpeg_bytes())
    (bank_forged / "character.yaml").write_text("portrait: fake_html.png\nimage: mismatch.png\n", encoding="utf-8")
    meta_forged = resolve_voicebank_portrait(bank_forged)
    assert meta_forged["has_portrait"] is False
    assert meta_forged["path"] is None
    assert read_safe_portrait_file(bank_forged / "fake_html.png", bank_forged) is None
    assert read_safe_portrait_file(bank_forged / "mismatch.png", bank_forged) is None

    # 3. Reparse point / symlink portrait file is rejected
    bank_sym = _create_minimal_diffsinger_bank(tmp_path / "bank_sym")
    sym_target = bank_sym / "portrait.png"
    sym_target.write_bytes(_make_png_bytes(300, 600))
    (bank_sym / "character.yaml").write_text("portrait: portrait.png\n", encoding="utf-8")

    orig_lstat = Path.lstat

    def _fake_reparse_lstat(self: Path):
        real = orig_lstat(self)
        if self.resolve() == sym_target.resolve():
            return SimpleNamespace(
                st_mode=real.st_mode,
                st_nlink=real.st_nlink,
                st_size=real.st_size,
                st_mtime_ns=real.st_mtime_ns,
                st_file_attributes=0x400,
            )
        return real

    monkeypatch.setattr(Path, "lstat", _fake_reparse_lstat)
    assert resolve_voicebank_portrait(bank_sym)["has_portrait"] is False
    assert read_safe_portrait_file(sym_target, bank_sym) is None
    monkeypatch.undo()

    # 4. Oversized (> 16 MiB) PNG is rejected
    bank_big = _create_minimal_diffsinger_bank(tmp_path / "bank_big")
    big_png = bank_big / "portrait.png"
    big_png.write_bytes(_make_png_bytes(16, 16))
    orig_lstat2 = Path.lstat

    def _fake_huge_lstat(self: Path):
        real = orig_lstat2(self)
        if self.resolve() == big_png.resolve():
            return SimpleNamespace(
                st_mode=real.st_mode,
                st_nlink=real.st_nlink,
                st_size=MAX_PORTRAIT_BYTES + 1,
                st_mtime_ns=real.st_mtime_ns,
                st_file_attributes=getattr(real, "st_file_attributes", 0),
            )
        return real

    monkeypatch.setattr(Path, "lstat", _fake_huge_lstat)
    assert read_safe_portrait_file(big_png, bank_big) is None


def test_heuristic_portrait_detection_and_avatar_fallback(tmp_path: Path):
    # 1. No declared portrait: heuristic picks explicit portrait keyword over icon/head
    bank_kw = _create_minimal_diffsinger_bank(tmp_path / "bank_kw")
    (bank_kw / "icon.png").write_bytes(_make_png_bytes(128, 128, payload_pad=20000))
    (bank_kw / "head.jpg").write_bytes(_make_jpeg_bytes(25000))
    (bank_kw / "Lihui.png").write_bytes(_make_png_bytes(100, 200))
    (bank_kw / "character.txt").write_text("name=HeurKW\nimage=head.jpg\n", encoding="utf-8")
    meta_kw = resolve_voicebank_portrait(bank_kw)
    assert meta_kw["has_portrait"] is True
    assert meta_kw["portrait_kind"] == "portrait"
    assert meta_kw["path"] == (bank_kw / "Lihui.png").resolve()

    # 2. No declared portrait & no keyword: heuristic picks larger non-icon artwork over icon
    bank_art = _create_minimal_diffsinger_bank(tmp_path / "bank_art")
    (bank_art / "avatar.png").write_bytes(_make_png_bytes(128, 128, payload_pad=4096))
    (bank_art / "art").mkdir()
    art_file = bank_art / "art" / "singer_visual.png"
    art_file.write_bytes(_make_png_bytes(600, 1000, payload_pad=20000))
    (bank_art / "character.yaml").write_text("name: HeurArt\nimage: avatar.png\n", encoding="utf-8")
    meta_art = resolve_voicebank_portrait(bank_art)
    assert meta_art["has_portrait"] is True
    assert meta_art["portrait_kind"] == "portrait"
    assert meta_art["path"] == art_file.resolve()

    # 3. Only declared image avatar exists -> portrait_kind="avatar"
    bank_av = _create_minimal_diffsinger_bank(tmp_path / "bank_av")
    av_file = bank_av / "icon.png"
    av_file.write_bytes(_make_png_bytes(128, 128))
    (bank_av / "character.txt").write_text("name=AvatarOnly\nimage=icon.png\n", encoding="utf-8")
    meta_av = resolve_voicebank_portrait(bank_av)
    assert meta_av["has_portrait"] is True
    assert meta_av["portrait_kind"] == "avatar"
    assert meta_av["path"] == av_file.resolve()


def test_speaker_variant_portrait_matching_and_traversal_safety(tmp_path: Path):
    bank = _create_minimal_diffsinger_bank(tmp_path / "saifa")
    main_p = bank / "SAiFA by shikeii.webp"
    strong_p = bank / "SAiFA strong by shikeii.webp"
    sweet_dir = bank / "sweet"
    sweet_dir.mkdir()
    sweet_p = sweet_dir / "portrait.png"
    whisper_p = bank / "whisper.png"
    main_p.write_bytes(_make_webp_bytes(500, 900))
    strong_p.write_bytes(_make_webp_bytes(500, 900))
    sweet_p.write_bytes(_make_png_bytes(500, 900))
    whisper_p.write_bytes(_make_png_bytes(500, 900))
    (bank / "character.yaml").write_text(
        'name: SAiFA\nportrait: "SAiFA by shikeii.webp"\nportrait_opacity: 0.4\n',
        encoding="utf-8",
    )

    # Exact stem match
    assert resolve_voicebank_portrait(bank, speaker="whisper")["path"] == whisper_p.resolve()
    # Subdirectory match
    assert resolve_voicebank_portrait(bank, speaker="sweet")["path"] == sweet_p.resolve()
    # Token match (also with embeds/ prefix)
    assert resolve_voicebank_portrait(bank, speaker="embeds/strong")["path"] == strong_p.resolve()
    # Generic speaker ("standard") stays on primary portrait
    assert resolve_voicebank_portrait(bank, speaker="standard")["path"] == main_p.resolve()
    # Unknown speaker & traversal payload fall back safely to primary portrait
    assert resolve_voicebank_portrait(bank, speaker="nonexistent")["path"] == main_p.resolve()
    assert resolve_voicebank_portrait(bank, speaker="../../outside")["path"] == main_p.resolve()


def test_diffsinger_portrait_api_headers_auth_speaker_and_404(tmp_path: Path, monkeypatch):
    vb_root = tmp_path / "voicebanks"
    singers_dir = vb_root / "singers"

    bank_ok = _create_minimal_diffsinger_bank(singers_dir / "demo_singer")
    main_bytes = _make_png_bytes(400, 700, payload_pad=256)
    alt_bytes = _make_webp_bytes(400, 700)
    (bank_ok / "portrait.png").write_bytes(main_bytes)
    (bank_ok / "power.webp").write_bytes(alt_bytes)
    (bank_ok / "character.yaml").write_text(
        "name: DemoSinger\nportrait: portrait.png\nportrait_opacity: 0.62\nportrait_height: 640\n",
        encoding="utf-8",
    )

    _create_minimal_diffsinger_bank(singers_dir / "empty_singer")

    monkeypatch.setattr(ds_catalog, "get_voicebanks_dir", lambda create=False: vb_root)

    # 1. Catalog exposes all 5 portrait metadata fields
    r_cat = client.get("/api/voicebank/catalog", headers=AUTH_HEADERS)
    assert r_cat.status_code == 200
    installed = {b["id"]: b for b in r_cat.json()["installed_banks"]}
    assert installed["demo_singer"]["has_portrait"] is True
    assert installed["demo_singer"]["portrait_kind"] == "portrait"
    assert installed["demo_singer"]["portrait_opacity"] == 0.62
    assert installed["demo_singer"]["portrait_height"] == 640
    assert installed["demo_singer"]["portrait_url"].startswith("/api/voicebank/diffsinger/demo_singer/portrait?v=")

    assert installed["empty_singer"]["has_portrait"] is False
    assert installed["empty_singer"]["portrait_url"] is None
    assert installed["empty_singer"]["portrait_kind"] is None

    # 2. Auth is enforced (403 without token)
    assert client.get("/api/voicebank/diffsinger/demo_singer/portrait").status_code == 403

    # 3. Valid portrait served with strict MIME & cache/security headers
    r_img = client.get(installed["demo_singer"]["portrait_url"], headers=AUTH_HEADERS)
    assert r_img.status_code == 200
    assert r_img.headers["content-type"] == "image/png"
    assert r_img.headers["x-content-type-options"] == "nosniff"
    assert r_img.headers["cache-control"] == "private, max-age=3600"
    assert r_img.content == main_bytes

    # 4. Speaker query parameter selects variant portrait
    r_spk = client.get(
        f"{installed['demo_singer']['portrait_url']}&speaker=power",
        headers=AUTH_HEADERS,
    )
    assert r_spk.status_code == 200
    assert r_spk.headers["content-type"] == "image/webp"
    assert r_spk.content == alt_bytes

    # 5. Missing portrait & missing bank return 404; invalid bank_id returns 400
    assert client.get("/api/voicebank/diffsinger/empty_singer/portrait", headers=AUTH_HEADERS).status_code == 404
    assert client.get("/api/voicebank/diffsinger/not_installed/portrait", headers=AUTH_HEADERS).status_code == 404
    assert client.get("/api/voicebank/diffsinger/BAD!ID/portrait", headers=AUTH_HEADERS).status_code == 400


def test_utau_portrait_load_and_endpoint(tmp_path: Path):
    clear_authorized_paths()
    try:
        # 1. UTAU bank with character.yaml standalone portrait
        vb_dir = _write_mini_utau_bank(tmp_path / "utau_with_portrait")
        stand_bytes = _make_png_bytes(420, 820)
        (vb_dir / "stand.png").write_bytes(stand_bytes)
        (vb_dir / "icon.bmp").write_bytes(_make_bmp_bytes(100, 100))
        (vb_dir / "character.yaml").write_text(
            "portrait: stand.png\nportrait_opacity: 0.72\nportrait_height: 800\nimage: icon.bmp\n",
            encoding="utf-8",
        )

        vb_obj = load_utau_voicebank(vb_dir)
        assert vb_obj.portrait_path == (vb_dir / "stand.png").resolve()
        assert vb_obj.portrait_opacity == 0.72
        assert vb_obj.portrait_height == 800
        assert vb_obj.portrait_kind == "portrait"

        authorize_voicebank_dir(str(vb_dir))
        r_load = client.post("/api/voicebank/utau/load", headers=AUTH_HEADERS, json={"dir_path": str(vb_dir)})
        assert r_load.status_code == 200
        body = r_load.json()
        assert body["has_portrait"] is True
        assert body["portrait_kind"] == "portrait"
        assert body["portrait_opacity"] == 0.72
        assert body["portrait_height"] == 800
        assert body["portrait_url"].startswith(f"/api/voicebank/utau/{body['voicebank_id']}/portrait?v=")

        # Auth required
        assert client.get(body["portrait_url"]).status_code == 403

        # Fetch portrait bytes
        r_img = client.get(body["portrait_url"], headers=AUTH_HEADERS)
        assert r_img.status_code == 200
        assert r_img.headers["content-type"] == "image/png"
        assert r_img.headers["x-content-type-options"] == "nosniff"
        assert r_img.headers["cache-control"] == "private, max-age=3600"
        assert r_img.content == stand_bytes

        # Tampering the file on disk with non-image bytes is rejected on re-fetch (404)
        (vb_dir / "stand.png").write_bytes(b"NOT_A_PNG_ANYMORE_123456")
        assert client.get(body["portrait_url"], headers=AUTH_HEADERS).status_code == 404

        # 2. UTAU bank without any portrait returns has_portrait=False and 404 on endpoint
        vb_empty = _write_mini_utau_bank(tmp_path / "utau_no_portrait")
        authorize_voicebank_dir(str(vb_empty))
        r_empty = client.post("/api/voicebank/utau/load", headers=AUTH_HEADERS, json={"dir_path": str(vb_empty)})
        assert r_empty.status_code == 200
        ebody = r_empty.json()
        assert ebody["has_portrait"] is False
        assert ebody["portrait_url"] is None
        assert ebody["portrait_kind"] is None
        assert client.get(f"/api/voicebank/utau/{ebody['voicebank_id']}/portrait", headers=AUTH_HEADERS).status_code == 404
        assert client.get("/api/voicebank/utau/vb_unknown_999/portrait", headers=AUTH_HEADERS).status_code == 404
    finally:
        clear_authorized_paths()


def test_builtin_voicevox_custom_portrait_endpoint(tmp_path: Path, monkeypatch):
    data_dir = tmp_path / "utatan_data"
    vb_root = data_dir / "voicebanks"
    vv_dir = data_dir / "portraits" / "voicevox"
    vv_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api_routes, "get_voicebanks_dir", lambda create=False: vb_root)
    monkeypatch.setattr(api_routes, "get_session_data_dir", lambda: data_dir)
    monkeypatch.setattr(
        api_routes.embedded_singer,
        "get_status",
        lambda block_if_unloaded=True: {
            "ready": True,
            "default_singer_id": 6000,
            "lead_in_frames": 93,
            "frame_rate": 93.75,
            "error": None,
            "singers": [
                {"id": 6000, "character": "波音リツ", "style": "ノーマル", "name": "波音リツ", "kind": "sing", "credit": ""},
                {"id": 6001, "character": "四国めたん", "style": "あまあま", "name": "四国めたん", "kind": "frame_decode", "credit": ""},
            ],
        },
    )

    # Absent: status reports has_portrait=False / portrait_url=None and endpoint returns 404
    r_st0 = client.get("/api/voicebank/builtin/status", headers=AUTH_HEADERS)
    assert r_st0.status_code == 200
    st0_by_id = {s["id"]: s for s in r_st0.json()["singers"]}
    assert st0_by_id[6000]["has_portrait"] is False
    assert st0_by_id[6000]["portrait_url"] is None
    assert st0_by_id[6001]["has_portrait"] is False
    assert st0_by_id[6001]["portrait_url"] is None
    assert client.get("/api/voicebank/builtin/6000/portrait", headers=AUTH_HEADERS).status_code == 404
    # Auth required
    assert client.get("/api/voicebank/builtin/6000/portrait").status_code == 403
    # Invalid negative singer_id rejected
    assert client.get("/api/voicebank/builtin/-1/portrait", headers=AUTH_HEADERS).status_code == 400

    # User-supplied local custom portrait is advertised in status and served cleanly
    custom_png = _make_png_bytes(360, 720)
    custom_path = vv_dir / "6000.png"
    custom_path.write_bytes(custom_png)
    # Forged magic header in user portrait folder must NOT be advertised and returns 404
    (vv_dir / "6001.webp").write_bytes(b"<html>fake webp</html>")

    r_st1 = client.get("/api/voicebank/builtin/status", headers=AUTH_HEADERS)
    assert r_st1.status_code == 200
    st1_by_id = {s["id"]: s for s in r_st1.json()["singers"]}
    assert st1_by_id[6000]["has_portrait"] is True
    assert st1_by_id[6000]["portrait_url"] == f"/api/voicebank/builtin/6000/portrait?v={custom_path.stat().st_mtime_ns}"
    assert st1_by_id[6001]["has_portrait"] is False
    assert st1_by_id[6001]["portrait_url"] is None

    r_ok = client.get(st1_by_id[6000]["portrait_url"], headers=AUTH_HEADERS)
    assert r_ok.status_code == 200
    assert r_ok.headers["content-type"] == "image/png"
    assert r_ok.headers["x-content-type-options"] == "nosniff"
    assert r_ok.headers["cache-control"] == "private, max-age=3600"
    assert r_ok.content == custom_png

    assert client.get("/api/voicebank/builtin/6001/portrait", headers=AUTH_HEADERS).status_code == 404


def test_remote_portrait_ssrf_guard_and_safe_cache(tmp_path: Path, monkeypatch):
    # 1. All portrait_url entries in BUILTIN_SINGER_CATALOG must pass trusted origin validation
    configured_remote = [entry for entry in BUILTIN_SINGER_CATALOG if entry.get("portrait_url")]
    assert len(configured_remote) >= 1
    for entry in configured_remote:
        parsed = validate_portrait_origin_url(entry["portrait_url"])
        assert parsed.scheme == "https"

    # 2. SSRF / untrusted hosts / non-HTTPS / private IPs / credentialed URLs are all blocked
    for bad_url in (
        "http://raw.githubusercontent.com/org/repo/main/portrait.png",
        "https://127.0.0.1/portrait.png",
        "https://169.254.169.254/latest/meta-data/portrait.png",
        "https://10.0.0.5/portrait.png",
        "https://localhost/portrait.png",
        "https://evil.example/portrait.png",
        "https://user:pass@raw.githubusercontent.com/org/repo/main/portrait.png",
        "https://raw.githubusercontent.com:8443/org/repo/main/portrait.png",
        "https://raw.githubusercontent.com/org/repo/main/payload.svg",
    ):
        with pytest.raises(ValueError):
            validate_portrait_origin_url(bad_url)

    # 3. Private DNS resolution is blocked inside _open_public_https even for a trusted hostname
    bank_dns = _create_minimal_diffsinger_bank(tmp_path / "bank_dns")
    monkeypatch.setattr(
        ds_catalog.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))],
    )
    assert (
        fetch_and_cache_remote_portrait(
            bank_dns,
            "https://raw.githubusercontent.com/org/repo/main/portrait.png",
            use_mirrors=False,
        )
        is None
    )
    monkeypatch.undo()

    # 4. Successful on-demand remote fetch caches to .utatan-portrait.png and serves via endpoint
    vb_root = tmp_path / "vb_remote"
    bank_liee = _create_minimal_diffsinger_bank(vb_root / "singers" / "liee")
    remote_png = _make_png_bytes(480, 960, payload_pad=512)
    fetch_calls: list[str] = []

    class _FakeResp:
        def __init__(self, data: bytes):
            self._buf = io.BytesIO(data)
            self.headers = {"Content-Length": str(len(data))}
            self.status = 200

        def read(self, n: int = -1) -> bytes:
            return self._buf.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _fake_open(url: str, *, timeout: float = 15.0, allow_any_public_cdn: bool = False):
        fetch_calls.append(url)
        return _FakeResp(remote_png)

    monkeypatch.setattr(ds_catalog, "get_voicebanks_dir", lambda create=False: vb_root)
    monkeypatch.setattr(ds_catalog, "_open_public_https", _fake_open)

    # Catalog advertises has_portrait=True before remote fetch
    r_cat = client.get("/api/voicebank/catalog", headers=AUTH_HEADERS)
    assert r_cat.status_code == 200
    liee_info = next(b for b in r_cat.json()["installed_banks"] if b["id"] == "liee")
    assert liee_info["has_portrait"] is True
    assert liee_info["portrait_kind"] == "portrait"
    assert liee_info["portrait_url"].startswith("/api/voicebank/diffsinger/liee/portrait?v=remote_")

    # First portrait request triggers on-demand remote fetch & writes .utatan-portrait.png
    r_first = client.get(liee_info["portrait_url"], headers=AUTH_HEADERS)
    assert r_first.status_code == 200
    assert r_first.headers["content-type"] == "image/png"
    assert r_first.content == remote_png
    assert len(fetch_calls) == 1
    assert (bank_liee / ".utatan-portrait.png").is_file()

    # Second request hits local .utatan-portrait.png cache without touching network
    r_second = client.get("/api/voicebank/diffsinger/liee/portrait", headers=AUTH_HEADERS)
    assert r_second.status_code == 200
    assert r_second.content == remote_png
    assert len(fetch_calls) == 1

    # 5. Remote server returning non-image HTML payload is rejected and never cached
    bank_bad = _create_minimal_diffsinger_bank(tmp_path / "bank_bad_remote")
    monkeypatch.setattr(
        ds_catalog,
        "_open_public_https",
        lambda url, *, timeout=15.0, allow_any_public_cdn=False: _FakeResp(b"<html>mirror error page</html>"),
    )
    assert (
        fetch_and_cache_remote_portrait(
            bank_bad,
            "https://raw.githubusercontent.com/org/repo/main/portrait.png",
            use_mirrors=False,
        )
        is None
    )
    assert not list(bank_bad.glob(".utatan-portrait*"))

    # Confirm VoicebankManager cleanly returns None when untrusted URL injected
    mgr = VoicebankManager()
    assert mgr.load_bank_portrait_bytes("missing_bank") is None
