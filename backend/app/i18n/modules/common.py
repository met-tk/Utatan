"""Common backend i18n messages covering auth, security, preferences, notepad, and shared routes."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    # Auth & request security middleware (main.py)
    "common.auth.forbidden_origin": {
        "zh": "禁止来自未受信任源的请求",
        "ja": "信頼されていないオリジンからのリクエストは拒否されました",
        "en": "Forbidden origin",
    },
    "common.auth.cross_site_blocked": {
        "zh": "已拦截跨站请求",
        "ja": "クロスサイトリクエストがブロックされました",
        "en": "Cross-site request blocked",
    },
    "common.auth.invalid_mcp_token": {
        "zh": "缺少或无效的 MCP 访问令牌",
        "ja": "MCP ベアラートークンが不足しているか無効です",
        "en": "Missing or invalid MCP bearer token",
    },
    "common.auth.invalid_session_token": {
        "zh": "缺少或无效的会话令牌",
        "ja": "セッショントークンが不足しているか無効です",
        "en": "Missing or invalid session token",
    },
    # Security guardrails (core/security.py)
    "common.security.empty_path": {
        "zh": "路径不能为空",
        "ja": "パスが空です",
        "en": "Path cannot be empty",
    },
    "common.security.invalid_nul_in_path": {
        "zh": "路径包含非法的空字符",
        "ja": "パスに無効な NUL 文字が含まれています",
        "en": "Invalid NUL byte in path",
    },
    "common.security.network_device_path_forbidden": {
        "zh": "不允许访问网络路径（UNC）或设备路径",
        "ja": "ネットワーク（UNC）パスおよびデバイスパスは許可されていません",
        "en": "Network/UNC and device paths are not permitted",
    },
    "common.security.symlink_forbidden": {
        "zh": "不允许使用符号链接或重解析点",
        "ja": "シンボリックリンクおよびリパースポイントは許可されていません",
        "en": "Symbolic links and reparse points are not permitted",
    },
    "common.security.voicebank_not_dir": {
        "zh": "声库路径不是有效目录",
        "ja": "音源パスが有効なディレクトリではありません",
        "en": "Voicebank path is not a directory",
    },
    "common.security.voicebank_not_accessible": {
        "zh": "无法访问该声库目录",
        "ja": "音源ディレクトリにアクセスできません",
        "en": "Voicebank path is not accessible",
    },
    "common.security.voicebank_dir_unauthorized": {
        "zh": "该声库目录未通过用户文件对话框授权",
        "ja": "音源ディレクトリがユーザーダイアログで承認されていません",
        "en": "Voicebank directory is not authorized by user dialog",
    },
    "common.security.voicebank_dir_not_found": {
        "zh": "未找到指定的声库目录",
        "ja": "指定された音源ディレクトリが見つかりません",
        "en": "Voicebank directory not found",
    },
    "common.security.diffsinger_archive_ext": {
        "zh": "DiffSinger 声库压缩包必须为 .zip 或 .oudep 文件",
        "ja": "DiffSinger 音源アーカイブは .zip または .oudep ファイルである必要があります",
        "en": "DiffSinger archive must be a .zip or .oudep file",
    },
    "common.security.diffsinger_archive_not_found": {
        "zh": "未找到 DiffSinger 声库压缩包文件",
        "ja": "DiffSinger 音源アーカイブファイルが見つかりません",
        "en": "DiffSinger archive file not found",
    },
    "common.security.diffsinger_archive_not_accessible": {
        "zh": "无法访问该 DiffSinger 声库压缩包",
        "ja": "DiffSinger 音源アーカイブファイルにアクセスできません",
        "en": "DiffSinger archive file is not accessible",
    },
    "common.security.diffsinger_archive_not_file": {
        "zh": "DiffSinger 声库压缩包路径不是常规文件",
        "ja": "DiffSinger 音源アーカイブのパスが通常ファイルではありません",
        "en": "DiffSinger archive path is not a regular file",
    },
    "common.security.diffsinger_import_not_found": {
        "zh": "未找到 DiffSinger 导入路径",
        "ja": "DiffSinger インポートパスが見つかりません",
        "en": "DiffSinger import path not found",
    },
    "common.security.diffsinger_import_not_accessible": {
        "zh": "无法访问该 DiffSinger 导入路径",
        "ja": "DiffSinger インポートパスにアクセスできません",
        "en": "DiffSinger import path is not accessible",
    },
    "common.security.diffsinger_import_type": {
        "zh": "DiffSinger 导入路径必须是目录或 .zip/.oudep 压缩包",
        "ja": "DiffSinger インポートパスはディレクトリまたは .zip/.oudep アーカイブである必要があります",
        "en": "DiffSinger import path must be a directory or a .zip/.oudep archive",
    },
    "common.security.diffsinger_import_unauthorized": {
        "zh": "该 DiffSinger 导入路径未通过用户文件对话框授权",
        "ja": "DiffSinger インポートパスがユーザーダイアログで承認されていません",
        "en": "DiffSinger import path is not authorized by user dialog",
    },
    "common.security.diffsinger_import_mismatch": {
        "zh": "已授权的 DiffSinger 导入路径类型不匹配",
        "ja": "承認済み DiffSinger インポートパスの種別が一致しません",
        "en": "Authorized DiffSinger import path type mismatch",
    },
    "common.security.loopback_scheme_only": {
        "zh": "仅允许使用本地 http:// 回环地址",
        "ja": "ローカルの http:// ループバック URL のみ許可されています",
        "en": "Only local http:// loopback URLs are permitted",
    },
    "common.security.loopback_host_only": {
        "zh": "引擎地址必须指向 localhost 或 127.0.0.1",
        "ja": "エンジン URL は localhost または 127.0.0.1 を指定する必要があります",
        "en": "Engine URL must point to localhost or 127.0.0.1",
    },
    "common.security.invalid_port": {
        "zh": "端口号无效",
        "ja": "ポート番号が無効です",
        "en": "Invalid port",
    },
    "common.security.llm_url_must_be_str": {
        "zh": "LLM Base URL 必须是字符串",
        "ja": "LLM Base URL は文字列である必要があります",
        "en": "LLM Base URL must be a string",
    },
    "common.security.llm_url_empty": {
        "zh": "LLM Base URL 不能为空",
        "ja": "LLM Base URL を空にすることはできません",
        "en": "LLM Base URL cannot be empty",
    },
    "common.security.llm_url_too_long": {
        "zh": "LLM Base URL 长度超出限制",
        "ja": "LLM Base URL の長さが上限を超えています",
        "en": "LLM Base URL exceeds length limit",
    },
    "common.security.llm_url_invalid_chars": {
        "zh": "LLM Base URL 包含非法空白或控制字符",
        "ja": "LLM Base URL に不正な空白または制御文字が含まれています",
        "en": "LLM Base URL contains invalid whitespace or control characters",
    },
    "common.security.llm_url_invalid_scheme": {
        "zh": "LLM Base URL 仅允许 https:// 协议，或本地回环 http://127.0.0.1 / http://localhost",
        "ja": "LLM Base URL は https:// またはローカルループバック http://127.0.0.1 / http://localhost のみ許可されています",
        "en": "LLM Base URL only allows https:// or local loopback http://127.0.0.1 / http://localhost",
    },
    "common.security.llm_url_userinfo_forbidden": {
        "zh": "LLM Base URL 不允许内嵌认证信息",
        "ja": "LLM Base URL に認証情報を埋め込むことはできません",
        "en": "LLM Base URL must not contain embedded credentials",
    },
    "common.security.llm_url_query_fragment_forbidden": {
        "zh": "LLM Base URL 不应包含查询参数或片段标识",
        "ja": "LLM Base URL にクエリパラメータやフラグメントを含めることはできません",
        "en": "LLM Base URL must not contain query parameters or fragments",
    },
    "common.security.llm_url_missing_host": {
        "zh": "LLM Base URL 缺少有效主机名",
        "ja": "LLM Base URL に有効なホスト名がありません",
        "en": "LLM Base URL is missing a valid hostname",
    },
    "common.security.llm_url_invalid_port": {
        "zh": "LLM Base URL 端口无效",
        "ja": "LLM Base URL のポートが無効です",
        "en": "Invalid port in LLM Base URL",
    },
    "common.security.llm_url_port_out_of_range": {
        "zh": "LLM Base URL 端口超出合法范围",
        "ja": "LLM Base URL のポート番号が有効範囲外です",
        "en": "LLM Base URL port is out of valid range",
    },
    "common.security.llm_url_forbidden_host": {
        "zh": "禁止访问云元数据、内网保留或回环映射域名",
        "ja": "クラウドメタデータ、内部予約ドメイン、またはループバックマッピングドメインへのアクセスは禁止されています",
        "en": "Access to cloud metadata, reserved internal, or loopback-mapped domains is forbidden",
    },
    "common.security.llm_url_https_required": {
        "zh": "非加密 http:// 仅允许访问本地回环地址（127.0.0.1 / localhost），远程地址请使用 https://",
        "ja": "暗号化されていない http:// はローカルループバック（127.0.0.1 / localhost）のみ許可されています。リモートアドレスには https:// を使用してください",
        "en": "Unencrypted http:// is only allowed for local loopback (127.0.0.1 / localhost); use https:// for remote hosts",
    },
    "common.security.llm_url_forbidden_ip": {
        "zh": "禁止访问私网、链路本地或元数据 IP 地址",
        "ja": "プライベート、リンクローカル、またはメタデータ IP アドレスへのアクセスは禁止されています",
        "en": "Access to private, link-local, or metadata IP addresses is forbidden",
    },
    "common.security.llm_url_obfuscated_ip": {
        "zh": "禁止使用非标准数字或进制混淆 IP 地址",
        "ja": "非標準の数値形式や基数難読化 IP アドレスの使用は禁止されています",
        "en": "Non-standard numeric or obfuscated IP addresses are forbidden",
    },
    "common.security.llm_url_dns_failed": {
        "zh": "无法安全解析目标主机 DNS：{host}",
        "ja": "対象ホストの DNS を安全に解決できません：{host}",
        "en": "Failed to safely resolve target host DNS: {host}",
    },
    "common.security.llm_url_dns_empty": {
        "zh": "目标主机未返回有效 DNS 地址：{host}",
        "ja": "対象ホストから有効な DNS アドレスが返されませんでした：{host}",
        "en": "Target host returned no valid DNS addresses: {host}",
    },
    "common.security.llm_url_dns_forbidden_ip": {
        "zh": "禁止访问解析至内网、回环或元数据 IP 的远程主机",
        "ja": "内部ネットワーク、ループバック、またはメタデータ IP に解決されるリモートホストへのアクセスは禁止されています",
        "en": "Access to remote hosts resolving to private, loopback, or metadata IPs is forbidden",
    },
    "common.security.path_unauthorized": {
        "zh": "该文件路径未通过用户文件对话框授权",
        "ja": "このファイルパスはユーザーファイルダイアログで承認されていません",
        "en": "Path is not authorized by user file dialog",
    },
    "common.security.xml_too_large": {
        "zh": "XML 文件体积超出安全上限",
        "ja": "XML データが許容サイズの上限を超えています",
        "en": "XML payload exceeds maximum allowed size",
    },
    "common.security.xml_entity_forbidden": {
        "zh": "禁止包含 XML 实体（ENTITY）或内联 DTD 声明",
        "ja": "XML エンティティ（ENTITY）およびインライン DTD サブセット宣言は禁止されています",
        "en": "XML ENTITY and inline DTD subset declarations are forbidden",
    },
    "common.security.zip_invalid_entry": {
        "zh": "ZIP 压缩包包含无效文件名",
        "ja": "ZIP アーカイブに無効なエントリ名が含まれています",
        "en": "Invalid ZIP entry filename",
    },
    "common.security.zip_absolute_path": {
        "zh": "ZIP 条目禁止包含绝对路径：{filename}",
        "ja": "ZIP エントリに絶対パスは使用できません：{filename}",
        "en": "Absolute path forbidden in ZIP entry: {filename}",
    },
    "common.security.zip_path_traversal": {
        "zh": "ZIP 条目禁止包含路径穿越：{filename}",
        "ja": "ZIP エントリにパストラバーサルは使用できません：{filename}",
        "en": "Path traversal forbidden in ZIP entry: {filename}",
    },
    "common.security.zip_entry_too_large": {
        "zh": "ZIP 条目解压体积超出安全上限：{filename}",
        "ja": "ZIP エントリの展開後サイズが上限を超えています：{filename}",
        "en": "ZIP entry exceeds uncompressed size limit: {filename}",
    },
    "common.security.zip_too_large": {
        "zh": "ZIP 压缩包超过最大允许体积",
        "ja": "ZIP アーカイブが最大許容サイズを超えています",
        "en": "ZIP archive exceeds maximum allowed size",
    },
    "common.security.zip_corrupted": {
        "zh": "ZIP 工程容器已损坏或格式无效",
        "ja": "ZIP プロジェクトコンテナが破損しているか無効な形式です",
        "en": "ZIP project container is corrupted or invalid",
    },
    "common.security.zip_too_many_entries": {
        "zh": "ZIP 压缩包条目数量超出安全上限",
        "ja": "ZIP アーカイブのエントリ数が上限を超えています",
        "en": "ZIP archive contains too many entries",
    },
    "common.security.zip_total_too_large": {
        "zh": "ZIP 压缩包解压总大小超出安全上限",
        "ja": "ZIP アーカイブの展開後合計サイズが上限を超えています",
        "en": "ZIP archive exceeds total uncompressed size limit",
    },
    # API route validation, uploads, autosave, preferences, notepad, voicebanks & audio endpoints (api/routes.py)
    "common.upload.exceeds_limit": {
        "zh": "上传的文件超过大小上限",
        "ja": "アップロードされたファイルがサイズ上限を超えています",
        "en": "Uploaded file exceeds size limit",
    },
    "common.lyrics.slot_too_long": {
        "zh": "单乐句槽歌词长度不能超过 {limit} 字符",
        "ja": "1 フレーズスロットの歌詞は {limit} 文字以内にしてください",
        "en": "Single phrase slot lyric length cannot exceed {limit} characters",
    },
    "common.lyrics.slots_total_too_long": {
        "zh": "所有乐句槽累计歌词长度不能超过 {limit} 字符",
        "ja": "すべてのフレーズスロットの合計歌詞長は {limit} 文字以内にしてください",
        "en": "Total lyric length across all phrase slots cannot exceed {limit} characters",
    },
    "common.autosave.too_large": {
        "zh": "会话快照体积超出上限",
        "ja": "セッションスナップショットのサイズが上限を超えています",
        "en": "Session autosave snapshot exceeds size limit",
    },
    "common.prefs.too_large": {
        "zh": "偏好设置体积超过 256 KiB 上限",
        "ja": "環境設定データが 256 KiB の上限を超えています",
        "en": "Preferences payload exceeds 256 KiB limit",
    },
    "common.prefs.invalid_encoding": {
        "zh": "偏好设置请求编码无效",
        "ja": "環境設定リクエストの文字エンコーディングが無効です",
        "en": "Invalid encoding in preferences request",
    },
    "common.prefs.unsupported_constant": {
        "zh": "偏好设置包含不支持的数值常量",
        "ja": "環境設定に未対応の数値定数が含まれています",
        "en": "Preferences contain unsupported numeric constants",
    },
    "common.prefs.invalid_json": {
        "zh": "偏好设置请求 JSON 格式无效",
        "ja": "環境設定リクエストの JSON 形式が無効です",
        "en": "Invalid JSON format in preferences request",
    },
    "common.prefs.invalid_schema": {
        "zh": "偏好设置数据结构无效",
        "ja": "環境設定のデータ構造が無効です",
        "en": "Invalid preferences data structure",
    },
    "common.prefs.unsupported_format": {
        "zh": "偏好设置包含不支持的数据格式",
        "ja": "環境設定に未対応のデータ形式が含まれています",
        "en": "Preferences contain unsupported data format",
    },
    "common.prefs.path_unavailable": {
        "zh": "偏好设置存储路径不可用或不安全",
        "ja": "環境設定の保存先パスが利用できないか安全ではありません",
        "en": "Preferences storage path is unavailable or unsafe",
    },
    "common.prefs.save_failed": {
        "zh": "保存偏好设置失败",
        "ja": "環境設定の保存に失敗しました",
        "en": "Failed to save preferences",
    },
    "common.notepad.project_too_large": {
        "zh": "工程歌词本数据超过 512 KiB 上限",
        "ja": "プロジェクト歌詞ノートデータが 512 KiB の上限を超えています",
        "en": "Project notepad data exceeds 512 KiB limit",
    },
    "common.notepad.project_invalid_encoding": {
        "zh": "工程歌词本请求编码无效",
        "ja": "プロジェクト歌詞ノートリクエストの文字エンコーディングが無効です",
        "en": "Invalid encoding in project notepad request",
    },
    "common.notepad.project_unsupported_constant": {
        "zh": "工程歌词本数据包含不支持的数值常量",
        "ja": "プロジェクト歌詞ノートデータに未対応の数値定数が含まれています",
        "en": "Project notepad data contains unsupported numeric constants",
    },
    "common.notepad.project_invalid_json": {
        "zh": "工程歌词本请求 JSON 格式无效",
        "ja": "プロジェクト歌詞ノートリクエストの JSON 形式が無効です",
        "en": "Invalid JSON format in project notepad request",
    },
    "common.notepad.project_invalid_schema": {
        "zh": "工程歌词本数据结构无效",
        "ja": "プロジェクト歌詞ノートのデータ構造が無効です",
        "en": "Invalid project notepad data structure",
    },
    "common.notepad.project_unsupported_type": {
        "zh": "不支持关联保存该工程类型的歌词本",
        "ja": "このプロジェクト形式への歌詞ノート関連付け保存には対応していません",
        "en": "Companion notepad storage is not supported for this project type",
    },
    "common.notepad.project_save_failed": {
        "zh": "工程歌词本存储不可用或单工程体积超出上限",
        "ja": "プロジェクト歌詞ノートの保存先が利用できないか、単一プロジェクトの上限を超えています",
        "en": "Project notepad storage is unavailable or exceeds the per-project size limit",
    },
    "common.notepad.sync_too_large": {
        "zh": "歌词本同步数据超过 512 KiB 上限",
        "ja": "歌詞ノート同期データが 512 KiB の上限を超えています",
        "en": "Notepad sync data exceeds 512 KiB limit",
    },
    "common.notepad.sync_invalid_encoding": {
        "zh": "歌词本同步请求编码无效",
        "ja": "歌詞ノート同期リクエストの文字エンコーディングが無効です",
        "en": "Invalid encoding in notepad sync request",
    },
    "common.notepad.sync_unsupported_constant": {
        "zh": "歌词本同步数据包含不支持的数值常量",
        "ja": "歌詞ノート同期データに未対応の数値定数が含まれています",
        "en": "Notepad sync data contains unsupported numeric constants",
    },
    "common.notepad.sync_invalid_json": {
        "zh": "歌词本同步请求 JSON 格式无效",
        "ja": "歌詞ノート同期リクエストの JSON 形式が無効です",
        "en": "Invalid JSON format in notepad sync request",
    },
    "common.notepad.sync_invalid_schema": {
        "zh": "歌词本同步数据结构无效",
        "ja": "歌詞ノート同期データの構造が無効です",
        "en": "Invalid notepad sync data structure",
    },
    "common.notepad.sync_unsupported_format": {
        "zh": "歌词本同步数据包含不支持的格式",
        "ja": "歌詞ノート同期データに未対応の形式が含まれています",
        "en": "Notepad sync data contains unsupported format",
    },
    "common.voicebank.builtin_invalid_id": {
        "zh": "内置歌姬标识无效",
        "ja": "内蔵シンガー ID が無効です",
        "en": "Invalid built-in singer ID",
    },
    "common.voicebank.builtin_no_portrait": {
        "zh": "内置歌姬未配置自定义立绘",
        "ja": "内蔵シンガーにカスタム立ち絵が設定されていません",
        "en": "No custom portrait configured for built-in singer",
    },
    "common.voicebank.builtin_unavailable": {
        "zh": "内置 AI 歌声合成引擎暂不可用",
        "ja": "内蔵 AI 歌声合成エンジンが利用できません",
        "en": "Embedded AI singing synthesis unavailable",
    },
    "common.voicebank.builtin_engine_unavailable": {
        "zh": "内置 AI 歌声引擎暂不可用",
        "ja": "内蔵 AI 歌声エンジンが利用できません",
        "en": "Embedded AI singing engine unavailable",
    },
    "common.voicebank.diffsinger_import_failed": {
        "zh": "导入本地 DiffSinger 声库失败",
        "ja": "ローカル DiffSinger 音源のインポートに失敗しました",
        "en": "Failed to import local DiffSinger voicebank",
    },
    "common.voicebank.diffsinger_render_failed": {
        "zh": "DiffSinger 音频合成失败",
        "ja": "DiffSinger の音声合成に失敗しました",
        "en": "DiffSinger audio synthesis failed",
    },
    "common.audio.curves_missing_bank_id": {
        "zh": "DiffSinger 曲线预测需要指定有效的 bank_id",
        "ja": "DiffSinger のカーブ予測には有効な bank_id の指定が必要です",
        "en": "DiffSinger expression curve prediction requires a valid bank_id",
    },
    "common.audio.diffsinger_curves_failed": {
        "zh": "DiffSinger 表现力曲线预测失败",
        "ja": "DiffSinger の表現カーブ予測に失敗しました",
        "en": "DiffSinger expression curve prediction failed",
    },
    "common.audio.builtin_curves_failed": {
        "zh": "内置歌姬表现力曲线预测失败",
        "ja": "内蔵シンガーの表現カーブ予測に失敗しました",
        "en": "Built-in singer expression curve prediction failed",
    },
    "common.audio.retake_invalid_range": {
        "zh": "AI 重抽选区结束位置必须大于起始位置",
        "ja": "AI リテイク範囲の終了位置は開始位置より大きくする必要があります",
        "en": "AI retake region end tick must be greater than start tick",
    },
    "common.audio.retake_empty_notes": {
        "zh": "音符列表为空，无法执行 AI 重抽",
        "ja": "ノートが空のため AI リテイクを実行できません",
        "en": "Cannot run AI retake with an empty note list",
    },
    "common.audio.retake_failed": {
        "zh": "DiffSinger AI 重抽失败",
        "ja": "DiffSinger AI リテイクに失敗しました",
        "en": "DiffSinger AI retake failed",
    },
    "common.voicebank.no_portrait": {
        "zh": "该声库暂无可用立绘",
        "ja": "この音源には利用可能な立ち絵がありません",
        "en": "No portrait available for this voicebank",
    },
    "common.voicebank.uninstall_failed": {
        "zh": "卸载声库失败，请确认文件未被占用",
        "ja": "音源のアンインストールに失敗しました。ファイルが使用中でないか確認してください",
        "en": "Failed to uninstall voicebank; ensure files are not in use",
    },
    "common.voicebank.not_installed": {
        "zh": "声库未安装: {bank_id}",
        "ja": "音源がインストールされていません: {bank_id}",
        "en": "Voicebank is not installed: {bank_id}",
    },
    "common.voicebank.utau_scan_failed": {
        "zh": "扫描 UTAU 声库目录失败",
        "ja": "UTAU 音源ディレクトリのスキャンに失敗しました",
        "en": "Failed to scan UTAU voicebank directory",
    },
    "common.voicebank.utau_no_samples": {
        "zh": "目录中未找到有效的 oto.ini 或 WAV 采样文件",
        "ja": "ディレクトリ内に有効な oto.ini または WAV サンプルが見つかりません",
        "en": "No valid oto.ini or WAV samples found in directory",
    },
    "common.voicebank.utau_invalid_id": {
        "zh": "UTAU 声库标识格式无效",
        "ja": "UTAU 音源 ID の形式が無効です",
        "en": "Invalid UTAU voicebank ID format",
    },
    "common.voicebank.utau_no_portrait": {
        "zh": "该 UTAU 声库暂无可用立绘",
        "ja": "この UTAU 音源には利用可能な立ち絵がありません",
        "en": "No portrait available for this UTAU voicebank",
    },
    "common.voicebank.utau_portrait_invalid": {
        "zh": "UTAU 声库立绘文件不可用或校验未通过",
        "ja": "UTAU 音源の立ち絵ファイルが利用できないか検証に失敗しました",
        "en": "UTAU voicebank portrait file is unavailable or failed validation",
    },
    "common.voicebank.utau_not_loaded": {
        "zh": "UTAU 声库尚未加载",
        "ja": "UTAU 音源が読み込まれていません",
        "en": "Voicebank not loaded",
    },
    "common.voicebank.utau_render_failed": {
        "zh": "UTAU 试听音频渲染失败",
        "ja": "UTAU 試聴レンダリングに失敗しました",
        "en": "UTAU audition render failed",
    },
    "common.voicebank.voicevox_unreachable": {
        "zh": "无法连接到本地 VOICEVOX 引擎",
        "ja": "ローカルの VOICEVOX エンジンに接続できません",
        "en": "Local VOICEVOX engine is not reachable",
    },
    "common.voicebank.voicevox_render_failed": {
        "zh": "VOICEVOX 歌声合成失败",
        "ja": "VOICEVOX の歌声合成に失敗しました",
        "en": "VOICEVOX singing synthesis failed",
    },
}
