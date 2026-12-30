"""Tests for shared GPU/CPU audio compute config, API endpoints, and live engine switching."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.audio.compute_config import (
    MAX_CPU_THREADS,
    apply_preferences_compute_config,
    get_compute_config,
    normalize_cpu_threads,
    normalize_render_device,
    set_compute_config,
)
from app.audio.diffsinger_engine import diffsinger_engine
from app.audio.embedded_singer import embedded_singer
from app.core.security import SESSION_TOKEN
from app.main import app

client = TestClient(app)
AUTH_HEADERS = {"X-Utatan-Token": SESSION_TOKEN}


def test_compute_config_normalization_and_preferences() -> None:
    assert normalize_render_device("GPU") == "gpu"
    assert normalize_render_device("cpu") == "cpu"
    assert normalize_render_device("unknown") == "auto"
    assert normalize_render_device(None) == "auto"

    assert normalize_cpu_threads(0) == 0
    assert normalize_cpu_threads(-5) == 0
    assert normalize_cpu_threads(999) == MAX_CPU_THREADS
    assert normalize_cpu_threads(True) == 0
    assert normalize_cpu_threads("bad") == 0

    try:
        changed = apply_preferences_compute_config(
            {"renderDevice": "cpu", "renderCpuThreads": 2}
        )
        assert changed is True
        cfg = get_compute_config()
        assert cfg["mode"] == "cpu"
        assert cfg["cpu_threads"] == 2
        assert cfg["effective_cpu_threads"] == 2

        # Unrelated preferences leave compute config unchanged
        assert apply_preferences_compute_config({"theme": "obsidian"}) is False
        assert get_compute_config()["mode"] == "cpu"
    finally:
        set_compute_config(mode="auto", cpu_threads=0)


def test_audio_compute_api_switching_gpu_and_cpu() -> None:
    # Ensure embedded VOICEVOX loads on DirectML runtime so switching exercises real rebuilds
    loaded = embedded_singer.ensure_loaded()
    assert loaded is True

    try:
        # 1. GET initial status
        r_init = client.get("/api/audio/compute", headers=AUTH_HEADERS)
        assert r_init.status_code == 200
        init_data = r_init.json()
        assert "diffsinger" in init_data
        assert "voicevox" in init_data
        assert init_data["diffsinger"]["onnx_ready"] is True
        assert "DmlExecutionProvider" in init_data["diffsinger"]["onnx_providers"]
        assert init_data["voicevox"]["supported_devices"]["dml"] is True

        # 2. Switch to CPU with 4 threads
        r_cpu = client.post(
            "/api/audio/compute",
            headers=AUTH_HEADERS,
            json={"mode": "cpu", "cpu_threads": 4},
        )
        assert r_cpu.status_code == 200
        cpu_data = r_cpu.json()
        assert cpu_data["mode"] == "cpu"
        assert cpu_data["cpu_threads"] == 4
        assert cpu_data["effective_cpu_threads"] == 4
        assert cpu_data["diffsinger"]["active_device"] == "cpu"
        assert cpu_data["diffsinger"]["active_provider"] == "CPUExecutionProvider"
        assert cpu_data["voicevox"]["is_gpu_mode"] is False
        assert cpu_data["voicevox"]["acceleration_mode"] == "cpu"
        assert cpu_data["voicevox"]["cpu_threads"] == 4

        # 3. Switch to GPU explicitly
        r_gpu = client.post(
            "/api/audio/compute",
            headers=AUTH_HEADERS,
            json={"mode": "gpu", "cpu_threads": 0},
        )
        assert r_gpu.status_code == 200
        gpu_data = r_gpu.json()
        assert gpu_data["mode"] == "gpu"
        assert gpu_data["cpu_threads"] == 0
        assert gpu_data["diffsinger"]["active_device"] == "gpu"
        assert gpu_data["diffsinger"]["active_provider"] == "DmlExecutionProvider"
        assert gpu_data["voicevox"]["is_gpu_mode"] is True
        assert gpu_data["voicevox"]["acceleration_mode"] == "gpu"

        # 4. Switch back to auto (GPU preferred)
        r_auto = client.post(
            "/api/audio/compute",
            headers=AUTH_HEADERS,
            json={"mode": "auto", "cpu_threads": 0},
        )
        assert r_auto.status_code == 200
        auto_data = r_auto.json()
        assert auto_data["mode"] == "auto"
        assert auto_data["diffsinger"]["active_device"] == "gpu"
        assert auto_data["diffsinger"]["active_provider"] == "DmlExecutionProvider"
        assert auto_data["voicevox"]["is_gpu_mode"] is True
    finally:
        set_compute_config(mode="auto", cpu_threads=0)
        diffsinger_engine.reconfigure_compute()
        embedded_singer.reconfigure_compute()


def test_audio_compute_api_rejects_invalid_payload() -> None:
    r_bad_mode = client.post(
        "/api/audio/compute",
        headers=AUTH_HEADERS,
        json={"mode": "tpu"},
    )
    assert r_bad_mode.status_code == 422

    r_bad_threads = client.post(
        "/api/audio/compute",
        headers=AUTH_HEADERS,
        json={"cpu_threads": 999},
    )
    assert r_bad_threads.status_code == 422
