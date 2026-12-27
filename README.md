# KanaRoll

<p align="center">
  <img src="installer/icon.svg" alt="KanaRoll" width="128" height="128" />
</p>

面向商业与个人创作分发的跨引擎虚拟歌姬日语填词与旋律微调桌面工作台。

## 核心工作流

1. **导入旋律或歌姬工程**：支持 Cubase MIDI（`.mid` / `.midi`）、Vocaloid 4（`.vsqx`）、Vocaloid 6（`.vpr` / `.vprx`）、CeVIO AI / VoiSona（`.ccs`）、Synthesizer V（`.svp`）、OpenUtau（`.ustx` / `.ust`）、ACE Studio（`.acep`）、DiffSinger（`.ds`）、MusicXML 与 KanaRoll 原生工程（`.kroll`）。
2. **结构化曲式段落与乐句槽位**：基于段落（`Section`）与乐句槽位（`PhraseSlot`）管理旋律区块，支持拖拽排序与跨段移动，单槽独立对齐避免跨句串位。
3. **日语形态素分拍与调音级填词**：内置 SudachiPy 日语分析与假名/音素规则（助词 `は/へ/を`、促音、长音、拗音与多音节映射），实时预览并微调音符时值与音高。
4. **离线 AI 歌声与多引擎试听**：内置 `voicevox_core` + ONNX Runtime + OpenJTalk + `s0.vvm` 离线歌唱试听引擎（支持点击音符与真实 7 白 5 黑钢琴键盘直接演唱），兼容外部 UTAU `oto.ini` 声库、同步伴奏轨及一键外发本机 V4/V6/CeVIO/SynthV 与 `scripts/KanaRoll_Sync.lua` 热同步。
5. **原位无损回写与跨引擎导出**：支持对原始工程做自动 `.bak` 备份的原位回写或导出至目标虚拟歌姬格式。

## 界面与交互特点

- 无边框桌面工作室界面，提供 8 套暗/亮双模态配色主题与自定义强调色。
- 支持鼠标中键画布平移、大幅扩展双轴缩放、独立播放区间与循环控制。
- 内置双渠道自动更新（安装版与便携版），基于 GitHub Releases API、`KanaRoll-updates.json` 及受阻时双独立根域（内置镜像锚点）共识回退，全链路强制 SHA-256、Windows PE 版本身份与路径安全校验。

## 下载与安装（Windows x64）

前往 [Releases](https://github.com/met-tk/KanaRoll/releases) 下载最新正式版：

- **安装版**：`KanaRoll-<version>-setup-win-x64.exe`（免管理员权限安装至当前用户目录，覆盖升级自动保留设置，卸载洁净清理不触碰个人工程）。
- **便携版**：`KanaRoll-<version>-portable-win-x64.zip`（解压即用，配置与 WebView2 缓存保存在程序同级 `data/` 目录）。
- **校验清单**：可使用 `KanaRoll-<version>-SHA256SUMS.txt` 核对安装包 SHA-256 摘要。

## 本地开发与打包

- 前端位于 `frontend/`（React + TypeScript + Vite），构建命令：`npm run build`。
- 后端位于 `backend/`（FastAPI + SudachiPy + LibreSVIP + VOICEVOX Core），桌面壳位于 `desktop/main.py`（pywebview）。
- 运行后端测试：`pytest backend/tests`。
- 构建 Windows 正式版安装包与便携版：
  1. `python tools/setup_packaging.py`（拉取经过 SHA-256 校验的便携 Inno Setup）
  2. `python tools/package_release.py --rebuild-frontend`

## 开源许可与第三方声明

本项目源码采用 [MIT License](LICENSE) 许可，运行时仅依赖 MIT / Apache-2.0 / BSD 等商业友好开源组件及 Inno Setup，详情见 [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt)。
