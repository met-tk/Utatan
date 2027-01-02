"""Localized messages for Utatan AI domain tools (31 tools) and curve macros (14 macros)."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    # ------------------------------------------------------------------
    # Curve Macros (curve_macros.py)
    # ------------------------------------------------------------------
    "ai_tools.curve.unsupported_channel": {
        "zh": "不支持的曲线通道 '{channel}'，合法通道: {valid}",
        "ja": "サポートされていないカーブチャンネル '{channel}' です。有効なチャンネル: {valid}",
        "en": "Unsupported curve channel '{channel}'. Valid channels: {valid}",
    },
    "ai_tools.curve.invalid_keyframe_format": {
        "zh": "关键帧格式必须是 {tick, value} 或 [tick, value]",
        "ja": "キーフレーム形式は {tick, value} または [tick, value] である必要があります",
        "en": "Keyframe format must be {tick, value} or [tick, value]",
    },
    "ai_tools.curve.invalid_keyframe_number": {
        "zh": "关键帧 tick 与 value 必须为有效数值",
        "ja": "キーフレームの tick と value は有効な数値である必要があります",
        "en": "Keyframe tick and value must be valid numbers",
    },
    "ai_tools.curve.non_finite_keyframe": {
        "zh": "关键帧包含非法非有限数值",
        "ja": "キーフレームに不正な非有限数値が含まれています",
        "en": "Keyframe contains a non-finite numeric value",
    },
    "ai_tools.curve.empty_keyframes": {
        "zh": "keyframes 不能为空",
        "ja": "keyframes は空にできません",
        "en": "keyframes cannot be empty",
    },
    "ai_tools.curve.smooth_invalid_range": {
        "zh": "平滑区间的 end_tick 必须大于 start_tick",
        "ja": "スムージング区間の end_tick は start_tick より大きい必要があります",
        "en": "end_tick must be greater than start_tick for smoothing range",
    },
    "ai_tools.curve.erase_invalid_range": {
        "zh": "擦除区间的 end_tick 不能小于 start_tick",
        "ja": "消去区間の end_tick は start_tick 未満にできません",
        "en": "end_tick cannot be less than start_tick for erase range",
    },
    # ------------------------------------------------------------------
    # Common Validation & Lookup Errors (tools.py)
    # ------------------------------------------------------------------
    "ai_tools.val.int_required": {
        "zh": "整数字段不能为空",
        "ja": "整数フィールドは空にできません",
        "en": "Integer field cannot be empty",
    },
    "ai_tools.val.int_no_bool": {
        "zh": "布尔值不能作为整数参数",
        "ja": "真偽値は整数パラメータとして使用できません",
        "en": "Boolean values cannot be used as integer parameters",
    },
    "ai_tools.val.finite_required": {
        "zh": "数值必须为有限数（禁止 NaN / Inf）",
        "ja": "数値は有限値である必要があります（NaN / Inf 不可）",
        "en": "Numeric value must be finite (NaN / Inf not allowed)",
    },
    "ai_tools.val.int_empty_str": {
        "zh": "整数字段不能为空字符串",
        "ja": "整数フィールドに空文字列は指定できません",
        "en": "Integer field cannot be an empty string",
    },
    "ai_tools.val.int_parse_failed": {
        "zh": "无法将 '{val}' 解析为整数",
        "ja": "'{val}' を整数として解析できません",
        "en": "Cannot parse '{val}' as an integer",
    },
    "ai_tools.val.int_expected": {
        "zh": "期望整数或有限数值，收到 {type_name}",
        "ja": "整数または有限数値を期待しましたが、{type_name} を受け取りました",
        "en": "Expected an integer or finite number, got {type_name}",
    },
    "ai_tools.val.float_required": {
        "zh": "浮点字段不能为空",
        "ja": "浮動小数点フィールドは空にできません",
        "en": "Float field cannot be empty",
    },
    "ai_tools.val.float_no_bool": {
        "zh": "布尔值不能作为浮点参数",
        "ja": "真偽値は浮動小数点パラメータとして使用できません",
        "en": "Boolean values cannot be used as float parameters",
    },
    "ai_tools.val.float_empty_str": {
        "zh": "浮点字段不能为空字符串",
        "ja": "浮動小数点フィールドに空文字列は指定できません",
        "en": "Float field cannot be an empty string",
    },
    "ai_tools.val.float_parse_failed": {
        "zh": "无法将 '{val}' 解析为浮点数",
        "ja": "'{val}' を浮動小数点数として解析できません",
        "en": "Cannot parse '{val}' as a float",
    },
    "ai_tools.val.float_expected": {
        "zh": "期望有限数值，收到 {type_name}",
        "ja": "有限数値を期待しましたが、{type_name} を受け取りました",
        "en": "Expected a finite number, got {type_name}",
    },
    "ai_tools.err.no_tracks": {
        "zh": "当前工程没有任何音轨",
        "ja": "現在のプロジェクトにトラックが存在しません",
        "en": "Current project has no tracks",
    },
    "ai_tools.err.track_not_found": {
        "zh": "未找到指定的音轨 ID: {track_id}",
        "ja": "指定されたトラック ID が見つかりません: {track_id}",
        "en": "Specified track ID not found: {track_id}",
    },
    "ai_tools.err.track_index_oob": {
        "zh": "音轨索引越界: {index}（当前共 {count} 轨）",
        "ja": "トラックインデックスが範囲外です: {index}（現在 {count} トラック）",
        "en": "Track index out of bounds: {index} ({count} tracks total)",
    },
    "ai_tools.err.slot_not_found": {
        "zh": "未找到指定的乐句槽位 ID: {slot_id}",
        "ja": "指定されたフレーズスロット ID が見つかりません: {slot_id}",
        "en": "Specified phrase slot ID not found: {slot_id}",
    },
    "ai_tools.err.no_target_notes": {
        "zh": "未匹配到任何目标音符，请提供 note_ids、slot_id 或 start_tick/end_tick",
        "ja": "対象ノートが一致しませんでした。note_ids、slot_id、または start_tick/end_tick を指定してください",
        "en": "No target notes matched. Provide note_ids, slot_id, or start_tick/end_tick",
    },
    # ------------------------------------------------------------------
    # Execution Wrapper Errors (execute_tool)
    # ------------------------------------------------------------------
    "ai_tools.exec.unknown_tool": {
        "zh": "未知工具: {name}",
        "ja": "不明なツールです: {name}",
        "en": "Unknown tool: {name}",
    },
    "ai_tools.exec.readonly_blocked": {
        "zh": "当前处于只读保护模式，已阻止修改工程状态（可在设置中关闭只读模式）",
        "ja": "現在読み取り専用保護モードのためプロジェクトの変更をブロックしました（設定で解除できます）",
        "en": "Read-only protection mode is active; project mutation blocked (disable read-only mode in settings)",
    },
    "ai_tools.exec.no_project": {
        "zh": "当前未连接或未加载任何 Utatan 工程，请先在主工作台打开或新建工程",
        "ja": "現在 Utatan プロジェクトが接続または読み込まれていません。メインワークベンチでプロジェクトを開くか新規作成してください",
        "en": "No Utatan project is connected or loaded. Please open or create a project in the main workbench first",
    },
    "ai_tools.exec.failed_summary": {
        "zh": "{title}失败：{error}",
        "ja": "{title}に失敗しました：{error}",
        "en": "{title} failed: {error}",
    },
    "ai_tools.exec.validation_error": {
        "zh": "工具参数校验失败：{detail}",
        "ja": "ツール引数の検証に失敗しました：{detail}",
        "en": "Tool argument validation failed: {detail}",
    },
    "ai_tools.exec.validation_summary": {
        "zh": "{title}参数校验失败：{detail}",
        "ja": "{title}の引数検証に失敗しました：{detail}",
        "en": "{title} argument validation failed: {detail}",
    },
    # ------------------------------------------------------------------
    # Domain 1: Project & Timeline
    # ------------------------------------------------------------------
    "ai_tools.project.not_connected_msg": {
        "zh": "当前未连接或未加载任何工程",
        "ja": "現在プロジェクトが接続または読み込まれていません",
        "en": "No project is currently connected or loaded",
    },
    "ai_tools.project.summary_empty": {
        "zh": "读取工程摘要（未加载工程）",
        "ja": "プロジェクト概要を取得（未読み込み）",
        "en": "Read project summary (no project loaded)",
    },
    "ai_tools.project.summary_ok": {
        "zh": "读取工程摘要：{name}（{count} 轨）",
        "ja": "プロジェクト概要を取得：{name}（{count} トラック）",
        "en": "Read project summary: {name} ({count} tracks)",
    },
    "ai_tools.project.tempos_required": {
        "zh": "tempos 至少需要包含 1 个曲速点",
        "ja": "tempos には少なくとも 1 つのテンポポイントが必要です",
        "en": "tempos must contain at least 1 tempo point",
    },
    "ai_tools.project.ts_required": {
        "zh": "time_signatures 至少需要包含 1 个拍号点",
        "ja": "time_signatures には少なくとも 1 つの拍子ポイントが必要です",
        "en": "time_signatures must contain at least 1 time signature point",
    },
    "ai_tools.project.no_changes": {
        "zh": "未提供任何需要修改的工程或时间线字段",
        "ja": "変更対象のプロジェクトまたはタイムライン項目が指定されていません",
        "en": "No project or timeline fields were provided to update",
    },
    "ai_tools.project.change_name": {
        "zh": "名称={name}",
        "ja": "名称={name}",
        "en": "name={name}",
    },
    "ai_tools.project.change_tempo": {
        "zh": "曲速={bpm}BPM({count}点)",
        "ja": "テンポ={bpm}BPM({count}点)",
        "en": "tempo={bpm}BPM ({count} pts)",
    },
    "ai_tools.project.change_ts": {
        "zh": "拍号={num}/{den}",
        "ja": "拍子={num}/{den}",
        "en": "time_sig={num}/{den}",
    },
    "ai_tools.project.change_rules": {
        "zh": "规则更新({fields})",
        "ja": "ルール更新({fields})",
        "en": "rules({fields})",
    },
    "ai_tools.list_sep": {
        "zh": "，",
        "ja": "、",
        "en": ", ",
    },
    "ai_tools.project.edit_summary": {
        "zh": "更新工程时间线与规则：{changes}",
        "ja": "プロジェクトのタイムラインとルールを更新：{changes}",
        "en": "Updated project timeline and rules: {changes}",
    },
    "ai_tools.project.edit_tx": {
        "zh": "更新工程与时间线设置",
        "ja": "プロジェクトとタイムライン設定を更新",
        "en": "Update project and timeline settings",
    },
    # ------------------------------------------------------------------
    # Domain 2: Multi-track Management
    # ------------------------------------------------------------------
    "ai_tools.tracks.list_summary": {
        "zh": "列出全部 {count} 条音轨",
        "ja": "全 {count} トラックを一覧表示",
        "en": "Listed all {count} tracks",
    },
    "ai_tools.tracks.add_summary": {
        "zh": "新建音轨「{name}」",
        "ja": "トラック「{name}」を作成",
        "en": "Created track '{name}'",
    },
    "ai_tools.tracks.add_tx": {
        "zh": "新建音轨 {name}",
        "ja": "トラック作成 {name}",
        "en": "Add track {name}",
    },
    "ai_tools.tracks.dup_summary": {
        "zh": "复制音轨「{src}」为「{dst}」",
        "ja": "トラック「{src}」を「{dst}」として複製",
        "en": "Duplicated track '{src}' as '{dst}'",
    },
    "ai_tools.tracks.dup_tx": {
        "zh": "复制音轨 {name}",
        "ja": "トラック複製 {name}",
        "en": "Duplicate track {name}",
    },
    "ai_tools.tracks.delete_last_err": {
        "zh": "工程至少需要保留 1 条音轨，无法删除最后一条音轨",
        "ja": "プロジェクトには最低 1 トラック必要です。最後のトラックは削除できません",
        "en": "A project must keep at least 1 track; cannot delete the last track",
    },
    "ai_tools.tracks.delete_summary": {
        "zh": "删除音轨「{name}」",
        "ja": "トラック「{name}」を削除",
        "en": "Deleted track '{name}'",
    },
    "ai_tools.tracks.delete_tx": {
        "zh": "删除音轨 {name}",
        "ja": "トラック削除 {name}",
        "en": "Delete track {name}",
    },
    "ai_tools.tracks.rename_missing_name": {
        "zh": "rename 操作需要提供新的 name",
        "ja": "rename 操作には新しい name が必要です",
        "en": "rename action requires a new name",
    },
    "ai_tools.tracks.rename_summary": {
        "zh": "重命名音轨「{old}」为「{new}」",
        "ja": "トラック名を「{old}」から「{new}」に変更",
        "en": "Renamed track '{old}' to '{new}'",
    },
    "ai_tools.tracks.rename_tx": {
        "zh": "重命名音轨为 {name}",
        "ja": "トラック名変更 {name}",
        "en": "Rename track to {name}",
    },
    "ai_tools.tracks.select_summary": {
        "zh": "切换激活音轨至「{name}」",
        "ja": "アクティブトラックを「{name}」に切り替え",
        "en": "Switched active track to '{name}'",
    },
    "ai_tools.tracks.select_tx": {
        "zh": "切换音轨 {name}",
        "ja": "トラック切替 {name}",
        "en": "Select track {name}",
    },
    "ai_tools.tracks.mix_muted": {
        "zh": "静音={val}",
        "ja": "ミュート={val}",
        "en": "muted={val}",
    },
    "ai_tools.tracks.mix_solo": {
        "zh": "独奏={val}",
        "ja": "ソロ={val}",
        "en": "solo={val}",
    },
    "ai_tools.tracks.mix_volume": {
        "zh": "音量={val}",
        "ja": "音量={val}",
        "en": "volume={val}",
    },
    "ai_tools.tracks.mix_color": {
        "zh": "颜色={val}",
        "ja": "色={val}",
        "en": "color={val}",
    },
    "ai_tools.tracks.mix_ghost": {
        "zh": "幽灵音符={val}",
        "ja": "ゴーストノート={val}",
        "en": "ghost={val}",
    },
    "ai_tools.tracks.mix_type": {
        "zh": "类型={val}",
        "ja": "種類={val}",
        "en": "type={val}",
    },
    "ai_tools.tracks.mix_missing": {
        "zh": "set_mix 需要至少指定 muted/solo/volume/color/show_ghost/track_type 之一",
        "ja": "set_mix では muted/solo/volume/color/show_ghost/track_type のうち少なくとも 1 つを指定してください",
        "en": "set_mix requires at least one of muted/solo/volume/color/show_ghost/track_type",
    },
    "ai_tools.tracks.mix_summary": {
        "zh": "调整音轨「{name}」混音参数（{changes}）",
        "ja": "トラック「{name}」のミックス設定を調整（{changes}）",
        "en": "Updated mix parameters for track '{name}' ({changes})",
    },
    "ai_tools.tracks.mix_tx": {
        "zh": "调整音轨 {name} 混音",
        "ja": "トラック {name} のミックス調整",
        "en": "Adjust track {name} mix",
    },
    "ai_tools.tracks.voice_vv": {
        "zh": "VOICEVOX歌姬={val}",
        "ja": "VOICEVOX 歌手={val}",
        "en": "VOICEVOX singer={val}",
    },
    "ai_tools.tracks.voice_clear_ds": {
        "zh": "清除DiffSinger声库",
        "ja": "DiffSinger 音源を解除",
        "en": "cleared DiffSinger voicebank",
    },
    "ai_tools.tracks.voice_ds": {
        "zh": "DiffSinger声库={val}",
        "ja": "DiffSinger 音源={val}",
        "en": "DiffSinger bank={val}",
    },
    "ai_tools.tracks.voice_speaker": {
        "zh": "音色说话人={val}",
        "ja": "話者/スタイル={val}",
        "en": "speaker={val}",
    },
    "ai_tools.tracks.voice_lang": {
        "zh": "语言={val}",
        "ja": "言語={val}",
        "en": "language={val}",
    },
    "ai_tools.tracks.voice_missing": {
        "zh": "set_voice 需要至少指定 singer_id/diffsinger_bank_id/diffsinger_speaker/lyric_language 之一",
        "ja": "set_voice では singer_id/diffsinger_bank_id/diffsinger_speaker/lyric_language のうち少なくとも 1 つを指定してください",
        "en": "set_voice requires at least one of singer_id/diffsinger_bank_id/diffsinger_speaker/lyric_language",
    },
    "ai_tools.tracks.voice_summary": {
        "zh": "设置音轨「{name}」声库与语言（{changes}）",
        "ja": "トラック「{name}」の音源と言語を設定（{changes}）",
        "en": "Updated voicebank and language for track '{name}' ({changes})",
    },
    "ai_tools.tracks.voice_tx": {
        "zh": "设置音轨 {name} 声库",
        "ja": "トラック {name} の音源設定",
        "en": "Set voicebank for track {name}",
    },
    "ai_tools.tracks.shift_nonzero": {
        "zh": "shift_ticks 需要提供非零的 delta_ticks",
        "ja": "shift_ticks には 0 以外の delta_ticks が必要です",
        "en": "shift_ticks requires a non-zero delta_ticks",
    },
    "ai_tools.tracks.shift_negative": {
        "zh": "整体平移会导致部分音符起始位置小于 0 tick",
        "ja": "全体シフトにより一部ノートの開始位置が 0 tick 未満になります",
        "en": "Shifting would move some note start positions below 0 ticks",
    },
    "ai_tools.tracks.shift_summary": {
        "zh": "将音轨「{name}」整体平移 {delta:+d} ticks",
        "ja": "トラック「{name}」全体を {delta:+d} ticks シフト",
        "en": "Shifted track '{name}' by {delta:+d} ticks",
    },
    "ai_tools.tracks.shift_tx": {
        "zh": "整体平移音轨 {name}",
        "ja": "トラック {name} を全体シフト",
        "en": "Shift track {name}",
    },
    # ------------------------------------------------------------------
    # Domain 3: Notes & Ornaments
    # ------------------------------------------------------------------
    "ai_tools.notes.query_summary": {
        "zh": "查询音轨「{name}」音符：命中 {total} 个，返回 {returned} 个",
        "ja": "トラック「{name}」のノート検索：{total} 個一致、{returned} 個返却",
        "en": "Queried notes in track '{name}': {total} matched, {returned} returned",
    },
    "ai_tools.notes.add_empty": {
        "zh": "add 操作需要提供非空的 notes_to_add 列表",
        "ja": "add 操作には空でない notes_to_add リストが必要です",
        "en": "add action requires a non-empty notes_to_add list",
    },
    "ai_tools.notes.add_summary": {
        "zh": "在音轨「{name}」新增 {count} 个音符",
        "ja": "トラック「{name}」に {count} 個のノートを追加",
        "en": "Added {count} notes to track '{name}'",
    },
    "ai_tools.notes.add_tx": {
        "zh": "新增 {count} 个音符",
        "ja": "{count} 個のノートを追加",
        "en": "Add {count} notes",
    },
    "ai_tools.notes.updates_empty": {
        "zh": "{action} 操作需要提供非空的 updates 列表",
        "ja": "{action} 操作には空でない updates リストが必要です",
        "en": "{action} action requires a non-empty updates list",
    },
    "ai_tools.notes.update_none_matched": {
        "zh": "未找到任何匹配的音符 ID: {ids}",
        "ja": "一致するノート ID が見つかりません: {ids}",
        "en": "No matching note IDs found: {ids}",
    },
    "ai_tools.notes.update_summary": {
        "zh": "更新音轨「{name}」{count} 个音符属性/歌词",
        "ja": "トラック「{name}」の {count} 個のノート属性/歌詞を更新",
        "en": "Updated properties/lyrics for {count} notes in track '{name}'",
    },
    "ai_tools.notes.update_tx": {
        "zh": "修改 {count} 个音符",
        "ja": "{count} 個のノートを編集",
        "en": "Edit {count} notes",
    },
    "ai_tools.notes.split_missing": {
        "zh": "split 操作需要提供 splits 或 note_ids",
        "ja": "split 操作には splits または note_ids が必要です",
        "en": "split action requires splits or note_ids",
    },
    "ai_tools.notes.split_oob": {
        "zh": "音符 {note_id} 的切分点 {cut} 超出音符范围 [{start}, {end}]",
        "ja": "ノート {note_id} の分割位置 {cut} がノート範囲 [{start}, {end}] の外です",
        "en": "Split tick {cut} for note {note_id} is outside note range [{start}, {end}]",
    },
    "ai_tools.notes.split_none": {
        "zh": "没有可切分的有效音符（音符长度需至少 30 ticks）",
        "ja": "分割可能な有効ノートがありません（ノート長は 30 ticks 以上必要）",
        "en": "No valid notes to split (note length must be at least 30 ticks)",
    },
    "ai_tools.notes.split_summary": {
        "zh": "切分 {count} 个音符",
        "ja": "{count} 個のノートを分割",
        "en": "Split {count} notes",
    },
    "ai_tools.notes.split_tx": {
        "zh": "切分 {count} 个音符",
        "ja": "{count} 個のノートを分割",
        "en": "Split {count} notes",
    },
    "ai_tools.notes.delete_all_locked": {
        "zh": "目标音符均处于锁定状态，如需强制删除请传入 force_locked=true",
        "ja": "対象ノートはすべてロック状態です。強制削除する場合は force_locked=true を指定してください",
        "en": "All target notes are locked; pass force_locked=true to force deletion",
    },
    "ai_tools.notes.delete_summary": {
        "zh": "从音轨「{name}」删除 {count} 个音符",
        "ja": "トラック「{name}」から {count} 個のノートを削除",
        "en": "Deleted {count} notes from track '{name}'",
    },
    "ai_tools.notes.delete_tx": {
        "zh": "删除 {count} 个音符",
        "ja": "{count} 個のノートを削除",
        "en": "Delete {count} notes",
    },
    "ai_tools.notes.merge_min_two": {
        "zh": "merge 操作至少需要 2 个音符",
        "ja": "merge 操作には少なくとも 2 個のノートが必要です",
        "en": "merge action requires at least 2 notes",
    },
    "ai_tools.notes.merge_summary": {
        "zh": "合并 {count} 个音符为单个音符（长度 {length} ticks）",
        "ja": "{count} 個のノートを 1 つに結合（長さ {length} ticks）",
        "en": "Merged {count} notes into one (length {length} ticks)",
    },
    "ai_tools.notes.merge_tx": {
        "zh": "合并 {count} 个音符",
        "ja": "{count} 個のノートを結合",
        "en": "Merge {count} notes",
    },
    "ai_tools.notes.transpose_nonzero": {
        "zh": "transpose 操作需要提供非零的 semitones",
        "ja": "transpose 操作には 0 以外の semitones が必要です",
        "en": "transpose action requires a non-zero semitones value",
    },
    "ai_tools.notes.transpose_summary": {
        "zh": "对 {count} 个音符移调 {semitones:+d} 半音",
        "ja": "{count} 個のノートを {semitones:+d} 半音トランスポーズ",
        "en": "Transposed {count} notes by {semitones:+d} semitones",
    },
    "ai_tools.notes.transpose_tx": {
        "zh": "移调 {semitones:+d} 半音",
        "ja": "{semitones:+d} 半音移調",
        "en": "Transpose {semitones:+d} semitones",
    },
    "ai_tools.notes.shift_nonzero": {
        "zh": "shift_time 操作需要提供非零的 delta_ticks",
        "ja": "shift_time 操作には 0 以外の delta_ticks が必要です",
        "en": "shift_time action requires a non-zero delta_ticks",
    },
    "ai_tools.notes.shift_summary": {
        "zh": "平移 {count} 个音符 {delta:+d} ticks",
        "ja": "{count} 個のノートを {delta:+d} ticks 移動",
        "en": "Shifted {count} notes by {delta:+d} ticks",
    },
    "ai_tools.notes.shift_tx": {
        "zh": "平移 {count} 个音符",
        "ja": "{count} 個のノートを移動",
        "en": "Shift {count} notes",
    },
    "ai_tools.notes.resize_missing": {
        "zh": "resize 操作需要提供 length、scale 或 delta_ticks 之一",
        "ja": "resize 操作には length、scale、または delta_ticks のいずれかが必要です",
        "en": "resize action requires one of length, scale, or delta_ticks",
    },
    "ai_tools.notes.resize_summary": {
        "zh": "调整 {count} 个音符时值长度",
        "ja": "{count} 個のノート長を調整",
        "en": "Resized duration of {count} notes",
    },
    "ai_tools.notes.resize_tx": {
        "zh": "调整 {count} 个音符长度",
        "ja": "{count} 個のノート長を調整",
        "en": "Resize {count} notes",
    },
    "ai_tools.notes.quantize_summary": {
        "zh": "按 {grid} ticks 网格量化 {count} 个音符",
        "ja": "{count} 個のノートを {grid} ticks グリッドでクオンタイズ",
        "en": "Quantized {count} notes to {grid}-tick grid",
    },
    "ai_tools.notes.quantize_tx": {
        "zh": "网格量化 {count} 个音符",
        "ja": "{count} 個のノートをクオンタイズ",
        "en": "Quantize {count} notes",
    },
    "ai_tools.notes.legato_summary": {
        "zh": "连音修整延长 {count} 个音符尾部间隙",
        "ja": "レガート調整で {count} 個のノート語尾の隙間を延長",
        "en": "Extended tail gaps on {count} notes for legato",
    },
    "ai_tools.notes.legato_tx": {
        "zh": "连音处理 {count} 个音符",
        "ja": "{count} 個のノートをレガート処理",
        "en": "Apply legato to {count} notes",
    },
    "ai_tools.notes.slur_summary": {
        "zh": "设置 {count} 个音符延音连线状态为 {val}",
        "ja": "{count} 個のノートのスラー状態を {val} に設定",
        "en": "Set slur state to {val} for {count} notes",
    },
    "ai_tools.notes.slur_tx": {
        "zh": "设置延音连线 ({count} 音符)",
        "ja": "スラー設定 ({count} ノート)",
        "en": "Set slur ({count} notes)",
    },
    "ai_tools.notes.lock_summary": {
        "zh": "将 {count} 个音符设为锁定状态",
        "ja": "{count} 個のノートをロック状態に設定",
        "en": "Locked {count} notes",
    },
    "ai_tools.notes.unlock_summary": {
        "zh": "将 {count} 个音符设为解锁状态",
        "ja": "{count} 個のノートのロックを解除",
        "en": "Unlocked {count} notes",
    },
    "ai_tools.notes.lock_tx": {
        "zh": "锁定 {count} 个音符",
        "ja": "{count} 個のノートをロック",
        "en": "Lock {count} notes",
    },
    "ai_tools.notes.unlock_tx": {
        "zh": "解锁 {count} 个音符",
        "ja": "{count} 個のノートをロック解除",
        "en": "Unlock {count} notes",
    },
    "ai_tools.ornament.scale_must_be_list": {
        "zh": "scale_pitch_classes 必须是整数列表",
        "ja": "scale_pitch_classes は整数リストである必要があります",
        "en": "scale_pitch_classes must be a list of integers",
    },
    "ai_tools.ornament.scale_oob": {
        "zh": "调内音级必须在 0..11 范围内，收到 {val}",
        "ja": "スケールピッチクラスは 0..11 の範囲内である必要があります（受信値: {val}）",
        "en": "Scale pitch class must be within 0..11, got {val}",
    },
    "ai_tools.ornament.no_notes_breath": {
        "zh": "当前音轨没有任何音符，无法插入换气音符",
        "ja": "現在のトラックにノートがないためブレスノートを挿入できません",
        "en": "Track has no notes; cannot insert breath notes",
    },
    "ai_tools.ornament.no_breath_targets": {
        "zh": "未匹配到任何可前置换气的目标音符",
        "ja": "ブレスを前置できる対象ノートが見つかりませんでした",
        "en": "No target notes matched for breath insertion",
    },
    "ai_tools.ornament.breath_gap_too_small": {
        "zh": "目标音符前置休止间隙均不足 {min_gap} ticks 或已有换气，未能插入换气音符",
        "ja": "対象ノート前の休符間隔が {min_gap} ticks 未満または既存ブレスがあるため挿入できませんでした",
        "en": "No breath notes inserted; preceding rests are shorter than {min_gap} ticks or breaths already exist",
    },
    "ai_tools.ornament.breath_summary": {
        "zh": "在音轨「{name}」乐句前插入 {count} 个换气音符 (br)",
        "ja": "トラック「{name}」のフレーズ前に {count} 個のブレスノート (br) を挿入",
        "en": "Inserted {count} breath notes (br) before phrases in track '{name}'",
    },
    "ai_tools.ornament.breath_tx": {
        "zh": "插入 {count} 个乐句换气音符",
        "ja": "{count} 個のフレーズブレスを挿入",
        "en": "Insert {count} phrase breath notes",
    },
    "ai_tools.ornament.grace_none": {
        "zh": "目标音符过短或处于锁定状态，未能插入前置调内倚音",
        "ja": "対象ノートが短すぎるかロック状態のため、前打音を挿入できませんでした",
        "en": "Target notes are too short or locked; no diatonic grace notes inserted",
    },
    "ai_tools.ornament.grace_summary": {
        "zh": "为音轨「{name}」{count} 个音符添加调内前置倚音（{musical_key}）",
        "ja": "トラック「{name}」の {count} 個のノートにスケール内前打音を追加（{musical_key}）",
        "en": "Added diatonic grace notes to {count} notes in track '{name}' ({musical_key})",
    },
    "ai_tools.ornament.grace_tx": {
        "zh": "添加 {count} 个调内倚音",
        "ja": "{count} 個のスケール内前打音を追加",
        "en": "Add {count} diatonic grace notes",
    },
    "ai_tools.ornament.mordent_none": {
        "zh": "目标音符过短（波音/转音花腔至少需要 120 ticks）或处于锁定状态",
        "ja": "対象ノートが短すぎる（モルデント/ターンには 120 ticks 以上必要）かロック状態です",
        "en": "Target notes are too short (mordent/turn requires at least 120 ticks) or locked",
    },
    "ai_tools.ornament.mordent_summary": {
        "zh": "在音轨「{name}」生成调内波音/转音花腔（新增 {count} 个延音装饰音）",
        "ja": "トラック「{name}」にスケール内モルデント/ターン装飾を生成（{count} 個のスラー装飾音を追加）",
        "en": "Generated diatonic mordent/turn ornaments in track '{name}' ({count} slur ornament notes added)",
    },
    "ai_tools.ornament.mordent_tx": {
        "zh": "添加调内波音/转音花腔",
        "ja": "スケール内モルデント/ターンを追加",
        "en": "Add diatonic mordent/turn ornaments",
    },
    # ------------------------------------------------------------------
    # Domain 4: Musical Context, Sections & Phrase Slots
    # ------------------------------------------------------------------
    "ai_tools.context.summary": {
        "zh": "分析音轨「{name}」全局音乐语境：{musical_key}，音域 {low}..{high}，共 {returned}/{total} 个乐句",
        "ja": "トラック「{name}」の楽曲コンテキストを分析：{musical_key}、音域 {low}..{high}、計 {returned}/{total} フレーズ",
        "en": "Analyzed musical context for track '{name}': {musical_key}, range {low}..{high}, {returned}/{total} phrases",
    },
    "ai_tools.structure.get_summary": {
        "zh": "获取音轨「{name}」曲式结构：{sections} 个段落，{slots} 个乐句槽位",
        "ja": "トラック「{name}」の楽曲構成を取得：{sections} セクション、{slots} フレーズスロット",
        "en": "Loaded structure for track '{name}': {sections} sections, {slots} phrase slots",
    },
    "ai_tools.structure.detect_summary": {
        "zh": "自动识别音轨「{name}」结构：{sections} 段、{slots} 个乐句槽位",
        "ja": "トラック「{name}」の構成を自動検出：{sections} セクション、{slots} フレーズスロット",
        "en": "Auto-detected structure for track '{name}': {sections} sections, {slots} phrase slots",
    },
    "ai_tools.structure.detect_tx": {
        "zh": "自动识别曲式段落与乐句槽位",
        "ja": "楽曲セクションとフレーズスロットを自動検出",
        "en": "Auto-detect sections and phrase slots",
    },
    "ai_tools.sections.invalid_range": {
        "zh": "段落结束位置不能小于起始位置",
        "ja": "セクションの終了位置は開始位置未満にできません",
        "en": "Section end tick cannot be earlier than start tick",
    },
    "ai_tools.sections.add_summary": {
        "zh": "新增曲式段落「{label}」[{start}..{end}]",
        "ja": "セクション「{label}」[{start}..{end}] を追加",
        "en": "Added section '{label}' [{start}..{end}]",
    },
    "ai_tools.sections.add_tx": {
        "zh": "新增段落 {label}",
        "ja": "セクション追加 {label}",
        "en": "Add section {label}",
    },
    "ai_tools.sections.reorder_missing": {
        "zh": "reorder 操作需要提供 section_ids_order 列表",
        "ja": "reorder 操作には section_ids_order リストが必要です",
        "en": "reorder action requires section_ids_order list",
    },
    "ai_tools.sections.reorder_summary": {
        "zh": "重新排列 {count} 个曲式段落顺序",
        "ja": "{count} 個のセクション順を並び替え",
        "en": "Reordered {count} musical sections",
    },
    "ai_tools.sections.reorder_tx": {
        "zh": "调整曲式段落顺序",
        "ja": "セクション順を変更",
        "en": "Reorder musical sections",
    },
    "ai_tools.sections.missing_id": {
        "zh": "{action} 操作需要提供 section_id",
        "ja": "{action} 操作には section_id が必要です",
        "en": "{action} action requires section_id",
    },
    "ai_tools.sections.not_found": {
        "zh": "未找到曲式段落 ID: {section_id}",
        "ja": "セクション ID が見つかりません: {section_id}",
        "en": "Section ID not found: {section_id}",
    },
    "ai_tools.sections.rename_missing": {
        "zh": "rename 操作需要提供新的 label 或 color",
        "ja": "rename 操作には新しい label または color が必要です",
        "en": "rename action requires a new label or color",
    },
    "ai_tools.sections.rename_summary": {
        "zh": "更新段落「{old}」为「{new}」",
        "ja": "セクション「{old}」を「{new}」に更新",
        "en": "Updated section '{old}' to '{new}'",
    },
    "ai_tools.sections.rename_tx": {
        "zh": "重命名段落 {label}",
        "ja": "セクション名変更 {label}",
        "en": "Rename section {label}",
    },
    "ai_tools.sections.delete_summary": {
        "zh": "删除曲式段落「{label}」",
        "ja": "セクション「{label}」を削除",
        "en": "Deleted section '{label}'",
    },
    "ai_tools.sections.delete_tx": {
        "zh": "删除段落 {label}",
        "ja": "セクション削除 {label}",
        "en": "Delete section {label}",
    },
    "ai_tools.slots.invalid_range": {
        "zh": "{action} 需要合法的 start_tick < end_tick",
        "ja": "{action} には有効な start_tick < end_tick が必要です",
        "en": "{action} requires valid start_tick < end_tick",
    },
    "ai_tools.slots.add_summary": {
        "zh": "新增乐句槽位 [{start}..{end}]",
        "ja": "フレーズスロット [{start}..{end}] を追加",
        "en": "Added phrase slot [{start}..{end}]",
    },
    "ai_tools.slots.add_tx": {
        "zh": "新增乐句槽位",
        "ja": "フレーズスロットを追加",
        "en": "Add phrase slot",
    },
    "ai_tools.slots.missing_id": {
        "zh": "{action} 操作需要提供 slot_id",
        "ja": "{action} 操作には slot_id が必要です",
        "en": "{action} action requires slot_id",
    },
    "ai_tools.slots.not_found": {
        "zh": "未找到乐句槽位 ID: {slot_id}",
        "ja": "フレーズスロット ID が見つかりません: {slot_id}",
        "en": "Phrase slot ID not found: {slot_id}",
    },
    "ai_tools.slots.split_oob": {
        "zh": "切分位置 {cut} 必须严格位于槽位范围 ({start}, {end}) 内",
        "ja": "分割位置 {cut} はスロット範囲 ({start}, {end}) の内側である必要があります",
        "en": "Split tick {cut} must be strictly within slot range ({start}, {end})",
    },
    "ai_tools.slots.split_summary": {
        "zh": "在 {cut} tick 处拆分乐句槽位",
        "ja": "{cut} tick の位置でフレーズスロットを分割",
        "en": "Split phrase slot at tick {cut}",
    },
    "ai_tools.slots.split_tx": {
        "zh": "拆分乐句槽位",
        "ja": "フレーズスロットを分割",
        "en": "Split phrase slot",
    },
    "ai_tools.slots.merge_last_err": {
        "zh": "该槽位已是最后一个槽位，无法向后合并",
        "ja": "最後のスロットのため次のスロットと結合できません",
        "en": "This is already the last slot and cannot be merged forward",
    },
    "ai_tools.slots.merge_summary": {
        "zh": "合并相邻乐句槽位至 [{start}..{end}]",
        "ja": "隣接フレーズスロットを [{start}..{end}] に結合",
        "en": "Merged adjacent phrase slots into [{start}..{end}]",
    },
    "ai_tools.slots.merge_tx": {
        "zh": "合并乐句槽位",
        "ja": "フレーズスロットを結合",
        "en": "Merge phrase slots",
    },
    "ai_tools.slots.delete_summary": {
        "zh": "删除乐句槽位 {slot_id}",
        "ja": "フレーズスロット {slot_id} を削除",
        "en": "Deleted phrase slot {slot_id}",
    },
    "ai_tools.slots.delete_tx": {
        "zh": "删除乐句槽位",
        "ja": "フレーズスロットを削除",
        "en": "Delete phrase slot",
    },
    "ai_tools.slots.dup_summary": {
        "zh": "复制乐句槽位至 [{start}..{end}]",
        "ja": "フレーズスロットを [{start}..{end}] に複製",
        "en": "Duplicated phrase slot to [{start}..{end}]",
    },
    "ai_tools.slots.dup_tx": {
        "zh": "复制乐句槽位",
        "ja": "フレーズスロットを複製",
        "en": "Duplicate phrase slot",
    },
    "ai_tools.slots.move_missing_sec": {
        "zh": "move_to_section 需要提供 section_id",
        "ja": "move_to_section には section_id が必要です",
        "en": "move_to_section requires section_id",
    },
    "ai_tools.slots.target_sec_not_found": {
        "zh": "未找到目标段落 ID: {section_id}",
        "ja": "対象セクション ID が見つかりません: {section_id}",
        "en": "Target section ID not found: {section_id}",
    },
    "ai_tools.slots.move_summary": {
        "zh": "将乐句槽位归属移动至段落「{label}」",
        "ja": "フレーズスロットの所属をセクション「{label}」へ移動",
        "en": "Moved phrase slot to section '{label}'",
    },
    "ai_tools.slots.move_tx": {
        "zh": "移动槽位至段落 {label}",
        "ja": "スロットをセクション {label} へ移動",
        "en": "Move slot to section {label}",
    },
    "ai_tools.slots.swap_missing_target": {
        "zh": "swap_or_copy_lyric 需要提供 target_slot_id",
        "ja": "swap_or_copy_lyric には target_slot_id が必要です",
        "en": "swap_or_copy_lyric requires target_slot_id",
    },
    "ai_tools.slots.target_slot_not_found": {
        "zh": "未找到目标乐句槽位 ID: {slot_id}",
        "ja": "対象フレーズスロット ID が見つかりません: {slot_id}",
        "en": "Target phrase slot ID not found: {slot_id}",
    },
    "ai_tools.slots.swap_summary": {
        "zh": "互换乐句槽位 {src} 与 {dst} 的歌词并重新对齐",
        "ja": "フレーズスロット {src} と {dst} の歌詞を入れ替えて再整列",
        "en": "Swapped lyrics between slots {src} and {dst} and realigned",
    },
    "ai_tools.slots.copy_summary": {
        "zh": "复制乐句槽位 {src} 与 {dst} 的歌词并重新对齐",
        "ja": "フレーズスロット {src} から {dst} へ歌詞をコピーして再整列",
        "en": "Copied lyrics from slot {src} to {dst} and realigned",
    },
    "ai_tools.slots.swap_tx": {
        "zh": "互换乐句槽位歌词",
        "ja": "フレーズスロットの歌詞を入れ替え",
        "en": "Swap phrase slot lyrics",
    },
    "ai_tools.slots.copy_tx": {
        "zh": "复制乐句槽位歌词",
        "ja": "フレーズスロットの歌詞をコピー",
        "en": "Copy phrase slot lyrics",
    },
    "ai_tools.slots.clear_summary": {
        "zh": "清空乐句槽位 {slot_id} 歌词",
        "ja": "フレーズスロット {slot_id} の歌詞を消去",
        "en": "Cleared lyrics in phrase slot {slot_id}",
    },
    "ai_tools.slots.clear_tx": {
        "zh": "清空乐句槽位歌词",
        "ja": "フレーズスロットの歌詞を消去",
        "en": "Clear phrase slot lyrics",
    },
    # ------------------------------------------------------------------
    # Domain 5: Lyrics Analysis, Filling & Notepad
    # ------------------------------------------------------------------
    "ai_tools.lyrics.analyze_summary": {
        "zh": "分拍分析完成（{lyric_lang}）：共 {morae} 拍 / {tokens} 个词元",
        "ja": "モーラ分析完了（{lyric_lang}）：計 {morae} 拍 / {tokens} トークン",
        "en": "Lyric mora analysis complete ({lyric_lang}): {morae} morae / {tokens} tokens",
    },
    "ai_tools.lyrics.fill_slot_summary": {
        "zh": "槽位 {slot_id} 填词对齐：填充 {assigned}/{total} 音符，溢出 {overflow} 拍，空余 {unfilled} 音符",
        "ja": "スロット {slot_id} 歌詞整列：{assigned}/{total} ノート割当、溢れ {overflow} 拍、空き {unfilled} ノート",
        "en": "Aligned slot {slot_id}: assigned {assigned}/{total} notes, {overflow} overflow, {unfilled} unfilled",
    },
    "ai_tools.lyrics.fill_slot_tx": {
        "zh": "填词对齐槽位 {slot_id}",
        "ja": "スロット {slot_id} へ歌詞整列",
        "en": "Fill lyrics in slot {slot_id}",
    },
    "ai_tools.lyrics.batch_missing": {
        "zh": "batch_fill_lyrics 需要提供 bulk_text、slot_lyrics 或 slot_updates 之一",
        "ja": "batch_fill_lyrics には bulk_text、slot_lyrics、slot_updates のいずれかが必要です",
        "en": "batch_fill_lyrics requires one of bulk_text, slot_lyrics, or slot_updates",
    },
    "ai_tools.lyrics.batch_summary": {
        "zh": "批量填词对齐音轨「{name}」：已填充 {assigned}/{total} 音符，总溢出 {overflow} 拍",
        "ja": "トラック「{name}」へ一括歌詞整列：{assigned}/{total} ノート割当、総溢れ {overflow} 拍",
        "en": "Batch-filled lyrics in track '{name}': {assigned}/{total} notes assigned, {overflow} overflow total",
    },
    "ai_tools.lyrics.batch_tx": {
        "zh": "批量填词与分拍对齐",
        "ja": "一括歌詞入力と拍数整列",
        "en": "Batch fill and align lyrics",
    },
    "ai_tools.notepad.list_summary": {
        "zh": "列出工程歌词本共 {count} 页",
        "ja": "プロジェクト歌詞メモ帳を一覧表示（計 {count} ページ）",
        "en": "Listed {count} project lyric notepad pages",
    },
    "ai_tools.notepad.empty": {
        "zh": "工程歌词本当前为空",
        "ja": "プロジェクト歌詞メモ帳は現在空です",
        "en": "Project lyric notepad is currently empty",
    },
    "ai_tools.notepad.not_found": {
        "zh": "未找到歌词本页面 ID: {page_id}",
        "ja": "歌詞メモページ ID が見つかりません: {page_id}",
        "en": "Notepad page ID not found: {page_id}",
    },
    "ai_tools.notepad.read_summary": {
        "zh": "读取歌词本页面「{title}」（{length} 字符）",
        "ja": "歌詞メモページ「{title}」を読み取り（{length} 文字）",
        "en": "Read notepad page '{title}' ({length} chars)",
    },
    "ai_tools.notepad.limit_reached": {
        "zh": "歌词本页数已达上限 (64)",
        "ja": "歌詞メモのページ数が上限 (64) に達しました",
        "en": "Lyric notepad page limit reached (64)",
    },
    "ai_tools.notepad.add_summary": {
        "zh": "新建歌词本页面「{title}」",
        "ja": "歌詞メモページ「{title}」を作成",
        "en": "Created notepad page '{title}'",
    },
    "ai_tools.notepad.add_tx": {
        "zh": "新建歌词本 {title}",
        "ja": "歌詞メモ作成 {title}",
        "en": "Create notepad page {title}",
    },
    "ai_tools.notepad.missing_id": {
        "zh": "{action} 操作需要提供 page_id",
        "ja": "{action} 操作には page_id が必要です",
        "en": "{action} action requires page_id",
    },
    "ai_tools.notepad.rename_missing": {
        "zh": "rename 操作需要提供新的 title",
        "ja": "rename 操作には新しい title が必要です",
        "en": "rename action requires a new title",
    },
    "ai_tools.notepad.rename_summary": {
        "zh": "重命名歌词本「{old}」为「{new}」",
        "ja": "歌詞メモを「{old}」から「{new}」に改名",
        "en": "Renamed notepad page '{old}' to '{new}'",
    },
    "ai_tools.notepad.rename_tx": {
        "zh": "重命名歌词本 {title}",
        "ja": "歌詞メモ改名 {title}",
        "en": "Rename notepad page {title}",
    },
    "ai_tools.notepad.update_missing": {
        "zh": "update 操作需要提供 content",
        "ja": "update 操作には content が必要です",
        "en": "update action requires content",
    },
    "ai_tools.notepad.update_summary": {
        "zh": "更新歌词本页面「{title}」（{length} 字符）",
        "ja": "歌詞メモページ「{title}」を更新（{length} 文字）",
        "en": "Updated notepad page '{title}' ({length} chars)",
    },
    "ai_tools.notepad.update_tx": {
        "zh": "更新歌词本 {title}",
        "ja": "歌詞メモ更新 {title}",
        "en": "Update notepad page {title}",
    },
    "ai_tools.notepad.delete_summary": {
        "zh": "删除歌词本页面「{title}」",
        "ja": "歌詞メモページ「{title}」を削除",
        "en": "Deleted notepad page '{title}'",
    },
    "ai_tools.notepad.delete_tx": {
        "zh": "删除歌词本 {title}",
        "ja": "歌詞メモ削除 {title}",
        "en": "Delete notepad page {title}",
    },
    # ------------------------------------------------------------------
    # Domain 6: Expression Curves, Gestures, Phonemes & Retake
    # ------------------------------------------------------------------
    "ai_tools.expr.inspect_summary": {
        "zh": "检查音轨「{name}」调音参数：{pitch_pts} 个音高锚点，{channels} 条活动曲线通道",
        "ja": "トラック「{name}」の調声パラメータを確認：ピッチアンカー {pitch_pts} 点、有効カーブ {channels} チャンネル",
        "en": "Inspected tuning parameters for track '{name}': {pitch_pts} pitch anchors, {channels} active curve channels",
    },
    "ai_tools.expr.predict_no_notes": {
        "zh": "指定区间内没有任何音符，无法预测基线曲线",
        "ja": "指定区間内にノートがないためベースラインカーブを予測できません",
        "en": "No notes found in the specified range; cannot predict baseline curves",
    },
    "ai_tools.expr.predict_need_bank": {
        "zh": "DiffSinger 曲线预测需要指定 bank_id 或先为音轨绑定 DiffSinger 声库",
        "ja": "DiffSinger カーブ予測には bank_id の指定、またはトラックへの DiffSinger 音源割り当てが必要です",
        "en": "DiffSinger curve prediction requires bank_id or a DiffSinger voicebank bound to the track",
    },
    "ai_tools.expr.predict_summary": {
        "zh": "预测音轨「{name}」AI 基线表现力曲线（引擎：{engine}，覆盖 {count} 音符）",
        "ja": "トラック「{name}」の AI ベースライン表現カーブを予測（エンジン：{engine}、対象 {count} ノート）",
        "en": "Predicted AI baseline expression curves for track '{name}' (engine: {engine}, {count} notes)",
    },
    "ai_tools.expr.pitch_summary": {
        "zh": "更新音轨「{name}」PCHIP 音高锚点（写入 {upserted} 点，总计 {total} 点）",
        "ja": "トラック「{name}」の PCHIP ピッチアンカーを更新（書込 {upserted} 点、合計 {total} 点）",
        "en": "Updated PCHIP pitch anchors for track '{name}' ({upserted} written, {total} total)",
    },
    "ai_tools.expr.pitch_tx": {
        "zh": "调整 PCHIP 音高控制锚点",
        "ja": "PCHIP ピッチアンカーを調整",
        "en": "Adjust PCHIP pitch control points",
    },
    # 11 Vocal Gesture Macros
    "ai_tools.gesture.scoop": {
        "zh": "入音滑音 (scoop)",
        "ja": "しゃくり (scoop)",
        "en": "Pitch scoop (scoop)",
    },
    "ai_tools.gesture.fall": {
        "zh": "尾音下坠/上挑 (fall)",
        "ja": "フォール/跳ね上げ (fall)",
        "en": "Tail fall/flick (fall)",
    },
    "ai_tools.gesture.portamento": {
        "zh": "连音过渡弯音 (portamento)",
        "ja": "ポルタメント (portamento)",
        "en": "Portamento glide (portamento)",
    },
    "ai_tools.gesture.vibrato_ramp": {
        "zh": "渐强颤音 (vibrato_ramp)",
        "ja": "ディレイビブラート (vibrato_ramp)",
        "en": "Vibrato ramp (vibrato_ramp)",
    },
    "ai_tools.gesture.breathy_release": {
        "zh": "气声收尾 (breathy_release)",
        "ja": "息混じりリリース (breathy_release)",
        "en": "Breathy release (breathy_release)",
    },
    "ai_tools.gesture.tension_push": {
        "zh": "高潮张力推进 (tension_push)",
        "ja": "サビ張力プッシュ (tension_push)",
        "en": "Tension push (tension_push)",
    },
    "ai_tools.gesture.falsetto_flip": {
        "zh": "假音气声翻转 (falsetto_flip)",
        "ja": "ファルセット切替 (falsetto_flip)",
        "en": "Falsetto flip (falsetto_flip)",
    },
    "ai_tools.gesture.sob_break": {
        "zh": "哭腔哽咽断奏 (sob_break)",
        "ja": "泣きしゃくり/声割れ (sob_break)",
        "en": "Vocal sob break (sob_break)",
    },
    "ai_tools.gesture.growl_accent": {
        "zh": "嘶哑爆发重音 (growl_accent)",
        "ja": "がなりアクセント (growl_accent)",
        "en": "Growl accent (growl_accent)",
    },
    "ai_tools.gesture.straight_contrast": {
        "zh": "克制直音反差 (straight_contrast)",
        "ja": "抑制ストレート対比 (straight_contrast)",
        "en": "Straight tone contrast (straight_contrast)",
    },
    "ai_tools.gesture.phrase_arch": {
        "zh": "乐句拱形动态 (phrase_arch)",
        "ja": "フレーズアーチ強弱 (phrase_arch)",
        "en": "Phrase dynamic arch (phrase_arch)",
    },
    "ai_tools.gesture.summary": {
        "zh": "对音轨「{name}」{count} 个音符施加声乐技法：{label}",
        "ja": "トラック「{name}」の {count} 個のノートにボーカル技法を適用：{label}",
        "en": "Applied vocal gesture to {count} notes in track '{name}': {label}",
    },
    "ai_tools.gesture.tx": {
        "zh": "施加声乐技法：{label}",
        "ja": "ボーカル技法を適用：{label}",
        "en": "Apply vocal gesture: {label}",
    },
    "ai_tools.expr.none_speaker": {
        "zh": "无",
        "ja": "なし",
        "en": "none",
    },
    "ai_tools.expr.morph_summary": {
        "zh": "设置音轨「{name}」音色融合目标说话人为 {speaker}",
        "ja": "トラック「{name}」の音色モーフィング先話者を {speaker} に設定",
        "en": "Set morph target speaker for track '{name}' to {speaker}",
    },
    "ai_tools.expr.morph_tx": {
        "zh": "设置音色融合目标说话人",
        "ja": "音色モーフィング先話者を設定",
        "en": "Set morph target speaker",
    },
    "ai_tools.expr.channel_required": {
        "zh": "{action} 操作需要指定 channel",
        "ja": "{action} 操作には channel の指定が必要です",
        "en": "{action} action requires channel",
    },
    "ai_tools.expr.draw_keyframes_required": {
        "zh": "draw 操作需要提供非空的 keyframes 关键帧列表",
        "ja": "draw 操作には空でない keyframes リストが必要です",
        "en": "draw action requires a non-empty keyframes list",
    },
    "ai_tools.expr.draw_summary": {
        "zh": "绘制音轨「{name}」{channel} 曲线（{count} 关键帧）",
        "ja": "トラック「{name}」の {channel} カーブを描画（{count} キーフレーム）",
        "en": "Drew {channel} curve on track '{name}' ({count} keyframes)",
    },
    "ai_tools.expr.draw_tx": {
        "zh": "绘制 {channel} 表现力曲线",
        "ja": "{channel} 表現カーブを描画",
        "en": "Draw {channel} expression curve",
    },
    "ai_tools.expr.range_required": {
        "zh": "{action} 操作需要提供 start_tick 与 end_tick",
        "ja": "{action} 操作には start_tick と end_tick の指定が必要です",
        "en": "{action} action requires start_tick and end_tick",
    },
    "ai_tools.expr.smooth_summary": {
        "zh": "平滑音轨「{name}」{channel} 曲线 [{start}..{end}]",
        "ja": "トラック「{name}」の {channel} カーブを平滑化 [{start}..{end}]",
        "en": "Smoothed {channel} curve on track '{name}' [{start}..{end}]",
    },
    "ai_tools.expr.smooth_tx": {
        "zh": "平滑 {channel} 曲线",
        "ja": "{channel} カーブを平滑化",
        "en": "Smooth {channel} curve",
    },
    "ai_tools.expr.erase_summary": {
        "zh": "擦除音轨「{name}」{channel} 区间 [{start}..{end}]",
        "ja": "トラック「{name}」の {channel} カーブ区間 [{start}..{end}] を消去",
        "en": "Erased {channel} curve on track '{name}' [{start}..{end}]",
    },
    "ai_tools.expr.erase_tx": {
        "zh": "擦除 {channel} 曲线",
        "ja": "{channel} カーブを消去",
        "en": "Erase {channel} curve",
    },
    "ai_tools.phoneme.note_not_found": {
        "zh": "未找到音符 ID: {note_id}",
        "ja": "ノート ID が見つかりません: {note_id}",
        "en": "Note ID not found: {note_id}",
    },
    "ai_tools.phoneme.limit_reached": {
        "zh": "音素时值覆写数量已达上限 ({limit})",
        "ja": "音素タイミング上書き件数が上限 ({limit}) に達しました",
        "en": "Phoneme timing override limit reached ({limit})",
    },
    "ai_tools.phoneme.missing_input": {
        "zh": "set_phoneme_timing 需要提供 overrides 或 remove_note_ids",
        "ja": "set_phoneme_timing には overrides または remove_note_ids が必要です",
        "en": "set_phoneme_timing requires overrides or remove_note_ids",
    },
    "ai_tools.phoneme.summary": {
        "zh": "更新音轨「{name}」音素时值微调（写入 {upserted} 项，移除 {removed} 项）",
        "ja": "トラック「{name}」の音素タイミングを更新（書込 {upserted} 件、削除 {removed} 件）",
        "en": "Updated phoneme timing for track '{name}' ({upserted} written, {removed} removed)",
    },
    "ai_tools.phoneme.tx": {
        "zh": "调整音素咬字时值",
        "ja": "音素タイミングを調整",
        "en": "Adjust phoneme timing",
    },
    "ai_tools.retake.invalid_range": {
        "zh": "AI 重抽选区的 end_tick 必须大于 start_tick",
        "ja": "AI リテイク区間の end_tick は start_tick より大きい必要があります",
        "en": "AI retake region end_tick must be greater than start_tick",
    },
    "ai_tools.retake.need_bank": {
        "zh": "AI 区域重抽需要为音轨绑定 DiffSinger 声库或显式提供 bank_id",
        "ja": "AI リテイクにはトラックへの DiffSinger 音源割り当て、または bank_id の明示指定が必要です",
        "en": "AI retake requires a DiffSinger voicebank bound to the track or an explicit bank_id",
    },
    "ai_tools.retake.no_notes": {
        "zh": "音轨内没有音符，无法执行 AI 重抽",
        "ja": "トラック内にノートがないため AI リテイクを実行できません",
        "en": "Track has no notes; cannot run AI retake",
    },
    "ai_tools.retake.summary": {
        "zh": "对音轨「{name}」[{start}..{end}] 执行 AI 重抽（目标={target}, seed={seed}）",
        "ja": "トラック「{name}」[{start}..{end}] で AI リテイクを実行（対象={target}, seed={seed}）",
        "en": "Ran AI retake on track '{name}' [{start}..{end}] (target={target}, seed={seed})",
    },
    "ai_tools.retake.tx": {
        "zh": "执行 DiffSinger 区域 AI 重抽",
        "ja": "DiffSinger 区間 AI リテイクを実行",
        "en": "Run DiffSinger regional AI retake",
    },
    # ------------------------------------------------------------------
    # Domain 7-10: Transport, View, Voicebanks, Clipboard, Save, Tx
    # ------------------------------------------------------------------
    "ai_tools.transport.invalid_range": {
        "zh": "play_range 需要提供合法的 start_tick < end_tick",
        "ja": "play_range には有効な start_tick < end_tick が必要です",
        "en": "play_range requires valid start_tick < end_tick",
    },
    "ai_tools.transport.summary": {
        "zh": "发送走带控制指令：{action}",
        "ja": "トランスポート制御コマンドを送信：{action}",
        "en": "Sent transport command: {action}",
    },
    "ai_tools.view.focus_need_start": {
        "zh": "focus_range 需要提供 start_tick",
        "ja": "focus_range には start_tick が必要です",
        "en": "focus_range requires start_tick",
    },
    "ai_tools.view.summary": {
        "zh": "发送工作台视图协同指令：{action}",
        "ja": "ワークベンチビュー連携コマンドを送信：{action}",
        "en": "Sent workbench view command: {action}",
    },
    "ai_tools.voicebanks.summary": {
        "zh": "查询可用声库：VOICEVOX {vv_count} 项，已装 DiffSinger {ds_count} 套",
        "ja": "利用可能音源を取得：VOICEVOX {vv_count} 件、導入済み DiffSinger {ds_count} 種",
        "en": "Listed available voicebanks: {vv_count} VOICEVOX singers, {ds_count} installed DiffSinger banks",
    },
    "ai_tools.export.clipboard_summary": {
        "zh": "生成 {engine} 剪贴板歌词文本（{count} 音符）",
        "ja": "{engine} 用クリップボード歌詞テキストを生成（{count} ノート）",
        "en": "Generated {engine} clipboard lyrics ({count} notes)",
    },
    "ai_tools.save.default_reason": {
        "zh": "AI 已完成当前阶段编辑，建议保存工程",
        "ja": "AI が現在の編集ステップを完了しました。プロジェクトの保存をおすすめします",
        "en": "AI completed the current editing stage; saving the project is recommended",
    },
    "ai_tools.save.summary": {
        "zh": "已向主工作台发起手动保存确认提示（方式：{kind}，未静默写盘）",
        "ja": "メインワークベンチに手動保存確認プロンプトを送信しました（形式：{kind}、無断書込なし）",
        "en": "Requested manual save confirmation in main workbench (kind: {kind}; no silent disk write)",
    },
    "ai_tools.tx.begin_step_summary": {
        "zh": "开启命名操作步骤：{title}",
        "ja": "名前付き操作ステップを開始：{title}",
        "en": "Started named operation step: {title}",
    },
    "ai_tools.tx.list_summary": {
        "zh": "查询最近 {count} 条 AI 操作事务记录",
        "ja": "直近 {count} 件の AI 操作トランザクション履歴を取得",
        "en": "Listed {count} recent AI transaction records",
    },
    "ai_tools.tx.redo_summary": {
        "zh": "恢复 AI 操作事务 {tx_id}",
        "ja": "AI 操作トランザクション {tx_id} を復元",
        "en": "Restored AI transaction {tx_id}",
    },
    "ai_tools.tx.revert_summary": {
        "zh": "撤回 AI 操作事务 {tx_id}（模式：{mode}）",
        "ja": "AI 操作トランザクション {tx_id} を取り消し（モード：{mode}）",
        "en": "Reverted AI transaction {tx_id} (mode: {mode})",
    },
    # ------------------------------------------------------------------
    # Tool Schema Field Descriptions (used dynamically when exporting schemas)
    # ------------------------------------------------------------------
    "ai_tools.field.include_notepad_titles": {
        "zh": "是否包含歌词本页标题列表",
        "ja": "歌詞メモ帳のページタイトル一覧を含めるか",
        "en": "Whether to include the list of lyric notepad page titles",
    },
    "ai_tools.field.project_name": {
        "zh": "新的工程名称",
        "ja": "新しいプロジェクト名",
        "en": "New project name",
    },
    "ai_tools.field.tempos": {
        "zh": "完整替换工程曲速表（按 position 升序）",
        "ja": "プロジェクトのテンポマップを全置換（position 昇順）",
        "en": "Replace full project tempo map (sorted ascending by position)",
    },
    "ai_tools.field.time_signatures": {
        "zh": "完整替换拍号表（按 bar_index 升序）",
        "ja": "拍子マップを全置換（bar_index 昇順）",
        "en": "Replace full time signature map (sorted ascending by bar_index)",
    },
    "ai_tools.field.target_engine": {
        "zh": "目标虚拟歌手引擎",
        "ja": "対象仮想歌手エンジン",
        "en": "Target virtual singer engine",
    },
    "ai_tools.field.lyric_language_default": {
        "zh": "工程默认填词语言 ja/zh/en",
        "ja": "プロジェクト既定の歌詞言語 ja/zh/en",
        "en": "Project default lyric language (ja/zh/en)",
    },
    "ai_tools.field.kana_mode": {
        "zh": "日语假名输出模式",
        "ja": "日本語仮名出力モード",
        "en": "Japanese kana output mode",
    },
    "ai_tools.field.particles": {
        "zh": "日语助词读音规则",
        "ja": "日本語助詞の読みルール",
        "en": "Japanese particle pronunciation rules",
    },
    "ai_tools.field.sokuon_strategy": {
        "zh": "促音策略",
        "ja": "促音処理ルール",
        "en": "Sokuon (small tsu) handling strategy",
    },
    "ai_tools.field.choon_strategy": {
        "zh": "长音策略",
        "ja": "長音処理ルール",
        "en": "Choon (prolonged sound mark) handling strategy",
    },
    "ai_tools.field.newline_align_rest": {
        "zh": "换行对齐休止符开关",
        "ja": "改行と休符の整列スイッチ",
        "en": "Align line breaks to rest gaps",
    },
    "ai_tools.field.auto_fill_phonemes": {
        "zh": "自动填充音素开关",
        "ja": "音素自動入力スイッチ",
        "en": "Automatically populate phonemes",
    },
    "ai_tools.field.track_id": {
        "zh": "目标音轨 ID，省略则使用当前激活音轨",
        "ja": "対象トラック ID（省略時は現在のアクティブトラック）",
        "en": "Target track ID (defaults to active track if omitted)",
    },
    "ai_tools.field.track_index": {
        "zh": "目标音轨索引",
        "ja": "対象トラックインデックス",
        "en": "Target track index",
    },
    "ai_tools.field.clear_diffsinger_bank": {
        "zh": "为 True 时清空该轨 DiffSinger 声库绑定",
        "ja": "True の場合、このトラックの DiffSinger 音源割り当てを解除",
        "en": "When true, clear the track's DiffSinger voicebank binding",
    },
    "ai_tools.field.ornament_direction": {
        "zh": "装饰方向：up(向上/下倚上滑或上波音)、down(向下/上倚下滑或下波音)、auto(按乐句走向自动选择)",
        "ja": "装飾方向：up（上向き）、down（下向き）、auto（フレーズ進行から自動選択）",
        "en": "Ornament direction: up, down, or auto (inferred from phrase contour)",
    },
    "ai_tools.field.grace_ticks": {
        "zh": "倚音或单个波音装饰音时长 (ticks)",
        "ja": "前打音または個別装飾音の長さ (ticks)",
        "en": "Duration of grace note or individual ornament note (ticks)",
    },
    "ai_tools.field.breath_ticks": {
        "zh": "换气音符 br 时长 (ticks)",
        "ja": "ブレスノート br の長さ (ticks)",
        "en": "Duration of breath note br (ticks)",
    },
    "ai_tools.field.min_breath_gap_ticks": {
        "zh": "插入换气音符所需的最小前置休止间隙 (ticks)",
        "ja": "ブレス挿入に必要な最小前置休符間隔 (ticks)",
        "en": "Minimum preceding rest gap required to insert a breath note (ticks)",
    },
    "ai_tools.field.scale_pitch_classes": {
        "zh": "可选手动指定调内音级 (0..11, C=0)，省略则用 Krumhansl-Schmuckler 自动推算",
        "ja": "手動指定するスケール音高クラス (0..11, C=0)。省略時は Krumhansl-Schmuckler で自動推定",
        "en": "Optional diatonic pitch classes (0..11, C=0); auto-estimated via Krumhansl-Schmuckler when omitted",
    },
    "ai_tools.field.add_glide": {
        "zh": "是否为倚音或花腔衔接柔和音高滑音",
        "ja": "前打音や装飾音の繋ぎに滑らかなピッチグライドを付与するか",
        "en": "Whether to add smooth pitch glides across grace/ornament notes",
    },
    "ai_tools.field.max_phrases": {
        "zh": "最多返回的乐句数量 (1..200)",
        "ja": "返却する最大フレーズ数 (1..200)",
        "en": "Maximum number of phrases to return (1..200)",
    },
    "ai_tools.field.swap_flag": {
        "zh": "swap_or_copy_lyric 为 True 时互换歌词，False 时复制到目标槽位",
        "ja": "swap_or_copy_lyric で True なら歌詞入替、False なら対象スロットへコピー",
        "en": "For swap_or_copy_lyric: true swaps lyrics, false copies to target slot",
    },
    "ai_tools.field.analyze_text": {
        "zh": "待分拍校验的歌词文本",
        "ja": "モーラ検証を行う歌詞テキスト",
        "en": "Lyric text to analyze for mora/syllable counts",
    },
    "ai_tools.field.lyric_language_opt": {
        "zh": "语言 ja/zh/en，省略则沿用当前工程",
        "ja": "言語 ja/zh/en（省略時は現在プロジェクト既定値を使用）",
        "en": "Language ja/zh/en (uses project default when omitted)",
    },
    "ai_tools.field.slot_lyrics_map": {
        "zh": "slot_id -> lyric_text 映射",
        "ja": "slot_id -> lyric_text のマッピング",
        "en": "Mapping of slot_id -> lyric_text",
    },
    "ai_tools.field.bulk_text": {
        "zh": "整首多行歌词（每行依次填入一个乐句槽位）",
        "ja": "曲全体の複数行歌詞（1 行ずつ順にフレーズスロットへ割当）",
        "en": "Full multi-line lyrics (one line mapped to each phrase slot in order)",
    },
    "ai_tools.field.curve_channel": {
        "zh": "曲线通道名（13 条标准通道之一；smooth 支持 pitch_points；erase 支持 pitch_points 或 all）",
        "ja": "カーブチャンネル名（13 標準チャンネルのいずれか。smooth は pitch_points 対応、erase は pitch_points/all 対応）",
        "en": "Curve channel name (one of 13 standard channels; smooth also accepts pitch_points; erase also accepts pitch_points or all)",
    },
    "ai_tools.field.include_catalog_summary": {
        "zh": "是否附带未安装的推荐声库简表",
        "ja": "未インストールの推奨音源カタログ件数を含めるか",
        "en": "Whether to include catalog summary count for uninstalled recommended voicebanks",
    },
    "ai_tools.field.named_step_title": {
        "zh": "新阶段操作步骤的简洁概括标题",
        "ja": "新しい操作ステージの簡潔なタイトル",
        "en": "Concise title summarizing the new operation stage",
    },
    "ai_tools.field.revert_mode": {
        "zh": "checkpoint 整点回滚或 single 正交单步撤回",
        "ja": "checkpoint 一括ロールバックまたは single 単独取り消し",
        "en": "checkpoint full rollback or single orthogonal step revert",
    },
    "ai_tools.field.redo_flag": {
        "zh": "为 True 时恢复已撤回的事务",
        "ja": "True の場合、取り消し済みトランザクションを復元",
        "en": "When true, restore a previously reverted transaction",
    },
    # ------------------------------------------------------------------
    # 31 Tool Titles & Descriptions (ai_tools.spec.<tool_name>.title / description)
    # ------------------------------------------------------------------
    "ai_tools.spec.get_project_summary.title": {
        "zh": "读取工程摘要",
        "ja": "プロジェクト概要を取得",
        "en": "Get Project Summary",
    },
    "ai_tools.spec.get_project_summary.description": {
        "zh": "读取当前 Utatan 工程摘要，包含工程名、BPM 曲速、拍号、语言与填词规则、所有音轨概览、当前选区与歌词本页列表。",
        "ja": "現在の Utatan プロジェクト概要（名称、BPM、拍子、言語・作詞ルール、全トラック概況、選択状態、歌詞メモ一覧）を取得します。",
        "en": "Read the current Utatan project summary including project name, BPM, time signatures, language/lyric rules, track overviews, selection, and notepad pages.",
    },
    "ai_tools.spec.edit_project_timeline.title": {
        "zh": "编辑工程时间线与规则",
        "ja": "プロジェクトのタイムラインとルールを編集",
        "en": "Edit Project Timeline & Rules",
    },
    "ai_tools.spec.edit_project_timeline.description": {
        "zh": "修改工程名称、曲速表 tempos、拍号表 time_signatures、目标引擎 target_engine 及 VocalRulesConfig 填词/助词/促音/长音规则。",
        "ja": "プロジェクト名、テンポ表 tempos、拍子表 time_signatures、対象エンジン target_engine、および VocalRulesConfig の作詞/助詞/促音/長音ルールを変更します。",
        "en": "Modify project name, tempo map, time signatures, target_engine, and VocalRulesConfig lyric/particle/sokuon/choon rules.",
    },
    "ai_tools.spec.list_tracks.title": {
        "zh": "列出工程音轨",
        "ja": "トラック一覧を取得",
        "en": "List Project Tracks",
    },
    "ai_tools.spec.list_tracks.description": {
        "zh": "列出当前工程的全部音轨详情（ID、索引、名称、M/S/音量、声库绑定、语言、音符与槽位统计、是否含调音参数）。",
        "ja": "現在プロジェクトの全トラック詳細（ID、インデックス、名称、M/S/音量、音源、言語、ノート/スロット数、調声パラメータ有無）を一覧取得します。",
        "en": "List detailed info for all tracks in the project (ID, index, name, mute/solo/volume, voicebank, language, note/slot counts, expression status).",
    },
    "ai_tools.spec.manage_track.title": {
        "zh": "多轨管理",
        "ja": "マルチトラック管理",
        "en": "Manage Tracks",
    },
    "ai_tools.spec.manage_track.description": {
        "zh": "对音轨执行增删改切：add/duplicate/delete/rename/select/set_mix(静音独奏音量颜色幽灵)/set_voice(VOICEVOX或DiffSinger声库与语言)/shift_ticks(整体平移)。",
        "ja": "トラックの操作を実行：add/duplicate/delete/rename/select/set_mix（ミュート・ソロ・音量・色・ゴースト）/set_voice（VOICEVOX・DiffSinger 音源と言語）/shift_ticks（全体シフト）。",
        "en": "Perform track operations: add/duplicate/delete/rename/select/set_mix (mute/solo/volume/color/ghost)/set_voice (VOICEVOX or DiffSinger voicebank & language)/shift_ticks.",
    },
    "ai_tools.spec.query_notes.title": {
        "zh": "分页查询音符",
        "ja": "ノートをページング検索",
        "en": "Query Notes",
    },
    "ai_tools.spec.query_notes.description": {
        "zh": "按音轨、乐句槽位、tick 区间、选区或未填词条件分页查询紧凑音符列表（含音高名、起止位置、歌词、音素、锁定状态）。",
        "ja": "トラック、フレーズスロット、tick 区間、選択範囲、未入力条件でコンパクトなノート一覧をページング取得します（音名・位置・歌詞・音素・ロック状態含む）。",
        "en": "Query paginated compact note lists by track, phrase slot, tick range, selection, or unfilled status (including pitch name, span, lyric, phoneme, lock).",
    },
    "ai_tools.spec.batch_edit_notes.title": {
        "zh": "批量编辑音符",
        "ja": "ノートを一括編集",
        "en": "Batch Edit Notes",
    },
    "ai_tools.spec.batch_edit_notes.description": {
        "zh": "批量执行音符操作：add/update/delete/transpose/shift_time/resize/quantize/split/merge/legato/set_slur/set_lock/set_note_language_lyric_phoneme。",
        "ja": "ノートの一括操作を実行：add/update/delete/transpose/shift_time/resize/quantize/split/merge/legato/set_slur/set_lock/set_note_language_lyric_phoneme。",
        "en": "Perform batch note operations: add/update/delete/transpose/shift_time/resize/quantize/split/merge/legato/set_slur/set_lock/set_note_language_lyric_phoneme.",
    },
    "ai_tools.spec.ornament_notes.title": {
        "zh": "调内倚音/花腔与换气",
        "ja": "スケール内装飾音・こぶし・ブレス",
        "en": "Ornament Notes & Breaths",
    },
    "ai_tools.spec.ornament_notes.description": {
        "zh": "按 Krumhansl-Schmuckler 自动推算调内音阶（或自定义 scale_pitch_classes）为旋律音符添加调内前置倚音 (grace_note)、长音波音/转音花腔 (mordent_turn) 或乐句前置换气音符 br (breath_note)，严格防重叠且支持完整撤回。",
        "ja": "Krumhansl-Schmuckler で自動推定したスケール（または指定 scale_pitch_classes）に基づき、前打音 (grace_note)、ロングトーンのモルデント/ターン装飾 (mordent_turn)、またはフレーズ前ブレス br (breath_note) を重複防止付きで追加します。",
        "en": "Add diatonic grace notes (grace_note), sustained mordent/turn ornaments (mordent_turn), or pre-phrase breath notes br (breath_note) using Krumhansl-Schmuckler scale estimation or custom scale_pitch_classes, preventing overlap and supporting full undo.",
    },
    "ai_tools.spec.analyze_musical_context.title": {
        "zh": "全局音乐语境分析",
        "ja": "全体楽曲コンテキスト分析",
        "en": "Analyze Musical Context",
    },
    "ai_tools.spec.analyze_musical_context.description": {
        "zh": "一次性紧凑分析全曲调性/音阶（Krumhansl-Schmuckler）、总音域、BPM/拍号、各乐句完整歌词（槽位为空时自动从音符拼接还原）、相对音域高度、旋律轮廓、音符密度、长音列表、句前换气间隙及既有调音状态。",
        "ja": "曲全体のキー/スケール（Krumhansl-Schmuckler）、音域、BPM/拍子、各フレーズの完全な歌詞（空スロット時はノートから復元）、相対音高、輪郭、密度、ロングトーン、前ブレス間隔、既存調声状態を一括分析します。",
        "en": "Analyze overall key/scale (Krumhansl-Schmuckler), vocal range, BPM/time signature, full phrase lyrics (reconstructed from notes when slots are empty), relative height, contour, density, sustained notes, pre-phrase breath gaps, and existing tuning in one compact call.",
    },
    "ai_tools.spec.get_structure.title": {
        "zh": "读取曲式段落与槽位",
        "ja": "楽曲セクションとスロットを取得",
        "en": "Get Musical Structure",
    },
    "ai_tools.spec.get_structure.description": {
        "zh": "获取指定音轨的全部曲式段落（Sections）与乐句槽位（PhraseSlots），包含每个槽位的起止位置、音符数、已填词数和当前歌词。",
        "ja": "指定トラックの全セクション（Sections）とフレーズスロット（PhraseSlots）の位置・ノート数・入力済み数・現在の歌詞を取得します。",
        "en": "Get all musical sections and phrase slots for a track, including tick bounds, note counts, filled counts, and current lyrics.",
    },
    "ai_tools.spec.auto_detect_structure.title": {
        "zh": "自动识别曲式与槽位",
        "ja": "楽曲構成とスロットを自動検出",
        "en": "Auto-Detect Structure",
    },
    "ai_tools.spec.auto_detect_structure.description": {
        "zh": "基于休止符间隙自动切分旋律为曲式段落与乐句槽位，并重新执行槽位歌词对齐。",
        "ja": "休符間隔に基づいてメロディをセクションとフレーズスロットへ自動分割し、歌詞整列を再実行します。",
        "en": "Automatically segment the melody into musical sections and phrase slots based on rest gaps, then realign slot lyrics.",
    },
    "ai_tools.spec.manage_sections.title": {
        "zh": "管理曲式段落",
        "ja": "楽曲セクション管理",
        "en": "Manage Sections",
    },
    "ai_tools.spec.manage_sections.description": {
        "zh": "对曲式段落执行 add/rename/reorder/delete 操作。",
        "ja": "楽曲セクションに対して add/rename/reorder/delete 操作を実行します。",
        "en": "Perform add, rename, reorder, or delete operations on musical sections.",
    },
    "ai_tools.spec.manage_slots.title": {
        "zh": "管理乐句槽位",
        "ja": "フレーズスロット管理",
        "en": "Manage Phrase Slots",
    },
    "ai_tools.spec.manage_slots.description": {
        "zh": "对乐句槽位执行 add/split_at_tick/merge_next/delete/duplicate/move_to_section/create_from_range/swap_or_copy_lyric/clear_lyric，并自动保持对齐同步。",
        "ja": "フレーズスロットに対して add/split_at_tick/merge_next/delete/duplicate/move_to_section/create_from_range/swap_or_copy_lyric/clear_lyric を実行し、整列同期を維持します。",
        "en": "Perform add/split_at_tick/merge_next/delete/duplicate/move_to_section/create_from_range/swap_or_copy_lyric/clear_lyric on phrase slots with automatic alignment sync.",
    },
    "ai_tools.spec.analyze_lyrics_mora.title": {
        "zh": "歌词分拍与读音分析",
        "ja": "歌詞モーラ・読み分析",
        "en": "Analyze Lyrics & Mora",
    },
    "ai_tools.spec.analyze_lyrics_mora.description": {
        "zh": "使用 Utatan 日/中/英形态学引擎精确计算歌词拍数（morae/音节）、拆分词元与多音字读音候选，填词前建议先校验拍数。",
        "ja": "Utatan の日/中/英形態素エンジンでモーラ/音節数、トークン分割、読み候補を正確に算出します。作詞前の拍数検証に推奨されます。",
        "en": "Calculate exact mora/syllable counts, tokenization, and reading candidates using Utatan's JP/ZH/EN morphological engine before filling lyrics.",
    },
    "ai_tools.spec.fill_slot_lyrics.title": {
        "zh": "单槽位填词对齐",
        "ja": "単一スロット歌詞整列",
        "en": "Fill Slot Lyrics",
    },
    "ai_tools.spec.fill_slot_lyrics.description": {
        "zh": "向单个乐句槽位填入歌词（支持 reading_overrides 多音字覆写与 slur_spans 延音连线），自动对齐音符并返回填充/溢出/空余校验报告。",
        "ja": "単一フレーズスロットに歌詞を入力（reading_overrides と slur_spans 対応）し、ノートへ自動整列して割当/溢れ/空きレポートを返します。",
        "en": "Fill lyrics into a single phrase slot (supporting reading_overrides and slur_spans), align notes automatically, and return assignment/overflow/unfilled reports.",
    },
    "ai_tools.spec.batch_fill_lyrics.title": {
        "zh": "批量整首填词对齐",
        "ja": "一括歌詞入力・整列",
        "en": "Batch Fill Lyrics",
    },
    "ai_tools.spec.batch_fill_lyrics.description": {
        "zh": "按多槽映射或整首多行文本批量填词并执行全轨对齐，返回每个槽位的溢出与空余汇总。",
        "ja": "複数スロットのマッピングまたは複数行テキストで一括作詞しトラック全体を整列、各スロットの溢れ・空き集計を返します。",
        "en": "Batch-fill lyrics across multiple slots or from multi-line full lyrics and align the whole track, returning per-slot overflow and unfilled summaries.",
    },
    "ai_tools.spec.manage_notepad.title": {
        "zh": "管理工程歌词本",
        "ja": "プロジェクト歌詞メモ帳管理",
        "en": "Manage Lyric Notepad",
    },
    "ai_tools.spec.manage_notepad.description": {
        "zh": "读写工程内置歌词本页面（list/read/add/rename/update/delete），用于草拟和保存歌词备忘。",
        "ja": "プロジェクト内蔵の歌詞メモページ（list/read/add/rename/update/delete）を読み書きします。",
        "en": "Read or edit built-in project lyric notepad pages (list/read/add/rename/update/delete) for drafting and storing lyric notes.",
    },
    "ai_tools.spec.inspect_expression_curves.title": {
        "zh": "检查调音与表现力曲线",
        "ja": "調声・表現カーブを確認",
        "en": "Inspect Expression Curves",
    },
    "ai_tools.spec.inspect_expression_curves.description": {
        "zh": "读取指定区间内的 PCHIP 音高锚点、13 通道表现力曲线摘要、音色融合说话人、音素时值覆写与 AI 重抽选区。",
        "ja": "指定区間内の PCHIP ピッチアンカー、13 チャンネル表現カーブ要約、音色モーフィング先話者、音素タイミング上書き、AI リテイク区間を読み取ります。",
        "en": "Inspect PCHIP pitch anchors, 13-channel expression curve summaries, morph target speaker, phoneme timing overrides, and AI retake regions in a range.",
    },
    "ai_tools.spec.predict_ai_baseline_curves.title": {
        "zh": "预测 AI 基线表现力曲线",
        "ja": "AI ベースライン表現カーブを予測",
        "en": "Predict AI Baseline Curves",
    },
    "ai_tools.spec.predict_ai_baseline_curves.description": {
        "zh": "调用 DiffSinger 或内置 VOICEVOX 引擎预测当前旋律的 AI 基线音高与方差曲线摘要（不触发声码器音频合成）。",
        "ja": "DiffSinger または内蔵 VOICEVOX エンジンで現在メロディの AI ベースラインピッチ・バリアンスカーブを予測します（ボコーダ音声合成は行いません）。",
        "en": "Predict AI baseline pitch and variance curve summaries via DiffSinger or built-in VOICEVOX without running vocoder audio synthesis.",
    },
    "ai_tools.spec.set_pitch_control_points.title": {
        "zh": "编辑 PCHIP 音高锚点",
        "ja": "PCHIP ピッチアンカーを編集",
        "en": "Set PCHIP Pitch Control Points",
    },
    "ai_tools.spec.set_pitch_control_points.description": {
        "zh": '设置音高模式（offset/absolute），并增删改或按区间替换丝滑 PCHIP 音高控制锚点。upsert_points 每项为 {"tick": 整数, "value": 数值, "interp": "pchip"}（亦兼容 [tick, value] 简写）。',
        "ja": 'ピッチモード（offset/absolute）を設定し、滑らかな PCHIP ピッチアンカーを追加・更新・削除・区間置換します。upsert_points の各要素は {"tick": 整数, "value": 数値, "interp": "pchip"}（[tick, value] 略記にも対応）。',
        "en": 'Set pitch mode (offset/absolute) and upsert, delete, or range-replace smooth PCHIP pitch anchors. Each upsert_points item uses {"tick": int, "value": number, "interp": "pchip"} (shorthand [tick, value] also accepted).',
    },
    "ai_tools.spec.apply_vocal_gesture.title": {
        "zh": "施加声乐技法宏",
        "ja": "ボーカル技法マクロを適用",
        "en": "Apply Vocal Gesture Macro",
    },
    "ai_tools.spec.apply_vocal_gesture.description": {
        "zh": "对目标音符施加确定性声乐技法宏：scoop(入音滑音)、fall(尾音下坠/上挑)、portamento(音间弯音)、vibrato_ramp(长音渐强颤音)、breathy_release(气声收尾)、tension_push(副歌张力推进)、falsetto_flip(假音气声翻转)、sob_break(哭腔哽咽断奏)、growl_accent(嘶哑爆发重音)、straight_contrast(克制直音反差)、phrase_arch(乐句拱形动态)。",
        "ja": "対象ノートに決定論的ボーカル技法マクロを適用します：scoop、fall、portamento、vibrato_ramp、breathy_release、tension_push、falsetto_flip、sob_break、growl_accent、straight_contrast、phrase_arch。",
        "en": "Apply deterministic vocal technique macros to target notes: scoop, fall, portamento, vibrato_ramp, breathy_release, tension_push, falsetto_flip, sob_break, growl_accent, straight_contrast, or phrase_arch.",
    },
    "ai_tools.spec.edit_expression_curve.title": {
        "zh": "编辑 13 通道表现力曲线",
        "ja": "13 チャンネル表現カーブを編集",
        "en": "Edit 13-Channel Expression Curves",
    },
    "ai_tools.spec.edit_expression_curve.description": {
        "zh": "对 13 条表现力曲线通道（pitch_dev/pitch_abs/vibrato_depth/vibrato_rate/expr/dynamics/tension/breathiness/voicing/gender/velocity/growl/timbre_morph）执行 draw/smooth/erase，或设置音色融合目标说话人。",
        "ja": "13 表現カーブチャンネル（pitch_dev/pitch_abs/vibrato_depth/vibrato_rate/expr/dynamics/tension/breathiness/voicing/gender/velocity/growl/timbre_morph）に draw/smooth/erase を実行、または音色モーフィング先話者を設定します。",
        "en": "Draw, smooth, or erase any of the 13 expression curve channels (pitch_dev/pitch_abs/vibrato_depth/vibrato_rate/expr/dynamics/tension/breathiness/voicing/gender/velocity/growl/timbre_morph), or set the timbre morph target speaker.",
    },
    "ai_tools.spec.set_phoneme_timing.title": {
        "zh": "微调音素咬字时值",
        "ja": "音素タイミングを微調整",
        "en": "Set Phoneme Timing",
    },
    "ai_tools.spec.set_phoneme_timing.description": {
        "zh": "批量设置或移除音符级辅音伸缩（consonant_scale 0.3..2.5）与元音偏移（vowel_offset_ms -120..120）。",
        "ja": "ノート単位の子音伸縮（consonant_scale 0.3..2.5）と母音オフセット（vowel_offset_ms -120..120）を一括設定または解除します。",
        "en": "Batch set or remove per-note consonant scaling (consonant_scale 0.3..2.5) and vowel offset (vowel_offset_ms -120..120).",
    },
    "ai_tools.spec.run_ai_retake.title": {
        "zh": "执行区域 AI 重抽",
        "ja": "区間 AI リテイクを実行",
        "en": "Run Regional AI Retake",
    },
    "ai_tools.spec.run_ai_retake.description": {
        "zh": "对指定 tick 区间调用 DiffSinger 区域 AI 重抽（pitch/variance/both + seed），并写入音轨 retake_regions。",
        "ja": "指定 tick 区間で DiffSinger の区間 AI リテイク（pitch/variance/both + seed）を実行し、トラックの retake_regions に記録します。",
        "en": "Run DiffSinger regional AI retake (pitch/variance/both + seed) on a tick range and record it in track retake_regions.",
    },
    "ai_tools.spec.control_transport.title": {
        "zh": "走带与试听控制",
        "ja": "トランスポート・試聴制御",
        "en": "Control Transport & Audition",
    },
    "ai_tools.spec.control_transport.description": {
        "zh": "控制主工作台播放/暂停、区间试听 play_range、循环开关、播放范围、节拍器与伴奏混音偏移。",
        "ja": "メインワークベンチの再生/一時停止、区間試聴 play_range、ループ、再生範囲、メトロノーム、伴奏オフセットを制御します。",
        "en": "Control main workbench play/pause, play_range audition, loop toggle, play range, metronome, and backing track mix/offset.",
    },
    "ai_tools.spec.control_view.title": {
        "zh": "工作台视图协同",
        "ja": "ワークベンチビュー連携",
        "en": "Control Workbench View",
    },
    "ai_tools.spec.control_view.description": {
        "zh": "控制主工作台聚焦滚动到指定区间并高亮（focus_range）、切换面板显隐（toggle_panels）或切换活动曲线通道（set_curve_lanes）。",
        "ja": "メインワークベンチの指定区間フォーカス＆ハイライト（focus_range）、パネル表示切替（toggle_panels）、アクティブカーブチャンネル切替（set_curve_lanes）を制御します。",
        "en": "Focus and highlight a tick range (focus_range), toggle panels (toggle_panels), or switch active expression curve lanes (set_curve_lanes) in the main workbench.",
    },
    "ai_tools.spec.list_available_voicebanks.title": {
        "zh": "查询可用声库与算力",
        "ja": "利用可能音源と演算環境を確認",
        "en": "List Available Voicebanks",
    },
    "ai_tools.spec.list_available_voicebanks.description": {
        "zh": "查询内置 VOICEVOX 歌姬列表、已安装的 DiffSinger 声库及其多音色说话人列表、声码器就绪状态以及 GPU/CPU 算力配置。",
        "ja": "内蔵 VOICEVOX 歌手一覧、インストール済み DiffSinger 音源と話者一覧、ボコーダ状態、GPU/CPU 演算設定を取得します。",
        "en": "Query built-in VOICEVOX singers, installed DiffSinger voicebanks and speakers, vocoder readiness, and GPU/CPU compute config.",
    },
    "ai_tools.spec.export_lyrics_clipboard.title": {
        "zh": "生成引擎剪贴板歌词",
        "ja": "エンジン用クリップボード歌詞を生成",
        "en": "Export Clipboard Lyrics",
    },
    "ai_tools.spec.export_lyrics_clipboard.description": {
        "zh": "按指定虚拟歌手引擎格式生成可一键粘贴的歌词文本。",
        "ja": "指定された仮想歌手エンジン形式でそのまま貼り付け可能な歌詞テキストを生成します。",
        "en": "Generate ready-to-paste lyric text formatted for the specified virtual singer engine.",
    },
    "ai_tools.spec.request_user_save.title": {
        "zh": "发起用户保存确认",
        "ja": "ユーザー保存確認を要求",
        "en": "Request User Save Confirmation",
    },
    "ai_tools.spec.request_user_save.description": {
        "zh": "安全提示用户在主工作台手动保存或导出工程（严禁静默写盘，仅弹出确认提示条）。",
        "ja": "メインワークベンチでユーザーに手動保存または書き出しを促します（無断ディスク書込厳禁、確認バーのみ表示）。",
        "en": "Safely prompt the user to manually save or export the project in the main workbench (never writes silently to disk).",
    },
    "ai_tools.spec.begin_named_step.title": {
        "zh": "开启命名操作步骤",
        "ja": "名前付き操作ステップを開始",
        "en": "Begin Named Step",
    },
    "ai_tools.spec.begin_named_step.description": {
        "zh": "显式划分一个带清晰标题的新操作阶段，将之前的修改封装为独立可撤回步骤卡片。",
        "ja": "明確なタイトルを持つ新しい操作段階を区切り、直前までの変更を独立して取り消し可能なステップカードにまとめます。",
        "en": "Start a new clearly titled operation stage, committing prior edits into an independent revertible step card.",
    },
    "ai_tools.spec.list_ai_transactions.title": {
        "zh": "查询 AI 操作历史",
        "ja": "AI 操作履歴を取得",
        "en": "List AI Transactions",
    },
    "ai_tools.spec.list_ai_transactions.description": {
        "zh": "列出本次工程的 AI 事务步骤列表（含编号、标题、影响音轨与区间、是否已撤回）。",
        "ja": "現在のプロジェクトの AI トランザクション履歴（ID・タイトル・対象トラック/区間・取り消し状態）を一覧取得します。",
        "en": "List AI transaction steps for the current project (ID, title, affected tracks/range, and reverted state).",
    },
    "ai_tools.spec.revert_ai_transaction.title": {
        "zh": "撤回或恢复 AI 事务",
        "ja": "AI 操作を取り消し/復元",
        "en": "Revert or Redo AI Transaction",
    },
    "ai_tools.spec.revert_ai_transaction.description": {
        "zh": "按 tx_id 撤回指定 AI 事务（支持 checkpoint 检查点回滚或 single 正交独立撤销），或设置 redo=true 恢复已撤回事务。",
        "ja": "tx_id を指定して AI トランザクションを取り消します（checkpoint ロールバックまたは single 単独取消に対応）。redo=true で復元できます。",
        "en": "Revert an AI transaction by tx_id (supporting checkpoint rollback or single orthogonal revert), or set redo=true to restore a reverted transaction.",
    },
}
