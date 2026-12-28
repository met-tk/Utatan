# PROJECT_CONTEXT — Utatan 跨引擎虚拟歌姬日语填词工作台

## 1. 核心定位与技术底线
- **产品定位**：面向商业分发的跨引擎虚拟歌姬日语填词与旋律微调无边框桌面工作台（`v1.0.2`），核心工作流为“全格式虚拟乐器工程导入 -> 多轨与曲式槽位编排 -> 日语分拍填词与音素微调 -> 离线 AI 歌声试听 -> 多引擎导出 / 原位无损回写 / `.utatan` 断点续编”。
- **合规与便携红线**：零 GPL/AGPL 及 PySide6/PyQt 运行时依赖（如实声明 LibreSVIP 插件引入的 MIT/Apache-2.0/BSD/MPL-2.0/LGPL-3.0 辅助组件于 `THIRD_PARTY_LICENSES.txt`）；打包依赖与便携编译器严格隔离于工作区并在构建验收后自动清除临时缓存。
- **交互审美红线**：无边框暗/亮双模态 8 套工作室主题（4 暗 4 亮）+ 强调色自定义、纯线性 SVG 图标、零 emoji、真实 7 白 5 黑钢琴键盘对齐、中键画布平移、独立播放区间/循环控制、点击音符与琴键直接演唱 AI 歌声（琴键默认日语元音 `あ`）及大幅扩展的双轴缩放（横向 `0.10–12.0`、纵向 `8–72px`）。
- **安全与数据底线**：本地服务强制 Host 白名单 + 进程级 `X-Utatan-Token` + 原生对话框路径授权表 + SSRF / 符号链接 / 重解析点 / XML / ZIP 防护；自动更新强制 SHA-256、PE 版本资源与两独立主域镜像共识校验（`code-auditor` 复审 `[PASS]`）。

## 2. 关键架构决策（ADR）
- **结构化段落/槽位引擎**：音轨内置 `SectionItem` 与 `PhraseSlot`（基于 Pointer-Event 拖拽排序/跨段移动），单槽独立对齐彻底杜绝跨句串位。
- **内嵌离线 AI 歌声与多声库试听**：内置 `voicevox_core 0.17.2` + ONNX Runtime + OpenJTalk + `s0.vvm`（30 角色 82 歌唱音色，进程内离线直出），辅以本地 UTAU `oto.ini` 与同步伴奏轨试听。
- **双渠道商业分发与洁净卸载**：采用 PyInstaller `--onedir` 冻结桌面应用（安装版 WebView2 存于 `%LOCALAPPDATA%\Utatan\webview`，便携版存于 `<app>\data\webview`），通过便携 Inno Setup 7（`installer/utatan.iss`）生成免管理员权限安装器，并在卸载时经 `PlainAncestors` 与 `.utatan-owned` 归属核验彻底清理程序目录、快捷方式、注册表与 WebView2 缓存（绝不触碰个人工程）。
- **全格式虚拟乐器互通与多轨原位回写**：PyInstaller 完整收集 36+ 种 LibreSVIP 工程插件依赖，内置高容错原生 `lxml` VSQX 3/4 解析器（兼容缺失 `xmlns`/扩展标签/`preMeasure`/罗马音）；原生 `.utatan`（Schema 2.1）持久化 `editor_state` 并支持私有目录防抖自动续编。
- **GitHub Releases 自动更新架构**：对齐 `met-tk/OnKyou`（`v1.0.25`），安装版与便携版统一走握手式 `apply-update.ps1`（`ready`/`running` 原子临界锁 + 2s 看门狗退出保障 + 静默安装校验与确定性重启），支持同源镜像 CDN 302、45s 流式超时、双根域镜像共识与 `.updates/failed` 失败透出。
- **视觉品牌资产**：桌面图标、安装向导、标题栏徽标与网页 favicon 统一采用纯矢量无纹理透明镂空开放圆弧歌姬徽标（`installer/icon.svg` + `tools/make_icon.py` 多分辨率生成）。

## 3. 需求承接与待办（TODO）
- [ ] 实机验证安装版/便携版试装、洁净卸载与跨版本自动更新体验。
- [ ] 按需扩展：自定义用户声乐词典持久化与更多 DAW 快捷键 preset。
