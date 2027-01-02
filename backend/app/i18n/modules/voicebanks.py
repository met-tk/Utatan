"""DiffSinger voicebank catalog, vocoders, and download manager i18n messages (zh / ja / en)."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    # --- Vocoder catalog license summaries ---
    "vb.vocoder.license.pc_nsf_hifigan": {
        "zh": "MIT / OpenVPI 共享声码器",
        "ja": "MIT / OpenVPI 共有ボコーダー",
        "en": "MIT / OpenVPI shared vocoder",
    },
    "vb.vocoder.license.chiaki_vocoder": {
        "zh": "Apache-2.0 备选声码器",
        "ja": "Apache-2.0 代替ボコーダー",
        "en": "Apache-2.0 alternative vocoder",
    },
    # --- Singer catalog license summaries (shared & per-bank) ---
    "vb.license.qixuan": {
        "zh": "开源声库，使用请署名作者并遵循发布页条款",
        "ja": "オープンソースボイスバンク。使用時は作者を明記し、配布ページの利用規約に従ってください",
        "en": "Open-source voicebank; credit the author and follow the release page terms",
    },
    "vb.license.alemon": {
        "zh": "开源声库，请遵循发布页署名与非商用说明",
        "ja": "オープンソースボイスバンク。配布ページのクレジット表記および非商用利用規約に従ってください",
        "en": "Open-source voicebank; follow release page attribution and non-commercial terms",
    },
    "vb.license.chiaki": {
        "zh": "开源声库，请遵循 HuggingFace 仓库署名与使用协议",
        "ja": "オープンソースボイスバンク。HuggingFace リポジトリのクレジット表記と利用規約に従ってください",
        "en": "Open-source voicebank; follow the HuggingFace repository attribution and license terms",
    },
    "vb.license.yining": {
        "zh": "社区镜像分发，请遵循原作者署名与许可条款",
        "ja": "コミュニティミラー配布。原作者のクレジット表記およびライセンス規約に従ってください",
        "en": "Community mirror distribution; credit the original author and follow the license terms",
    },
    "vb.license.open_release_terms": {
        "zh": "开源声库，请遵循发布页署名与使用协议",
        "ja": "オープンソースボイスバンク。配布ページのクレジット表記と利用規約に従ってください",
        "en": "Open-source voicebank; follow the release page attribution and license agreement",
    },
    "vb.license.nishiren": {
        "zh": "开源声库，请遵循作者仓库署名与条款",
        "ja": "オープンソースボイスバンク。作者リポジトリのクレジット表記と利用規約に従ってください",
        "en": "Open-source voicebank; follow the author repository attribution and terms",
    },
    "vb.license.spicytigermeat": {
        "zh": "开源声库，请遵循 spicytigermeat 发布条款",
        "ja": "オープンソースボイスバンク。spicytigermeat の配布規約に従ってください",
        "en": "Open-source voicebank; follow spicytigermeat release terms",
    },
    "vb.license.team_brapa_credit": {
        "zh": "Team BRAPA 开源声库，使用请署名",
        "ja": "Team BRAPA オープンソースボイスバンク（使用時はクレジット表記必須）",
        "en": "Team BRAPA open-source voicebank; credit required",
    },
    "vb.license.team_brapa_tou": {
        "zh": "Team BRAPA 开源声库，使用请署名并遵循各声库 tou.txt 条款",
        "ja": "Team BRAPA オープンソースボイスバンク。クレジットを表記し、各ボイスバンクの tou.txt 規約に従ってください",
        "en": "Team BRAPA open-source voicebank; credit required and follow each bank's tou.txt terms",
    },
    "vb.license.liee": {
        "zh": "开源声库，使用请署名 julieraptor 并遵循压缩包内 Terms of Use",
        "ja": "オープンソースボイスバンク。julieraptor を明記し、アーカイブ内の Terms of Use に従ってください",
        "en": "Open-source voicebank; credit julieraptor and follow the bundled Terms of Use",
    },
    "vb.license.lunai_project": {
        "zh": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "ja": "LUNAI Project ボイスバンク：クレジット表記で非商用無料、商用利用は lunaiproject@gmail.com へ書面許諾が必要",
        "en": "LUNAI Project voicebank: free for non-commercial use with credit; commercial use requires written permission from lunaiproject@gmail.com",
    },
    # --- Built-in 39 DiffSinger voicebank style descriptions ---
    "vb.style.qixuan": {
        "zh": "清澈甜美少女音，普通话/日语/英语三语自然流畅",
        "ja": "透き通った甘い少女声。中国語・日本語・英語の3言語で自然な歌唱表現",
        "en": "Clear, sweet girl voice with smooth Mandarin, Japanese, and English pronunciation",
    },
    "vb.style.alemon": {
        "zh": "元气明快少年/中性声线，中英日三语通用",
        "ja": "元気で明るい少年・中性ボイス。中・英・日の3言語に対応",
        "en": "Bright, energetic boyish/androgynous voice supporting Chinese, English, and Japanese",
    },
    "vb.style.chiaki": {
        "zh": "柔和通透日系女声，日中英多语表现均衡",
        "ja": "柔らかく透明感のある日系女声。日・中・英の多言語でバランスの良い表現力",
        "en": "Soft, airy Japanese-style female voice with balanced Japanese, Chinese, and English performance",
    },
    "vb.style.yining": {
        "zh": "温润细腻中文流行女声，吐字清晰饱满",
        "ja": "温かみがあり繊細な中国語ポップ女声。明瞭で豊かな発音",
        "en": "Warm, delicate Mandarin pop female voice with clear, full articulation",
    },
    "vb.style.ria": {
        "zh": "磁性中低音女声，支持普通话/粤语/日语",
        "ja": "芯のある中低音女声。北京語・広東語・日本語に対応",
        "en": "Rich, magnetic low-mid female voice supporting Mandarin, Cantonese, and Japanese",
    },
    "vb.style.nishiren": {
        "zh": "厚实饱满男声，英日中三语张力突出",
        "ja": "厚みと力強さのある男声。英・日・中の3言語で張りのある表現",
        "en": "Full, resonant male voice with strong presence across English, Japanese, and Chinese",
    },
    "vb.style.tiger": {
        "zh": "高能量摇滚/流行英语与日语女声",
        "ja": "エネルギッシュなロック／ポップ系の英語・日本語女声",
        "en": "High-energy rock and pop English/Japanese female voice",
    },
    "vb.style.canary": {
        "zh": "清亮高音英语与日语流行声线",
        "ja": "澄んだ高音が魅力の英語・日本語ポップボイス",
        "en": "Bright, soaring high-register English/Japanese pop voice",
    },
    "vb.style.pururu": {
        "zh": "轻快甜美英日中三语流行声线",
        "ja": "軽やかで甘い英・日・中3言語ポップボイス",
        "en": "Light, sweet trilingual pop voice (English, Japanese, Chinese)",
    },
    "vb.style.kyoumishii": {
        "zh": "柔和抒情英日中三语女声",
        "ja": "優しく叙情的な英・日・中3言語女声",
        "en": "Gentle, lyrical trilingual female voice (English, Japanese, Chinese)",
    },
    "vb.style.apollo": {
        "zh": "沉稳清朗英日中三语男声",
        "ja": "落ち着きと透明感のある英・日・中3言語男声",
        "en": "Calm, clear trilingual male voice (English, Japanese, Chinese)",
    },
    "vb.style.atena": {
        "zh": "清亮灵动英日中三语女声（含常规与细腻双音色）",
        "ja": "澄んで軽やかな英・日・中3言語女声（通常・繊細の2音色収録）",
        "en": "Bright, agile trilingual female voice with regular and delicate timbres",
    },
    "vb.style.evelyn": {
        "zh": "柔美清澈英日中三语流行女声",
        "ja": "柔らかく澄んだ英・日・中3言語ポップ女声",
        "en": "Soft, crystal-clear trilingual pop female voice",
    },
    "vb.style.reo": {
        "zh": "多音色摇滚/视觉系英日中三语男声（Normal/Vkei/Heavy/Shoegaze）",
        "ja": "多音色ロック／ヴィジュアル系 英・日・中3言語男声（Normal/Vkei/Heavy/Shoegaze）",
        "en": "Multi-timbre rock/visual-kei trilingual male voice (Normal/Vkei/Heavy/Shoegaze)",
    },
    "vb.style.umidaji": {
        "zh": "多音色抒情英日中三语声线（Rainbow/Sun/Moon/Cloud）",
        "ja": "多音色の叙情派 英・日・中3言語ボイス（Rainbow/Sun/Moon/Cloud）",
        "en": "Multi-timbre lyrical trilingual voice (Rainbow/Sun/Moon/Cloud)",
    },
    "vb.style.yohji": {
        "zh": "干脆利落英日中三语青年男声",
        "ja": "キレのある爽やかな英・日・中3言語青年男声",
        "en": "Crisp, clean trilingual young male voice",
    },
    "vb.style.yoko": {
        "zh": "通透明亮英日中三语流行女声",
        "ja": "透明感と明るさのある英・日・中3言語ポップ女声",
        "en": "Bright, airy trilingual pop female voice",
    },
    "vb.style.shisakune_demo": {
        "zh": "中英日三语全能声库，支持 Smooth/Solid/Symphonic 三音色与内置微调声码器",
        "ja": "中・英・日3言語対応の万能ボイスバンク。Smooth/Solid/Symphonic の3音色と専用調整ボコーダー内蔵",
        "en": "Versatile trilingual voicebank with Smooth/Solid/Symphonic timbres and bundled fine-tuned vocoder",
    },
    "vb.style.liee": {
        "zh": "低音微哑富磁性、高音柔美通透的宽音域中性流行声线（支持多语种）",
        "ja": "低音はハスキーで艶があり、高音は柔らかく澄んだ広音域の中性ポップボイス（多言語対応）",
        "en": "Wide-range androgynous pop voice with husky magnetic lows and soft, clear highs (multilingual)",
    },
    "vb.style.gahata_meiji": {
        "zh": "高人气力量感哥特女声，支持 standard/hunter/lilith/phantom 音色，多语通用",
        "ja": "人気の力強いゴシック女声。standard/hunter/lilith/phantom 音色・多言語対応",
        "en": "Popular powerful gothic female voice with standard/hunter/lilith/phantom timbres (multilingual)",
    },
    "vb.style.aka_subaru": {
        "zh": "清朗饱满多语声线，支持 standard/soft/powerful 三音色",
        "ja": "澄んで厚みのある多言語ボイス。standard/soft/powerful の3音色に対応",
        "en": "Clear, full-bodied multilingual voice with standard/soft/powerful timbres",
    },
    "vb.style.amaboshi_cipher": {
        "zh": "张力与气声兼备的多语声线，支持 standard/strong/whisper/growl 音色",
        "ja": "張りとウィスパーを兼ね備えた多言語ボイス。standard/strong/whisper/growl 音色対応",
        "en": "Expressive multilingual voice balancing power and breathiness (standard/strong/whisper/growl)",
    },
    "vb.style.karasu_yuutsukoe": {
        "zh": "沉郁冷峻暗黑系多语声线，支持 standard/core/defiant/grim 音色",
        "ja": "重厚でクールなダーク系多言語ボイス。standard/core/defiant/grim 音色対応",
        "en": "Brooding, cool dark-styled multilingual voice (standard/core/defiant/grim)",
    },
    "vb.style.kuro_bousuku": {
        "zh": "深邃温润多语声线，支持 standard/soft/dark/warm 四音色",
        "ja": "深みと温かみのある多言語ボイス。standard/soft/dark/warm の4音色対応",
        "en": "Deep, warm multilingual voice with standard/soft/dark/warm timbres",
    },
    "vb.style.natsume_juli": {
        "zh": "清冷细腻多语声线，支持 standard/dark 双音色",
        "ja": "クールで繊細な多言語ボイス。standard/dark の2音色対応",
        "en": "Cool, delicate multilingual voice with standard/dark timbres",
    },
    "vb.style.ohne_kuno": {
        "zh": "通透富有爆发力的多语声线，支持 standard/power/soft 三音色",
        "ja": "透明感と爆発力を備えた多言語ボイス。standard/power/soft の3音色対応",
        "en": "Clear, punchy multilingual voice with standard/power/soft timbres",
    },
    "vb.style.albus_korde": {
        "zh": "戏剧张力多语声线，支持 standard/flos/acerbitas/ignis/growl 五音色",
        "ja": "ドラマチックな表現力の多言語ボイス。standard/flos/acerbitas/ignis/growl の5音色対応",
        "en": "Dramatic, intense multilingual voice with standard/flos/acerbitas/ignis/growl timbres",
    },
    "vb.style.allen_crow": {
        "zh": "厚重与耳语兼具的多语声线，支持 standard/heavy/open/gentle/whisper 五音色",
        "ja": "重厚さとウィスパーを併せ持つ多言語ボイス。standard/heavy/open/gentle/whisper の5音色対応",
        "en": "Multilingual voice spanning heavy power and whispers (standard/heavy/open/gentle/whisper)",
    },
    "vb.style.denka_shaa": {
        "zh": "明亮清澈多语声线，支持 standard/soft 双音色",
        "ja": "明るく澄んだ多言語ボイス。standard/soft の2音色対応",
        "en": "Bright, clear multilingual voice with standard/soft timbres",
    },
    "vb.style.katyusha": {
        "zh": "柔和与力量兼具的多语女声，支持 standard/strong/delicate/lullaby 四音色",
        "ja": "柔らかさと力強さを兼ね備えた多言語女声。standard/strong/delicate/lullaby の4音色対応",
        "en": "Multilingual female voice blending softness and strength (standard/strong/delicate/lullaby)",
    },
    "vb.style.keiro_revenant": {
        "zh": "冷冽细腻多语声线，支持 standard/native/cold/fragile/mellow 五音色",
        "ja": "凛として繊細な多言語ボイス。standard/native/cold/fragile/mellow の5音色対応",
        "en": "Crisp, delicate multilingual voice with standard/native/cold/fragile/mellow timbres",
    },
    "vb.style.liam_thorne": {
        "zh": "深沉抒情多语男声，支持 standard/gentle/tired/deep/powerful 五音色",
        "ja": "深みのある叙情的な多言語男声。standard/gentle/tired/deep/powerful の5音色対応",
        "en": "Deep, lyrical multilingual male voice (standard/gentle/tired/deep/powerful)",
    },
    "vb.style.llane_crow": {
        "zh": "优雅鲜明多语女声，支持 standard/lady/graceful/vivid/nasal 五音色",
        "ja": "優雅で輪郭のくっきりした多言語女声。standard/lady/graceful/vivid/nasal の5音色対応",
        "en": "Elegant, vivid multilingual female voice (standard/lady/graceful/vivid/nasal)",
    },
    "vb.style.m1nt0": {
        "zh": "甜美与嘶吼反差多语声线，支持 standard/power/sweet/tired/growl 五音色",
        "ja": "甘さとグロウルの対比が際立つ多言語ボイス。standard/power/sweet/tired/growl の5音色対応",
        "en": "Contrasting sweet-to-growl multilingual voice (standard/power/sweet/tired/growl)",
    },
    "vb.style.memoka_ater": {
        "zh": "深邃饱满多语声线，支持 standard/deep/powerful/tender/nasal 五音色",
        "ja": "深く豊かな響きの多言語ボイス。standard/deep/powerful/tender/nasal の5音色対応",
        "en": "Deep, rich multilingual voice (standard/deep/powerful/tender/nasal)",
    },
    "vb.style.monone": {
        "zh": "假声与低沉兼具的多语中性声线，支持 standard/falsetto/locked/masculine/growl 五音色",
        "ja": "ファルセットから低音まで操る多言語中性ボイス。standard/falsetto/locked/masculine/growl の5音色対応",
        "en": "Androgynous multilingual voice from falsetto to deep low tones (standard/falsetto/locked/masculine/growl)",
    },
    "vb.style.nero": {
        "zh": "气声抒情与扎实流行多语声线，支持 standard/airy/calm/ballad/solid 五音色",
        "ja": "息遣い豊かなバラードから芯のあるポップまでこなす多言語ボイス（standard/airy/calm/ballad/solid）",
        "en": "Breathy ballad to solid pop multilingual voice (standard/airy/calm/ballad/solid)",
    },
    "vb.style.nessie": {
        "zh": "轻甜可爱多语声线，支持 standard/soft/cute 三音色",
        "ja": "軽やかでキュートな多言語ボイス。standard/soft/cute の3音色対応",
        "en": "Light, sweet, cute multilingual voice (standard/soft/cute)",
    },
    "vb.style.saifa": {
        "zh": "青春灵动多语声线，支持 standard/strong/youthful/cursive/soft 五音色",
        "ja": "瑞々しく軽快な多言語ボイス。standard/strong/youthful/cursive/soft の5音色対応",
        "en": "Youthful, lively multilingual voice (standard/strong/youthful/cursive/soft)",
    },
    # --- Locally imported bank defaults ---
    "vb.local.author": {
        "zh": "本地导入",
        "ja": "ローカルインポート",
        "en": "Local Import",
    },
    "vb.local.voice_style": {
        "zh": "本地 OpenUtau DiffSinger 声库",
        "ja": "ローカル OpenUtau DiffSinger ボイスバンク",
        "en": "Local OpenUtau DiffSinger voicebank",
    },
    "vb.local.license_summary": {
        "zh": "本地导入声库，请遵循原作者使用协议",
        "ja": "ローカルインポート済みボイスバンク（原作者の利用規約に従ってください）",
        "en": "Locally imported voicebank; please follow the original author's terms of use",
    },
    "vb.common.none": {
        "zh": "无",
        "ja": "なし",
        "en": "none",
    },
    # --- Validation, security, download, archive, portrait, and management errors ---
    "vb.error.invalid_bank_id": {
        "zh": "声库标识格式非法",
        "ja": "ボイスバンク ID の形式が不正です",
        "en": "Invalid voicebank identifier format",
    },
    "vb.error.symlink_file_rejected": {
        "zh": "拒绝导入符号链接或重解析点文件",
        "ja": "シンボリックリンクまたはリパースポイントのファイルはインポートできません",
        "en": "Refusing to import a symlink or reparse point file",
    },
    "vb.error.invalid_local_file": {
        "zh": "本地声库路径不是有效的常规文件",
        "ja": "ローカルボイスバンクのパスが有効な通常ファイルではありません",
        "en": "Local voicebank path is not a valid regular file",
    },
    "vb.error.symlink_dir_rejected": {
        "zh": "拒绝导入符号链接或重解析点目录",
        "ja": "シンボリックリンクまたはリパースポイントのディレクトリはインポートできません",
        "en": "Refusing to import a symlink or reparse point directory",
    },
    "vb.error.invalid_local_dir": {
        "zh": "本地声库路径不是有效目录",
        "ja": "ローカルボイスバンクのパスが有効なディレクトリではありません",
        "en": "Local voicebank path is not a valid directory",
    },
    "vb.error.invalid_download_url": {
        "zh": "下载地址无效",
        "ja": "ダウンロード URL が無効です",
        "en": "Invalid download URL",
    },
    "vb.error.https_only": {
        "zh": "声库下载仅允许 HTTPS 协议",
        "ja": "ボイスバンクのダウンロードには HTTPS プロトコルのみ許可されています",
        "en": "Only HTTPS protocol is allowed for voicebank downloads",
    },
    "vb.error.url_credentials_forbidden": {
        "zh": "下载地址不得包含凭据信息",
        "ja": "ダウンロード URL に認証情報を含めることはできません",
        "en": "Download URL must not contain embedded credentials",
    },
    "vb.error.port_443_only": {
        "zh": "声库下载仅允许标准 443 端口",
        "ja": "ボイスバンクのダウンロードは標準ポート 443 のみ許可されています",
        "en": "Only standard port 443 is allowed for voicebank downloads",
    },
    "vb.error.invalid_download_host": {
        "zh": "下载地址主机名无效",
        "ja": "ダウンロード URL のホスト名が無効です",
        "en": "Invalid download URL hostname",
    },
    "vb.error.local_host_blocked": {
        "zh": "禁止访问内网或本地主机地址",
        "ja": "ローカルまたはプライベートホストへのアクセスは禁止されています",
        "en": "Access to local or internal host addresses is blocked",
    },
    "vb.error.private_ip_blocked": {
        "zh": "禁止访问私有、环回或保留 IP 地址",
        "ja": "プライベート・ループバック・予約済み IP アドレスへのアクセスは禁止されています",
        "en": "Access to private, loopback, or reserved IP addresses is blocked",
    },
    "vb.error.untrusted_host": {
        "zh": "下载来源域名未在信任白名单内: {host}",
        "ja": "ダウンロード元ドメインが信頼済みホワイトリストに含まれていません: {host}",
        "en": "Download host is not in the trusted allowlist: {host}",
    },
    "vb.error.dns_resolve_failed": {
        "zh": "无法解析下载服务器域名: {host}",
        "ja": "ダウンロードサーバーのホスト名を解決できません: {host}",
        "en": "Failed to resolve download server hostname: {host}",
    },
    "vb.error.non_public_ip_blocked": {
        "zh": "目标域名解析到非公网地址，已拦截: {host}",
        "ja": "対象ドメインが非パブリック IP アドレスに解決されたためブロックしました: {host}",
        "en": "Target hostname resolved to a non-public address and was blocked: {host}",
    },
    "vb.error.http_status": {
        "zh": "下载服务器返回异常状态码: {status}",
        "ja": "ダウンロードサーバーから異常なステータスコードが返されました: {status}",
        "en": "Download server returned unexpected status code: {status}",
    },
    "vb.error.zip_absolute_path": {
        "zh": "压缩包包含绝对路径条目",
        "ja": "アーカイブに絶対パスのエントリが含まれています",
        "en": "Archive contains an absolute path entry",
    },
    "vb.error.zip_invalid_drive_or_nul": {
        "zh": "压缩包包含非法驱动器或空字符路径",
        "ja": "アーカイブに不正なドライブ文字または NUL 文字を含むパスがあります",
        "en": "Archive contains an invalid drive prefix or NUL byte in path",
    },
    "vb.error.zip_path_traversal": {
        "zh": "压缩包包含路径穿越或空路径段: {name}",
        "ja": "アーカイブにパストラバーサルまたは空のパス要素が含まれています: {name}",
        "en": "Archive contains path traversal or empty path segment: {name}",
    },
    "vb.error.zip_invalid_filename": {
        "zh": "压缩包包含非法文件名字符: {name}",
        "ja": "アーカイブに不正なファイル名文字が含まれています: {name}",
        "en": "Archive contains invalid filename characters: {name}",
    },
    "vb.error.zip_reserved_name": {
        "zh": "压缩包包含系统保留设备名: {name}",
        "ja": "アーカイブにシステム予約デバイス名が含まれています: {name}",
        "en": "Archive contains a reserved system device name: {name}",
    },
    "vb.error.zip_path_too_long": {
        "zh": "压缩包内部路径过长",
        "ja": "アーカイブ内のパスが長すぎます",
        "en": "Archive internal path exceeds maximum allowed length",
    },
    "vb.error.download_cancelled": {
        "zh": "下载已取消",
        "ja": "ダウンロードがキャンセルされました",
        "en": "Download cancelled",
    },
    "vb.error.zip_encrypted_unsupported": {
        "zh": "不支持加密压缩包",
        "ja": "暗号化されたアーカイブはサポートされていません",
        "en": "Encrypted archives are not supported",
    },
    "vb.error.zip_symlink_entry": {
        "zh": "压缩包包含符号链接或非常规文件条目",
        "ja": "アーカイブにシンボリックリンクまたは通常外ファイルが含まれています",
        "en": "Archive contains a symlink or non-regular file entry",
    },
    "vb.error.zip_reparse_entry": {
        "zh": "压缩包包含重解析点条目",
        "ja": "アーカイブにリパースポイントのエントリが含まれています",
        "en": "Archive contains a reparse point entry",
    },
    "vb.error.zip_entry_count_limit": {
        "zh": "压缩包内文件数量超过安全上限",
        "ja": "アーカイブ内のファイル数が安全上限を超えています",
        "en": "Archive file count exceeds the safety limit",
    },
    "vb.error.zip_entry_size_limit": {
        "zh": "压缩包单文件声明体积超过安全上限",
        "ja": "アーカイブ内の単一ファイル宣言サイズが安全上限を超えています",
        "en": "Archive single-file declared size exceeds the safety limit",
    },
    "vb.error.zip_path_escape": {
        "zh": "压缩包路径逃逸目标目录",
        "ja": "アーカイブの展開先パスが対象ディレクトリ外へ逸脱しています",
        "en": "Archive entry path escapes the destination directory",
    },
    "vb.error.extract_symlink_dir": {
        "zh": "解压路径包含非法符号链接目录",
        "ja": "展開パスに不正なシンボリックリンクディレクトリが含まれています",
        "en": "Extraction path contains an unsafe symlink directory",
    },
    "vb.error.zip_extracted_size_limit": {
        "zh": "压缩包实际解压体积超过安全上限",
        "ja": "アーカイブの実際の展開サイズが安全上限を超えています",
        "en": "Archive uncompressed size exceeds the safety limit",
    },
    "vb.error.bank_dir_symlink": {
        "zh": "声库目录包含符号链接或重解析点",
        "ja": "ボイスバンクディレクトリにシンボリックリンクまたはリパースポイントが含まれています",
        "en": "Voicebank directory contains a symlink or reparse point",
    },
    "vb.error.bank_subdir_symlink": {
        "zh": "声库子目录包含符号链接或重解析点",
        "ja": "ボイスバンクのサブディレクトリにシンボリックリンクまたはリパースポイントが含まれています",
        "en": "Voicebank subdirectory contains a symlink or reparse point",
    },
    "vb.error.bank_file_symlink": {
        "zh": "声库文件包含符号链接或重解析点",
        "ja": "ボイスバンクファイルにシンボリックリンクまたはリパースポイントが含まれています",
        "en": "Voicebank file contains a symlink or reparse point",
    },
    "vb.error.nested_zip_limit": {
        "zh": "嵌套压缩包数量超过安全上限",
        "ja": "入れ子アーカイブの数が安全上限を超えています",
        "en": "Nested archive count exceeds the safety limit",
    },
    "vb.error.zip_missing_vocoder_onnx": {
        "zh": "压缩包中未检测到有效的 DiffSinger 声码器 ONNX 模型",
        "ja": "アーカイブ内に有効な DiffSinger ボコーダー ONNX モデルが見つかりません",
        "en": "No valid DiffSinger vocoder ONNX model found in archive",
    },
    "vb.error.zip_missing_bank_structure": {
        "zh": "压缩包中未检测到有效的 DiffSinger 声库结构（缺少 dsconfig.yaml 或 ONNX 模型）",
        "ja": "アーカイブ内に有効な DiffSinger ボイスバンク構造が見つかりません（dsconfig.yaml または ONNX モデルが不足）",
        "en": "No valid DiffSinger voicebank structure found in archive (missing dsconfig.yaml or ONNX model)",
    },
    "vb.error.portrait_invalid_url": {
        "zh": "立绘远程地址无效",
        "ja": "立ち絵のリモート URL が無効です",
        "en": "Invalid remote portrait URL",
    },
    "vb.error.portrait_https_only": {
        "zh": "立绘远程地址仅允许 HTTPS 协议",
        "ja": "立ち絵のリモート URL は HTTPS プロトコルのみ許可されています",
        "en": "Only HTTPS protocol is allowed for remote portrait URLs",
    },
    "vb.error.portrait_credentials_forbidden": {
        "zh": "立绘远程地址不得包含凭据信息",
        "ja": "立ち絵のリモート URL に認証情報を含めることはできません",
        "en": "Remote portrait URL must not contain embedded credentials",
    },
    "vb.error.portrait_port_443_only": {
        "zh": "立绘远程地址仅允许标准 443 端口",
        "ja": "立ち絵のリモート URL は標準ポート 443 のみ許可されています",
        "en": "Only standard port 443 is allowed for remote portrait URLs",
    },
    "vb.error.portrait_invalid_host": {
        "zh": "立绘远程主机名无效",
        "ja": "立ち絵のリモートホスト名が無効です",
        "en": "Invalid remote portrait hostname",
    },
    "vb.error.portrait_local_host_blocked": {
        "zh": "禁止访问内网或本地主机立绘地址",
        "ja": "ローカルまたはプライベートホストの立ち絵 URL へのアクセスは禁止されています",
        "en": "Access to local or internal portrait host addresses is blocked",
    },
    "vb.error.portrait_private_ip_blocked": {
        "zh": "禁止访问私有、环回或保留 IP 立绘地址",
        "ja": "プライベート・ループバック・予約済み IP の立ち絵 URL へのアクセスは禁止されています",
        "en": "Access to private, loopback, or reserved IP portrait addresses is blocked",
    },
    "vb.error.portrait_untrusted_host": {
        "zh": "立绘来源域名未在官方白名单内: {host}",
        "ja": "立ち絵の取得元ドメインが公式ホワイトリストに含まれていません: {host}",
        "en": "Portrait source hostname is not in the official allowlist: {host}",
    },
    "vb.error.portrait_unsupported_ext": {
        "zh": "立绘远程文件扩展名不受支持: {ext}",
        "ja": "サポートされていない立ち絵リモートファイル拡張子です: {ext}",
        "en": "Unsupported remote portrait file extension: {ext}",
    },
    "vb.error.remote_catalog_not_object": {
        "zh": "远程目录格式不是有效的 JSON 对象",
        "ja": "リモートカタログの形式が有効な JSON オブジェクトではありません",
        "en": "Remote catalog payload is not a valid JSON object",
    },
    "vb.error.remote_catalog_missing_singers": {
        "zh": "远程目录缺少有效的声库列表",
        "ja": "リモートカタログに有効なボイスバンク一覧がありません",
        "en": "Remote catalog is missing a valid singer list",
    },
    "vb.error.remote_singer_not_object": {
        "zh": "声库条目必须是对象",
        "ja": "ボイスバンクエントリはオブジェクトである必要があります",
        "en": "Voicebank catalog entry must be an object",
    },
    "vb.error.remote_duplicate_id": {
        "zh": "远程目录包含重复声库 ID: {bank_id}",
        "ja": "リモートカタログに重複するボイスバンク ID があります: {bank_id}",
        "en": "Remote catalog contains duplicate voicebank ID: {bank_id}",
    },
    "vb.error.remote_missing_fields": {
        "zh": "远程声库 {bank_id} 缺少必要字段",
        "ja": "リモートボイスバンク {bank_id} に必須フィールドが不足しています",
        "en": "Remote voicebank {bank_id} is missing required fields",
    },
    "vb.error.remote_invalid_mirror_kind": {
        "zh": "远程声库 {bank_id} mirror_kind 无效",
        "ja": "リモートボイスバンク {bank_id} の mirror_kind が無効です",
        "en": "Remote voicebank {bank_id} has an invalid mirror_kind",
    },
    "vb.error.remote_invalid_size": {
        "zh": "远程声库 {bank_id} 体积字段无效",
        "ja": "リモートボイスバンク {bank_id} のサイズフィールドが無効です",
        "en": "Remote voicebank {bank_id} has an invalid size field",
    },
    "vb.error.remote_untrusted_download_host": {
        "zh": "远程声库 {bank_id} 下载域名未在官方源站白名单内",
        "ja": "リモートボイスバンク {bank_id} のダウンロード元ドメインが公式オリジンホワイトリストに含まれていません",
        "en": "Remote voicebank {bank_id} download host is not in the official origin allowlist",
    },
    "vb.error.remote_homepage_https_only": {
        "zh": "远程声库 {bank_id} 主页链接必须为安全 HTTPS",
        "ja": "リモートボイスバンク {bank_id} のホームページ URL は安全な HTTPS である必要があります",
        "en": "Remote voicebank {bank_id} homepage URL must use secure HTTPS",
    },
    "vb.error.remote_missing_languages": {
        "zh": "远程声库 {bank_id} 缺少支持语言列表",
        "ja": "リモートボイスバンク {bank_id} に対応言語一覧がありません",
        "en": "Remote voicebank {bank_id} is missing its supported languages list",
    },
    "vb.error.remote_invalid_languages": {
        "zh": "远程声库 {bank_id} 无有效语言标签",
        "ja": "リモートボイスバンク {bank_id} に有効な言語タグがありません",
        "en": "Remote voicebank {bank_id} has no valid language tags",
    },
    "vb.error.remote_catalog_too_large": {
        "zh": "远程声库目录体积超过安全上限",
        "ja": "リモートボイスバンクカタログのサイズが安全上限を超えています",
        "en": "Remote voicebank catalog size exceeds the safety limit",
    },
    "vb.error.remote_refresh_failed": {
        "zh": "远程目录刷新失败",
        "ja": "リモートカタログの更新に失敗しました",
        "en": "Failed to refresh remote voicebank catalog",
    },
    "vb.notice.mirror_consensus_failed": {
        "zh": "镜像未能达成双独立根域目录共识，保留内置目录",
        "ja": "独立した2つ以上のミラー間でカタログの一致を確認できなかったため、内蔵カタログを維持します",
        "en": "Mirrors did not reach dual independent root-domain consensus; keeping built-in catalog",
    },
    "vb.error.select_at_least_one": {
        "zh": "请至少选择一个需要下载的声库",
        "ja": "ダウンロードするボイスバンクを1つ以上選択してください",
        "en": "Please select at least one voicebank to download",
    },
    "vb.error.storage_dir_unavailable": {
        "zh": "声库存储目录不可用或不安全",
        "ja": "ボイスバンク保存ディレクトリが利用できないか安全ではありません",
        "en": "Voicebank storage directory is unavailable or unsafe",
    },
    "vb.error.bank_uninstalling": {
        "zh": "声库 {bank_id} 正在卸载中，请稍后重试",
        "ja": "ボイスバンク {bank_id} はアンインストール中です。しばらくしてから再試行してください",
        "en": "Voicebank {bank_id} is currently uninstalling; please try again later",
    },
    "vb.error.bank_importing": {
        "zh": "声库 {bank_id} 正在导入中，请稍后重试",
        "ja": "ボイスバンク {bank_id} はインポート中です。しばらくしてから再試行してください",
        "en": "Voicebank {bank_id} is currently importing; please try again later",
    },
    "vb.error.bank_not_in_catalog": {
        "zh": "目录中不存在声库: {bank_id}",
        "ja": "カタログにボイスバンクが存在しません: {bank_id}",
        "en": "Voicebank not found in catalog: {bank_id}",
    },
    "vb.error.server_content_length_limit": {
        "zh": "服务器声明文件体积超过安全上限",
        "ja": "サーバーが通知したファイルサイズが安全上限を超えています",
        "en": "Server-declared file size exceeds the safety limit",
    },
    "vb.error.download_size_limit": {
        "zh": "下载体积超过安全上限",
        "ja": "ダウンロードサイズが安全上限を超えています",
        "en": "Downloaded size exceeds the safety limit",
    },
    "vb.error.download_empty_file": {
        "zh": "下载得到空文件",
        "ja": "ダウンロードされたファイルが空です",
        "en": "Downloaded file is empty",
    },
    "vb.error.download_invalid_archive": {
        "zh": "下载产物不是有效的 ZIP/OUDEP 压缩包（可能遭遇镜像异常页）",
        "ja": "ダウンロードしたファイルは有効な ZIP/OUDEP アーカイブではありません（ミラーのエラーページの可能性があります）",
        "en": "Downloaded file is not a valid ZIP/OUDEP archive (mirror may have returned an error page)",
    },
    "vb.error.all_sources_failed": {
        "zh": "所有下载源均连接失败",
        "ja": "すべてのダウンロードソースへの接続に失敗しました",
        "en": "All download sources failed to connect",
    },
    "vb.error.download_or_extract_failed": {
        "zh": "声库下载或解压失败",
        "ja": "ボイスバンクのダウンロードまたは展開に失敗しました",
        "en": "Failed to download or extract voicebank",
    },
    "vb.error.copy_symlink_rejected": {
        "zh": "拒绝复制符号链接或重解析点文件",
        "ja": "シンボリックリンクまたはリパースポイントのファイルはコピーできません",
        "en": "Refusing to copy a symlink or reparse point file",
    },
    "vb.error.local_path_not_found": {
        "zh": "指定的本地声库路径不存在",
        "ja": "指定されたローカルボイスバンクのパスが存在しません",
        "en": "Specified local voicebank path does not exist",
    },
    "vb.error.symlink_path_rejected": {
        "zh": "拒绝导入符号链接或重解析点路径",
        "ja": "シンボリックリンクまたはリパースポイントのパスはインポートできません",
        "en": "Refusing to import a symlink or reparse point path",
    },
    "vb.error.local_archive_format_unsupported": {
        "zh": "本地声库压缩包仅支持 .zip 或 .oudep 格式",
        "ja": "ローカルボイスバンクのアーカイブは .zip または .oudep 形式のみサポートしています",
        "en": "Local voicebank archives only support .zip or .oudep formats",
    },
    "vb.error.local_archive_size_limit": {
        "zh": "本地声库压缩包体积超过安全上限",
        "ja": "ローカルボイスバンクのアーカイブサイズが安全上限を超えています",
        "en": "Local voicebank archive size exceeds the safety limit",
    },
    "vb.error.local_dir_file_count_limit": {
        "zh": "声库目录文件数量超过安全上限",
        "ja": "ボイスバンクディレクトリのファイル数が安全上限を超えています",
        "en": "Voicebank directory file count exceeds the safety limit",
    },
    "vb.error.local_dir_size_limit": {
        "zh": "声库目录总体积超过安全上限",
        "ja": "ボイスバンクディレクトリの合計サイズが安全上限を超えています",
        "en": "Voicebank directory total size exceeds the safety limit",
    },
    "vb.error.local_dir_missing_bank": {
        "zh": "所选目录中未检测到有效的 DiffSinger 声库（缺少 dsconfig.yaml 或 ONNX 模型）",
        "ja": "選択したディレクトリに有効な DiffSinger ボイスバンクが見つかりません（dsconfig.yaml または ONNX モデルが不足）",
        "en": "No valid DiffSinger voicebank found in selected directory (missing dsconfig.yaml or ONNX model)",
    },
    "vb.error.local_path_type_unsupported": {
        "zh": "不支持的本地声库路径类型",
        "ja": "サポートされていないローカルボイスバンクのパス種別です",
        "en": "Unsupported local voicebank path type",
    },
    "vb.error.uninstall_while_downloading": {
        "zh": "该声库正在下载或解压中，请先取消下载后再卸载",
        "ja": "このボイスバンクはダウンロードまたは展開中です。先にダウンロードをキャンセルしてからアンインストールしてください",
        "en": "This voicebank is currently downloading or extracting; cancel the download before uninstalling",
    },
    "vb.error.uninstall_while_importing": {
        "zh": "该声库正在导入中，请稍后重试",
        "ja": "このボイスバンクはインポート中です。しばらくしてから再試行してください",
        "en": "This voicebank is currently importing; please try again later",
    },
    "vb.error.uninstall_already_in_progress": {
        "zh": "该声库正在卸载中，请勿重复操作",
        "ja": "このボイスバンクはアンインストール中です。重複して操作しないでください",
        "en": "This voicebank is already being uninstalled",
    },
    "vb.error.uninstall_path_escape": {
        "zh": "卸载路径越界，已拦截",
        "ja": "アンインストールパスが許容範囲外のためブロックしました",
        "en": "Uninstall path escaped allowed directory and was blocked",
    },
    "vb.error.uninstall_path_invalid": {
        "zh": "卸载路径非法",
        "ja": "アンインストールパスが不正です",
        "en": "Invalid uninstall path",
    },
}
