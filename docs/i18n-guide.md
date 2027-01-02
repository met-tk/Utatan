# Utatan 多语言（i18n）架构与维护指南

本文档面向 Utatan 维护者，说明前后端多语言体系的设计约定、词条与模块扩展方法、新增第四种语言的完整步骤，以及本地校验方式。

## 1. 架构总览与设计红线

- **当前支持界面语言**：`zh`（简体中文，`zh-CN`）、`ja`（日本語，`ja`）、`en`（English，`en`）。
- **严格区分两套语言概念**：
  - **界面语言（`uiLanguage`）**：控制前端 UI、副窗、后端接口提示、声库目录说明、AI 运行状态与桌面原生对话框文案。
  - **填词/演唱语言（`lyric_language`）**：控制音符/槽位/音轨的歌词分析与合成引擎发声，与界面语言完全独立。
- **统一回退链**：查找词条时按 `当前语言 -> zh -> en -> key` 逐级回退，占位符缺失时不抛错，避免运行期白屏或接口崩溃。
- **零 emoji 与极简交互红线**：所有词条文案、语言选项与提示语均禁止使用任何 emoji（语言切换选项使用母语纯文本 `简体中文` / `日本語` / `English`），纯图标按钮不附加冗余文字标签。

### 1.1 首次启动检测与跨窗口/前后端同步

1. **前端初始语言检测顺序**（`loadInitialUiLanguage()`）：
   1. `localStorage["utatan_settings_v1"].uiLanguage`（兼容回退 `localStorage["utatan_studio_settings_v1"].uiLanguage`）
   2. `localStorage["utatan_ui_language_v1"]`
   3. 浏览器/系统语言 `navigator.languages` / `navigator.language`（按序匹配 `ja* -> ja`、`en* -> en`、`zh* -> zh`，其余回退 `zh`）
2. **多窗口同步**：
   - `setUiLanguage(lang)` 会同步更新内存状态、`document.documentElement.lang`、`localStorage["utatan_ui_language_v1"]`，通过 `BroadcastChannel("utatan_i18n_sync_v1")` 广播给同源窗口，并在桌面环境下异步调用 `window.pywebview.api.set_ui_language(lang)` 更新桌面壳层与副窗标题。
   - `aiSync.ts`（`AiThemeState.ui_language`）与 `notepadSync.ts`（`NotepadSyncState.ui_language`）在推送主题或状态时亦兼容携带语言字段，确保独立悬浮 AI 窗与独立歌词本副窗实时同步。
3. **前后端透传**：
   - 所有 HTTP / SSE 请求经 `frontend/src/api.ts` 的 `authHeaders()` 自动注入 `X-Utatan-Lang` 与 `Accept-Language` 请求头。
   - AI WebSocket 连接经 `frontend/src/aiApi.ts` 的 `buildAiWsUrl()` 自动附加 `?lang=<uiLanguage>` 查询参数。
   - 后端纯 ASGI 中间件 `I18nMiddleware` 按 `X-Utatan-Lang -> ?lang= -> Accept-Language -> 运行时语言 -> 已保存偏好 -> 系统语言 -> zh` 解析当前请求上下文语言。

## 2. 目录结构与模块分工

### 前端（`frontend/src/i18n/`）

| 路径 | 职责 | 导出符号与键前缀 |
| :--- | :--- | :--- |
| `frontend/src/i18n/types.ts` | 语言枚举、元数据、核心类型与 `defineMessages` | `SUPPORTED_UI_LANGUAGES`, `UI_LANGUAGE_META`, `UI_LANGUAGE_LIST`, `defineMessages` |
| `frontend/src/i18n/index.ts` | 词典汇总、状态管理、跨窗同步、`I18nProvider`、`useI18n`、`t` | `ALL_MESSAGES`, `t`, `useI18n`, `I18nProvider`, `setUiLanguage` 等 |
| `frontend/src/i18n/modules/common.ts` | 通用操作、语言名、8 套主题名、引擎提示、API 兜底错误 | `COMMON_MESSAGES`（`common.*`, `lang.*`, `theme.*`, `engine.*`, `api.*`） |
| `frontend/src/i18n/modules/chrome.ts` | 设置弹窗、顶栏、音轨栏、更新弹窗、声库中心、快捷键与曲线通道 | `CHROME_MESSAGES`（`chrome.*`, `settings.*`, `header.*`, `track.*`, `update.*`, `voicebank.*`, `shortcut.*`, `curve.*`） |
| `frontend/src/i18n/modules/editor.ts` | 主应用、钢琴卷帘与歌词槽位面板 | `EDITOR_MESSAGES`（`editor.*`, `app.*`, `roll.*`, `slot.*`） |
| `frontend/src/i18n/modules/windows.ts` | 独立 AI 悬浮窗、独立歌词本与内嵌歌词本 | `WINDOWS_MESSAGES`（`ai.*`, `notepad.*`, `windows.*`） |

### 后端（`backend/app/i18n/`）

| 路径 | 职责 | 键前缀 |
| :--- | :--- | :--- |
| `backend/app/i18n/registry.py` | 语言归一化、系统语言检测、`ContextVar`、词典注册与安全格式化 `t()` | 核心运行时 |
| `backend/app/i18n/middleware.py` | 纯 ASGI 中间件（兼容 HTTP、SSE 与 WebSocket） | `I18nMiddleware` |
| `backend/app/i18n/modules/__init__.py` | 静态显式导入并注册全部领域模块（兼容 PyInstaller） | 注册入口 |
| `backend/app/i18n/modules/common.py` | 通用路由、鉴权、安全与默认文案 | `common.*` |
| `backend/app/i18n/modules/formats.py` | 工程导入导出、原位回写与歌词分析提示 | `formats.*` |
| `backend/app/i18n/modules/updater.py` | 自动更新检查、下载、校验与安装提示 | `updater.*` |
| `backend/app/i18n/modules/desktop.py` | 桌面窗口标题与原生文件对话框过滤标签 | `desktop.*` |
| `backend/app/i18n/modules/audio.py` | 合成引擎、算力配置、ONNX/DirectML 与音素错误 | `audio.*` |
| `backend/app/i18n/modules/voicebanks.py` | DiffSinger 声库目录、音色风格、许可说明与下载状态 | `vb.*` |
| `backend/app/i18n/modules/ai_core.py` | AI 路由、四路驱动、会话管理、审批与连接提示 | `ai_core.*` |
| `backend/app/i18n/modules/ai_tools.py` | AI 语义工具参数校验、执行摘要与声乐曲线宏说明 | `ai_tools.*` |

## 3. 如何新增词条

### 3.1 前端新增词条

1. 根据所属领域打开 `frontend/src/i18n/modules/{common,chrome,editor,windows}.ts`。
2. 在 `defineMessages({ ... })` 中按模块前缀添加词条，三语键必须齐全且 `{变量名}` 占位符完全一致：

```ts
"example.exportDone": {
  zh: "已导出 {count} 条音轨至 {path}",
  ja: "{count} トラックを {path} に書き出しました",
  en: "Exported {count} track(s) to {path}",
},
```

3. 在 React 组件内通过 `useI18n()` 调用（语言切换时自动重渲染）：

```tsx
const { t } = useI18n();
const message = t("example.exportDone", { count: 2, path: "song.vsqx" });
```

4. 在纯函数、API 层或 Canvas 高频绘制回调中，直接导入全局函数 `t(key, params)`（避免在 60fps 渲染循环中引入额外状态订阅）。

### 3.2 后端新增词条

1. 打开对应领域文件 `backend/app/i18n/modules/<domain>.py`，向 `MESSAGES` 字典添加三语条目：

```python
"common.file_not_found": {
    "zh": "找不到文件：{path}",
    "ja": "ファイルが見つかりません：{path}",
    "en": "File not found: {path}",
},
```

2. 在业务代码中调用：

```python
from app.i18n import t

raise HTTPException(status_code=404, detail=t("common.file_not_found", path=file_path))
```

3. **后台线程与异步任务注意事项**：创建子线程或后台 `asyncio.create_task` 前，务必先捕获当前语言并在任务内使用 `lang_context` 恢复上下文：

```python
from app.i18n import get_current_lang, lang_context

captured_lang = get_current_lang()

def worker() -> None:
    with lang_context(captured_lang):
        ...
```

## 4. 如何新增词典模块

### 4.1 前端新增模块

1. 新建 `frontend/src/i18n/modules/<feature>.ts`，使用 `defineMessages` 导出常量（例如 `FEATURE_MESSAGES`），约定专属键前缀 `<feature>.*`。
2. 在 `frontend/src/i18n/index.ts` 中静态导入该模块，并将其加入 `mergeMessageModules([...])` 列表。
3. 开发模式下若出现跨模块重复 key，控制台会立即输出 `[i18n] Duplicate message key ...` 警告。

### 4.2 后端新增模块

1. 新建 `backend/app/i18n/modules/<feature>.py`，导出顶层字典 `MESSAGES: dict[str, dict[str, str]]`。
2. 在 `backend/app/i18n/modules/__init__.py` 中**显式静态导入**并调用 `register_messages("<feature>", feature.MESSAGES)`。
   - 注意：严禁依赖运行时目录扫描动态导入，否则 PyInstaller `--onedir` 打包可能漏收模块。

## 5. 如何扩展第四种语言（以韩语 `ko` 为例）

得益于前后端统一的强约束结构，扩展第四种语言只需按以下清单操作：

### 5.1 前端步骤

1. **`frontend/src/i18n/types.ts`**：
   - 将 `SUPPORTED_UI_LANGUAGES` 扩展为 `["zh", "ja", "en", "ko"] as const`。
   - 在 `UI_LANGUAGE_META` 中新增 `ko: { id: "ko", nativeLabel: "한국어", htmlLang: "ko", shortLabel: "한국어" }`。
   - `UI_LANGUAGE_LIST` 会自动包含新语言，设置页切换器自动渲染。
2. **`frontend/src/i18n/index.ts`**：
   - 在 `normalizeUiLanguage` 中补充 `ko` / `ko-*` / `korean` 匹配规则。
   - 在 `detectSystemUiLanguage` 中补充 `ko` / `ko-*` 匹配分支。
3. **补齐全部前端模块词条**：
   - 运行 `cd frontend; npm run build`（执行 `tsc -b`）。由于 `LocalizedText` 定义为 `Record<UiLanguage, string>`，TypeScript 编译器会精确列出每一个缺少 `ko` 字段的词条，逐项补全即可做到零遗漏。
4. **视觉与布局核验**：
   - 切换至新语言检查顶栏、设置弹窗、声库中心、卷帘右键菜单、AI 悬浮窗与歌词本副窗，必要时微调 `styles.css` 宽度或换行规则。

### 5.2 后端与桌面壳层步骤

1. **`backend/app/i18n/registry.py`**：
   - 将 `SUPPORTED_LANGS` 扩展为 `("zh", "ja", "en", "ko")`。
   - 在 `normalize_lang` 中补充 2~3 位 BCP-47 语种主码（`ko` / `kor`，自动覆盖 `ko-*` 标签）映射。
   - 在 `detect_system_lang` 中补充 Windows 主语言 ID（韩语为 `0x12`）与 `locale.getlocale()` 英文区域名前缀匹配（如 `korean`）。
2. **补齐全部后端模块词条**：
   - 在 `backend/app/i18n/modules/` 下的全部模块中为每个 key 补充 `"ko"` 译文，确保占位符 `{var}` 与其他语种完全一致。
3. **验证桌面壳层与接口**：
   - 确认 `desktop/main.py` 副窗标题与文件对话框过滤标签正确切换，API 请求携带 `X-Utatan-Lang: ko` 与 WebSocket 携带 `?lang=ko` 返回预期译文。

## 6. 运行校验与回归测试

### 6.1 前端编译与类型完整性校验

在项目根目录执行（确保 `tsc -b` 完整检查所有词条类型与三语键齐备性）：

```powershell
cd frontend; npm run build
```

### 6.2 后端测试与多语言完整性校验

使用项目 Python 环境运行后端测试（若已配置独立 i18n 校验脚本或测试文件，可定向先跑再跑全量回归）：

```powershell
# 运行后端全量测试（含 i18n、API、更新器、AI 与桌面测试）
.\.venv\Scripts\python.exe -m pytest backend/tests

# 若存在定向多语言完整性校验测试或脚本
.\.venv\Scripts\python.exe -m pytest backend/tests/test_i18n.py
```

### 6.3 词条质量自检清单

每次新增或修改词条后，建议检查以下 5 项：

1. **三语齐全**：每个 key 均包含非空的 `zh`、`ja`、`en` 文案。
2. **占位符一致**：同一 key 在不同语种下的 `{var}` 集合完全相同，无拼写错漏。
3. **无重复 key**：前端 `ALL_MESSAGES` 与后端 `get_all_messages()` 均无重复定义警告。
4. **无硬编码残留**：前端 UI 组件、API 错误兜底与后端用户可见响应中无遗漏硬编码中文（注释与音乐/歌词样例字符除外）。
5. **零 emoji**：所有词条与源码中均不包含任何 emoji 字符。
