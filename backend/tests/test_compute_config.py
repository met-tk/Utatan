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


def test_gpu_worker_single_thread_and_reentrancy() -> None:
    import concurrent.futures
    import threading

    from app.audio.compute_config import gpu_worker

    def probe() -> tuple[int, int]:
        outer_id = threading.get_ident()
        inner_id = gpu_worker.submit(threading.get_ident)
        return outer_id, inner_id

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(lambda _: gpu_worker.submit(probe), range(12)))

    worker_id = gpu_worker.worker_thread_ident
    assert worker_id is not None
    assert all(outer == worker_id and inner == worker_id for outer, inner in results)


def test_remote_gpu_session_runtime_fallback_to_cpu(monkeypatch, tmp_path) -> None:
    from app.audio import diffsinger_engine as ds_mod
    from app.audio.compute_config import gpu_worker

    fake_model = tmp_path / "broken_dml.onnx"
    fake_model.write_bytes(b"fake")
    resolved_key = str(fake_model.resolve())

    class _FailingGpuSess:
        def run(self, out_names, feed, run_options=None):
            raise UnicodeDecodeError("utf-8", b"\xb2", 0, 1, "invalid start byte")

    class _GoodCpuSess:
        def __init__(self) -> None:
            self.calls = 0

        def run(self, out_names, feed, run_options=None):
            self.calls += 1
            return ["ok_cpu"]

        def get_providers(self):
            return ["CPUExecutionProvider"]

    cpu_sess = _GoodCpuSess()
    created_cpu: list[tuple[str, int]] = []

    def _fake_create_cpu(path, threads):
        created_cpu.append((str(path), int(threads)))
        return cpu_sess

    hid = 999991
    monkeypatch.setattr(ds_mod, "_create_cpu_ort_session", _fake_create_cpu)
    gpu_worker.submit(lambda: ds_mod._GPU_SESSIONS.__setitem__(hid, _FailingGpuSess()))

    try:
        proxy = ds_mod._RemoteGpuOrtSession(
            hid=hid,
            providers=["DmlExecutionProvider", "CPUExecutionProvider"],
            inputs=[],
            outputs=[],
            model_path=fake_model,
            cpu_threads=4,
        )
        assert proxy.run(["out"], {}) == ["ok_cpu"]
        assert proxy.run(["out"], {}) == ["ok_cpu"]
        assert cpu_sess.calls == 2
        assert len(created_cpu) == 1
        assert proxy.get_providers() == ["CPUExecutionProvider"]
        with ds_mod._GPU_FALLBACK_LOCK:
            assert resolved_key in ds_mod._GPU_FALLBACK_PATHS
        assert gpu_worker.submit(lambda: hid in ds_mod._GPU_SESSIONS) is False
    finally:
        gpu_worker.submit(lambda: ds_mod._GPU_SESSIONS.pop(hid, None))
        with ds_mod._GPU_FALLBACK_LOCK:
            ds_mod._GPU_FALLBACK_PATHS.discard(resolved_key)


def test_dml_sentinel_onnx_valid_and_multi_session_teardown_no_crash(tmp_path) -> None:
    import gc

    import numpy as np
    import onnxruntime as ort

    from app.audio import diffsinger_engine as ds_mod
    from app.audio.compute_config import gpu_worker

    # 1. Pure-memory 65-byte Identity ONNX model loads and runs cleanly
    assert len(ds_mod._DML_SENTINEL_ONNX_BYTES) == 65
    cpu_sentinel = ort.InferenceSession(
        ds_mod._DML_SENTINEL_ONNX_BYTES,
        providers=["CPUExecutionProvider"],
    )
    out = cpu_sentinel.run(None, {"x": np.array([1.5], dtype=np.float32)})
    np.testing.assert_allclose(out[0], np.array([1.5], dtype=np.float32))
    del cpu_sentinel

    if "DmlExecutionProvider" not in ort.get_available_providers():
        return

    # 2. Destroying the most recently created DML session must not crash older live sessions
    m1 = tmp_path / "m1.onnx"
    m2 = tmp_path / "m2.onnx"
    m1.write_bytes(ds_mod._DML_SENTINEL_ONNX_BYTES)
    m2.write_bytes(ds_mod._DML_SENTINEL_ONNX_BYTES)

    diffsinger_engine.clear_caches()
    gc.collect()

    s1 = ds_mod._create_ort_session(m1)
    s2 = ds_mod._create_ort_session(m2)
    try:
        feed = {"x": np.array([2.25], dtype=np.float32)}
        assert np.allclose(s1.run(None, feed)[0], np.array([2.25], dtype=np.float32))
        assert np.allclose(s2.run(None, feed)[0], np.array([2.25], dtype=np.float32))

        # Destroy the newest session s2 and force GC, then keep running older s1
        s2_fin = s2._finalizer
        del s2
        if s2_fin.alive:
            s2_fin()
        gc.collect()
        gpu_worker.submit(lambda: None)

        for _ in range(3):
            res = s1.run(None, feed)
            np.testing.assert_allclose(res[0], np.array([2.25], dtype=np.float32))
    finally:
        s1_fin = s1._finalizer
        del s1
        if s1_fin.alive:
            s1_fin()
        gc.collect()
        gpu_worker.submit(lambda: None)

    assert gpu_worker.submit(lambda: len(ds_mod._GPU_SESSIONS)) == 0
    assert gpu_worker.submit(lambda: ds_mod._DML_SENTINEL_SESSION is None) is True


def test_diffsinger_concurrent_bank_load_deduplication(monkeypatch, tmp_path) -> None:
    import concurrent.futures
    import threading
    import time

    from app.audio import diffsinger_engine as ds_mod

    bank_dir = tmp_path / "dedup_bank"
    bank_dir.mkdir()
    acoustic = bank_dir / "acoustic.onnx"
    acoustic.write_bytes(ds_mod._DML_SENTINEL_ONNX_BYTES)

    cfg = ds_mod.DiffSingerBankConfig(
        bank_id="dedup_bank",
        root_dir=bank_dir,
        acoustic_path=acoustic,
        mtime_sig=("1",),
    )

    monkeypatch.setattr(
        ds_mod.voicebank_manager,
        "get_installed_bank_dir",
        lambda bid: bank_dir if bid == "dedup_bank" else None,
    )
    monkeypatch.setattr(ds_mod, "parse_bank_config", lambda d, bid: cfg)
    monkeypatch.setattr(ds_mod, "_is_cached_bank_fresh", lambda c, d: True)

    call_count = 0
    count_lock = threading.Lock()

    def _slow_create(path):
        nonlocal call_count
        time.sleep(0.05)
        with count_lock:
            call_count += 1
        return object()

    monkeypatch.setattr(ds_mod, "_create_ort_session", _slow_create)
    eng = ds_mod.DiffSingerEngine()

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(lambda _: eng._get_or_load_bank("dedup_bank"), range(6)))

    assert call_count == 1
    assert len({id(loaded) for loaded, _ in results}) == 1
