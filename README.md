# Utatan

<p align="center">
  <img src="installer/icon.svg" alt="Utatan" width="120" height="120" />
</p>

<p align="center">
  跨引擎虚拟歌姬日语填词与旋律微调桌面工作台
</p>

Utatan 面向虚拟歌姬调音师与词曲创作者，打通 **DAW 旋律导入 -> 曲式段落与乐句槽位编排 -> 日语分拍填词与音素微调 -> 离线 AI 歌声试听 -> 多引擎导出或原位无损回写** 的完整工作流。软件采用商业友好许可组件构建，提供无边框 Windows 桌面端、双渠道自动更新与洁净卸载能力。

![Utatan 暗黑主工作台：左侧真实 7 白 5 黑钢琴键盘、中间带日语假名与 Vocaloid 音素的钢琴卷帘、右侧曲式段落与乐句槽位卡](docs/screenshots/v1.0.1/desktop-workbench.png)

## 核心特性

- **全格式虚拟乐器工程互通与原位无损回写**：完整支持 36+ 种虚拟歌姬与虚拟乐器工程格式导入与 35 种格式导出，涵盖 Cubase MIDI（`.mid` / `.midi`）、VOCALOID 2/3/4/6/7（`.vsq` / `.vsqx` / `.vpr` / `.vprx` / `.xvsq` / `.ppsf`）、CeVIO AI / VoiSona（`.ccs` / `.tssln` / `.tsmsln`）、Synthesizer V（`.svp` / `.s5p`）、UTAU / OpenUtau（`.ust` / `.ustx`）、ACE Studio（`.acep` / `.ace`）、DiffSinger / DiffScope（`.ds` / `.dspx`）、TuneLab（`.tlpx`）、VOICEVOX（`.vvproj`）、DeepVocal（`.dv` / `.sk`）、袅袅（`.nn`）、X Studio（`.svip` / `.svip3`）、Vogen（`.vog`）、MusicXML（`.musicxml` / `.xml` / `.mxl`）等；内置高容错原生 VSQX 3/4 解析器，并支持多轨原位无损回写（自动保留单次原始 `.bak` 备份与全部调音曲线）。
- **工作室级多轨系统与原生 `.utatan` 断点续编**：左侧常驻可折叠多轨轨道台（新建/复制/删除/双击改名、实时 **M 静音 / S 独奏 / 独立音量**、每轨独立 AI 歌姬音色分配），卷帘内叠加显示他轨半透明幽灵参考音符，支持多轨同步合唱混音；原生工程格式（`.utatan` Schema 2.1，向后兼容 `.kroll`）完整保存多轨状态、乐句槽位与视图缩放，启动自动恢复上次会话，无缓存时直接进入干净空白工程。
- **极速流式播放引擎与 60fps 双层画布**：短句固定分块预渲染 + 256 槽位音频缓冲池 + 首句静默预热，暂停、续播与拖动播放头毫秒级零等待出声，彻底解除 75 秒时长限制并完整支持多变速曲线同步；钢琴卷帘采用静态音符层 + 轻量播放头叠加层双画布架构，播放中零 React 根组件重渲染。
- **结构化曲式段落与乐句槽位**：按曲式段落（`Section`）和独立乐句槽位（`PhraseSlot`）组织歌词，支持拖拽排序与跨段移动；每个乐句槽位独立对齐，彻底杜绝某一句增删字数导致整首歌词跨句串位。
- **日语形态素分拍与调音级规则**：内置 SudachiPy 日语分析器，自动完成汉字注音、拗音合并与拍数映射，支持按目标歌姬引擎实时切换假名形态、促音策略、长音策略与助词发音（`は→わ` / `へ→え` / `を→お`），并在音符下方直观展示音素。
- **内置离线 AI 歌声与多源试听**：内置 `voicevox_core` + ONNX Runtime + OpenJTalk + `s0.vvm` 离线歌唱模型（82 组歌唱音色），无需安装外部软件即可点击音符或钢琴键盘直接演唱；同时兼容本地 UTAU `oto.ini` 声库与参考伴奏轨同步。
- **无边框工作室交互体验**：内置 8 套暗/亮双模态工作室配色主题与强调色自定义，支持鼠标中键画布平移、大幅扩展双轴缩放（横向 `0.10–12.0`、纵向 `8–72px`）、独立播放区间与循环控制。
- **双渠道安全自动更新**：对齐 `OnKyou` 自动更新架构，安装版与便携版统一走握手式独立更新守护脚本（含静默安装校验与可靠重启），具备 GitHub Releases API -> 官方 `Utatan-updates.json` -> 多源镜像双独立根域（内置可信镜像锚点防女巫攻击）三层回退，全链路强制 SHA-256、Windows PE 版本身份与路径安全校验。

## 实机界面一览

### 日语填词规则与跨引擎导出

右上角「填词规则」浮层可一键切换平假名 / 片假名 / 罗马音、促音（微缩前音 / 独立音符 / `cl` 音素 / 忽略）、长音棒策略及助词读音规则，切换后钢琴卷帘与音素标注即时重算；左上角导出面板支持 12 种歌姬与通用格式直出。

| 假名与音素规则配置面板 | 亮色工作室主题与全格式跨引擎导出 |
| :---: | :---: |
| ![日语填词与音素规则配置浮层](docs/screenshots/v1.0.1/desktop-rules-export.png) | ![日光陶白亮色主题与多引擎导出面板](docs/screenshots/v1.0.1/desktop-light-theme.png) |
| 实时切换假名模式、促音/长音策略与助词发音规则。 | 8 套暗/亮双模态配色一键切换，支持 35+ 种主流与扩展虚拟乐器格式直出。 |

### 离线 AI 歌姬试听与自动更新

无需配置外部环境即可离线试听真实日语 AI 歌声；也可在「声库与试听」面板导入外部 UTAU `oto.ini` 声库或叠加参考伴奏轨同步试听。「应用更新」面板支持启动及每 6 小时静默检查更新，并在直连受阻时经双独立根域共识安全回退。

| 声库与离线 AI 试听设置 | GitHub Releases 自动更新设置 |
| :---: | :---: |
| ![声库与试听设置面板，显示内置 82 音色离线 AI 歌声引擎就绪](docs/screenshots/v1.0.1/desktop-audio-settings.png) | ![应用自动更新面板，支持多源镜像双根域交叉校验](docs/screenshots/v1.0.1/desktop-update-settings.png) |
| 内置 82 音色离线 AI 歌声、UTAU 声库与伴奏轨同步。 | 支持安装版与便携版双渠道自动更新及 SHA-256 强制校验。 |

## 下载与安装（Windows x64）

前往 [GitHub Releases](https://github.com/met-tk/Utatan/releases) 下载最新正式版（支持 Windows 10 2004 及以上 64 位系统）：

| 分发渠道 | 文件名 | 说明 |
| :--- | :--- | :--- |
| **安装版** | `Utatan-<version>-setup-win-x64.exe` | 免管理员权限安装至 `%LOCALAPPDATA%\Programs\Utatan`；后续覆盖升级请直接运行新版安装包（勿先卸载）以保留主题与偏好设置；卸载时经归属核验洁净清理，绝不触碰个人工程。 |
| **便携版** | `Utatan-<version>-portable-win-x64.zip` | 解压即用，配置与 WebView2 缓存统一保存在程序同级 `data/` 目录，不向系统用户目录写入数据。 |
| **校验清单** | `Utatan-<version>-SHA256SUMS.txt` | 两个 Windows 程序包未做商业数字签名，可使用该清单核对 SHA-256 摘要。 |

## 常用交互速查

| 操作 | 交互方式 |
| :--- | :--- |
| 平移钢琴卷帘画布 | 按住鼠标中键拖拽，或使用滚动条 / 滚轮 |
| 横向 / 纵向缩放 | 快捷键或左侧缩放工具，支持横向 `0.10–12.0` 与纵向 `8–72px` |
| 单音试听 | 点击任意音符或左侧 7 白 5 黑钢琴琴键直接发声演唱 |
| 多轨切换 | 左侧工具栏展开多轨轨道台管理全部音轨（新建/复制/删除、M 静音、S 独奏、独立音量、专属 AI 歌姬与幽灵参考音符） |
| 音符与全局快捷键 | 全部 34 项音符编辑（移调/八度/微移/增减时值/量化/对半切分/合并/锁定等）、工具与走带快捷键均可在「设置 → 快捷键」中直录自定义与切换 DAW 预设 |
| 原位无损回写 / 保存 `.utatan` | 打开本地 `.vsqx` / `.vpr` / `.ccs` / `.svp` 或 `.utatan` 工程后按 <kbd>Ctrl</kbd> + <kbd>S</kbd>（自动保留 `.bak` 备份；异常时自动弹出错误提示） |
| 拖拽调整乐句槽位 | 在右侧槽位面板拖动抓手排序或跨曲式段落移动 |

## 开发与打包

<details>
<summary>展开本地开发、单元测试与 Windows 正式版打包步骤</summary>

### 技术栈

- **前端**：React 19 + TypeScript + Vite（`frontend/`），构建命令：`npm run build`。
- **后端**：FastAPI + SudachiPy + LibreSVIP + VOICEVOX Core（`backend/`），桌面壳基于 pywebview WebView2（`desktop/main.py`）。

### 本地运行与测试

```powershell
# 运行全量后端测试（含安全防线、日语分拍、跨引擎无损回写与自动更新共识测试）
.\.venv\Scripts\python.exe -m pytest backend\tests -v

# 启动前端开发或构建静态资源
Set-Location frontend
npm run build

# 启动本地桌面端
.\launch_utatan.bat
```

### 构建 Windows 正式版发行包

打包工具链遵循项目内便携隔离原则，不修改系统全局 PATH 或注册表：

```powershell
# 1. 拉取并校验 SHA-256 便携 Inno Setup 编译器至 .tools/innosetup/
.\.venv\Scripts\python.exe tools\setup_packaging.py

# 2. 重新编译前端、PyInstaller 冻结自检并生成 dist/ 下 4 个正式产物
.\.venv\Scripts\python.exe tools\package_release.py --rebuild-frontend
```

</details>

## 开源许可与第三方声明

本项目源码采用 [MIT License](LICENSE) 许可，运行时仅依赖 MIT / Apache-2.0 / BSD 等商业友好开源组件及 Inno Setup（不含 GPL / AGPL 传染组件），完整声明见 [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt)。使用内置 VOICEVOX 歌唱模型公开发布合成音频时，请按对应声库条款署名（如 `VOICEVOX:波音リツ`）。
