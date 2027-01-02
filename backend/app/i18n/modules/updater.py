"""Dual-channel GitHub Releases auto-updater i18n messages."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "updater.invalid_version_format": {
        "zh": "版本号格式无效",
        "ja": "バージョン番号の形式が無効です",
        "en": "Invalid version number format",
    },
    "updater.unsafe_symlink_or_reparse": {
        "zh": "更新目录包含符号链接或异常重解析点",
        "ja": "更新ディレクトリにシンボリックリンクまたは不正なリパースポイントが含まれています",
        "en": "Update directory contains a symbolic link or unsafe reparse point",
    },
    "updater.path_not_dir": {
        "zh": "更新路径不是有效目录",
        "ja": "更新パスが有効なディレクトリではありません",
        "en": "Update path is not a valid directory",
    },
    "updater.path_not_regular_file": {
        "zh": "更新文件不是受保护的常规文件",
        "ja": "更新ファイルが保護された通常ファイルではありません",
        "en": "Update file is not a protected regular file",
    },
    "updater.cannot_locate_appdata": {
        "zh": "无法定位系统本地应用目录",
        "ja": "システムのローカルアプリディレクトリを特定できません",
        "en": "Unable to locate the system local application directory",
    },
    "updater.wrong_install_dir": {
        "zh": "请从原安装目录启动，或重新运行安装程序修复 Utatan",
        "ja": "元のインストール先から起動するか、インストーラーを再実行して Utatan を修復してください",
        "en": "Please launch from the original install directory or re-run the installer to repair Utatan",
    },
    "updater.invalid_install_marker": {
        "zh": "安装标记异常",
        "ja": "インストールマーカーが無効です",
        "en": "Invalid installation marker",
    },
    "updater.install_marker_mismatch": {
        "zh": "安装标记不匹配",
        "ja": "インストールマーカーが一致しません",
        "en": "Installation marker mismatch",
    },
    "updater.install_marker_corrupted": {
        "zh": "安装标记异常，请使用安装包修复 Utatan",
        "ja": "インストールマーカーが破損しています。インストーラーで Utatan を修復してください",
        "en": "Installation marker is corrupted; please repair Utatan using the installer",
    },
    "updater.missing_verifiable_asset": {
        "zh": "发布页缺少可校验的更新文件 {name}",
        "ja": "リリースページに検証可能な更新ファイル {name} がありません",
        "en": "Release is missing verifiable update asset {name}",
    },
    "updater.untrusted_redirect": {
        "zh": "更新源重定向到未受信任地址",
        "ja": "更新ソースが信頼されていないアドレスへリダイレクトされました",
        "en": "Update source redirected to an untrusted address",
    },
    "updater.mirror_ip_not_allowed": {
        "zh": "镜像节点解析地址不受允许",
        "ja": "ミラーノードの解決先 IP アドレスが許可されていません",
        "en": "Mirror node resolved to a disallowed IP address",
    },
    "updater.mirror_connect_failed": {
        "zh": "无法连接到公网镜像节点",
        "ja": "公開ミラーノードに接続できません",
        "en": "Failed to connect to public mirror node",
    },
    "updater.incomplete_server_response": {
        "zh": "更新服务器未返回完整响应",
        "ja": "更新サーバーから完全な応答が返されませんでした",
        "en": "Update server did not return a complete response",
    },
    "updater.metadata_too_large": {
        "zh": "版本元数据超过安全体积上限",
        "ja": "バージョンメタデータが安全サイズ上限を超えています",
        "en": "Release metadata exceeds safety size limit",
    },
    "updater.checksum_fetch_failed": {
        "zh": "无法获取官方 SHA-256 校验清单，请稍后重试",
        "ja": "公式 SHA-256 チェックサム一覧を取得できません。しばらくしてから再試行してください",
        "en": "Failed to fetch official SHA-256 checksums; please try again later",
    },
    "updater.checksum_manifest_mismatch": {
        "zh": "校验清单与官方发布记录不符",
        "ja": "チェックサム一覧が公式リリース記録と一致しません",
        "en": "Checksum manifest does not match official release record",
    },
    "updater.checksum_entry_missing": {
        "zh": "校验清单缺少唯一的文件摘要记录",
        "ja": "チェックサム一覧に一意のファイルダイジェスト記録がありません",
        "en": "Checksum manifest is missing a unique file digest entry",
    },
    "updater.invalid_release_info": {
        "zh": "无法识别发布信息",
        "ja": "リリース情報を認識できません",
        "en": "Unrecognized release information",
    },
    "updater.invalid_release_tag": {
        "zh": "正式版本标记异常",
        "ja": "正式リリースのタグ形式が無効です",
        "en": "Invalid stable release tag",
    },
    "updater.unverified_release_source": {
        "zh": "无法确认正式版本来源",
        "ja": "正式リリースの配布元を確認できません",
        "en": "Unable to verify official release source",
    },
    "updater.missing_valid_sha256": {
        "zh": "更新包缺少有效的 SHA-256 校验值",
        "ja": "更新パッケージに有効な SHA-256 チェックサムがありません",
        "en": "Update package is missing a valid SHA-256 checksum",
    },
    "updater.mirror_invalid_manifest": {
        "zh": "镜像未返回有效版本清单",
        "ja": "ミラーから有効なバージョンマニフェストが返されませんでした",
        "en": "Mirror did not return a valid release manifest",
    },
    "updater.mirror_manifest_too_large": {
        "zh": "镜像清单过大",
        "ja": "ミラーのマニフェストが大きすぎます",
        "en": "Mirror manifest is too large",
    },
    "updater.mirror_missing_platform_release": {
        "zh": "镜像清单缺少当前平台有效版本",
        "ja": "ミラーのマニフェストに現在のプラットフォーム向け有効バージョンがありません",
        "en": "Mirror manifest lacks a valid release for this platform",
    },
    "updater.mirror_consensus_failed": {
        "zh": "镜像未能交叉确认版本，请检查网络后重试",
        "ja": "ミラー間でのバージョン照合に失敗しました。ネットワークを確認して再試行してください",
        "en": "Mirrors could not reach consensus on the release; check your network and retry",
    },
    "updater.official_missing_platform_release": {
        "zh": "官方更新清单缺少当前平台有效版本",
        "ja": "公式更新マニフェストに現在のプラットフォーム向け有効バージョンがありません",
        "en": "Official update manifest lacks a valid release for this platform",
    },
    "updater.github_http_error": {
        "zh": "无法连接 GitHub 发布页（HTTP {code}）",
        "ja": "GitHub リリースページに接続できません（HTTP {code}）",
        "en": "Unable to reach GitHub Releases (HTTP {code})",
    },
    "updater.github_unreachable": {
        "zh": "无法连接 GitHub，请检查网络或开启镜像交叉校验后重试",
        "ja": "GitHub に接続できません。ネットワークを確認するか、ミラー照合を有効にして再試行してください",
        "en": "Unable to connect to GitHub; check your network or enable mirror verification and retry",
    },
    "updater.pe_missing_version_info": {
        "zh": "安装包缺少有效的版本资源信息",
        "ja": "インストーラーに有効なバージョンリソース情報がありません",
        "en": "Installer is missing valid version resource information",
    },
    "updater.pe_read_failed": {
        "zh": "无法读取安装包版本资源",
        "ja": "インストーラーのバージョンリソースを読み取れません",
        "en": "Failed to read installer version resource",
    },
    "updater.pe_incomplete_identity": {
        "zh": "安装包身份字段不完整",
        "ja": "インストーラーの識別フィールドが不完全です",
        "en": "Installer identity metadata is incomplete",
    },
    "updater.pe_version_mismatch": {
        "zh": "安装包版本号与发布清单不匹配",
        "ja": "インストーラーのバージョン番号がリリースマニフェストと一致しません",
        "en": "Installer version does not match the release manifest",
    },
    "updater.pe_description_mismatch": {
        "zh": "安装包应用身份标识不匹配",
        "ja": "インストーラーのアプリケーション識別子が一致しません",
        "en": "Installer application identity description does not match",
    },
    "updater.zip_invalid_root": {
        "zh": "便携更新包根目录结构无效",
        "ja": "ポータブル更新パッケージのルート構造が無効です",
        "en": "Portable update archive has an invalid root structure",
    },
    "updater.zip_invalid_path": {
        "zh": "便携更新包包含非法路径",
        "ja": "ポータブル更新パッケージに不正なパスが含まれています",
        "en": "Portable update archive contains an invalid path",
    },
    "updater.zip_reserved_filename": {
        "zh": "便携更新包包含非法文件名或保留设备名",
        "ja": "ポータブル更新パッケージに不正なファイル名または予約デバイス名が含まれています",
        "en": "Portable update archive contains an invalid or reserved device filename",
    },
    "updater.zip_forbidden_protected_entry": {
        "zh": "便携更新包不得包含用户数据目录或安装标记",
        "ja": "ポータブル更新パッケージにユーザーデータディレクトリやインストールマーカーを含めることはできません",
        "en": "Portable update archive must not contain user data directories or install markers",
    },
    "updater.zip_symlink_or_encrypted": {
        "zh": "便携更新包包含符号链接或加密条目",
        "ja": "ポータブル更新パッケージにシンボリックリンクまたは暗号化エントリが含まれています",
        "en": "Portable update archive contains symbolic links or encrypted entries",
    },
    "updater.zip_duplicate_or_long_path": {
        "zh": "便携更新包包含重复或过长路径",
        "ja": "ポータブル更新パッケージに重複または長すぎるパスが含まれています",
        "en": "Portable update archive contains duplicate or overly long paths",
    },
    "updater.zip_unpacked_too_large": {
        "zh": "便携更新包解压大小超过安全上限",
        "ja": "ポータブル更新パッケージの展開サイズが安全上限を超えています",
        "en": "Portable update archive uncompressed size exceeds safety limit",
    },
    "updater.zip_missing_core_files": {
        "zh": "便携更新包缺少核心可执行文件或 VERSION",
        "ja": "ポータブル更新パッケージにコア実行ファイルまたは VERSION がありません",
        "en": "Portable update archive is missing the core executable or VERSION file",
    },
    "updater.zip_invalid_version_file": {
        "zh": "便携更新包 VERSION 文件异常",
        "ja": "ポータブル更新パッケージの VERSION ファイルが無効です",
        "en": "Portable update archive VERSION file is invalid",
    },
    "updater.zip_version_file_too_large": {
        "zh": "便携更新包 VERSION 文件实际体积超出上限",
        "ja": "ポータブル更新パッケージの VERSION ファイルサイズが上限を超えています",
        "en": "Portable update archive VERSION file exceeds maximum size",
    },
    "updater.zip_version_mismatch": {
        "zh": "便携更新包内部版本号与发布标签不一致",
        "ja": "ポータブル更新パッケージ内のバージョン番号がリリースタグと一致しません",
        "en": "Portable update archive version does not match the release tag",
    },
    "updater.prior_update_failed": {
        "zh": "上次自动更新未完成：{reason}",
        "ja": "前回の自動更新が完了しませんでした：{reason}",
        "en": "Previous auto-update did not complete: {reason}",
    },
    "updater.prior_portable_rollback": {
        "zh": "上次便携更新的备份尚未完全恢复，请保留 .updates 下的回滚目录并手动更新。",
        "ja": "前回のポータブル更新のバックアップが完全に復元されていません。.updates 内のロールバックディレクトリを保持し、手動で更新してください。",
        "en": "The backup from the previous portable update was not fully restored; keep the rollback directory under .updates and update manually.",
    },
    "updater.prior_update_interrupted": {
        "zh": "上次自动更新意外中断，请重试或从发布页手动安装（日志：{log_path}）。",
        "ja": "前回の自動更新が予期せず中断されました。再試行するか、リリースページから手動でインストールしてください（ログ：{log_path}）。",
        "en": "The previous auto-update was interrupted unexpectedly; please retry or install manually from Releases (log: {log_path}).",
    },
    "updater.check_failed": {
        "zh": "检查更新失败",
        "ja": "更新の確認に失敗しました",
        "en": "Failed to check for updates",
    },
    "updater.dev_mode_unsupported": {
        "zh": "当前开发运行模式不支持自动覆盖安装，请前往发布页下载",
        "ja": "開発実行モードでは自動上書きインストールに対応していません。リリースページからダウンロードしてください",
        "en": "Automatic update installation is not supported in development mode; please download from Releases",
    },
    "updater.already_in_progress": {
        "zh": "更新正在进行中，请等待 Utatan 重新打开。",
        "ja": "更新が進行中です。Utatan が再起動するまでお待ちください。",
        "en": "An update is already in progress; please wait for Utatan to relaunch.",
    },
    "updater.updates_dir_abnormal": {
        "zh": "更新目录状态异常，请检查 .updates 目录后手动更新。",
        "ja": "更新ディレクトリの状態が異常です。.updates ディレクトリを確認してから手動で更新してください。",
        "en": "Update directory state is abnormal; inspect .updates and update manually.",
    },
    "updater.unrecovered_rollback": {
        "zh": "上次更新的备份尚未恢复，请保留 .updates 下的回滚目录并手动更新。",
        "ja": "前回の更新バックアップがまだ復元されていません。.updates 内のロールバックディレクトリを保持し、手動で更新してください。",
        "en": "The backup from the previous update has not been recovered; keep the rollback directory under .updates and update manually.",
    },
    "updater.no_release_available": {
        "zh": "尚未检测到可安装的更新版本",
        "ja": "インストール可能な更新バージョンが検出されていません",
        "en": "No installable update release has been detected yet",
    },
    "updater.download_exceeded_manifest_size": {
        "zh": "下载体积超出官方清单声明",
        "ja": "ダウンロードサイズが公式マニフェストの宣言値を超えました",
        "en": "Downloaded size exceeded the official manifest declaration",
    },
    "updater.download_incomplete": {
        "zh": "下载文件不完整",
        "ja": "ダウンロードファイルが不完全です",
        "en": "Downloaded file is incomplete",
    },
    "updater.sha256_mismatch": {
        "zh": "SHA-256 校验失败，已拦截异常更新包",
        "ja": "SHA-256 検証に失敗したため、不正な更新パッケージをブロックしました",
        "en": "SHA-256 verification failed; blocked invalid update package",
    },
    "updater.download_failed": {
        "zh": "更新包下载失败",
        "ja": "更新パッケージのダウンロードに失敗しました",
        "en": "Failed to download update package",
    },
    "updater.zip_actual_unpacked_too_large": {
        "zh": "便携更新包实际解压体积超出安全上限",
        "ja": "ポータブル更新パッケージの実際の展開サイズが安全上限を超えています",
        "en": "Portable update archive actual extracted size exceeds safety limit",
    },
    "updater.apply_failed": {
        "zh": "应用更新失败",
        "ja": "更新の適用に失敗しました",
        "en": "Failed to apply update",
    },
    "updater.helper_script_invalid_path": {
        "zh": "更新辅助脚本路径包含非法字符",
        "ja": "更新補助スクリプトのパスに不正な文字が含まれています",
        "en": "Update helper script path contains invalid characters",
    },
    "updater.helper_start_failed": {
        "zh": "更新助手未能启动，Utatan 将保持打开。请重试或前往发布页手动下载安装。",
        "ja": "更新ヘルパーを起動できませんでした。Utatan は開いたままになります。再試行するか、リリースページから手動でダウンロードしてインストールしてください。",
        "en": "Update helper failed to start; Utatan will stay open. Please retry or download manually from Releases.",
    },
    "updater.helper_start_failed_with_code": {
        "zh": "更新助手未能启动，Utatan 将保持打开。请重试或前往发布页手动下载安装。（启动器状态码 {code}）",
        "ja": "更新ヘルパーを起動できませんでした。Utatan は開いたままになります。再試行するか、リリースページから手動でダウンロードしてインストールしてください。（ランチャー終了コード {code}）",
        "en": "Update helper failed to start; Utatan will stay open. Please retry or download manually from Releases. (launcher exit code {code})",
    },
    "updater.helper_start_timeout": {
        "zh": "等待更新助手启动超时，Utatan 将保持打开。请稍后重试。",
        "ja": "更新ヘルパーの起動待機がタイムアウトしました。Utatan は開いたままになります。しばらくしてから再試行してください。",
        "en": "Timed out waiting for the update helper to start; Utatan will stay open. Please try again later.",
    },
    "updater.helper_script_missing": {
        "zh": "缺少自动更新辅助脚本 apply-update.ps1",
        "ja": "自動更新補助スクリプト apply-update.ps1 が見つかりません",
        "en": "Auto-update helper script apply-update.ps1 is missing",
    },
    "updater.release_url_invalid": {
        "zh": "发布页链接校验失败",
        "ja": "リリースページ URL の検証に失敗しました",
        "en": "Release page URL validation failed",
    },
}
