"""Project format import, export, and lossless in-place patcher i18n messages."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "formats.no_extension": {
        "zh": "无扩展名",
        "ja": "拡張子なし",
        "en": "no extension",
    },
    "formats.unknown": {
        "zh": "未知",
        "ja": "不明",
        "en": "unknown",
    },
    # Import errors (routes.py & format_hub.py)
    "formats.import.missing_filename": {
        "zh": "未提供工程文件名",
        "ja": "プロジェクトファイル名が指定されていません",
        "en": "Project filename was not provided",
    },
    "formats.import.empty_file": {
        "zh": "工程文件为空",
        "ja": "プロジェクトファイルが空です",
        "en": "Project file is empty",
    },
    "formats.import.parse_failed": {
        "zh": "工程文件解析失败，请确认文件未损坏且格式受支持",
        "ja": "プロジェクトファイルの解析に失敗しました。ファイルが破損していないか、対応形式かを確認してください",
        "en": "Failed to parse project file; ensure the file is intact and in a supported format",
    },
    "formats.import.unsupported_format": {
        "zh": "暂不支持的工程格式：{ext}",
        "ja": "未対応のプロジェクト形式です：{ext}",
        "en": "Unsupported project format: {ext}",
    },
    "formats.import.unsupported_file_format": {
        "zh": "暂不支持的文件格式：{ext}",
        "ja": "未対応のファイル形式です：{ext}",
        "en": "Unsupported file format: {ext}",
    },
    "formats.import.file_not_found": {
        "zh": "工程文件不存在",
        "ja": "プロジェクトファイルが存在しません",
        "en": "Project file does not exist",
    },
    "formats.import.file_too_large": {
        "zh": "工程文件超过 50MB 安全体积上限",
        "ja": "プロジェクトファイルが 50MB の安全サイズ上限を超えています",
        "en": "Project file exceeds the 50MB safety size limit",
    },
    "formats.import.local_parse_failed": {
        "zh": "本地工程解析失败，请确认文件未损坏",
        "ja": "ローカルプロジェクトの解析に失敗しました。ファイルが破損していないか確認してください",
        "en": "Failed to parse local project; please ensure the file is not corrupted",
    },
    "formats.import.native_parse_failed": {
        "zh": "无法解析 {ext} 原生工程文件，文件内容可能已损坏",
        "ja": "{ext} ネイティブプロジェクトファイルを解析できません。ファイルが破損している可能性があります",
        "en": "Failed to parse native {ext} project file; the file may be corrupted",
    },
    "formats.import.missing_plugin": {
        "zh": "当前运行环境缺少 {ext}（{plugin_id}）解析插件",
        "ja": "現在の実行環境に {ext}（{plugin_id}）の解析プラグインがありません",
        "en": "Parser plugin for {ext} ({plugin_id}) is not available in this runtime",
    },
    "formats.import.plugin_parse_failed": {
        "zh": "无法解析 {ext} 工程文件：{error_type}",
        "ja": "{ext} プロジェクトファイルを解析できません：{error_type}",
        "en": "Failed to parse {ext} project file: {error_type}",
    },
    "formats.vsqx.xml_parse_failed": {
        "zh": "无法解析 VSQX XML 结构，文件可能已损坏",
        "ja": "VSQX の XML 構造を解析できません。ファイルが破損している可能性があります",
        "en": "Failed to parse VSQX XML structure; the file may be corrupted",
    },
    "formats.vsqx.invalid_root": {
        "zh": "不是有效的 VSQX 文档根节点（期望 vsq3/vsq4，实际为 {root}）",
        "ja": "有効な VSQX ドキュメントルートではありません（期待値: vsq3/vsq4、実際: {root}）",
        "en": "Invalid VSQX document root element (expected vsq3/vsq4, got {root})",
    },
    # Export & native save errors (routes.py & format_hub.py)
    "formats.export.unsupported_ext": {
        "zh": "不支持导出该扩展名：{ext}",
        "ja": "この拡張子へのエクスポートには対応していません：{ext}",
        "en": "Exporting to this extension is not supported: {ext}",
    },
    "formats.export.failed": {
        "zh": "工程导出失败，请尝试切换目标格式",
        "ja": "プロジェクトのエクスポートに失敗しました。別の出力形式をお試しください",
        "en": "Project export failed; try switching to another target format",
    },
    "formats.export.write_failed": {
        "zh": "保存导出文件失败，请检查目标目录写入权限",
        "ja": "エクスポートファイルの保存に失敗しました。出力先フォルダの書き込み権限を確認してください",
        "en": "Failed to save exported file; please check write permissions for the target directory",
    },
    "formats.export.non_project_plugin": {
        "zh": "不支持导出为非工程格式：{plugin}",
        "ja": "非プロジェクト形式へのエクスポートには対応していません：{plugin}",
        "en": "Exporting to non-project format is not supported: {plugin}",
    },
    "formats.export.plugin_unavailable": {
        "zh": "导出插件不可用：{plugin}",
        "ja": "エクスポートプラグインが利用できません：{plugin}",
        "en": "Export plugin is unavailable: {plugin}",
    },
    "formats.export.read_only_plugin": {
        "zh": "{plugin} 格式仅支持导入，不支持导出",
        "ja": "{plugin} 形式はインポート専用で、エクスポートには対応していません",
        "en": "Format {plugin} is read-only and does not support export",
    },
    "formats.save.invalid_native_ext": {
        "zh": "原生工程文件仅支持 .utatan 或 .kroll 扩展名",
        "ja": "ネイティブプロジェクトファイルは .utatan または .kroll 拡張子のみ対応しています",
        "en": "Native project files only support .utatan or .kroll extensions",
    },
    "formats.save.payload_too_large": {
        "zh": "工程数据超过安全体积上限",
        "ja": "プロジェクトデータが安全サイズ上限を超えています",
        "en": "Project data exceeds the safety size limit",
    },
    "formats.save.failed": {
        "zh": "保存 .utatan 工程失败",
        "ja": ".utatan プロジェクトの保存に失敗しました",
        "en": "Failed to save .utatan project",
    },
    # VPR & in-place lossless patcher errors (routes.py, format_hub.py, in_place_patcher.py)
    "formats.vpr.too_many_entries": {
        "zh": "VPR 压缩包条目数量超出安全上限",
        "ja": "VPR アーカイブのエントリ数が上限を超えています",
        "en": "VPR archive contains too many entries",
    },
    "formats.vpr.missing_sequence": {
        "zh": "VPR 工程缺少 sequence.json 文件",
        "ja": "VPR アーカイブに sequence.json が見つかりません",
        "en": "VPR archive is missing sequence.json",
    },
    "formats.vpr.uncompressed_too_large": {
        "zh": "VPR 压缩包解压体积超出安全预算",
        "ja": "VPR アーカイブの展開後サイズが許容上限を超えています",
        "en": "VPR archive exceeds uncompressed size budget",
    },
    "formats.patch.no_source_path": {
        "zh": "当前工程没有关联的本地源文件，请先另存为或导出",
        "ja": "現在のプロジェクトに関連付けられたローカル元ファイルがありません。先に別名保存またはエクスポートしてください",
        "en": "Current project has no associated local source file; save as or export first",
    },
    "formats.patch.invalid_track_index": {
        "zh": "音轨索引无效",
        "ja": "トラックインデックスが無効です",
        "en": "Invalid track index",
    },
    "formats.patch.negative_track_index": {
        "zh": "音轨索引不能为负数",
        "ja": "トラックインデックスは 0 以上である必要があります",
        "en": "Track index must be non-negative",
    },
    "formats.patch.unsupported_format": {
        "zh": "仅 .vsqx、.vpr、.ccs、.svp 格式支持原位无损回写",
        "ja": "上書きロスレス書き戻しは .vsqx、.vpr、.ccs、.svp 形式のみ対応しています",
        "en": "Lossless in-place patching is only supported for .vsqx, .vpr, .ccs, and .svp formats",
    },
    "formats.patch.unsupported_ext": {
        "zh": "仅 .vsqx、.vpr、.ccs、.svp 支持原位无损回写（当前为 {ext}）",
        "ja": "上書きロスレス書き戻しは .vsqx、.vpr、.ccs、.svp のみ対応しています（指定: {ext}）",
        "en": "In-place patching is supported for .vsqx, .vpr, .ccs, .svp (got {ext})",
    },
    "formats.patch.source_not_found": {
        "zh": "原工程文件不存在",
        "ja": "元のプロジェクトファイルが存在しません",
        "en": "Original project file does not exist",
    },
    "formats.patch.source_file_not_found": {
        "zh": "原工程文件不存在：{path}",
        "ja": "元のプロジェクトファイルが見つかりません：{path}",
        "en": "Source project file not found: {path}",
    },
    "formats.patch.source_too_large": {
        "zh": "原工程文件超过最大允许体积",
        "ja": "元のプロジェクトファイルが最大許容サイズを超えています",
        "en": "Source project file exceeds maximum allowed size",
    },
    "formats.patch.failed": {
        "zh": "原位无损回写失败",
        "ja": "上書きロスレス書き戻しに失敗しました",
        "en": "Lossless in-place patching failed",
    },
    "formats.patch.no_matching_tracks": {
        "zh": "原工程文件中未匹配到可回写的音轨，请确认源文件未被外部修改结构",
        "ja": "元プロジェクト内に書き戻し可能なトラックが見つかりませんでした。外部で構造が変更されていないか確認してください",
        "en": "No patchable tracks matched in the original project; verify the source file structure has not been altered",
    },
    "formats.patch.vsqx_track_not_found": {
        "zh": "未找到索引为 {track_index} 的 VSQX 音轨",
        "ja": "インデックス {track_index} の VSQX トラックが見つかりません",
        "en": "VSQX track index {track_index} not found",
    },
    "formats.patch.vsqx_no_parts": {
        "zh": "VSQX 音轨 {track_index} 不包含乐句片段",
        "ja": "VSQX トラック {track_index} にミュージカルパートがありません",
        "en": "VSQX track {track_index} has no musical parts",
    },
    "formats.patch.vsqx_no_notes": {
        "zh": "目标 VSQX 音轨不包含可回写的音符",
        "ja": "対象の VSQX トラックに書き戻し可能なノートがありません",
        "en": "Target VSQX track contains no notes to patch",
    },
    "formats.patch.vpr_track_not_found": {
        "zh": "未找到索引为 {track_index} 的 VPR 歌声轨",
        "ja": "インデックス {track_index} の VPR ボーカルトラックが見つかりません",
        "en": "VPR vocal track index {track_index} not found",
    },
    "formats.patch.vpr_no_notes": {
        "zh": "目标 VPR 音轨不包含可回写的音符",
        "ja": "対象の VPR トラックに書き戻し可能なノートがありません",
        "en": "Target VPR track contains no notes to patch",
    },
    "formats.patch.ccs_unit_not_found": {
        "zh": "未找到索引为 {track_index} 的 CeVIO 歌声单元",
        "ja": "インデックス {track_index} の CeVIO ソングユニットが見つかりません",
        "en": "CeVIO Song unit index {track_index} not found",
    },
    "formats.patch.ccs_missing_score": {
        "zh": "CeVIO 歌声单元 {track_index} 缺少 <Score> 节点",
        "ja": "CeVIO ソングユニット {track_index} に <Score> 要素がありません",
        "en": "CeVIO Song unit {track_index} is missing <Score>",
    },
    "formats.patch.ccs_no_notes": {
        "zh": "目标 CeVIO 歌声单元不包含可回写的音符",
        "ja": "対象の CeVIO ソングユニットに書き戻し可能なノートがありません",
        "en": "Target CeVIO Song unit contains no notes to patch",
    },
    "formats.patch.svp_track_not_found": {
        "zh": "未找到索引为 {track_index} 的 SVP 音轨",
        "ja": "インデックス {track_index} の SVP トラックが見つかりません",
        "en": "SVP track index {track_index} not found",
    },
    "formats.patch.svp_no_notes": {
        "zh": "目标 SVP 音轨不包含可回写的音符",
        "ja": "対象の SVP トラックに書き戻し可能なノートがありません",
        "en": "Target SVP track contains no notes to patch",
    },
}
