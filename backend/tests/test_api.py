"""FastAPI endpoint integration and security guardrail regression tests."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.adapters.format_hub import create_demo_project, export_project_to_bytes
from app.adapters.in_place_patcher import apply_in_place_patch
from app.core.models import EngineType, VocalRulesConfig
from app.core.security import SESSION_TOKEN, authorize_open_path, clear_authorized_paths
from app.japanese.aligner import align_lyrics_to_notes
from app.main import app

client = TestClient(app)
AUTH_HEADERS = {"X-Utatan-Token": SESSION_TOKEN}


def test_health_formats_demo_align_export_and_kroll_roundtrip():
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert len(body["instance_id"]) == 32

    r_fmt = client.get("/api/formats", headers=AUTH_HEADERS)
    assert r_fmt.status_code == 200
    engines = {item["engine"] for item in r_fmt.json()["formats"]}
    assert {"v4", "v6", "cevio", "synthv", "midi"}.issubset(engines)

    r_demo = client.post("/api/project/demo", headers=AUTH_HEADERS)
    assert r_demo.status_code == 200
    proj = r_demo.json()
    assert len(proj["tracks"][0]["notes"]) == 39
    assert len(proj["tracks"][0]["sections"]) == 2
    assert len(proj["tracks"][0]["slots"]) == 4
    assert proj["tracks"][0]["notes"][0]["lyric"] == "きょ"
    assert proj["tracks"][0]["slots"][3]["lyric_text"] == ""

    # Bulk fill all 4 slots and verify zero cross-slot bleed
    r_bulk = client.post(
        "/api/lyrics/bulk-fill-slots",
        headers=AUTH_HEADERS,
        json={
            "notes": proj["tracks"][0]["notes"],
            "sections": proj["tracks"][0]["sections"],
            "slots": proj["tracks"][0]["slots"],
            "bulk_text": "そら\nうみ\nかぜ\nほしぞらー",
            "rules": proj["rules"],
        },
    )
    assert r_bulk.status_code == 200
    bulk_data = r_bulk.json()
    assert bulk_data["slots"][3]["lyric_text"] == "ほしぞらー"
    slot4_id = bulk_data["slots"][3]["id"]
    slot4_notes = [n for n in bulk_data["notes"] if n["slot_id"] == slot4_id]
    assert [n["lyric"] for n in slot4_notes[:5]] == ["ほ", "し", "ぞ", "ら", "-"]

    r_clip = client.post(
        "/api/lyrics/clipboard",
        headers=AUTH_HEADERS,
        json={"notes": proj["tracks"][0]["notes"], "engine": "cevio"},
    )
    assert r_clip.status_code == 200
    assert "きょ" in r_clip.json()["text"]
    assert "ー" in r_clip.json()["text"]

    r_exp = client.post(
        "/api/project/export",
        headers=AUTH_HEADERS,
        json={"project": proj, "target_engine": "v6"},
    )
    assert r_exp.status_code == 200
    assert len(r_exp.content) > 500

    r_draft = client.post("/api/project/save-draft", headers=AUTH_HEADERS, json=proj)
    assert r_draft.status_code == 200
    r_reimp = client.post(
        "/api/project/import",
        headers=AUTH_HEADERS,
        files={"file": ("demo.utatan", r_draft.content, "application/json")},
    )
    assert r_reimp.status_code == 200
    assert r_reimp.json()["name"] == "Demo_Melody"

    # Backward compatibility: legacy .kroll import still loads cleanly
    r_legacy = client.post(
        "/api/project/import",
        headers=AUTH_HEADERS,
        files={"file": ("demo.kroll", r_draft.content, "application/json")},
    )
    assert r_legacy.status_code == 200


def test_security_guardrails_auth_origin_host_paths_xml_zip_and_backup(tmp_path: Path):
    clear_authorized_paths()

    # 1. Missing or wrong session token is rejected
    assert client.get("/api/formats").status_code == 403
    assert client.get("/api/formats", headers={"X-Utatan-Token": "bad"}).status_code == 403

    # 2. Untrusted Origin & DNS Rebinding Host are blocked
    assert (
        client.get("/api/formats", headers={**AUTH_HEADERS, "Origin": "https://evil.example"}).status_code
        == 403
    )
    assert (
        client.get("/api/health", headers={"Host": "evil-rebind.example"}).status_code
        == 400
    )

    # 3. UNC path and unauthorized local path are blocked
    assert (
        client.post(
            "/api/project/open-path",
            headers=AUTH_HEADERS,
            json={"file_path": r"\\attacker\share\evil.vsqx"},
        ).status_code
        == 400
    )
    secret_vsqx = tmp_path / "unauth.vsqx"
    secret_vsqx.write_text("<vsq4/>", encoding="utf-8")
    assert (
        client.post(
            "/api/project/open-path",
            headers=AUTH_HEADERS,
            json={"file_path": str(secret_vsqx)},
        ).status_code
        == 403
    )

    # 4. Imported .kroll strips attacker-supplied source_path & can_in_place_patch
    demo = create_demo_project()
    malicious_kroll = demo.model_dump()
    malicious_kroll["source_path"] = str(secret_vsqx)
    malicious_kroll["can_in_place_patch"] = True
    r_kroll_imp = client.post(
        "/api/project/import",
        headers=AUTH_HEADERS,
        files={"file": ("evil.kroll", json.dumps(malicious_kroll).encode("utf-8"), "application/json")},
    )
    assert r_kroll_imp.status_code == 200
    assert r_kroll_imp.json()["source_path"] is None
    assert r_kroll_imp.json()["can_in_place_patch"] is False

    # 5. Malicious project.name cannot escape temp dir on export
    escape_target = tmp_path / "escaped.vsqx"
    evil_proj = demo.model_copy(deep=True)
    evil_proj.name = str(escape_target.with_suffix(""))
    raw, suggested = export_project_to_bytes(evil_proj, EngineType.V4)
    assert len(raw) > 200
    assert not escape_target.exists()
    assert suggested == "escaped.vsqx"

    # 6. XML DOCTYPE / ENTITY payload is rejected
    xxe_xml = b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY x "boom">]><vsq4>&x;</vsq4>'
    assert (
        client.post(
            "/api/project/import",
            headers=AUTH_HEADERS,
            files={"file": ("xxe.vsqx", xxe_xml, "application/xml")},
        ).status_code
        == 400
    )

    # 7. Zip Slip inside .vpr is rejected
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        zf.writestr("../../evil.txt", b"pwn")
    assert (
        client.post(
            "/api/project/import",
            headers=AUTH_HEADERS,
            files={"file": ("slip.vpr", zbuf.getvalue(), "application/zip")},
        ).status_code
        == 400
    )

    # 8. Repeated in-place saves preserve pristine original .bak and honor authorization
    vsqx_bytes, _ = export_project_to_bytes(demo, EngineType.V4)
    orig_file = tmp_path / "song.vsqx"
    orig_file.write_bytes(vsqx_bytes)
    authorize_open_path(str(orig_file), allow_in_place_save=True)

    opened = client.post(
        "/api/project/open-path",
        headers=AUTH_HEADERS,
        json={"file_path": str(orig_file)},
    )
    assert opened.status_code == 200
    proj_dict = opened.json()
    notes_v1 = align_lyrics_to_notes(
        create_demo_project().tracks[0].notes,
        "ああああああああああああああああああああああ",
        VocalRulesConfig(target_engine=EngineType.V4),
    ).notes
    apply_in_place_patch(orig_file, notes_v1, track_index=0)
    bak_file = orig_file.with_suffix(".vsqx.bak")
    assert bak_file.exists()
    pristine_bak = bak_file.read_bytes()
    assert pristine_bak == vsqx_bytes

    # Second in-place patch must NOT overwrite the pristine .bak!
    notes_v2 = align_lyrics_to_notes(
        create_demo_project().tracks[0].notes,
        "いいいいいいいいいいいいいいいいいいいいいい",
        VocalRulesConfig(target_engine=EngineType.V4),
    ).notes
    apply_in_place_patch(orig_file, notes_v2, track_index=0)
    assert bak_file.read_bytes() == pristine_bak
    assert "<![CDATA[い]]>" in orig_file.read_text(encoding="utf-8")
    clear_authorized_paths()
