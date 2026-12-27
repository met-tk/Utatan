# PROJECT_CONTEXT — KanaRoll 跨引擎虚拟歌姬日语填词工作台

## 1. 核心定位与技术底线
- **产品定位**：面向商业分发的跨引擎虚拟歌姬日语填词与旋律微调无边框桌面工作台（`v1.0.0`），核心工作流为“DAW 旋律 MIDI 导入 -> 曲式段落与乐句槽位预留 -> 逐句/批量填词与调音级微调 -> 多引擎导出或原位无损回写”。
- **合规与便携红线**：全链路仅使用 MIT / Apache-2.0 / BSD 与 Inno Setup 商业友好许可（零 PySide6 / GPL 传染）；打包依赖与便携编译器严格隔离于工作区并在构建验收后自动清除临时缓存。
- **交互审美红线**：无边框暗/亮双模态 8 套工作室主题（4 暗 4 亮）+ 强调色自定义、纯线性 SVG 图标、零 emoji、真实 7 白 5 黑钢琴键盘对齐、中键画布平移、独立播放区间/循环控制、点击音符与琴键直接演唱 AI 歌声（琴键默认日语元音 `あ`）及大幅扩展的双轴缩放（横向 `0.10–12.0`、纵向 `8–72px`）。
- **安全与数据底线**：本地服务强制 Host 白名单 + 进程级 `X-KanaRoll-Token` + 原生对话框路径授权表 + SSRF / 符号链接 / 重解析点 / XML / ZIP 防护；自动更新强制 SHA-256、PE 版本资源与两独立主域镜像共识校验（`code-auditor` 复审 `[PASS]`）。

## 2. 关键架构决策（ADR）
- **结构化段落/槽位引擎**：音轨内置 `SectionItem` 与 `PhraseSlot`（基于 Pointer-Event 拖拽排序/跨段移动），单槽独立对齐彻底杜绝跨句串位。
- **内嵌离线 AI 歌声与多声库试听**：内置 `voicevox_core 0.17.2` + ONNX Runtime + OpenJTalk + `s0.vvm`（30 角色 82 歌唱音色，进程内离线直出），辅以本地 UTAU `oto.ini`、同步伴奏轨及一键外发本机 V4/V6/CeVIO/SynthV + `scripts/KanaRoll_Sync.lua` 热同步。
- **双渠道商业分发与洁净卸载**：采用 PyInstaller `--onedir` 冻结桌面应用（安装版 WebView2 存于 `%LOCALAPPDATA%\KanaRoll\webview`，便携版存于 `<app>\data\webview`），通过便携 Inno Setup 7（`installer/kanaroll.iss`）生成免管理员权限安装器，并在卸载时经 `PlainAncestors` 与 `.kanaroll-owned` 归属核验彻底清理程序目录、快捷方式、注册表、WebView2 缓存与 `%TEMP%\kanaroll_preview`（绝不触碰个人工程）。
- **GitHub Releases 自动更新架构**：对齐 `met-tk/OnKyou`（`v1.0.25`）与 `met-tk/CSPBrushManager`，面向 `met-tk/KanaRoll` 提供安装版（`setup-win-x64.exe`）与便携版（`portable-win-x64.zip` + `apply-update.ps1` 原子备份回滚）双通道自动更新，支持 GitHub API -> 数组格式官方 `KanaRoll-updates.json` -> 多镜像双独立根域（内置镜像锚点防女巫攻击）三层回退。
- **视觉品牌资产**：桌面图标、安装向导、标题栏徽标与网页 favicon 统一采用纯矢量无纹理透明镂空开放圆弧歌姬徽标（`installer/icon.svg` + `tools/make_icon.py` 多分辨率生成）。

## 3. 需求承接与待办（TODO）
- [ ] 使用本机 Vocaloid 4 / Vocaloid 6 / CeVIO AI / Synthesizer V 测试一键外发试听与 `scripts/KanaRoll_Sync.lua` 热同步，以及实机试装/卸载与自动更新体验验收。
- [ ] 按需扩展：自定义用户声乐词典持久化与更多 DAW 快捷键 preset。
