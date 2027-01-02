import { defineMessages } from "../types";

export const WINDOWS_MESSAGES = defineMessages({
  // Window Titles
  "windows.aiTitle": {
    zh: "Utatan AI",
    ja: "Utatan AI",
    en: "Utatan AI",
  },
  "windows.notepadTitle": {
    zh: "Utatan 歌词本",
    ja: "Utatan 歌詞ノート",
    en: "Utatan Lyric Notepad",
  },

  // AI Drivers
  "ai.driver.api.label": {
    zh: "直连 API",
    ja: "直接 API",
    en: "Direct API",
  },
  "ai.driver.api.desc": {
    zh: "OpenAI / Anthropic / Gemini",
    ja: "OpenAI / Anthropic / Gemini",
    en: "OpenAI / Anthropic / Gemini",
  },
  "ai.driver.antigravity.label": {
    zh: "Antigravity",
    ja: "Antigravity",
    en: "Antigravity",
  },
  "ai.driver.antigravity.desc": {
    zh: "本机 agy ACP 托管",
    ja: "ローカル agy ACP ホスト",
    en: "Local agy ACP host",
  },
  "ai.driver.codex.label": {
    zh: "Codex",
    ja: "Codex",
    en: "Codex",
  },
  "ai.driver.codex.desc": {
    zh: "本机 Codex App-Server",
    ja: "ローカル Codex App-Server",
    en: "Local Codex App-Server",
  },
  "ai.driver.acp.label": {
    zh: "自定义 ACP",
    ja: "カスタム ACP",
    en: "Custom ACP",
  },
  "ai.driver.acp.desc": {
    zh: "通用 ACP stdio 客户端",
    ja: "汎用 ACP stdio クライアント",
    en: "Generic ACP stdio client",
  },

  // AI Quick Prompts
  "ai.quick.structure.label": {
    zh: "梳理曲式与乐句槽",
    ja: "曲構成とフレーズ槽を整理",
    en: "Organize sections & slots",
  },
  "ai.quick.structure.prompt": {
    zh: "请检查当前活跃音轨的音符分布，自动整理合理的曲式段落与乐句槽位。",
    ja: "現在のアクティブトラックの音符配置を確認し、適切な曲構成セクションとフレーズスロットを自動整理してください。",
    en: "Inspect the note layout of the active track and organize clean song sections and phrase lyric slots.",
  },
  "ai.quick.alignment.label": {
    zh: "检查填词拍数对齐",
    ja: "歌詞と拍数の整合を確認",
    en: "Check lyric beat alignment",
  },
  "ai.quick.alignment.prompt": {
    zh: "请查看当前音轨各乐句槽位的填词与拍数溢出情况，给出优化建议。",
    ja: "現在のトラックにある各フレーズスロットの歌詞と拍数オーバーを確認し、改善案を提案してください。",
    en: "Check each phrase slot on the active track for lyric fit or note overflow and suggest improvements.",
  },
  "ai.quick.expression.label": {
    zh: "润色入音与颤音表现",
    ja: "しゃくりとビブラートを調整",
    en: "Polish scoops & vibrato",
  },
  "ai.quick.expression.prompt": {
    zh: "请为当前选区或活跃乐句中的长音添加自然柔和的入音滑音与渐强颤音。",
    ja: "現在の選択範囲またはアクティブフレーズのロングトーンに、自然で滑らかなしゃくりと徐々に深まるビブラートを付けてください。",
    en: "Add smooth natural pitch scoops and swelling vibrato to the long notes in the current selection or active phrase.",
  },

  // AI Model Sources
  "ai.modelSource.live": {
    zh: "在线拉取",
    ja: "オンライン取得",
    en: "Live fetch",
  },
  "ai.modelSource.config": {
    zh: "已配置",
    ja: "設定済み",
    en: "Configured",
  },
  "ai.modelSource.fallback": {
    zh: "本地回退",
    ja: "ローカル既定",
    en: "Local fallback",
  },

  // AI Tool Display Helpers
  "ai.tool.readResult": {
    zh: "读取工具结果：{name}",
    ja: "ツール結果を読込：{name}",
    en: "Read tool result: {name}",
  },
  "ai.tool.readSchema": {
    zh: "读取工具定义：{name}",
    ja: "ツール定義を読込：{name}",
    en: "Read tool schema: {name}",
  },
  "ai.tool.missingToolName": {
    zh: "AI 包装调用漏填 ToolName 字段，已自动按规范重调（missing property 'ToolName'）",
    ja: "AI ラッパー呼び出しで ToolName が欠落したため自動で再試行しました（missing property 'ToolName'）",
    en: "AI wrapper call omitted ToolName and retried automatically (missing property 'ToolName')",
  },
  "ai.tool.validationFailedRetrying": {
    zh: "参数校验未通过，Agent 正在重试",
    ja: "引数検証に失敗しました。Agent が再試行中です",
    en: "Argument validation failed; agent is retrying",
  },
  "ai.tool.validationFailedRetried": {
    zh: "参数校验未通过，Agent 已自动重试",
    ja: "引数検証に失敗し、Agent が自動再試行しました",
    en: "Argument validation failed; agent retried automatically",
  },
  "ai.tool.validationFailed": {
    zh: "参数校验未通过",
    ja: "引数検証に失敗",
    en: "Argument validation failed",
  },

  // AI Transaction / Step Card
  "ai.step.defaultTitle": {
    zh: "工程修改步骤",
    ja: "プロジェクト変更ステップ",
    en: "Project edit step",
  },
  "ai.step.revertedTag": {
    zh: "已撤回",
    ja: "取消済",
    en: "Reverted",
  },
  "ai.step.trackOne": {
    zh: "{count} 轨",
    ja: "{count} トラック",
    en: "{count} track",
  },
  "ai.step.trackMany": {
    zh: "{count} 轨",
    ja: "{count} トラック",
    en: "{count} tracks",
  },
  "ai.step.stepOne": {
    zh: "{count} 步",
    ja: "{count} ステップ",
    en: "{count} step",
  },
  "ai.step.stepMany": {
    zh: "{count} 步",
    ja: "{count} ステップ",
    en: "{count} steps",
  },
  "ai.step.focusAria": {
    zh: "聚焦定位到修改区间",
    ja: "変更範囲へフォーカス",
    en: "Focus Range",
  },
  "ai.step.focusTip": {
    zh: "聚焦定位到修改区间",
    ja: "変更された範囲へフォーカス",
    en: "Focus edited range",
  },
  "ai.step.auditionAria": {
    zh: "试听受影响乐句区间",
    ja: "影響区間を試聴",
    en: "Audition Range",
  },
  "ai.step.auditionTip": {
    zh: "试听受影响乐句区间",
    ja: "影響範囲のフレーズを試聴",
    en: "Audition affected phrase range",
  },
  "ai.step.restoreAria": {
    zh: "恢复此步骤",
    ja: "このステップを復元",
    en: "Restore Step",
  },
  "ai.step.restoreTip": {
    zh: "恢复此步骤",
    ja: "このステップを復元",
    en: "Restore this step",
  },
  "ai.step.revertAria": {
    zh: "撤回此步骤",
    ja: "このステップを取り消し",
    en: "Revert Step",
  },
  "ai.step.revertTip": {
    zh: "撤回此步骤",
    ja: "このステップを取り消し",
    en: "Revert this step",
  },
  "ai.step.checkpointAria": {
    zh: "检查点回退",
    ja: "チェックポイントへロールバック",
    en: "Rollback to Checkpoint",
  },
  "ai.step.checkpointTip": {
    zh: "检查点回退（恢复至该步骤之前状态）",
    ja: "チェックポイントへロールバック（このステップ直前の状態に戻す）",
    en: "Rollback to checkpoint (restore state before this step)",
  },
  "ai.step.detailsAria": {
    zh: "展开或收起工具调用明细",
    ja: "ツール呼び出し詳細を切り替え",
    en: "Toggle Step Details",
  },
  "ai.step.collapseDetailsTip": {
    zh: "收起工具调用明细",
    ja: "ツール呼び出し詳細を折りたたむ",
    en: "Collapse tool call details",
  },
  "ai.step.expandDetailsTip": {
    zh: "展开工具调用明细",
    ja: "ツール呼び出し詳細を展開",
    en: "Expand tool call details",
  },
  "ai.step.checkpointRequiredMsg": {
    zh: "该步骤与后续修改存在结构关联，无法单独摘除",
    ja: "後続の変更と構造的に依存しているため、単独では取り消せません",
    en: "Linked to later edits; cannot revert individually",
  },
  "ai.step.checkpointBtn": {
    zh: "检查点回退",
    ja: "チェックポイント戻し",
    en: "Rollback",
  },

  // AI Model Catalog & Switcher
  "ai.models.fetching": {
    zh: "拉取中...",
    ja: "取得中...",
    en: "Fetching...",
  },
  "ai.models.countOneWithSource": {
    zh: "{count} 个模型 · {source}",
    ja: "{count} モデル · {source}",
    en: "{count} model · {source}",
  },
  "ai.models.countWithSource": {
    zh: "{count} 个模型 · {source}",
    ja: "{count} モデル · {source}",
    en: "{count} models · {source}",
  },
  "ai.models.defaultShort": {
    zh: "默认 {model}",
    ja: "既定 {model}",
    en: "Default {model}",
  },
  "ai.models.toggleListAria": {
    zh: "切换候选模型列表",
    ja: "候補モデル一覧を切り替え",
    en: "Toggle Available Models",
  },
  "ai.models.collapseListTip": {
    zh: "收起候选模型列表",
    ja: "候補モデル一覧を閉じる",
    en: "Collapse model list",
  },
  "ai.models.expandListTip": {
    zh: "展开候选模型下拉选择",
    ja: "候補モデル一覧を展開",
    en: "Expand model selector",
  },
  "ai.models.fetchAria": {
    zh: "拉取当前驱动可用模型列表",
    ja: "利用可能なモデル一覧を取得",
    en: "Fetch Available Models",
  },
  "ai.models.fetchTip": {
    zh: "拉取当前驱动可用模型列表",
    ja: "現在のドライバで利用可能なモデル一覧を取得",
    en: "Fetch available models for this driver",
  },
  "ai.models.fetchingList": {
    zh: "正在拉取可用模型列表...",
    ja: "利用可能なモデル一覧を取得中...",
    en: "Fetching available models...",
  },
  "ai.models.useDefault": {
    zh: "使用默认模型",
    ja: "デフォルトモデルを使用",
    en: "Use default model",
  },
  "ai.models.autoTag": {
    zh: "AUTO",
    ja: "AUTO",
    en: "AUTO",
  },
  "ai.models.defaultTag": {
    zh: "默认",
    ja: "既定",
    en: "Default",
  },
  "ai.models.emptyDrawer": {
    zh: "暂无在线模型列表，可直接在上方输入框手填模型 ID",
    ja: "オンライン一覧がありません。上の入力欄にモデル ID を直接入力できます",
    en: "No online models listed. Enter any model ID above.",
  },
  "ai.models.fetchFailed": {
    zh: "拉取模型列表失败",
    ja: "モデル一覧の取得に失敗しました",
    en: "Failed to fetch model list",
  },
  "ai.models.defaultLabel": {
    zh: "默认模型",
    ja: "既定モデル",
    en: "Default",
  },
  "ai.models.availableTitle": {
    zh: "可用模型",
    ja: "利用可能なモデル",
    en: "Available models",
  },
  "ai.models.refreshAria": {
    zh: "重新拉取模型列表",
    ja: "モデル一覧を再取得",
    en: "Refresh Models",
  },
  "ai.models.refreshTip": {
    zh: "重新拉取当前驱动可用模型列表",
    ja: "現在のドライバのモデル一覧を再取得",
    en: "Refresh available models for current driver",
  },
  "ai.models.fetchingShort": {
    zh: "正在拉取可用模型...",
    ja: "モデルを取得中...",
    en: "Fetching models...",
  },
  "ai.models.currentCustomSub": {
    zh: "当前自定义模型",
    ja: "現在のカスタムモデル",
    en: "Current custom model",
  },
  "ai.models.emptyPopover": {
    zh: "暂无在线列表，可在下方输入任意模型 ID",
    ja: "オンライン一覧がありません。下に任意のモデル ID を入力できます",
    en: "No online list. Enter any model ID below.",
  },
  "ai.models.customPlaceholder": {
    zh: "自定义模型 ID，回车生效...",
    ja: "カスタムモデル ID（Enter で適用）...",
    en: "Custom model ID, press Enter...",
  },
  "ai.models.applyCustomAria": {
    zh: "应用自定义模型",
    ja: "カスタムモデルを適用",
    en: "Apply Custom Model",
  },
  "ai.models.applyCustomTip": {
    zh: "应用输入的自定义模型 ID",
    ja: "入力したカスタムモデル ID を適用",
    en: "Apply custom model ID",
  },
  "ai.models.quickSwitchAria": {
    zh: "快捷切换 AI 模型",
    ja: "AI モデルを切り替え",
    en: "Quick Switch AI Model",
  },
  "ai.models.quickSwitchTip": {
    zh: "{driver} · 当前模型：{model}（点击快捷切换或自定义）",
    ja: "{driver} · 現在のモデル：{model}（クリックして切替・カスタム指定）",
    en: "{driver} · Model: {model} (click to switch or customize)",
  },
  "ai.models.switcherDialogAria": {
    zh: "模型切换器",
    ja: "モデル切替",
    en: "Model Switcher",
  },

  // AI Live Status Lines
  "ai.status.ready": {
    zh: "就绪",
    ja: "待機中",
    en: "Ready",
  },
  "ai.status.analyzing": {
    zh: "正在分析工程...",
    ja: "プロジェクトを分析中...",
    en: "Analyzing project...",
  },
  "ai.status.thinking": {
    zh: "思考中...",
    ja: "思考中...",
    en: "Thinking...",
  },
  "ai.status.replying": {
    zh: "正在回复...",
    ja: "応答を作成中...",
    en: "Replying...",
  },
  "ai.status.runningTool": {
    zh: "执行 {tool}",
    ja: "実行中 {tool}",
    en: "Running {tool}",
  },
  "ai.status.stepApplied": {
    zh: "已应用步骤",
    ja: "ステップを適用しました",
    en: "Step applied",
  },
  "ai.status.waitingApproval": {
    zh: "等待审批确认",
    ja: "承認待ち",
    en: "Awaiting approval",
  },
  "ai.status.error": {
    zh: "执行出错",
    ja: "実行エラー",
    en: "Error",
  },
  "ai.status.cancelled": {
    zh: "已中断",
    ja: "中断しました",
    en: "Stopped",
  },
  "ai.status.sent": {
    zh: "已发送...",
    ja: "送信済み...",
    en: "Sent...",
  },
  "ai.status.sendFailed": {
    zh: "发送失败",
    ja: "送信失敗",
    en: "Send failed",
  },
  "ai.status.processing": {
    zh: "正在处理...",
    ja: "処理中...",
    en: "Processing...",
  },
  "ai.status.revertedStep": {
    zh: "已撤回：{title}",
    ja: "取消済：{title}",
    en: "Reverted: {title}",
  },
  "ai.status.restoredStep": {
    zh: "已恢复：{title}",
    ja: "復元済：{title}",
    en: "Restored: {title}",
  },
  "ai.status.stepFallback": {
    zh: "步骤",
    ja: "ステップ",
    en: "Step",
  },
  "ai.status.switchedDriver": {
    zh: "已切换 {driver}",
    ja: "{driver} に切替",
    en: "Switched to {driver}",
  },
  "ai.status.switchedModel": {
    zh: "模型：{model}",
    ja: "モデル：{model}",
    en: "Model: {model}",
  },
  "ai.status.restoredDefaultModel": {
    zh: "已恢复默认模型",
    ja: "デフォルトモデルに戻しました",
    en: "Restored default model",
  },

  // AI Sessions
  "ai.session.newTitle": {
    zh: "新对话",
    ja: "新しいチャット",
    en: "New Chat",
  },
  "ai.session.numberedTitle": {
    zh: "对话 {num}",
    ja: "チャット {num}",
    en: "Chat {num}",
  },
  "ai.session.defaultOption": {
    zh: "对话",
    ja: "チャット",
    en: "Chat",
  },
  "ai.session.selectAria": {
    zh: "选择会话",
    ja: "セッションを選択",
    en: "Select Session",
  },
  "ai.session.newAria": {
    zh: "新建对话",
    ja: "新しいチャット",
    en: "New Session",
  },
  "ai.session.newTip": {
    zh: "新建对话",
    ja: "新しいチャットを作成",
    en: "New chat",
  },
  "ai.session.historyAria": {
    zh: "操作历史",
    ja: "操作履歴",
    en: "Transaction History",
  },
  "ai.session.historyTip": {
    zh: "操作历史时间线（{count} 步）",
    ja: "操作履歴タイムライン（{count} 件）",
    en: "Action history timeline ({count})",
  },
  "ai.session.clearAria": {
    zh: "删除或清空当前对话",
    ja: "現在のチャットを削除またはクリア",
    en: "Clear Session",
  },
  "ai.session.deleteTip": {
    zh: "删除当前对话",
    ja: "現在のチャットを削除",
    en: "Delete current chat",
  },
  "ai.session.clearTip": {
    zh: "清空当前对话",
    ja: "現在のチャットをクリア",
    en: "Clear current chat",
  },

  // AI Errors & Feedback
  "ai.error.execution": {
    zh: "AI 执行发生错误",
    ja: "AI 実行中にエラーが発生しました",
    en: "AI execution error",
  },
  "ai.error.createSession": {
    zh: "创建会话失败",
    ja: "セッションの作成に失敗しました",
    en: "Failed to create session",
  },
  "ai.error.sendMessage": {
    zh: "发送消息失败",
    ja: "メッセージの送信に失敗しました",
    en: "Failed to send message",
  },
  "ai.error.newSession": {
    zh: "新建会话失败",
    ja: "新規セッションの作成に失敗しました",
    en: "Failed to create new session",
  },
  "ai.error.clearSession": {
    zh: "清空会话失败",
    ja: "セッションのクリアに失敗しました",
    en: "Failed to clear session",
  },
  "ai.error.revertStep": {
    zh: "撤回步骤失败",
    ja: "ステップの取り消しに失敗しました",
    en: "Failed to revert step",
  },
  "ai.error.restoreStep": {
    zh: "恢复步骤失败",
    ja: "ステップの復元に失敗しました",
    en: "Failed to restore step",
  },
  "ai.error.approval": {
    zh: "提交审批失败",
    ja: "承認の送信に失敗しました",
    en: "Failed to submit approval",
  },
  "ai.error.switchDriver": {
    zh: "切换驱动失败",
    ja: "ドライバの切り替えに失敗しました",
    en: "Failed to switch driver",
  },
  "ai.error.switchModel": {
    zh: "切换模型失败",
    ja: "モデルの切り替えに失敗しました",
    en: "Failed to switch model",
  },
  "ai.error.saveConfig": {
    zh: "保存失败",
    ja: "保存に失敗しました",
    en: "Save failed",
  },
  "ai.error.clearKey": {
    zh: "清除失败",
    ja: "削除に失敗しました",
    en: "Clear failed",
  },
  "ai.error.updateMcp": {
    zh: "更新 MCP 设置失败",
    ja: "MCP 設定の更新に失敗しました",
    en: "Failed to update MCP settings",
  },
  "ai.error.dismissAria": {
    zh: "关闭错误提示",
    ja: "エラーを閉じる",
    en: "Dismiss Error",
  },
  "ai.feedback.configSaved": {
    zh: "已保存配置",
    ja: "設定を保存しました",
    en: "Configuration saved",
  },
  "ai.feedback.keyCleared": {
    zh: "已清除加密密钥",
    ja: "暗号化キーを削除しました",
    en: "Encrypted key cleared",
  },

  // AI Driver Readiness & Workspace Connection
  "ai.ready.apiReady": {
    zh: "API 就绪",
    ja: "API 準備完了",
    en: "API ready",
  },
  "ai.ready.apiNeedsKey": {
    zh: "待配置 API Key",
    ja: "API Key 未設定",
    en: "API key needed",
  },
  "ai.ready.agyMissing": {
    zh: "未检测到 agy",
    ja: "agy 未検出",
    en: "agy not found",
  },
  "ai.ready.codexMissing": {
    zh: "未检测到 codex",
    ja: "codex 未検出",
    en: "codex not found",
  },
  "ai.ready.acpUnconfigured": {
    zh: "未配置 ACP 命令",
    ja: "ACP コマンド未設定",
    en: "ACP command unset",
  },
  "ai.conn.disconnectedProject": {
    zh: "未连接工程",
    ja: "プロジェクト未接続",
    en: "No project",
  },
  "ai.conn.liveConnected": {
    zh: "主工作台实时同步已连接",
    ja: "メインワークスペースとリアルタイム同期中",
    en: "Live sync connected to workspace",
  },
  "ai.conn.liveConnectedSse": {
    zh: "主工作台实时同步已连接 · 事件流在线",
    ja: "メインワークスペースとリアルタイム同期中 · イベント接続済み",
    en: "Live sync connected · Event stream online",
  },
  "ai.conn.waitingWorkspace": {
    zh: "等待主工作台连接...",
    ja: "メインワークスペースへの接続を待機中...",
    en: "Waiting for workspace connection...",
  },

  // AI Window Topbar & Chrome
  "ai.window.aria": {
    zh: "Utatan AI 助手",
    ja: "Utatan AI アシスタント",
    en: "Utatan AI Assistant",
  },
  "ai.topbar.dragTip": {
    zh: "拖动移动 AI 悬浮窗（双击卷起/展开）",
    ja: "ドラッグで AI ウィンドウを移動（ダブルクリックで折りたたみ/展開）",
    en: "Drag to move AI window (double-click to roll up/expand)",
  },
  "ai.topbar.switchDriverAria": {
    zh: "切换 AI 驱动",
    ja: "AI ドライバを切り替え",
    en: "Switch AI Driver",
  },
  "ai.topbar.switchDriverTip": {
    zh: "当前驱动：{driver}（{detail}）",
    ja: "現在のドライバ：{driver}（{detail}）",
    en: "Driver: {driver} ({detail})",
  },
  "ai.topbar.drawerAria": {
    zh: "AI 配置抽屉",
    ja: "AI 設定ドロワー",
    en: "AI Configuration Drawer",
  },
  "ai.topbar.drawerCloseTip": {
    zh: "返回对话视图",
    ja: "チャット画面へ戻る",
    en: "Back to chat",
  },
  "ai.topbar.drawerOpenTip": {
    zh: "驱动配置 / MCP 桥接 / 操作历史",
    ja: "ドライバ設定 / MCP ブリッジ / 操作履歴",
    en: "Drivers / MCP Bridge / Action History",
  },
  "ai.topbar.pinAria": {
    zh: "窗口始终置顶",
    ja: "ウィンドウを常に手前に表示",
    en: "Pin Window Always On Top",
  },
  "ai.topbar.unpinAria": {
    zh: "取消窗口置顶",
    ja: "常に手前に表示を解除",
    en: "Unpin Window",
  },
  "ai.topbar.pinTip": {
    zh: "窗口始终置顶于桌面最前",
    ja: "ウィンドウをデスクトップ最前面に固定",
    en: "Keep window always on top",
  },
  "ai.topbar.unpinTip": {
    zh: "取消窗口置顶",
    ja: "最前面固定を解除",
    en: "Disable always on top",
  },
  "ai.topbar.translucentAria": {
    zh: "切换半透明模式",
    ja: "半透明モードを切り替え",
    en: "Toggle Translucent Mode",
  },
  "ai.topbar.translucentOnTip": {
    zh: "关闭失焦半透明模式",
    ja: "非アクティブ時の半透明モードをオフ",
    en: "Disable inactive translucent mode",
  },
  "ai.topbar.translucentOffTip": {
    zh: "开启失焦半透明模式（鼠标移入自动提亮）",
    ja: "非アクティブ時の半透明モードをオン（ホバーで自動復元）",
    en: "Enable inactive translucent mode (brightens on hover)",
  },
  "ai.topbar.expandAria": {
    zh: "展开 AI 悬浮窗",
    ja: "AI ウィンドウを展開",
    en: "Expand AI Window",
  },
  "ai.topbar.collapseAria": {
    zh: "卷起 AI 悬浮窗",
    ja: "AI ウィンドウを折りたたむ",
    en: "Collapse AI Window",
  },
  "ai.topbar.expandTip": {
    zh: "展开 AI 悬浮窗",
    ja: "AI ウィンドウを展開",
    en: "Expand AI window",
  },
  "ai.topbar.collapseTip": {
    zh: "卷起为紧凑状态条",
    ja: "コンパクトバーに折りたたむ",
    en: "Roll up to compact bar",
  },
  "ai.topbar.closeAria": {
    zh: "隐藏 AI 悬浮窗",
    ja: "AI ウィンドウを閉じる",
    en: "Close AI Window",
  },
  "ai.topbar.closeTip": {
    zh: "隐藏 AI 悬浮窗",
    ja: "AI ウィンドウを非表示",
    en: "Hide AI window",
  },

  // AI Drawer Tabs & Driver Config Form
  "ai.drawer.tabDriver": {
    zh: "驱动接入",
    ja: "ドライバ",
    en: "Drivers",
  },
  "ai.drawer.tabMcp": {
    zh: "外部 MCP",
    ja: "外部 MCP",
    en: "External MCP",
  },
  "ai.drawer.tabHistory": {
    zh: "操作历史 ({count})",
    ja: "操作履歴 ({count})",
    en: "History ({count})",
  },
  "ai.cfg.driverSourceTitle": {
    zh: "执行驱动源",
    ja: "実行ドライバ",
    en: "Execution Driver",
  },
  "ai.cfg.redetectAria": {
    zh: "重新探测本机 CLI",
    ja: "ローカル CLI を再検出",
    en: "Redetect Local Harnesses",
  },
  "ai.cfg.redetectTip": {
    zh: "重新探测本机 Antigravity / Codex CLI",
    ja: "ローカルの Antigravity / Codex CLI を再検出",
    en: "Redetect local Antigravity / Codex CLI",
  },
  "ai.cfg.directApiTitle": {
    zh: "直连模型 API",
    ja: "ダイレクトモデル API",
    en: "Direct Model API",
  },
  "ai.cfg.protocolLabel": {
    zh: "协议类型",
    ja: "プロトコル",
    en: "Protocol",
  },
  "ai.cfg.protocolOpenAi": {
    zh: "OpenAI 兼容",
    ja: "OpenAI 互換",
    en: "OpenAI Compat",
  },
  "ai.cfg.baseUrlLabel": {
    zh: "Base URL",
    ja: "Base URL",
    en: "Base URL",
  },
  "ai.cfg.modelLabel": {
    zh: "模型",
    ja: "モデル",
    en: "Model",
  },
  "ai.cfg.apiKeyLabel": {
    zh: "API Key（本机 DPAPI 加密）",
    ja: "API Key（ローカル DPAPI 暗号化）",
    en: "API Key (local DPAPI encrypted)",
  },
  "ai.cfg.apiKeySaved": {
    zh: "已保存",
    ja: "保存済み",
    en: "Saved",
  },
  "ai.cfg.apiKeyKeepPlaceholder": {
    zh: "留空保持已保存密钥，输入则覆盖",
    ja: "空欄で保存済みキーを維持、入力で上書き",
    en: "Leave blank to keep saved key, or enter new",
  },
  "ai.cfg.apiKeyPlaceholder": {
    zh: "输入 API Key...",
    ja: "API Key を入力...",
    en: "Enter API Key...",
  },
  "ai.cfg.toggleKeyVisAria": {
    zh: "切换密钥显示",
    ja: "キー表示を切り替え",
    en: "Toggle Key Visibility",
  },
  "ai.cfg.hideInputTip": {
    zh: "隐藏输入",
    ja: "入力を隠す",
    en: "Hide input",
  },
  "ai.cfg.showInputTip": {
    zh: "显示输入",
    ja: "入力を表示",
    en: "Show input",
  },
  "ai.cfg.clearKeyAria": {
    zh: "清除已保存的 API Key",
    ja: "保存済みの API Key を削除",
    en: "Clear Saved API Key",
  },
  "ai.cfg.clearKeyTip": {
    zh: "清除已保存的 API Key",
    ja: "保存済みの API Key を削除",
    en: "Clear saved API key",
  },
  "ai.cfg.autoDetectedPath": {
    zh: "自动探测路径：{path}",
    ja: "自動検出パス：{path}",
    en: "Auto-detected path: {path}",
  },
  "ai.cfg.agyNotFoundPath": {
    zh: "未在系统路径中发现 agy.exe",
    ja: "システム PATH に agy.exe が見つかりません",
    en: "agy.exe not found in system PATH",
  },
  "ai.cfg.codexNotFoundPath": {
    zh: "未在系统路径中发现 codex.exe",
    ja: "システム PATH に codex.exe が見つかりません",
    en: "codex.exe not found in system PATH",
  },
  "ai.cfg.customExePathLabel": {
    zh: "自定义可执行文件路径（可选）",
    ja: "カスタム実行ファイルパス（任意）",
    en: "Custom executable path (optional)",
  },
  "ai.cfg.agyPathPlaceholder": {
    zh: "留空自动使用本机探测的 agy",
    ja: "空欄で自動検出された agy を使用",
    en: "Leave blank to use auto-detected agy",
  },
  "ai.cfg.codexPathPlaceholder": {
    zh: "留空自动使用本机探测的 codex",
    ja: "空欄で自動検出された codex を使用",
    en: "Leave blank to use auto-detected codex",
  },
  "ai.cfg.modelOptionalLabel": {
    zh: "指定模型（可选）",
    ja: "モデル指定（任意）",
    en: "Model (optional)",
  },
  "ai.cfg.modelOverrideLabel": {
    zh: "指定模型覆盖（可选）",
    ja: "モデル上書き指定（任意）",
    en: "Model override (optional)",
  },
  "ai.cfg.agyModelPlaceholder": {
    zh: "留空使用 Antigravity 默认模型",
    ja: "空欄で Antigravity 既定モデルを使用",
    en: "Leave blank for Antigravity default model",
  },
  "ai.cfg.codexModelPlaceholder": {
    zh: "留空使用 Codex 默认模型",
    ja: "空欄で Codex 既定モデルを使用",
    en: "Leave blank for Codex default model",
  },
  "ai.cfg.acpTitle": {
    zh: "自定义 ACP 兼容命令行",
    ja: "カスタム ACP 互換コマンド",
    en: "Custom ACP Command",
  },
  "ai.cfg.acpCommandLabel": {
    zh: "可执行命令",
    ja: "実行コマンド",
    en: "Executable command",
  },
  "ai.cfg.acpCommandPlaceholder": {
    zh: "例如 codex-acp / claude-code-acp",
    ja: "例：codex-acp / claude-code-acp",
    en: "e.g. codex-acp / claude-code-acp",
  },
  "ai.cfg.acpArgsLabel": {
    zh: "启动参数（空格分隔）",
    ja: "起動引数（スペース区切り）",
    en: "Launch arguments (space-separated)",
  },
  "ai.cfg.acpModelPlaceholder": {
    zh: "留空使用 ACP 客户端默认模型",
    ja: "空欄で ACP クライアント既定モデルを使用",
    en: "Leave blank for ACP client default model",
  },
  "ai.cfg.saving": {
    zh: "保存中...",
    ja: "保存中...",
    en: "Saving...",
  },
  "ai.cfg.applyBtn": {
    zh: "应用配置",
    ja: "設定を適用",
    en: "Apply",
  },

  // AI External MCP Tab
  "ai.mcp.badgeReadOnlyTip": {
    zh: "只读保护已开启（点击调整 MCP 桥接设置）",
    ja: "読み取り専用保護が有効（クリックして MCP 設定を変更）",
    en: "Read-only guard enabled (click to adjust MCP settings)",
  },
  "ai.mcp.badgeActiveTip": {
    zh: "外部 MCP 桥接就绪（点击查看配置片段）",
    ja: "外部 MCP ブリッジ準備完了（クリックして設定スニペットを表示）",
    en: "External MCP bridge ready (click for setup snippets)",
  },
  "ai.mcp.badgeOffTip": {
    zh: "外部 MCP 桥接已关闭（点击开启）",
    ja: "外部 MCP ブリッジ無効（クリックして有効化）",
    en: "External MCP bridge disabled (click to enable)",
  },
  "ai.mcp.loadingSnippets": {
    zh: "正在加载 MCP 配置片段...",
    ja: "MCP 設定スニペットを読み込み中...",
    en: "Loading MCP configuration snippets...",
  },
  "ai.mcp.bridgeTitle": {
    zh: "外部 MCP 桥接",
    ja: "外部 MCP ブリッジ",
    en: "External MCP Bridge",
  },
  "ai.mcp.bridgeDesc": {
    zh: "允许本机外部 Antigravity / Codex 等客户端直接接入 Utatan 工程",
    ja: "ローカルの外部 Antigravity / Codex クライアントから Utatan プロジェクトへ直接接続を許可",
    en: "Allow external local Antigravity / Codex clients to connect directly to Utatan projects",
  },
  "ai.mcp.readOnlyTitle": {
    zh: "只读保护模式",
    ja: "読み取り専用保護モード",
    en: "Read-Only Guard",
  },
  "ai.mcp.readOnlyDesc": {
    zh: "仅允许查询工程、音符与曲线，拒绝一切写入修改工具",
    ja: "プロジェクト・音符・曲線の参照のみ許可し、すべての書き込みツールを拒否",
    en: "Allow inspecting project, notes, and curves only; block all write tools",
  },
  "ai.mcp.endpointTitle": {
    zh: "本地 Streamable HTTP 端点",
    ja: "ローカル Streamable HTTP エンドポイント",
    en: "Local Streamable HTTP Endpoint",
  },
  "ai.mcp.copyUrlAria": {
    zh: "复制 MCP URL",
    ja: "MCP URL をコピー",
    en: "Copy MCP URL",
  },
  "ai.mcp.copyUrlTip": {
    zh: "复制本地 MCP 端点 URL",
    ja: "ローカル MCP エンドポイント URL をコピー",
    en: "Copy local MCP endpoint URL",
  },
  "ai.mcp.snippetTitle": {
    zh: "客户端一键配置片段",
    ja: "クライアント設定スニペット",
    en: "Client Setup Snippets",
  },
  "ai.mcp.copySnippetAria": {
    zh: "复制 MCP 配置片段",
    ja: "MCP 設定スニペットをコピー",
    en: "Copy MCP Config Snippet",
  },
  "ai.mcp.copySnippetTip": {
    zh: "复制当前客户端 MCP 配置片段",
    ja: "現在のクライアント用 MCP 設定スニペットをコピー",
    en: "Copy MCP config snippet for selected client",
  },
  "ai.mcp.tabGeneric": {
    zh: "通用 MCP",
    ja: "汎用 MCP",
    en: "Generic MCP",
  },

  // AI History Tab
  "ai.history.empty": {
    zh: "当前工程尚无 AI 事务步骤记录",
    ja: "このプロジェクトにはまだ AI 操作履歴がありません",
    en: "No AI edit steps recorded in this project yet",
  },

  // AI Chat Stream Elements
  "ai.thinking.active": {
    zh: "正在思考...",
    ja: "思考中...",
    en: "Thinking...",
  },
  "ai.thinking.done": {
    zh: "思考过程",
    ja: "思考プロセス",
    en: "Thought process",
  },
  "ai.schema.loaded": {
    zh: "加载工具定义 ({count})",
    ja: "ツール定義を読込 ({count})",
    en: "Loaded tool schemas ({count})",
  },
  "ai.retry.collapseTip": {
    zh: "收起历史重试报错明细",
    ja: "再試行前のエラー詳細を折りたたむ",
    en: "Collapse retry error details",
  },
  "ai.retry.expandTip": {
    zh: "展开查看自动重试前的具体报错原因",
    ja: "自動再試行前のエラー原因を展開して表示",
    en: "Expand error reasons before auto-retry",
  },
  "ai.retry.count": {
    zh: "自动重试 {count} 次",
    ja: "自動再試行 {count} 回",
    en: "Auto-retried {count}x",
  },
  "ai.approval.saveTitle": {
    zh: "请求确认保存工程",
    ja: "プロジェクト保存の確認",
    en: "Confirm Project Save",
  },
  "ai.approval.permTitle": {
    zh: "权限确认：{tool}",
    ja: "権限の確認：{tool}",
    en: "Permission Request: {tool}",
  },
  "ai.approval.later": {
    zh: "稍后",
    ja: "あとで",
    en: "Later",
  },
  "ai.approval.saveInMain": {
    zh: "在主窗保存",
    ja: "メイン窓で保存",
    en: "Save in Studio",
  },
  "ai.approval.deny": {
    zh: "拒绝",
    ja: "拒否",
    en: "Deny",
  },
  "ai.approval.allowOnce": {
    zh: "允许一次",
    ja: "1 回許可",
    en: "Allow Once",
  },

  // AI Composer, Context & Window Resize / Copy
  "ai.composer.placeholder": {
    zh: "输入填词、旋律或曲线调音指令...",
    ja: "歌詞・メロディ・ピッチ調整の指示を入力...",
    en: "Ask to write lyrics, tune pitch, or edit notes...",
  },
  "ai.composer.stopAria": {
    zh: "中断生成",
    ja: "生成を中断",
    en: "Stop Generation",
  },
  "ai.composer.stopTip": {
    zh: "中断当前生成",
    ja: "現在の生成を中断",
    en: "Stop current generation",
  },
  "ai.composer.sendAria": {
    zh: "发送消息",
    ja: "メッセージを送信",
    en: "Send Message",
  },
  "ai.composer.sendTip": {
    zh: "发送指令（Enter 发送 / Shift+Enter 换行）",
    ja: "指示を送信（Enter で送信 / Shift+Enter で改行）",
    en: "Send prompt (Enter to send / Shift+Enter for newline)",
  },
  "ai.composer.enterHint": {
    zh: "Enter 发送",
    ja: "Enter 送信",
    en: "Enter to send",
  },
  "ai.context.onTip": {
    zh: "已开启：发送时附带当前选中音符与乐句槽位上下文",
    ja: "オン：送信時に選択中の音符とフレーズスロット情報を添付",
    en: "On: attach selected notes and active phrase slot context",
  },
  "ai.context.offTip": {
    zh: "已关闭：点击开启附带当前选区与乐句槽位上下文",
    ja: "オフ：クリックして選択範囲とフレーズスロットの添付を有効化",
    en: "Off: click to attach selection and phrase slot context",
  },
  "ai.context.selectionPill": {
    zh: "选区 ({count})",
    ja: "選択 ({count})",
    en: "Sel ({count})",
  },
  "ai.context.slotPill": {
    zh: "槽位 #{index}",
    ja: "槽 #{index}",
    en: "Slot #{index}",
  },
  "ai.context.defaultPill": {
    zh: "上下文",
    ja: "文脈",
    en: "Context",
  },
  "ai.context.selectedNotesTag": {
    zh: "选中 {count} 音符",
    ja: "{count} 音符を選択",
    en: "{count} notes selected",
  },
  "ai.context.slotTag": {
    zh: "槽位 #{index}",
    ja: "スロット #{index}",
    en: "Slot #{index}",
  },
  "ai.resize.aria": {
    zh: "调整 AI 窗口大小",
    ja: "AI ウィンドウのサイズ変更",
    en: "Resize AI Window",
  },
  "ai.resize.tip": {
    zh: "拖动调整窗口大小",
    ja: "ドラッグしてウィンドウサイズを変更",
    en: "Drag to resize window",
  },
  "ai.selection.copyAria": {
    zh: "复制选中内容",
    ja: "選択テキストをコピー",
    en: "Copy Selected Text",
  },
  "ai.selection.copyTip": {
    zh: "复制选中内容",
    ja: "選択したテキストをコピー",
    en: "Copy selected text",
  },

  // Standalone Lyric Notepad Window
  "notepad.standalone.aria": {
    zh: "独立歌词本窗口",
    ja: "独立歌詞ノートウィンドウ",
    en: "Standalone Lyric Notepad Window",
  },
  "notepad.standalone.dragTip": {
    zh: "拖动至桌面任意位置（双击卷起/展开）",
    ja: "デスクトップ上の任意の位置へドラッグ（ダブルクリックで折りたたみ/展開）",
    en: "Drag anywhere on desktop (double-click to roll up/expand)",
  },
  "notepad.standalone.addPageAria": {
    zh: "新建页签",
    ja: "ページを追加",
    en: "Add Page",
  },
  "notepad.standalone.addPageTip": {
    zh: "新建页签",
    ja: "新しいページを追加",
    en: "New page",
  },
  "notepad.standalone.copyAria": {
    zh: "复制当前页全部文本",
    ja: "現在のページの全文をコピー",
    en: "Copy All Text",
  },
  "notepad.standalone.copyTip": {
    zh: "复制当前页全部文本",
    ja: "現在のページの全文をコピー",
    en: "Copy all text on current page",
  },
  "notepad.standalone.exportAria": {
    zh: "导出为文本文件",
    ja: "テキストファイルに書き出し",
    en: "Export Text File",
  },
  "notepad.standalone.exportTip": {
    zh: "导出当前页为 .txt 文本",
    ja: "現在のページを .txt として書き出し",
    en: "Export current page as .txt",
  },
  "notepad.standalone.deletePageAria": {
    zh: "删除当前页",
    ja: "現在のページを削除",
    en: "Delete Page",
  },
  "notepad.standalone.clearPageAria": {
    zh: "清空当前页",
    ja: "現在のページをクリア",
    en: "Clear Page",
  },
  "notepad.standalone.deletePageTip": {
    zh: "删除当前页",
    ja: "現在のページを削除",
    en: "Delete current page",
  },
  "notepad.standalone.clearPageTip": {
    zh: "清空当前页内容",
    ja: "現在のページ内容をクリア",
    en: "Clear current page content",
  },
  "notepad.standalone.unpinAria": {
    zh: "取消窗口置顶",
    ja: "常に手前に表示を解除",
    en: "Unpin Always On Top",
  },
  "notepad.standalone.pinAria": {
    zh: "窗口始终置顶",
    ja: "常に手前に表示",
    en: "Pin Always On Top",
  },
  "notepad.standalone.unpinTip": {
    zh: "取消窗口置顶",
    ja: "最前面固定を解除",
    en: "Disable always on top",
  },
  "notepad.standalone.pinTip": {
    zh: "窗口始终置顶于桌面最前",
    ja: "ウィンドウをデスクトップ最前面に固定",
    en: "Keep window always on top",
  },
  "notepad.standalone.disableTranslucentAria": {
    zh: "关闭窗口半透明模式",
    ja: "半透明モードをオフ",
    en: "Disable Translucent Mode",
  },
  "notepad.standalone.enableTranslucentAria": {
    zh: "开启窗口半透明模式",
    ja: "半透明モードをオン",
    en: "Enable Translucent Mode",
  },
  "notepad.standalone.disableTranslucentTip": {
    zh: "关闭窗口半透明模式",
    ja: "ウィンドウ半透明モードをオフ",
    en: "Disable translucent window mode",
  },
  "notepad.standalone.enableTranslucentTip": {
    zh: "开启窗口半透明模式（鼠标移入自动提亮）",
    ja: "ウィンドウ半透明モードをオン（ホバーで自動復元）",
    en: "Enable translucent window mode (brightens on hover)",
  },
  "notepad.standalone.expandAria": {
    zh: "展开歌词本窗口",
    ja: "歌詞ノートを展開",
    en: "Expand Notepad Window",
  },
  "notepad.standalone.collapseAria": {
    zh: "卷起歌词本窗口",
    ja: "歌詞ノートを折りたたむ",
    en: "Collapse Notepad Window",
  },
  "notepad.standalone.expandTip": {
    zh: "展开歌词本窗口",
    ja: "歌詞ノートを展開",
    en: "Expand notepad window",
  },
  "notepad.standalone.collapseTip": {
    zh: "卷起为标题栏",
    ja: "タイトルバーに折りたたむ",
    en: "Roll up to title bar",
  },
  "notepad.standalone.closeAria": {
    zh: "隐藏独立歌词本窗口",
    ja: "歌詞ノートウィンドウを閉じる",
    en: "Close Notepad Window",
  },
  "notepad.standalone.closeTip": {
    zh: "隐藏独立歌词本窗口",
    ja: "独立歌詞ノートを非表示",
    en: "Hide standalone notepad window",
  },
  "notepad.standalone.resizeAria": {
    zh: "调整歌词本窗口大小",
    ja: "歌詞ノートのサイズ変更",
    en: "Resize Notepad Window",
  },
  "notepad.standalone.resizeTip": {
    zh: "拖动调整窗口大小",
    ja: "ドラッグしてウィンドウサイズを変更",
    en: "Drag to resize window",
  },

  // Shared & Embedded NotepadDeck
  "notepad.shared.tabTip": {
    zh: "单击切换，双击重命名",
    ja: "クリックで切替、ダブルクリックで名前変更",
    en: "Click to switch, double-click to rename",
  },
  "notepad.shared.statsTip": {
    zh: "行数 {lines} · 字数 {chars}",
    ja: "行数 {lines} · 文字数 {chars}",
    en: "Lines {lines} · Chars {chars}",
  },
  "notepad.deck.aria": {
    zh: "歌词本",
    ja: "歌詞ノート",
    en: "Lyric Notepad",
  },
  "notepad.deck.dragTip": {
    zh: "拖动移动便签 · 双击卷起或展开（随工程自动保存）",
    ja: "ドラッグで移動 · ダブルクリックで折りたたみ/展開（プロジェクトと自動保存）",
    en: "Drag to move · Double-click to roll up/expand (auto-saved with project)",
  },
  "notepad.deck.addPageAria": {
    zh: "新建笔记页",
    ja: "新しいノートページ",
    en: "New Note Page",
  },
  "notepad.deck.addPageTip": {
    zh: "新建笔记页",
    ja: "新しいノートページを追加",
    en: "New note page",
  },
  "notepad.deck.copyAria": {
    zh: "复制笔记",
    ja: "ノートをコピー",
    en: "Copy Note",
  },
  "notepad.deck.copyTip": {
    zh: "复制当前页全文",
    ja: "現在のページの全文をコピー",
    en: "Copy full page text",
  },
  "notepad.deck.exportAria": {
    zh: "导出为 .txt",
    ja: ".txt に書き出し",
    en: "Export Txt",
  },
  "notepad.deck.exportTip": {
    zh: "导出当前页为 .txt",
    ja: "現在のページを .txt として書き出し",
    en: "Export current page as .txt",
  },
  "notepad.deck.deleteOrClearAria": {
    zh: "删除或清空笔记页",
    ja: "ノートページを削除またはクリア",
    en: "Delete or Clear Note",
  },
  "notepad.deck.deletePageTip": {
    zh: "删除当前笔记页",
    ja: "現在のノートページを削除",
    en: "Delete current note page",
  },
  "notepad.deck.clearPageTip": {
    zh: "清空当前笔记内容",
    ja: "現在のノート内容をクリア",
    en: "Clear current note content",
  },
  "notepad.deck.translucentAria": {
    zh: "切换半透明悬浮模式",
    ja: "半透明モードを切り替え",
    en: "Toggle Translucent Sticky Note",
  },
  "notepad.deck.disableTranslucentTip": {
    zh: "关闭半透明悬浮模式",
    ja: "半透明フローティングモードをオフ",
    en: "Disable translucent floating mode",
  },
  "notepad.deck.enableTranslucentTip": {
    zh: "开启半透明悬浮模式（鼠标移入自动提亮）",
    ja: "半透明フローティングモードをオン（ホバーで自動復元）",
    en: "Enable translucent floating mode (brightens on hover)",
  },
  "notepad.deck.expandAria": {
    zh: "展开便签",
    ja: "ノートを展開",
    en: "Expand Sticky Note",
  },
  "notepad.deck.collapseAria": {
    zh: "卷起便签",
    ja: "ノートを折りたたむ",
    en: "Collapse Sticky Note",
  },
  "notepad.deck.expandTip": {
    zh: "展开便签",
    ja: "ノートを展開",
    en: "Expand note",
  },
  "notepad.deck.collapseTip": {
    zh: "卷起便签",
    ja: "ノートを折りたたむ",
    en: "Roll up note",
  },
  "notepad.deck.closeAria": {
    zh: "关闭歌词本",
    ja: "歌詞ノートを閉じる",
    en: "Close Notepad",
  },
  "notepad.deck.closeTip": {
    zh: "关闭悬浮便签",
    ja: "フローティングノートを閉じる",
    en: "Close floating notepad",
  },
  "notepad.deck.resizeAria": {
    zh: "调整便签大小",
    ja: "ノートのサイズ変更",
    en: "Resize Sticky Note",
  },
  "notepad.deck.resizeTip": {
    zh: "拖动调整便签大小",
    ja: "ドラッグしてサイズを変更",
    en: "Drag to resize note",
  },
});
