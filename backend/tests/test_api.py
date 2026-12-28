"""FastAPI endpoint integration and security guardrail regression tests."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.adapters.format_hub import create_empty_project, export_project_to_bytes
from app.adapters.in_place_patcher import apply_in_place_patch
from app.core.models import EngineType, NoteItem, VocalRulesConfig
from app.core.security import SESSION_TOKEN, authorize_open_path, clear_authorized_paths
from app.japanese.aligner import align_lyrics_to_notes, align_slots_to_notes, auto_detect_structure
from app.main import app

client = TestClient(app)
AUTH_HEADERS = {"X-Utatan-Token": SESSION_TOKEN}


def _make_sample_project():
    proj = create_empty_project()
    proj.name = "Sample_Song"
    melody = [
        (480, 240, 64), (720, 240, 67), (960, 240, 69), (1200, 240, 72), (1440, 480, 71),
        (2880, 240, 69), (3120, 240, 71), (3360, 240, 72), (3600, 480, 74),
        (5280, 240, 72), (5520, 240, 74), (5760, 240, 76), (6000, 480, 79),
        (7680, 240, 76), (7920, 240, 74), (8160, 240, 72), (8400, 240, 71), (8640, 480, 72),
    ]
    notes = [
        NoteItem(id=f"s_n_{i}", start_pos=pos, length=dur, original_length=dur, key_number=pitch, velocity=88)
        for i, (pos, dur, pitch) in enumerate(melody)
    ]
    secs, slots = auto_detect_structure(notes, phrase_gap_ticks=360, section_gap_ticks=1200, preserve_lyrics=False)
    for sl, txt in zip(slots, ["今日は空", "扉開く", "星追う", ""]):
        sl.lyric_text = txt
    rep = align_slots_to_notes(notes, secs, slots, proj.rules)
    proj.tracks[0].notes = rep.notes
    proj.tracks[0].sections = rep.sections
    proj.tracks[0].slots = rep.slots
    return proj


def test_health_formats_new_project_align_export_and_utatan_roundtrip():
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert len(body["instance_id"]) == 32

    r_fmt = client.get("/api/formats", headers=AUTH_HEADERS)
    assert r_fmt.status_code == 200
    engines = {item["engine"] for item in r_fmt.json()["formats"]}
    assert {"v4", "v6", "cevio", "synthv", "midi"}.issubset(engines)

    # /api/project/new returns a clean empty project (no built-in demo lyrics)
    r_new = client.post("/api/project/new", headers=AUTH_HEADERS)
    assert r_new.status_code == 200
    empty_proj = r_new.json()
    assert empty_proj["name"] == "Untitled"
    assert len(empty_proj["tracks"]) == 1
    assert empty_proj["tracks"][0]["notes"] == []
    assert empty_proj["tracks"][0]["volume"] == 1.0

    proj = _make_sample_project().model_dump()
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
        files={"file": ("sample.utatan", r_draft.content, "application/json")},
    )
    assert r_reimp.status_code == 200
    assert r_reimp.json()["name"] == "Sample_Song"

    # Backward compatibility: legacy .kroll import still loads cleanly
    r_legacy = client.post(
        "/api/project/import",
        headers=AUTH_HEADERS,
        files={"file": ("sample.kroll", r_draft.content, "application/json")},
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
    demo = _make_sample_project()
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

    # 6. XML DOCTYPE / ENTITY payloads (UTF-8, UTF-16, and .vspx) are all rejected (no fallback)
    xxe_xml = b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY x "boom">]><vsq4>&x;</vsq4>'
    assert (
        client.post(
            "/api/project/import",
            headers=AUTH_HEADERS,
            files={"file": ("xxe.vsqx", xxe_xml, "application/xml")},
        ).status_code
        == 400
    )
    utf16_xxe_ccs = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE foo [<!ENTITY x "EXPANDED">]><Scenario Lyric="&x;"/>'.encode("utf-16")
    assert (
        client.post(
            "/api/project/import",
            headers=AUTH_HEADERS,
            files={"file": ("xxe_utf16.ccs", utf16_xxe_ccs, "application/xml")},
        ).status_code
        == 400
    )
    utf16_xxe_vsqx = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE foo [<!ENTITY x "EXPANDED">]><vsq4>&x;</vsq4>'.encode("utf-16")
    assert (
        client.post(
            "/api/project/import",
            headers=AUTH_HEADERS,
            files={"file": ("xxe_utf16.vsqx", utf16_xxe_vsqx, "application/xml")},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/project/import",
            headers=AUTH_HEADERS,
            files={"file": ("xxe.vspx", xxe_xml, "application/xml")},
        ).status_code
        == 400
    )

    # 7. Zip Slip inside .vpr (including prepended-junk polyglot ZIP) is rejected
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
    assert (
        client.post(
            "/api/project/import",
            headers=AUTH_HEADERS,
            files={"file": ("polyglot.vpr", b"JUNK_PREFIX" + zbuf.getvalue(), "application/zip")},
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
        _make_sample_project().tracks[0].notes,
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
        _make_sample_project().tracks[0].notes,
        "いいいいいいいいいいいいいいいいいいいいいい",
        VocalRulesConfig(target_engine=EngineType.V4),
    ).notes
    apply_in_place_patch(orig_file, notes_v2, track_index=0)
    assert bak_file.read_bytes() == pristine_bak
    assert "<![CDATA[い]]>" in orig_file.read_text(encoding="utf-8")
    clear_authorized_paths()


def test_utatan_v21_save_extended_export_and_session_autosave(tmp_path: Path, monkeypatch):
    from app.api import routes as api_routes
    from app.core.security import authorize_save_path

    clear_authorized_paths()
    monkeypatch.setattr(api_routes, "get_session_data_dir", lambda: tmp_path / "session")
    (tmp_path / "session").mkdir(parents=True, exist_ok=True)

    # 1. /api/formats includes extended_formats and open_extensions
    r_fmt = client.get("/api/formats", headers=AUTH_HEADERS)
    assert r_fmt.status_code == 200
    fmt_body = r_fmt.json()
    assert len(fmt_body["extended_formats"]) >= 20
    assert ".utatan" in fmt_body["open_extensions"]
    assert ".dv" in fmt_body["open_extensions"]
    assert ".ustx" in fmt_body["open_extensions"]

    # 2. Export extended plugin via target_plugin + multi-track metadata persistence in .utatan 2.1
    demo = _make_sample_project().model_dump()
    demo["tracks"][0]["volume"] = 0.85
    demo["tracks"][0]["color"] = "#FB7185"
    demo["tracks"][0]["singer_id"] = 6000
    demo["tracks"][0]["show_ghost"] = False
    r_ext_exp = client.post(
        "/api/project/export",
        headers=AUTH_HEADERS,
        json={"project": demo, "target_engine": "v4", "target_plugin": "tlpx"},
    )
    assert r_ext_exp.status_code == 200
    assert len(r_ext_exp.content) > 100

    # 3. Save .utatan 2.1 with editor_state and notepad_pages to authorized local path
    demo["editor_state"] = {
        "active_slot_id": demo["tracks"][0]["slots"][1]["id"],
        "scroll_x": 640,
        "scroll_y": 210,
        "zoom_x": 1.5,
        "row_height": 26,
        "playhead_tick": 1920,
        "audition_mode": "ai",
        "ai_singer_id": 6000,
    }
    demo["notepad_pages"] = [
        {"id": "np_1", "title": "Aメロ草稿", "content": "夜空の向こうへ\n手を伸ばして"},
        {"id": "np_2", "title": "押韵备忘", "content": "光 / 未来 / 時代"},
    ]
    unauth_utatan = tmp_path / "unauth.utatan"
    assert (
        client.post(
            "/api/project/save-utatan",
            headers=AUTH_HEADERS,
            json={"project": demo, "output_path": str(unauth_utatan)},
        ).status_code
        == 403
    )

    local_utatan = tmp_path / "my_song.utatan"
    authorize_save_path(str(local_utatan))
    r_save = client.post(
        "/api/project/save-utatan",
        headers=AUTH_HEADERS,
        json={"project": demo, "output_path": str(local_utatan)},
    )
    assert r_save.status_code == 200
    assert local_utatan.is_file()
    saved_json = json.loads(local_utatan.read_text(encoding="utf-8"))
    assert saved_json["schema_version"] == "2.1"
    assert saved_json["source_path"] is None
    assert saved_json["editor_state"]["scroll_x"] == 640
    assert saved_json["tracks"][0]["volume"] == 0.85
    assert saved_json["tracks"][0]["color"] == "#FB7185"
    assert saved_json["tracks"][0]["singer_id"] == 6000
    assert saved_json["tracks"][0]["show_ghost"] is False
    assert len(saved_json["notepad_pages"]) == 2
    assert saved_json["notepad_pages"][0]["title"] == "Aメロ草稿"
    assert "夜空の向こうへ" in saved_json["notepad_pages"][0]["content"]

    # Re-opening authorized local .utatan retains source_path for direct Ctrl+S overwrite
    authorize_open_path(str(local_utatan), allow_in_place_save=True)
    r_open = client.post(
        "/api/project/open-path",
        headers=AUTH_HEADERS,
        json={"file_path": str(local_utatan)},
    )
    assert r_open.status_code == 200
    opened = r_open.json()
    assert opened["source_path"] == str(local_utatan.resolve())
    assert opened["editor_state"]["zoom_x"] == 1.5

    # 4. Session autosave round-trip & clear (strips source_path for restart safety)
    r_empty = client.get("/api/session/autosave", headers=AUTH_HEADERS)
    assert r_empty.status_code == 200
    assert r_empty.json()["has_autosave"] is False

    r_put = client.post("/api/session/autosave", headers=AUTH_HEADERS, json=opened)
    assert r_put.status_code == 200
    assert r_put.json()["saved"] is True

    r_get = client.get("/api/session/autosave", headers=AUTH_HEADERS)
    assert r_get.status_code == 200
    auto_body = r_get.json()
    assert auto_body["has_autosave"] is True
    assert auto_body["project"]["source_path"] is None
    assert auto_body["project"]["can_in_place_patch"] is False
    assert auto_body["project"]["editor_state"]["scroll_x"] == 640
    assert len(auto_body["project"]["notepad_pages"]) == 2
    assert auto_body["project"]["notepad_pages"][1]["title"] == "押韵备忘"

    r_del = client.delete("/api/session/autosave", headers=AUTH_HEADERS)
    assert r_del.status_code == 200
    assert client.get("/api/session/autosave", headers=AUTH_HEADERS).json()["has_autosave"] is False
    clear_authorized_paths()


def test_preferences_persistence_roundtrip_and_guards(tmp_path: Path, monkeypatch):
    from types import SimpleNamespace
    from app.api import routes as api_routes

    session_dir = tmp_path / "prefs_session"
    monkeypatch.setattr(api_routes, "get_session_data_dir", lambda: session_dir)

    # 1. Endpoints are protected by existing session auth middleware
    assert client.get("/api/preferences").status_code == 403
    assert client.post("/api/preferences", json={"preferences": {"theme": "daylight"}}).status_code == 403

    # 2. Initial GET returns has_preferences=False when settings.json does not exist
    r_init = client.get("/api/preferences", headers=AUTH_HEADERS)
    assert r_init.status_code == 200
    assert r_init.json() == {"has_preferences": False, "preferences": {}}

    # 3. POST saves full preferences dict and GET restores it accurately
    prefs_v1 = {
        "theme": "daylight",
        "shortcutOverrides": {"playback.toggle": "Space", "edit.undo": "Ctrl+Z"},
        "backingWaveHeight": 72,
        "stickyNote": {
            "x": 120,
            "y": 90,
            "width": 320,
            "height": 240,
            "collapsed": False,
            "translucent": True,
        },
    }
    r_save1 = client.post(
        "/api/preferences",
        headers=AUTH_HEADERS,
        json={"preferences": prefs_v1},
    )
    assert r_save1.status_code == 200
    save1_body = r_save1.json()
    assert save1_body["saved"] is True
    assert save1_body["bytes"] > 0

    settings_file = session_dir / "settings.json"
    assert settings_file.is_file()

    r_get1 = client.get("/api/preferences", headers=AUTH_HEADERS)
    assert r_get1.status_code == 200
    assert r_get1.json() == {"has_preferences": True, "preferences": prefs_v1}

    # 4. Second POST overwrites previous preferences cleanly
    prefs_v2 = {
        "theme": "obsidian",
        "shortcutOverrides": {"playback.toggle": "Enter"},
        "backingWaveHeight": 96,
        "stickyNote": {
            "x": 200,
            "y": 140,
            "width": 360,
            "height": 280,
            "collapsed": True,
            "translucent": False,
        },
    }
    r_save2 = client.post(
        "/api/preferences",
        headers=AUTH_HEADERS,
        json={"preferences": prefs_v2},
    )
    assert r_save2.status_code == 200
    assert r_save2.json()["saved"] is True

    r_get2 = client.get("/api/preferences", headers=AUTH_HEADERS)
    assert r_get2.status_code == 200
    assert r_get2.json() == {"has_preferences": True, "preferences": prefs_v2}

    # 5. Oversized payload (> 256 KiB UTF-8) returns 400 and preserves existing file
    oversized = {"theme": "daylight", "blob": "a" * (256 * 1024 + 64)}
    r_big = client.post(
        "/api/preferences",
        headers=AUTH_HEADERS,
        json={"preferences": oversized},
    )
    assert r_big.status_code == 400
    assert client.get("/api/preferences", headers=AUTH_HEADERS).json() == {
        "has_preferences": True,
        "preferences": prefs_v2,
    }

    # 6. Corrupted JSON, non-dict root JSON, and oversized disk file safely degrade on GET
    settings_file.write_text("{corrupted json", encoding="utf-8")
    r_corrupt = client.get("/api/preferences", headers=AUTH_HEADERS)
    assert r_corrupt.status_code == 200
    assert r_corrupt.json() == {"has_preferences": False, "preferences": {}}

    settings_file.write_text('["not", "a", "dict"]', encoding="utf-8")
    r_non_dict = client.get("/api/preferences", headers=AUTH_HEADERS)
    assert r_non_dict.status_code == 200
    assert r_non_dict.json() == {"has_preferences": False, "preferences": {}}

    settings_file.write_text('{"x": NaN}', encoding="utf-8")
    r_nan = client.get("/api/preferences", headers=AUTH_HEADERS)
    assert r_nan.status_code == 200
    assert r_nan.json() == {"has_preferences": False, "preferences": {}}

    settings_file.write_bytes(b'{"k":"' + b"x" * (256 * 1024 + 10) + b'"}')
    r_disk_big = client.get("/api/preferences", headers=AUTH_HEADERS)
    assert r_disk_big.status_code == 200
    assert r_disk_big.json() == {"has_preferences": False, "preferences": {}}

    # 7. Non-regular file (directory at settings.json) and reparse-point guardrails
    settings_file.unlink()
    settings_file.mkdir()
    assert client.get("/api/preferences", headers=AUTH_HEADERS).json() == {
        "has_preferences": False,
        "preferences": {},
    }
    assert (
        client.post(
            "/api/preferences",
            headers=AUTH_HEADERS,
            json={"preferences": prefs_v1},
        ).status_code
        == 400
    )
    settings_file.rmdir()

    # Restore valid file, then simulate FILE_ATTRIBUTE_REPARSE_POINT on file and directory via lstat
    settings_file.write_text(json.dumps(prefs_v1), encoding="utf-8")
    orig_lstat = Path.lstat
    reparse_targets: set[Path] = {settings_file}

    def _fake_reparse_lstat(self: Path):
        real = orig_lstat(self)
        if self in reparse_targets:
            return SimpleNamespace(
                st_mode=real.st_mode,
                st_nlink=real.st_nlink,
                st_size=real.st_size,
                st_file_attributes=0x400,
            )
        return real

    monkeypatch.setattr(Path, "lstat", _fake_reparse_lstat)
    assert client.get("/api/preferences", headers=AUTH_HEADERS).json() == {
        "has_preferences": False,
        "preferences": {},
    }
    assert (
        client.post(
            "/api/preferences",
            headers=AUTH_HEADERS,
            json={"preferences": prefs_v2},
        ).status_code
        == 400
    )

    reparse_targets.clear()
    reparse_targets.add(session_dir)
    assert client.get("/api/preferences", headers=AUTH_HEADERS).json() == {
        "has_preferences": False,
        "preferences": {},
    }
    assert (
        client.post(
            "/api/preferences",
            headers=AUTH_HEADERS,
            json={"preferences": prefs_v2},
        ).status_code
        == 400
    )


def test_notepad_live_sync_state_roundtrip_and_guards():
    from app.api import routes as api_routes

    with api_routes._NOTEPAD_STATE_LOCK:
        api_routes._NOTEPAD_LIVE_STATE = None

    # 1. Auth required
    assert client.get("/api/notepad/state").status_code == 403
    assert client.post("/api/notepad/state", json={"pages": []}).status_code == 403

    # 2. Empty initially
    r0 = client.get("/api/notepad/state", headers=AUTH_HEADERS)
    assert r0.status_code == 200
    assert r0.json() == {"has_state": False, "state": None}

    # 3. Save valid sync payload with invalid accent sanitized to default teal
    payload_v1 = {
        "project_id": "proj_a",
        "project_name": "Starlight",
        "pages": [
            {"id": "np_1", "title": "A段", "content": "星が降る夜"},
            {"id": "np_2", "title": "副歌", "content": "歌い続けよう"},
        ],
        "active_page_id": "np_2",
        "theme": "paper",
        "accent": "javascript:alert(1)",
        "is_light": True,
        "sticky_prefs": {"x": 200, "y": 140, "width": 360, "height": 420, "collapsed": False, "translucent": True, "onTop": True},
        "revision": 5,
    }
    r1 = client.post("/api/notepad/state", headers=AUTH_HEADERS, json=payload_v1)
    assert r1.status_code == 200
    assert r1.json() == {"saved": True, "revision": 5, "stale": False}

    r_get = client.get("/api/notepad/state", headers=AUTH_HEADERS)
    assert r_get.status_code == 200
    st = r_get.json()["state"]
    assert st["project_id"] == "proj_a"
    assert st["active_page_id"] == "np_2"
    assert st["accent"] == "#2DD4BF"
    assert st["theme"] == "paper"
    assert st["is_light"] is True
    assert len(st["pages"]) == 2
    assert st["pages"][1]["content"] == "歌い続けよう"

    # 4. Stale older revision for same project does not clobber newer text
    stale = dict(payload_v1)
    stale["revision"] = 3
    stale["pages"] = [{"id": "np_1", "title": "old", "content": "stale"}]
    r_stale = client.post("/api/notepad/state", headers=AUTH_HEADERS, json=stale)
    assert r_stale.status_code == 200
    assert r_stale.json()["saved"] is False
    assert r_stale.json()["stale"] is True
    assert client.get("/api/notepad/state", headers=AUTH_HEADERS).json()["state"]["pages"][1]["content"] == "歌い続けよう"

    # 5. Switching to a different project_id resets revision cleanly even if revision is smaller
    proj_b = dict(payload_v1)
    proj_b["project_id"] = "proj_b"
    proj_b["accent"] = "#38BDF8"
    proj_b["revision"] = 1
    proj_b["pages"] = [{"id": "np_b1", "title": "01", "content": "新曲"}]
    proj_b["active_page_id"] = "np_b1"
    r_b = client.post("/api/notepad/state", headers=AUTH_HEADERS, json=proj_b)
    assert r_b.status_code == 200
    assert r_b.json()["saved"] is True
    st_b = client.get("/api/notepad/state", headers=AUTH_HEADERS).json()["state"]
    assert st_b["project_id"] == "proj_b"
    assert st_b["accent"] == "#38BDF8"
    assert st_b["pages"][0]["content"] == "新曲"

    # 5b. Unhydrated empty project_id must NOT overwrite active non-empty project_id
    empty_pid = dict(proj_b)
    empty_pid["project_id"] = ""
    empty_pid["revision"] = 999
    empty_pid["pages"] = [{"id": "np_1", "title": "01", "content": ""}]
    r_empty_pid = client.post("/api/notepad/state", headers=AUTH_HEADERS, json=empty_pid)
    assert r_empty_pid.status_code == 200
    assert r_empty_pid.json()["saved"] is False
    assert r_empty_pid.json()["stale"] is True
    assert client.get("/api/notepad/state", headers=AUTH_HEADERS).json()["state"]["pages"][0]["content"] == "新曲"

    # 6. NaN constant and oversized > 512 KiB payloads rejected with 400
    r_nan = client.post(
        "/api/notepad/state",
        headers={**AUTH_HEADERS, "Content-Type": "application/json"},
        content=b'{"revision": NaN}',
    )
    assert r_nan.status_code == 400

    huge = {"project_id": "proj_b", "revision": 99, "pages": [{"id": "np_1", "title": "01", "content": "a" * (520 * 1024)}]}
    assert client.post("/api/notepad/state", headers=AUTH_HEADERS, json=huge).status_code == 400

