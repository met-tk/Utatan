import { defineMessages } from "../types";

export const CHROME_MESSAGES = defineMessages({
  // ============================================================================
  // Settings Modal (settings.*)
  // ============================================================================
  "settings.tab.appearance": {
    zh: "外观与语言",
    ja: "外観と言語",
    en: "Appearance",
  },
  "settings.tab.audio": {
    zh: "声库与试听",
    ja: "音源・試聴",
    en: "Voices & Audio",
  },
  "settings.tab.shortcuts": {
    zh: "快捷键",
    ja: "ショートカット",
    en: "Shortcuts",
  },
  "settings.tab.update": {
    zh: "应用更新",
    ja: "アップデート",
    en: "Updates",
  },
  "settings.close": {
    zh: "关闭设置",
    ja: "設定を閉じる",
    en: "Close Settings",
  },

  // Appearance & UI Language
  "settings.uiLanguage.label": {
    zh: "界面语言",
    ja: "表示言語",
    en: "Interface Language",
  },
  "settings.uiLanguage.hint": {
    zh: "立即切换所有窗口与后端提示语言，不影响曲目的填词与演唱语言。",
    ja: "すべてのウィンドウと通知の表示言語を即時切り替えます（楽曲の歌詞・歌唱言語には影響しません）。",
    en: "Applies immediately across all windows and backend messages without changing track singing language.",
  },
  "settings.theme.label": {
    zh: "整体配色主题（暗黑 / 亮色）",
    ja: "カラーテーマ（ダーク / ライト）",
    en: "Color Theme (Dark / Light)",
  },
  "settings.accent.label": {
    zh: "主题强调色",
    ja: "アクセントカラー",
    en: "Accent Color",
  },
  "settings.accent.engine": {
    zh: "跟随歌姬",
    ja: "エンジン連動",
    en: "Follow Engine",
  },
  "settings.accent.custom": {
    zh: "固定主色",
    ja: "カスタム",
    en: "Custom",
  },
  "settings.accent.swatchAria": {
    zh: "选择强调色 {color}",
    ja: "アクセントカラー {color} を選択",
    en: "Select accent color {color}",
  },
  "settings.gridOpacity": {
    zh: "卷帘网格明度",
    ja: "グリッドの明るさ",
    en: "Grid Brightness",
  },
  "settings.spotlightDim": {
    zh: "聚光灯非聚焦亮度",
    ja: "非選択フレーズ明度",
    en: "Spotlight Dimming",
  },
  "settings.noteRadius": {
    zh: "音符圆角弧度",
    ja: "ノートの角丸",
    en: "Note Corner Radius",
  },
  "settings.showTooltips": {
    zh: "工具栏悬浮微提示",
    ja: "ツールチップ表示",
    en: "Toolbar Tooltips",
  },
  "settings.portrait.show": {
    zh: "编辑器右下角角色立绘",
    ja: "右下のキャラクター立ち絵",
    en: "Corner Character Portrait",
  },
  "settings.portrait.toggleAria": {
    zh: "切换角色立绘显示",
    ja: "立ち絵表示を切り替え",
    en: "Toggle Character Portrait",
  },
  "settings.portrait.opacity": {
    zh: "立绘不透明度",
    ja: "立ち絵の不透明度",
    en: "Portrait Opacity",
  },

  // Audio & Voicebanks Tab
  "settings.audio.lyricLangLabel": {
    zh: "当前填词与演唱语言",
    ja: "現在の歌詞・歌唱言語",
    en: "Lyric & Singing Language",
  },
  "settings.audio.hubBtn": {
    zh: "声库中心",
    ja: "音源ハブ",
    en: "Voicebank Hub",
  },
  "settings.audio.hubDownloading": {
    zh: "声库中心（下载中）",
    ja: "音源ハブ（DL中）",
    en: "Voicebank Hub (DL)",
  },
  "settings.audio.hubInstalled": {
    zh: "声库中心（已装 {count}）",
    ja: "音源ハブ（導入済 {count}）",
    en: "Voicebank Hub ({count})",
  },
  "settings.audio.lyricLangHint": {
    zh: "当前填词与演唱语言独立于界面语言，可随时切换，并支持在轨道、乐句槽与音符上单独指定。",
    ja: "歌詞・歌唱言語は表示言語とは独立して切り替え可能で、トラック・フレーズ・ノート単位でも個別指定できます。",
    en: "Lyric and singing language is independent from UI language and can be overridden per track, phrase slot, or note.",
  },
  "settings.audio.diffsingerTitle": {
    zh: "DiffSinger 多语 AI 歌姬（中文 / 英语 / 日语）",
    ja: "DiffSinger 多言語 AI 音源（中 / 英 / 日）",
    en: "DiffSinger Multilingual AI Singers (ZH / EN / JA)",
  },
  "settings.audio.installedCount": {
    zh: "已安装 {count} 款",
    ja: "{count} 件導入済",
    en: "{count} Installed",
  },
  "settings.audio.notInstalled": {
    zh: "未安装",
    ja: "未導入",
    en: "Not Installed",
  },
  "settings.audio.speakerAria": {
    zh: "{name} 声线选择",
    ja: "{name} の声色スタイル",
    en: "{name} Speaker",
  },
  "settings.audio.inUse": {
    zh: "使用中",
    ja: "使用中",
    en: "Active",
  },
  "settings.audio.select": {
    zh: "选用",
    ja: "選択",
    en: "Use",
  },
  "settings.audio.diffsingerEmpty": {
    zh: "尚未安装 DiffSinger 声库；可在「声库中心」按需勾选下载绮萱、Alemon、CHiAKi、TIGER 等中/英/日开源歌姬，或导入本地 OpenUtau DiffSinger 声库。",
    ja: "DiffSinger 音源が未導入です。「音源ハブ」から中国語・英語・日本語のオープンソース音源をダウンロードするか、ローカルの OpenUtau DiffSinger 音源を取り込めます。",
    en: "No DiffSinger voicebanks installed yet. Open Voicebank Hub to download Chinese, English, or Japanese open-source singers, or import a local OpenUtau DiffSinger voicebank.",
  },
  "settings.audio.voicevoxTitle": {
    zh: "内置 VOICEVOX 日语歌声引擎（离线免外接）",
    ja: "内蔵 VOICEVOX 日本語歌唱エンジン（オフライン）",
    en: "Built-in VOICEVOX Japanese Engine (Offline)",
  },
  "settings.audio.voicevoxReady": {
    zh: "已就绪 · {count} 音色",
    ja: "準備完了 · {count} 声色",
    en: "Ready · {count} voices",
  },
  "settings.audio.voicevoxMissing": {
    zh: "未检测到模型",
    ja: "モデル未検出",
    en: "Model Missing",
  },
  "settings.audio.voicevoxLoading": {
    zh: "模型加载中",
    ja: "モデル読込中",
    en: "Loading Model",
  },
  "settings.audio.builtinSingerAria": {
    zh: "内置 AI 歌姬选择",
    ja: "内蔵 AI 歌手を選択",
    en: "Built-in AI Singer",
  },
  "settings.audio.voicevoxCredit": {
    zh: "已集成 VOICEVOX Core 与 s0.vvm 离线歌唱模型，无需安装外部软件；公开发布所生成音频请按条款署名：{credit}。",
    ja: "VOICEVOX Core と s0.vvm オフライン歌唱モデルを内蔵しています。生成音声を公開する際は規約に従いクレジット表記してください：{credit}。",
    en: "Bundled with VOICEVOX Core and s0.vvm offline singing models. Credit required when publishing generated audio: {credit}.",
  },
  "settings.audio.voicevoxError": {
    zh: "内置模型不可用（{error}），试听将自动静默保底。",
    ja: "内蔵モデルを利用できません（{error}）。試聴は自動的にフォールバックします。",
    en: "Built-in model unavailable ({error}). Audition will fall back silently.",
  },
  "settings.audio.voicevoxWarming": {
    zh: "正在后台预热离线 ONNX 歌声模型，稍候即可使用真实 AI 日语歌姬试听。",
    ja: "オフライン ONNX 歌唱モデルをバックグラウンドで初期化しています。完了後すぐに AI 日本語歌唱を試聴できます。",
    en: "Warming up the offline ONNX singing model in the background. AI Japanese audition will be ready shortly.",
  },
  "settings.audio.utauTitle": {
    zh: "UTAU / OpenUtau 第三方声库（oto.ini）",
    ja: "UTAU / OpenUtau サードパーティ音源（oto.ini）",
    en: "UTAU / OpenUtau Voicebank (oto.ini)",
  },
  "settings.audio.importFolder": {
    zh: "导入声库目录",
    ja: "音源フォルダを選択",
    en: "Import Folder",
  },
  "settings.audio.pickUtauTip": {
    zh: "选择本地 UTAU 日语声库目录",
    ja: "ローカルの UTAU 日本語音源フォルダを選択",
    en: "Select a local UTAU Japanese voicebank folder",
  },
  "settings.audio.pickUtauDesktopOnly": {
    zh: "请在桌面客户端中使用本地声库目录选择",
    ja: "ローカル音源フォルダの選択はデスクトップ版で利用できます",
    en: "Local folder selection is only available in the desktop app",
  },
  "settings.audio.utauLoaded": {
    zh: "已加载：{name}（{count} 条音素采样）",
    ja: "読込済：{name}（{count} エントリ）",
    en: "Loaded: {name} ({count} oto entries)",
  },
  "settings.audio.utauEmpty": {
    zh: "支持任意日语 CV / VCV 开源声库（如重音テト、波音リツ等）",
    ja: "日本語の単独音（CV）/ 連続音（VCV）UTAU 音源に対応",
    en: "Supports Japanese CV / VCV UTAU voicebanks (e.g. Kasane Teto, Namine Ritsu)",
  },

  // Compute Acceleration
  "settings.compute.title": {
    zh: "声音渲染加速（GPU / CPU）",
    ja: "音声レンダリング高速化（GPU / CPU）",
    en: "Audio Render Acceleration (GPU / CPU)",
  },
  "settings.compute.mode.auto": {
    zh: "自动优先 GPU",
    ja: "自動（GPU優先）",
    en: "Auto (GPU)",
  },
  "settings.compute.mode.gpu": {
    zh: "仅 GPU",
    ja: "GPU のみ",
    en: "GPU Only",
  },
  "settings.compute.mode.cpu": {
    zh: "仅 CPU",
    ja: "CPU のみ",
    en: "CPU Only",
  },
  "settings.compute.gpuUnavailableTip": {
    zh: "当前环境未检测到可用 DirectML/CUDA 加速后端",
    ja: "利用可能な DirectML / CUDA アクセラレータが検出されません",
    en: "No compatible DirectML / CUDA accelerator detected",
  },
  "settings.compute.autoTip": {
    zh: "优先使用 GPU（DirectML），不可用时自动回退 CPU",
    ja: "GPU（DirectML）を優先し、利用不可時は自動で CPU にフォールバック",
    en: "Prefer GPU (DirectML) with automatic fallback to CPU",
  },
  "settings.compute.gpuTip": {
    zh: "强制优先 GPU 推理（不支持的算子自动回退 CPU）",
    ja: "GPU 推論を優先使用（非対応演算のみ CPU へフォールバック）",
    en: "Prefer GPU inference (unsupported ops fall back to CPU)",
  },
  "settings.compute.cpuTip": {
    zh: "强制全部使用 CPU 线程推理",
    ja: "すべての推論を CPU スレッドで実行",
    en: "Force CPU thread inference for all engines",
  },
  "settings.compute.switching": {
    zh: "切换中...",
    ja: "切替中...",
    en: "Switching...",
  },
  "settings.compute.detecting": {
    zh: "检测中...",
    ja: "検出中...",
    en: "Detecting...",
  },
  "settings.compute.notReady": {
    zh: "未就绪",
    ja: "未準備",
    en: "Not Ready",
  },
  "settings.compute.pendingDetect": {
    zh: "待检测",
    ja: "未検出",
    en: "Pending",
  },
  "settings.compute.warming": {
    zh: "待预热",
    ja: "待機中",
    en: "Warming Up",
  },
  "settings.compute.cpuThreads": {
    zh: "CPU 线程数",
    ja: "CPU スレッド数",
    en: "CPU Threads",
  },
  "settings.compute.threadsAuto": {
    zh: "自动 ({count})",
    ja: "自動 ({count})",
    en: "Auto ({count})",
  },
  "settings.compute.threadsCount": {
    zh: "{count} 线程",
    ja: "{count} スレッド",
    en: "{count} threads",
  },
  "settings.compute.hint": {
    zh: "DirectML 支持 NVIDIA / AMD / Intel DX12 显卡加速，显卡不可用时自动回退 CPU，切换后下一次渲染即时生效。",
    ja: "DirectML は NVIDIA / AMD / Intel の DX12 GPU に対応し、利用不可時は自動で CPU にフォールバックします。変更は次のレンダリングから即時反映されます。",
    en: "DirectML accelerates NVIDIA, AMD, and Intel DX12 GPUs with automatic CPU fallback. Changes apply on the next render.",
  },

  // Shortcuts Tab
  "settings.shortcuts.searchPlaceholder": {
    zh: "筛选操作名称或按键...",
    ja: "操作名やキーで絞り込み...",
    en: "Filter actions or keys...",
  },
  "settings.shortcuts.presetAria": {
    zh: "快捷键预设",
    ja: "ショートカットプリセット",
    en: "Shortcut Preset",
  },
  "settings.shortcuts.presetPlaceholder": {
    zh: "切换快捷键预设...",
    ja: "プリセットを選択...",
    en: "Apply Preset...",
  },
  "settings.shortcuts.resetAll": {
    zh: "恢复默认",
    ja: "初期設定に戻す",
    en: "Reset All",
  },
  "settings.shortcuts.hint": {
    zh: "点击任意按键胶囊直接按下目标单键或组合键即可绑定（按 Esc 取消；支持在日语/中文输入法开启状态下使用）。",
    ja: "キーボタンをクリックして割り当てたいキーを押してください（Esc でキャンセル。日本語・中国語 IME がオンのままでも入力可能です）。",
    en: "Click any key pill and press a key or combo to bind (Esc to cancel; works even with CJK IME active).",
  },
  "settings.shortcuts.conflictTag": {
    zh: "冲突",
    ja: "競合",
    en: "Conflict",
  },
  "settings.shortcuts.conflictTip": {
    zh: "与「{peers}」按键冲突",
    ja: "「{peers}」とキーが競合しています",
    en: "Conflicts with {peers}",
  },
  "settings.shortcuts.conflictJoin": {
    zh: "、",
    ja: "・",
    en: ", ",
  },
  "settings.shortcuts.recording": {
    zh: "请按下按键...",
    ja: "キーを入力...",
    en: "Press key...",
  },
  "settings.shortcuts.clearTip": {
    zh: "清空此快捷键",
    ja: "割り当てを解除",
    en: "Clear Shortcut",
  },
  "settings.shortcuts.resetSingleAria": {
    zh: "恢复默认快捷键",
    ja: "初期キーに戻す",
    en: "Reset Shortcut",
  },
  "settings.shortcuts.resetSingleTip": {
    zh: "恢复默认（{key}）",
    ja: "初期設定に戻す（{key}）",
    en: "Reset to default ({key})",
  },
  "settings.shortcuts.emptyFilter": {
    zh: "未找到匹配的快捷键操作",
    ja: "一致するショートカットがありません",
    en: "No matching shortcuts found",
  },

  // Update Tab
  "settings.update.currentVersion": {
    zh: "当前版本 v{version}",
    ja: "現在のバージョン v{version}",
    en: "Current version v{version}",
  },
  "settings.update.checking": {
    zh: "正在向 GitHub Releases 检查更新...",
    ja: "GitHub Releases の更新を確認中...",
    en: "Checking GitHub Releases for updates...",
  },
  "settings.update.available": {
    zh: "发现正式新版 v{version}",
    ja: "新しいバージョン v{version} が利用可能です",
    en: "New release v{version} available",
  },
  "settings.update.upToDate": {
    zh: "当前已是最新版本",
    ja: "最新バージョンです",
    en: "You are up to date",
  },
  "settings.update.source": {
    zh: "更新源：{repo}",
    ja: "更新元：{repo}",
    en: "Source: {repo}",
  },
  "settings.update.viewRelease": {
    zh: "查看新版",
    ja: "更新を表示",
    en: "View Update",
  },
  "settings.update.checkNow": {
    zh: "检查更新",
    ja: "更新を確認",
    en: "Check Updates",
  },
  "settings.update.autoCheckLabel": {
    zh: "自动检查更新",
    ja: "自動で更新を確認",
    en: "Auto-check for Updates",
  },
  "settings.update.autoCheckHint": {
    zh: "启动时及运行期间每 6 小时静默检查一次 GitHub Releases 正式版本。",
    ja: "起動時および 6 時間ごとに GitHub Releases の最新リリースをバックグラウンドで確認します。",
    en: "Silently checks GitHub Releases on startup and every 6 hours.",
  },
  "settings.update.mirrorLabel": {
    zh: "直连受阻时启用多源镜像交叉校验",
    ja: "接続不可時にマルチミラー交差検証を有効化",
    en: "Multi-Mirror Cross-Verification Fallback",
  },
  "settings.update.mirrorHint": {
    zh: "默认仅直连 GitHub 官方源；开启后直连失败时才回退至镜像池，强制要求至少 2 个独立域名交叉一致且仅放行公网地址，并严格校验 SHA-256 与安装包版本签名。",
    ja: "通常は GitHub 公式に直接接続します。有効時は失敗した場合のみミラーへフォールバックし、2 つ以上の独立ドメインでの一致と SHA-256・署名検証を必須とします。",
    en: "Connects directly to GitHub by default. When enabled, falls back to public mirrors only on failure, requiring consensus across at least 2 independent domains plus strict SHA-256 and signature checks.",
  },
  "settings.update.releasesLabel": {
    zh: "GitHub 发布页与校验清单",
    ja: "GitHub リリースページと検証一覧",
    en: "GitHub Releases & Checksums",
  },
  "settings.update.openReleases": {
    zh: "打开 Releases",
    ja: "Releases を開く",
    en: "Open Releases",
  },
  "settings.update.repoHint": {
    zh: "仓库：{repo}（支持安装版 setup-win-x64.exe 与便携版 portable-win-x64.zip 双通道更新）",
    ja: "リポジトリ：{repo}（インストーラー版 setup-win-x64.exe とポータブル版 portable-win-x64.zip に対応）",
    en: "Repository: {repo} (supports setup-win-x64.exe installer and portable-win-x64.zip channels)",
  },

  // ============================================================================
  // MicroHeader (header.*)
  // ============================================================================
  "header.brandTip": {
    zh: "Utatan 跨引擎填词工作台（拖动标题栏空白处移动窗口，双击最大化）",
    ja: "Utatan マルチエンジン歌詞ワークベンチ（空白ドラッグで移動・ダブルクリックで最大化）",
    en: "Utatan Multi-Engine Vocal Workbench (Drag empty bar to move, double-click to maximize)",
  },
  "header.untitledProject": {
    zh: "未命名工程",
    ja: "無題プロジェクト",
    en: "Untitled Project",
  },
  "header.import.aria": {
    zh: "导入",
    ja: "インポート",
    en: "Import",
  },
  "header.import.tip": {
    zh: "导入旋律 MIDI / 歌姬工程",
    ja: "MIDI / 歌唱プロジェクトを読み込み",
    en: "Import MIDI / Vocal Project",
  },
  "header.backing.aria": {
    zh: "导入伴奏音频",
    ja: "伴奏オーディオを読み込み",
    en: "Import Backing Audio",
  },
  "header.backing.loadedTip": {
    zh: "伴奏：{name}（偏移 {offset}ms，点击替换）",
    ja: "伴奏：{name}（オフセット {offset}ms・クリックで差し替え）",
    en: "Backing: {name} (offset {offset}ms, click to replace)",
  },
  "header.backing.emptyTip": {
    zh: "导入伴奏音频（.wav / .mp3 / .ogg / .flac / .m4a）",
    ja: "伴奏オーディオを読み込み（.wav / .mp3 / .ogg / .flac / .m4a）",
    en: "Import backing audio (.wav / .mp3 / .ogg / .flac / .m4a)",
  },
  "header.export.aria": {
    zh: "导出",
    ja: "書き出し",
    en: "Export",
  },
  "header.export.tip": {
    zh: "导出至目标虚拟歌姬工程格式",
    ja: "対象歌声合成ソフト形式へ書き出し",
    en: "Export to Target Vocal Engine Format",
  },
  "header.export.caption": {
    zh: "导出目标歌姬工程",
    ja: "対象エンジンのプロジェクト書き出し",
    en: "Export Vocal Project",
  },
  "header.export.utatanTip": {
    zh: "Utatan 原生无损工程 (.utatan)",
    ja: "Utatan ネイティブ無劣化プロジェクト (.utatan)",
    en: "Utatan Native Lossless Project (.utatan)",
  },
  "header.export.hideMore": {
    zh: "收起扩展虚拟乐器格式",
    ja: "拡張フォーマットを閉じる",
    en: "Hide Extended Formats",
  },
  "header.export.showMore": {
    zh: "更多虚拟乐器格式（+{count}）",
    ja: "その他のフォーマット（+{count}）",
    en: "More Formats (+{count})",
  },
  "header.save.aria": {
    zh: "保存工程",
    ja: "プロジェクトを保存",
    en: "Save Project",
  },
  "header.save.tip": {
    zh: "保存 Utatan 工程 (.utatan)",
    ja: "Utatan プロジェクトを保存 (.utatan)",
    en: "Save Utatan Project (.utatan)",
  },
  "header.copyLyrics.aria": {
    zh: "复制歌词",
    ja: "歌詞をコピー",
    en: "Copy Lyrics",
  },
  "header.copyLyrics.tip": {
    zh: "复制适配当前引擎的批量歌词",
    ja: "対象エンジン向けに歌詞を一括コピー",
    en: "Copy Batch Lyrics for Active Engine",
  },
  "header.newProject.aria": {
    zh: "新建工程",
    ja: "新規プロジェクト",
    en: "New Project",
  },
  "header.newProject.tip": {
    zh: "新建空白工程",
    ja: "新規プロジェクトを作成",
    en: "New Blank Project",
  },
  "header.tracks.switchAria": {
    zh: "切换音轨",
    ja: "トラックを切り替え",
    en: "Switch Track",
  },
  "header.tracks.switchTip": {
    zh: "多轨工程：当前第 {current} / {total} 轨，点击切换音轨",
    ja: "マルチトラック：現在 {current} / {total} トラック目（クリックで切替）",
    en: "Multi-track: Track {current} / {total} (click to switch)",
  },
  "header.tracks.popoverCaption": {
    zh: "多轨切换（共 {total} 轨）",
    ja: "トラック切替（全 {total} トラック）",
    en: "Switch Track ({total} tracks)",
  },

  // Transport
  "header.play.start": {
    zh: "播放",
    ja: "再生",
    en: "Play",
  },
  "header.play.stop": {
    zh: "停止试听",
    ja: "試聴を停止",
    en: "Stop Playback",
  },
  "header.play.synthesizing": {
    zh: "正在合成内置 AI 歌声...",
    ja: "AI 歌声を合成中...",
    en: "Synthesizing AI vocal...",
  },
  "header.play.loopRange": {
    zh: "循环试听当前选区",
    ja: "選択範囲をループ試聴",
    en: "Loop Selected Range",
  },
  "header.play.range": {
    zh: "试听当前选区",
    ja: "選択範囲を試聴",
    en: "Play Selected Range",
  },
  "header.play.fromPlayhead": {
    zh: "从播放头开始播放",
    ja: "再生ヘッドから再生",
    en: "Play from Playhead",
  },
  "header.range.aria": {
    zh: "播放选区",
    ja: "再生範囲",
    en: "Playback Range",
  },
  "header.range.disableTip": {
    zh: "取消播放选区（当前仅播放标尺选定区间）",
    ja: "再生範囲を解除（現在はルーラー選択区間のみ再生）",
    en: "Disable playback range (currently playing selection only)",
  },
  "header.range.enableTip": {
    zh: "激活播放选区（标尺 Ctrl+左键设起点 / Alt+左键设终点 / Shift+拖拽划区）",
    ja: "再生範囲を有効化（ルーラー上で Ctrl+クリック開始 / Alt+クリック終了 / Shift+ドラッグ）",
    en: "Enable playback range (Ruler: Ctrl+Click start, Alt+Click end, Shift+Drag range)",
  },
  "header.loop.aria": {
    zh: "循环播放",
    ja: "ループ再生",
    en: "Loop Selection",
  },
  "header.loop.disableTip": {
    zh: "选区循环已开启（点击关闭循环）",
    ja: "区間ループ再生オン（クリックでオフ）",
    en: "Range loop on (click to disable)",
  },
  "header.loop.enableTip": {
    zh: "开启选区循环播放",
    ja: "選択範囲のループ再生をオン",
    en: "Enable loop playback for range",
  },
  "header.loop.enableRangeTip": {
    zh: "激活选区并循环播放当前选区",
    ja: "再生範囲を有効にしてループ再生",
    en: "Enable range and loop playback",
  },

  // Metronome
  "header.metro.aria": {
    zh: "节拍器",
    ja: "メトロノーム",
    en: "Metronome",
  },
  "header.metro.tip": {
    zh: "节拍器开关（右键调整音量与音色）",
    ja: "メトロノーム切替（右クリックで音量・音色設定）",
    en: "Toggle metronome (Right-click for volume & timbre)",
  },
  "header.metro.settingsAria": {
    zh: "节拍器设置",
    ja: "メトロノーム設定",
    en: "Metronome Settings",
  },
  "header.metro.title": {
    zh: "节拍器",
    ja: "メトロノーム",
    en: "Metronome",
  },
  "header.metro.accentLabel": {
    zh: "重拍",
    ja: "強拍",
    en: "Accent",
  },
  "header.metro.accentOnTip": {
    zh: "强拍重音已开启（每小节首拍高音强调）",
    ja: "強拍アクセントオン（各小節の1拍目を強調）",
    en: "Downbeat accent on (emphasizes beat 1)",
  },
  "header.metro.accentOffTip": {
    zh: "强拍重音已关闭（每拍等重）",
    ja: "強拍アクセントオフ（全拍均一）",
    en: "Downbeat accent off (even beats)",
  },
  "header.metro.previewAria": {
    zh: "试听节拍器",
    ja: "メトロノームを試聴",
    en: "Preview Metronome",
  },
  "header.metro.previewTip": {
    zh: "试听当前音色与音量",
    ja: "現在の音色と音量を試聴",
    en: "Preview current timbre & volume",
  },
  "header.metro.volumeAria": {
    zh: "节拍器音量",
    ja: "メトロノーム音量",
    en: "Metronome Volume",
  },
  "header.metro.volumeTip": {
    zh: "节拍器音量 {pct}%",
    ja: "メトロノーム音量 {pct}%",
    en: "Metronome volume {pct}%",
  },
  "header.metro.timbreAria": {
    zh: "节拍器音色",
    ja: "メトロノーム音色",
    en: "Metronome Timbre",
  },
  "header.metro.timbre.woodblock": {
    zh: "木鱼",
    ja: "ウッド",
    en: "Wood",
  },
  "header.metro.timbre.woodblockTip": {
    zh: "温润木质敲击共鸣（默认）",
    ja: "温かみのあるウッドブロック音（標準）",
    en: "Warm woodblock resonance (default)",
  },
  "header.metro.timbre.click": {
    zh: "清脆",
    ja: "クリック",
    en: "Click",
  },
  "header.metro.timbre.clickTip": {
    zh: "短促高穿透电子点击",
    ja: "キレのある電子クリック音",
    en: "Crisp high-cut electronic click",
  },
  "header.metro.timbre.stick": {
    zh: "鼓棒",
    ja: "スティック",
    en: "Stick",
  },
  "header.metro.timbre.stickTip": {
    zh: "鼓棒敲击边击数拍",
    ja: "ドラムスティックのカウント音",
    en: "Drumstick rimshot count",
  },
  "header.metro.timbre.sine": {
    zh: "柔和",
    ja: "サイン",
    en: "Soft",
  },
  "header.metro.timbre.sineTip": {
    zh: "干净纯正弦滴答声",
    ja: "柔らかな純サイン波ビープ",
    en: "Clean soft sine tone",
  },

  // Voice Selector Popover
  "header.voice.triggerAria": {
    zh: "试听歌姬",
    ja: "試聴歌手",
    en: "Audition Voice",
  },
  "header.voice.triggerMissingVocoderAria": {
    zh: "试听歌姬（{name} 缺少声码器）",
    ja: "試聴歌手（{name} ボコーダー未導入）",
    en: "Audition Voice ({name} missing vocoder)",
  },
  "header.voice.triggerMissingVocoderTip": {
    zh: "当前歌姬「{name}」缺声码器，点击列表项后可一键下载共享声码器",
    ja: "現在の歌手「{name}」はボコーダー未導入です。一覧からクリックして導入できます",
    en: "\"{name}\" needs the shared vocoder. Click it in the list to download.",
  },
  "header.voice.triggerTip": {
    zh: "当前填词语言：{lang}，点击切换三语歌姬与声库中心",
    ja: "現在の歌唱言語：{lang}（クリックで歌手切替・音源ハブへ）",
    en: "Active singing language: {lang}. Click to switch singers or open Voicebank Hub.",
  },
  "header.voice.missingVocoderAria": {
    zh: "{name}（缺声码器，点击后可一键下载共享声码器）",
    ja: "{name}（ボコーダー未導入・クリックで導入）",
    en: "{name} (Missing vocoder, click to download shared vocoder)",
  },
  "header.voice.missingVocoderTip": {
    zh: "「{name}」缺少共享声码器，点击后可一键下载共享声码器",
    ja: "「{name}」は共有ボコーダーが不足しています。クリックで導入できます",
    en: "\"{name}\" is missing the shared vocoder. Click to download it.",
  },
  "header.voice.missingVocoderBadge": {
    zh: "缺声码器",
    ja: "ボコーダー欠",
    en: "No Vocoder",
  },
  "header.voice.pendingDownload": {
    zh: "待下载",
    ja: "未導入",
    en: "Download",
  },
  "header.voice.aiSingerFallback": {
    zh: "AI歌姬",
    ja: "AI歌手",
    en: "AI Singer",
  },
  "header.voice.loading": {
    zh: "载入中",
    ja: "読込中",
    en: "Loading",
  },
  "header.voice.renderLangLabel": {
    zh: "演唱语言",
    ja: "歌唱言語",
    en: "Singing",
  },
  "header.voice.renderLangAria": {
    zh: "演唱语言",
    ja: "歌唱言語",
    en: "Singing Language",
  },
  "header.voice.renderLangActiveTip": {
    zh: "当前轨演唱语言：{lang}",
    ja: "現在トラックの歌唱言語：{lang}",
    en: "Active track singing language: {lang}",
  },
  "header.voice.renderLangSwitchTip": {
    zh: "切换当前轨演唱语言为{lang}（保留兼容的多语歌姬）",
    ja: "現在トラックの歌唱言語を{lang}に切替（対応する多言語歌手を維持）",
    en: "Switch track singing language to {lang} (keeps compatible multilingual singer)",
  },
  "header.voice.renderLangUnsupportedTip": {
    zh: "当前歌姬不支持{lang}，点击将自动切换兼容歌姬或前往声库中心",
    ja: "現在の歌手は{lang}非対応です。クリックで対応歌手へ切替または音源ハブを開きます",
    en: "Current singer does not support {lang}. Click to switch to a compatible singer or open Voicebank Hub.",
  },
  "header.voice.filterAria": {
    zh: "筛选歌姬语言",
    ja: "歌手を言語で絞り込み",
    en: "Filter Singers",
  },
  "header.voice.filterAll": {
    zh: "全部",
    ja: "すべて",
    en: "All",
  },
  "header.voice.searchPlaceholder": {
    zh: "筛选歌姬...",
    ja: "歌手を検索...",
    en: "Filter singers...",
  },
  "header.voice.groupDiffSinger": {
    zh: "DiffSinger 多语歌姬（{count}）",
    ja: "DiffSinger 多言語歌手（{count}）",
    en: "DiffSinger Multilingual ({count})",
  },
  "header.voice.groupVoicevoxReady": {
    zh: "内置 VOICEVOX 歌姬（{count} 音色就绪）",
    ja: "内蔵 VOICEVOX 歌手（{count} 声色準備済）",
    en: "Built-in VOICEVOX ({count} voices)",
  },
  "header.voice.groupVoicevoxWarming": {
    zh: "内置 VOICEVOX 歌姬（模型预热中...）",
    ja: "内蔵 VOICEVOX 歌手（モデル初期化中...）",
    en: "Built-in VOICEVOX (Warming up...)",
  },
  "header.voice.leadTag": {
    zh: "主唱",
    ja: "歌唱",
    en: "Sing",
  },
  "header.voice.groupUtau": {
    zh: "本地 UTAU 声库",
    ja: "ローカル UTAU 音源",
    en: "Local UTAU Voicebank",
  },
  "header.voice.utauItem": {
    zh: "{name}（{count} 音素）",
    ja: "{name}（{count} 音素）",
    en: "{name} ({count} oto)",
  },
  "header.voice.emptyTitle": {
    zh: "尚未安装{lang} DiffSinger 歌姬",
    ja: "{lang} DiffSinger 音源が未導入です",
    en: "No {lang} DiffSinger Singers Installed",
  },
  "header.voice.emptyDescZh": {
    zh: "可前往声库中心按需勾选下载绮萱、Alemon、CHiAKi、苡柠、Ria 等中文开源歌姬。",
    ja: "音源ハブから中国語オープンソース音源（绮萱、Alemon、CHiAKi、苡柠、Ria 等）を自由に導入できます。",
    en: "Open Voicebank Hub to download open-source Chinese singers such as Qixuan, Alemon, CHiAKi, Yining, and Ria.",
  },
  "header.voice.emptyDescEn": {
    zh: "可前往声库中心按需勾选下载 TIGER、Canary、Nishiren Gard、Pururu、Apollo 等英语开源歌姬。",
    ja: "音源ハブから英語オープンソース音源（TIGER、Canary、Nishiren Gard、Pururu、Apollo 等）を自由に導入できます。",
    en: "Open Voicebank Hub to download open-source English singers such as TIGER, Canary, Nishiren Gard, Pururu, and Apollo.",
  },
  "header.voice.openHubForLang": {
    zh: "打开声库中心（{lang}）",
    ja: "音源ハブを開く（{lang}）",
    en: "Open Voicebank Hub ({lang})",
  },
  "header.voice.emptySearch": {
    zh: "未找到匹配歌姬",
    ja: "一致する歌手が見つかりません",
    en: "No matching singers",
  },
  "header.voice.hubTitle": {
    zh: "声库中心",
    ja: "音源ハブ",
    en: "Voicebank Hub",
  },
  "header.voice.hubDownloading": {
    zh: "下载中",
    ja: "DL中",
    en: "Downloading",
  },
  "header.voice.hubInstalledCount": {
    zh: "已装 {count}",
    ja: "導入済 {count}",
    en: "{count} installed",
  },
  "header.voice.hubEmptyMeta": {
    zh: "按需下载 / 导入",
    ja: "DL / インポート",
    en: "Download / Import",
  },

  // BPM & Grid
  "header.bpm.tip": {
    zh: "上下拖动或滚轮调整曲速",
    ja: "上下ドラッグまたはホイールで BPM を調整",
    en: "Drag vertically or scroll to adjust BPM",
  },
  "header.grid.aria": {
    zh: "量化网格",
    ja: "スナップグリッド",
    en: "Snap Grid",
  },
  "header.grid.tip": {
    zh: "切换音符吸附量化网格",
    ja: "ノートのスナップグリッドを切替",
    en: "Cycle note snap quantization grid",
  },
  "header.grid.free": {
    zh: "自由",
    ja: "自由",
    en: "Free",
  },

  // Target Engine & Vocal Rules
  "header.engine.aria": {
    zh: "目标引擎",
    ja: "対象エンジン",
    en: "Target Engine",
  },
  "header.engine.triggerTip": {
    zh: "目标引擎：{name} ({ext})，点击切换填词与发音规则",
    ja: "対象エンジン：{name} ({ext})（クリックで歌詞・発音ルール切替）",
    en: "Target Engine: {name} ({ext}). Click to switch lyric & phoneme rules.",
  },
  "header.engine.vocalGroup": {
    zh: "虚拟歌姬引擎",
    ja: "歌声合成エンジン",
    en: "Vocal Synth Engines",
  },
  "header.engine.scoreGroup": {
    zh: "通用乐谱",
    ja: "汎用楽譜フォーマット",
    en: "Score Formats",
  },
  "header.rules.aria": {
    zh: "声乐规则",
    ja: "歌唱ルール",
    en: "Vocal Rules",
  },
  "header.rules.tip": {
    zh: "声乐与音素规则（当前：{lang}）",
    ja: "歌唱・音素ルール（現在：{lang}）",
    en: "Vocal & Phoneme Rules (Active: {lang})",
  },
  "header.rules.lyricLang": {
    zh: "填词语言",
    ja: "歌詞言語",
    en: "Lyric Language",
  },
  "header.rules.kanaMode": {
    zh: "假名输出形式",
    ja: "仮名出力形式",
    en: "Kana Output",
  },
  "header.rules.sokuon": {
    zh: "促音「っ」处理策略",
    ja: "促音「っ」の処理",
    en: "Sokuon (っ) Strategy",
  },
  "header.rules.sokuon.shortenPrevTip": {
    zh: "微缩前音尾长形成断奏（V4 推荐）",
    ja: "直前のノートを短縮して促音を表現（V4 推奨）",
    en: "Shorten previous note tail for staccato stop (V4 recommended)",
  },
  "header.rules.sokuon.nativeTip": {
    zh: "促音独立占用音符（CeVIO / SV 推荐）",
    ja: "促音を独立ノートとして割り当て（CeVIO / SV 推奨）",
    en: "Assign sokuon to its own note (CeVIO / SV recommended)",
  },
  "header.rules.sokuon.phonemeClTip": {
    zh: "显式写入 cl 音素",
    ja: "cl 音素を明示的に挿入",
    en: "Insert explicit cl phoneme",
  },
  "header.rules.sokuon.dropTip": {
    zh: "忽略促音不占拍",
    ja: "促音を無視して拍を消費しない",
    en: "Ignore sokuon without taking a note",
  },
  "header.rules.choon": {
    zh: "长音棒「ー」策略",
    ja: "長音記号「ー」の処理",
    en: "Choon (ー) Strategy",
  },
  "header.rules.choon.slurTip": {
    zh: "转为当前引擎连音符",
    ja: "対象エンジンのスラー記号に変換",
    en: "Convert to target engine slur symbol",
  },
  "header.rules.choon.expandVowelTip": {
    zh: "展开为前音母音",
    ja: "直前の母音に展開",
    en: "Expand to preceding vowel",
  },
  "header.rules.choon.keepTip": {
    zh: "保持原样长音棒",
    ja: "長音記号「ー」をそのまま維持",
    en: "Keep prolonged sound mark as-is",
  },
  "header.rules.zhDisplay": {
    zh: "中文音符显示",
    ja: "中国語ノート表示",
    en: "Chinese Note Display",
  },
  "header.rules.zhHanzi": {
    zh: "汉字",
    ja: "漢字",
    en: "Hanzi",
  },
  "header.rules.zhPinyin": {
    zh: "拼音",
    ja: "ピンイン",
    en: "Pinyin",
  },
  "header.rules.particlesAndPhonemes": {
    zh: "助词发声与音素显示",
    ja: "助詞発音と音素表示",
    en: "Particles & Phonemes",
  },
  "header.rules.phonemesOnly": {
    zh: "音素标注显示",
    ja: "音素ラベル表示",
    en: "Phoneme Labels",
  },
  "header.rules.particlesTip": {
    zh: "助词 は→わ / へ→え / を→お 自动变音",
    ja: "助詞 は→わ / へ→え / を→お の自動発音変換",
    en: "Auto-convert particles: ha→wa, he→e, wo→o",
  },
  "header.rules.phonemesTip": {
    zh: "在音符下方显示音素标注",
    ja: "ノートの下に音素ラベルを表示",
    en: "Show phoneme labels beneath notes",
  },

  // Right Controls & Window Chrome
  "header.settings.aria": {
    zh: "设置",
    ja: "設定",
    en: "Settings",
  },
  "header.settings.tip": {
    zh: "外观配色、界面语言与声库试听设置",
    ja: "外観・表示言語・音源試聴の設定",
    en: "Appearance, Language & Audio Settings",
  },
  "header.ai.aria": {
    zh: "AI 助手",
    ja: "AI アシスタント",
    en: "AI Assistant",
  },
  "header.ai.busyTip": {
    zh: "Utatan AI 正在处理中：{label}",
    ja: "Utatan AI が処理中：{label}",
    en: "Utatan AI is working: {label}",
  },
  "header.ai.busyDefault": {
    zh: "运行中...",
    ja: "実行中...",
    en: "Working...",
  },
  "header.ai.idleTip": {
    zh: "打开 / 隐藏 AI 助手悬浮窗",
    ja: "AI アシスタントウィンドウの表示切替",
    en: "Toggle AI Assistant Window",
  },
  "header.notepad.aria": {
    zh: "歌词本",
    ja: "歌詞ノート",
    en: "Lyrics Notepad",
  },
  "header.notepad.tip": {
    zh: "打开 / 隐藏独立歌词本悬浮窗",
    ja: "独立歌詞ノートウィンドウの表示切替",
    en: "Toggle Floating Lyric Notepad",
  },
  "header.deck.aria": {
    zh: "乐句槽位栏",
    ja: "フレーズスロット欄",
    en: "Slot Deck",
  },
  "header.deck.tip": {
    zh: "展开 / 收起曲式结构与乐句槽位栏",
    ja: "曲構成・フレーズスロット欄の表示切替",
    en: "Toggle Sections & Phrase Slots",
  },
  "header.win.minimize": {
    zh: "最小化",
    ja: "最小化",
    en: "Minimize",
  },
  "header.win.maximize": {
    zh: "最大化 / 还原",
    ja: "最大化 / 元に戻す",
    en: "Maximize / Restore",
  },
  "header.win.close": {
    zh: "关闭",
    ja: "閉じる",
    en: "Close",
  },

  // ============================================================================
  // TrackDock (track.*)
  // ============================================================================
  "track.dockAria": {
    zh: "多轨混音轨道台",
    ja: "マルチトラックミキサー",
    en: "Multi-Track Mixer",
  },
  "track.backing.cardAria": {
    zh: "伴奏轨",
    ja: "伴奏トラック",
    en: "Backing Track",
  },
  "track.backing.importAria": {
    zh: "导入伴奏音频",
    ja: "伴奏オーディオを読み込み",
    en: "Import Backing Audio",
  },
  "track.backing.importTip": {
    zh: "导入伴奏音频",
    ja: "伴奏オーディオを読み込み",
    en: "Import backing audio",
  },
  "track.backing.replaceTip": {
    zh: "替换伴奏：{name}",
    ja: "伴奏を差し替え：{name}",
    en: "Replace backing: {name}",
  },
  "track.backing.replaceAria": {
    zh: "替换伴奏音频",
    ja: "伴奏オーディオを差し替え",
    en: "Replace Backing Audio",
  },
  "track.backing.replaceBtnTip": {
    zh: "替换伴奏音频",
    ja: "伴奏オーディオを差し替え",
    en: "Replace backing audio",
  },
  "track.backing.removeAria": {
    zh: "移除伴奏音频",
    ja: "伴奏トラックを削除",
    en: "Remove Backing Audio",
  },
  "track.backing.removeTip": {
    zh: "移除伴奏轨",
    ja: "伴奏トラックを削除",
    en: "Remove backing track",
  },
  "track.backing.nameTip": {
    zh: "{name}（{duration}，卷帘波形轨可直接拖动吸附，按住 Ctrl 自由放置）",
    ja: "{name}（{duration}・波形レーンをドラッグで吸着、Ctrl で自由配置）",
    en: "{name} ({duration}. Drag waveform lane to snap; hold Ctrl for free placement)",
  },
  "track.backing.muteAria": {
    zh: "静音伴奏",
    ja: "伴奏をミュート",
    en: "Mute Backing",
  },
  "track.backing.unmuteTip": {
    zh: "取消伴奏静音",
    ja: "伴奏のミュート解除",
    en: "Unmute backing track",
  },
  "track.backing.muteTip": {
    zh: "静音伴奏轨",
    ja: "伴奏トラックをミュート",
    en: "Mute backing track",
  },
  "track.backing.volumeAria": {
    zh: "伴奏音量",
    ja: "伴奏音量",
    en: "Backing Volume",
  },
  "track.backing.volumeTip": {
    zh: "伴奏音量 {pct}%",
    ja: "伴奏音量 {pct}%",
    en: "Backing volume {pct}%",
  },
  "track.backing.alignRowTip": {
    zh: "毫秒级伴奏时间轴对齐（也可直接在卷帘顶部波形轨上左右拖动）",
    ja: "伴奏のミリ秒単位タイミング調整（波形レーン上のドラッグでも調整可能）",
    en: "Millisecond backing timeline alignment (or drag waveform lane directly)",
  },
  "track.backing.shiftEarlierTip": {
    zh: "伴奏提前 {ms}ms",
    ja: "伴奏を {ms}ms 前へ",
    en: "Shift backing earlier by {ms}ms",
  },
  "track.backing.shiftLaterTip": {
    zh: "伴奏延后 {ms}ms",
    ja: "伴奏を {ms}ms 後へ",
    en: "Shift backing later by {ms}ms",
  },
  "track.backing.offsetAria": {
    zh: "伴奏毫秒偏移",
    ja: "伴奏オフセット（ミリ秒）",
    en: "Backing Offset Milliseconds",
  },
  "track.backing.offsetTip": {
    zh: "单击输入毫秒偏移（方向键微调）/ 双击或右键归零 0ms（也可直接拖动卷帘波形轨）",
    ja: "クリックでミリ秒入力（矢印キーで微調整）・ダブルクリック/右クリックで 0ms にリセット",
    en: "Click to enter ms offset (Arrow keys to nudge); double-click or right-click to reset to 0ms",
  },
  "track.backing.snapAria": {
    zh: "伴奏对齐至播放头",
    ja: "伴奏を再生ヘッドに合わせる",
    en: "Align Backing to Playhead",
  },
  "track.backing.snapTip": {
    zh: "将伴奏起点对齐至当前播放头",
    ja: "伴奏の先頭を現在の再生ヘッドに合わせる",
    en: "Align backing start to playhead",
  },
  "track.backing.emptyCardTip": {
    zh: "点击导入伴奏 / 参考音频（支持 .wav / .mp3 / .ogg / .flac / .m4a，亦可直接拖入窗口）",
    ja: "クリックして伴奏 / リファレンス音声を読み込み（.wav / .mp3 / .ogg / .flac / .m4a 対応・ドロップ可）",
    en: "Click to import backing / reference audio (.wav, .mp3, .ogg, .flac, .m4a, or drag & drop)",
  },
  "track.ghost.globalAria": {
    zh: "切换幽灵音符显示",
    ja: "ゴーストノート表示を切替",
    en: "Toggle Ghost Notes",
  },
  "track.ghost.hideGlobalTip": {
    zh: "隐藏卷帘中的他轨参考音符",
    ja: "他トラックのゴーストノートを非表示",
    en: "Hide other tracks' ghost notes",
  },
  "track.ghost.showGlobalTip": {
    zh: "在卷帘中叠加显示他轨半透明参考音符",
    ja: "他トラックの半透明ゴーストノートを表示",
    en: "Show semi-transparent ghost notes from other tracks",
  },
  "track.ghost.trackAria": {
    zh: "切换此轨幽灵音符",
    ja: "このトラックのゴーストノート切替",
    en: "Toggle Track Ghost Notes",
  },
  "track.ghost.hideTrackTip": {
    zh: "隐藏此轨幽灵音符",
    ja: "このトラックのゴーストノートを非表示",
    en: "Hide this track's ghost notes",
  },
  "track.ghost.showTrackTip": {
    zh: "显示此轨幽灵音符",
    ja: "このトラックのゴーストノートを表示",
    en: "Show this track's ghost notes",
  },
  "track.add.aria": {
    zh: "新建人声轨道",
    ja: "ボーカルトラックを追加",
    en: "Add Vocal Track",
  },
  "track.add.tip": {
    zh: "新建人声轨道",
    ja: "ボーカルトラックを追加",
    en: "Add Vocal Track",
  },
  "track.color.aria": {
    zh: "切换音轨颜色",
    ja: "トラック色を切り替え",
    en: "Cycle Track Color",
  },
  "track.color.tip": {
    zh: "点击切换音轨色标",
    ja: "クリックでトラック色を変更",
    en: "Click to cycle track color",
  },
  "track.rename.tip": {
    zh: "双击重命名音轨",
    ja: "ダブルクリックでトラック名を変更",
    en: "Double-click to rename track",
  },
  "track.notesCountTip": {
    zh: "已填词 {filled} / 共 {total} 音符",
    ja: "歌詞入力済 {filled} / 全 {total} ノート",
    en: "{filled} lyricized / {total} notes",
  },
  "track.mute.aria": {
    zh: "静音轨道",
    ja: "トラックをミュート",
    en: "Mute Track",
  },
  "track.mute.unmuteTip": {
    zh: "取消静音",
    ja: "ミュート解除",
    en: "Unmute track",
  },
  "track.mute.muteTip": {
    zh: "静音此轨",
    ja: "このトラックをミュート",
    en: "Mute track",
  },
  "track.solo.aria": {
    zh: "独奏轨道",
    ja: "トラックをソロ",
    en: "Solo Track",
  },
  "track.solo.unsoloTip": {
    zh: "取消独奏",
    ja: "ソロ解除",
    en: "Unsolo track",
  },
  "track.solo.soloTip": {
    zh: "独奏此轨",
    ja: "このトラックをソロ",
    en: "Solo track",
  },
  "track.volume.aria": {
    zh: "轨道音量",
    ja: "トラック音量",
    en: "Track Volume",
  },
  "track.volume.tip": {
    zh: "轨音量 {pct}%",
    ja: "トラック音量 {pct}%",
    en: "Track volume {pct}%",
  },
  "track.duplicate.aria": {
    zh: "复制轨道",
    ja: "トラックを複製",
    en: "Duplicate Track",
  },
  "track.duplicate.tip": {
    zh: "复制轨道",
    ja: "トラックを複製",
    en: "Duplicate track",
  },
  "track.delete.aria": {
    zh: "删除轨道",
    ja: "トラックを削除",
    en: "Delete Track",
  },
  "track.delete.tip": {
    zh: "删除轨道",
    ja: "トラックを削除",
    en: "Delete track",
  },
  "track.align.leftBeatAria": {
    zh: "轨道左移 1 拍",
    ja: "トラックを 1 拍左へ移動",
    en: "Shift Track Left 1 Beat",
  },
  "track.align.leftBeatTip": {
    zh: "整轨音符与槽位左移 1 拍（-{ticks}t）",
    ja: "トラック全体を 1 拍左へ移動（-{ticks}t）",
    en: "Shift track notes & slots left 1 beat (-{ticks}t)",
  },
  "track.align.leftGridAria": {
    zh: "轨道左移 1 格",
    ja: "トラックを 1 グリッド左へ移動",
    en: "Shift Track Left 1 Grid",
  },
  "track.align.leftGridTip": {
    zh: "整轨音符与槽位左移 1 格（-{ticks}t）",
    ja: "トラック全体を 1 グリッド左へ移動（-{ticks}t）",
    en: "Shift track notes & slots left 1 grid (-{ticks}t)",
  },
  "track.align.snapAria": {
    zh: "首音符对齐播放头",
    ja: "先頭ノートを再生ヘッドに合わせる",
    en: "Align Track to Playhead",
  },
  "track.align.snapTip": {
    zh: "将本轨首音符对齐至当前播放头",
    ja: "先頭ノートを現在の再生ヘッドに合わせる",
    en: "Align first note to playhead",
  },
  "track.align.rightGridAria": {
    zh: "轨道右移 1 格",
    ja: "トラックを 1 グリッド右へ移動",
    en: "Shift Track Right 1 Grid",
  },
  "track.align.rightGridTip": {
    zh: "整轨音符与槽位右移 1 格（+{ticks}t）",
    ja: "トラック全体を 1 グリッド右へ移動（+{ticks}t）",
    en: "Shift track notes & slots right 1 grid (+{ticks}t)",
  },
  "track.align.rightBeatAria": {
    zh: "轨道右移 1 拍",
    ja: "トラックを 1 拍右へ移動",
    en: "Shift Track Right 1 Beat",
  },
  "track.align.rightBeatTip": {
    zh: "整轨音符与槽位右移 1 拍（+{ticks}t）",
    ja: "トラック全体を 1 拍右へ移動（+{ticks}t）",
    en: "Shift track notes & slots right 1 beat (+{ticks}t)",
  },
  "track.singer.aria": {
    zh: "轨道 AI 歌姬",
    ja: "トラック AI 歌手",
    en: "Track AI Singer",
  },
  "track.singer.defaultFallback": {
    zh: "默认歌姬",
    ja: "既定の歌手",
    en: "Default Singer",
  },
  "track.singer.globalOption": {
    zh: "全局 · {label}",
    ja: "全体設定 · {label}",
    en: "Global · {label}",
  },
  "track.singer.missingOption": {
    zh: "未下载 · {id}",
    ja: "未導入 · {id}",
    en: "Not installed · {id}",
  },
  "track.singer.groupDiffSinger": {
    zh: "DiffSinger 多语歌姬",
    ja: "DiffSinger 多言語歌手",
    en: "DiffSinger Multilingual",
  },
  "track.singer.groupVoicevox": {
    zh: "VOICEVOX 内置歌姬",
    ja: "VOICEVOX 内蔵歌手",
    en: "VOICEVOX Built-in",
  },
  "track.lang.aria": {
    zh: "轨道演唱语言",
    ja: "トラック歌唱言語",
    en: "Track Singing Language",
  },
  "track.lang.activeTip": {
    zh: "本轨演唱语言：{lang}",
    ja: "このトラックの歌唱言語：{lang}",
    en: "Track singing language: {lang}",
  },
  "track.lang.switchTip": {
    zh: "切换本轨演唱语言为{lang}",
    ja: "このトラックの歌唱言語を{lang}に切替",
    en: "Switch track singing language to {lang}",
  },

  // ============================================================================
  // UpdateDialog (update.*)
  // ============================================================================
  "update.mode.installed": {
    zh: "安装版",
    ja: "インストール版",
    en: "Installer",
  },
  "update.mode.portable": {
    zh: "便携版",
    ja: "ポータブル版",
    en: "Portable",
  },
  "update.mode.dev": {
    zh: "开发版",
    ja: "開発版",
    en: "Dev Build",
  },
  "update.notesFallback": {
    zh: "GitHub 已发布 Utatan v{version} 正式版本。",
    ja: "GitHub で Utatan v{version} が公開されました。",
    en: "Utatan v{version} has been released on GitHub.",
  },
  "update.title": {
    zh: "发现新版本 v{current} → v{next}",
    ja: "新しいバージョン v{current} → v{next}",
    en: "Update Available v{current} → v{next}",
  },
  "update.close": {
    zh: "关闭更新弹窗",
    ja: "更新ダイアログを閉じる",
    en: "Close Update Dialog",
  },
  "update.packageMeta": {
    zh: "更新包：{name}（{size}）· 自动执行 SHA-256 完整性校验",
    ja: "パッケージ：{name}（{size}）· SHA-256 整合性チェック自動実行",
    en: "Package: {name} ({size}) · Automatic SHA-256 verification",
  },
  "update.progress.downloadingLabel": {
    zh: "正在下载更新包",
    ja: "更新パッケージをダウンロード中",
    en: "Downloading update",
  },
  "update.progress.verifying": {
    zh: "正在校验 SHA-256 完整性与签名身份...",
    ja: "SHA-256 チェックサムと署名を検証中...",
    en: "Verifying SHA-256 integrity and signature...",
  },
  "update.progress.extracting": {
    zh: "正在安全解压便携版更新包...",
    ja: "ポータブル版更新パッケージを展開中...",
    en: "Extracting portable update archive...",
  },
  "update.progress.installing": {
    zh: "校验通过，正在应用更新并准备重启...",
    ja: "検証完了。更新を適用し再起動を準備中...",
    en: "Verified. Applying update and preparing to restart...",
  },
  "update.openRelease": {
    zh: "前往发布页",
    ja: "リリースページ",
    en: "Release Page",
  },
  "update.cancelDownload": {
    zh: "取消下载",
    ja: "ダウンロード中止",
    en: "Cancel Download",
  },
  "update.ignoreVersion": {
    zh: "忽略此版本",
    ja: "この版をスキップ",
    en: "Skip Version",
  },
  "update.downloadAndInstall": {
    zh: "立即下载并更新",
    ja: "ダウンロードして更新",
    en: "Download & Update",
  },

  // ============================================================================
  // VoicebankHubModal (voicebank.*)
  // ============================================================================
  "voicebank.title": {
    zh: "声库中心",
    ja: "音源ハブ",
    en: "Voicebank Hub",
  },
  "voicebank.onnxReadyProvider": {
    zh: "DiffSinger ONNX 就绪 · {provider}",
    ja: "DiffSinger ONNX 準備完了 · {provider}",
    en: "DiffSinger ONNX Ready · {provider}",
  },
  "voicebank.onnxReady": {
    zh: "DiffSinger ONNX 就绪",
    ja: "DiffSinger ONNX 準備完了",
    en: "DiffSinger ONNX Ready",
  },
  "voicebank.onnxNotReady": {
    zh: "ONNX 引擎未就绪",
    ja: "ONNX エンジン未準備",
    en: "ONNX Engine Not Ready",
  },
  "voicebank.importZip.aria": {
    zh: "导入本地声库压缩包",
    ja: "ローカル音源アーカイブをインポート",
    en: "Import Local Zip",
  },
  "voicebank.importZip.tip": {
    zh: "导入本地 DiffSinger 声库压缩包（.zip / .oudep）",
    ja: "ローカルの DiffSinger 音源アーカイブをインポート（.zip / .oudep）",
    en: "Import local DiffSinger archive (.zip / .oudep)",
  },
  "voicebank.importZip.desktopOnly": {
    zh: "请在桌面客户端中使用本地压缩包导入",
    ja: "アーカイブのローカル導入はデスクトップ版で利用できます",
    en: "Local archive import is available in the desktop app",
  },
  "voicebank.importDir.aria": {
    zh: "导入本地声库文件夹",
    ja: "ローカル音源フォルダをインポート",
    en: "Import Local Folder",
  },
  "voicebank.importDir.tip": {
    zh: "导入本地已解压的 DiffSinger 声库文件夹",
    ja: "展開済みの DiffSinger 音源フォルダをインポート",
    en: "Import extracted local DiffSinger voicebank folder",
  },
  "voicebank.importDir.desktopOnly": {
    zh: "请在桌面客户端中使用本地文件夹导入",
    ja: "フォルダのローカル導入はデスクトップ版で利用できます",
    en: "Local folder import is available in the desktop app",
  },
  "voicebank.refresh.aria": {
    zh: "刷新声库目录",
    ja: "音源カタログを更新",
    en: "Refresh Catalog",
  },
  "voicebank.refresh.tip": {
    zh: "刷新远程官方声库目录",
    ja: "リモートの公式音源カタログを更新",
    en: "Refresh remote official voicebank catalog",
  },
  "voicebank.close.aria": {
    zh: "关闭声库中心",
    ja: "音源ハブを閉じる",
    en: "Close Voicebank Hub",
  },
  "voicebank.close.tip": {
    zh: "关闭声库中心",
    ja: "音源ハブを閉じる",
    en: "Close Voicebank Hub",
  },
  "voicebank.filter.all": {
    zh: "全部",
    ja: "すべて",
    en: "All",
  },
  "voicebank.filter.zh": {
    zh: "中文",
    ja: "中国語",
    en: "Chinese",
  },
  "voicebank.filter.en": {
    zh: "英语",
    ja: "英語",
    en: "English",
  },
  "voicebank.filter.ja": {
    zh: "日语",
    ja: "日本語",
    en: "Japanese",
  },
  "voicebank.filter.installed": {
    zh: "已安装",
    ja: "導入済",
    en: "Installed",
  },
  "voicebank.searchAria": {
    zh: "搜索声库",
    ja: "音源を検索",
    en: "Search Voicebanks",
  },
  "voicebank.searchPlaceholder": {
    zh: "搜索声库、作者或音色...",
    ja: "音源・作者・スタイルを検索...",
    en: "Search voicebanks, authors, styles...",
  },
  "voicebank.installedSummary": {
    zh: "已安装 {count} 个多语声库",
    ja: "多言語音源 {count} 件導入済",
    en: "{count} multilingual banks installed",
  },
  "voicebank.vocoder.title": {
    zh: "共享声码器 · {name}",
    ja: "共有ボコーダー · {name}",
    en: "Shared Vocoder · {name}",
  },
  "voicebank.vocoder.readyDesc": {
    zh: "已就绪，所有已下载 DiffSinger 歌姬共享复用",
    ja: "準備完了。すべての DiffSinger 音源で共有されます",
    en: "Ready. Shared across all downloaded DiffSinger singers.",
  },
  "voicebank.vocoder.downloadingDesc": {
    zh: "正在下载并安装共享声码器...",
    ja: "共有ボコーダーをダウンロード・導入中...",
    en: "Downloading and installing shared vocoder...",
  },
  "voicebank.vocoder.autoDesc": {
    zh: "首次下载声库时自动随队安装（约 {size}）",
    ja: "初回音源ダウンロード時に自動導入（約 {size}）",
    en: "Installed automatically with your first voicebank (~{size})",
  },
  "voicebank.vocoder.cancelTip": {
    zh: "取消声码器下载",
    ja: "ボコーダーのDLを中止",
    en: "Cancel vocoder download",
  },
  "voicebank.vocoder.readyBadge": {
    zh: "已就绪",
    ja: "準備完了",
    en: "Ready",
  },
  "voicebank.vocoder.downloadTip": {
    zh: "立即单独下载共享声码器 pc_nsf_hifigan",
    ja: "共有ボコーダー pc_nsf_hifigan を単独でダウンロード",
    en: "Download shared vocoder pc_nsf_hifigan now",
  },
  "voicebank.phase.queued": {
    zh: "排队中",
    ja: "待機中",
    en: "Queued",
  },
  "voicebank.phase.queuedShort": {
    zh: "排队",
    ja: "待機",
    en: "Wait",
  },
  "voicebank.phase.extracting": {
    zh: "解压安装中",
    ja: "展開・導入中",
    en: "Extracting",
  },
  "voicebank.phase.verifying": {
    zh: "校验中",
    ja: "検証中",
    en: "Verifying",
  },
  "voicebank.phase.downloadingPct": {
    zh: "下载中 {pct}%",
    ja: "DL中 {pct}%",
    en: "Downloading {pct}%",
  },
  "voicebank.phase.downloading": {
    zh: "下载中",
    ja: "DL中",
    en: "Downloading",
  },
  "voicebank.phase.error": {
    zh: "下载失败",
    ja: "DL失敗",
    en: "Failed",
  },
  "voicebank.phase.cancelled": {
    zh: "已取消",
    ja: "キャンセル済",
    en: "Cancelled",
  },
  "voicebank.local.author": {
    zh: "本地导入",
    ja: "ローカル導入",
    en: "Local Import",
  },
  "voicebank.local.style": {
    zh: "本地导入的 DiffSinger 声库",
    ja: "ローカルから導入された DiffSinger 音源",
    en: "Locally imported DiffSinger voicebank",
  },
  "voicebank.local.license": {
    zh: "本地声库",
    ja: "ローカル音源",
    en: "Local Voicebank",
  },
  "voicebank.loading": {
    zh: "正在读取声库目录...",
    ja: "音源カタログを読み込み中...",
    en: "Loading voicebank catalog...",
  },
  "voicebank.empty": {
    zh: "当前筛选条件下暂无可用声库条目",
    ja: "現在の条件に一致する音源がありません",
    en: "No voicebanks match the current filter",
  },
  "voicebank.refreshBtn": {
    zh: "刷新目录",
    ja: "カタログを更新",
    en: "Refresh Catalog",
  },
  "voicebank.card.selectTip": {
    zh: "勾选加入批量下载队列",
    ja: "一括ダウンロードキューに追加",
    en: "Select for batch download",
  },
  "voicebank.card.localReadyTip": {
    zh: "本地导入声库（已就绪）",
    ja: "ローカル導入音源（準備完了）",
    en: "Locally imported voicebank (ready)",
  },
  "voicebank.card.installedTip": {
    zh: "已下载安装",
    ja: "ダウンロード導入済",
    en: "Downloaded & installed",
  },
  "voicebank.card.licenseTip": {
    zh: "协议 / 署名提示：{license}",
    ja: "ライセンス / クレジット：{license}",
    en: "License / Credit: {license}",
  },
  "voicebank.card.speakersCount": {
    zh: "{count} 声线",
    ja: "{count} スタイル",
    en: "{count} speakers",
  },
  "voicebank.card.cancelDownload": {
    zh: "取消下载",
    ja: "ダウンロード中止",
    en: "Cancel download",
  },
  "voicebank.card.inUse": {
    zh: "使用中",
    ja: "使用中",
    en: "Active",
  },
  "voicebank.card.useAudition": {
    zh: "选用试听",
    ja: "試聴に使う",
    en: "Use Singer",
  },
  "voicebank.card.confirmUninstallTip": {
    zh: "确认卸载并删除本地声库文件",
    ja: "アンインストールしてローカルファイルを削除",
    en: "Confirm uninstall and delete local files",
  },
  "voicebank.card.cancelUninstallTip": {
    zh: "取消卸载",
    ja: "アンインストールをキャンセル",
    en: "Cancel uninstall",
  },
  "voicebank.card.uninstallTip": {
    zh: "卸载此声库",
    ja: "この音源をアンインストール",
    en: "Uninstall this voicebank",
  },
  "voicebank.card.uninstalled": {
    zh: "未安装",
    ja: "未導入",
    en: "Not installed",
  },
  "voicebank.card.downloadTip": {
    zh: "下载 {name}",
    ja: "{name} をダウンロード",
    en: "Download {name}",
  },
  "voicebank.card.retry": {
    zh: "重试",
    ja: "再試行",
    en: "Retry",
  },
  "voicebank.card.download": {
    zh: "下载",
    ja: "DL",
    en: "Download",
  },
  "voicebank.footer.deselectAll": {
    zh: "取消全选",
    ja: "選択解除",
    en: "Deselect All",
  },
  "voicebank.footer.selectAllVisible": {
    zh: "全选当前未装",
    ja: "未導入を全選択",
    en: "Select Uninstalled",
  },
  "voicebank.footer.mirrorTip": {
    zh: "直连受阻时自动回退至 GitHub / HuggingFace 镜像源",
    ja: "直接接続できない場合、GitHub / HuggingFace ミラーへ自動フォールバック",
    en: "Automatically fall back to GitHub / HuggingFace mirrors if direct download fails",
  },
  "voicebank.footer.mirrorLabel": {
    zh: "镜像回退",
    ja: "ミラー併用",
    en: "Mirrors",
  },
  "voicebank.footer.selectedStat": {
    zh: "已选 {count} 项 · {size}",
    ja: "{count} 件選択中 · {size}",
    en: "{count} selected · {size}",
  },
  "voicebank.footer.vocoderExtra": {
    zh: " + 声码器 {size}",
    ja: " + ボコーダー {size}",
    en: " + vocoder {size}",
  },
  "voicebank.footer.cancelAll": {
    zh: "取消全部",
    ja: "すべて中止",
    en: "Cancel All",
  },
  "voicebank.footer.downloadSelected": {
    zh: "下载选中声库",
    ja: "選択音源をダウンロード",
    en: "Download Selected",
  },
  "voicebank.footer.downloadSelectedCount": {
    zh: "下载选中声库（{count}）",
    ja: "選択音源をダウンロード（{count}）",
    en: "Download Selected ({count})",
  },

  // ============================================================================
  // Shortcuts Registry (shortcut.*)
  // ============================================================================
  "shortcut.unbound": {
    zh: "未绑定",
    ja: "未割り当て",
    en: "Unbound",
  },
  "shortcut.cat.note": {
    zh: "音符编辑",
    ja: "ノート編集",
    en: "Note Editing",
  },
  "shortcut.cat.tool": {
    zh: "编辑工具",
    ja: "編集ツール",
    en: "Edit Tools",
  },
  "shortcut.cat.curve": {
    zh: "曲线与表现力",
    ja: "カーブ・表現力",
    en: "Curves & Expression",
  },
  "shortcut.cat.transport": {
    zh: "播放与走带",
    ja: "再生・トランスポート",
    en: "Transport & Playback",
  },
  "shortcut.cat.project": {
    zh: "工程与撤销",
    ja: "プロジェクト・履歴",
    en: "Project & History",
  },
  "shortcut.cat.view": {
    zh: "工作区视图",
    ja: "ワークスペース表示",
    en: "Workspace View",
  },
  "shortcut.preset.utatan": {
    zh: "Utatan 默认",
    ja: "Utatan 標準",
    en: "Utatan Default",
  },
  "shortcut.preset.daw_studio": {
    zh: "DAW 常用（Cubase / SynthV 风格）",
    ja: "DAW標準（Cubase / SynthV 風）",
    en: "DAW Standard (Cubase / SynthV)",
  },

  // Shortcut Actions
  "shortcut.action.note.delete": {
    zh: "删除选中音符",
    ja: "選択ノートを削除",
    en: "Delete Selected Notes",
  },
  "shortcut.action.note.transposeUp": {
    zh: "升高半音",
    ja: "半音上げる",
    en: "Transpose Up Semitone",
  },
  "shortcut.action.note.transposeDown": {
    zh: "降低半音",
    ja: "半音下げる",
    en: "Transpose Down Semitone",
  },
  "shortcut.action.note.octaveUp": {
    zh: "升高八度",
    ja: "1オクターブ上げる",
    en: "Transpose Up Octave",
  },
  "shortcut.action.note.octaveDown": {
    zh: "降低八度",
    ja: "1オクターブ下げる",
    en: "Transpose Down Octave",
  },
  "shortcut.action.note.nudgeLeft": {
    zh: "左移一格",
    ja: "1グリッド左へ移動",
    en: "Nudge Left 1 Grid",
  },
  "shortcut.action.note.nudgeRight": {
    zh: "右移一格",
    ja: "1グリッド右へ移動",
    en: "Nudge Right 1 Grid",
  },
  "shortcut.action.note.lengthen": {
    zh: "延长音符时值（+1 格）",
    ja: "ノート長を延長（+1グリッド）",
    en: "Lengthen Note (+1 Grid)",
  },
  "shortcut.action.note.shorten": {
    zh: "缩短音符时值（-1 格）",
    ja: "ノート長を短縮（-1グリッド）",
    en: "Shorten Note (-1 Grid)",
  },
  "shortcut.action.note.quantize": {
    zh: "量化对齐至当前网格",
    ja: "現在のグリッドにクオンタイズ",
    en: "Quantize to Current Grid",
  },
  "shortcut.action.note.splitHalf": {
    zh: "对半切分选中音符",
    ja: "選択ノートを2等分",
    en: "Split Selected Notes in Half",
  },
  "shortcut.action.note.mergeSelected": {
    zh: "合并选中的相邻音符",
    ja: "選択中の隣接ノートを結合",
    en: "Merge Adjacent Selected Notes",
  },
  "shortcut.action.note.toggleLock": {
    zh: "锁定 / 解锁选中音符",
    ja: "選択ノートをロック / 解除",
    en: "Lock / Unlock Selected Notes",
  },
  "shortcut.action.note.copy": {
    zh: "复制选中音符",
    ja: "選択ノートをコピー",
    en: "Copy Selected Notes",
  },
  "shortcut.action.note.paste": {
    zh: "在播放头粘贴音符",
    ja: "再生ヘッド位置に貼り付け",
    en: "Paste Notes at Playhead",
  },
  "shortcut.action.note.duplicate": {
    zh: "向后连贴复制音符",
    ja: "選択ノートを後方へ複製",
    en: "Duplicate Notes",
  },
  "shortcut.action.note.selectAll": {
    zh: "全选当前乐句 / 整轨",
    ja: "現在のフレーズ / トラック全選択",
    en: "Select All in Phrase / Track",
  },
  "shortcut.action.tool.select": {
    zh: "选择 / 移动工具",
    ja: "選択・移動ツール",
    en: "Select / Move Tool",
  },
  "shortcut.action.tool.split": {
    zh: "音符切分工具",
    ja: "ノート分割ツール",
    en: "Note Split Tool",
  },
  "shortcut.action.tool.merge": {
    zh: "音符合并工具",
    ja: "ノート結合ツール",
    en: "Note Merge Tool",
  },
  "shortcut.action.tool.draw": {
    zh: "音符绘制工具",
    ja: "ノート描画ツール",
    en: "Note Draw Tool",
  },
  "shortcut.action.tool.slotSlice": {
    zh: "乐句槽位切分工具",
    ja: "フレーズスロット分割ツール",
    en: "Phrase Slot Slice Tool",
  },
  "shortcut.action.tool.pitchPen": {
    zh: "音高画笔工具",
    ja: "ピッチペンツール",
    en: "Pitch Pen Tool",
  },
  "shortcut.action.tool.pitchAnchor": {
    zh: "智能音高锚点工具",
    ja: "スマートピッチ制御点ツール",
    en: "Smart Pitch Anchor Tool",
  },
  "shortcut.action.tool.pitchSmooth": {
    zh: "曲线平滑笔工具",
    ja: "カーブ平滑ブラシツール",
    en: "Curve Smooth Brush Tool",
  },
  "shortcut.action.tool.pitchEraser": {
    zh: "曲线橡皮擦工具",
    ja: "カーブ消しゴムツール",
    en: "Curve Eraser Tool",
  },
  "shortcut.action.curve.aiRetake": {
    zh: "选区 AI 重抽表现力",
    ja: "選択範囲のAIリテイク",
    en: "AI Retake Selection",
  },
  "shortcut.action.transport.playPause": {
    zh: "播放 / 暂停",
    ja: "再生 / 停止",
    en: "Play / Pause",
  },
  "shortcut.action.transport.toggleLoop": {
    zh: "循环播放开关",
    ja: "ループ再生の切替",
    en: "Toggle Loop Playback",
  },
  "shortcut.action.transport.toggleRange": {
    zh: "区间限制开关",
    ja: "再生範囲の切替",
    en: "Toggle Playback Range",
  },
  "shortcut.action.transport.toggleMetronome": {
    zh: "节拍器开关",
    ja: "メトロノームの切替",
    en: "Toggle Metronome",
  },
  "shortcut.action.project.save": {
    zh: "保存 Utatan 工程 (.utatan)",
    ja: "Utatan プロジェクトを保存 (.utatan)",
    en: "Save Utatan Project (.utatan)",
  },
  "shortcut.action.project.undo": {
    zh: "撤销",
    ja: "元に戻す",
    en: "Undo",
  },
  "shortcut.action.project.redo": {
    zh: "重做",
    ja: "やり直し",
    en: "Redo",
  },
  "shortcut.action.view.toggleTrackDock": {
    zh: "展开 / 收起多轨轨道台",
    ja: "トラック一覧の表示切替",
    en: "Toggle Track Dock",
  },
  "shortcut.action.view.toggleDeck": {
    zh: "展开 / 收起乐句槽位栏",
    ja: "フレーズスロット欄の表示切替",
    en: "Toggle Phrase Slot Deck",
  },
  "shortcut.action.view.toggleNotepad": {
    zh: "展开 / 收起歌词本 / 笔记本",
    ja: "歌詞ノートの表示切替",
    en: "Toggle Lyric Notepad",
  },
  "shortcut.action.view.toggleAiChat": {
    zh: "打开 / 隐藏 AI 助手悬浮窗",
    ja: "AIアシスタントウィンドウの表示切替",
    en: "Toggle AI Assistant Window",
  },
  "shortcut.action.view.toggleVelocity": {
    zh: "展开 / 收起表现力曲线面板",
    ja: "表現力カーブパネルの表示切替",
    en: "Toggle Expression Curves",
  },
  "shortcut.action.view.togglePitchOverlay": {
    zh: "显示 / 隐藏音高曲线叠层",
    ja: "ピッチカーブ表示の切替",
    en: "Toggle Pitch Curve Overlay",
  },
  "shortcut.action.view.toggleSpotlight": {
    zh: "当前乐句聚光灯开关",
    ja: "フレーズスポットライトの切替",
    en: "Toggle Phrase Spotlight",
  },
  "shortcut.action.view.togglePhonemes": {
    zh: "显示 / 隐藏音素标注",
    ja: "音素表示の切替",
    en: "Toggle Phoneme Labels",
  },

  // ============================================================================
  // Expression & Pitch Curves (curve.*)
  // ============================================================================
  "curve.ch.pitch_dev.short": {
    zh: "音",
    ja: "音",
    en: "PIT",
  },
  "curve.ch.pitch_dev.name": {
    zh: "音高偏移",
    ja: "ピッチ偏差",
    en: "Pitch Deviation",
  },
  "curve.ch.pitch_dev.desc": {
    zh: "相对基础音高的音高偏移量（音分）",
    ja: "基準ピッチに対する相対ピッチ偏差（セント）",
    en: "Relative pitch offset from base pitch (cents)",
  },
  "curve.ch.pitch_abs.short": {
    zh: "绝",
    ja: "絶",
    en: "ABS",
  },
  "curve.ch.pitch_abs.name": {
    zh: "绝对音高",
    ja: "絶対ピッチ",
    en: "Absolute Pitch",
  },
  "curve.ch.pitch_abs.desc": {
    zh: "直接绘制绝对音高轨迹（音分）",
    ja: "絶対ピッチ軌跡を直接描画（セント）",
    en: "Direct absolute pitch contour (cents)",
  },
  "curve.ch.vibrato_depth.short": {
    zh: "颤",
    ja: "ビ",
    en: "VIB",
  },
  "curve.ch.vibrato_depth.name": {
    zh: "颤音深度",
    ja: "ビブラート深度",
    en: "Vibrato Depth",
  },
  "curve.ch.vibrato_depth.desc": {
    zh: "颤音振幅深度（音分）",
    ja: "ビブラートの振幅深度（セント）",
    en: "Vibrato pitch modulation depth (cents)",
  },
  "curve.ch.vibrato_rate.short": {
    zh: "频",
    ja: "速",
    en: "VRT",
  },
  "curve.ch.vibrato_rate.name": {
    zh: "颤音频率",
    ja: "ビブラート速度",
    en: "Vibrato Rate",
  },
  "curve.ch.vibrato_rate.desc": {
    zh: "颤音每秒周期频率（Hz）",
    ja: "ビブラートの周期周波数（Hz）",
    en: "Vibrato oscillation frequency (Hz)",
  },
  "curve.ch.expr.short": {
    zh: "表",
    ja: "表",
    en: "EXP",
  },
  "curve.ch.expr.name": {
    zh: "AI表现力",
    ja: "AI表現力",
    en: "Expressiveness",
  },
  "curve.ch.expr.desc": {
    zh: "AI 歌唱起伏与情感表现强度",
    ja: "AI歌唱の抑揚・表現強度",
    en: "AI vocal inflection and expressiveness scale",
  },
  "curve.ch.dynamics.short": {
    zh: "强",
    ja: "強",
    en: "DYN",
  },
  "curve.ch.dynamics.name": {
    zh: "动态强弱",
    ja: "ダイナミクス",
    en: "Dynamics",
  },
  "curve.ch.dynamics.desc": {
    zh: "响度动态与强弱起伏（dB）",
    ja: "音量ダイナミクス・強弱変化（dB）",
    en: "Loudness dynamics contour (dB)",
  },
  "curve.ch.tension.short": {
    zh: "张",
    ja: "張",
    en: "TEN",
  },
  "curve.ch.tension.name": {
    zh: "声带张力",
    ja: "テンション",
    en: "Tension",
  },
  "curve.ch.tension.desc": {
    zh: "声带紧绷度与发声张力",
    ja: "声帯の張り・発声テンション",
    en: "Vocal fold tension and brightness",
  },
  "curve.ch.breathiness.short": {
    zh: "气",
    ja: "息",
    en: "BRE",
  },
  "curve.ch.breathiness.name": {
    zh: "气声度",
    ja: "ブレシネス",
    en: "Breathiness",
  },
  "curve.ch.breathiness.desc": {
    zh: "气声与空气感成分比例",
    ja: "息漏れ・エアリー感の成分",
    en: "Airy breathiness component",
  },
  "curve.ch.voicing.short": {
    zh: "浊",
    ja: "声",
    en: "VOI",
  },
  "curve.ch.voicing.name": {
    zh: "清浊/耳语",
    ja: "有声度",
    en: "Voicing",
  },
  "curve.ch.voicing.desc": {
    zh: "有声发声与轻声耳语比例",
    ja: "有声成分とウィスパーの比率",
    en: "Voiced-to-whisper balance",
  },
  "curve.ch.gender.short": {
    zh: "明",
    ja: "性",
    en: "GEN",
  },
  "curve.ch.gender.name": {
    zh: "声线明暗",
    ja: "ジェンダー",
    en: "Gender",
  },
  "curve.ch.gender.desc": {
    zh: "共振峰偏移与声线明暗度",
    ja: "フォルマント移動による声質の明暗",
    en: "Formant shift and vocal timbre brightness",
  },
  "curve.ch.velocity.short": {
    zh: "咬",
    ja: "子",
    en: "VEL",
  },
  "curve.ch.velocity.name": {
    zh: "咬字速度",
    ja: "子音速度",
    en: "Velocity",
  },
  "curve.ch.velocity.desc": {
    zh: "辅音发声与咬字速率倍率",
    ja: "子音の発音速度・アタック倍率",
    en: "Consonant articulation speed multiplier",
  },
  "curve.ch.growl.short": {
    zh: "怒",
    ja: "唸",
    en: "GRW",
  },
  "curve.ch.growl.name": {
    zh: "嘶吼怒音",
    ja: "グロウル",
    en: "Growl",
  },
  "curve.ch.growl.desc": {
    zh: "嘶吼与粗砺喉音质感强度",
    ja: "グロウル・がなり表現の強度",
    en: "Vocal growl and rasp intensity",
  },
  "curve.ch.timbre_morph.short": {
    zh: "融",
    ja: "融",
    en: "MRP",
  },
  "curve.ch.timbre_morph.name": {
    zh: "音色融合",
    ja: "声色モーフィング",
    en: "Timbre Morph",
  },
  "curve.ch.timbre_morph.desc": {
    zh: "与目标声线融合的混合比例",
    ja: "ターゲット声色とのモーフィング比率",
    en: "Blend ratio toward target speaker timbre",
  },
  "curve.ch.note_velocity.short": {
    zh: "力",
    ja: "力",
    en: "NLV",
  },
  "curve.ch.note_velocity.name": {
    zh: "音符力度",
    ja: "ベロシティ",
    en: "Note Velocity",
  },
  "curve.ch.note_velocity.desc": {
    zh: "单音符 MIDI 触发力度（1–127）",
    ja: "ノートごとのベロシティ値（1〜127）",
    en: "Per-note MIDI velocity (1-127)",
  },
  "curve.unit.cents": {
    zh: "音分",
    ja: "セント",
    en: "cents",
  },
  "curve.unit.hz": {
    zh: "赫兹",
    ja: "Hz",
    en: "Hz",
  },
  "curve.unit.db": {
    zh: "分贝",
    ja: "dB",
    en: "dB",
  },
  "curve.unit.ratio": {
    zh: "倍率",
    ja: "倍",
    en: "x",
  },
  "curve.unit.percent": {
    zh: "%",
    ja: "%",
    en: "%",
  },
});
