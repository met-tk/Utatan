"""End-to-end commercial release packager for Utatan (Windows x64).

Produces inside ./dist/:
- Utatan-<ver>-setup-win-x64.exe     (per-user Inno Setup installer with verified clean uninstaller)
- Utatan-<ver>-portable-win-x64.zip  (self-contained portable archive)
- Utatan-<ver>-SHA256SUMS.txt        (official SHA-256 manifest)
- Utatan-updates.json                (GitHub Releases compatible update metadata manifest)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.updater import REPOSITORY, select_release, validate_portable_zip, verify_setup_pe, version_key  # noqa: E402


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _ensure_utf8_bom(path: Path) -> None:
    raw = path.read_bytes()
    if not raw.startswith(b"\xef\xbb\xbf"):
        path.write_bytes(b"\xef\xbb\xbf" + raw)


def _write_version_info(path: Path, version: str) -> None:
    major, minor, patch = (int(x) for x in version.split("."))
    content = f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({major}, {minor}, {patch}, 0),
    prodvers=({major}, {minor}, {patch}, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '080404B0',
        [
          StringStruct('CompanyName', 'Utatan'),
          StringStruct('FileDescription', 'Utatan 日语虚拟歌姬跨引擎填词工作台'),
          StringStruct('FileVersion', '{version}.0'),
          StringStruct('InternalName', 'Utatan'),
          StringStruct('OriginalFilename', 'Utatan.exe'),
          StringStruct('ProductName', 'Utatan'),
          StringStruct('ProductVersion', '{version}.0')
        ]
      )
    ]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])
  ]
)
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_frontend(rebuild: bool) -> None:
    dist_index = ROOT / "frontend" / "dist" / "index.html"
    if dist_index.is_file() and not rebuild:
        return
    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
    subprocess.run([npm_cmd, "run", "build"], cwd=str(ROOT / "frontend"), check=True)
    if not dist_index.is_file():
        raise RuntimeError("Frontend build failed: frontend/dist/index.html missing")


def _run_pyinstaller(version: str) -> Path:
    build_root = ROOT / "build"
    pyi_dist = build_root / "pyinstaller_dist"
    pyi_work = build_root / "pyinstaller_work"
    pyi_spec = build_root / "spec"
    ver_file = build_root / "version_info.txt"
    _write_version_info(ver_file, version)

    if pyi_dist.exists():
        shutil.rmtree(pyi_dist)

    py_exe = sys.executable
    sep = ";" if os.name == "nt" else ":"
    libresvip_runtime_pkgs = [
        "xsdata",
        "xsdata_pydantic",
        "backports.zstd",
        "bidict",
        "cbor2",
        "charset_normalizer",
        "construct",
        "construct_typed",
        "jinja2",
        "jyutping",
        "ko_pron",
        "loguru",
        "more_itertools",
        "packaging",
        "platformdirs",
        "portion",
        "protobuf",
        "pydantic_extra_types",
        "pydantic_settings",
        "pymediainfo",
        "pypinyin",
        "pysubs2",
        "retrie",
        "ruamel.yaml",
        "sortedcontainers",
        "svg",
        "tatsu",
        "that_depends",
        "upath",
        "wanakana",
        "yaml",
        "zhon",
    ]
    collect_extra_args: list[str] = []
    for pkg in libresvip_runtime_pkgs:
        collect_extra_args.extend(["--collect-all", pkg])

    cmd = [
        py_exe,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--disable-windowed-traceback",
        "--name",
        "Utatan",
        "--distpath",
        str(pyi_dist),
        "--workpath",
        str(pyi_work),
        "--specpath",
        str(pyi_spec),
        "--paths",
        str(ROOT / "backend"),
        "--icon",
        str(ROOT / "installer" / "icon.ico"),
        "--version-file",
        str(ver_file),
        "--collect-all",
        "webview",
        "--collect-all",
        "clr_loader",
        "--collect-all",
        "pythonnet",
        "--collect-all",
        "libresvip",
        "--collect-all",
        "sudachipy",
        "--collect-all",
        "sudachidict_core",
        "--collect-all",
        "voicevox_core",
        "--collect-all",
        "onnxruntime",
        "--collect-all",
        "numpy",
        "--collect-all",
        "httpx",
        "--collect-all",
        "httpcore",
        "--collect-all",
        "certifi",
        "--collect-all",
        "websockets",
        *collect_extra_args,
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.protocols.websockets.auto",
        "--hidden-import",
        "uvicorn.protocols.websockets.websockets_impl",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--hidden-import",
        "app.main",
        "--collect-submodules",
        "app.i18n",
        "--hidden-import",
        "app.api.routes",
        "--hidden-import",
        "app.api.ai_routes",
        "--hidden-import",
        "app.ai.mcp_stdio_bridge",
        "--hidden-import",
        "app.ai.drivers.api_driver",
        "--hidden-import",
        "app.ai.drivers.acp_driver",
        "--hidden-import",
        "app.ai.drivers.codex_driver",
        "--exclude-module",
        "PySide6",
        "--exclude-module",
        "PyQt5",
        "--exclude-module",
        "PyQt6",
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "pytest",
        "--exclude-module",
        "IPython",
        "--exclude-module",
        "torch",
        "--exclude-module",
        "torchaudio",
        "--exclude-module",
        "torchvision",
        "--add-data",
        f"{ROOT / 'frontend' / 'dist'}{sep}frontend/dist",
        "--add-data",
        f"{ROOT / 'installer' / 'icon.ico'}{sep}installer",
        "--add-data",
        f"{ROOT / 'installer' / 'apply-update.ps1'}{sep}installer",
        "--add-data",
        f"{ROOT / 'VERSION'}{sep}.",
        "--add-data",
        f"{ROOT / 'THIRD_PARTY_LICENSES.txt'}{sep}.",
        str(ROOT / "desktop" / "main.py"),
    ]
    _ensure_utf8_bom(ROOT / "installer" / "apply-update.ps1")
    print("Running PyInstaller ...")
    pyi_env = os.environ.copy()
    pyi_env["PYINSTALLER_CONFIG_DIR"] = str(ROOT / ".cache" / "pyinstaller")
    subprocess.run(cmd, cwd=str(ROOT), env=pyi_env, check=True)

    app_dir = pyi_dist / "Utatan"
    if not (app_dir / "Utatan.exe").is_file():
        raise RuntimeError("PyInstaller output missing Utatan.exe")

    # Stage root-level files required by portable updater & runtime discovery
    shutil.copy2(ROOT / "VERSION", app_dir / "VERSION")
    shutil.copy2(ROOT / "THIRD_PARTY_LICENSES.txt", app_dir / "THIRD_PARTY_LICENSES.txt")
    shutil.copy2(ROOT / "installer" / "apply-update.ps1", app_dir / "apply-update.ps1")

    vv_src = ROOT / "backend" / "runtime" / "voicevox"
    if not (vv_src / "models" / "s0.vvm").is_file():
        raise RuntimeError(f"Embedded VOICEVOX runtime missing at {vv_src}")
    vv_dst = app_dir / "runtime" / "voicevox"
    if vv_dst.exists():
        shutil.rmtree(vv_dst)
    shutil.copytree(vv_src, vv_dst)

    # Smoke-test frozen executable (frontend dist + SudachiPy + LibreSVIP + VOICEVOX s0.vvm + DiffSinger ONNX + trilingual)
    print("Running frozen executable self-check ...")
    smoke_out = build_root / "self_check.txt"
    smoke_out.unlink(missing_ok=True)
    smoke = subprocess.run(
        [str(app_dir / "Utatan.exe"), "--self-check", "--self-check-out", str(smoke_out)],
        cwd=str(app_dir),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    smoke_text = smoke_out.read_text(encoding="utf-8").strip() if smoke_out.is_file() else (smoke.stdout + smoke.stderr).strip()
    if smoke.returncode != 0 or "self-check OK" not in smoke_text:
        raise RuntimeError(
            f"Frozen self-check failed (exit={smoke.returncode}):\nMSG: {smoke_text}\nSTDOUT: {smoke.stdout}\nSTDERR: {smoke.stderr}"
        )
    print("Self-check passed:", smoke_text)
    return app_dir


def _build_portable_zip(app_dir: Path, dist_dir: Path, version: str) -> Path:
    zip_name = f"Utatan-{version}-portable-win-x64.zip"
    zip_path = dist_dir / zip_name
    if zip_path.exists():
        zip_path.unlink()

    excluded_top = {"data", ".updates", "installed.json"}
    print(f"Building portable archive {zip_name} ...")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(app_dir.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(app_dir)
            if rel.parts[0].lower() in excluded_top:
                continue
            arcname = "Utatan/" + rel.as_posix()
            zf.write(file_path, arcname=arcname)

    entries = validate_portable_zip(zip_path, version)
    print(f"Portable archive verified ({len(entries)} files, {zip_path.stat().st_size / (1024 * 1024):.1f} MiB)")
    return zip_path


def _build_installer(app_dir: Path, dist_dir: Path, version: str) -> Path:
    iscc = ROOT / ".tools" / "innosetup" / "app" / "ISCC.exe"
    if not iscc.is_file():
        raise RuntimeError(f"Portable Inno Setup compiler missing at {iscc}. Run tools/setup_packaging.py first.")

    iss_file = ROOT / "installer" / "utatan.iss"
    info_file = ROOT / "installer" / "information.txt"
    _ensure_utf8_bom(iss_file)
    _ensure_utf8_bom(info_file)

    print("Compiling Windows installer via portable Inno Setup ...")
    cmd = [
        str(iscc),
        "/Q",
        f"/DAppVersion={version}",
        f"/DSourceDir={app_dir}",
        f"/DOutputPath={dist_dir}",
        str(iss_file),
    ]
    subprocess.run(cmd, cwd=str(ROOT), check=True)

    setup_path = dist_dir / f"Utatan-{version}-setup-win-x64.exe"
    if not setup_path.is_file():
        raise RuntimeError(f"Expected installer not created: {setup_path}")

    verify_setup_pe(setup_path, version)
    print(f"Installer PE verified ({setup_path.stat().st_size / (1024 * 1024):.1f} MiB)")
    return setup_path


def _write_manifests(dist_dir: Path, version: str, setup_path: Path, zip_path: Path) -> tuple[Path, Path]:
    setup_sha = _sha256_file(setup_path)
    zip_sha = _sha256_file(zip_path)

    sums_path = dist_dir / f"Utatan-{version}-SHA256SUMS.txt"
    sums_text = f"{zip_sha}  {zip_path.name}\n{setup_sha}  {setup_path.name}\n"
    sums_path.write_text(sums_text, encoding="ascii")

    tag = f"v{version}"
    dl_base = f"https://github.com/{REPOSITORY}/releases/download/{tag}"
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    notes = (
        f"Utatan {version} 正式发行版\n\n"
        "- 新增全栈模块化中日英三语本地化支持（简体中文 / 日本語 / English）：首次启动自动检测系统语言（非中日英自动回退简体中文），在设置页“外观与语言”顶部提供无 emoji 即时切换控件，与曲目填词/演唱语言严格解耦并持久同步\n"
        "- 前端全界面与多窗口实时联动：完整覆盖主工作台、钢琴卷帘画布与右键菜单、表现力曲线抽屉、歌词槽位面板、顶栏、音轨栏、声库中心、更新弹窗、快捷键录制及独立悬浮 AI 副窗与独立歌词本副窗，主窗切换语言后所有副窗经 BroadcastChannel 与存储事件零刷新同步\n"
        "- 后端 100% 动态文本本地化与桌面壳层联动：引入纯 ASGI 语言上下文中间件（支持 X-Utatan-Lang、WebSocket ?lang= 与 Accept-Language），覆盖全部 API 路由、安全校验、自动更新器、格式导入导出、39 名内置 DiffSinger 声库风格与许可说明、音频合成引擎、四路 AI 驱动系统提示词语言引导、31 个语义工具与 14 项声乐曲线宏，以及桌面壳层副窗标题与原生文件对话框过滤标签\n"
        "- 模块化可维护架构与测试门禁：前后端词典按功能域解耦拆分（前端 4 模块 1205 条 + 后端 8 模块 941 条），配套中文维护手册 docs/i18n-guide.md 与持久化自动化回归测试 backend/tests/test_i18n.py，确保后续新增功能与第四语言扩展高效同步"
    )
    manifest = {
        "tag_name": tag,
        "name": f"Utatan {version}",
        "draft": False,
        "prerelease": False,
        "published_at": now_iso,
        "html_url": f"https://github.com/{REPOSITORY}/releases/tag/{tag}",
        "body": notes,
        "assets": [
            {
                "name": setup_path.name,
                "state": "uploaded",
                "size": setup_path.stat().st_size,
                "digest": f"sha256:{setup_sha}",
                "browser_download_url": f"{dl_base}/{setup_path.name}",
            },
            {
                "name": zip_path.name,
                "state": "uploaded",
                "size": zip_path.stat().st_size,
                "digest": f"sha256:{zip_sha}",
                "browser_download_url": f"{dl_base}/{zip_path.name}",
            },
            {
                "name": sums_path.name,
                "state": "uploaded",
                "size": sums_path.stat().st_size,
                "digest": f"sha256:{_sha256_file(sums_path)}",
                "browser_download_url": f"{dl_base}/{sums_path.name}",
            },
        ],
    }
    updates_payload = [manifest]
    updates_path = dist_dir / "Utatan-updates.json"
    updates_path.write_text(json.dumps(updates_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Cross-verify manifest against updater.select_release for both distribution channels
    for ch in ("installed", "portable"):
        picked = select_release(updates_payload, current="0.0.0", channel=ch, checksums=False)
        if not picked or picked["version"] != version:
            raise RuntimeError(f"Update manifest verification failed for channel={ch}")

    print(f"Release manifests verified: {sums_path.name}, {updates_path.name}")
    return sums_path, updates_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Utatan Windows release packages.")
    parser.add_argument("--rebuild-frontend", action="store_true", help="Force rebuilding frontend/dist.")
    args = parser.parse_args()

    version = (ROOT / "VERSION").read_text(encoding="ascii").strip()
    version_key(version)
    print(f"=== Packaging Utatan {version} ===")

    # 1. Ensure icons exist
    if not (ROOT / "installer" / "icon.ico").is_file() or not (ROOT / "installer" / "icon.png").is_file():
        from make_icon import build_icons

        build_icons(ROOT / "installer")

    # 2. Frontend dist
    _build_frontend(rebuild=args.rebuild_frontend)

    # 3. PyInstaller bundle + self-check
    app_dir = _run_pyinstaller(version)

    # 4. Deliverables in dist/
    dist_dir = ROOT / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    zip_path = _build_portable_zip(app_dir, dist_dir, version)
    setup_path = _build_installer(app_dir, dist_dir, version)
    _write_manifests(dist_dir, version, setup_path, zip_path)
    print(f"=== Utatan {version} packaging complete ===")


if __name__ == "__main__":
    main()
