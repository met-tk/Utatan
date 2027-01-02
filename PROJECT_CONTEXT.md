# PROJECT_CONTEXT — Utatan 跨引擎虚拟歌姬日语填词工作台

## 1. 核心定位与技术底线
- **产品定位**：面向商业分发的跨引擎虚拟歌姬日语填词与旋律微调无边框桌面工作台（`v1.5.0`），首次启动进入干净空白工程（已移除示例工程），核心工作流为“全格式虚拟乐器工程导入 -> 多轨混音与曲式槽位编排 -> 日语分拍填词与音素微调 -> 实时流式多轨离线 AI 歌声试听 -> 多引擎导出 / 原位无损回写 / `.utatan` 断点续编”。
- **发版交付红线**：每次功能或缺陷迭代推送时，必须同步递增 `VERSION` 版本号、更新 `tools/package_release.py` 发行说明并打包构建全套产物、清理 `.cache`/`.tools`/`build` 临时缓存、提交并打 `v<version>` 标签推送至 `origin/main`，同时发布对应 GitHub Release 上传 4 个正式产物。
- **合规与便携红线**：零 GPL/AGPL 及 PySide6/PyQt 运行时依赖（如实声明 LibreSVIP 插件引入的 MIT/Apache-2.0/BSD/MPL-2.0/LGPL-3.0 辅助组件于 `THIRD_PARTY_LICENSES.txt`）；打包依赖与便携编译器严格隔离于工作区并在构建验收后自动清除临时缓存。
- **交互审美红线**：无边框暗/亮双模态 8 套工作室主题（4 暗 4 亮）+ 强调色自定义、纯线性 SVG 图标、零 emoji、真实 7 白 5 黑钢琴键盘对齐、中键画布平移、独立播放区间/循环控制、点击音符与琴键直接演唱 AI 歌声（琴键默认日语元音 `あ`）及大幅扩展的双轴缩放（横向 `0.02–48.0`、纵向 `4–144px`）。
- **安全与数据底线**：本地服务强制 Host 白名单 + 进程级 `X-Utatan-Token` + 原生对话框路径授权表 + SSRF / 符号链接 / 重解析点 / XML / ZIP 防护；自动更新强制 SHA-256、PE 版本资源与两独立主域镜像共识校验（`code-auditor` 复审 `[PASS]`）。

## 2. 关键架构决策（ADR）
- **结构化段落/槽位引擎**：音轨内置 `SectionItem` 与 `PhraseSlot`（基于 Pointer-Event 拖拽排序/跨段移动），单槽独立对齐彻底杜绝跨句串位。
- **实时流式多轨播放与双层 60fps 画布**：前后端统一支持完整多变速曲线（Tempo Map），前端采用固定短句分块预渲染 + 256 槽位 `AudioBuffer` LRU 缓冲池 + 首句预热与后台预取（暂停/续播零等待、无 75s 截断），支持多轨实时 M/S/音量/专属 AI 歌姬同步合唱与卷帘他轨幽灵音符；`PianoRoll` 拆分为静态层与 Ref 驱动播放头叠加层，彻底消除 60fps 根组件重渲染。
- **双渠道商业分发与洁净卸载**：采用 PyInstaller `--onedir` 冻结桌面应用（安装版 WebView2 存于 `%LOCALAPPDATA%\Utatan\webview`，便携版存于 `<app>\data\webview`），通过便携 Inno Setup 7（`installer/utatan.iss`）生成免管理员权限安装器，并在卸载时经 `PlainAncestors` 与 `.utatan-owned` 归属核验彻底清理程序目录、快捷方式、注册表与 WebView2 缓存（绝不触碰个人工程）。
- **全格式虚拟乐器互通与多轨原位回写**：PyInstaller 完整收集 36+ 种 LibreSVIP 工程插件依赖，内置高容错原生 `lxml` VSQX 3/4 解析器（兼容缺失 `xmlns`/扩展标签/`preMeasure`/罗马音）；原生 `.utatan`（Schema 2.1）持久化 `editor_state` 并支持私有目录防抖自动续编。
- **GitHub Releases 自动更新架构**：对齐 `met-tk/OnKyou`（`v1.0.25`），安装版与便携版统一走握手式 `apply-update.ps1`（`ready`/`running` 原子临界锁 + 2s 看门狗退出保障 + 静默安装校验与确定性重启），支持同源镜像 CDN 302、45s 流式超时、双根域镜像共识与 `.updates/failed` 失败透出。
- **可扩展快捷键注册表**：`frontend/src/shortcuts.ts` 采用声明式动作表 + 物理键码归一化（免疫中日输入法状态）+ 稀疏用户覆写持久化，支持设置页直录、冲突检测、DAW 预设及全套音符编辑快捷键。
- **视觉品牌资产**：桌面图标、安装向导、标题栏徽标与网页 favicon 统一采用纯矢量无纹理透明镂空开放圆弧歌姬徽标（`installer/icon.svg` + `tools/make_icon.py` 多分辨率生成）。
- **DirectML 双引擎加速与精细交互（v1.3.1）**：DiffSinger（`onnxruntime-directml` + `GpuWorker` 单线程托管 + 65 字节 `Identity` 哨兵会话规避 1.24.4 逆序析构 UAF + 按 key 并发加载去重 + DML 异常回退 CPU）与内置 VOICEVOX Core（DirectML DLL + VVM `0.17.1` + `GpuWorker` 托管，`auto`/`gpu`/`cpu` 热切换）共用 `compute_config`；声库中心内置 39 名 DiffSinger 歌姬（含 LUNAI `configs/` 嵌套布局与安全本地声码器路径解析）；卷帘提供纯图标上下文右键菜单、按住 `Ctrl` 无量化自由编辑及 60fps 参数对齐标尺。
- **全功能 AI 接入与独立悬浮对话窗（v1.4.4）**：构建统一 `LiveWorkspaceStore`（WebSocket 双向同步 + 事务化 `ai_transaction` 统一撤销栈与检查点回滚）、10 大能力域 31 个强校验语义工具（含 `set_pitch_control_points`/`edit_expression_curve` 元组/别名/JSON 字符串安全容错）与 14 项确定性自适应步长声乐技法曲线宏；四路统一驱动均支持动态模型拉取与不丢上下文热切模型，ACP/Codex 驱动采用活跃度感知空闲超时（300s 无响应中止 / 30min 封顶）与严格 Fail-Closed 权限校验；原生置顶悬浮 AI 副窗（`/?window=ai`）提供零重叠工具行、`internal_schema` 全程折叠、实时重试收敛与 `×N` 报错去重、顶部流光条/4 柱声波均衡器/实时计时器，主窗顶栏 AI 按钮联动圆角边框流光追迹与星芒呼吸动效；卷帘提供选区重划独立歌词块（保留原歌词）、曲式段落全生命周期（增/删/拆分/合并/换色/双击改名）及顶部段落/槽位泳道纯图标右键菜单。
- **全栈模块化中日英三语本地化（v1.5.0）**：前端（`frontend/src/i18n/` 4 领域模块 1205 条词条、`I18nProvider`、`StudioSettings.uiLanguage` 持久化与 `BroadcastChannel` 跨主窗/AI 副窗/歌词本副窗实时同步）与后端（`backend/app/i18n/` 8 静态导入模块 941 条词条 + 纯 ASGI `I18nMiddleware` + 桌面壳层副窗标题与文件对话框三语适配）实现 100% 动态文本覆盖，首次启动自动检测系统语言并在设置页“外观与语言”提供即时切换（与曲目填词语言严格解耦），配套 `docs/i18n-guide.md` 与 `backend/tests/test_i18n.py` 自动化门禁。

## 3. 需求承接与待办（TODO）
- [ ] 实机验证安装版/便携版试装、洁净卸载与跨版本自动更新体验。
- [ ] 按需扩展：自定义用户声乐词典持久化与更多 DAW 快捷键预设。
