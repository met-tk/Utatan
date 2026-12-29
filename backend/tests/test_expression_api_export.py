"""Tests for Utatan v1.2.0 expression curve APIs, AI retake, and LibreSVIP parameter round-trip."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.adapters.format_hub import (
    _MAX_IMPORT_CURVE_POINTS,
    create_empty_project,
    export_project_to_bytes,
    import_project_from_bytes,
)
from app.audio.diffsinger_engine import diffsinger_engine
from app.audio.embedded_singer import embedded_singer
from app.core.models import (
    AiRetakeRegion,
    CurvePoint,
    EngineType,
    NoteItem,
    PhonemeTimingOverride,
    PitchControlPoint,
    TempoPoint,
    TrackParams,
    VocalRulesConfig,
)
from app.core.security import (
    SESSION_TOKEN,
    authorize_open_path,
    authorize_save_path,
    clear_authorized_paths,
)
from app.main import app

client = TestClient(app)
AUTH_HEADERS = {"X-Utatan-Token": SESSION_TOKEN}


def _sample_notes() -> list[NoteItem]:
    return [
        NoteItem(id="ex_n_0", start_pos=480, length=480, original_length=480, key_number=64, velocity=90, lyric="あ"),
        NoteItem(id="ex_n_1", start_pos=960, length=480, original_length=480, key_number=67, velocity=90, lyric="い"),
        NoteItem(id="ex_n_2", start_pos=1440, length=480, original_length=480, key_number=69, velocity=90, lyric="う"),
        NoteItem(id="ex_n_3", start_pos=1920, length=480, original_length=480, key_number=71, velocity=90, lyric="え"),
    ]


def _sample_tempos() -> list[TempoPoint]:
    return [TempoPoint(position=0, bpm=120.0)]


def _make_rich_track_params() -> TrackParams:
    return TrackParams(
        pitch_mode="offset",
        pitch_points=[
            PitchControlPoint(id="pp_1", tick=480, value=0.0, interp="pchip"),
            PitchControlPoint(id="pp_2", tick=960, value=250.0, interp="pchip"),
            PitchControlPoint(id="pp_3", tick=1440, value=0.0, interp="ease"),
        ],
        curves={
            "pitch_dev": [
                CurvePoint(tick=480, value=0.0),
                CurvePoint(tick=720, value=120.0),
                CurvePoint(tick=1200, value=-80.0),
                CurvePoint(tick=1920, value=0.0),
            ],
            "vibrato_depth": [
                CurvePoint(tick=1440, value=0.0),
                CurvePoint(tick=1680, value=45.0),
                CurvePoint(tick=2400, value=0.0),
            ],
            "vibrato_rate": [
                CurvePoint(tick=1440, value=5.0),
                CurvePoint(tick=2400, value=6.5),
            ],
            "dynamics": [
                CurvePoint(tick=480, value=0.0),
                CurvePoint(tick=960, value=6.0),
                CurvePoint(tick=1680, value=-9.6),
                CurvePoint(tick=2400, value=0.0),
            ],
            "breathiness": [
                CurvePoint(tick=480, value=0.0),
                CurvePoint(tick=1080, value=0.6),
                CurvePoint(tick=2400, value=0.0),
            ],
            "gender": [
                CurvePoint(tick=480, value=0.0),
                CurvePoint(tick=1080, value=-0.5),
                CurvePoint(tick=2400, value=0.0),
            ],
            "tension": [
                CurvePoint(tick=480, value=0.0),
                CurvePoint(tick=1080, value=0.7),
                CurvePoint(tick=2400, value=0.0),
            ],
            "growl": [
                CurvePoint(tick=960, value=0.0),
                CurvePoint(tick=1440, value=0.45),
                CurvePoint(tick=1920, value=0.0),
            ],
            "timbre_morph": [
                CurvePoint(tick=480, value=0.0),
                CurvePoint(tick=1920, value=0.8),
            ],
        },
        morph_target_speaker="alt_voice",
        phoneme_overrides={
            "ex_n_0": PhonemeTimingOverride(note_id="ex_n_0", consonant_scale=1.4, vowel_offset_ms=-15.0),
        },
        retake_regions=[
            AiRetakeRegion(id="rtk_init", start_tick=480, end_tick=1440, target="pitch", seed=7, take_index=1),
        ],
        active_seed=3,
    )


def _make_project_with_params(params: TrackParams | None) -> Any:
    proj = create_empty_project()
    proj.name = "Expr_Test_Song"
    proj.tempos = _sample_tempos()
    proj.rules = VocalRulesConfig(lyric_language="ja", target_engine=EngineType.V4)
    proj.tracks[0].notes = _sample_notes()
    proj.tracks[0].params = params
    return proj


def test_expression_and_retake_auth_and_validation_guardrails():
    notes_json = [n.model_dump() for n in _sample_notes()]
    tempos_json = [t.model_dump() for t in _sample_tempos()]

    # 1. Missing session token returns 403 on all expression and audio render endpoints
    assert (
        client.post(
            "/api/audio/expression-curves",
            json={"engine": "voicevox", "notes": notes_json, "tempos": tempos_json},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/audio/ai-retake",
            json={
                "bank_id": "qixuan",
                "notes": notes_json,
                "tempos": tempos_json,
                "start_tick": 480,
                "end_tick": 1440,
                "target": "pitch",
                "seed": 1,
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/audio/render-ai",
            json={"notes": notes_json, "tempos": tempos_json},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/audio/render-diffsinger",
            json={"bank_id": "qixuan", "notes": notes_json, "tempos": tempos_json},
        ).status_code
        == 403
    )

    # 2. Invalid engine, missing/malicious bank_id, invalid ranges
    assert (
        client.post(
            "/api/audio/expression-curves",
            headers=AUTH_HEADERS,
            json={"engine": "unknown_engine", "notes": notes_json},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/audio/expression-curves",
            headers=AUTH_HEADERS,
            json={"engine": "diffsinger", "notes": notes_json},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/audio/expression-curves",
            headers=AUTH_HEADERS,
            json={"engine": "diffsinger", "bank_id": "../escape", "notes": notes_json},
        ).status_code
        == 400
    )

    # 3. AI Retake invalid tick intervals (end <= start) -> 400, seed=0 -> 422, bad bank_id -> 400
    for s_tick, e_tick in ((960, 960), (1440, 480)):
        assert (
            client.post(
                "/api/audio/ai-retake",
                headers=AUTH_HEADERS,
                json={
                    "bank_id": "qixuan",
                    "notes": notes_json,
                    "tempos": tempos_json,
                    "start_tick": s_tick,
                    "end_tick": e_tick,
                    "target": "pitch",
                    "seed": 1,
                },
            ).status_code
            == 400
        )

    assert (
        client.post(
            "/api/audio/ai-retake",
            headers=AUTH_HEADERS,
            json={
                "bank_id": "qixuan",
                "notes": notes_json,
                "tempos": tempos_json,
                "start_tick": 480,
                "end_tick": 960,
                "seed": 0,
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/audio/ai-retake",
            headers=AUTH_HEADERS,
            json={
                "bank_id": "BAD_UPPER",
                "notes": notes_json,
                "tempos": tempos_json,
                "start_tick": 480,
                "end_tick": 960,
                "seed": 1,
            },
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/audio/ai-retake",
            headers=AUTH_HEADERS,
            json={
                "bank_id": "qixuan",
                "notes": [],
                "tempos": tempos_json,
                "start_tick": 480,
                "end_tick": 960,
                "seed": 1,
            },
        ).status_code
        == 400
    )

    # 4. Excessive note count (> 600) and excessive curve point count (> 8000) -> 422
    too_many_notes = [
        {"id": f"n_{i}", "start_pos": i * 240, "length": 240, "key_number": 64, "lyric": "あ"}
        for i in range(601)
    ]
    assert (
        client.post(
            "/api/audio/expression-curves",
            headers=AUTH_HEADERS,
            json={"engine": "voicevox", "notes": too_many_notes},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/audio/ai-retake",
            headers=AUTH_HEADERS,
            json={
                "bank_id": "qixuan",
                "notes": too_many_notes,
                "start_tick": 0,
                "end_tick": 960,
                "seed": 2,
            },
        ).status_code
        == 422
    )

    too_many_curve_pts = [{"tick": i, "value": 10.0} for i in range(8001)]
    assert (
        client.post(
            "/api/audio/expression-curves",
            headers=AUTH_HEADERS,
            json={
                "engine": "voicevox",
                "notes": notes_json,
                "params": {"curves": {"pitch_dev": too_many_curve_pts}},
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/audio/ai-retake",
            headers=AUTH_HEADERS,
            json={
                "bank_id": "qixuan",
                "notes": notes_json,
                "start_tick": 480,
                "end_tick": 1440,
                "seed": 1,
                "params": {"curves": {"pitch_dev": too_many_curve_pts}},
            },
        ).status_code
        == 422
    )


def test_expression_curves_diffsinger_mock_and_ai_retake_region_merging(monkeypatch):
    notes_json = [n.model_dump() for n in _sample_notes()]
    tempos_json = [t.model_dump() for t in _sample_tempos()]
    captured_calls: list[dict[str, Any]] = []

    def _fake_predict(
        bank_id,
        notes,
        tempos,
        *,
        speaker=None,
        language="ja",
        ticks_per_beat=480,
        params=None,
    ) -> dict[str, Any]:
        captured_calls.append(
            {
                "bank_id": bank_id,
                "speaker": speaker,
                "language": language,
                "ticks_per_beat": ticks_per_beat,
                "note_count": len(notes),
                "params": params,
            }
        )
        return {
            "sample_step_ticks": 15,
            "start_tick": 480,
            "end_tick": 2400,
            "base_pitch_cents": [[480, 6400.0], [960, 6700.0]],
            "final_pitch_cents": [[480, 6400.0], [960, 6950.0]],
            "base_variance": {"tension": [[480, 0.0], [960, 0.2]]},
            "capabilities": {
                "native_channels": ["pitch_dev", "pitch_abs", "tension", "breathiness"],
                "dsp_channels": ["growl", "dynamics"],
                "speakers": ["default"],
                "supports_retake": True,
                "supports_phoneme_timing": True,
            },
        }

    monkeypatch.setattr(diffsinger_engine, "predict_expression_curves", _fake_predict)

    # 1. /api/audio/expression-curves passes params cleanly to diffsinger_engine
    rich_params = _make_rich_track_params()
    r_expr = client.post(
        "/api/audio/expression-curves",
        headers=AUTH_HEADERS,
        json={
            "engine": "diffsinger",
            "bank_id": "chiaki",
            "speaker": "default",
            "language": "ja",
            "notes": notes_json,
            "tempos": tempos_json,
            "ticks_per_beat": 480,
            "params": rich_params.model_dump(),
        },
    )
    assert r_expr.status_code == 200
    body = r_expr.json()
    assert body["sample_step_ticks"] == 15
    assert body["capabilities"]["supports_retake"] is True
    assert captured_calls[-1]["bank_id"] == "chiaki"
    assert captured_calls[-1]["params"] is not None
    assert len(captured_calls[-1]["params"].pitch_points) == 3

    # 2. /api/audio/ai-retake overwrites same (start_tick, end_tick, target) and preserves other targets/intervals
    existing_params = TrackParams(
        retake_regions=[
            AiRetakeRegion(id="rtk_a", start_tick=480, end_tick=960, target="pitch", seed=2, take_index=1),
            AiRetakeRegion(id="rtk_b", start_tick=1440, end_tick=1920, target="variance", seed=5, take_index=2),
        ]
    )
    r_retake_same = client.post(
        "/api/audio/ai-retake",
        headers=AUTH_HEADERS,
        json={
            "bank_id": "chiaki",
            "language": "ja",
            "notes": notes_json,
            "tempos": tempos_json,
            "params": existing_params.model_dump(),
            "start_tick": 480,
            "end_tick": 960,
            "target": "pitch",
            "seed": 11,
        },
    )
    assert r_retake_same.status_code == 200
    retake_body = r_retake_same.json()
    applied = retake_body["applied_region"]
    assert applied["id"] == "rtk_a"
    assert applied["start_tick"] == 480
    assert applied["end_tick"] == 960
    assert applied["target"] == "pitch"
    assert applied["seed"] == 11
    assert applied["take_index"] == 2

    passed_regions = captured_calls[-1]["params"].retake_regions
    assert len(passed_regions) == 2
    assert passed_regions[0].seed == 11
    assert passed_regions[1].id == "rtk_b"

    # 2b. Same [start_tick, end_tick] with a DIFFERENT target ('variance') coexists alongside 'pitch'
    r_retake_diff_target = client.post(
        "/api/audio/ai-retake",
        headers=AUTH_HEADERS,
        json={
            "bank_id": "chiaki",
            "language": "ja",
            "notes": notes_json,
            "tempos": tempos_json,
            "params": existing_params.model_dump(),
            "start_tick": 480,
            "end_tick": 960,
            "target": "variance",
            "seed": 17,
        },
    )
    assert r_retake_diff_target.status_code == 200
    applied_var = r_retake_diff_target.json()["applied_region"]
    assert applied_var["id"] != "rtk_a"
    assert applied_var["target"] == "variance"
    assert applied_var["seed"] == 17
    assert applied_var["take_index"] == 0
    coexisting_regions = captured_calls[-1]["params"].retake_regions
    assert len(coexisting_regions) == 3
    assert {(r.start_tick, r.end_tick, r.target) for r in coexisting_regions} == {
        (480, 960, "pitch"),
        (480, 960, "variance"),
        (1440, 1920, "variance"),
    }

    # 3. Merging a new interval when already at 64 regions caps total count at <= 64
    full_regions = [
        AiRetakeRegion(id=f"r_{i}", start_tick=i * 100, end_tick=i * 100 + 50, target="pitch", seed=i + 1, take_index=1)
        for i in range(64)
    ]
    r_retake_cap = client.post(
        "/api/audio/ai-retake",
        headers=AUTH_HEADERS,
        json={
            "bank_id": "chiaki",
            "language": "ja",
            "notes": notes_json,
            "tempos": tempos_json,
            "params": TrackParams(retake_regions=full_regions).model_dump(),
            "start_tick": 9000,
            "end_tick": 9600,
            "target": "pitch",
            "seed": 99,
        },
    )
    assert r_retake_cap.status_code == 200
    assert r_retake_cap.json()["applied_region"]["take_index"] == 0
    capped_regions = captured_calls[-1]["params"].retake_regions
    assert len(capped_regions) == 64
    assert capped_regions[-1].start_tick == 9000
    assert capped_regions[-1].seed == 99
    assert capped_regions[-1].take_index == 0
    assert capped_regions[0].id == "r_1"


def test_render_diffsinger_alias_passes_params(monkeypatch):
    notes_json = [n.model_dump() for n in _sample_notes()]
    tempos_json = [t.model_dump() for t in _sample_tempos()]
    received: list[dict[str, Any]] = []

    def _fake_ds_render(
        bank_id,
        notes,
        tempos,
        *,
        speaker=None,
        language="ja",
        ticks_per_beat=480,
        fast_preview=False,
        params=None,
    ) -> bytes:
        received.append({"bank_id": bank_id, "params": params})
        return b"RIFF\x24\x00\x00\x00WAVEfmt "

    monkeypatch.setattr(diffsinger_engine, "render_notes_to_wav", _fake_ds_render)
    rich_params = _make_rich_track_params().model_dump()

    for url in ("/api/audio/render-diffsinger", "/api/voicebank/diffsinger/render"):
        res = client.post(
            url,
            headers=AUTH_HEADERS,
            json={
                "bank_id": "chiaki",
                "language": "ja",
                "notes": notes_json,
                "tempos": tempos_json,
                "params": rich_params,
            },
        )
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("audio/wav")
        assert res.content.startswith(b"RIFF")
        assert received[-1]["params"] is not None
        assert received[-1]["params"].active_seed == 3


def test_voicevox_expression_curves_and_render_ai_with_params():
    notes_json = [n.model_dump() for n in _sample_notes()]
    tempos_json = [t.model_dump() for t in _sample_tempos()]
    params_payload = TrackParams(
        pitch_mode="offset",
        curves={
            "pitch_dev": [
                CurvePoint(tick=480, value=0.0),
                CurvePoint(tick=960, value=200.0),
                CurvePoint(tick=1920, value=0.0),
            ],
            "vibrato_depth": [
                CurvePoint(tick=960, value=50.0),
                CurvePoint(tick=1920, value=50.0),
            ],
            "dynamics": [
                CurvePoint(tick=480, value=3.0),
                CurvePoint(tick=1920, value=-3.0),
            ],
            "growl": [
                CurvePoint(tick=960, value=0.35),
                CurvePoint(tick=1920, value=0.0),
            ],
        },
    ).model_dump()

    assert embedded_singer.ensure_loaded(), "Embedded VOICEVOX runtime must be available in test environment"

    r_curves = client.post(
        "/api/audio/expression-curves",
        headers=AUTH_HEADERS,
        json={
            "engine": "voicevox",
            "notes": notes_json,
            "tempos": tempos_json,
            "ticks_per_beat": 480,
            "params": params_payload,
        },
    )
    assert r_curves.status_code == 200
    c_body = r_curves.json()
    assert len(c_body["base_pitch_cents"]) > 0
    assert len(c_body["final_pitch_cents"]) > 0
    assert "pitch_dev" in c_body["capabilities"]["native_channels"]
    assert "growl" in c_body["capabilities"]["dsp_channels"]

    for url in ("/api/audio/render-ai", "/api/voicebank/builtin/render"):
        r_wav = client.post(
            url,
            headers=AUTH_HEADERS,
            json={
                "notes": notes_json,
                "tempos": tempos_json,
                "ticks_per_beat": 480,
                "params": params_payload,
            },
        )
        assert r_wav.status_code == 200
        assert r_wav.headers["content-type"].startswith("audio/wav")
        assert r_wav.content[:4] == b"RIFF"
        assert r_wav.content[8:12] == b"WAVE"
        assert len(r_wav.content) > 4000


def test_project_save_load_autosave_preserve_track_params(tmp_path: Path, monkeypatch):
    from app.api import routes as api_routes

    clear_authorized_paths()
    monkeypatch.setattr(api_routes, "get_session_data_dir", lambda: tmp_path / "session")
    (tmp_path / "session").mkdir(parents=True, exist_ok=True)

    proj = _make_project_with_params(_make_rich_track_params())
    proj_dict = proj.model_dump()

    # 1. Save .utatan locally and reopen via /api/project/open-path
    utatan_path = tmp_path / "curves_song.utatan"
    authorize_save_path(str(utatan_path))
    r_save = client.post(
        "/api/project/save-utatan",
        headers=AUTH_HEADERS,
        json={"project": proj_dict, "output_path": str(utatan_path)},
    )
    assert r_save.status_code == 200

    authorize_open_path(str(utatan_path), allow_in_place_save=True)
    r_open = client.post(
        "/api/project/open-path",
        headers=AUTH_HEADERS,
        json={"file_path": str(utatan_path)},
    )
    assert r_open.status_code == 200
    reopened_params = r_open.json()["tracks"][0]["params"]
    assert reopened_params["pitch_mode"] == "offset"
    assert len(reopened_params["pitch_points"]) == 3
    assert reopened_params["pitch_points"][1]["value"] == 250.0
    assert reopened_params["curves"]["growl"][1]["value"] == 0.45
    assert reopened_params["morph_target_speaker"] == "alt_voice"
    assert reopened_params["phoneme_overrides"]["ex_n_0"]["consonant_scale"] == 1.4
    assert reopened_params["retake_regions"][0]["seed"] == 7
    assert reopened_params["active_seed"] == 3

    # 2. Autosave round-trip preserves full TrackParams
    assert client.post("/api/session/autosave", headers=AUTH_HEADERS, json=proj_dict).status_code == 200
    r_auto = client.get("/api/session/autosave", headers=AUTH_HEADERS)
    assert r_auto.status_code == 200
    auto_params = r_auto.json()["project"]["tracks"][0]["params"]
    assert auto_params == reopened_params

    # 3. Draft download + upload import round-trip preserves full TrackParams
    r_draft = client.post("/api/project/save-draft", headers=AUTH_HEADERS, json=proj_dict)
    assert r_draft.status_code == 200
    r_imp = client.post(
        "/api/project/import",
        headers=AUTH_HEADERS,
        files={"file": ("curves.utatan", r_draft.content, "application/json")},
    )
    assert r_imp.status_code == 200
    assert r_imp.json()["tracks"][0]["params"] == reopened_params
    clear_authorized_paths()


def _sample_curve_near(points: list[CurvePoint], target_tick: int) -> float:
    nearest = min(points, key=lambda p: abs(p.tick - target_tick))
    return float(nearest.value)


def test_libresvip_export_import_roundtrip_with_track_params():
    proj = _make_project_with_params(_make_rich_track_params())

    # 1. SynthV (.svp) round-trip preserves pitch + dynamics + breathiness + gender + tension
    svp_bytes, svp_name = export_project_to_bytes(proj, EngineType.SYNTHV)
    svp_raw = json.loads(svp_bytes.rstrip(b"\x00").decode("utf-8"))
    svp_params_json = svp_raw["tracks"][0]["mainGroup"]["parameters"]
    assert len(svp_params_json["pitchDelta"]["points"]) > 0
    assert len(svp_params_json["loudness"]["points"]) > 0
    assert len(svp_params_json["breathiness"]["points"]) > 0
    assert len(svp_params_json["gender"]["points"]) > 0
    assert len(svp_params_json["tension"]["points"]) > 0

    re_svp = import_project_from_bytes(svp_name, svp_bytes)
    svp_p = re_svp.tracks[0].params
    assert svp_p is not None
    for ch in ("pitch_dev", "dynamics", "breathiness", "gender", "tension"):
        assert ch in svp_p.curves and len(svp_p.curves[ch]) > 0
        assert len(svp_p.curves[ch]) <= _MAX_IMPORT_CURVE_POINTS
    assert _sample_curve_near(svp_p.curves["pitch_dev"], 960) > 150.0
    assert abs(_sample_curve_near(svp_p.curves["dynamics"], 960) - 6.0) < 0.8
    assert abs(_sample_curve_near(svp_p.curves["breathiness"], 1080) - 0.6) < 0.1
    assert abs(_sample_curve_near(svp_p.curves["gender"], 1080) - (-0.5)) < 0.1
    assert abs(_sample_curve_near(svp_p.curves["tension"], 1080) - 0.7) < 0.1

    # 2. OpenUtau (.ustx) round-trip preserves pitch deviation curve
    ustx_bytes, ustx_name = export_project_to_bytes(proj, EngineType.OPENUTAU)
    assert b"pitd" in ustx_bytes
    re_ustx = import_project_from_bytes(ustx_name, ustx_bytes)
    ustx_p = re_ustx.tracks[0].params
    assert ustx_p is not None
    assert "pitch_dev" in ustx_p.curves and len(ustx_p.curves["pitch_dev"]) > 0
    assert len(ustx_p.curves["pitch_dev"]) <= _MAX_IMPORT_CURVE_POINTS
    assert _sample_curve_near(ustx_p.curves["pitch_dev"], 960) > 150.0

    # 3. VOCALOID 4 (.vsqx) export + native VSQX import round-trip preserves all 5 curves
    vsqx_bytes, vsqx_name = export_project_to_bytes(proj, EngineType.V4)
    vsqx_xml = vsqx_bytes.decode("utf-8")
    assert '<v id="P">' in vsqx_xml
    assert '<v id="D">' in vsqx_xml
    assert '<v id="B">' in vsqx_xml
    assert '<v id="G">' in vsqx_xml
    assert '<v id="R">' in vsqx_xml

    re_vsqx = import_project_from_bytes(vsqx_name, vsqx_bytes)
    vsqx_p = re_vsqx.tracks[0].params
    assert vsqx_p is not None
    for ch in ("pitch_dev", "dynamics", "breathiness", "gender", "tension"):
        assert ch in vsqx_p.curves and len(vsqx_p.curves[ch]) > 0
        assert len(vsqx_p.curves[ch]) <= _MAX_IMPORT_CURVE_POINTS
    assert _sample_curve_near(vsqx_p.curves["pitch_dev"], 960) > 150.0
    assert abs(_sample_curve_near(vsqx_p.curves["dynamics"], 960) - 6.0) < 1.0
    assert abs(_sample_curve_near(vsqx_p.curves["breathiness"], 1080) - 0.6) < 0.1
    assert abs(_sample_curve_near(vsqx_p.curves["gender"], 1080) - (-0.5)) < 0.1
    assert abs(_sample_curve_near(vsqx_p.curves["tension"], 1080) - 0.7) < 0.1

    # 4. VOCALOID 6 (.vpr) and ACE Studio (.acep) round-trip cleanly without error
    for eng in (EngineType.V6, EngineType.ACE):
        raw_blob, fname = export_project_to_bytes(proj, eng)
        re_eng = import_project_from_bytes(fname, raw_blob)
        assert re_eng.tracks[0].params is not None
        assert "pitch_dev" in re_eng.tracks[0].params.curves
        assert len(re_eng.tracks[0].params.curves["pitch_dev"]) <= _MAX_IMPORT_CURVE_POINTS

    # 5. Absolute pitch mode export -> .svp -> re-import reflects target absolute pitch
    abs_proj = _make_project_with_params(
        TrackParams(
            pitch_mode="absolute",
            curves={
                "pitch_abs": [
                    CurvePoint(tick=480, value=6600.0),
                    CurvePoint(tick=960, value=7000.0),
                    CurvePoint(tick=1440, value=7200.0),
                ]
            },
        )
    )
    abs_svp_bytes, abs_svp_name = export_project_to_bytes(abs_proj, EngineType.SYNTHV)
    re_abs = import_project_from_bytes(abs_svp_name, abs_svp_bytes)
    assert re_abs.tracks[0].params is not None
    # At tick 720, note is key 64 (6400c), absolute curve is ~6800c -> dev ~ +400c
    assert _sample_curve_near(re_abs.tracks[0].params.curves["pitch_dev"], 720) > 250.0


def test_import_downsample_caps_oversized_curves_and_legacy_zero_regression():
    # 1. Oversized VSQX with 10,000 <cc> dynamics events is safely capped to <= 4000 points on import
    cc_xml = "\n".join(
        f"      <cc><t>{i * 5}</t><v id=\"D\">{64 + (i % 50)}</v></cc>"
        for i in range(10_000)
    )
    dense_vsqx = f"""<?xml version="1.0" encoding="UTF-8"?>
<vsq4>
  <masterTrack>
    <resolution>480</resolution>
    <preMeasure>1</preMeasure>
    <timeSig><m>0</m><nu>4</nu><de>4</de></timeSig>
    <tempo><t>0</t><v>12000</v></tempo>
  </masterTrack>
  <vsTrack>
    <tNo>0</tNo>
    <name><![CDATA[Dense]]></name>
    <vsPart>
      <t>1920</t><playTime>60000</playTime>
{cc_xml}
      <note><t>0</t><dur>480</dur><n>64</n><v>80</v><y><![CDATA[あ]]></y><p><![CDATA[a]]></p></note>
    </vsPart>
  </vsTrack>
</vsq4>
""".encode("utf-8")
    loaded_dense = import_project_from_bytes("dense.vsqx", dense_vsqx)
    assert loaded_dense.tracks[0].params is not None
    dyn_pts = loaded_dense.tracks[0].params.curves["dynamics"]
    assert 0 < len(dyn_pts) <= _MAX_IMPORT_CURVE_POINTS

    # 1b. Malformed non-finite <cc> values and huge ticks are ignored safely without crashing
    malformed_vsqx = b"""<?xml version="1.0" encoding="UTF-8"?>
<vsq4>
  <masterTrack>
    <resolution>480</resolution>
    <preMeasure>1</preMeasure>
    <timeSig><m>0</m><nu>4</nu><de>4</de></timeSig>
    <tempo><t>0</t><v>12000</v></tempo>
  </masterTrack>
  <vsTrack>
    <tNo>0</tNo>
    <name><![CDATA[Malformed]]></name>
    <vsPart>
      <t>1920</t><playTime>3840</playTime>
      <cc><t>480</t><v id="D">inf</v></cc>
      <cc><t>500</t><v id="D">NaN</v></cc>
      <cc><t>9999999999</t><v id="D">120</v></cc>
      <note><t>0</t><dur>480</dur><n>64</n><v>80</v><y><![CDATA[\xe3\x81\x82]]></y><p><![CDATA[a]]></p></note>
    </vsPart>
  </vsTrack>
</vsq4>
"""
    loaded_malformed = import_project_from_bytes("malformed.vsqx", malformed_vsqx)
    assert loaded_malformed.tracks[0].params is not None
    assert loaded_malformed.tracks[0].params.curves["dynamics"][0].tick == 1_000_000_000

    # 1c. Huge note ticks on export are clamped so all SvipPoint.x stay strictly below _SVIP_END_X
    from app.adapters.format_hub import _SVIP_END_X, _build_svip_edited_params

    extreme_proj = _make_project_with_params(
        TrackParams(
            pitch_mode="offset",
            curves={"pitch_dev": [CurvePoint(tick=0, value=100.0), CurvePoint(tick=1_000_000_000, value=150.0)]},
        )
    )
    extreme_proj.tracks[0].notes = [
        NoteItem(id="huge_n", start_pos=1_073_740_000, length=5000, key_number=64, lyric="あ"),
        NoteItem(id="normal_n", start_pos=480, length=480, key_number=67, lyric="い"),
    ]
    svip_ep = _build_svip_edited_params(extreme_proj.tracks[0], extreme_proj.tempos, 480, 1920)
    assert svip_ep is not None
    non_sentinel_xs = [pt.x for pt in svip_ep.pitch.points.root if pt.x != _SVIP_END_X]
    assert all(x < _SVIP_END_X for x in non_sentinel_xs)

    # 2. Legacy .utatan without 'params' key imports cleanly with params=None
    plain_proj = _make_project_with_params(None)
    legacy_dict = plain_proj.model_dump()
    legacy_dict["tracks"][0].pop("params", None)
    loaded_legacy = import_project_from_bytes(
        "legacy.utatan",
        json.dumps(legacy_dict).encode("utf-8"),
    )
    assert loaded_legacy.tracks[0].params is None

    # 3. Projects with params=None or all-neutral TrackParams export cleanly with zero dirty curves
    for empty_params in (None, TrackParams()):
        clean_proj = _make_project_with_params(empty_params)
        for eng in (EngineType.SYNTHV, EngineType.OPENUTAU, EngineType.V4, EngineType.V6):
            blob, fname = export_project_to_bytes(clean_proj, eng)
            if eng == EngineType.SYNTHV:
                svp_obj = json.loads(blob.rstrip(b"\x00").decode("utf-8"))
                assert svp_obj["tracks"][0]["mainGroup"]["parameters"]["pitchDelta"]["points"] == []
                assert svp_obj["tracks"][0]["mainGroup"]["parameters"]["loudness"]["points"] == []
            elif eng == EngineType.OPENUTAU:
                assert b"pitd" not in blob
            elif eng == EngineType.V4:
                assert b"<cc>" not in blob
            re_clean = import_project_from_bytes(fname, blob)
            assert re_clean.tracks[0].params is None, f"Unexpected dirty params on unedited {eng.value} roundtrip"
