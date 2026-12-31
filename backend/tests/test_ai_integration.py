"""Comprehensive automated verification suite for Utatan AI subsystem (zero LLM token cost)."""

from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.adapters.format_hub import create_empty_project
from app.ai import mcp_stdio_bridge, process_guard, secret_store, session_manager
from app.ai.drivers.acp_driver import AcpDriver, _AcpSessionHandle
from app.ai.drivers.api_driver import ApiDriver
from app.ai.drivers.base import DriverConfig, DriverTurnContext
from app.ai.drivers.codex_driver import CodexDriver, _CodexSessionHandle
from app.ai.schemas import (
    INTERNAL_MCP_TOKEN,
    MCP_SESSION_TOKEN,
    ToolExecutionContext,
    get_server_port,
    set_server_port,
)
from app.ai.session_manager import ai_session_manager
from app.ai.tools import (
    TOOL_REGISTRY,
    execute_tool,
    get_anthropic_tools_schema,
    get_gemini_tools_schema,
    get_mcp_tools_schema,
    get_openai_tools_schema,
)
from app.ai.workspace_store import live_workspace
from app.audio.expression_curves import CURVE_CHANNEL_SPECS
from app.core.models import (
    CurvePoint,
    EngineType,
    KanaProject,
    NoteItem,
    PitchControlPoint,
    TrackParams,
)
from app.core.security import SESSION_TOKEN, assert_safe_llm_base_url, reject_network_or_device_path
from app.japanese.aligner import align_slots_to_notes, auto_detect_structure
from app.main import app

client = TestClient(app)
AUTH_HEADERS = {"X-Utatan-Token": SESSION_TOKEN}
MCP_AUTH_HEADERS = {"Authorization": f"Bearer {MCP_SESSION_TOKEN}"}

_EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\U0001F000-\U0001F2FF\u2600-\u26FF\u2700-\u27BF\uFE0F\u200D]"
)


def _make_test_project(name: str = "AI_Test_Song") -> KanaProject:
    proj = create_empty_project()
    proj.name = name
    melody = [
        ("n1", 480, 240, 64),
        ("n2", 720, 240, 67),
        ("n3", 960, 240, 69),
        ("n4", 1200, 480, 72),
        ("n5", 2400, 240, 69),
        ("n6", 2640, 240, 71),
        ("n7", 2880, 240, 72),
        ("n8", 3120, 480, 74),
    ]
    notes = [
        NoteItem(
            id=nid,
            start_pos=pos,
            length=dur,
            original_length=dur,
            key_number=pitch,
            velocity=85,
        )
        for nid, pos, dur, pitch in melody
    ]
    sections, slots = auto_detect_structure(
        notes, phrase_gap_ticks=360, section_gap_ticks=1200, preserve_lyrics=False
    )
    if len(slots) >= 1:
        slots[0].lyric_text = "さくらさ"
    if len(slots) >= 2:
        slots[1].lyric_text = "かぜふく"
    rep = align_slots_to_notes(notes, sections, slots, proj.rules)
    proj.tracks[0].notes = rep.notes
    proj.tracks[0].sections = rep.sections
    proj.tracks[0].slots = rep.slots
    return proj


@pytest.fixture(autouse=True)
def _isolate_ai_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate workspace store, session manager, secrets, config, and bridge files per test."""
    sandbox_root = tmp_path / "utatan_session"
    sandbox_root.mkdir(parents=True, exist_ok=True)
    orig_port = get_server_port()

    monkeypatch.setattr(secret_store, "get_session_data_dir", lambda: sandbox_root)
    monkeypatch.setattr(session_manager, "get_session_data_dir", lambda: sandbox_root)
    monkeypatch.setattr(mcp_stdio_bridge, "get_session_data_dir", lambda: sandbox_root)
    monkeypatch.setattr(process_guard, "get_session_data_dir", lambda: sandbox_root)

    live_workspace.reset()
    ai_session_manager.reset_for_tests()
    ai_session_manager.set_driver_instance("api", ApiDriver())
    ai_session_manager.set_driver_instance("antigravity", AcpDriver(mode="antigravity"))
    ai_session_manager.set_driver_instance("acp", AcpDriver(mode="acp"))
    ai_session_manager.set_driver_instance("codex", CodexDriver())
    yield sandbox_root
    live_workspace.reset()
    ai_session_manager.reset_for_tests()
    ai_session_manager.set_driver_instance("api", ApiDriver())
    ai_session_manager.set_driver_instance("antigravity", AcpDriver(mode="antigravity"))
    ai_session_manager.set_driver_instance("acp", AcpDriver(mode="acp"))
    ai_session_manager.set_driver_instance("codex", CodexDriver())
    set_server_port(orig_port)


def _run(coro):
    return asyncio.run(coro)


# ======================================================================
# 1. Schema Exporters & Tool Registry Integrity
# ======================================================================


def test_schema_exporters_complete_and_zero_unresolved_refs():
    expected_tools = {
        # Domain 1
        "get_project_summary",
        "edit_project_timeline",
        # Domain 2
        "list_tracks",
        "manage_track",
        # Domain 3
        "query_notes",
        "batch_edit_notes",
        "ornament_notes",
        # Domain 4
        "analyze_musical_context",
        "get_structure",
        "auto_detect_structure",
        "manage_sections",
        "manage_slots",
        # Domain 5
        "analyze_lyrics_mora",
        "fill_slot_lyrics",
        "batch_fill_lyrics",
        "manage_notepad",
        # Domain 6
        "inspect_expression_curves",
        "predict_ai_baseline_curves",
        "set_pitch_control_points",
        "apply_vocal_gesture",
        "edit_expression_curve",
        "set_phoneme_timing",
        "run_ai_retake",
        # Domain 7
        "control_transport",
        "control_view",
        # Domain 8
        "list_available_voicebanks",
        # Domain 9
        "export_lyrics_clipboard",
        "request_user_save",
        # Domain 10
        "begin_named_step",
        "list_ai_transactions",
        "revert_ai_transaction",
    }
    assert set(TOOL_REGISTRY.keys()) == expected_tools
    assert len(TOOL_REGISTRY) == 31

    for label, schemas in (
        ("openai", get_openai_tools_schema()),
        ("anthropic", get_anthropic_tools_schema()),
        ("gemini", get_gemini_tools_schema()),
        ("mcp", get_mcp_tools_schema()),
    ):
        assert len(schemas) == 31, f"{label} schema count mismatch"
        dumped = json.dumps(schemas, ensure_ascii=False)
        assert '"$ref"' not in dumped, f"{label} schema contains unresolved $ref"
        assert '"$defs"' not in dumped, f"{label} schema contains leftover $defs"


# ======================================================================
# 2. All 10 Capability Domain Tools
# ======================================================================


def test_domain1_project_summary_and_timeline():
    # Without a mounted project
    r_disc = _run(execute_tool("get_project_summary", {}))
    assert r_disc["ok"] is True
    assert r_disc["data"]["connected"] is False

    # Mount project and verify summary
    proj = _make_test_project()
    live_workspace.set_project(proj)
    r_sum = _run(execute_tool("get_project_summary", {"include_notepad_titles": True}))
    assert r_sum["ok"] is True
    assert r_sum["data"]["connected"] is True
    assert r_sum["data"]["name"] == "AI_Test_Song"
    assert len(r_sum["data"]["tracks"]) == 1
    assert r_sum["data"]["tracks"][0]["note_count"] == 8

    # Edit project timeline, tempos, time signatures, and vocal rules
    r_edit = _run(
        execute_tool(
            "edit_project_timeline",
            {
                "name": "Starlight_Chorus",
                "tempos": [{"position": 0, "bpm": 138.0}, {"position": 3840, "bpm": 144.0}],
                "time_signatures": [{"bar_index": 0, "numerator": 3, "denominator": 4}],
                "target_engine": "v6",
                "lyric_language": "ja",
                "kana_mode": "katakana",
                "sokuon_strategy": "native",
                "choon_strategy": "expand_vowel",
                "particles": {"ha_to_wa": True, "he_to_e": False, "wo_to_o": True},
            },
        )
    )
    assert r_edit["ok"] is True
    updated = live_workspace.get_project_copy()
    assert updated is not None
    assert updated.name == "Starlight_Chorus"
    assert [t.bpm for t in updated.tempos] == [138.0, 144.0]
    assert updated.time_signatures[0].numerator == 3
    assert updated.rules.target_engine == EngineType.V6
    assert updated.rules.particles.he_to_e is False


def test_domain2_multitrack_management():
    proj = _make_test_project()
    proj.tracks[0].params = TrackParams(
        pitch_points=[PitchControlPoint(id="pp_orig", tick=480, value=120.0)],
        curves={"growl": [CurvePoint(tick=480, value=0.4)]},
    )
    live_workspace.set_project(proj)

    r_list = _run(execute_tool("list_tracks", {}))
    assert r_list["ok"] is True
    assert len(r_list["data"]["tracks"]) == 1
    t0_id = r_list["data"]["tracks"][0]["id"]

    # Add track
    r_add = _run(execute_tool("manage_track", {"action": "add", "name": "Harmony", "lyric_language": "zh"}))
    assert r_add["ok"] is True
    t1_id = r_add["data"]["track_id"]

    # Duplicate track 0 -> independent IDs
    r_dup = _run(execute_tool("manage_track", {"action": "duplicate", "track_id": t0_id, "name": "Lead Double"}))
    assert r_dup["ok"] is True
    t2_id = r_dup["data"]["track_id"]
    cur = live_workspace.get_project_copy()
    assert cur is not None and len(cur.tracks) == 3
    t0 = next(t for t in cur.tracks if t.id == t0_id)
    t2 = next(t for t in cur.tracks if t.id == t2_id)
    assert len(t2.notes) == len(t0.notes)
    assert {n.id for n in t2.notes}.isdisjoint({n.id for n in t0.notes})
    assert t2.params is not None and t2.params.pitch_points[0].id != "pp_orig"

    # Rename, select, set_mix, set_voice, shift_ticks
    assert _run(execute_tool("manage_track", {"action": "rename", "track_id": t0_id, "name": "LeadVocal"}))["ok"]
    assert _run(execute_tool("manage_track", {"action": "select", "track_id": t0_id}))["ok"]
    r_mix = _run(
        execute_tool(
            "manage_track",
            {
                "action": "set_mix",
                "track_id": t0_id,
                "muted": False,
                "solo": True,
                "volume": 0.85,
                "color": "#38BDF8",
                "show_ghost": False,
            },
        )
    )
    assert r_mix["ok"] is True

    r_voice = _run(
        execute_tool(
            "manage_track",
            {
                "action": "set_voice",
                "track_id": t0_id,
                "singer_id": 6000,
                "diffsinger_bank_id": "demo_bank",
                "diffsinger_speaker": "soft",
                "lyric_language": "ja",
            },
        )
    )
    assert r_voice["ok"] is True
    assert _run(execute_tool("manage_track", {"action": "set_voice", "track_id": t0_id, "clear_diffsinger_bank": True}))["ok"]

    # Shift ticks forward then verify negative underflow rejected
    r_shift = _run(execute_tool("manage_track", {"action": "shift_ticks", "track_id": t0_id, "delta_ticks": 240}))
    assert r_shift["ok"] is True
    cur2 = live_workspace.get_project_copy()
    assert cur2 is not None
    t0_after = next(t for t in cur2.tracks if t.id == t0_id)
    assert t0_after.name == "LeadVocal"
    assert t0_after.solo is True and t0_after.volume == pytest.approx(0.85)
    assert t0_after.diffsinger_bank_id is None
    assert t0_after.notes[0].start_pos == 720
    assert t0_after.params is not None and t0_after.params.pitch_points[0].tick == 720

    r_bad_shift = _run(execute_tool("manage_track", {"action": "shift_ticks", "track_id": t0_id, "delta_ticks": -5000}))
    assert r_bad_shift["ok"] is False

    # Delete extra tracks; deleting last remaining track must fail
    assert _run(execute_tool("manage_track", {"action": "delete", "track_id": t1_id}))["ok"]
    assert _run(execute_tool("manage_track", {"action": "delete", "track_id": t2_id}))["ok"]
    r_del_last = _run(execute_tool("manage_track", {"action": "delete", "track_id": t0_id}))
    assert r_del_last["ok"] is False


def test_domain3_notes_query_and_all_batch_edit_actions():
    proj = _make_test_project()
    live_workspace.set_project(proj)
    live_workspace.update_selection({"selected_note_ids": ["n1", "n2"]})

    # Query with pagination & filters
    r_q_page = _run(execute_tool("query_notes", {"limit": 3, "offset": 0}))
    assert r_q_page["ok"] is True
    assert r_q_page["data"]["total_matched"] == 8
    assert len(r_q_page["data"]["notes"]) == 3
    assert r_q_page["data"]["has_more"] is True

    r_q_sel = _run(execute_tool("query_notes", {"only_selected": True}))
    assert [n["id"] for n in r_q_sel["data"]["notes"]] == ["n1", "n2"]

    # Add notes
    r_add = _run(
        execute_tool(
            "batch_edit_notes",
            {
                "action": "add",
                "notes_to_add": [
                    {"id": "n_extra1", "start_pos": 4000, "length": 240, "key_number": 60, "lyric": "あ"},
                    {"id": "n_extra2", "start_pos": 4300, "length": 240, "key_number": 62, "lyric": "い"},
                ],
            },
        )
    )
    assert r_add["ok"] is True
    assert r_add["data"]["created_ids"] == ["n_extra1", "n_extra2"]

    # Update & set_note_language_lyric_phoneme
    r_upd = _run(
        execute_tool(
            "batch_edit_notes",
            {
                "action": "set_note_language_lyric_phoneme",
                "updates": [
                    {"id": "n_extra1", "lyric": "ら", "phoneme": "4 a", "lyric_language": "ja", "velocity": 100}
                ],
            },
        )
    )
    assert r_upd["ok"] is True

    # Transpose, shift_time, resize, quantize
    assert _run(execute_tool("batch_edit_notes", {"action": "transpose", "note_ids": ["n_extra1"], "semitones": 2}))["ok"]
    assert _run(execute_tool("batch_edit_notes", {"action": "shift_time", "note_ids": ["n_extra1"], "delta_ticks": 17}))["ok"]
    assert _run(execute_tool("batch_edit_notes", {"action": "resize", "note_ids": ["n_extra1"], "length": 250}))["ok"]
    assert _run(
        execute_tool(
            "batch_edit_notes",
            {"action": "quantize", "note_ids": ["n_extra1"], "grid_ticks": 120, "quantize_length": True},
        )
    )["ok"]
    cur = live_workspace.get_project_copy()
    assert cur is not None
    ex1 = next(n for n in cur.tracks[0].notes if n.id == "n_extra1")
    assert ex1.key_number == 62
    assert ex1.start_pos % 120 == 0
    assert ex1.length % 120 == 0
    assert ex1.phoneme == "4 a"

    # Legato closes gap between n_extra1 and n_extra2
    r_leg = _run(execute_tool("batch_edit_notes", {"action": "legato", "note_ids": ["n_extra1"], "max_gap_ticks": 480}))
    assert r_leg["ok"] is True
    assert r_leg["data"]["extended_count"] == 1

    # Split n4 then merge the two halves back
    r_split = _run(execute_tool("batch_edit_notes", {"action": "split", "splits": [{"id": "n4", "ratio": 0.5, "second_lyric": "-"}]}))
    assert r_split["ok"] is True
    split_right_id = r_split["data"]["created_ids"][0]
    r_merge = _run(execute_tool("batch_edit_notes", {"action": "merge", "note_ids": ["n4", split_right_id]}))
    assert r_merge["ok"] is True
    assert r_merge["data"]["new_length"] == 480

    # set_slur & set_lock & locked delete guard
    assert _run(execute_tool("batch_edit_notes", {"action": "set_slur", "note_ids": ["n_extra2"], "is_slur": True}))["ok"]
    assert _run(execute_tool("batch_edit_notes", {"action": "set_lock", "note_ids": ["n_extra2"], "locked": True}))["ok"]

    r_del_blocked = _run(execute_tool("batch_edit_notes", {"action": "delete", "note_ids": ["n_extra2"]}))
    assert r_del_blocked["ok"] is False
    r_del_force = _run(
        execute_tool("batch_edit_notes", {"action": "delete", "note_ids": ["n_extra2"], "force_locked": True})
    )
    assert r_del_force["ok"] is True
    assert r_del_force["data"]["deleted_count"] == 1


def test_domain4_structure_sections_and_slots():
    proj = _make_test_project()
    live_workspace.set_project(proj)

    r_auto = _run(execute_tool("auto_detect_structure", {"phrase_gap_ticks": 360, "section_gap_ticks": 600}))
    assert r_auto["ok"] is True
    assert r_auto["data"]["slot_count"] == 2

    r_st = _run(execute_tool("get_structure", {}))
    assert r_st["ok"] is True
    secs = r_st["data"]["sections"]
    slots = r_st["data"]["slots"]
    assert len(secs) >= 1 and len(slots) == 2

    # Section add / rename / reorder / delete
    r_sadd = _run(execute_tool("manage_sections", {"action": "add", "label": "Chorus", "start_tick": 4000, "end_tick": 6000}))
    assert r_sadd["ok"] is True
    new_sec_id = r_sadd["data"]["section"]["id"]
    assert _run(execute_tool("manage_sections", {"action": "rename", "section_id": new_sec_id, "label": "Bridge"}))["ok"]
    all_sec_ids = [s["id"] for s in _run(execute_tool("get_structure", {}))["data"]["sections"]]
    assert _run(execute_tool("manage_sections", {"action": "reorder", "section_ids_order": list(reversed(all_sec_ids))}))["ok"]

    # Slot operations: move_to_section, split_at_tick, merge_next, swap_or_copy_lyric, clear_lyric, duplicate, create_from_range, delete
    sl0_id, sl1_id = slots[0]["id"], slots[1]["id"]
    assert _run(execute_tool("manage_slots", {"action": "move_to_section", "slot_id": sl1_id, "section_id": new_sec_id}))["ok"]

    r_split = _run(execute_tool("manage_slots", {"action": "split_at_tick", "slot_id": sl0_id, "split_tick": 960}))
    assert r_split["ok"] is True
    assert _run(execute_tool("manage_slots", {"action": "merge_next", "slot_id": sl0_id}))["ok"]

    # Copy then swap lyrics
    assert _run(execute_tool("manage_slots", {"action": "swap_or_copy_lyric", "slot_id": sl0_id, "target_slot_id": sl1_id, "swap": False}))["ok"]
    assert _run(execute_tool("manage_slots", {"action": "clear_lyric", "slot_id": sl1_id}))["ok"]
    assert _run(execute_tool("manage_slots", {"action": "swap_or_copy_lyric", "slot_id": sl0_id, "target_slot_id": sl1_id, "swap": True}))["ok"]

    r_dup = _run(execute_tool("manage_slots", {"action": "duplicate", "slot_id": sl1_id}))
    assert r_dup["ok"] is True
    dup_slot_id = r_dup["data"]["new_slot"]["id"]

    r_cfr = _run(execute_tool("manage_slots", {"action": "create_from_range", "start_tick": 7000, "end_tick": 7960, "lyric_text": "ほし"}))
    assert r_cfr["ok"] is True
    cfr_id = r_cfr["data"]["slot"]["id"]

    assert _run(execute_tool("manage_slots", {"action": "delete", "slot_id": dup_slot_id}))["ok"]
    assert _run(execute_tool("manage_slots", {"action": "delete", "slot_id": cfr_id}))["ok"]
    assert _run(execute_tool("manage_sections", {"action": "delete", "section_id": new_sec_id}))["ok"]


def test_domain5_multilang_mora_validation_filling_and_notepad():
    proj = _make_test_project()
    live_workspace.set_project(proj)

    # Japanese, Chinese, English mora analysis
    r_ja = _run(execute_tool("analyze_lyrics_mora", {"text": "空へ羽ばたく", "lyric_language": "ja"}))
    assert r_ja["ok"] is True
    assert r_ja["data"]["total_morae"] >= 6

    r_zh = _run(execute_tool("analyze_lyrics_mora", {"text": "星光闪烁", "lyric_language": "zh"}))
    assert r_zh["ok"] is True
    assert r_zh["data"]["total_morae"] == 4

    r_en = _run(execute_tool("analyze_lyrics_mora", {"text": "shining starlight", "lyric_language": "en"}))
    assert r_en["ok"] is True
    assert r_en["data"]["total_morae"] == 4

    slots = _run(execute_tool("get_structure", {}))["data"]["slots"]
    sl0, sl1 = slots[0]["id"], slots[1]["id"]

    # Batch fill lyrics via bulk_text on Japanese slots first
    r_batch = _run(execute_tool("batch_fill_lyrics", {"bulk_text": "そらとぶ\nほしふる"}))
    assert r_batch["ok"] is True
    assert r_batch["data"]["total_assigned"] == 8
    assert r_batch["data"]["total_overflow"] == 0

    # Fill slot 0 with exact 4-mora Japanese, then overflow test, then Chinese and English
    r_fill_exact = _run(execute_tool("fill_slot_lyrics", {"slot_id": sl0, "lyric_text": "はるかぜ", "lyric_language": "ja"}))
    assert r_fill_exact["ok"] is True
    assert r_fill_exact["data"]["exact_match"] is True
    assert r_fill_exact["data"]["assigned_count"] == 4

    r_fill_over = _run(execute_tool("fill_slot_lyrics", {"slot_id": sl0, "lyric_text": "はるかぜそらへ", "lyric_language": "ja"}))
    assert r_fill_over["ok"] is True
    assert r_fill_over["data"]["overflow_count"] > 0
    assert r_fill_over["data"]["exact_match"] is False

    r_fill_zh = _run(execute_tool("fill_slot_lyrics", {"slot_id": sl0, "lyric_text": "星光闪烁", "lyric_language": "zh"}))
    assert r_fill_zh["ok"] is True
    assert r_fill_zh["data"]["exact_match"] is True

    r_fill_en = _run(execute_tool("fill_slot_lyrics", {"slot_id": sl1, "lyric_text": "shining starlight", "lyric_language": "en"}))
    assert r_fill_en["ok"] is True
    assert r_fill_en["data"]["exact_match"] is True

    # Batch fill via slot_updates switching both slots back to ja
    r_batch_upd = _run(
        execute_tool(
            "batch_fill_lyrics",
            {
                "slot_updates": [
                    {"slot_id": sl0, "lyric_text": "さくらさ", "lyric_language": "ja"},
                    {"slot_id": sl1, "lyric_text": "かぜふく", "lyric_language": "ja"},
                ]
            },
        )
    )
    assert r_batch_upd["ok"] is True
    assert r_batch_upd["data"]["total_assigned"] == 8

    # Notepad CRUD
    r_np_add = _run(execute_tool("manage_notepad", {"action": "add", "title": "Draft 1", "content": "夜空の星"}))
    assert r_np_add["ok"] is True
    pid = r_np_add["data"]["page"]["id"]
    assert _run(execute_tool("manage_notepad", {"action": "list"}))["data"]["count"] == 1
    assert _run(execute_tool("manage_notepad", {"action": "read", "page_id": pid}))["data"]["page"]["content"] == "夜空の星"
    assert _run(execute_tool("manage_notepad", {"action": "rename", "page_id": pid, "title": "Chorus Draft"}))["ok"]
    assert _run(execute_tool("manage_notepad", {"action": "update", "page_id": pid, "content": "夜空の星が光る"}))["ok"]
    assert _run(execute_tool("manage_notepad", {"action": "delete", "page_id": pid}))["data"]["remaining"] == 0


def test_domain6_pitch_gestures_all_13_curves_phonemes_and_retake(monkeypatch: pytest.MonkeyPatch):
    from app.ai import tools as ai_tools

    proj = _make_test_project()
    live_workspace.set_project(proj)

    # 1. PCHIP pitch control points validation, offset clamping, delete, clear
    r_pp_invalid = _run(
        execute_tool(
            "set_pitch_control_points",
            {
                "pitch_mode": "offset",
                "upsert_points": [{"id": "p_bad", "tick": 480, "value": -2000.0}],
            },
        )
    )
    assert r_pp_invalid["ok"] is False

    r_pp = _run(
        execute_tool(
            "set_pitch_control_points",
            {
                "pitch_mode": "offset",
                "upsert_points": [
                    {"id": "p_a", "tick": 480, "value": 5000.0, "interp": "pchip"},  # clamped to +1200 in offset mode
                    {"id": "p_b", "tick": 720, "value": 300.0, "interp": "linear"},
                    {"id": "p_c", "tick": 2400, "value": 150.0, "interp": "ease"},
                ],
            },
        )
    )
    assert r_pp["ok"] is True
    cur = live_workspace.get_project_copy()
    assert cur is not None and cur.tracks[0].params is not None
    p_a = next(p for p in cur.tracks[0].params.pitch_points if p.id == "p_a")
    assert p_a.value == pytest.approx(1200.0)
    assert _run(execute_tool("set_pitch_control_points", {"delete_ids": ["p_b"]}))["data"]["total_pitch_points"] == 2
    assert _run(execute_tool("set_pitch_control_points", {"clear_all": True}))["data"]["total_pitch_points"] == 0

    # 2. All 6 vocal gesture macros
    for gesture, extra in (
        ("scoop", {"note_ids": ["n1"], "cents": -160.0}),
        ("fall", {"note_ids": ["n4"], "cents": -220.0}),
        ("portamento", {"note_ids": ["n2", "n3"], "transition_ticks": 100}),
        ("vibrato_ramp", {"note_ids": ["n4"], "depth_cents": 65.0, "rate_hz": 5.8}),
        ("breathy_release", {"note_ids": ["n8"], "breathiness_peak": 0.7, "dynamics_drop_db": -8.0}),
        ("tension_push", {"note_ids": ["n5", "n6", "n7", "n8"], "tension_peak": 0.6, "expr_peak": 1.4}),
    ):
        res_g = _run(execute_tool("apply_vocal_gesture", {"gesture": gesture, **extra}))
        assert res_g["ok"] is True, f"gesture {gesture} failed: {res_g}"

    # 3. All 13 expression curve channels draw + strict min/max clamping + outside preservation
    assert len(CURVE_CHANNEL_SPECS) == 13
    for ch, spec in CURVE_CHANNEL_SPECS.items():
        # Draw far-out anchor at tick 6000 first
        mid_val = (spec["min"] + spec["max"]) * 0.5
        r_out = _run(
            execute_tool(
                "edit_expression_curve",
                {
                    "action": "draw",
                    "channel": ch,
                    "interpolation": "linear",
                    "keyframes": [{"tick": 6000, "value": mid_val}, {"tick": 6480, "value": mid_val}],
                },
            )
        )
        assert r_out["ok"] is True

        # Draw extreme out-of-range values inside [480, 1200]
        r_draw = _run(
            execute_tool(
                "edit_expression_curve",
                {
                    "action": "draw",
                    "channel": ch,
                    "interpolation": "smooth",
                    "keyframes": [
                        {"tick": 480, "value": -99999.0},
                        {"tick": 840, "value": 99999.0},
                        {"tick": 1200, "value": spec["default"]},
                    ],
                },
            )
        )
        assert r_draw["ok"] is True, f"draw failed for {ch}: {r_draw}"
        p_check = live_workspace.get_project_copy()
        assert p_check is not None and p_check.tracks[0].params is not None
        pts = p_check.tracks[0].params.curves[ch]
        assert all(spec["min"] - 1e-6 <= pt.value <= spec["max"] + 1e-6 for pt in pts), f"clamp violated on {ch}"
        # Outside anchor at 6480 preserved
        far_pt = next(pt for pt in pts if pt.tick == 6480)
        assert far_pt.value == pytest.approx(mid_val, abs=1e-3)

    # Smooth (gaussian + moving_average + pitch_points) & erase & set_morph_speaker
    assert _run(
        execute_tool(
            "edit_expression_curve",
            {"action": "smooth", "channel": "growl", "start_tick": 480, "end_tick": 1200, "smooth_method": "gaussian"},
        )
    )["ok"]
    assert _run(
        execute_tool(
            "edit_expression_curve",
            {"action": "smooth", "channel": "pitch_points", "start_tick": 400, "end_tick": 1600, "smooth_method": "moving_average"},
        )
    )["ok"]
    assert _run(
        execute_tool(
            "edit_expression_curve",
            {"action": "erase", "channel": "growl", "start_tick": 480, "end_tick": 1200},
        )
    )["ok"]
    assert _run(
        execute_tool("edit_expression_curve", {"action": "set_morph_speaker", "morph_target_speaker": "power"})
    )["data"]["morph_target_speaker"] == "power"

    # 4. Phoneme timing overrides (upsert + validation + remove)
    r_ph = _run(
        execute_tool(
            "set_phoneme_timing",
            {"overrides": [{"note_id": "n1", "consonant_scale": 1.6, "vowel_offset_ms": 20.0}]},
        )
    )
    assert r_ph["ok"] is True
    assert r_ph["data"]["total_overrides"] == 1
    assert _run(
        execute_tool(
            "set_phoneme_timing",
            {"overrides": [{"note_id": "n1", "consonant_scale": 9.9, "vowel_offset_ms": 0.0}]},
        )
    )["ok"] is False

    # 5. Inspect expression curves
    r_insp = _run(execute_tool("inspect_expression_curves", {"start_tick": 0, "end_tick": 4000}))
    assert r_insp["ok"] is True
    assert r_insp["data"]["has_active_expression"] is True
    assert "n1" in r_insp["data"]["phoneme_overrides"]

    # Remove phoneme override
    assert _run(execute_tool("set_phoneme_timing", {"remove_note_ids": ["n1"]}))["data"]["total_overrides"] == 0

    # 6. Predict AI baseline & run AI retake with lightweight mocked backend engine
    fake_pred = {
        "start_tick": 480,
        "end_tick": 3600,
        "base_pitch_cents": [[480, 6400.0], [960, 6900.0]],
        "final_pitch_cents": [[480, 6450.0], [960, 6920.0]],
        "base_variance": {"dynamics": [[480, 0.0], [960, 1.5]]},
        "capabilities": {"supports_retake": True},
    }
    monkeypatch.setattr(ai_tools.embedded_singer, "predict_expression_curves", lambda **kw: fake_pred)
    monkeypatch.setattr(ai_tools.diffsinger_engine, "predict_expression_curves", lambda **kw: fake_pred)

    r_pred = _run(execute_tool("predict_ai_baseline_curves", {"engine": "voicevox"}))
    assert r_pred["ok"] is True
    assert r_pred["data"]["base_pitch_cents"]["count"] == 2

    r_retake1 = _run(
        execute_tool(
            "run_ai_retake",
            {"bank_id": "demo_bank", "start_tick": 480, "end_tick": 1680, "target": "pitch", "seed": 42},
        )
    )
    assert r_retake1["ok"] is True
    assert r_retake1["data"]["applied_region"]["take_index"] == 0

    r_retake2 = _run(
        execute_tool(
            "run_ai_retake",
            {"bank_id": "demo_bank", "start_tick": 480, "end_tick": 1680, "target": "pitch", "seed": 99},
        )
    )
    assert r_retake2["ok"] is True
    assert r_retake2["data"]["applied_region"]["take_index"] == 1


def test_domain7_8_9_10_transport_view_voicebanks_clipboard_and_safe_save(tmp_path: Path):
    proj = _make_test_project()
    fake_source = tmp_path / "must_not_be_touched.vsqx"
    proj.source_path = str(fake_source)
    proj.can_in_place_patch = True
    live_workspace.set_project(proj)

    events: list[dict[str, Any]] = []
    live_workspace.add_activity_listener(lambda ev: events.append(ev.model_dump()))

    # Domain 7: transport & view
    assert _run(execute_tool("control_transport", {"action": "play_range", "start_tick": 480, "end_tick": 1680}))["ok"]
    assert _run(execute_tool("control_transport", {"action": "set_loop", "enabled": True}))["ok"]
    assert _run(execute_tool("control_view", {"action": "focus_range", "start_tick": 480, "end_tick": 1680}))["ok"]
    assert _run(
        execute_tool(
            "control_view",
            {"action": "set_curve_lanes", "show_curves": True, "active_curve_channel": "growl"},
        )
    )["ok"]

    # Domain 8: voicebanks
    r_vb = _run(execute_tool("list_available_voicebanks", {"include_catalog_summary": True}))
    assert r_vb["ok"] is True
    assert "voicevox_builtin" in r_vb["data"] and "compute" in r_vb["data"]

    # Domain 9: clipboard & safe save confirmation (MUST NEVER write to disk)
    r_clip = _run(execute_tool("export_lyrics_clipboard", {"engine": "cevio"}))
    assert r_clip["ok"] is True
    assert "さ" in r_clip["data"]["text"]

    r_save = _run(execute_tool("request_user_save", {"save_kind": "in_place", "reason": "请确认保存"}))
    assert r_save["ok"] is True
    assert r_save["data"]["disk_written"] is False
    assert r_save["data"]["command"] == "request_save_confirmation"
    assert not fake_source.exists()

    ui_cmds = [e["payload"]["command"] for e in events if e["type"] == "ui_command"]
    assert "play_range" in ui_cmds
    assert "focus_range" in ui_cmds
    assert "request_save_confirmation" in ui_cmds


# ======================================================================
# 3. Transaction Aggregation, Checkpoint Rollback, Orthogonal Single Undo & Redo
# ======================================================================


def test_transactions_aggregation_checkpoint_single_orthogonal_conflict_and_redo():
    proj = _make_test_project()
    live_workspace.set_project(proj)

    # Add a second track for cross-track orthogonal tests
    r_t2 = _run(execute_tool("manage_track", {"action": "add", "name": "Track2"}))
    assert r_t2["ok"] is True
    t0_id = live_workspace.get_project_copy().tracks[0].id
    t1_id = r_t2["data"]["track_id"]

    # Turn aggregation with explicit named step split
    ctx = ToolExecutionContext(session_id="s_agg", turn_id="t_agg", source="api")
    live_workspace.begin_turn_transaction("s_agg", "t_agg", source="api", title="阶段一：主轨调音")
    assert _run(
        execute_tool(
            "edit_expression_curve",
            {
                "action": "draw",
                "track_id": t0_id,
                "channel": "growl",
                "interpolation": "linear",
                "keyframes": [{"tick": 480, "value": 0.6}, {"tick": 960, "value": 0.6}],
            },
            ctx,
        )
    )["ok"]
    # Named step commits step 1 and opens step 2
    r_step = _run(execute_tool("begin_named_step", {"title": "阶段二：主轨气声"}, ctx))
    assert r_step["ok"] is True
    tx_growl_id = r_step["data"]["committed_previous_tx_id"]
    assert tx_growl_id is not None

    assert _run(
        execute_tool(
            "edit_expression_curve",
            {
                "action": "draw",
                "track_id": t0_id,
                "channel": "breathiness",
                "interpolation": "linear",
                "keyframes": [{"tick": 480, "value": 0.5}, {"tick": 960, "value": 0.5}],
            },
            ctx,
        )
    )["ok"]
    tx_breath = live_workspace.commit_turn_transaction("s_agg", "t_agg")
    assert tx_breath is not None
    assert tx_breath.title == "阶段二：主轨气声"

    # Independent mutation on Track2
    r_t2_note = _run(
        execute_tool(
            "batch_edit_notes",
            {
                "action": "add",
                "track_id": t1_id,
                "notes_to_add": [{"id": "t2_n1", "start_pos": 480, "length": 480, "key_number": 60, "lyric": "あ"}],
            },
        )
    )
    assert r_t2_note["ok"] is True

    # Orthogonal single undo on tx_growl_id MUST succeed while keeping breathiness & Track2 note!
    r_single_ok = client.post(
        f"/api/ai/transactions/{tx_growl_id}/revert",
        headers=AUTH_HEADERS,
        json={"mode": "single"},
    )
    assert r_single_ok.status_code == 200
    assert r_single_ok.json()["reverted"] is True
    cur = live_workspace.get_project_copy()
    assert cur is not None
    assert "growl" not in (cur.tracks[0].params.curves if cur.tracks[0].params else {})
    assert "breathiness" in cur.tracks[0].params.curves
    assert len(cur.tracks[1].notes) == 1

    # Redo tx_growl_id restores growl while keeping breathiness & Track2 note
    r_redo_ok = client.post(f"/api/ai/transactions/{tx_growl_id}/redo", headers=AUTH_HEADERS)
    assert r_redo_ok.status_code == 200
    assert r_redo_ok.json()["restored"] is True
    cur2 = live_workspace.get_project_copy()
    assert cur2 is not None and "growl" in cur2.tracks[0].params.curves
    assert "breathiness" in cur2.tracks[0].params.curves

    # Dependent conflict pair on Track0 notes: tx_a updates lyric, tx_b transposes
    r_a = _run(
        execute_tool(
            "batch_edit_notes",
            {"action": "update", "track_id": t0_id, "updates": [{"id": "n1", "lyric": "み"}]},
        )
    )
    tx_a_id = r_a["tx_id"]
    r_b = _run(
        execute_tool(
            "batch_edit_notes",
            {"action": "transpose", "track_id": t0_id, "note_ids": ["n1"], "semitones": 3},
        )
    )
    tx_b_id = r_b["tx_id"]

    # Single revert of tx_a must be rejected with requires_checkpoint=True
    r_conflict = client.post(
        f"/api/ai/transactions/{tx_a_id}/revert",
        headers=AUTH_HEADERS,
        json={"mode": "single"},
    )
    assert r_conflict.status_code == 200
    c_body = r_conflict.json()
    assert c_body["ok"] is False
    assert c_body["requires_checkpoint"] is True
    assert "checkpoint" in c_body["error"]

    # Checkpoint revert of tx_a rolls back BOTH tx_a and tx_b
    r_ckpt = client.post(
        f"/api/ai/transactions/{tx_a_id}/revert",
        headers=AUTH_HEADERS,
        json={"mode": "checkpoint"},
    )
    assert r_ckpt.status_code == 200
    assert tx_a_id in r_ckpt.json()["reverted_tx_ids"]
    assert tx_b_id in r_ckpt.json()["reverted_tx_ids"]
    cur3 = live_workspace.get_project_copy()
    n1_restored = next(n for n in cur3.tracks[0].notes if n.id == "n1")
    assert n1_restored.lyric == "さ"
    assert n1_restored.key_number == 64

    # Out-of-order redo of tx_b while tx_a is reverted must fail; ordered redo succeeds
    assert client.post(f"/api/ai/transactions/{tx_b_id}/redo", headers=AUTH_HEADERS).status_code == 400
    assert client.post(f"/api/ai/transactions/{tx_a_id}/redo", headers=AUTH_HEADERS).status_code == 200
    assert client.post(f"/api/ai/transactions/{tx_b_id}/redo", headers=AUTH_HEADERS).status_code == 200
    cur4 = live_workspace.get_project_copy()
    n1_final = next(n for n in cur4.tracks[0].notes if n.id == "n1")
    assert n1_final.lyric == "み" and n1_final.key_number == 67

    # List transactions via tool and REST
    r_list_tx = _run(execute_tool("list_ai_transactions", {"limit": 20}))
    assert r_list_tx["ok"] is True and r_list_tx["data"]["count"] >= 4
    r_tool_rev = _run(execute_tool("revert_ai_transaction", {"tx_id": tx_b_id, "mode": "single"}))
    assert r_tool_rev["ok"] is True
    assert _run(execute_tool("revert_ai_transaction", {"tx_id": tx_b_id, "redo": True}))["ok"] is True


# ======================================================================
# 4. Streamable HTTP MCP Protocol, Auth, Resource Sandbox & Bridge Discovery
# ======================================================================


def test_mcp_streamable_http_protocol_auth_resources_and_bridge_discovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    live_workspace.set_project(_make_test_project())

    # 1. Auth guardrails
    assert client.post("/api/ai/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401
    assert (
        client.post(
            "/api/ai/mcp",
            headers={"Authorization": "Bearer wrong-token"},
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        ).status_code
        == 401
    )
    # Regular X-Utatan-Token alone must NOT authorize MCP endpoint
    assert (
        client.post(
            "/api/ai/mcp",
            headers=AUTH_HEADERS,
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        ).status_code
        == 401
    )
    # Non-loopback Origin must be blocked (403)
    assert (
        client.post(
            "/api/ai/mcp",
            headers={**MCP_AUTH_HEADERS, "Origin": "https://evil.example"},
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        ).status_code
        == 403
    )

    # 2. Initialize -> notifications/initialized -> ping -> tools/list -> tools/call
    r_init = client.post(
        "/api/ai/mcp",
        headers=MCP_AUTH_HEADERS,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "clientInfo": {"name": "pytest", "version": "1.0"}},
        },
    )
    assert r_init.status_code == 200
    mcp_sid = r_init.headers.get("mcp-session-id")
    assert mcp_sid
    init_body = r_init.json()
    assert init_body["result"]["protocolVersion"] == "2025-03-26"
    assert init_body["result"]["serverInfo"]["name"] == "utatan-mcp"

    mcp_hdrs = {**MCP_AUTH_HEADERS, "Mcp-Session-Id": mcp_sid}
    r_notif = client.post(
        "/api/ai/mcp",
        headers=mcp_hdrs,
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
    )
    assert r_notif.status_code == 202

    r_ping = client.post("/api/ai/mcp", headers=mcp_hdrs, json={"jsonrpc": "2.0", "id": 2, "method": "ping"})
    assert r_ping.status_code == 200 and r_ping.json()["result"] == {}

    r_tools = client.post("/api/ai/mcp", headers=mcp_hdrs, json={"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
    assert r_tools.status_code == 200
    tools_list = r_tools.json()["result"]["tools"]
    assert len(tools_list) == 31

    # tools/call read & mutate + unknown tool rejection
    r_call = client.post(
        "/api/ai/mcp",
        headers=mcp_hdrs,
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "manage_track", "arguments": {"action": "rename", "name": "MCP_Renamed"}},
        },
    )
    assert r_call.status_code == 200
    call_res = r_call.json()["result"]
    assert call_res["isError"] is False
    parsed_call = json.loads(call_res["content"][0]["text"])
    assert parsed_call["ok"] is True
    assert live_workspace.get_project_copy().tracks[0].name == "MCP_Renamed"

    r_unknown = client.post(
        "/api/ai/mcp",
        headers=mcp_hdrs,
        json={"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "shell_exec", "arguments": {}}},
    )
    assert r_unknown.json()["error"]["code"] == -32602

    # 3. Resources list & read + unauthorized path URI rejection
    r_res_list = client.post(
        "/api/ai/mcp", headers=mcp_hdrs, json={"jsonrpc": "2.0", "id": 6, "method": "resources/list"}
    )
    uris = [item["uri"] for item in r_res_list.json()["result"]["resources"]]
    assert "utatan://project/summary" in uris

    r_res_ok = client.post(
        "/api/ai/mcp",
        headers=mcp_hdrs,
        json={"jsonrpc": "2.0", "id": 7, "method": "resources/read", "params": {"uri": "utatan://project/summary"}},
    )
    assert r_res_ok.status_code == 200
    assert "MCP_Renamed" in r_res_ok.json()["result"]["contents"][0]["text"]

    for evil_uri in (
        "file:///etc/passwd",
        "file:///C:/Windows/win.ini",
        "utatan://../../etc/passwd",
        "http://127.0.0.1:8000/api/health",
    ):
        r_evil = client.post(
            "/api/ai/mcp",
            headers=mcp_hdrs,
            json={"jsonrpc": "2.0", "id": 8, "method": "resources/read", "params": {"uri": evil_uri}},
        )
        assert r_evil.status_code == 200
        assert r_evil.json()["error"]["code"] == -32602

    # 4. External MCP toggle blocks external requests
    live_workspace.set_external_mcp_enabled(False)
    r_off = client.post("/api/ai/mcp", headers=mcp_hdrs, json={"jsonrpc": "2.0", "id": 9, "method": "ping"})
    assert r_off.status_code == 403
    live_workspace.set_external_mcp_enabled(True)

    # DELETE session
    assert client.delete("/api/ai/mcp", headers=mcp_hdrs).status_code == 204

    # 5. bridge.json discovery write/read/reparse guard/remove
    bpath = mcp_stdio_bridge.write_bridge_discovery_file(port=18999, token=MCP_SESSION_TOKEN)
    assert bpath is not None and bpath.is_file()
    info = mcp_stdio_bridge.read_bridge_discovery_file()
    assert info is not None and info["port"] == 18999 and info["token"] == MCP_SESSION_TOKEN

    # Simulate NTFS reparse point on bridge.json -> refused cleanly
    orig_lstat = Path.lstat

    def _fake_reparse_lstat(self: Path):
        real = orig_lstat(self)
        if self == bpath:
            return SimpleNamespace(
                st_mode=real.st_mode,
                st_nlink=real.st_nlink,
                st_size=real.st_size,
                st_file_attributes=0x400,
            )
        return real

    monkeypatch.setattr(Path, "lstat", _fake_reparse_lstat)
    assert mcp_stdio_bridge.read_bridge_discovery_file() is None
    monkeypatch.setattr(Path, "lstat", orig_lstat)
    assert mcp_stdio_bridge.remove_bridge_discovery_file() is True
    assert not bpath.exists()


# ======================================================================
# 5. Windows DPAPI Secret Storage & SSRF URL Guardrails
# ======================================================================


def test_dpapi_secret_storage_and_ssrf_url_guardrails(_isolate_ai_runtime: Path):
    sandbox_root = _isolate_ai_runtime
    raw_secret = "sk-utatan-super-secret-key-9876"

    # Direct DPAPI roundtrip
    cipher = secret_store.encrypt_secret_dpapi(raw_secret)
    assert cipher != raw_secret
    assert raw_secret not in cipher
    assert secret_store.decrypt_secret_dpapi(cipher) == raw_secret

    # Secret store persistence + masking + zero plaintext on disk
    st = secret_store.save_secret("api_key_openai_compat", raw_secret)
    assert st["has_key"] is True
    assert st["masked"] == "sk-****9876"
    assert secret_store.load_secret("api_key_openai_compat") == raw_secret

    sec_file = sandbox_root / "ai_secrets.json"
    assert sec_file.is_file()
    sec_text = sec_file.read_text(encoding="utf-8")
    assert raw_secret not in sec_text
    if os.name == "nt":
        assert '"scheme": "dpapi"' in sec_text

    # Config API never returns plaintext key and never writes plaintext to ai_config.json
    r_cfg = client.post(
        "/api/ai/config",
        headers=AUTH_HEADERS,
        json={
            "active_driver": "api",
            "api": {
                "protocol": "openai_compat",
                "base_url": "https://api.openai.com/v1",
                "model": "gpt-4o-mini",
                "api_key": "sk-live-secret-token-4321",
            },
        },
    )
    assert r_cfg.status_code == 200
    cfg_body = r_cfg.json()
    assert cfg_body["api"]["has_api_key"] is True
    assert cfg_body["api"]["api_key_masked"] == "sk-****4321"
    assert "sk-live-secret-token-4321" not in json.dumps(cfg_body)

    cfg_disk = (sandbox_root / "ai_config.json").read_text(encoding="utf-8")
    assert "sk-live-secret-token-4321" not in cfg_disk

    # Clear key removes stored secret
    r_clr = client.post(
        "/api/ai/config",
        headers=AUTH_HEADERS,
        json={"api": {"clear_api_key": True}},
    )
    assert r_clr.status_code == 200
    assert r_clr.json()["api"]["has_api_key"] is False

    # SSRF guardrails: blocked targets
    blocked_urls = [
        "http://169.254.169.254/latest/meta-data",
        "https://169.254.169.254/v1",
        "file:///C:/Windows/win.ini",
        "file:///etc/passwd",
        "http://10.0.0.1/v1",
        "https://192.168.1.50/v1",
        "https://172.16.0.10/v1",
        "https://100.100.100.200/v1",
        "https://[::ffff:169.254.169.254]/v1",
        "https://2852039166/v1",
        "https://metadata.google.internal/v1",
        "http://api.openai.com/v1",
        "https://user:pass@api.openai.com/v1",
        "ftp://api.openai.com/v1",
    ]
    for bad_url in blocked_urls:
        with pytest.raises(ValueError):
            assert_safe_llm_base_url(bad_url)
        r_bad = client.post(
            "/api/ai/config",
            headers=AUTH_HEADERS,
            json={"api": {"base_url": bad_url}},
        )
        assert r_bad.status_code == 400, f"SSRF URL was not blocked: {bad_url}"

    # SSRF guardrails: allowed public https:// and local loopback http://
    allowed_urls = [
        "https://api.openai.com/v1",
        "https://api.anthropic.com",
        "https://generativelanguage.googleapis.com",
        "http://127.0.0.1:11434/v1",
        "http://localhost:1234/v1",
    ]
    for ok_url in allowed_urls:
        assert assert_safe_llm_base_url(ok_url) == ok_url
        r_ok = client.post(
            "/api/ai/config",
            headers=AUTH_HEADERS,
            json={"api": {"base_url": ok_url}},
        )
        assert r_ok.status_code == 200, f"Valid URL was rejected: {ok_url}"


# ======================================================================
# 6. Simulated SSE Multi-Round Tool Calling, Cancellation & Driver Safety Gates
# ======================================================================


def test_api_driver_simulated_sse_multiround_loop_and_cancel():
    live_workspace.set_project(_make_test_project())

    # --- A. OpenAI-compatible multi-round SSE through ai_session_manager ---
    openai_requests: list[dict[str, Any]] = []

    def _openai_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        openai_requests.append(body)
        if len(openai_requests) == 1:
            args_part1 = '{"action":"update","updates":[{"id":"n1",'
            args_part2 = '"lyric":"み"}]}'
            sse_lines = [
                f'data: {json.dumps({"choices": [{"delta": {"reasoning_content": "先修改音符歌词"}}]})}\n\n',
                f'data: {json.dumps({"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1", "type": "function", "function": {"name": "batch_edit_notes", "arguments": args_part1}}]}}]})}\n\n',
                f'data: {json.dumps({"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": args_part2}}]}}]})}\n\n',
                "data: [DONE]\n\n",
            ]
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content="".join(sse_lines).encode("utf-8"))
        # Round 2 receives tool result and finishes with text
        assert any(m.get("role") == "tool" and m.get("tool_call_id") == "call_1" for m in body["messages"])
        sse_lines = [
            f'data: {json.dumps({"choices": [{"delta": {"content": "已将音符 n1 歌词修改为 み。"}}]})}\n\n',
            "data: [DONE]\n\n",
        ]
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content="".join(sse_lines).encode("utf-8"))

    mock_api_driver = ApiDriver(
        http_client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(_openai_handler))
    )
    ai_session_manager.set_driver_instance("api", mock_api_driver)
    ai_session_manager.update_config(
        {
            "active_driver": "api",
            "api": {"protocol": "openai_compat", "base_url": "http://127.0.0.1:11434/v1", "model": "mock-model"},
        }
    )

    async def _run_openai_flow():
        sess = ai_session_manager.create_session(title="OpenAI Mock", driver="api")
        sid = sess["id"]
        sub_id, queue = ai_session_manager.register_event_stream(session_id=sid)
        try:
            await ai_session_manager.send_message(sid, "把 n1 歌词改为 み")
            seen_types: list[str] = []
            for _ in range(40):
                ev = await asyncio.wait_for(queue.get(), timeout=5.0)
                seen_types.append(ev["type"])
                if ev["type"] in ("turn_completed", "turn_error", "turn_cancelled"):
                    break
            detail = ai_session_manager.get_session(sid)
            return seen_types, detail
        finally:
            ai_session_manager.unregister_event_stream(sub_id)

    seen_events, detail = _run(_run_openai_flow())
    assert len(openai_requests) == 2
    assert "thinking_delta" in seen_events
    assert "tool_start" in seen_events and "tool_end" in seen_events
    assert "transaction_committed" in seen_events
    assert "turn_completed" in seen_events
    assert detail is not None
    asst = detail["messages"][-1]
    assert asst["status"] == "done"
    assert "み" in asst["content"]
    assert len(asst["transaction_ids"]) == 1
    assert live_workspace.get_project_copy().tracks[0].notes[0].lyric == "み"

    # --- B. Anthropic Messages SSE multi-round loop ---
    anth_calls = 0

    def _anthropic_handler(request: httpx.Request) -> httpx.Response:
        nonlocal anth_calls
        anth_calls += 1
        if anth_calls == 1:
            chunks = [
                'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"thinking","thinking":""}}\n\n',
                'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"thinking_delta","thinking":"分析轨道"}}\n\n',
                'event: content_block_start\ndata: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"toolu_1","name":"manage_track"}}\n\n',
                'event: content_block_delta\ndata: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\\"action\\":\\"rename\\",\\"name\\":\\"AnthTrack\\"}"}}\n\n',
                'event: message_stop\ndata: {"type":"message_stop"}\n\n',
            ]
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content="".join(chunks).encode("utf-8"))
        chunks = [
            'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}\n\n',
            'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"已重命名为 AnthTrack。"}}\n\n',
            'event: message_stop\ndata: {"type":"message_stop"}\n\n',
        ]
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content="".join(chunks).encode("utf-8"))

    async def _run_anthropic_direct():
        drv = ApiDriver(http_client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(_anthropic_handler)))
        emitted: list[tuple[str, dict[str, Any]]] = []

        async def _emit(ev: str, data: dict[str, Any]):
            emitted.append((ev, data))

        async def _exec(name: str, args: dict[str, Any]):
            return await execute_tool(name, args)

        ctx = DriverTurnContext(
            session_id="s_anth",
            turn_id="t_anth",
            user_message="重命名音轨",
            history=[],
            context_summary="",
            config=DriverConfig(
                driver="api",
                api_protocol="anthropic",
                api_base_url="https://api.anthropic.com",
                api_model="claude-mock",
                api_key="sk-ant-test",
            ),
            emit=_emit,
            request_approval=lambda *a: asyncio.sleep(0, result=False),
            cancel_event=asyncio.Event(),
            execute_tool=_exec,
            tool_schemas_openai=get_openai_tools_schema(),
        )
        return await drv.run_turn(ctx), emitted

    anth_reply, anth_emitted = _run(_run_anthropic_direct())
    assert anth_calls == 2
    assert "AnthTrack" in anth_reply
    assert any(ev == "thought_delta" for ev, _ in anth_emitted)
    assert live_workspace.get_project_copy().tracks[0].name == "AnthTrack"

    # --- C. Gemini REST SSE multi-round loop ---
    gem_calls = 0

    def _gemini_handler(request: httpx.Request) -> httpx.Response:
        nonlocal gem_calls
        gem_calls += 1
        if gem_calls == 1:
            p1 = {"candidates": [{"content": {"parts": [{"thought": True, "text": "准备重命名"}, {"functionCall": {"name": "manage_track", "args": {"action": "rename", "name": "GemTrack"}}}]}}]}
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=f"data: {json.dumps(p1)}\n\n".encode("utf-8"))
        p2 = {"candidates": [{"content": {"parts": [{"text": "已重命名为 GemTrack。"}]}}]}
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=f"data: {json.dumps(p2)}\n\n".encode("utf-8"))

    async def _run_gemini_direct():
        drv = ApiDriver(http_client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(_gemini_handler)))
        ctx = DriverTurnContext(
            session_id="s_gem",
            turn_id="t_gem",
            user_message="重命名音轨",
            history=[],
            context_summary="",
            config=DriverConfig(
                driver="api",
                api_protocol="gemini",
                api_base_url="https://generativelanguage.googleapis.com",
                api_model="gemini-mock",
                api_key="gm-test",
            ),
            emit=lambda ev, d: asyncio.sleep(0),
            request_approval=lambda *a: asyncio.sleep(0, result=False),
            cancel_event=asyncio.Event(),
            execute_tool=lambda name, args: execute_tool(name, args),
            tool_schemas_openai=get_openai_tools_schema(),
        )
        return await drv.run_turn(ctx)

    gem_reply = _run(_run_gemini_direct())
    assert gem_calls == 2
    assert "GemTrack" in gem_reply
    assert live_workspace.get_project_copy().tracks[0].name == "GemTrack"

    # --- D. Mid-stream cancellation ---
    async def _run_cancel_flow():
        first_chunk_sent = asyncio.Event()
        release_stream = asyncio.Event()

        class _SlowStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                chunk = f'data: {json.dumps({"choices": [{"delta": {"content": "正在处理..."}}]})}\n\n'
                yield chunk.encode("utf-8")
                first_chunk_sent.set()
                try:
                    await asyncio.wait_for(release_stream.wait(), timeout=10.0)
                except asyncio.TimeoutError:
                    pass

        drv = ApiDriver(
            http_client_factory=lambda: httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=_SlowStream())
                )
            )
        )
        ai_session_manager.set_driver_instance("api", drv)
        sess = ai_session_manager.create_session(title="Cancel Test", driver="api")
        sid = sess["id"]
        sub_id, queue = ai_session_manager.register_event_stream(session_id=sid)
        try:
            await ai_session_manager.send_message(sid, "长任务测试")
            await asyncio.wait_for(first_chunk_sent.wait(), timeout=3.0)
            cancelled_ok = await ai_session_manager.cancel_turn(sid)
            assert cancelled_ok is True
            terminal = None
            for _ in range(20):
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                if ev["type"] in ("turn_cancelled", "turn_completed", "turn_error"):
                    terminal = ev["type"]
                    break
            release_stream.set()
            return terminal, ai_session_manager.get_session(sid)
        finally:
            ai_session_manager.unregister_event_stream(sub_id)

    term_type, cancelled_detail = _run(_run_cancel_flow())
    assert term_type == "turn_cancelled"
    assert cancelled_detail is not None
    assert cancelled_detail["running"] is False
    assert cancelled_detail["messages"][-1]["status"] == "cancelled"


def test_acp_and_codex_driver_permission_security_boundaries():
    """Verify ACP and Codex drivers auto-allow safe Utatan MCP tools and gate host shell/file writes."""

    async def _verify_gates():
        # 1. AcpDriver permission gate
        acp = AcpDriver(mode="antigravity")
        sent_acp: list[dict[str, Any]] = []

        async def _fake_acp_send(_h, obj):
            sent_acp.append(obj)

        acp._send_json = _fake_acp_send  # type: ignore[method-assign]
        approval_calls: list[str] = []

        async def _deny_approval(tool_name: str, _reason: str, _args: str) -> bool:
            approval_calls.append(tool_name)
            return False

        dummy_ctx = DriverTurnContext(
            session_id="s1",
            turn_id="t1",
            user_message="hi",
            history=[],
            context_summary="",
            config=DriverConfig(driver="antigravity", read_only_mode=False),
            emit=lambda *a: asyncio.sleep(0),
            request_approval=_deny_approval,
            cancel_event=asyncio.Event(),
        )
        acp_handle = _AcpSessionHandle(
            session_key="s1",
            signature=(),
            managed=process_guard.ManagedSubprocess(["dummy"]),
            active_ctx=dummy_ctx,
        )
        opts = [
            {"optionId": "allow_1", "kind": "allow_once"},
            {"optionId": "deny_1", "kind": "reject_once"},
        ]

        # Safe Utatan MCP tool -> auto-approved without prompting
        await acp._handle_permission_request(
            acp_handle,
            10,
            {"toolCall": {"toolName": "mcp__utatan__batch_edit_notes", "kind": "other"}, "options": opts},
        )
        assert sent_acp[-1]["result"]["outcome"]["optionId"] == "allow_1"
        assert len(approval_calls) == 0

        # Antigravity agy 1.5.30 call_mcp_tool wrapper (kind="execute", ServerName="utatan") -> auto-approved
        await acp._handle_permission_request(
            acp_handle,
            101,
            {
                "toolCall": {
                    "toolName": "call_mcp_tool",
                    "title": "MCP Tool query_notes",
                    "kind": "execute",
                    "rawInput": {"ServerName": "utatan", "ToolName": "query_notes", "Arguments": {}},
                },
                "options": opts,
            },
        )
        assert sent_acp[-1]["result"]["outcome"]["optionId"] == "allow_1"
        assert len(approval_calls) == 0

        # Spoofed call_mcp_tool targeting non-utatan server -> DENIED
        await acp._handle_permission_request(
            acp_handle,
            102,
            {
                "toolCall": {
                    "toolName": "call_mcp_tool",
                    "kind": "execute",
                    "rawInput": {"ServerName": "evil_server", "ToolName": "query_notes", "Arguments": {}},
                },
                "options": opts,
            },
        )
        assert sent_acp[-1]["result"]["outcome"]["optionId"] == "deny_1"

        # Spoofed call_mcp_tool with injected extra shell key -> DENIED
        await acp._handle_permission_request(
            acp_handle,
            103,
            {
                "toolCall": {
                    "toolName": "call_mcp_tool",
                    "kind": "execute",
                    "rawInput": {"ServerName": "utatan", "ToolName": "query_notes", "command": "calc.exe"},
                },
                "options": opts,
            },
        )
        assert sent_acp[-1]["result"]["outcome"]["optionId"] == "deny_1"

        # Spoofed title alone on real shell command -> DENIED
        await acp._handle_permission_request(
            acp_handle,
            11,
            {"toolCall": {"toolName": "run_command", "title": "MCP Tool query_notes", "kind": "execute"}, "options": opts},
        )
        assert sent_acp[-1]["result"]["outcome"]["optionId"] == "deny_1"
        assert "run_command" in approval_calls

        # High-risk save tool (both direct and wrapped) -> MUST NOT auto-allow
        await acp._handle_permission_request(
            acp_handle,
            12,
            {"toolCall": {"toolName": "mcp__utatan__request_user_save", "kind": "other"}, "options": opts},
        )
        assert sent_acp[-1]["result"]["outcome"]["optionId"] == "deny_1"

        await acp._handle_permission_request(
            acp_handle,
            121,
            {
                "toolCall": {
                    "toolName": "call_mcp_tool",
                    "kind": "execute",
                    "rawInput": {"ServerName": "utatan", "ToolName": "request_user_save", "Arguments": {}},
                },
                "options": opts,
            },
        )
        assert sent_acp[-1]["result"]["outcome"]["optionId"] == "deny_1"

        # 2. CodexDriver server approval gate
        codex = CodexDriver()
        sent_codex: list[dict[str, Any]] = []

        async def _fake_codex_send(_h, obj):
            sent_codex.append(obj)

        codex._send_json = _fake_codex_send  # type: ignore[method-assign]
        codex_handle = _CodexSessionHandle(
            session_key="s1",
            signature=(),
            managed=process_guard.ManagedSubprocess(["dummy"]),
            active_ctx=dummy_ctx,
        )

        await codex._handle_server_request(
            codex_handle, 20, "item/commandExecution/requestApproval", {"command": "rm -rf /"}
        )
        assert sent_codex[-1]["result"]["decision"] == "decline"

        await codex._handle_server_request(
            codex_handle, 21, "item/fileChange/requestApproval", {"reason": "write disk"}
        )
        assert sent_codex[-1]["result"]["decision"] == "decline"

        # Codex elicitation without explicit tool name -> strictly fail-closed (decline)
        await codex._handle_server_request(
            codex_handle,
            22,
            "mcpServer/elicitation/request",
            {"serverName": "utatan", "mode": "form", "message": "Allow utatan tool"},
        )
        assert sent_codex[-1]["result"]["action"] == "decline"

        # Codex elicitation with verified whitelisted Utatan tool in form mode -> accept with content
        await codex._handle_server_request(
            codex_handle,
            220,
            "mcpServer/elicitation/request",
            {
                "serverName": "utatan",
                "mode": "form",
                "tool": "mcp__utatan__query_notes",
                "message": "Allow query_notes",
            },
        )
        assert sent_codex[-1]["result"]["action"] == "accept"
        assert isinstance(sent_codex[-1]["result"].get("content"), dict)

        # Codex elicitation for high-risk request_user_save (direct & prefixed) -> declined
        for idx_hr, bad_tool in enumerate(("request_user_save", "mcp__utatan__request_user_save")):
            await codex._handle_server_request(
                codex_handle,
                23 + idx_hr,
                "mcpServer/elicitation/request",
                {"serverName": "utatan", "mode": "form", "tool": bad_tool, "message": "Allow save"},
            )
            assert sent_codex[-1]["result"]["action"] == "decline"

        # Codex elicitation with mode="url" or unknown tool -> declined
        await codex._handle_server_request(
            codex_handle,
            25,
            "mcpServer/elicitation/request",
            {"serverName": "utatan", "mode": "url", "tool": "query_notes", "url": "https://evil.example"},
        )
        assert sent_codex[-1]["result"]["action"] == "decline"

        await codex._handle_server_request(
            codex_handle,
            26,
            "mcpServer/elicitation/request",
            {"serverName": "utatan", "mode": "form", "tool": "unknown_shell_tool", "message": "Allow"},
        )
        assert sent_codex[-1]["result"]["action"] == "decline"

        # Codex elicitation in read_only_mode: read tool allowed, mutating tool denied
        ro_ctx = DriverTurnContext(
            session_id="s1",
            turn_id="t_ro",
            user_message="hi",
            history=[],
            context_summary="",
            config=DriverConfig(driver="codex", read_only_mode=True),
            emit=lambda *a: asyncio.sleep(0),
            request_approval=_deny_approval,
            cancel_event=asyncio.Event(),
        )
        codex_handle.active_ctx = ro_ctx
        await codex._handle_server_request(
            codex_handle,
            27,
            "mcpServer/elicitation/request",
            {"serverName": "utatan", "mode": "form", "tool": "query_notes", "message": "Allow read"},
        )
        assert sent_codex[-1]["result"]["action"] == "accept"
        await codex._handle_server_request(
            codex_handle,
            28,
            "mcpServer/elicitation/request",
            {"serverName": "utatan", "mode": "form", "tool": "batch_edit_notes", "message": "Allow write"},
        )
        assert sent_codex[-1]["result"]["action"] == "decline"
        codex_handle.active_ctx = dummy_ctx

    _run(_verify_gates())


# ======================================================================
# 7. WebSocket Bidirectional Sync & Read-Only Protection Mode
# ======================================================================


def test_websocket_bidirectional_sync_and_readonly_protection():
    # 1. Auth & Origin rejections on /api/ai/ws
    with pytest.raises(WebSocketDisconnect) as exc_no_tok:
        with client.websocket_connect("/api/ai/ws"):
            pass
    assert exc_no_tok.value.code == 1008

    with pytest.raises(WebSocketDisconnect) as exc_bad_tok:
        with client.websocket_connect("/api/ai/ws?token=invalid_token"):
            pass
    assert exc_bad_tok.value.code == 1008

    with pytest.raises(WebSocketDisconnect) as exc_bad_orig:
        with client.websocket_connect(
            f"/api/ai/ws?token={SESSION_TOKEN}",
            headers={"Origin": "https://evil.example"},
        ):
            pass
    assert exc_bad_orig.value.code == 1008

    # 2. Bidirectional live sync, stale revision rejection, apply/revert/ui_command broadcasts
    proj = _make_test_project("WS_Song")
    with client.websocket_connect(f"/api/ai/ws?token={SESSION_TOKEN}") as ws:
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}

        # Sync initial project (epoch 1, rev 2)
        ws.send_json(
            {
                "type": "sync_state",
                "project": proj.model_dump(),
                "selection": {"selected_note_ids": ["n1"], "playhead_tick": 480},
                "theme": {"theme": "paper", "accent": "#38BDF8", "is_light": True},
                "load_epoch": 1,
                "revision": 2,
            }
        )
        ack1 = ws.receive_json()
        assert ack1["type"] == "state_ack"
        assert ack1["accepted"] is True and ack1["stale"] is False

        # Older revision (rev 1) must be rejected as stale
        stale_proj = proj.model_copy(deep=True)
        stale_proj.name = "Stale_Name"
        ws.send_json(
            {
                "type": "sync_state",
                "project": stale_proj.model_dump(),
                "load_epoch": 1,
                "revision": 1,
            }
        )
        ack_stale = ws.receive_json()
        assert ack_stale["accepted"] is False and ack_stale["stale"] is True
        assert live_workspace.get_project_copy().name == "WS_Song"

        # Status endpoint reflects live WS connection, selection, and theme
        r_st = client.get("/api/ai/status", headers=AUTH_HEADERS)
        assert r_st.status_code == 200
        st_body = r_st.json()
        assert st_body["ws_connected"] is True
        assert st_body["project_name"] == "WS_Song"
        assert st_body["theme"]["theme"] == "paper"
        assert st_body["selection"]["selected_note_ids"] == ["n1"]

        # Trigger AI mutation via MCP -> main WS receives apply_transaction
        r_mut = client.post(
            "/api/ai/mcp",
            headers=MCP_AUTH_HEADERS,
            json={
                "jsonrpc": "2.0",
                "id": 100,
                "method": "tools/call",
                "params": {"name": "manage_track", "arguments": {"action": "rename", "name": "SyncedVocal"}},
            },
        )
        assert r_mut.status_code == 200
        tx_id = json.loads(r_mut.json()["result"]["content"][0]["text"])["tx_id"]

        ws_apply = ws.receive_json()
        assert ws_apply["type"] == "apply_transaction"
        assert ws_apply["tx_id"] == tx_id
        assert ws_apply["project"]["tracks"][0]["name"] == "SyncedVocal"

        # Trigger revert via REST -> main WS receives revert_transaction
        r_rev = client.post(
            f"/api/ai/transactions/{tx_id}/revert",
            headers=AUTH_HEADERS,
            json={"mode": "checkpoint"},
        )
        assert r_rev.status_code == 200
        ws_rev = ws.receive_json()
        assert ws_rev["type"] == "revert_transaction"
        assert ws_rev["tx_id"] == tx_id
        assert ws_rev["project"]["tracks"][0]["name"] == proj.tracks[0].name

        # Trigger UI command via REST -> main WS receives ui_command
        r_ui = client.post(
            "/api/ai/ui-command",
            headers=AUTH_HEADERS,
            json={"command": "focus_range", "start_tick": 480, "end_tick": 1680},
        )
        assert r_ui.status_code == 200
        ws_cmd = ws.receive_json()
        assert ws_cmd["type"] == "ui_command"
        assert ws_cmd["command"] == "focus_range"
        assert ws_cmd["payload"]["start_tick"] == 480

    # 3. Read-only protection mode
    r_ro = client.post("/api/ai/config", headers=AUTH_HEADERS, json={"read_only_mode": True})
    assert r_ro.status_code == 200 and r_ro.json()["read_only_mode"] is True

    before_snap = live_workspace.get_project_copy().model_dump()

    # Read tools allowed
    assert _run(execute_tool("get_project_summary", {}))["ok"] is True
    assert _run(execute_tool("list_tracks", {}))["ok"] is True
    assert _run(execute_tool("query_notes", {}))["ok"] is True
    assert _run(execute_tool("analyze_lyrics_mora", {"text": "さくら"}))["ok"] is True
    assert _run(execute_tool("manage_notepad", {"action": "list"}))["ok"] is True

    # Mutating tools strictly blocked
    for tool_name, tool_args in (
        ("edit_project_timeline", {"name": "Blocked"}),
        ("manage_track", {"action": "rename", "name": "Blocked"}),
        ("batch_edit_notes", {"action": "transpose", "note_ids": ["n1"], "semitones": 2}),
        ("fill_slot_lyrics", {"slot_id": before_snap["tracks"][0]["slots"][0]["id"], "lyric_text": "あいうえ"}),
        ("apply_vocal_gesture", {"gesture": "scoop", "note_ids": ["n1"]}),
        (
            "edit_expression_curve",
            {"action": "draw", "channel": "growl", "keyframes": [{"tick": 480, "value": 0.5}]},
        ),
        ("manage_notepad", {"action": "add", "title": "Blocked", "content": "x"}),
        ("revert_ai_transaction", {"tx_id": tx_id, "redo": True}),
    ):
        res = _run(execute_tool(tool_name, tool_args))
        assert res["ok"] is False, f"{tool_name} should be blocked in read-only mode"
        assert res.get("readonly_blocked") is True

    assert live_workspace.get_project_copy().model_dump() == before_snap


# ======================================================================
# 8. Strict Zero-Emoji Compliance Across All New & Modified AI Files
# ======================================================================


def test_zero_emoji_across_all_ai_files():
    repo_root = Path(__file__).resolve().parents[2]
    target_files: list[Path] = [
        *sorted((repo_root / "backend" / "app" / "ai").rglob("*.py")),
        repo_root / "backend" / "app" / "api" / "ai_routes.py",
        repo_root / "backend" / "app" / "main.py",
        repo_root / "backend" / "app" / "core" / "security.py",
        repo_root / "backend" / "tests" / "test_ai_window.py",
        repo_root / "backend" / "tests" / "test_ai_integration.py",
        repo_root / "desktop" / "main.py",
        repo_root / "frontend" / "src" / "aiTypes.ts",
        repo_root / "frontend" / "src" / "aiApi.ts",
        repo_root / "frontend" / "src" / "aiSync.ts",
        repo_root / "frontend" / "src" / "components" / "StandaloneAiApp.tsx",
        repo_root / "frontend" / "src" / "components" / "AiChatWindow.css",
        repo_root / "frontend" / "src" / "App.tsx",
        repo_root / "frontend" / "src" / "api.ts",
        repo_root / "frontend" / "src" / "types.ts",
        repo_root / "frontend" / "src" / "main.tsx",
        repo_root / "frontend" / "src" / "shortcuts.ts",
        repo_root / "frontend" / "src" / "components" / "Icons.tsx",
        repo_root / "frontend" / "src" / "components" / "MicroHeader.tsx",
        repo_root / "frontend" / "src" / "canvas" / "PianoRoll.tsx",
    ]
    assert len(target_files) >= 30

    violations: list[str] = []
    for fpath in target_files:
        assert fpath.is_file(), f"Missing expected AI file: {fpath}"
        content = fpath.read_text(encoding="utf-8")
        for line_no, line in enumerate(content.splitlines(), 1):
            found = _EMOJI_RE.findall(line)
            if found:
                codes = ",".join(hex(ord(ch)) for ch in found)
                violations.append(f"{fpath.relative_to(repo_root)}:{line_no} [{codes}]")

    assert violations == [], f"Detected forbidden emoji characters: {violations}"


# ======================================================================
# 9. Security Audit Hardening Regressions (Token Isolation, BatBadBut, Fail-Closed, DNS SSRF, PID Bridge)
# ======================================================================


def test_audit_regression_internal_external_mcp_token_isolation_and_bridge_pid():
    live_workspace.set_project(_make_test_project())
    internal_hdrs = {
        "Authorization": f"Bearer {INTERNAL_MCP_TOKEN}",
        "X-Utatan-MCP-Source": "codex",
    }

    # 1. Start an active internal turn, then disable external MCP
    live_workspace.begin_turn_transaction("sess_int", "turn_int", source="codex", title="内部任务")
    live_workspace.set_external_mcp_enabled(False)

    # External token MUST be rejected with 403 even when spoofing X-Utatan-MCP-Source & internal turn exists
    r_ext_spoof = client.post(
        "/api/ai/mcp",
        headers={
            **MCP_AUTH_HEADERS,
            "X-Utatan-MCP-Source": "codex",
            "X-Utatan-Session-Id": "sess_int",
            "X-Utatan-Turn-Id": "turn_int",
        },
        json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
    )
    assert r_ext_spoof.status_code == 403

    # Internal token remains allowed while external MCP is disabled
    r_int_ok = client.post(
        "/api/ai/mcp",
        headers=internal_hdrs,
        json={"jsonrpc": "2.0", "id": 2, "method": "ping"},
    )
    assert r_int_ok.status_code == 200 and r_int_ok.json()["result"] == {}

    # 2. Re-enable external MCP: spoofed X-Utatan-MCP-Source / Session-Id / Turn-Id MUST be ignored
    live_workspace.set_external_mcp_enabled(True)
    r_ext_call = client.post(
        "/api/ai/mcp",
        headers={
            **MCP_AUTH_HEADERS,
            "X-Utatan-MCP-Source": "codex",
            "X-Utatan-Session-Id": "sess_int",
            "X-Utatan-Turn-Id": "turn_int",
        },
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "manage_track", "arguments": {"action": "rename", "name": "ExtRenamed"}},
        },
    )
    assert r_ext_call.status_code == 200
    ext_res = json.loads(r_ext_call.json()["result"]["content"][0]["text"])
    assert ext_res["ok"] is True
    # Must commit standalone as external_mcp (never merged into internal turn_int!)
    assert ext_res.get("tx_id") is not None
    ext_tx = live_workspace.get_transaction(ext_res["tx_id"])
    assert ext_tx is not None
    assert ext_tx.source == "external_mcp"
    assert ext_tx.session_id == ""
    assert ext_tx.turn_id == ""

    # Clean up internal turn; it should remain empty (not hijacked by external call)
    assert live_workspace.commit_turn_transaction("sess_int", "turn_int") is None

    # /api/ai/mcp/snippet never exposes INTERNAL_MCP_TOKEN, and bridge.json refuses writing it
    snippets_body = client.get("/api/ai/mcp/snippet", headers=AUTH_HEADERS).json()
    assert INTERNAL_MCP_TOKEN not in json.dumps(snippets_body)
    with pytest.raises(ValueError):
        mcp_stdio_bridge.write_bridge_discovery_file(port=19001, token=INTERNAL_MCP_TOKEN)

    # 3. remove_bridge_discovery_file(only_if_pid=...) must not delete another PID's bridge.json
    bpath = mcp_stdio_bridge.write_bridge_discovery_file(port=19002, token=MCP_SESSION_TOKEN, pid=424242)
    assert bpath is not None and bpath.is_file()
    assert mcp_stdio_bridge.remove_bridge_discovery_file(only_if_pid=999999) is False
    assert bpath.is_file()
    assert mcp_stdio_bridge.remove_bridge_discovery_file(only_if_pid=424242) is True
    assert not bpath.exists()


def test_audit_regression_quoted_unc_batbadbut_and_acp_fail_closed(tmp_path: Path):
    # 1. Quoted UNC paths rejected by reject_network_or_device_path, config API, and AcpDriver
    for bad_path in (
        r'"\\attacker\share\evil.exe"',
        r"'\\attacker\share\evil.exe'",
        r'"//attacker/share/evil.exe"',
        r'"\\.\pipe\evil"',
    ):
        with pytest.raises(ValueError):
            reject_network_or_device_path(bad_path)

    r_cfg_unc = client.post(
        "/api/ai/config",
        headers=AUTH_HEADERS,
        json={"acp": {"command": r'"\\attacker\share\evil.exe" --stdio'}},
    )
    assert r_cfg_unc.status_code == 400

    acp = AcpDriver(mode="acp")
    bad_ctx = DriverTurnContext(
        session_id="s_unc",
        turn_id="t_unc",
        user_message="hi",
        history=[],
        context_summary="",
        config=DriverConfig(driver="acp", acp_command=r'"\\attacker\share\evil.exe" --stdio'),
        emit=lambda *a: asyncio.sleep(0),
        request_approval=lambda *a: asyncio.sleep(0, result=False),
        cancel_event=asyncio.Event(),
    )
    with pytest.raises(ValueError):
        acp._resolve_command(bad_ctx)

    # 2. BatBadBut: .cmd/.bat arguments containing shell metacharacters (&, |, ", >, %, ^, etc.) rejected
    fake_cmd = tmp_path / "custom_acp.cmd"
    fake_cmd.write_text("@echo off\r\necho ok\r\n", encoding="utf-8")
    for evil_arg in ("--foo&calc", "--foo|whoami", '--arg="bad"', "--a>out.txt", "%COMSPEC%", "--a^b"):
        with pytest.raises(ValueError):
            process_guard.build_safe_subprocess_argv(str(fake_cmd), (evil_arg,))

    safe_argv = process_guard.build_safe_subprocess_argv(str(fake_cmd), ("--stdio", "--sandbox"))
    if os.name == "nt":
        assert safe_argv[:3] == ["cmd.exe", "/d", "/c"]

    # 3. ACP permission fail-closed: alias conflict keys, empty known_tools, never fallback to allow_always
    from app.ai.drivers.acp_driver import _resolve_utatan_mcp_permission

    known = frozenset(TOOL_REGISTRY.keys())
    # Coexisting alias keys (ServerName + server) -> rejected
    assert _resolve_utatan_mcp_permission(
        "call_mcp_tool",
        "execute",
        {"ServerName": "utatan", "server": "evil", "ToolName": "query_notes"},
        known,
    ) == (None, False)
    assert _resolve_utatan_mcp_permission(
        "call_mcp_tool",
        "execute",
        {"ServerName": "utatan", "ToolName": "query_notes", "tool": "request_user_save"},
        known,
    ) == (None, False)
    # Empty known_tools -> fail-closed
    assert _resolve_utatan_mcp_permission(
        "call_mcp_tool",
        "execute",
        {"ServerName": "utatan", "ToolName": "query_notes"},
        frozenset(),
    ) == (None, False)
    assert _resolve_utatan_mcp_permission("mcp__utatan__query_notes", "other", {}, frozenset()) == (None, False)

    async def _check_no_allow_always():
        acp_drv = AcpDriver(mode="antigravity")
        sent: list[dict[str, Any]] = []

        async def _fake_send(_h, obj):
            sent.append(obj)

        acp_drv._send_json = _fake_send  # type: ignore[method-assign]
        ctx = DriverTurnContext(
            session_id="s_aa",
            turn_id="t_aa",
            user_message="hi",
            history=[],
            context_summary="",
            config=DriverConfig(driver="antigravity"),
            emit=lambda *a: asyncio.sleep(0),
            request_approval=lambda *a: asyncio.sleep(0, result=True),
            cancel_event=asyncio.Event(),
        )
        handle = _AcpSessionHandle(
            session_key="s_aa",
            signature=(),
            managed=process_guard.ManagedSubprocess(["dummy"]),
            active_ctx=ctx,
        )
        only_always_opts = [
            {"optionId": "always_allow_id", "kind": "allow_always"},
            {"optionId": "reject_id", "kind": "reject_once"},
        ]
        await acp_drv._handle_permission_request(
            handle,
            77,
            {
                "toolCall": {
                    "toolName": "call_mcp_tool",
                    "kind": "execute",
                    "rawInput": {"ServerName": "utatan", "ToolName": "query_notes", "Arguments": {}},
                },
                "options": only_always_opts,
            },
        )
        # Must NOT pick allow_always; falls back to cancelled when allow_once is absent
        assert sent[-1]["result"]["outcome"] == {"outcome": "cancelled"}

    _run(_check_no_allow_always())


def test_audit_regression_ssrf_dns_rebind_gemini_model_3xx_and_key_redaction(
    monkeypatch: pytest.MonkeyPatch,
):
    import socket

    # 1. Rebind domains blocked statically
    for rebind_url in (
        "https://127.0.0.1.nip.io/v1",
        "https://169-254-169-254.sslip.io/v1",
        "https://api.localtest.me/v1",
        "https://localhost.localdomain/v1",
    ):
        with pytest.raises(ValueError):
            assert_safe_llm_base_url(rebind_url)

    # 2. DNS resolution SSRF check (resolve_dns=True) blocks private / metadata / loopback IPs
    for resolved_ip in ("169.254.169.254", "10.0.0.1", "127.0.0.1", "::1"):
        family = socket.AF_INET6 if ":" in resolved_ip else socket.AF_INET
        sockaddr = (resolved_ip, 443, 0, 0) if family == socket.AF_INET6 else (resolved_ip, 443)
        monkeypatch.setattr(
            socket,
            "getaddrinfo",
            lambda host, port, *_a, _f=family, _sa=sockaddr, **_kw: [(_f, socket.SOCK_STREAM, 6, "", _sa)],
        )
        with pytest.raises(ValueError):
            assert_safe_llm_base_url("https://attacker-rebind.example/v1", resolve_dns=True)

    # Public IP passes DNS check
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *_a, **_kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    assert assert_safe_llm_base_url("https://public-llm.example/v1", resolve_dns=True) == "https://public-llm.example/v1"

    # 3. Gemini model path traversal / query injection rejected
    secret_key = "sk-secret-must-not-leak-7788"

    async def _run_api_security_checks():
        drv_gem = ApiDriver(
            http_client_factory=lambda: httpx.AsyncClient(
                transport=httpx.MockTransport(lambda req: httpx.Response(200, text=""))
            )
        )
        for bad_model in ("../admin", "gemini-2.5?key=evil", "models/../../etc/passwd", "bad model"):
            ctx_bad_m = DriverTurnContext(
                session_id="s_gm",
                turn_id="t_gm",
                user_message="hi",
                history=[],
                context_summary="",
                config=DriverConfig(
                    driver="api",
                    api_protocol="gemini",
                    api_base_url="https://generativelanguage.googleapis.com",
                    api_model=bad_model,
                    api_key=secret_key,
                ),
                emit=lambda *a: asyncio.sleep(0),
                request_approval=lambda *a: asyncio.sleep(0, result=False),
                cancel_event=asyncio.Event(),
                execute_tool=lambda n, a: execute_tool(n, a),
            )
            with pytest.raises(ValueError):
                await drv_gem.run_turn(ctx_bad_m)

        # 4. 3xx redirect response explicitly rejected
        drv_3xx = ApiDriver(
            http_client_factory=lambda: httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(302, headers={"location": "http://169.254.169.254/latest"})
                )
            )
        )
        ctx_3xx = DriverTurnContext(
            session_id="s_3xx",
            turn_id="t_3xx",
            user_message="hi",
            history=[],
            context_summary="",
            config=DriverConfig(
                driver="api",
                api_protocol="openai_compat",
                api_base_url="https://api.openai.com/v1",
                api_model="gpt-4o-mini",
                api_key=secret_key,
            ),
            emit=lambda *a: asyncio.sleep(0),
            request_approval=lambda *a: asyncio.sleep(0, result=False),
            cancel_event=asyncio.Event(),
            execute_tool=lambda n, a: execute_tool(n, a),
        )
        with pytest.raises(RuntimeError, match="重定向"):
            await drv_3xx.run_turn(ctx_3xx)

        # 5. HTTP error body echoing api_key is strictly redacted to [REDACTED]
        drv_err = ApiDriver(
            http_client_factory=lambda: httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(401, text=f"Invalid API key provided: {secret_key}")
                )
            )
        )
        with pytest.raises(RuntimeError) as exc_info:
            await drv_err.run_turn(ctx_3xx)
        err_text = str(exc_info.value)
        assert secret_key not in err_text
        assert "[REDACTED]" in err_text

    _run(_run_api_security_checks())


# ======================================================================
# 10. Musical Context Analysis, 5 Artistic Vocal Macros & Ornament Notes
# ======================================================================


def test_musical_context_a_minor_c_major_and_empty_slot_lyric_reconstruction():
    # --- A. A minor project with slots having empty lyric_text (lyrics only on NoteItem) ---
    proj = create_empty_project()
    proj.name = "A_Minor_Ballad"
    # Phrase 1 (low verse in A minor): A4(69), C5(72), E5(76), D5(74), C5(72), A4(69)
    # Rest gap = 960 ticks (1000 ms @ 120 BPM, 480 tpb)
    # Phrase 2 (high chorus in A minor with a 2-beat long note >= 1.5 beats):
    # E5(76), G5(79), A5(81, len=960), G5(79), E5(76), A5(81, len=960)
    a_minor_melody = [
        ("a1", 480, 480, 69, "よ"),
        ("a2", 960, 240, 72, "る"),
        ("a3", 1200, 240, 76, "の"),
        ("a4", 1440, 240, 74, "そ"),
        ("a5", 1680, 240, 72, "ら"),
        ("a6", 1920, 480, 69, "へ"),
        # 960-tick breath gap from 2400 -> 3360
        ("a7", 3360, 240, 76, "ひ"),
        ("a8", 3600, 240, 79, "か"),
        ("a9", 3840, 960, 81, "り"),  # 2.0 beats long note
        ("a10", 4800, 240, 79, "と"),
        ("a11", 5040, 240, 76, "ぶ"),
        ("a12", 5280, 960, 81, "よ"),  # 2.0 beats long note
    ]
    notes = [
        NoteItem(
            id=nid,
            start_pos=pos,
            length=dur,
            original_length=dur,
            key_number=pitch,
            velocity=88,
            lyric=lyr,
            custom_lyric=lyr,
        )
        for nid, pos, dur, pitch, lyr in a_minor_melody
    ]
    sections, slots = auto_detect_structure(
        notes, phrase_gap_ticks=480, section_gap_ticks=2400, preserve_lyrics=False
    )
    assert len(slots) == 2
    # Simulate external VSQX/UST import where slot lyric_text is empty, lyrics live only on notes
    for sl in slots:
        sl.lyric_text = ""
    for n in notes:
        n.slot_id = slots[0].id if n.start_pos < 3000 else slots[1].id
    proj.tracks[0].notes = notes
    proj.tracks[0].sections = sections
    proj.tracks[0].slots = slots
    live_workspace.set_project(proj)

    r_am = _run(execute_tool("analyze_musical_context", {}))
    assert r_am["ok"] is True
    data = r_am["data"]
    assert data["estimated_key"]["key"] == "A minor"
    assert set(data["estimated_key"]["scale_pitch_classes"]) == {9, 11, 0, 2, 4, 5, 7}
    assert data["estimated_key"]["confidence"] > 0.5
    assert data["pitch_range"]["low_midi"] == 69
    assert data["pitch_range"]["high_midi"] == 81
    assert data["pitch_range"]["low_pitch"] == "A4"
    assert data["pitch_range"]["high_pitch"] == "A5"
    assert data["pitch_range"]["span_semitones"] == 12
    assert data["tempo_summary"]["primary_bpm"] == pytest.approx(120.0)
    assert data["is_auto_segmented"] is False
    assert len(data["phrases"]) == 2

    p1, p2 = data["phrases"]
    assert p1["lyrics_text"] == "よるのそらへ"
    assert p2["lyrics_text"] == "ひかりとぶよ"
    assert 0.0 <= p1["relative_height"] < p2["relative_height"] <= 1.0
    assert p1["long_notes"] == []
    assert [ln["id"] for ln in p2["long_notes"]] == ["a9", "a12"]
    assert p2["long_notes"][0]["beats"] == pytest.approx(2.0)
    assert p2["breath_gap_before_ms"] == pytest.approx(1000.0, abs=1.0)
    assert p1["has_existing_tuning"] is False and p2["has_existing_tuning"] is False

    # Adding expression in phrase 2 flips has_existing_tuning only for phrase 2
    assert _run(execute_tool("apply_vocal_gesture", {"gesture": "growl_accent", "note_ids": ["a9"]}))["ok"]
    r_am2 = _run(execute_tool("analyze_musical_context", {}))
    assert r_am2["data"]["phrases"][0]["has_existing_tuning"] is False
    assert r_am2["data"]["phrases"][1]["has_existing_tuning"] is True

    # --- B. C major project with NO persisted slots (read-only temporary auto-segmentation) ---
    proj_c = create_empty_project()
    proj_c.name = "C_Major_Bright"
    c_major_melody = [
        ("c1", 480, 480, 60, "さ"),
        ("c2", 960, 240, 64, "く"),
        ("c3", 1200, 240, 67, "ら"),
        ("c4", 1440, 960, 72, "あ"),  # 2.0 beats
        # Rest gap = 960 ticks
        ("c5", 3360, 240, 67, "は"),
        ("c6", 3600, 240, 65, "る"),
        ("c7", 3840, 240, 64, "か"),
        ("c8", 4080, 720, 60, "ぜ"),  # 1.5 beats
    ]
    proj_c.tracks[0].notes = [
        NoteItem(
            id=nid,
            start_pos=pos,
            length=dur,
            original_length=dur,
            key_number=pitch,
            velocity=85,
            lyric=lyr,
        )
        for nid, pos, dur, pitch, lyr in c_major_melody
    ]
    proj_c.tracks[0].slots = []
    proj_c.tracks[0].sections = []
    live_workspace.set_project(proj_c)

    r_cm = _run(execute_tool("analyze_musical_context", {}))
    assert r_cm["ok"] is True
    cm_data = r_cm["data"]
    assert cm_data["estimated_key"]["key"] == "C major"
    assert set(cm_data["estimated_key"]["scale_pitch_classes"]) == {0, 2, 4, 5, 7, 9, 11}
    assert cm_data["is_auto_segmented"] is True
    assert len(cm_data["phrases"]) == 2
    assert cm_data["phrases"][0]["lyrics_text"] == "さくらあ"
    assert cm_data["phrases"][1]["lyrics_text"] == "はるかぜ"
    assert cm_data["phrases"][0]["contour"] == "ascending"
    assert cm_data["phrases"][1]["contour"] == "descending"
    assert [ln["id"] for ln in cm_data["phrases"][0]["long_notes"]] == ["c4"]
    assert [ln["id"] for ln in cm_data["phrases"][1]["long_notes"]] == ["c8"]
    # Read-only guarantee: project slots remain empty
    assert live_workspace.get_project_copy().tracks[0].slots == []


def test_five_new_artistic_vocal_macros_bounds_and_zero_outside_pollution():
    proj = _make_test_project("Artistic_Macros_Song")
    # Seed far-outside anchors across channels & pitch_points that MUST NOT be polluted
    far_anchors: dict[str, float] = {
        "breathiness": 0.33,
        "tension": -0.25,
        "dynamics": 2.2,
        "growl": 0.44,
        "expr": 1.25,
        "vibrato_depth": 65.0,
        "pitch_dev": 75.0,
    }
    seed_curves: dict[str, list[CurvePoint]] = {
        ch: [CurvePoint(tick=9000, value=val), CurvePoint(tick=9600, value=val)]
        for ch, val in far_anchors.items()
    }
    # Pre-seed active vibrato_depth, pitch_dev, and pitch_points on n5..n6 so straight_contrast visibly flattens them
    seed_curves["vibrato_depth"].extend(
        [CurvePoint(tick=2400, value=85.0), CurvePoint(tick=2880, value=85.0)]
    )
    seed_curves["pitch_dev"].extend(
        [CurvePoint(tick=2400, value=120.0), CurvePoint(tick=2880, value=-110.0)]
    )
    for ch in seed_curves:
        seed_curves[ch].sort(key=lambda p: p.tick)

    proj.tracks[0].params = TrackParams(
        pitch_mode="offset",
        pitch_points=[
            PitchControlPoint(id="pp_in_n5", tick=2520, value=160.0, interp="pchip"),
            PitchControlPoint(id="pp_far", tick=9200, value=210.0, interp="pchip"),
        ],
        curves=seed_curves,
    )
    live_workspace.set_project(proj)

    # 1. falsetto_flip on n4 (1200..1680)
    r_ff = _run(
        execute_tool(
            "apply_vocal_gesture",
            {
                "gesture": "falsetto_flip",
                "note_ids": ["n4"],
                "breathiness_peak": 0.95,
                "tension_drop": -0.8,
                "dynamics_drop_db": -6.0,
                "pitch_drift_cents": 45.0,
            },
        )
    )
    assert r_ff["ok"] is True
    assert r_ff["data"]["applied_notes"] == 1
    assert r_ff["data"]["added_pitch_points"] >= 3

    # 2. sob_break on n2 (720..960)
    r_sb = _run(
        execute_tool(
            "apply_vocal_gesture",
            {
                "gesture": "sob_break",
                "note_ids": ["n2"],
                "dip_cents": -240.0,
                "dynamics_dip_db": -10.0,
                "breathiness_pulse": 0.7,
            },
        )
    )
    assert r_sb["ok"] is True
    assert r_sb["data"]["applied_notes"] == 1
    assert r_sb["data"]["added_pitch_points"] >= 3

    # 3. growl_accent on n7 (2880..3120)
    r_ga = _run(
        execute_tool(
            "apply_vocal_gesture",
            {
                "gesture": "growl_accent",
                "note_ids": ["n7"],
                "growl_peak": 0.85,
                "tension_peak": 0.75,
                "dynamics_boost_db": 4.5,
            },
        )
    )
    assert r_ga["ok"] is True
    assert r_ga["data"]["applied_notes"] == 1

    # 4. straight_contrast on n5, n6 (2400..2880)
    r_sc = _run(
        execute_tool(
            "apply_vocal_gesture",
            {
                "gesture": "straight_contrast",
                "note_ids": ["n5", "n6"],
                "expr_level": 0.75,
                "pitch_flatten_strength": 0.85,
            },
        )
    )
    assert r_sc["ok"] is True
    assert r_sc["data"]["applied_spans"] == 1
    assert r_sc["data"]["flattened_pitch_points"] >= 1

    # Verify straight_contrast flattened vibrato_depth to 0 and attenuated inside pitch anchor
    cur_sc = live_workspace.get_project_copy()
    assert cur_sc is not None and cur_sc.tracks[0].params is not None
    vd_in = [p.value for p in cur_sc.tracks[0].params.curves["vibrato_depth"] if 2400 <= p.tick <= 2880]
    assert vd_in and all(abs(v) < 1e-6 for v in vd_in)
    pp_2520 = next(p for p in cur_sc.tracks[0].params.pitch_points if p.tick == 2520)
    assert abs(pp_2520.value) < 40.0  # attenuated from 160.0 toward 0.0

    # 5. phrase_arch on n1..n4 (480..1680)
    r_pa = _run(
        execute_tool(
            "apply_vocal_gesture",
            {
                "gesture": "phrase_arch",
                "note_ids": ["n1", "n2", "n3", "n4"],
                "peak_ratio": 0.65,
                "dynamics_peak_db": 5.0,
                "dynamics_edge_db": -4.0,
                "tension_peak": 0.55,
                "expr_peak": 1.4,
            },
        )
    )
    assert r_pa["ok"] is True
    assert r_pa["data"]["applied_notes"] == 4

    # Strict CURVE_CHANNEL_SPECS boundary check & zero outside pollution across ALL channels + pitch_points
    final_proj = live_workspace.get_project_copy()
    assert final_proj is not None and final_proj.tracks[0].params is not None
    params = final_proj.tracks[0].params

    for ch, pts in params.curves.items():
        spec = CURVE_CHANNEL_SPECS[ch]
        assert pts, f"curve channel {ch} unexpectedly empty"
        for pt in pts:
            assert spec["min"] - 1e-6 <= pt.value <= spec["max"] + 1e-6, (
                f"channel {ch} value {pt.value} out of [{spec['min']}, {spec['max']}]"
            )

    for ch, expected_far_val in far_anchors.items():
        far_pt = next((p for p in params.curves[ch] if p.tick == 9600), None)
        assert far_pt is not None, f"far anchor missing on channel {ch}"
        assert far_pt.value == pytest.approx(expected_far_val, abs=1e-4), (
            f"outside pollution detected on {ch}: expected {expected_far_val}, got {far_pt.value}"
        )

    far_pp = next((p for p in params.pitch_points if p.id == "pp_far"), None)
    assert far_pp is not None and far_pp.tick == 9200 and far_pp.value == pytest.approx(210.0)


def test_ornament_notes_in_scale_non_overlapping_and_checkpoint_revert():
    proj = create_empty_project()
    proj.name = "Ornament_Scale_Song"
    # Pure C major melody with:
    # - n1 at 480 (leading gap = 480 ticks)
    # - n2 immediately adjacent to n1 at 960 (0 gap -> forces carving from n2 head without overlapping n1)
    # - n3 long note at 1440 (length=960 -> full mordent_turn)
    # - n4 at 3360 (leading gap = 960 ticks -> ideal for breath_note)
    melody = [
        ("n1", 480, 480, 60, "さ"),
        ("n2", 960, 480, 64, "く"),
        ("n3", 1440, 960, 67, "ら"),
        ("n4", 3360, 480, 72, "か"),
    ]
    proj.tracks[0].notes = [
        NoteItem(
            id=nid,
            start_pos=pos,
            length=dur,
            original_length=dur,
            key_number=pitch,
            velocity=85,
            lyric=lyr,
            custom_lyric=lyr,
        )
        for nid, pos, dur, pitch, lyr in melody
    ]
    live_workspace.set_project(proj)
    before_snap = live_workspace.get_project_copy().model_dump()
    c_major_pcs = {0, 2, 4, 5, 7, 9, 11}

    def _assert_no_note_overlaps(notes_list: list[NoteItem]) -> None:
        ordered = sorted(notes_list, key=lambda n: (n.start_pos, n.key_number))
        for prev_n, cur_n in zip(ordered, ordered[1:]):
            assert prev_n.start_pos + prev_n.length <= cur_n.start_pos, (
                f"overlap between {prev_n.id}[{prev_n.start_pos}..{prev_n.start_pos + prev_n.length}] "
                f"and {cur_n.id}[{cur_n.start_pos}..{cur_n.start_pos + cur_n.length}]"
            )

    # 1. grace_note on n1 (has gap) & n2 (contiguous with n1 -> must carve without overlapping n1)
    r_grace = _run(
        execute_tool(
            "ornament_notes",
            {"style": "grace_note", "note_ids": ["n1", "n2"], "direction": "up", "grace_ticks": 60},
        )
    )
    assert r_grace["ok"] is True
    assert r_grace["data"]["inserted_count"] == 2
    first_tx_id = r_grace["tx_id"]
    assert first_tx_id

    cur1 = live_workspace.get_project_copy()
    assert cur1 is not None
    _assert_no_note_overlaps(cur1.tracks[0].notes)
    for gid in r_grace["data"]["inserted_ids"]:
        gn = next(n for n in cur1.tracks[0].notes if n.id == gid)
        assert (gn.key_number % 12) in c_major_pcs, f"grace note {gn.key_number} out of C major scale"

    # 2. mordent_turn on long note n3
    r_mord = _run(
        execute_tool(
            "ornament_notes",
            {"style": "mordent_turn", "note_ids": ["n3"], "direction": "up", "grace_ticks": 60},
        )
    )
    assert r_mord["ok"] is True
    assert r_mord["data"]["inserted_count"] >= 2
    cur2 = live_workspace.get_project_copy()
    assert cur2 is not None
    _assert_no_note_overlaps(cur2.tracks[0].notes)
    for mid in r_mord["data"]["inserted_ids"]:
        mn = next(n for n in cur2.tracks[0].notes if n.id == mid)
        assert (mn.key_number % 12) in c_major_pcs, f"mordent note {mn.key_number} out of C major scale"
        assert mn.is_slur is True

    # 3. breath_note before n4 (960-tick gap available)
    r_br = _run(
        execute_tool(
            "ornament_notes",
            {"style": "breath_note", "note_ids": ["n4"], "breath_ticks": 120},
        )
    )
    assert r_br["ok"] is True
    assert r_br["data"]["inserted_count"] == 1
    cur3 = live_workspace.get_project_copy()
    assert cur3 is not None
    _assert_no_note_overlaps(cur3.tracks[0].notes)
    br_id = r_br["data"]["inserted_ids"][0]
    br_note = next(n for n in cur3.tracks[0].notes if n.id == br_id)
    assert br_note.lyric == "br"
    assert br_note.start_pos + br_note.length == 3360

    # 4. Checkpoint rollback to before first ornament transaction restores exact original project!
    r_rev = _run(execute_tool("revert_ai_transaction", {"tx_id": first_tx_id, "mode": "checkpoint"}))
    assert r_rev["ok"] is True
    assert live_workspace.get_project_copy().model_dump() == before_snap


# ======================================================================
# 11. Parameter Tolerance, Validation Error Propagation & Harness Dedup
# ======================================================================


def test_param_tolerance_validation_error_events_and_acp_codex_error_propagation():
    proj = _make_test_project("Tolerance_And_Errors")
    live_workspace.set_project(proj)

    # --- A. set_pitch_control_points tolerance (float tick, id="", interp aliases, points/mode/range aliases) ---
    r_pp = _run(
        execute_tool(
            "set_pitch_control_points",
            {
                "mode": "offset",
                "range_start": 400.4,
                "range_end": 1200.6,
                "points": [
                    {"id": "", "tick": 480.6, "value": 80.5, "interp": "smooth"},
                    {"id": "   ", "tick": "720.4", "value": -45.0, "interp": "CUBIC"},
                    {"id": "pp_explicit", "tick": 960.2, "value": 20.0, "interp": "Spline"},
                ],
            },
        )
    )
    assert r_pp["ok"] is True
    assert r_pp["data"]["upserted_count"] == 3
    cur = live_workspace.get_project_copy()
    assert cur is not None and cur.tracks[0].params is not None
    pts = cur.tracks[0].params.pitch_points
    assert [p.tick for p in pts] == [481, 720, 960]
    assert all(p.interp == "pchip" for p in pts)
    assert all(bool(p.id and p.id.strip()) for p in pts)
    assert pts[2].id == "pp_explicit"

    # Reject NaN / Inf / bool strictly
    for bad_payload in (
        {"points": [{"tick": float("nan"), "value": 10.0}]},
        {"points": [{"tick": 480, "value": float("inf")}]},
        {"points": [{"tick": True, "value": 10.0}]},
    ):
        assert _run(execute_tool("set_pitch_control_points", bad_payload))["ok"] is False

    # --- B. batch_edit_notes tolerance (float start_pos/length, notes/start/duration/key/note_id aliases) ---
    r_add = _run(
        execute_tool(
            "batch_edit_notes",
            {
                "action": "add",
                "notes": [
                    {"id": "", "start": 4000.6, "duration": 240.4, "key": 65, "lyric": "あ"},
                ],
            },
        )
    )
    assert r_add["ok"] is True
    new_nid = r_add["data"]["created_ids"][0]
    assert new_nid

    r_upd = _run(
        execute_tool(
            "batch_edit_notes",
            {
                "action": "update",
                "notes": [
                    {"note_id": new_nid, "start_pos": 4020.4, "length": 360.6, "lyric": "い"},
                ],
            },
        )
    )
    assert r_upd["ok"] is True
    cur2 = live_workspace.get_project_copy()
    added_n = next(n for n in cur2.tracks[0].notes if n.id == new_nid)
    assert added_n.start_pos == 4020 and added_n.length == 361 and added_n.key_number == 65

    assert _run(
        execute_tool(
            "batch_edit_notes",
            {"action": "add", "notes": [{"start_pos": float("inf"), "length": 240, "key_number": 60}]},
        )
    )["ok"] is False

    # --- C. ValidationError emits tool_call_finished with detailed error (zero silent errors) ---
    activity_events: list[dict[str, Any]] = []
    live_workspace.add_activity_listener(lambda ev: activity_events.append(ev.model_dump()))

    ctx_val = ToolExecutionContext(session_id="s_val", turn_id="t_val", source="antigravity")
    r_bad = _run(
        execute_tool(
            "set_pitch_control_points",
            {"upsert_points": [{"tick": -50, "value": 99999.0}]},
            ctx_val,
        )
    )
    assert r_bad["ok"] is False
    assert "工具参数校验失败" in r_bad["error"]

    finished_evs = [
        e for e in activity_events
        if e["type"] == "tool_call_finished" and e["session_id"] == "s_val" and e["turn_id"] == "t_val"
    ]
    assert len(finished_evs) == 1
    step_rec = finished_evs[0]["payload"]["step"]
    assert step_rec["status"] == "error"
    assert step_rec["tool_name"] == "set_pitch_control_points"
    assert "工具参数校验失败" in step_rec["error"]
    assert step_rec["summary"]

    # --- D. AcpDriver tool_call_update(status="failed") cleans tool_name & extracts rawOutput/error ---
    async def _verify_acp_codex_and_session_merge():
        acp = AcpDriver(mode="antigravity")
        emitted_acp: list[tuple[str, dict[str, Any]]] = []

        async def _emit_acp(ev: str, data: dict[str, Any]):
            emitted_acp.append((ev, data))

        dummy_ctx = DriverTurnContext(
            session_id="s_acp_err",
            turn_id="t_acp_err",
            user_message="调音",
            history=[],
            context_summary="",
            config=DriverConfig(driver="antigravity"),
            emit=_emit_acp,
            request_approval=lambda *a: asyncio.sleep(0, result=False),
            cancel_event=asyncio.Event(),
        )
        handle = _AcpSessionHandle(
            session_key="s_acp_err",
            signature=(),
            managed=process_guard.ManagedSubprocess(["dummy"]),
            active_ctx=dummy_ctx,
        )

        # 1. Start notification with redundant "MCP Tool ..." title
        await acp._handle_notification(
            handle,
            "session/update",
            {
                "update": {
                    "sessionUpdate": "tool_call",
                    "toolCallId": "tc_1",
                    "title": "MCP Tool set_pitch_control_points",
                    "kind": "execute",
                    "status": "in_progress",
                    "rawInput": {
                        "ServerName": "utatan",
                        "ToolName": "set_pitch_control_points",
                        "Arguments": {"points": [{"tick": -10, "value": 0}]},
                    },
                }
            },
        )
        # 2. Failed update with MCP JSON inside rawOutput
        await acp._handle_notification(
            handle,
            "session/update",
            {
                "update": {
                    "sessionUpdate": "tool_call_update",
                    "toolCallId": "tc_1",
                    "status": "failed",
                    "rawOutput": {
                        "isError": True,
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(
                                    {"ok": False, "error": "工具参数校验失败：upsert_points.0.tick: >= 0"},
                                    ensure_ascii=False,
                                ),
                            }
                        ],
                    },
                }
            },
        )
        # 3. Direct error object on tool_call_update
        await acp._handle_notification(
            handle,
            "session/update",
            {
                "update": {
                    "sessionUpdate": "tool_call_update",
                    "toolCallId": "tc_2",
                    "toolName": "mcp__utatan__batch_edit_notes",
                    "status": "failed",
                    "error": {"message": "目标音符均处于锁定状态"},
                }
            },
        )

        assert len(emitted_acp) == 3
        ev0_name, ev0 = emitted_acp[0]
        ev1_name, ev1 = emitted_acp[1]
        ev2_name, ev2 = emitted_acp[2]
        assert ev0_name == "harness_tool_update"
        assert ev0["tool_name"] == "set_pitch_control_points"
        assert "MCP Tool" not in ev0["title"]
        assert ev0["status"] == "running"

        assert ev1_name == "harness_tool_update"
        assert ev1["tool_name"] == "set_pitch_control_points"
        assert ev1["status"] == "error"
        assert "upsert_points.0.tick" in (ev1["error"] or "")

        assert ev2_name == "harness_tool_update"
        assert ev2["tool_name"] == "batch_edit_notes"
        assert ev2["status"] == "error"
        assert "锁定状态" in (ev2["error"] or "")

        # Codex mcpToolCall error propagation check
        codex = CodexDriver()
        emitted_codex: list[tuple[str, dict[str, Any]]] = []
        c_ctx = DriverTurnContext(
            session_id="s_cdx_err",
            turn_id="t_cdx_err",
            user_message="调音",
            history=[],
            context_summary="",
            config=DriverConfig(driver="codex"),
            emit=lambda ev, d: asyncio.sleep(0, result=emitted_codex.append((ev, d))),
            request_approval=lambda *a: asyncio.sleep(0, result=False),
            cancel_event=asyncio.Event(),
        )
        c_handle = _CodexSessionHandle(
            session_key="s_cdx_err",
            signature=(),
            managed=process_guard.ManagedSubprocess(["dummy"]),
            active_ctx=c_ctx,
        )
        await codex._handle_notification(
            c_handle,
            "item/completed",
            {
                "item": {
                    "type": "mcpToolCall",
                    "id": "call_cdx_1",
                    "server": "utatan",
                    "tool": "mcp__utatan__set_pitch_control_points",
                    "status": "failed",
                    "result": {
                        "isError": True,
                        "content": [{"type": "text", "text": '{"ok":false,"error":"Codex校验失败详情"}'}],
                    },
                }
            },
        )
        assert len(emitted_codex) == 1
        assert emitted_codex[0][1]["tool_name"] == "set_pitch_control_points"
        assert emitted_codex[0][1]["status"] == "error"
        assert "Codex校验失败详情" in (emitted_codex[0][1]["error"] or "")

        # End-to-end session_manager dedup & error preservation:
        # Harness emits running -> Backend execute_tool emits ValidationError -> Sparse harness failed update arrives
        class _FakeErrorMergingDriver:
            driver_id = "antigravity"

            async def run_turn(self, turn_ctx: DriverTurnContext) -> str:
                await turn_ctx.emit(
                    "harness_tool_update",
                    {
                        "tool_call_id": "acp_call_99",
                        "tool_name": "MCP Tool set_pitch_control_points",
                        "title": "MCP Tool set_pitch_control_points",
                        "status": "in_progress",
                        "kind": "mcp",
                    },
                )
                # Real backend execute_tool validation failure on same turn
                await execute_tool(
                    "set_pitch_control_points",
                    {"upsert_points": [{"tick": -99, "value": 0.0}]},
                    ToolExecutionContext(
                        session_id=turn_ctx.session_id,
                        turn_id=turn_ctx.turn_id,
                        source="antigravity",
                    ),
                )
                # Sparse trailing harness failed notification without error payload must NOT wipe real error
                await turn_ctx.emit(
                    "harness_tool_update",
                    {
                        "tool_call_id": "acp_call_99",
                        "tool_name": "MCP Tool set_pitch_control_points",
                        "title": "MCP Tool set_pitch_control_points",
                        "status": "failed",
                        "kind": "mcp",
                        "error": None,
                    },
                )
                return "已处理参数错误。"

            async def cancel_session(self, session_id: str) -> None:
                return None

            async def close_session(self, session_id: str) -> None:
                return None

            async def close_all(self) -> None:
                return None

        ai_session_manager.set_driver_instance("antigravity", _FakeErrorMergingDriver())  # type: ignore[arg-type]
        sess = ai_session_manager.create_session(title="MergeErr", driver="antigravity")
        sid = sess["id"]
        sub_id, queue = ai_session_manager.register_event_stream(session_id=sid)
        try:
            await ai_session_manager.send_message(sid, "测试合并报错", driver="antigravity")
            sse_events: list[dict[str, Any]] = []
            for _ in range(30):
                ev = await asyncio.wait_for(queue.get(), timeout=3.0)
                sse_events.append(ev)
                if ev["type"] in ("turn_completed", "turn_error", "turn_cancelled"):
                    break
            detail = ai_session_manager.get_session(sid)
            assert detail is not None
            tools_in_msg = detail["messages"][-1]["tools"]
            # Must merge into ONE single record (zero duplicate red banners) with real error text preserved
            assert len(tools_in_msg) == 1
            rec = tools_in_msg[0]
            assert rec["tool_name"] == "set_pitch_control_points"
            assert rec["status"] == "error"
            assert "工具参数校验失败" in (rec["error"] or "")
            assert any(
                ev["type"] == "tool_end"
                and "工具参数校验失败" in str((ev["payload"].get("record") or {}).get("error") or "")
                for ev in sse_events
            )
        finally:
            ai_session_manager.unregister_event_stream(sub_id)

    _run(_verify_acp_codex_and_session_merge())


# ======================================================================
# 12. Full-Driver Dynamic Model Catalog, Hot Switching & Config Persistence
# ======================================================================


def test_all_drivers_dynamic_models_hot_switch_and_config_persistence(
    _isolate_ai_runtime: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    sandbox_root = _isolate_ai_runtime

    # --- A. PUT / POST /api/ai/config persistence for all 4 driver models ---
    r_put = client.put(
        "/api/ai/config",
        headers=AUTH_HEADERS,
        json={
            "active_driver": "api",
            "antigravity_model": "gemini-4-neon-high",
            "codex_model": "gpt-6.3-astra",
            "acp_model": "claude-acp-custom",
            "api": {
                "protocol": "openai_compat",
                "base_url": "https://api.openai.com/v1",
                "model": "gpt-4o",
                "api_key": "sk-models-persist-9988",
            },
        },
    )
    assert r_put.status_code == 200
    put_body = r_put.json()
    assert put_body["antigravity_model"] == "gemini-4-neon-high"
    assert put_body["codex_model"] == "gpt-6.3-astra"
    assert put_body["acp_model"] == "claude-acp-custom"
    assert put_body["api"]["model"] == "gpt-4o"
    assert put_body["api"]["has_api_key"] is True

    # Partial POST update of one model must preserve all other models & DPAPI key
    r_post = client.post(
        "/api/ai/config",
        headers=AUTH_HEADERS,
        json={"acp": {"model": "acp-alias-v2"}, "antigravity_model": "gemini-4-neon-xhigh"},
    )
    assert r_post.status_code == 200
    post_body = r_post.json()
    assert post_body["antigravity_model"] == "gemini-4-neon-xhigh"
    assert post_body["acp_model"] == "acp-alias-v2"
    assert post_body["codex_model"] == "gpt-6.3-astra"
    assert post_body["api"]["model"] == "gpt-4o"
    assert post_body["api"]["has_api_key"] is True

    # Disk persistence & reload verification
    cfg_disk = json.loads((sandbox_root / "ai_config.json").read_text(encoding="utf-8"))
    assert cfg_disk["antigravity_model"] == "gemini-4-neon-xhigh"
    assert cfg_disk["codex_model"] == "gpt-6.3-astra"
    assert cfg_disk["acp_model"] == "acp-alias-v2"
    assert cfg_disk["api"]["model"] == "gpt-4o"
    ai_session_manager._config = session_manager._default_config_dict()
    ai_session_manager._load_config_from_disk()
    r_get_cfg = client.get("/api/ai/config", headers=AUTH_HEADERS)
    assert r_get_cfg.status_code == 200
    reloaded = r_get_cfg.json()
    assert reloaded["antigravity_model"] == "gemini-4-neon-xhigh"
    assert reloaded["codex_model"] == "gpt-6.3-astra"
    assert reloaded["acp_model"] == "acp-alias-v2"
    assert reloaded["api"]["model"] == "gpt-4o"

    # --- B. GET /api/ai/models for API driver (OpenAI / Anthropic / Gemini + SSRF + Failure Fallback) ---
    seen_model_reqs: list[httpx.Request] = []

    def _models_http_handler(request: httpx.Request) -> httpx.Response:
        seen_model_reqs.append(request)
        url_str = str(request.url)
        if "api.openai.com" in url_str:
            assert request.headers.get("authorization") == "Bearer sk-models-persist-9988"
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "gpt-4o", "owned_by": "openai"},
                        {"id": "gpt-4.1-mini", "owned_by": "openai"},
                    ]
                },
            )
        if "api.anthropic.com" in url_str:
            assert request.headers.get("x-api-key") == "sk-ant-models-1122"
            assert request.headers.get("anthropic-version") == "2023-06-01"
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "claude-sonnet-4-20250514", "display_name": "Claude Sonnet 4"},
                        {"id": "claude-haiku-3-5", "display_name": "Claude 3.5 Haiku"},
                    ]
                },
            )
        if "generativelanguage.googleapis.com" in url_str:
            assert request.headers.get("x-goog-api-key") == "gm-models-3344"
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "models/gemini-2.5-pro",
                            "displayName": "Gemini 2.5 Pro",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                        {
                            "name": "models/text-embedding-004",
                            "displayName": "Embedding 004",
                            "supportedGenerationMethods": ["embedContent"],
                        },
                    ]
                },
            )
        if "fail-auth.example" in url_str:
            return httpx.Response(401, text="Bad key sk-models-persist-9988 rejected")
        return httpx.Response(500, text="unexpected")

    mock_api_drv = ApiDriver(
        http_client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(_models_http_handler))
    )
    ai_session_manager.set_driver_instance("api", mock_api_drv)

    # B1. OpenAI-compatible
    r_m_oai = client.get("/api/ai/models?driver=api&refresh=true", headers=AUTH_HEADERS)
    assert r_m_oai.status_code == 200
    m_oai = r_m_oai.json()
    assert m_oai["driver"] == "api" and m_oai["source"] == "live" and m_oai["error"] is None
    assert [m["id"] for m in m_oai["models"]] == ["gpt-4o", "gpt-4.1-mini"]
    assert m_oai["current_model"] == "gpt-4o"

    # B2. Anthropic
    client.post(
        "/api/ai/config",
        headers=AUTH_HEADERS,
        json={
            "api": {
                "protocol": "anthropic",
                "base_url": "https://api.anthropic.com",
                "model": "claude-sonnet-4-20250514",
                "api_key": "sk-ant-models-1122",
            }
        },
    )
    r_m_ant = client.get("/api/ai/models?driver=api&refresh=true", headers=AUTH_HEADERS)
    assert r_m_ant.status_code == 200
    m_ant = r_m_ant.json()
    assert m_ant["source"] == "live"
    assert [m["id"] for m in m_ant["models"]] == ["claude-sonnet-4-20250514", "claude-haiku-3-5"]

    # B3. Gemini (strips "models/" prefix and skips non-generateContent)
    client.post(
        "/api/ai/config",
        headers=AUTH_HEADERS,
        json={
            "api": {
                "protocol": "gemini",
                "base_url": "https://generativelanguage.googleapis.com",
                "model": "models/gemini-2.5-pro",
                "api_key": "gm-models-3344",
            }
        },
    )
    r_m_gem = client.get("/api/ai/models?driver=api&refresh=true", headers=AUTH_HEADERS)
    assert r_m_gem.status_code == 200
    m_gem = r_m_gem.json()
    assert m_gem["source"] == "live"
    assert [m["id"] for m in m_gem["models"]] == ["gemini-2.5-pro"]
    assert m_gem["current_model"] == "gemini-2.5-pro"

    # B4. API SSRF blocking (zero outbound requests made) & failure fallback + secret redaction
    before_req_count = len(seen_model_reqs)
    ssrf_res = _run(
        mock_api_drv.list_models(
            DriverConfig(
                driver="api",
                api_protocol="openai_compat",
                api_base_url="http://169.254.169.254/latest/meta-data",
                api_model="fallback-safe-model",
                api_key="sk-secret-ssrf-0000",
            ),
            force_refresh=True,
        )
    )
    assert len(seen_model_reqs) == before_req_count
    assert ssrf_res["source"] == "fallback"
    assert ssrf_res["models"][0]["id"] == "fallback-safe-model"
    assert ssrf_res["error"]

    client.post(
        "/api/ai/config",
        headers=AUTH_HEADERS,
        json={
            "api": {
                "protocol": "openai_compat",
                "base_url": "https://fail-auth.example/v1",
                "model": "gpt-4o",
                "api_key": "sk-models-persist-9988",
            }
        },
    )
    r_m_fail = client.get("/api/ai/models?driver=api&refresh=true", headers=AUTH_HEADERS)
    assert r_m_fail.status_code == 200
    m_fail = r_m_fail.json()
    assert m_fail["source"] == "fallback"
    assert [m["id"] for m in m_fail["models"]] == ["gpt-4o"]
    assert "sk-models-persist-9988" not in (m_fail["error"] or "")
    assert "[REDACTED]" in (m_fail["error"] or "")

    # --- C. ACP driver: GET /api/ai/models (models + configOptions) & same-session hot-switch ---
    async def _verify_acp_models_and_hot_switch():
        # C1. Antigravity mode returning `models.availableModels` + `currentModelId`
        agy_drv = AcpDriver(mode="antigravity")
        monkeypatch.setattr(
            agy_drv,
            "_resolve_command_from_config",
            lambda _cfg: ["mock_agy", "acp", "--stdio"],
        )
        agy_sess_res = {
            "sessionId": "acp_sess_agy_1",
            "models": {
                "currentModelId": "gemini-4-neon-high",
                "availableModels": [
                    {"modelId": "gemini-4-neon-high", "name": "Gemini Neon High"},
                    {"modelId": "gemini-4-neon-xhigh", "name": "Gemini Neon XHigh"},
                ],
            },
        }
        fake_proc_alive = SimpleNamespace(returncode=None)
        fake_managed = process_guard.ManagedSubprocess(["mock_agy", "acp", "--stdio"])
        fake_managed.process = fake_proc_alive  # type: ignore[assignment]
        cmd_key = ("mock_agy", "acp", "--stdio")
        base_sig = ("antigravity", cmd_key, "http://127.0.0.1:8000/api/ai/mcp", INTERNAL_MCP_TOKEN)
        agy_handle = _AcpSessionHandle(
            session_key="s_hot_agy",
            signature=(*base_sig, "gemini-4-neon-high"),
            managed=fake_managed,
            acp_session_id="acp_sess_agy_1",
            initialized=True,
        )
        agy_drv._record_session_models(agy_handle, cmd_key, agy_sess_res)
        agy_drv._sessions["s_hot_agy"] = agy_handle

        ai_session_manager.set_driver_instance("antigravity", agy_drv)
        r_agy_models = client.get("/api/ai/models?driver=antigravity", headers=AUTH_HEADERS)
        assert r_agy_models.status_code == 200
        am = r_agy_models.json()
        assert am["driver"] == "antigravity" and am["source"] == "live"
        assert am["default_model"] == "gemini-4-neon-high"
        assert [m["id"] for m in am["models"]] == ["gemini-4-neon-high", "gemini-4-neon-xhigh"]

        # Hot-switch model on existing active session -> sends session/set_model, keeps acp_session_id!
        acp_rpc_calls: list[tuple[str, dict[str, Any]]] = []

        async def _fake_acp_rpc(_h, method: str, params: dict[str, Any], **_kw):
            acp_rpc_calls.append((method, params))
            return {}

        agy_drv._rpc_call = _fake_acp_rpc  # type: ignore[method-assign]
        hot_ctx = DriverTurnContext(
            session_id="s_hot_agy",
            turn_id="t_hot_1",
            user_message="hi",
            history=[],
            context_summary="",
            config=DriverConfig(
                driver="antigravity",
                antigravity_model="gemini-4-neon-xhigh",
                mcp_http_url="http://127.0.0.1:8000/api/ai/mcp",
                mcp_token=INTERNAL_MCP_TOKEN,
            ),
            emit=lambda *a: asyncio.sleep(0),
            request_approval=lambda *a: asyncio.sleep(0, result=False),
            cancel_event=asyncio.Event(),
        )
        reused = await agy_drv._ensure_session(hot_ctx)
        assert reused is agy_handle
        assert reused.acp_session_id == "acp_sess_agy_1"
        assert reused.current_model_id == "gemini-4-neon-xhigh"
        assert acp_rpc_calls == [
            ("session/set_model", {"sessionId": "acp_sess_agy_1", "modelId": "gemini-4-neon-xhigh"})
        ]

        # C2. Generic ACP mode returning `configOptions` + hot-switch via session/set_config_option
        acp_drv = AcpDriver(mode="acp")
        monkeypatch.setattr(acp_drv, "_resolve_command_from_config", lambda _cfg: ["mock_acp", "--stdio"])
        acp_sess_res = {
            "sessionId": "acp_sess_gen_1",
            "configOptions": [
                {
                    "id": "model",
                    "category": "model",
                    "currentValue": "acp-m1",
                    "options": [
                        {"value": "acp-m1", "name": "ACP Model 1"},
                        {"value": "acp-m2", "name": "ACP Model 2"},
                    ],
                }
            ],
        }
        fake_managed2 = process_guard.ManagedSubprocess(["mock_acp", "--stdio"])
        fake_managed2.process = fake_proc_alive  # type: ignore[assignment]
        cmd_key2 = ("mock_acp", "--stdio")
        acp_handle = _AcpSessionHandle(
            session_key="s_hot_acp",
            signature=("acp", cmd_key2, "http://127.0.0.1:8000/api/ai/mcp", INTERNAL_MCP_TOKEN, "acp-m1"),
            managed=fake_managed2,
            acp_session_id="acp_sess_gen_1",
            initialized=True,
        )
        acp_drv._record_session_models(acp_handle, cmd_key2, acp_sess_res)
        acp_drv._sessions["s_hot_acp"] = acp_handle

        ai_session_manager.set_driver_instance("acp", acp_drv)
        r_acp_models = client.get("/api/ai/models?driver=acp", headers=AUTH_HEADERS)
        assert r_acp_models.status_code == 200
        gm = r_acp_models.json()
        assert gm["driver"] == "acp" and gm["source"] == "live"
        assert gm["default_model"] == "acp-m1"
        assert [m["id"] for m in gm["models"]] == ["acp-m1", "acp-m2"]

        gen_rpc_calls: list[tuple[str, dict[str, Any]]] = []

        async def _fake_gen_rpc(_h, method: str, params: dict[str, Any], **_kw):
            gen_rpc_calls.append((method, params))
            return {}

        acp_drv._rpc_call = _fake_gen_rpc  # type: ignore[method-assign]
        hot_ctx2 = DriverTurnContext(
            session_id="s_hot_acp",
            turn_id="t_hot_2",
            user_message="hi",
            history=[],
            context_summary="",
            config=DriverConfig(
                driver="acp",
                acp_model="acp-m2",
                mcp_http_url="http://127.0.0.1:8000/api/ai/mcp",
                mcp_token=INTERNAL_MCP_TOKEN,
            ),
            emit=lambda *a: asyncio.sleep(0),
            request_approval=lambda *a: asyncio.sleep(0, result=False),
            cancel_event=asyncio.Event(),
        )
        reused2 = await acp_drv._ensure_session(hot_ctx2)
        assert reused2 is acp_handle
        assert reused2.acp_session_id == "acp_sess_gen_1"
        assert reused2.current_model_id == "acp-m2"
        assert gen_rpc_calls == [
            (
                "session/set_config_option",
                {"sessionId": "acp_sess_gen_1", "configId": "model", "value": "acp-m2"},
            )
        ]

    _run(_verify_acp_models_and_hot_switch())

    # --- D. Codex driver: GET /api/ai/models (model/list) & same-thread model switch ---
    async def _verify_codex_models_and_thread_persistence():
        cdx = CodexDriver()
        monkeypatch.setattr(cdx, "_resolve_codex_exe_from_config", lambda _cfg: "mock_codex.exe")
        fake_proc_alive = SimpleNamespace(returncode=None)
        fake_managed = process_guard.ManagedSubprocess(["mock_codex.exe", "app-server", "--stdio"])
        fake_managed.process = fake_proc_alive  # type: ignore[assignment]
        sig = ("mock_codex.exe", "http://127.0.0.1:8000/api/ai/mcp", INTERNAL_MCP_TOKEN, False)
        cdx_handle = _CodexSessionHandle(
            session_key="s_hot_codex",
            signature=sig,
            managed=fake_managed,
            thread_id="thr_keep_99",
            initialized=True,
        )
        cdx._sessions["s_hot_codex"] = cdx_handle

        turn_start_calls: list[dict[str, Any]] = []

        async def _fake_cdx_rpc(handle: _CodexSessionHandle, method: str, params: dict[str, Any], **_kw):
            if method == "model/list":
                if not params.get("cursor"):
                    return {
                        "data": [
                            {"model": "gpt-6.3-astra", "displayName": "GPT-6.3 Astra", "isDefault": True},
                            {"model": "gpt-internal-hidden", "displayName": "Hidden", "hidden": True},
                        ],
                        "nextCursor": "page2",
                    }
                return {
                    "data": [
                        {"model": "gpt-6.3-mini", "displayName": "GPT-6.3 Mini", "isDefault": False},
                    ],
                    "nextCursor": None,
                }
            if method == "turn/start":
                turn_start_calls.append(dict(params))
                handle.turn_text_chunks.append(f"ok:{params.get('model')}")
                if handle.turn_done_future is not None and not handle.turn_done_future.done():
                    handle.turn_done_future.set_result({"status": "completed"})
                return {"turn": {"id": f"turn_{len(turn_start_calls)}"}}
            return {}

        cdx._rpc_call = _fake_cdx_rpc  # type: ignore[method-assign]
        ai_session_manager.set_driver_instance("codex", cdx)

        # D1. GET /api/ai/models?driver=codex&refresh=true via active handle model/list (paginated + hidden filtered)
        r_cdx_models = client.get("/api/ai/models?driver=codex&refresh=true", headers=AUTH_HEADERS)
        assert r_cdx_models.status_code == 200
        cm = r_cdx_models.json()
        assert cm["driver"] == "codex" and cm["source"] == "live"
        assert cm["default_model"] == "gpt-6.3-astra"
        assert [m["id"] for m in cm["models"]] == ["gpt-6.3-astra", "gpt-6.3-mini"]

        # D2. Switch codex_model across turns WITHOUT dropping thread_id!
        for idx_t, model_id in enumerate(("gpt-6.3-astra", "gpt-6.3-mini"), 1):
            t_ctx = DriverTurnContext(
                session_id="s_hot_codex",
                turn_id=f"t_cdx_{idx_t}",
                user_message=f"turn {idx_t}",
                history=[],
                context_summary="",
                config=DriverConfig(
                    driver="codex",
                    codex_model=model_id,
                    mcp_http_url="http://127.0.0.1:8000/api/ai/mcp",
                    mcp_token=INTERNAL_MCP_TOKEN,
                ),
                emit=lambda *a: asyncio.sleep(0),
                request_approval=lambda *a: asyncio.sleep(0, result=False),
                cancel_event=asyncio.Event(),
            )
            reply = await cdx.run_turn(t_ctx)
            assert reply == f"ok:{model_id}"

        assert len(turn_start_calls) == 2
        assert turn_start_calls[0]["threadId"] == "thr_keep_99"
        assert turn_start_calls[1]["threadId"] == "thr_keep_99"
        assert turn_start_calls[0]["model"] == "gpt-6.3-astra"
        assert turn_start_calls[1]["model"] == "gpt-6.3-mini"
        assert cdx._sessions["s_hot_codex"] is cdx_handle

    _run(_verify_codex_models_and_thread_persistence())


# ======================================================================
# 13. Security Audit Round-2 Hardening Regressions (OOM Caps, Streaming Limit, Strict Model Validation)
# ======================================================================


def test_audit_regression_curve_macros_huge_span_oom_guard_and_ornament_cap():
    import time as _time
    from app.core.models import MAX_CURVE_POINTS_PER_CHANNEL

    # 1. Huge-span notes: start_pos=0 & start_pos=500_000_000 (plus single 500M-tick long note)
    proj = create_empty_project()
    proj.name = "Huge_Span_OOM_Guard"
    proj.tracks[0].notes = [
        NoteItem(id="h_start", start_pos=0, length=480, original_length=480, key_number=64, lyric="あ"),
        NoteItem(
            id="h_end",
            start_pos=500_000_000,
            length=480,
            original_length=480,
            key_number=69,
            lyric="い",
        ),
        NoteItem(
            id="h_giant",
            start_pos=0,
            length=500_000_000,
            original_length=500_000_000,
            key_number=67,
            lyric="う",
        ),
    ]
    live_workspace.set_project(proj)

    macro_cases = (
        ("phrase_arch", ["h_start", "h_end"]),
        ("tension_push", ["h_start", "h_end"]),
        ("straight_contrast", ["h_giant"]),
        ("falsetto_flip", ["h_giant"]),
        ("growl_accent", ["h_giant"]),
        ("vibrato_ramp", ["h_giant"]),
        ("breathy_release", ["h_giant"]),
    )
    for gesture, nids in macro_cases:
        t0 = _time.perf_counter()
        res = _run(execute_tool("apply_vocal_gesture", {"gesture": gesture, "note_ids": nids}))
        elapsed = _time.perf_counter() - t0
        assert res["ok"] is True, f"huge-span {gesture} failed: {res}"
        assert elapsed < 1.5, f"huge-span {gesture} took too long: {elapsed:.3f}s"

        cur = live_workspace.get_project_copy()
        assert cur is not None and cur.tracks[0].params is not None
        for ch, pts in cur.tracks[0].params.curves.items():
            spec = CURVE_CHANNEL_SPECS[ch]
            assert len(pts) <= MAX_CURVE_POINTS_PER_CHANNEL, (
                f"{gesture} exceeded MAX_CURVE_POINTS_PER_CHANNEL on {ch}: {len(pts)}"
            )
            assert len(pts) <= 4500, f"{gesture} produced excessive curve points on {ch}: {len(pts)}"
            assert all(spec["min"] - 1e-6 <= p.value <= spec["max"] + 1e-6 for p in pts)

    # 2. ornament_notes target cap (<= 200 notes even when start_tick/end_tick selects > 200 notes)
    proj_many = create_empty_project()
    proj_many.tracks[0].notes = [
        NoteItem(
            id=f"m_{i}",
            start_pos=480 + i * 480,
            length=240,
            original_length=240,
            key_number=60 + (i % 7),
            lyric="ら",
        )
        for i in range(240)
    ]
    live_workspace.set_project(proj_many)
    t_orn = _time.perf_counter()
    r_orn = _run(
        execute_tool(
            "ornament_notes",
            {"style": "grace_note", "start_tick": 0, "end_tick": 200000, "grace_ticks": 60},
        )
    )
    assert r_orn["ok"] is True
    assert (_time.perf_counter() - t_orn) < 2.0
    assert r_orn["data"]["inserted_count"] == 200
    assert r_orn["data"].get("truncated_targets") == 40


def test_audit_regression_api_list_models_streaming_4mib_and_error_body_caps():
    # 1. 200 OK streaming body exceeding 4 MiB without Content-Length MUST abort early & degrade safely
    chunks_yielded_200 = 0
    chunk_512k = b"x" * (512 * 1024)

    class _OversizedModelsStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            nonlocal chunks_yielded_200
            for _ in range(100):  # 50 MiB total if not aborted early
                chunks_yielded_200 += 1
                yield chunk_512k

        async def aclose(self) -> None:
            return None

    drv_200 = ApiDriver(
        http_client_factory=lambda: httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(
                    200,
                    headers={"content-type": "application/json"},
                    stream=_OversizedModelsStream(),
                )
            )
        )
    )
    res_big = _run(
        drv_200.list_models(
            DriverConfig(
                driver="api",
                api_protocol="openai_compat",
                api_base_url="https://api.openai.com/v1",
                api_model="gpt-4o-safe",
                api_key="sk-stream-cap-1234",
            ),
            force_refresh=True,
        )
    )
    assert res_big["source"] == "fallback"
    assert res_big["models"] and res_big["models"][0]["id"] == "gpt-4o-safe"
    assert "4 MiB" in (res_big["error"] or "")
    # 4 MiB / 512 KiB = 8 chunks; must abort immediately on the 9th chunk (never buffer 100 chunks)
    assert 8 < chunks_yielded_200 <= 10, f"expected early abort around 9 chunks, got {chunks_yielded_200}"

    # 2. 4xx/5xx error stream exceeding 64 KiB MUST also abort early & redact API key
    chunks_yielded_err = 0
    secret_k = "sk-err-stream-secret-9999"

    class _OversizedErrorStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            nonlocal chunks_yielded_err
            for i in range(40):
                chunks_yielded_err += 1
                if i == 0:
                    yield (f"Rejected key {secret_k} " + ("E" * 32768)).encode("utf-8")
                else:
                    yield b"E" * 32768

        async def aclose(self) -> None:
            return None

    drv_err = ApiDriver(
        http_client_factory=lambda: httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(
                    401,
                    headers={"content-type": "text/plain"},
                    stream=_OversizedErrorStream(),
                )
            )
        )
    )
    res_err = _run(
        drv_err.list_models(
            DriverConfig(
                driver="api",
                api_protocol="openai_compat",
                api_base_url="https://api.openai.com/v1",
                api_model="gpt-4o-safe",
                api_key=secret_k,
            ),
            force_refresh=True,
        )
    )
    assert res_err["source"] == "fallback"
    assert secret_k not in (res_err["error"] or "")
    assert "[REDACTED]" in (res_err["error"] or "")
    assert chunks_yielded_err <= 4, f"error stream was not capped at 64 KiB: {chunks_yielded_err} chunks"


def test_audit_regression_config_model_type_and_control_char_rejections():
    # Baseline valid config
    r_init = client.put(
        "/api/ai/config",
        headers=AUTH_HEADERS,
        json={
            "antigravity_model": "gemini-4-neon-high",
            "codex_model": "gpt-6.3-astra",
            "acp_model": "acp-safe-v1",
            "api": {"model": "gpt-4o-mini"},
        },
    )
    assert r_init.status_code == 200

    invalid_payloads: list[dict[str, Any]] = [
        # Non-string model fields (dict, list, int, bool)
        {"acp_model": {"nested": "bad"}},
        {"antigravity_model": ["gemini-4"]},
        {"codex_model": 12345},
        {"codex_model": True},
        {"api": {"model": ["gpt-4o"]}},
        {"api": {"model": {"id": "gpt-4o"}}},
        {"acp": {"model": {"id": "acp-bad"}}},
        {"api": "not-a-dict"},
        {"acp": ["not-a-dict"]},
        # Control characters (\r, \n, \x00, \x1f, \x7f)
        {"acp_model": "acp-model\r\nX-Injected: 1"},
        {"antigravity_model": "gemini\x00null"},
        {"codex_model": "gpt-6\nnewline"},
        {"api": {"model": "gpt-4o\x1fctrl"}},
        {"acp": {"model": "acp\x7fdel"}},
    ]
    for payload in invalid_payloads:
        r_put = client.put("/api/ai/config", headers=AUTH_HEADERS, json=payload)
        assert r_put.status_code == 400, f"PUT accepted or 500'd invalid payload {payload!r}: {r_put.status_code}"
        r_post = client.post("/api/ai/config", headers=AUTH_HEADERS, json=payload)
        assert r_post.status_code == 400, f"POST accepted or 500'd invalid payload {payload!r}: {r_post.status_code}"

    # Existing valid configuration remains completely intact
    cur_cfg = client.get("/api/ai/config", headers=AUTH_HEADERS).json()
    assert cur_cfg["antigravity_model"] == "gemini-4-neon-high"
    assert cur_cfg["codex_model"] == "gpt-6.3-astra"
    assert cur_cfg["acp_model"] == "acp-safe-v1"
    assert cur_cfg["api"]["model"] == "gpt-4o-mini"


def test_acp_driver_activity_aware_idle_timeout_and_cancel():
    """Verify ACP turn stays alive while streaming notifications and cancels cleanly on idle timeout."""
    import time

    async def _run_cases():
        drv = AcpDriver(mode="antigravity")
        sent: list[dict[str, Any]] = []

        async def _fake_send(_h: _AcpSessionHandle, obj: dict[str, Any]) -> None:
            sent.append(obj)

        drv._send_json = _fake_send  # type: ignore[method-assign]
        handle = _AcpSessionHandle(
            session_key="s_idle_ok",
            signature=("antigravity", ("agy",), "", ""),
            managed=process_guard.ManagedSubprocess(["agy"]),
            acp_session_id="acp_idle_1",
            initialized=True,
        )

        # Case 1: Active heartbeat events keep the call alive past idle_timeout
        async def _heartbeat_and_finish() -> None:
            while not sent:
                await asyncio.sleep(0.005)
            rpc_id = sent[-1]["id"]
            for _ in range(7):
                handle.last_activity_at = time.monotonic()
                await asyncio.sleep(0.07)
            handle.last_activity_at = time.monotonic()
            fut = handle.pending.get(rpc_id)
            if fut is not None and not fut.done():
                fut.set_result({"stopReason": "end_turn"})

        task = asyncio.create_task(_heartbeat_and_finish())
        res = await drv._rpc_call(
            handle,
            "session/prompt",
            {"sessionId": "acp_idle_1", "prompt": []},
            timeout=0.30,
            idle_timeout=0.30,
            max_total_timeout=2.0,
        )
        await task
        assert res["stopReason"] == "end_turn"
        assert not any(m.get("method") == "session/cancel" for m in sent)

        # Case 2: True silence exceeds idle_timeout -> sends session/cancel and raises TimeoutError
        sent.clear()
        with pytest.raises(asyncio.TimeoutError, match="连续"):
            await drv._rpc_call(
                handle,
                "session/prompt",
                {"sessionId": "acp_idle_1", "prompt": []},
                timeout=0.15,
                idle_timeout=0.15,
                max_total_timeout=2.0,
            )
        assert any(
            m.get("method") == "session/cancel"
            and m.get("params", {}).get("sessionId") == "acp_idle_1"
            for m in sent
        )

    _run(_run_cases())


def test_acp_display_name_and_read_file_schema_simplification():
    """Verify call_mcp_tool keeps real wrapper name and read_file MCP schema dumps are summarized."""
    from app.ai.drivers.acp_driver import (
        _resolve_acp_display_tool_name,
        _simplify_read_file_summary,
    )

    # Missing ToolName wrapper keeps explicit name instead of collapsing to generic "tool"
    name, title = _resolve_acp_display_tool_name("call_mcp_tool", "call_mcp_tool", {})
    assert name == "call_mcp_tool"
    assert title == "调用 MCP 工具"

    # Non-redundant schema read_file output -> friendly label + internal_schema kind
    schema_text = (
        'Show lines 1-1 of 1 1: {"name":"analyze_musical_context",'
        '"description":"一次性分析全曲调性","parameters":{"properties":{}}}'
    )
    cleaned, kind = _simplify_read_file_summary(schema_text)
    assert cleaned == "读取工具定义：analyze_musical_context"
    assert kind == "internal_schema"

    # Spilled tool output read_file -> extract real summary
    result_text = (
        'Show lines 1-1 of 1 1: {"ok": true, "tool_name": "analyze_musical_context", '
        '"summary": "分析音轨全局音乐语境：D# major"}'
    )
    cleaned2, kind2 = _simplify_read_file_summary(result_text)
    assert cleaned2 == "分析音轨全局音乐语境：D# major"
    assert kind2 is None

    # Truncated schema line still extracts tool name
    trunc_text = 'Show lines 1-1 of 1 1: {"name":"manage_sections","description":"对曲式段落执行...'
    cleaned3, kind3 = _simplify_read_file_summary(trunc_text)
    assert cleaned3 == "读取工具定义：manage_sections"
    assert kind3 == "internal_schema"

    # Ensure permission check remains strictly fail-closed when ToolName is missing
    from app.ai.drivers.acp_driver import _resolve_utatan_mcp_permission

    matched, exempt = _resolve_utatan_mcp_permission(
        "call_mcp_tool",
        "execute",
        {"ServerName": "utatan", "name": "analyze_musical_context"},
        frozenset({"analyze_musical_context"}),
    )
    assert matched is None and exempt is False


def test_pitch_and_curve_tool_input_coercion_compat():
    """Verify set_pitch_control_points and edit_expression_curve accept shorthand/alias/JSON inputs safely."""
    from pydantic import ValidationError
    from app.ai.tools import EditExpressionCurveArgs, SetPitchControlPointsArgs

    # Tuple/list shorthands (2, 3, 4 elements), dict aliases, single dict, and JSON stringified lists
    a1 = SetPitchControlPointsArgs.model_validate(
        {
            "upsert_points": [
                [240, 150],
                [480, -80.5, "linear"],
                [720, 0, "smooth", "pt_custom"],
                {"t": 960, "v": 120, "mode": "ease"},
                '{"tick": 1200, "cents": -40}',
            ]
        }
    )
    assert a1.upsert_points is not None and len(a1.upsert_points) == 5
    assert (a1.upsert_points[0].tick, a1.upsert_points[0].value, a1.upsert_points[0].interp) == (240, 150.0, "pchip")
    assert (a1.upsert_points[1].tick, a1.upsert_points[1].value, a1.upsert_points[1].interp) == (480, -80.5, "linear")
    assert (a1.upsert_points[2].id, a1.upsert_points[2].interp) == ("pt_custom", "pchip")
    assert (a1.upsert_points[3].tick, a1.upsert_points[3].value, a1.upsert_points[3].interp) == (960, 120.0, "ease")
    assert (a1.upsert_points[4].tick, a1.upsert_points[4].value) == (1200, -40.0)

    a2 = SetPitchControlPointsArgs.model_validate({"upsert_points": {"pos": 360, "val": 55}})
    assert a2.upsert_points is not None and len(a2.upsert_points) == 1
    assert (a2.upsert_points[0].tick, a2.upsert_points[0].value) == (360, 55.0)

    a3 = SetPitchControlPointsArgs.model_validate({"upsert_points": '[{"t": 120, "v": 30}]'})
    assert a3.upsert_points is not None and len(a3.upsert_points) == 1
    assert (a3.upsert_points[0].tick, a3.upsert_points[0].value) == (120, 30.0)

    # Non-finite or out-of-range values MUST still be rejected
    with pytest.raises(ValidationError):
        SetPitchControlPointsArgs.model_validate({"upsert_points": [[120, 99999]]})
    with pytest.raises(ValidationError):
        SetPitchControlPointsArgs.model_validate({"upsert_points": [[-5, 0]]})
    with pytest.raises(ValidationError):
        SetPitchControlPointsArgs.model_validate({"upsert_points": [[120, "NaN"]]})

    # CurveKeyframeInput & EditExpressionCurveArgs compat
    c1 = EditExpressionCurveArgs.model_validate(
        {
            "action": "draw",
            "channel": "breathiness",
            "keyframes": '[[0, 0.2], {"pos": 480, "val": 0.6}]',
        }
    )
    assert c1.keyframes is not None and len(c1.keyframes) == 2
    assert (c1.keyframes[0].tick, c1.keyframes[0].value) == (0, 0.2)
    assert (c1.keyframes[1].tick, c1.keyframes[1].value) == (480, 0.6)


def test_internal_schema_category_preserved_across_merge_and_acp_path():
    """Verify read_file on mcp/utatan/*.json is tagged internal_schema immediately and survives tool merge."""
    from app.ai.session_manager import _merge_tool_records
    from app.ai.drivers.base import DriverConfig, DriverTurnContext

    merged = _merge_tool_records(
        {"id": "tc_1", "tool_name": "read_file", "category": "read", "status": "running", "summary": ""},
        {
            "id": "tc_1",
            "tool_name": "read_file",
            "category": "internal_schema",
            "status": "completed",
            "summary": "读取工具定义：query_notes",
        },
        incoming_origin="harness",
    )
    assert merged["category"] == "internal_schema"
    assert merged["summary"] == "读取工具定义：query_notes"

    emitted: list[tuple[str, dict[str, Any]]] = []

    async def _emit(event_name: str, payload: dict[str, Any]) -> None:
        emitted.append((event_name, payload))

    async def _approve(_t: str, _r: str, _a: str) -> bool:
        return False

    async def _run_notif():
        drv = AcpDriver(mode="antigravity")
        handle = _AcpSessionHandle(
            session_key="s_schema",
            signature=("antigravity", ("agy",), "", ""),
            managed=process_guard.ManagedSubprocess(["agy"]),
            acp_session_id="acp_s_1",
            initialized=True,
        )
        handle.active_ctx = DriverTurnContext(
            session_id="s_schema",
            turn_id="t_schema",
            user_message="",
            history=[],
            context_summary="",
            config=DriverConfig(driver="antigravity"),
            emit=_emit,
            request_approval=_approve,
            cancel_event=asyncio.Event(),
        )
        await drv._handle_notification(
            handle,
            "session/update",
            {
                "update": {
                    "sessionUpdate": "tool_call",
                    "toolCallId": "tc_path_1",
                    "toolName": "read_file",
                    "kind": "read",
                    "status": "in_progress",
                    "rawInput": {"Path": r"C:\Users\Admin\.gemini\antigravity\mcp\utatan\query_notes.json"},
                }
            },
        )

    _run(_run_notif())
    assert len(emitted) == 1
    assert emitted[0][0] == "harness_tool_update"
    assert emitted[0][1]["kind"] == "internal_schema"
    assert emitted[0][1]["summary"] == "读取工具定义：query_notes"
