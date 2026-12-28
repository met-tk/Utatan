"""Security & functional tests for Utatan dual-channel GitHub auto-updater."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import updater
from app.core.security import SESSION_TOKEN
from app.main import app

client = TestClient(app)
AUTH_HEADERS = {"X-Utatan-Token": SESSION_TOKEN}

SAMPLE_SHA = "a" * 64


def _make_release(version: str = "1.2.0", channel: str = "installed", draft: bool = False, pre: bool = False):
    tag = f"v{version}"
    asset_name = updater.package_name(version, channel)
    return {
        "tag_name": tag,
        "draft": draft,
        "prerelease": pre,
        "html_url": f"{updater.RELEASES_URL}/tag/{tag}",
        "body": "## 更新内容\n- 支持真实钢琴键盘\n\n## SHA-256\nabcd",
        "assets": [
            {
                "name": asset_name,
                "state": "uploaded",
                "size": 1024 * 1024,
                "digest": f"sha256:{SAMPLE_SHA}",
                "browser_download_url": f"{updater.RELEASES_URL}/download/{tag}/{asset_name}",
            }
        ],
    }


def test_select_release_filters_draft_prerelease_and_older_versions():
    releases = [
        _make_release("1.3.0", draft=True),
        _make_release("1.2.5", pre=True),
        _make_release("1.0.0"),
        _make_release("1.2.0"),
    ]
    picked = updater.select_release(releases, current="1.0.0", channel="installed")
    assert picked is not None
    assert picked["version"] == "1.2.0"
    assert picked["sha256"] == SAMPLE_SHA
    assert "SHA-256" not in picked["notes"]
    assert "真实钢琴键盘" in picked["notes"]

    # Same or older version yields None (no downgrade)
    assert updater.select_release(releases, current="1.2.0", channel="installed") is None
    assert updater.select_release(releases, current="2.0.0", channel="installed") is None


def test_select_release_rejects_forged_url_and_missing_digest():
    bad = _make_release("1.2.0")
    bad["assets"][0]["browser_download_url"] = "https://evil.example/Utatan.exe"
    with pytest.raises(ValueError):
        updater.select_release(bad, current="1.0.0", channel="installed")

    no_sha = _make_release("1.2.0")
    del no_sha["assets"][0]["digest"]
    with pytest.raises(ValueError):
        updater.select_release(no_sha, current="1.0.0", channel="installed", checksums=False)


def test_public_ip_filter_blocks_private_and_loopback():
    assert updater._is_public_ip("8.8.8.8") is True
    assert updater._is_public_ip("127.0.0.1") is False
    assert updater._is_public_ip("192.168.1.10") is False
    assert updater._is_public_ip("10.0.0.1") is False
    assert updater._is_public_ip("169.254.169.254") is False


def test_mirror_consensus_requires_two_distinct_apex_domains(monkeypatch):
    rel_a = updater.select_release(_make_release("1.4.0", channel="portable"), current="1.0.0", channel="portable")
    rel_bad = dict(rel_a)
    rel_bad["sha256"] = "b" * 64

    responses = {
        "hk.gh-proxy.org": rel_a,
        "ghproxy.icu": rel_bad,
        "fastfile.asfd.cn": rel_a,
    }
    monkeypatch.setattr(updater, "_corroborate_mirror", lambda host, ch, cur: responses.get(host))
    winner = updater.mirror_consensus(channel="portable", current="1.0.0")
    assert winner is not None
    assert winner["version"] == "1.4.0"
    assert winner["sha256"] == SAMPLE_SHA


def test_mirror_consensus_enforces_builtin_anchor_against_sybil(monkeypatch):
    rel_a = updater.select_release(_make_release("1.5.0", channel="installed"), current="1.0.0", channel="installed")
    assert rel_a is not None

    # 1. Zero built-in mirror responses must fail even if dynamic list would supply 2 agreeing hosts
    dynamic_called = {"flag": False}

    def fake_fetch_bytes(_url: str, _limit: int) -> bytes:
        dynamic_called["flag"] = True
        return (
            b'{"nodes":['
            b'{"category":"universal_proxy","verified":true,"capabilities":["release"],"domain":"m1.alpha-node.example","latency_ms":20},'
            b'{"category":"universal_proxy","verified":true,"capabilities":["release"],"domain":"m2.beta-node.example","latency_ms":30}'
            b']}'
        )

    monkeypatch.setattr(updater, "_fetch_bytes", fake_fetch_bytes)
    monkeypatch.setattr(
        updater,
        "_corroborate_mirror",
        lambda host, ch, cur: rel_a if host.endswith(".example") else (_ for _ in ()).throw(ValueError("offline")),
    )
    with pytest.raises(ValueError):
        updater.mirror_consensus(channel="installed", current="1.0.0")
    assert dynamic_called["flag"] is False

    # 2. One built-in mirror + one distinct dynamic apex mirror succeeds cleanly
    def corrob_hybrid(host: str, ch: str, cur: str):
        if host in ("hk.gh-proxy.org", "m1.alpha-node.example"):
            return rel_a
        raise ValueError("offline")

    monkeypatch.setattr(updater, "_corroborate_mirror", corrob_hybrid)
    winner = updater.mirror_consensus(channel="installed", current="1.0.0")
    assert winner is not None
    assert winner["version"] == "1.5.0"
    assert winner["mirror_bases"] == ["https://hk.gh-proxy.org"]


def test_check_latest_supports_array_manifest_and_rejects_empty_manifest(monkeypatch):
    import json

    valid_array = json.dumps([_make_release("1.0.0", channel="installed")]).encode("utf-8")
    empty_array = b"[]"

    def fail_api_serve_valid(url: str, _limit: int) -> bytes:
        if url == updater.API_URL:
            raise OSError("network blocked")
        return valid_array

    monkeypatch.setattr(updater, "_fetch_bytes", fail_api_serve_valid)
    assert updater.check_latest(channel="installed", current="1.0.0", use_mirrors=False) is None

    def fail_api_serve_empty(url: str, _limit: int) -> bytes:
        if url == updater.API_URL:
            raise OSError("network blocked")
        return empty_array

    monkeypatch.setattr(updater, "_fetch_bytes", fail_api_serve_empty)
    with pytest.raises(ValueError):
        updater.check_latest(channel="installed", current="1.0.0", use_mirrors=False)


def test_validate_portable_zip_security_and_version_check(tmp_path: Path):
    good_zip = tmp_path / "good.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("Utatan/Utatan.exe", b"MZ")
        zf.writestr("Utatan/VERSION", b"1.2.0\n")
        zf.writestr("Utatan/README.md", b"ok")
    entries = updater.validate_portable_zip(good_zip, "1.2.0")
    assert len(entries) == 3

    # Version mismatch rejected
    with pytest.raises(ValueError):
        updater.validate_portable_zip(good_zip, "1.2.1")

    # Path traversal rejected
    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("Utatan/Utatan.exe", b"MZ")
        zf.writestr("Utatan/VERSION", b"1.2.0")
        zf.writestr("Utatan/../escape.dll", b"boom")
    with pytest.raises(ValueError):
        updater.validate_portable_zip(evil_zip, "1.2.0")

    # Windows reserved device name rejected
    con_zip = tmp_path / "con.zip"
    with zipfile.ZipFile(con_zip, "w") as zf:
        zf.writestr("Utatan/Utatan.exe", b"MZ")
        zf.writestr("Utatan/VERSION", b"1.2.0")
        zf.writestr("Utatan/CON.txt", b"boom")
    with pytest.raises(ValueError):
        updater.validate_portable_zip(con_zip, "1.2.0")

    # Protected folders, installed marker, trailing space, and ADS colon rejected
    for bad_name in ("Utatan/data/prefs.json", "Utatan/installed.json", "Utatan/foo /bar.txt", "Utatan/evil:ads.txt"):
        bad_zip = tmp_path / f"bad_{abs(hash(bad_name))}.zip"
        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("Utatan/Utatan.exe", b"MZ")
            zf.writestr("Utatan/VERSION", b"1.2.0")
            zf.writestr(bad_name, b"nope")
        with pytest.raises(ValueError):
            updater.validate_portable_zip(bad_zip, "1.2.0")


def test_update_manager_no_deadlock_on_concurrent_check_and_download(monkeypatch):
    mgr = updater.UpdateManager()
    mgr._phase = "downloading"
    mgr._release = {"version": "1.2.0", "size": 100}
    # Must return immediately without self-deadlocking on mgr._lock
    s1 = mgr.check(use_mirrors=False)
    assert s1["phase"] == "downloading"

    monkeypatch.setattr(mgr, "_detect_safe", lambda: ("portable", Path("."), True, None))
    s2 = mgr.start_download_and_apply(use_mirrors=False)
    assert s2["phase"] == "downloading"

    s3 = mgr.cancel()
    assert s3["phase"] == "available"


def test_update_api_status_and_dev_mode_guard():
    r = client.get("/api/update/status", headers=AUTH_HEADERS)
    assert r.status_code == 200
    body = r.json()
    assert body["current_version"] == updater.get_version()
    assert body["repository"] == "met-tk/Utatan"
    assert body["mode"] == "dev"
    assert body["can_auto_update"] is False

    # Dev mode refuses auto-download overwrite cleanly (400)
    r_dl = client.post("/api/update/download", headers=AUTH_HEADERS, json={"use_mirrors": False})
    assert r_dl.status_code == 400


def test_trusted_redirect_allows_same_mirror_cdn_and_blocks_untrusted():
    import urllib.request

    handler = updater._TrustedRedirect()
    mirror_req = urllib.request.Request(
        f"https://hk.gh-proxy.org/{updater.RELEASES_URL}/download/v1.0.2/Utatan-1.0.2-setup-win-x64.exe"
    )
    # Mirror proxying GitHub CDN 302 on same HTTPS mirror host MUST succeed
    redir = handler.redirect_request(
        mirror_req,
        None,
        302,
        "Found",
        {},
        "https://hk.gh-proxy.org/https://release-assets.githubusercontent.com/github-production-release-asset/123",
    )
    assert redir is not None
    assert redir.full_url.startswith("https://hk.gh-proxy.org/")

    # Official GitHub CDN target MUST succeed
    cdn_redir = handler.redirect_request(
        mirror_req,
        None,
        302,
        "Found",
        {},
        "https://release-assets.githubusercontent.com/asset.exe",
    )
    assert cdn_redir is not None

    # Untrusted cross-host, HTTP downgrade, non-443 port, and userinfo MUST be blocked
    for evil in (
        "https://evil.example/payload.exe",
        "http://hk.gh-proxy.org/payload.exe",
        "https://hk.gh-proxy.org:8443/payload.exe",
        "https://user:pass@hk.gh-proxy.org/payload.exe",
    ):
        with pytest.raises(ValueError):
            handler.redirect_request(mirror_req, None, 302, "Found", {}, evil)


def test_prior_failure_marker_surfaced_and_cleared(tmp_path: Path, monkeypatch):
    mgr = updater.UpdateManager()
    storage = tmp_path / "storage"
    updates_dir = storage / ".updates"
    updates_dir.mkdir(parents=True)
    failed = updates_dir / "failed"
    failed.write_text("安装程序返回异常退出码（5）", encoding="utf-8")

    monkeypatch.setattr(mgr, "_detect_safe", lambda: ("installed", storage, True, None))
    st = mgr.get_status()
    assert st["error"] is not None
    assert "上次自动更新未完成" in st["error"]
    assert "退出码（5）" in st["error"]

    # Starting a new check clears stale prior failure marker
    monkeypatch.setattr(updater, "check_latest", lambda **kwargs: None)
    st2 = mgr.check(use_mirrors=False)
    assert not failed.exists()
    assert st2["phase"] == "up-to-date"
    assert st2["error"] is None


def test_spawn_and_handshake_helper_writes_bom_and_completes_handshake(tmp_path: Path, monkeypatch):
    import threading

    mgr = updater.UpdateManager()
    app_dir = tmp_path / "app"
    storage = tmp_path / "storage"
    update_dir = storage / ".updates"
    app_dir.mkdir()
    update_dir.mkdir(parents=True)
    src_script = app_dir / "apply-update.ps1"
    src_script.write_text("# test helper\n", encoding="utf-8")
    installer_exe = update_dir / "Utatan-1.0.2-setup-win-x64.exe"
    installer_exe.write_bytes(b"MZ")

    captured: dict[str, object] = {}

    class FakeProc:
        pid = 42424

        def poll(self):
            return None

        def terminate(self):
            pass

    def fake_popen(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["env"] = kwargs["env"]
        ready_path = Path(kwargs["env"]["UTATAN_UPDATER_READY"])
        ready_path.write_text(str(FakeProc.pid), encoding="ascii")
        return FakeProc()

    monkeypatch.setattr(mgr, "_find_apply_script", lambda: src_script)
    monkeypatch.setattr(updater, "get_app_root", lambda: app_dir)
    monkeypatch.setattr(updater.subprocess, "Popen", fake_popen)

    mgr._active_job_id = "job-test-1"
    mgr._phase = "verifying"
    mgr._spawn_and_handshake_helper(
        mode="installed",
        version="1.0.2",
        storage=storage,
        update_dir=update_dir,
        dest=installer_exe,
        installer_path=installer_exe,
        stage_dir=None,
        job_id="job-test-1",
        cancel_ev=threading.Event(),
    )

    copied = update_dir / "apply-update.ps1"
    assert copied.read_bytes().startswith(b"\xef\xbb\xbf")
    assert (update_dir / "running").is_file()
    assert mgr._phase == "installing"
    assert mgr._downloaded_path == installer_exe
    env = captured["env"]
    assert isinstance(env, dict)
    assert env["UTATAN_UPDATER_MODE"] == "installed"
    assert env["UTATAN_UPDATER_VERSION"] == "1.0.2"
    assert env["UTATAN_UPDATER_INSTALLER"] == str(installer_exe)
