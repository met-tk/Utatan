import { defineMessages } from "../types";

export const EDITOR_MESSAGES = defineMessages({
  // ==================== App.tsx ====================
  "app.listSeparator": {
    zh: "、",
    ja: "、",
    en: ", ",
  },
  "app.lyricLang.ja": {
    zh: "日语",
    ja: "日本語",
    en: "Japanese",
  },
  "app.lyricLang.zh": {
    zh: "中文",
    ja: "中国語",
    en: "Chinese",
  },
  "app.lyricLang.en": {
    zh: "英语",
    ja: "英語",
    en: "English",
  },

  "app.toast.vocoderDownloadStarted": {
    zh: "已开始下载共享声码器（约 50 MB）",
    ja: "共有ボコーダーのダウンロードを開始しました（約 50 MB）",
    en: "Started downloading shared vocoder (~50 MB)",
  },
  "app.toast.voicebankQueued": {
    zh: "已加入下载队列（{count} 项）",
    ja: "ダウンロードキューに追加しました（{count} 件）",
    en: "Added to download queue ({count})",
  },
  "app.toast.voicebankDownloadFailed": {
    zh: "启动声库下载失败：{error}",
    ja: "ボイスバンクのダウンロード開始に失敗しました：{error}",
    en: "Failed to start voicebank download: {error}",
  },
  "app.toast.vocoderDownloadingAudition": {
    zh: "「{name}」的共享声码器正在下载中，当前试听已临时回退",
    ja: "「{name}」の共有ボコーダーをダウンロード中です。試聴は一時的にフォールバックしました",
    en: "Shared vocoder for \"{name}\" is downloading; audition temporarily fell back",
  },
  "app.toast.vocoderDownloadingSelect": {
    zh: "「{name}」的共享声码器正在下载中，完成后即可发声",
    ja: "「{name}」の共有ボコーダーをダウンロード中です。完了後に発声できます",
    en: "Shared vocoder for \"{name}\" is downloading; playback will be ready once finished",
  },
  "app.toast.vocoderMissingAudition": {
    zh: "「{name}」缺少共享声码器（约 50 MB），当前试听已临时回退",
    ja: "「{name}」には共有ボコーダー（約 50 MB）が必要です。試聴は一時的にフォールバックしました",
    en: "\"{name}\" requires the shared vocoder (~50 MB); audition temporarily fell back",
  },
  "app.toast.vocoderMissingSelect": {
    zh: "「{name}」需要先下载共享声码器（约 50 MB）才能发声",
    ja: "「{name}」を発声するには共有ボコーダー（約 50 MB）のダウンロードが必要です",
    en: "\"{name}\" needs the shared vocoder (~50 MB) before singing",
  },
  "app.toast.newBlankProject": {
    zh: "已新建空白工程",
    ja: "新規空プロジェクトを作成しました",
    en: "Created new blank project",
  },
  "app.toast.trackCreated": {
    zh: "已新建轨道：{name}",
    ja: "トラックを作成しました：{name}",
    en: "Created track: {name}",
  },
  "app.toast.trackDuplicated": {
    zh: "已复制轨道：{name}",
    ja: "トラックを複製しました：{name}",
    en: "Duplicated track: {name}",
  },
  "app.toast.noVoicebankForLang": {
    zh: "当前未安装支持{lang}的歌姬，已切换为{lang}填词",
    ja: "{lang}対応のボイスバンクが未インストールのため、{lang}の歌詞入力に切り替えました",
    en: "No {lang} voicebank installed; switched lyric input to {lang}",
  },
  "app.toast.sessionRestored": {
    zh: "已恢复上次编辑会话：{name}",
    ja: "前回の編集セッションを復元しました：{name}",
    en: "Restored previous session: {name}",
  },
  "app.toast.voicebankInstalled": {
    zh: "声库安装完成：{names}，现可在顶栏歌姬列表中选用",
    ja: "ボイスバンクをインストールしました：{names}。上部バーから選択できます",
    en: "Installed voicebank(s): {names}. Available in the top singer menu",
  },
  "app.toast.vocoderInstalled": {
    zh: "共享声码器安装完成，DiffSinger 歌姬现可正常发声",
    ja: "共有ボコーダーをインストールしました。DiffSinger ボイスバンクが発声可能になりました",
    en: "Shared vocoder installed. DiffSinger singers are now ready",
  },
  "app.toast.voicebankDownloadIncomplete": {
    zh: "声库下载未完成：{error}",
    ja: "ボイスバンクのダウンロードが未完了です：{error}",
    en: "Voicebank download incomplete: {error}",
  },
  "app.toast.missingProjectVoicebank": {
    zh: "当前工程引用的声库「{names}」尚未下载，试听已安全回退",
    ja: "プロジェクトで使用されているボイスバンク「{names}」が未ダウンロードのため、試聴を安全にフォールバックしました",
    en: "Project voicebank(s) \"{names}\" not downloaded; audition safely fell back",
  },
  "app.toast.retakeRequiresDiffSinger": {
    zh: "局部 AI 重抽表现力需要 DiffSinger 声库，请在顶栏切换 DiffSinger 歌姬",
    ja: "AI リテイクには DiffSinger ボイスバンクが必要です。上部バーから切り替えてください",
    en: "AI Retake requires a DiffSinger voicebank. Switch to one in the top bar",
  },
  "app.toast.retakeNoNotes": {
    zh: "当前选区内没有可重抽的有效音符",
    ja: "選択範囲にリテイク可能なノートがありません",
    en: "No valid notes in the selected range to retake",
  },
  "app.toast.retakeApplied": {
    zh: "已重抽选区 AI 表现力（T{take}）",
    ja: "選択範囲の AI 表現をリテイクしました（T{take}）",
    en: "Retook AI expression for selection (T{take})",
  },
  "app.toast.retakeFailed": {
    zh: "AI 重抽失败：{error}",
    ja: "AI リテイクに失敗しました：{error}",
    en: "AI Retake failed: {error}",
  },
  "app.toast.retakeSelectFirst": {
    zh: "请先选中音符或激活目标乐句槽，再触发 AI 重抽表现力",
    ja: "先にノートを選択するかフレーズスロットをアクティブにしてから AI リテイクを実行してください",
    en: "Select notes or activate a phrase slot before running AI Retake",
  },
  "app.toast.aiStepUndone": {
    zh: "已撤销 AI 步骤：{title}",
    ja: "AI 操作を元に戻しました：{title}",
    en: "Undid AI step: {title}",
  },
  "app.toast.aiStepRedone": {
    zh: "已重做 AI 步骤：{title}",
    ja: "AI 操作をやり直しました：{title}",
    en: "Redid AI step: {title}",
  },
  "app.toast.catalogKeptBuiltin": {
    zh: "已保留内置精选声库目录（远程目录暂未更新）",
    ja: "内蔵カタログを維持しました（リモートカタログに更新はありません）",
    en: "Kept built-in voicebank catalog (no remote updates)",
  },
  "app.toast.catalogRefreshed": {
    zh: "已刷新官方声库目录",
    ja: "公式ボイスバンクカタログを更新しました",
    en: "Refreshed official voicebank catalog",
  },
  "app.toast.catalogRefreshFailed": {
    zh: "刷新声库目录失败：{error}",
    ja: "カタログの更新に失敗しました：{error}",
    en: "Failed to refresh catalog: {error}",
  },
  "app.toast.downloadCancelled": {
    zh: "已取消声库下载",
    ja: "ダウンロードをキャンセルしました",
    en: "Cancelled voicebank download",
  },
  "app.toast.downloadCancelFailed": {
    zh: "取消下载失败：{error}",
    ja: "ダウンロードのキャンセルに失敗しました：{error}",
    en: "Failed to cancel download: {error}",
  },
  "app.toast.voicebankUninstalled": {
    zh: "已卸载该声库",
    ja: "ボイスバンクをアンインストールしました",
    en: "Uninstalled voicebank",
  },
  "app.toast.voicebankUninstallFailed": {
    zh: "卸载声库失败：{error}",
    ja: "アンインストールに失敗しました：{error}",
    en: "Failed to uninstall voicebank: {error}",
  },
  "app.toast.localBankImportedNamed": {
    zh: "已导入本地声库：{name}",
    ja: "ローカルボイスバンクを読み込みました：{name}",
    en: "Imported local voicebank: {name}",
  },
  "app.toast.localBankImported": {
    zh: "已导入本地 DiffSinger 声库",
    ja: "ローカル DiffSinger ボイスバンクを読み込みました",
    en: "Imported local DiffSinger voicebank",
  },
  "app.toast.localBankImportFailed": {
    zh: "导入本地声库失败：{error}",
    ja: "ローカルボイスバンクの読み込みに失敗しました：{error}",
    en: "Failed to import local voicebank: {error}",
  },
  "app.toast.pickArchiveFailed": {
    zh: "选择声库压缩包失败：{error}",
    ja: "アーカイブの選択に失敗しました：{error}",
    en: "Failed to pick archive: {error}",
  },
  "app.toast.pickFolderFailed": {
    zh: "选择声库文件夹失败：{error}",
    ja: "フォルダーの選択に失敗しました：{error}",
    en: "Failed to pick folder: {error}",
  },
  "app.toast.computeSwitched": {
    zh: "渲染引擎已切换：{device}",
    ja: "レンダリングデバイスを切り替えました：{device}",
    en: "Render device switched: {device}",
  },
  "app.toast.computeSwitchFailed": {
    zh: "切换渲染设备失败：{error}",
    ja: "レンダリングデバイスの切り替えに失敗しました：{error}",
    en: "Failed to switch render device: {error}",
  },
  "app.toast.backingLoaded": {
    zh: "已载入伴奏音频：{name}",
    ja: "伴奏オーディオを読み込みました：{name}",
    en: "Loaded backing audio: {name}",
  },
  "app.toast.backingLoadFailed": {
    zh: "载入伴奏失败：{error}",
    ja: "伴奏の読み込みに失敗しました：{error}",
    en: "Failed to load backing audio: {error}",
  },
  "app.toast.backingRemoved": {
    zh: "已移除伴奏音轨",
    ja: "伴奏トラックを削除しました",
    en: "Removed backing track",
  },
  "app.toast.sectionAdded": {
    zh: "已新增曲式段落「{label}」",
    ja: "セクション「{label}」を追加しました",
    en: "Added section \"{label}\"",
  },
  "app.toast.sectionDeleted": {
    zh: "已删除曲式段落（所属乐句已归入相邻段落）",
    ja: "セクションを削除しました（フレーズは隣接セクションに統合）",
    en: "Deleted section (phrases merged into adjacent section)",
  },
  "app.toast.sectionCreated": {
    zh: "已新建曲式段落「{label}」",
    ja: "セクション「{label}」を作成しました",
    en: "Created section \"{label}\"",
  },
  "app.toast.sectionSplit": {
    zh: "已拆分为段落「{left}」与「{right}」",
    ja: "セクション「{left}」と「{right}」に分割しました",
    en: "Split into sections \"{left}\" and \"{right}\"",
  },
  "app.toast.sectionMerged": {
    zh: "已合并段落「{left}」与「{right}」",
    ja: "セクション「{left}」と「{right}」を結合しました",
    en: "Merged sections \"{left}\" and \"{right}\"",
  },
  "app.toast.projectImported": {
    zh: "已导入工程：{name}",
    ja: "プロジェクトを読み込みました：{name}",
    en: "Imported project: {name}",
  },
  "app.toast.projectImportedMultiTrack": {
    zh: "已导入工程：{name}（共 {count} 条音轨）",
    ja: "プロジェクトを読み込みました：{name}（全 {count} トラック）",
    en: "Imported project: {name} ({count} tracks)",
  },
  "app.toast.importFailed": {
    zh: "导入失败：{error}",
    ja: "読み込みに失敗しました：{error}",
    en: "Import failed: {error}",
  },
  "app.toast.exportedEngine": {
    zh: "已导出 {badge} 工程（{ext}）",
    ja: "{badge} プロジェクトを書き出しました（{ext}）",
    en: "Exported {badge} project ({ext})",
  },
  "app.toast.exportFailed": {
    zh: "导出失败：{error}",
    ja: "書き出しに失敗しました：{error}",
    en: "Export failed: {error}",
  },
  "app.toast.exportedPlugin": {
    zh: "已导出 {label}（{ext}）",
    ja: "{label} を書き出しました（{ext}）",
    en: "Exported {label} ({ext})",
  },
  "app.toast.exportPluginFailed": {
    zh: "导出 {label} 失败：{error}",
    ja: "{label} の書き出しに失敗しました：{error}",
    en: "Failed to export {label}: {error}",
  },
  "app.toast.savedUtatan": {
    zh: "已保存 Utatan 原生工程（.utatan）",
    ja: "Utatan プロジェクトを保存しました（.utatan）",
    en: "Saved Utatan project (.utatan)",
  },
  "app.toast.saveFailed": {
    zh: "保存工程失败：{error}",
    ja: "プロジェクトの保存に失敗しました：{error}",
    en: "Failed to save project: {error}",
  },
  "app.toast.copyLyricsFailed": {
    zh: "复制歌词失败：{error}",
    ja: "歌詞のコピーに失敗しました：{error}",
    en: "Failed to copy lyrics: {error}",
  },
  "app.toast.notesQuantized": {
    zh: "已将选中音符量化对齐至当前网格",
    ja: "選択ノートを現在のグリッドにクオンタイズしました",
    en: "Quantized selected notes to grid",
  },
  "app.toast.notesLegato": {
    zh: "已对选中音符执行连音衔接",
    ja: "選択ノートにレガートを適用しました",
    en: "Applied legato to selected notes",
  },
  "app.toast.slotLocatedExisting": {
    zh: "已定位到现有空白歌词块",
    ja: "既存の空フレーズに移動しました",
    en: "Located existing empty lyric block",
  },
  "app.toast.slotCreatedInRange": {
    zh: "已在选区新建歌词块",
    ja: "選択範囲に新規フレーズを作成しました",
    en: "Created lyric block for selection",
  },
  "app.toast.slotTightenedExisting": {
    zh: "已定位并收紧现有歌词块范围",
    ja: "既存フレーズの範囲を調整して選択しました",
    en: "Located and tightened existing lyric block",
  },
  "app.toast.slotRegrouped": {
    zh: "已将所选音符重划为独立歌词块（已保留原歌词）",
    ja: "選択ノートを独立フレーズに再構成しました（元の歌詞を保持）",
    en: "Regrouped selected notes into a lyric block (lyrics kept)",
  },
  "app.toast.notesLyricsCleared": {
    zh: "已清除 {count} 个音符的歌词",
    ja: "{count} 個のノートの歌詞をクリアしました",
    en: "Cleared lyrics for {count} note(s)",
  },
  "app.toast.slotLyricsCleared": {
    zh: "已清空本句歌词",
    ja: "このフレーズの歌詞をクリアしました",
    en: "Cleared phrase lyrics",
  },
  "app.toast.aiSuggestSave": {
    zh: "AI 助手建议保存当前工程修改",
    ja: "AI アシスタントが現在の変更の保存を提案しています",
    en: "AI assistant suggests saving your current project changes",
  },
  "app.toast.singerSwitched": {
    zh: "已切换当前歌姬：{name}",
    ja: "現在のシンガーを切り替えました：{name}",
    en: "Switched singer to: {name}",
  },
  "app.toast.closeAria": {
    zh: "关闭提示",
    ja: "通知を閉じる",
    en: "Close notification",
  },

  "app.action.viewProgress": {
    zh: "查看进度",
    ja: "進捗を見る",
    en: "View Progress",
  },
  "app.action.downloadVocoderNow": {
    zh: "立即下载声码器",
    ja: "ボコーダーをダウンロード",
    en: "Download Vocoder",
  },
  "app.action.openVoicebankHub": {
    zh: "前往声库中心",
    ja: "ボイスバンク管理へ",
    en: "Open Voicebank Hub",
  },
  "app.action.confirmExportEngine": {
    zh: "确认导出 {badge}",
    ja: "{badge} をエクスポート",
    en: "Export {badge}",
  },
  "app.action.saveUtatan": {
    zh: "保存 .utatan",
    ja: ".utatan を保存",
    en: "Save .utatan",
  },

  "app.err.checkNetworkOrDisk": {
    zh: "请检查网络或磁盘空间",
    ja: "ネットワークまたはディスク空き容量を確認してください",
    en: "Please check your network connection or disk space",
  },
  "app.err.builtinEngineUnavailable": {
    zh: "内置 AI 歌声引擎暂不可用",
    ja: "内蔵 AI 歌声エンジンは現在利用できません",
    en: "Built-in AI singing engine is temporarily unavailable",
  },
  "app.err.checkDiffSingerStatus": {
    zh: "请确认 DiffSinger 声库状态",
    ja: "DiffSinger ボイスバンクの状態を確認してください",
    en: "Please check DiffSinger voicebank status",
  },
  "app.err.networkUnavailable": {
    zh: "网络不可用",
    ja: "ネットワークが利用できません",
    en: "Network unavailable",
  },
  "app.err.operationBlocked": {
    zh: "操作受阻",
    ja: "操作がブロックされました",
    en: "Operation blocked",
  },
  "app.err.fileInUse": {
    zh: "文件被占用或无法删除",
    ja: "ファイルが使用中か削除できません",
    en: "File is in use or cannot be deleted",
  },
  "app.err.missingDsConfig": {
    zh: "未找到有效的 dsconfig.yaml",
    ja: "有効な dsconfig.yaml が見つかりません",
    en: "No valid dsconfig.yaml found",
  },
  "app.err.invalidFilePath": {
    zh: "文件路径不合法或未通过安全校验",
    ja: "ファイルパスが無効かセキュリティ検証を通過できませんでした",
    en: "Invalid file path or failed security check",
  },
  "app.err.invalidFolderPath": {
    zh: "目录路径不合法或未通过安全校验",
    ja: "フォルダーパスが無効かセキュリティ検証を通過できませんでした",
    en: "Invalid folder path or failed security check",
  },
  "app.err.tryAgainLater": {
    zh: "请稍后重试",
    ja: "しばらくしてから再試行してください",
    en: "Please try again later",
  },
  "app.err.unsupportedAudio": {
    zh: "不支持的音频格式或解码失败",
    ja: "非対応の音声形式またはデコード失敗",
    en: "Unsupported audio format or decode error",
  },
  "app.err.parseProjectFailed": {
    zh: "无法解析该工程文件",
    ja: "プロジェクトファイルを解析できません",
    en: "Unable to parse project file",
  },
  "app.err.generateTargetFailed": {
    zh: "无法生成目标格式",
    ja: "出力形式を生成できません",
    en: "Unable to generate target format",
  },
  "app.err.formatConversionError": {
    zh: "格式转换错误",
    ja: "形式変換エラー",
    en: "Format conversion error",
  },
  "app.err.writeFailed": {
    zh: "写入失败",
    ja: "書き込みに失敗しました",
    en: "Write failed",
  },
  "app.err.clipboardUnavailable": {
    zh: "剪贴板不可用",
    ja: "クリップボードが利用できません",
    en: "Clipboard unavailable",
  },
  "app.err.updateDownloadStartFailed": {
    zh: "启动更新下载失败",
    ja: "アップデートのダウンロード開始に失敗しました",
    en: "Failed to start update download",
  },

  "app.compute.cpuFallback": {
    zh: "CPU（已回退）",
    ja: "CPU（フォールバック）",
    en: "CPU (Fallback)",
  },
  "app.ai.defaultEditTitle": {
    zh: "工程修改",
    ja: "プロジェクト編集",
    en: "Project edit",
  },
  "app.ai.defaultStepTitle": {
    zh: "AI 修改步骤",
    ja: "AI 編集ステップ",
    en: "AI edit step",
  },

  "app.rail.ariaLabel": {
    zh: "编辑工具栏",
    ja: "編集ツール",
    en: "Edit Tools",
  },
  "app.tool.select.aria": {
    zh: "选择",
    ja: "選択",
    en: "Select",
  },
  "app.tool.select.tip": {
    zh: "选择 / 移动 / 框选音符（双击音符直改假名音素）",
    ja: "ノートの選択・移動・範囲選択（ダブルクリックで歌詞・音素を編集）",
    en: "Select / Move / Marquee notes (double-click to edit lyric & phoneme)",
  },
  "app.tool.split.aria": {
    zh: "切分音符",
    ja: "ノート分割",
    en: "Split Note",
  },
  "app.tool.split.tip": {
    zh: "切分音符（激光切割）",
    ja: "ノートを分割",
    en: "Split note",
  },
  "app.tool.merge.aria": {
    zh: "合并音符",
    ja: "ノート結合",
    en: "Merge Notes",
  },
  "app.tool.merge.tip": {
    zh: "合并相邻音符",
    ja: "隣接するノートを結合",
    en: "Merge adjacent notes",
  },
  "app.tool.draw.aria": {
    zh: "绘制音符",
    ja: "ノート描画",
    en: "Draw Note",
  },
  "app.tool.draw.tip": {
    zh: "绘制新音符",
    ja: "新しいノートを描画",
    en: "Draw new note",
  },
  "app.tool.slotSlice.aria": {
    zh: "切分乐句槽位",
    ja: "フレーズ分割",
    en: "Slice Phrase Slot",
  },
  "app.tool.slotSlice.tip": {
    zh: "切分乐句槽位边界",
    ja: "フレーズスロットの境界を分割",
    en: "Slice phrase slot boundary",
  },
  "app.tool.pitchPen.aria": {
    zh: "音高画笔",
    ja: "ピッチペン",
    en: "Pitch Pen",
  },
  "app.tool.pitchPen.tip": {
    zh: "音高自由画笔（拖动笔绘 / Shift 直线 / Alt 擦除）",
    ja: "フリーハンドピッチペン（ドラッグ描画 / Shift 直線 / Alt 消去）",
    en: "Freehand pitch pen (drag to draw / Shift line / Alt erase)",
  },
  "app.tool.pitchAnchor.aria": {
    zh: "音高锚点",
    ja: "ピッチアンカー",
    en: "Pitch Anchor",
  },
  "app.tool.pitchAnchor.tip": {
    zh: "智能音高锚点（双击加点 / 框选缩放起伏）",
    ja: "スマートピッチアンカー（ダブルクリック追加 / 範囲選択で拡縮）",
    en: "Smart pitch anchor (double-click add / marquee scale)",
  },
  "app.tool.pitchSmooth.aria": {
    zh: "曲线平滑笔",
    ja: "スムースブラシ",
    en: "Curve Smooth Brush",
  },
  "app.tool.pitchSmooth.tip": {
    zh: "曲线平滑笔（柔化尖刺与过渡）",
    ja: "カーブスムース（スパイクや遷移を滑らかに）",
    en: "Curve smooth brush (soften spikes & transitions)",
  },
  "app.tool.pitchEraser.aria": {
    zh: "曲线橡皮擦",
    ja: "カーブ消しゴム",
    en: "Curve Eraser",
  },
  "app.tool.pitchEraser.tip": {
    zh: "曲线橡皮擦（平滑还原 AI 基准线）",
    ja: "カーブ消しゴム（AI 基準線へ滑らかに復元）",
    en: "Curve eraser (smoothly restore AI baseline)",
  },
  "app.view.spotlight.aria": {
    zh: "聚光灯聚焦",
    ja: "スポットライト",
    en: "Spotlight Focus",
  },
  "app.view.spotlight.tip": {
    zh: "当前乐句聚光灯聚焦开关",
    ja: "現在のフレーズをスポットライト強調",
    en: "Toggle active phrase spotlight focus",
  },
  "app.view.pitchOverlay.aria": {
    zh: "音高曲线叠层",
    ja: "ピッチオーバーレイ",
    en: "Pitch Curve Overlay",
  },
  "app.view.pitchOverlay.tip": {
    zh: "显示 / 隐藏卷帘音高曲线叠层",
    ja: "ピアノロール上のピッチ曲線表示を切替",
    en: "Show / hide piano roll pitch curve overlay",
  },
  "app.view.trackDock.aria": {
    zh: "多轨管理面板",
    ja: "マルチトラック",
    en: "Multi-Track Panel",
  },
  "app.view.trackDock.tip": {
    zh: "展开 / 收起多轨混音与轨道管理面板（共 {count} 轨）",
    ja: "マルチトラック管理パネルを開閉（全 {count} トラック）",
    en: "Toggle multi-track mixer & management panel ({count} tracks)",
  },
  "app.view.switchTrack.tip": {
    zh: "切换至音轨 {index}（{name} · {count} 音符）",
    ja: "トラック {index} へ切替（{name} · {count} ノート）",
    en: "Switch to track {index} ({name} · {count} notes)",
  },
  "app.view.expressionLanes.aria": {
    zh: "表现力曲线面板",
    ja: "エクスプレッション",
    en: "Expression Lanes",
  },
  "app.view.expressionLanes.tip": {
    zh: "展开 / 收起底部多通道表现力曲线面板",
    ja: "下部のマルチチャンネル表現カーブパネルを開閉",
    en: "Toggle bottom multi-channel expression drawer",
  },

  "app.dialog.newProject.aria": {
    zh: "确认新建空白工程",
    ja: "新規空プロジェクトの確認",
    en: "Confirm New Blank Project",
  },
  "app.dialog.newProject.title": {
    zh: "新建空白工程前是否保存当前工程？",
    ja: "新規プロジェクトを作成する前に現在のプロジェクトを保存しますか？",
    en: "Save current project before creating a new blank project?",
  },
  "app.dialog.newProject.closeAria": {
    zh: "关闭确认弹窗",
    ja: "確認ダイアログを閉じる",
    en: "Close Confirm Dialog",
  },
  "app.dialog.newProject.descPlain": {
    zh: "当前工程「{name}」。直接新建空白工程将清空当前工作区与自动恢复草稿，建议先保存。",
    ja: "現在のプロジェクト「{name}」。そのまま新規作成すると現在の作業内容と自動保存データが消去されます。事前の保存をおすすめします。",
    en: "Current project \"{name}\". Creating a new blank project will clear the workspace and autosave draft. Saving first is recommended.",
  },
  "app.dialog.newProject.descWithNotes": {
    zh: "当前工程「{name}」（{tracks} 轨，共 {notes} 个音符）。直接新建空白工程将清空当前工作区与自动恢复草稿，建议先保存。",
    ja: "現在のプロジェクト「{name}」（{tracks} トラック、計 {notes} ノート）。そのまま新規作成すると現在の作業内容と自動保存データが消去されます。事前の保存をおすすめします。",
    en: "Current project \"{name}\" ({tracks} track(s), {notes} note(s)). Creating a new blank project will clear the workspace and autosave draft. Saving first is recommended.",
  },
  "app.dialog.newProject.descWithTracks": {
    zh: "当前工程「{name}」（{tracks} 轨）。直接新建空白工程将清空当前工作区与自动恢复草稿，建议先保存。",
    ja: "現在のプロジェクト「{name}」（{tracks} トラック）。そのまま新規作成すると現在の作業内容と自動保存データが消去されます。事前の保存をおすすめします。",
    en: "Current project \"{name}\" ({tracks} tracks). Creating a new blank project will clear the workspace and autosave draft. Saving first is recommended.",
  },
  "app.dialog.newProject.discard": {
    zh: "不保存，直接新建",
    ja: "保存せず新規作成",
    en: "Discard & New",
  },
  "app.dialog.newProject.cancel": {
    zh: "取消",
    ja: "キャンセル",
    en: "Cancel",
  },
  "app.dialog.newProject.saving": {
    zh: "保存中...",
    ja: "保存中...",
    en: "Saving...",
  },
  "app.dialog.newProject.saveAndNew": {
    zh: "保存并新建（.utatan）",
    ja: "保存して新規作成（.utatan）",
    en: "Save & New (.utatan)",
  },

  // ==================== PianoRoll.tsx ====================
  "roll.langOpt.inherit.short": {
    zh: "轨",
    ja: "軌",
    en: "TR",
  },
  "roll.langOpt.inherit.desc": {
    zh: "跟随乐句/轨道",
    ja: "フレーズ/トラックに従う",
    en: "Follow phrase/track",
  },
  "roll.langOpt.zh.short": {
    zh: "中",
    ja: "中",
    en: "ZH",
  },
  "roll.langOpt.zh.desc": {
    zh: "中文",
    ja: "中国語",
    en: "Chinese",
  },
  "roll.langOpt.ja.short": {
    zh: "日",
    ja: "日",
    en: "JA",
  },
  "roll.langOpt.ja.desc": {
    zh: "日语",
    ja: "日本語",
    en: "Japanese",
  },
  "roll.langOpt.en.short": {
    zh: "英",
    ja: "英",
    en: "EN",
  },
  "roll.langOpt.en.desc": {
    zh: "英语",
    ja: "英語",
    en: "English",
  },

  "roll.hud.free": {
    zh: "自由",
    ja: "フリー",
    en: "FREE",
  },
  "roll.hud.erase": {
    zh: "擦除",
    ja: "消去",
    en: "ERASE",
  },
  "roll.hud.points": {
    zh: "{count} 点",
    ja: "{count}点",
    en: "{count}pt",
  },

  "roll.curve.pitch_dev.short": { zh: "音", ja: "音", en: "PT" },
  "roll.curve.pitch_dev.name": { zh: "音高偏移", ja: "ピッチ偏差", en: "Pitch Deviation" },
  "roll.curve.pitch_abs.short": { zh: "绝", ja: "絶", en: "PA" },
  "roll.curve.pitch_abs.name": { zh: "绝对音高", ja: "絶対ピッチ", en: "Absolute Pitch" },
  "roll.curve.vibrato_depth.short": { zh: "颤", ja: "ビ", en: "VD" },
  "roll.curve.vibrato_depth.name": { zh: "颤音深度", ja: "ビブラート深さ", en: "Vibrato Depth" },
  "roll.curve.vibrato_rate.short": { zh: "频", ja: "速", en: "VR" },
  "roll.curve.vibrato_rate.name": { zh: "颤音频率", ja: "ビブラート速度", en: "Vibrato Rate" },
  "roll.curve.expr.short": { zh: "表", ja: "表", en: "EX" },
  "roll.curve.expr.name": { zh: "AI表现力", ja: "AI表現力", en: "Expressiveness" },
  "roll.curve.dynamics.short": { zh: "强", ja: "強", en: "DY" },
  "roll.curve.dynamics.name": { zh: "动态强弱", ja: "ダイナミクス", en: "Dynamics" },
  "roll.curve.tension.short": { zh: "张", ja: "張", en: "TN" },
  "roll.curve.tension.name": { zh: "声带张力", ja: "テンション", en: "Tension" },
  "roll.curve.breathiness.short": { zh: "气", ja: "息", en: "BR" },
  "roll.curve.breathiness.name": { zh: "气声度", ja: "ブレシネス", en: "Breathiness" },
  "roll.curve.voicing.short": { zh: "浊", ja: "声", en: "VC" },
  "roll.curve.voicing.name": { zh: "清浊/耳语", ja: "有声度", en: "Voicing" },
  "roll.curve.gender.short": { zh: "明", ja: "明", en: "GN" },
  "roll.curve.gender.name": { zh: "声线明暗", ja: "ジェンダー", en: "Gender" },
  "roll.curve.velocity.short": { zh: "咬", ja: "子", en: "VL" },
  "roll.curve.velocity.name": { zh: "咬字速度", ja: "ベロシティ", en: "Velocity" },
  "roll.curve.growl.short": { zh: "怒", ja: "唸", en: "GR" },
  "roll.curve.growl.name": { zh: "嘶吼怒音", ja: "グロウル", en: "Growl" },
  "roll.curve.timbre_morph.short": { zh: "融", ja: "融", en: "TM" },
  "roll.curve.timbre_morph.name": { zh: "音色融合", ja: "声質モーフィング", en: "Timbre Morph" },
  "roll.curve.note_velocity.short": { zh: "力", ja: "力", en: "NV" },
  "roll.curve.note_velocity.name": { zh: "音符力度", ja: "ノートベロシティ", en: "Note Velocity" },

  "roll.drawer.resizeTip": {
    zh: "拖拽调节曲线抽屉高度",
    ja: "ドラッグでカーブドロワーの高さを調整",
    en: "Drag to resize expression drawer",
  },
  "roll.drawer.pitchModeAbsTip": {
    zh: "当前为绝对音高模式，点击切换回相对偏移模式",
    ja: "絶対ピッチモード中（クリックで相対オフセットへ切替）",
    en: "Absolute pitch mode (click to switch to offset mode)",
  },
  "roll.drawer.pitchModeOffsetTip": {
    zh: "当前为相对偏移模式，点击切换至绝对音高模式",
    ja: "相対オフセットモード中（クリックで絶対ピッチへ切替）",
    en: "Offset pitch mode (click to switch to absolute mode)",
  },
  "roll.drawer.pitchAbsShort": {
    zh: "绝对",
    ja: "絶対",
    en: "Abs",
  },
  "roll.drawer.pitchOffsetShort": {
    zh: "偏移",
    ja: "相対",
    en: "Off",
  },
  "roll.drawer.laneChipTip": {
    zh: "{name}",
    ja: "{name}",
    en: "{name}",
  },
  "roll.drawer.closeLaneAria": {
    zh: "收起泳道",
    ja: "レーンを閉じる",
    en: "Close Lane",
  },
  "roll.drawer.closeLaneTip": {
    zh: "收起该泳道",
    ja: "このレーンを閉じる",
    en: "Close this lane",
  },
  "roll.drawer.morphAria": {
    zh: "音色融合目标声线",
    ja: "声質モーフィング対象",
    en: "Timbre Morph Speaker",
  },
  "roll.drawer.morphTip": {
    zh: "音色融合目标声线 (Timbre Morph Target)",
    ja: "声質モーフィングの対象話者",
    en: "Timbre morph target speaker",
  },
  "roll.drawer.morphDefault": {
    zh: "融:默认",
    ja: "融合:標準",
    en: "Morph: Default",
  },
  "roll.drawer.retakePitchTip": {
    zh: "选区 AI 重抽音高变体 (Retake Pitch)",
    ja: "選択範囲のピッチを AI リテイク",
    en: "AI retake pitch variation for selection",
  },
  "roll.drawer.retakePitchShort": {
    zh: "音",
    ja: "音",
    en: "P",
  },
  "roll.drawer.retakeVarTip": {
    zh: "选区 AI 重抽表现力张力 (Retake Variance)",
    ja: "選択範囲の表現ニュアンスを AI リテイク",
    en: "AI retake variance expression for selection",
  },
  "roll.drawer.retakeVarShort": {
    zh: "表",
    ja: "表",
    en: "V",
  },
  "roll.drawer.switchTakeTip": {
    zh: "点击在当前重抽选区的不同 Take 版本间切换",
    ja: "クリックでリテイク候補の Take を切り替え",
    en: "Click to cycle retake takes for this region",
  },
  "roll.drawer.toggleOverlayAria": {
    zh: "切换音高曲线叠层",
    ja: "ピッチオーバーレイ切替",
    en: "Toggle Pitch Overlay",
  },
  "roll.drawer.hideOverlayTip": {
    zh: "隐藏卷帘窗音高曲线叠层",
    ja: "ピアノロール上のピッチ曲線を非表示",
    en: "Hide piano roll pitch curve overlay",
  },
  "roll.drawer.showOverlayTip": {
    zh: "显示卷帘窗音高曲线叠层",
    ja: "ピアノロール上にピッチ曲線を表示",
    en: "Show piano roll pitch curve overlay",
  },
  "roll.drawer.clearChannelAria": {
    zh: "清空当前通道",
    ja: "現在のチャンネルをクリア",
    en: "Clear Channel",
  },
  "roll.drawer.clearChannelTip": {
    zh: "清空当前通道 ({name})",
    ja: "現在のチャンネルをクリア ({name})",
    en: "Clear current channel ({name})",
  },
  "roll.drawer.capNoteAttr": {
    zh: "音符属性",
    ja: "ノート属性",
    en: "Note property",
  },
  "roll.drawer.capNative": {
    zh: "声库原生",
    ja: "ネイティブ",
    en: "Native",
  },
  "roll.drawer.capDsp": {
    zh: "DSP增强",
    ja: "DSP拡張",
    en: "DSP enhanced",
  },
  "roll.drawer.capGeneric": {
    zh: "通用曲线",
    ja: "汎用カーブ",
    en: "General curve",
  },
  "roll.drawer.sidebarLaneTip": {
    zh: "{name} [{range}] | {cap} | 单击切换 / Ctrl+点击叠开多轨",
    ja: "{name} [{range}] | {cap} | クリック切替 / Ctrl+クリックで並列表示",
    en: "{name} [{range}] | {cap} | Click to switch / Ctrl+Click to stack",
  },
  "roll.drawer.removeParallelAria": {
    zh: "收起并行泳道",
    ja: "並列レーンを閉じる",
    en: "Remove Parallel Lane",
  },
  "roll.drawer.addParallelAria": {
    zh: "叠加并行泳道",
    ja: "並列レーンを追加",
    en: "Add Parallel Lane",
  },
  "roll.drawer.addParallelTip": {
    zh: "叠加并行泳道 (最多3轨)",
    ja: "並列レーンを追加（最大3本）",
    en: "Stack parallel lane (up to 3)",
  },

  "roll.anchor.pchipTip": {
    zh: "单调三次样条 (PCHIP，零过冲)",
    ja: "単調3次スプライン (PCHIP・オーバーシュートなし)",
    en: "Monotone cubic spline (PCHIP, no overshoot)",
  },
  "roll.anchor.linearTip": {
    zh: "线性折线插值 (Linear)",
    ja: "線形補間 (Linear)",
    en: "Linear interpolation",
  },
  "roll.anchor.easeTip": {
    zh: "平滑余弦缓动 (Ease)",
    ja: "滑らかなコサイン補間 (Ease)",
    en: "Smooth cosine easing (Ease)",
  },
  "roll.anchor.deleteAria": {
    zh: "删除控制点",
    ja: "制御点を削除",
    en: "Delete Control Point",
  },
  "roll.anchor.deleteTip": {
    zh: "删除此音高控制点",
    ja: "このピッチ制御点を削除",
    en: "Delete this pitch control point",
  },

  "roll.inline.langInheritTip": {
    zh: "恢复跟随乐句/轨道渲染语言",
    ja: "フレーズ/トラックの歌唱言語に戻す",
    en: "Follow phrase/track language",
  },
  "roll.inline.langSetTip": {
    zh: "单独设为{lang}渲染",
    ja: "このノートを{lang}で歌唱",
    en: "Render this note in {lang}",
  },
  "roll.inline.placeholderZh": {
    zh: "字",
    ja: "字",
    en: "zi",
  },
  "roll.inline.placeholderJa": {
    zh: "あ",
    ja: "あ",
    en: "あ",
  },
  "roll.inline.placeholderEn": {
    zh: "word",
    ja: "word",
    en: "word",
  },
  "roll.inline.resetAria": {
    zh: "重置覆写",
    ja: "上書きをリセット",
    en: "Reset Override",
  },
  "roll.inline.resetTip": {
    zh: "清除手动覆写与语种设定，恢复自动填词",
    ja: "手動設定と言語指定をクリアし自動割り当てに戻す",
    en: "Clear manual override & language to restore auto lyrics",
  },
  "roll.inline.applyAria": {
    zh: "应用",
    ja: "適用",
    en: "Apply",
  },
  "roll.inline.applyTip": {
    zh: "应用音符假名、音素与渲染语言",
    ja: "ノートの歌詞・音素・歌唱言語を適用",
    en: "Apply note lyric, phoneme, and language",
  },

  "roll.ctx.batchLangInheritTip": {
    zh: "批量设定已选 {count} 个音符的渲染语言：恢复跟随乐句/轨道",
    ja: "選択中の {count} 個のノートの言語をフレーズ/トラック追従に戻す",
    en: "Set language for {count} selected notes: follow phrase/track",
  },
  "roll.ctx.batchLangSetTip": {
    zh: "批量设定已选 {count} 个音符的渲染语言：{lang}",
    ja: "選択中の {count} 個のノートの言語を{lang}に設定",
    en: "Set language for {count} selected notes: {lang}",
  },
  "roll.ctx.newSlotAria": {
    zh: "新建空白歌词块",
    ja: "空フレーズを作成",
    en: "New Blank Lyric Block",
  },
  "roll.ctx.newSlotMultiTip": {
    zh: "以选区范围新建空白歌词块",
    ja: "選択範囲で空のフレーズを作成",
    en: "Create blank lyric block from selection",
  },
  "roll.ctx.newSlotSingleTip": {
    zh: "以此音符新建空白歌词块",
    ja: "このノートで空のフレーズを作成",
    en: "Create blank lyric block from this note",
  },
  "roll.ctx.regroupAria": {
    zh: "重划为独立歌词块",
    ja: "独立フレーズに再構成",
    en: "Regroup Notes Into Lyric Block",
  },
  "roll.ctx.regroupMultiTip": {
    zh: "将所选音符重划为独立歌词块（保留原歌词）",
    ja: "選択ノートを独立フレーズに再構成（元の歌詞を保持）",
    en: "Regroup selected notes into a lyric block (keep lyrics)",
  },
  "roll.ctx.regroupSingleTip": {
    zh: "将此音符重划为独立歌词块（保留原歌词）",
    ja: "このノートを独立フレーズに再構成（元の歌詞を保持）",
    en: "Regroup this note into a lyric block (keep lyrics)",
  },
  "roll.ctx.clearLyricsAria": {
    zh: "清除歌词",
    ja: "歌詞をクリア",
    en: "Clear Lyrics",
  },
  "roll.ctx.clearLyricsMultiTip": {
    zh: "清除所选范围歌词",
    ja: "選択範囲の歌詞をクリア",
    en: "Clear lyrics in selection",
  },
  "roll.ctx.clearLyricsSingleTip": {
    zh: "清除此音符歌词",
    ja: "このノートの歌詞をクリア",
    en: "Clear this note's lyric",
  },
  "roll.ctx.setSlurAria": {
    zh: "设为延音滑音",
    ja: "スラーに設定",
    en: "Set Slur",
  },
  "roll.ctx.setSlurTip": {
    zh: "设为延音滑音 (-)",
    ja: "延音スラー (-) に設定",
    en: "Set as slur (-)",
  },
  "roll.ctx.octaveUpAria": {
    zh: "升高八度",
    ja: "1オクターブ上げる",
    en: "Octave Up",
  },
  "roll.ctx.octaveUpTip": {
    zh: "升高八度",
    ja: "1オクターブ上げる",
    en: "Octave up",
  },
  "roll.ctx.octaveDownAria": {
    zh: "降低八度",
    ja: "1オクターブ下げる",
    en: "Octave Down",
  },
  "roll.ctx.octaveDownTip": {
    zh: "降低八度",
    ja: "1オクターブ下げる",
    en: "Octave down",
  },
  "roll.ctx.semitoneUpAria": {
    zh: "升高半音",
    ja: "半音上げる",
    en: "Semitone Up",
  },
  "roll.ctx.semitoneUpTip": {
    zh: "升高半音",
    ja: "半音上げる",
    en: "Semitone up",
  },
  "roll.ctx.semitoneDownAria": {
    zh: "降低半音",
    ja: "半音下げる",
    en: "Semitone Down",
  },
  "roll.ctx.semitoneDownTip": {
    zh: "降低半音",
    ja: "半音下げる",
    en: "Semitone down",
  },
  "roll.ctx.quantizeAria": {
    zh: "量化",
    ja: "クオンタイズ",
    en: "Quantize",
  },
  "roll.ctx.quantizeTip": {
    zh: "量化对齐至当前网格",
    ja: "現在のグリッドにクオンタイズ",
    en: "Quantize to current grid",
  },
  "roll.ctx.legatoAria": {
    zh: "连音",
    ja: "レガート",
    en: "Legato",
  },
  "roll.ctx.legatoTip": {
    zh: "连音消除缝隙 (Legato)",
    ja: "隙間を埋めてレガート化",
    en: "Apply legato to remove gaps",
  },
  "roll.ctx.copyAria": {
    zh: "复制",
    ja: "コピー",
    en: "Copy",
  },
  "roll.ctx.copyTip": {
    zh: "复制选中音符",
    ja: "選択ノートをコピー",
    en: "Copy selected notes",
  },
  "roll.ctx.duplicateAria": {
    zh: "连贴复制",
    ja: "複製",
    en: "Duplicate",
  },
  "roll.ctx.duplicateTip": {
    zh: "向后连贴复制",
    ja: "直後に複製",
    en: "Duplicate immediately after",
  },
  "roll.ctx.lockAria": {
    zh: "锁定",
    ja: "ロック",
    en: "Lock",
  },
  "roll.ctx.unlockTip": {
    zh: "解锁音符",
    ja: "ノートのロックを解除",
    en: "Unlock notes",
  },
  "roll.ctx.lockTip": {
    zh: "锁定音符防自动覆盖",
    ja: "ノートをロック（自動上書きを防止）",
    en: "Lock notes to prevent auto overwrite",
  },
  "roll.ctx.splitAria": {
    zh: "切分",
    ja: "分割",
    en: "Split",
  },
  "roll.ctx.splitTip": {
    zh: "对半切分音符",
    ja: "ノートを半分に分割",
    en: "Split notes in half",
  },
  "roll.ctx.mergeAria": {
    zh: "合并",
    ja: "結合",
    en: "Merge",
  },
  "roll.ctx.mergeMultiTip": {
    zh: "合并选中的音符",
    ja: "選択したノートを結合",
    en: "Merge selected notes",
  },
  "roll.ctx.mergeSingleTip": {
    zh: "与后一音符合并",
    ja: "次のノートと結合",
    en: "Merge with next note",
  },
  "roll.ctx.deleteAria": {
    zh: "删除",
    ja: "削除",
    en: "Delete",
  },
  "roll.ctx.deleteMultiTip": {
    zh: "删除选中音符",
    ja: "選択ノートを削除",
    en: "Delete selected notes",
  },
  "roll.ctx.deleteSingleTip": {
    zh: "删除音符",
    ja: "ノートを削除",
    en: "Delete note",
  },
  "roll.ctx.loopSelAria": {
    zh: "循环试听选区",
    ja: "選択範囲をループ再生",
    en: "Loop Selection",
  },
  "roll.ctx.loopSelTip": {
    zh: "设选区为播放区间并循环试听",
    ja: "選択範囲を再生区間に設定してループ試聴",
    en: "Set playback range to selection and loop",
  },
  "roll.ctx.retakeSelAria": {
    zh: "选区 AI 重抽",
    ja: "選択範囲を AI リテイク",
    en: "AI Retake Selection",
  },
  "roll.ctx.retakeSelTip": {
    zh: "选区 AI 重抽表现力",
    ja: "選択範囲の表現を AI リテイク",
    en: "AI retake expression for selection",
  },
  "roll.ctx.batchVibAria": {
    zh: "批量颤音",
    ja: "一括ビブラート",
    en: "Batch Vibrato",
  },
  "roll.ctx.batchVibClearTip": {
    zh: "清除选区音符颤音",
    ja: "選択ノートのビブラートをクリア",
    en: "Clear vibrato on selected notes",
  },
  "roll.ctx.batchVibAddTip": {
    zh: "为选区音符批量添加渐入颤音",
    ja: "選択ノートにフェードインビブラートを一括追加",
    en: "Add fade-in vibrato to selected notes",
  },
  "roll.ctx.consonantTip": {
    zh: "辅音时长倍率 (0.3x ~ 2.5x)",
    ja: "子音長さ倍率 (0.3x ~ 2.5x)",
    en: "Consonant duration scale (0.3x ~ 2.5x)",
  },
  "roll.ctx.consonantAria": {
    zh: "辅音时长倍率",
    ja: "子音長さ倍率",
    en: "Consonant Duration Scale",
  },
  "roll.ctx.consonantResetTip": {
    zh: "点击还原辅音倍率为 1.0x",
    ja: "クリックで子音倍率を 1.0x にリセット",
    en: "Click to reset consonant scale to 1.0x",
  },
  "roll.ctx.quickVibAria": {
    zh: "快捷颤音",
    ja: "クイックビブラート",
    en: "Quick Vibrato",
  },
  "roll.ctx.quickVibClearTip": {
    zh: "清除此音符颤音",
    ja: "このノートのビブラートをクリア",
    en: "Clear vibrato on this note",
  },
  "roll.ctx.quickVibAddTip": {
    zh: "为此音符一键添加渐入颤音",
    ja: "このノートにフェードインビブラートを追加",
    en: "Add fade-in vibrato to this note",
  },

  "roll.canvasCtx.pasteAria": {
    zh: "在此粘贴",
    ja: "ここに貼り付け",
    en: "Paste Here",
  },
  "roll.canvasCtx.pasteTip": {
    zh: "在此位置粘贴音符",
    ja: "この位置にノートを貼り付け",
    en: "Paste notes here",
  },
  "roll.canvasCtx.splitSlotAria": {
    zh: "切分所在槽位",
    ja: "所属フレーズを分割",
    en: "Split Containing Slot",
  },
  "roll.canvasCtx.splitSlotTip": {
    zh: "在此处切分所在乐句槽位",
    ja: "この位置で所属フレーズスロットを分割",
    en: "Split containing phrase slot here",
  },
  "roll.canvasCtx.selectAllAria": {
    zh: "全选",
    ja: "すべて選択",
    en: "Select All",
  },
  "roll.canvasCtx.selectAllTip": {
    zh: "全选当前乐句 / 整轨音符",
    ja: "現在フレーズ / トラックの全ノートを選択",
    en: "Select all notes in active phrase or track",
  },
  "roll.canvasCtx.seekAria": {
    zh: "定位播放头",
    ja: "再生位置を移動",
    en: "Seek Playhead",
  },
  "roll.canvasCtx.seekTip": {
    zh: "将播放头定位至此",
    ja: "再生ヘッドをこの位置へ移動",
    en: "Move playhead here",
  },

  "roll.slotCtx.playAria": {
    zh: "播放乐句",
    ja: "フレーズ再生",
    en: "Play Slot",
  },
  "roll.slotCtx.playTip": {
    zh: "跳转至此句播放",
    ja: "このフレーズへ移動して再生",
    en: "Jump to this phrase and play",
  },
  "roll.slotCtx.clearAria": {
    zh: "清空乐句歌词",
    ja: "フレーズの歌詞をクリア",
    en: "Clear Slot Lyrics",
  },
  "roll.slotCtx.clearTip": {
    zh: "清空本句歌词",
    ja: "このフレーズの歌詞をクリア",
    en: "Clear phrase lyrics",
  },
  "roll.slotCtx.splitAria": {
    zh: "切分乐句槽位",
    ja: "フレーズスロットを分割",
    en: "Split Slot",
  },
  "roll.slotCtx.splitTip": {
    zh: "在此处切分乐句槽位",
    ja: "この位置でフレーズスロットを分割",
    en: "Split phrase slot here",
  },
  "roll.slotCtx.duplicateAria": {
    zh: "克隆乐句槽位",
    ja: "フレーズスロットを複製",
    en: "Duplicate Slot",
  },
  "roll.slotCtx.duplicateTip": {
    zh: "克隆此句槽位",
    ja: "このフレーズスロットを複製",
    en: "Clone this phrase slot",
  },
  "roll.slotCtx.mergeAria": {
    zh: "合并乐句槽位",
    ja: "フレーズスロットを結合",
    en: "Merge Slot",
  },
  "roll.slotCtx.mergeTip": {
    zh: "与下一槽位合并",
    ja: "次のスロットと結合",
    en: "Merge with next slot",
  },
  "roll.slotCtx.deleteAria": {
    zh: "删除乐句槽位",
    ja: "フレーズスロットを削除",
    en: "Delete Slot",
  },
  "roll.slotCtx.deleteTip": {
    zh: "删除乐句槽位",
    ja: "フレーズスロットを削除",
    en: "Delete phrase slot",
  },
  "roll.slotCtx.newEmptyTip": {
    zh: "在此位置新建空白歌词块",
    ja: "この位置に空フレーズを作成",
    en: "Create blank lyric block here",
  },
  "roll.slotCtx.regroupBelowTip": {
    zh: "将下方有词音符重划为独立歌词块（保留原歌词）",
    ja: "下部の歌詞付きノートを独立フレーズに再構成（元の歌詞を保持）",
    en: "Regroup lyric notes below into a lyric block (keep lyrics)",
  },

  "roll.secCtx.playAria": {
    zh: "播放段落",
    ja: "セクション再生",
    en: "Play Section",
  },
  "roll.secCtx.playTip": {
    zh: "跳转至本段落播放",
    ja: "このセクションへ移動して再生",
    en: "Jump to this section and play",
  },
  "roll.secCtx.renameAria": {
    zh: "重命名段落",
    ja: "セクション名変更",
    en: "Rename Section",
  },
  "roll.secCtx.renameTip": {
    zh: "重命名曲式段落",
    ja: "セクション名を変更",
    en: "Rename section",
  },
  "roll.secCtx.addSlotAria": {
    zh: "本段追加槽位",
    ja: "セクションにスロット追加",
    en: "Add Slot In Section",
  },
  "roll.secCtx.addSlotTip": {
    zh: "在本段追加空白乐句槽位",
    ja: "このセクションに空スロットを追加",
    en: "Add blank phrase slot in section",
  },
  "roll.secCtx.splitAria": {
    zh: "拆分段落",
    ja: "セクションを分割",
    en: "Split Section",
  },
  "roll.secCtx.splitTip": {
    zh: "在此处拆分曲式段落",
    ja: "この位置でセクションを分割",
    en: "Split section here",
  },
  "roll.secCtx.mergeAria": {
    zh: "与下一段落合并",
    ja: "次のセクションと結合",
    en: "Merge With Next Section",
  },
  "roll.secCtx.mergeTip": {
    zh: "与下一段落合并",
    ja: "次のセクションと結合",
    en: "Merge with next section",
  },
  "roll.secCtx.deleteAria": {
    zh: "删除段落",
    ja: "セクションを削除",
    en: "Delete Section",
  },
  "roll.secCtx.deleteTip": {
    zh: "删除曲式段落（所属乐句归入相邻段落）",
    ja: "セクションを削除（フレーズは隣接セクションへ統合）",
    en: "Delete section (phrases move to adjacent section)",
  },
  "roll.secCtx.colorAria": {
    zh: "段落色标 {color}",
    ja: "セクションカラー {color}",
    en: "Section Color {color}",
  },
  "roll.secCtx.colorTip": {
    zh: "切换段落色标",
    ja: "セクションカラーを変更",
    en: "Change section color",
  },
  "roll.secCtx.newAria": {
    zh: "新建段落",
    ja: "新規セクション",
    en: "New Section",
  },
  "roll.secCtx.newTip": {
    zh: "在此位置新建曲式段落",
    ja: "この位置に新規セクションを作成",
    en: "Create new section here",
  },
  "roll.secCtx.autoStructureAria": {
    zh: "自动重排结构",
    ja: "自動構成",
    en: "Auto Structure",
  },
  "roll.secCtx.autoStructureTip": {
    zh: "按休止符自动重排段落与乐句槽位",
    ja: "休符からセクションとフレーズを自動再構成",
    en: "Auto-detect sections & phrase slots by rests",
  },

  "roll.rangeCtx.clearAria": {
    zh: "取消播放选区",
    ja: "再生範囲を解除",
    en: "Clear Playback Range",
  },
  "roll.rangeCtx.clearTip": {
    zh: "取消播放选区",
    ja: "再生範囲を解除",
    en: "Clear playback range",
  },
  "roll.rangeCtx.loopAria": {
    zh: "切换选区循环",
    ja: "範囲ループ切替",
    en: "Toggle Range Loop",
  },
  "roll.rangeCtx.loopOffTip": {
    zh: "关闭选区循环",
    ja: "範囲ループをオフ",
    en: "Disable range loop",
  },
  "roll.rangeCtx.loopOnTip": {
    zh: "开启选区循环",
    ja: "範囲ループをオン",
    en: "Enable range loop",
  },
  "roll.rangeCtx.fitAria": {
    zh: "聚焦适配区间视图",
    ja: "範囲にビューを合わせる",
    en: "Fit View To Playback Range",
  },
  "roll.rangeCtx.fitTip": {
    zh: "聚焦适配区间视图",
    ja: "再生範囲にビューをフィット",
    en: "Fit view to playback range",
  },

  // ==================== SlotDeck.tsx ====================
  "slot.langChoice.inherit.short": {
    zh: "轨",
    ja: "軌",
    en: "TR",
  },
  "slot.langChoice.inherit.label": {
    zh: "跟随轨道",
    ja: "トラックに従う",
    en: "Follow Track",
  },
  "slot.langChoice.zh.short": {
    zh: "中",
    ja: "中",
    en: "ZH",
  },
  "slot.langChoice.zh.label": {
    zh: "中文",
    ja: "中国語",
    en: "Chinese",
  },
  "slot.langChoice.ja.short": {
    zh: "日",
    ja: "日",
    en: "JA",
  },
  "slot.langChoice.ja.label": {
    zh: "日语",
    ja: "日本語",
    en: "Japanese",
  },
  "slot.langChoice.en.short": {
    zh: "英",
    ja: "英",
    en: "EN",
  },
  "slot.langChoice.en.label": {
    zh: "英语",
    ja: "英語",
    en: "English",
  },

  "slot.header.counterTip": {
    zh: "已填音符 / 乐轨总音符",
    ja: "入力済みノート / トラック総ノート",
    en: "Filled notes / total track notes",
  },
  "slot.header.autoStructureAria": {
    zh: "自动重排结构",
    ja: "自動構成",
    en: "Auto Structure",
  },
  "slot.header.autoStructureTip": {
    zh: "按休止符自动重排段落与乐句槽位",
    ja: "休符からセクションとフレーズを自動再構成",
    en: "Auto-detect sections & phrase slots by rests",
  },
  "slot.header.addSectionAria": {
    zh: "新增曲式段落",
    ja: "セクション追加",
    en: "Add Section",
  },
  "slot.header.addSectionTip": {
    zh: "新增曲式段落",
    ja: "セクションを追加",
    en: "Add section",
  },
  "slot.header.bulkFillAria": {
    zh: "批量灌入歌词",
    ja: "一括流し込み",
    en: "Bulk Fill Slots",
  },
  "slot.header.bulkFillTip": {
    zh: "批量多行歌词一键按句灌入槽位",
    ja: "複数行の歌詞をフレーズごとに一括流し込み",
    en: "Bulk-fill multi-line lyrics into phrase slots",
  },

  "slot.bulk.caption": {
    zh: "每行对应一个预留乐句槽位（Ctrl+Enter 灌入）",
    ja: "各行が1つのフレーズスロットに対応（Ctrl+Enter で適用）",
    en: "Each line maps to one phrase slot (Ctrl+Enter to fill)",
  },
  "slot.bulk.applyAria": {
    zh: "执行按行灌入",
    ja: "一括適用",
    en: "Apply Bulk Fill",
  },
  "slot.bulk.applyTip": {
    zh: "执行按行灌入",
    ja: "行ごとに流し込む",
    en: "Fill slots line by line",
  },

  "slot.section.dragBadge": {
    zh: "段",
    ja: "部",
    en: "SEC",
  },
  "slot.section.toggleAria": {
    zh: "展开或折叠段落",
    ja: "セクション開閉",
    en: "Toggle Section",
  },
  "slot.section.expandTip": {
    zh: "展开段落",
    ja: "セクションを展開",
    en: "Expand section",
  },
  "slot.section.collapseTip": {
    zh: "折叠段落",
    ja: "セクションを折りたたむ",
    en: "Collapse section",
  },
  "slot.section.labelTip": {
    zh: "双击重命名段落 / 拖动重排段落",
    ja: "ダブルクリックで名前変更 / ドラッグで並び替え",
    en: "Double-click to rename / drag to reorder",
  },
  "slot.section.countTip": {
    zh: "本段包含 {count} 个乐句槽位",
    ja: "このセクションに {count} 個のフレーズスロット",
    en: "{count} phrase slot(s) in this section",
  },
  "slot.section.playAria": {
    zh: "播放段落",
    ja: "セクション再生",
    en: "Play Section",
  },
  "slot.section.playTip": {
    zh: "跳转至本段落播放",
    ja: "このセクションへ移動して再生",
    en: "Jump to this section and play",
  },
  "slot.section.mergeAria": {
    zh: "与下一段落合并",
    ja: "次のセクションと結合",
    en: "Merge With Next Section",
  },
  "slot.section.mergeTip": {
    zh: "与下一段落合并",
    ja: "次のセクションと結合",
    en: "Merge with next section",
  },
  "slot.section.deleteAria": {
    zh: "删除段落",
    ja: "セクションを削除",
    en: "Delete Section",
  },
  "slot.section.deleteTip": {
    zh: "删除曲式段落（所属乐句归入相邻段落）",
    ja: "セクションを削除（フレーズは隣接セクションへ統合）",
    en: "Delete section (phrases move to adjacent section)",
  },
  "slot.section.addSlotAria": {
    zh: "追加乐句槽位",
    ja: "スロットを追加",
    en: "Add Slot",
  },
  "slot.section.addSlotTip": {
    zh: "在本段追加空白乐句槽位",
    ja: "このセクションに空スロットを追加",
    en: "Add blank phrase slot in section",
  },
  "slot.section.receiveBand": {
    zh: "移入段落「{label}」",
    ja: "セクション「{label}」へ移動",
    en: "Move to section \"{label}\"",
  },
  "slot.section.emptyDropTip": {
    zh: "点击追加空白槽位，或将其他乐句槽位拖入此段落",
    ja: "クリックで空スロット追加、または他スロットをここにドロップ",
    en: "Click to add a blank slot, or drop another slot here",
  },

  "slot.placeholder.zh": {
    zh: "汉字 / 拼音",
    ja: "漢字 / ピンイン",
    en: "Hanzi / Pinyin",
  },
  "slot.placeholder.ja": {
    zh: "かな / 漢字",
    ja: "かな / 漢字",
    en: "Kana / Kanji",
  },
  "slot.placeholder.en": {
    zh: "English",
    ja: "English",
    en: "English",
  },

  "slot.card.emptyLabel": {
    zh: "空白槽位",
    ja: "空スロット",
    en: "Empty slot",
  },
  "slot.card.dropCopy": {
    zh: "复制",
    ja: "複製",
    en: "Copy",
  },
  "slot.card.dropSwap": {
    zh: "交换",
    ja: "入替",
    en: "Swap",
  },
  "slot.card.gripTip": {
    zh: "拖动交换槽位歌词（按住 Shift 复制；拖到段落标题可跨段移动）",
    ja: "ドラッグで歌詞入替（Shift で複製 / セクションヘッダーへドロップで移動）",
    en: "Drag to swap lyrics (hold Shift to copy; drop on section header to move)",
  },
  "slot.card.langAria": {
    zh: "乐句演唱语言",
    ja: "フレーズの歌唱言語",
    en: "Slot Render Language",
  },
  "slot.card.langOverrideTip": {
    zh: "本句独立演唱语言：{lang}（点击切换或恢复跟随轨道）",
    ja: "このフレーズ固有の歌唱言語：{lang}（クリックで切替・トラック追従へ復帰）",
    en: "Phrase language override: {lang} (click to switch or follow track)",
  },
  "slot.card.langInheritTip": {
    zh: "跟随轨道演唱语言：{lang}（点击为本句单独指定语言）",
    ja: "トラックの歌唱言語を追従：{lang}（クリックで個別指定）",
    en: "Following track language: {lang} (click to override for this phrase)",
  },
  "slot.card.playAria": {
    zh: "播放乐句",
    ja: "フレーズ再生",
    en: "Play Phrase",
  },
  "slot.card.playTip": {
    zh: "跳转至此句播放",
    ja: "このフレーズへ移動して再生",
    en: "Jump to this phrase and play",
  },
  "slot.card.cloneAria": {
    zh: "克隆槽位",
    ja: "スロット複製",
    en: "Clone Slot",
  },
  "slot.card.cloneTip": {
    zh: "克隆此句槽位",
    ja: "このフレーズスロットを複製",
    en: "Clone this phrase slot",
  },
  "slot.card.mergeAria": {
    zh: "合并下一槽位",
    ja: "次スロットと結合",
    en: "Merge Next Slot",
  },
  "slot.card.mergeTip": {
    zh: "与下一乐句槽位合并",
    ja: "次のフレーズスロットと結合",
    en: "Merge with next phrase slot",
  },
  "slot.card.removeAria": {
    zh: "删除槽位",
    ja: "スロット削除",
    en: "Remove Slot",
  },
  "slot.card.removeTip": {
    zh: "删除此槽位",
    ja: "このスロットを削除",
    en: "Delete this slot",
  },

  "slot.mora.candTip": {
    zh: "点击切换多音字读音（悬浮高亮左侧音符）",
    ja: "クリックで読み候補を切替（ホバーで左ノートを強調）",
    en: "Click to switch reading candidate (hover highlights note)",
  },
  "slot.mora.normalTip": {
    zh: "悬浮高亮左侧对应音符 / 点击选中试听",
    ja: "ホバーで対応ノートを強調 / クリックで選択・試聴",
    en: "Hover to highlight note / click to select & audition",
  },

  "slot.langPopover.aria": {
    zh: "选择乐句语言",
    ja: "フレーズ言語を選択",
    en: "Choose Slot Language",
  },
  "slot.langPopover.inheritTip": {
    zh: "跟随轨道语言（{lang}）",
    ja: "トラック言語に従う（{lang}）",
    en: "Follow track language ({lang})",
  },
  "slot.langPopover.setTip": {
    zh: "将本句设为{lang}",
    ja: "このフレーズを{lang}に設定",
    en: "Set phrase language to {lang}",
  },

  "slot.menu.renameSectionAria": {
    zh: "重命名段落",
    ja: "セクション名変更",
    en: "Rename Section",
  },
  "slot.menu.renameSectionTip": {
    zh: "重命名曲式段落",
    ja: "セクション名を変更",
    en: "Rename section",
  },
  "slot.menu.colorAria": {
    zh: "段落色标 {color}",
    ja: "セクションカラー {color}",
    en: "Section Color {color}",
  },
  "slot.menu.colorTip": {
    zh: "切换段落色标",
    ja: "セクションカラーを変更",
    en: "Change section color",
  },
  "slot.menu.clearSlotAria": {
    zh: "清空本句歌词",
    ja: "フレーズの歌詞をクリア",
    en: "Clear Slot Lyrics",
  },
  "slot.menu.clearSlotTip": {
    zh: "清空本句歌词",
    ja: "このフレーズの歌詞をクリア",
    en: "Clear phrase lyrics",
  },

  "slot.ghost.moveToSection": {
    zh: "移入该段",
    ja: "ここへ移動",
    en: "Move here",
  },
  "slot.ghost.placeAfter": {
    zh: "置于下方",
    ja: "下に配置",
    en: "Place below",
  },
  "slot.ghost.placeBefore": {
    zh: "置于上方",
    ja: "上に配置",
    en: "Place above",
  },
});
