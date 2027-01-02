"""Curated multilingual OpenUtau DiffSinger catalog and secure multi-mirror voicebank manager."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import shutil
import socket
import stat
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import Any, Callable, Optional

import yaml

from app.core.runtime_paths import _is_reparse_or_symlink, get_version, get_voicebanks_dir
from app.core.updater import (
    MIRRORS as GITHUB_MIRRORS,
    _PublicHTTPSConnection,
    _PublicHTTPSHandler,
    _WINDOWS_RESERVED_RE,
    _assert_private_path,
    _is_public_ip,
    _mirror_apex,
)
from app.i18n import get_current_lang, lang_context, t
from app.i18n.modules.voicebanks import MESSAGES as _VB_I18N_MESSAGES

logger = logging.getLogger("utatan.diffsinger_catalog")

BANK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
REMOTE_CATALOG_URL = "https://raw.githubusercontent.com/met-tk/Utatan/main/voicebanks-catalog.json"
DEFAULT_VOCODER_ID = "pc_nsf_hifigan"
HF_MIRROR_PREFIX = "https://hf-mirror.com/"

MAX_CATALOG_BYTES = 1 * 1024 * 1024  # 1 MiB
MAX_TEXT_META_BYTES = 2 * 1024 * 1024  # 2 MiB bounded text metadata read
MAX_YAML_BYTES = 4 * 1024 * 1024  # 4 MiB bounded YAML read
MAX_DOWNLOAD_BYTES = 1536 * 1024 * 1024  # 1.5 GiB per archive
MAX_EXTRACTED_BYTES = 2560 * 1024 * 1024  # 2.5 GiB uncompressed ceiling
MAX_PORTRAIT_BYTES = 16 * 1024 * 1024  # 16 MiB per portrait image
DEFAULT_PORTRAIT_OPACITY = 0.55
PORTRAIT_FETCH_TIMEOUT_SEC = 15.0
MAX_ZIP_ENTRIES = 12000
MAX_NESTED_ZIP_DEPTH = 2
MAX_NESTED_ARCHIVES = 16
STREAM_TIMEOUT_SEC = 45.0
METADATA_TIMEOUT_SEC = 12.0

_EXCLUDED_ORT_PROVIDERS = {"AzureExecutionProvider"}
_PREFERRED_ORT_ORDER = (
    "DmlExecutionProvider",
    "CUDAExecutionProvider",
    "ROCMExecutionProvider",
    "CoreMLExecutionProvider",
    "CPUExecutionProvider",
)


class _YamlAliasError(ValueError):
    """Raised when a YAML document contains forbidden aliases."""


class _NoAliasSafeLoader(yaml.SafeLoader):
    def compose_alias(self, anchor: Any) -> Any:
        raise _YamlAliasError("YAML aliases are forbidden")

    def compose_node(self, parent: Any, index: Any) -> Any:  # type: ignore[override]
        if self.check_event(yaml.AliasEvent):
            event = self.get_event()
            return self.compose_alias(event.anchor)
        return super().compose_node(parent, index)

_BANK_META_FILE = ".utatan-bank.json"
_ALLOWED_LANGUAGES = ("zh", "ja", "en")

_TRUSTED_ORIGIN_HOSTS = {
    "github.com",
    "raw.githubusercontent.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "github-releases.githubusercontent.com",
    "huggingface.co",
    "hf.co",
    "hf-mirror.com",
}
_TRUSTED_ORIGIN_SUFFIXES = (
    ".githubusercontent.com",
    ".huggingface.co",
    ".hf.co",
    ".hf-mirror.com",
)
_BLOCKED_HOST_SUFFIXES = (
    ".local",
    ".internal",
    ".localhost",
    ".lan",
    ".home",
    ".arpa",
)
_MIRROR_HOSTS = {
    (urllib.parse.urlsplit(base).hostname or "").lower()
    for base in GITHUB_MIRRORS
    if base
}

VOCODER_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "pc_nsf_hifigan",
        "name": "PC-NSF-HiFiGAN (OpenVPI 44.1kHz)",
        "author": "OpenVPI",
        "version": "2025.02",
        "size_bytes": 52760610,
        "license_summary": "MIT / OpenVPI 共享声码器",
        "homepage": "https://github.com/openvpi/vocoders",
        "download_url": "https://github.com/openvpi/vocoders/releases/download/pc-nsf-hifigan-44.1k-hop512-128bin-2025.02/pc_nsf_hifigan_44.1k_hop512_128bin_2025.02.oudep",
        "mirror_kind": "github",
        "kind": "vocoder",
    },
    {
        "id": "chiaki_vocoder",
        "name": "Chiaki Vocoder (Apache-2.0)",
        "author": "chiakich",
        "version": "2026.12.2",
        "size_bytes": 52743373,
        "license_summary": "Apache-2.0 备选声码器",
        "homepage": "https://github.com/chiakich/chiaki-vocoder",
        "download_url": "https://github.com/chiakich/chiaki-vocoder/releases/download/v2026.12.2/chiaki_vocoder_2026.12.2.oudep",
        "mirror_kind": "github",
        "kind": "vocoder",
    },
)

BUILTIN_SINGER_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "qixuan",
        "name": "绮萱 (Qixuan v2.7.0)",
        "author": "yqzhishen",
        "languages": ["zh", "ja", "en"],
        "primary_language": "zh",
        "voice_style": "清澈甜美少女音，普通话/日语/英语三语自然流畅",
        "size_bytes": 420707627,
        "version": "2.7.0",
        "license_summary": "开源声库，使用请署名作者并遵循发布页条款",
        "homepage": "https://github.com/yqzhishen/qixuan-diffsinger",
        "download_url": "https://github.com/yqzhishen/qixuan-diffsinger/releases/download/v2.7.0/Qixuan_v2.7.0_DiffSinger_OpenUtau.zip",
        "mirror_kind": "github",
        "requires_vocoder": True,
        "vocoder_id": DEFAULT_VOCODER_ID,
    },
    {
        "id": "alemon",
        "name": "Alemon (柠檬君 v3.5)",
        "author": "tuskinekinase",
        "languages": ["zh", "en", "ja"],
        "primary_language": "zh",
        "voice_style": "元气明快少年/中性声线，中英日三语通用",
        "size_bytes": 526275584,
        "version": "3.5",
        "license_summary": "开源声库，请遵循发布页署名与非商用说明",
        "homepage": "https://github.com/tuskinekinase/alemon_ds",
        "download_url": "https://github.com/tuskinekinase/alemon_ds/releases/download/v3.5/Alemon_CN.EN.JP_v3.5.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "chiaki",
        "name": "CHiAKi (千亚纪)",
        "author": "chiakic",
        "languages": ["ja", "zh", "en"],
        "primary_language": "ja",
        "voice_style": "柔和通透日系女声，日中英多语表现均衡",
        "size_bytes": 451352979,
        "version": "main",
        "license_summary": "开源声库，请遵循 HuggingFace 仓库署名与使用协议",
        "homepage": "https://huggingface.co/chiakic/chiaki-diffsinger",
        "download_url": "https://huggingface.co/chiakic/chiaki-diffsinger/resolve/main/Chiaki.zip",
        "mirror_kind": "huggingface",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "yining",
        "name": "苡柠 (YiNing)",
        "author": "oxygen-dioxide",
        "languages": ["zh"],
        "primary_language": "zh",
        "voice_style": "温润细腻中文流行女声，吐字清晰饱满",
        "size_bytes": 681049088,
        "version": "2024.05.15",
        "license_summary": "社区镜像分发，请遵循原作者署名与许可条款",
        "homepage": "https://github.com/oxygen-dioxide/Yining-DiffSinger-mirror",
        "download_url": "https://github.com/oxygen-dioxide/Yining-DiffSinger-mirror/releases/download/2024.05.15/yining-diffsinger-2024.05.15.zip",
        "mirror_kind": "github",
        "requires_vocoder": True,
        "vocoder_id": DEFAULT_VOCODER_ID,
    },
    {
        "id": "ria",
        "name": "Ria (狸安 v0.4)",
        "author": "RibosomeK",
        "languages": ["zh", "ja"],
        "primary_language": "zh",
        "voice_style": "磁性中低音女声，支持普通话/粤语/日语",
        "size_bytes": 431174451,
        "version": "0.4-tpse",
        "license_summary": "开源声库，请遵循发布页署名与使用协议",
        "homepage": "https://github.com/RibosomeK/RiaDiffSinger",
        "download_url": "https://github.com/RibosomeK/RiaDiffSinger/releases/download/v0.4-tpse/Ria-v0.4-tpse.zip",
        "mirror_kind": "github",
        "requires_vocoder": True,
        "vocoder_id": DEFAULT_VOCODER_ID,
    },
    {
        "id": "nishiren",
        "name": "Nishiren Gard (西蓮ガルド v2.1)",
        "author": "Gardanana",
        "languages": ["en", "ja", "zh"],
        "primary_language": "en",
        "voice_style": "厚实饱满男声，英日中三语张力突出",
        "size_bytes": 623799501,
        "version": "2.1",
        "license_summary": "开源声库，请遵循作者仓库署名与条款",
        "homepage": "https://github.com/Gardanana/Nishiren-AI-Diffsinger",
        "download_url": "https://github.com/Gardanana/Nishiren-AI-Diffsinger/releases/download/v2.1/Nishiren.Diffsinger.v2.1.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "tiger",
        "name": "TIGER v106",
        "author": "spicytigermeat",
        "languages": ["en", "ja"],
        "primary_language": "en",
        "voice_style": "高能量摇滚/流行英语与日语女声",
        "size_bytes": 555326669,
        "version": "v106",
        "license_summary": "开源声库，请遵循 spicytigermeat 发布条款",
        "homepage": "https://github.com/spicytigermeat/tiger_diffsinger",
        "download_url": "https://github.com/spicytigermeat/tiger_diffsinger/releases/download/v106/TIGER_DS_v106_PACK.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "canary",
        "name": "Canary v106",
        "author": "spicytigermeat",
        "languages": ["en", "ja"],
        "primary_language": "en",
        "voice_style": "清亮高音英语与日语流行声线",
        "size_bytes": 545153024,
        "version": "v106",
        "license_summary": "开源声库，请遵循 spicytigermeat 发布条款",
        "homepage": "https://github.com/spicytigermeat/canary_diffsinger",
        "download_url": "https://github.com/spicytigermeat/canary_diffsinger/releases/download/v106/Canary_DS_v106_PACK.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "pururu",
        "name": "Pururu (Team BRAPA)",
        "author": "Team-BRAPA",
        "languages": ["en", "ja", "zh"],
        "primary_language": "en",
        "voice_style": "轻快甜美英日中三语流行声线",
        "size_bytes": 353684685,
        "version": "v110",
        "license_summary": "Team BRAPA 开源声库，使用请署名",
        "homepage": "https://github.com/Team-BRAPA/diffsinger-models",
        "download_url": "https://github.com/Team-BRAPA/diffsinger-models/releases/download/i4/Pururu_DS_v110.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "kyoumishii",
        "name": "Kyoumishii (Team BRAPA)",
        "author": "Team-BRAPA",
        "languages": ["en", "ja", "zh"],
        "primary_language": "en",
        "voice_style": "柔和抒情英日中三语女声",
        "size_bytes": 361234432,
        "version": "v120",
        "license_summary": "Team BRAPA 开源声库，使用请署名",
        "homepage": "https://github.com/Team-BRAPA/diffsinger-models",
        "download_url": "https://github.com/Team-BRAPA/diffsinger-models/releases/download/i4/Kyoumishii_DS_v120.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "apollo",
        "name": "Apollo (Team BRAPA)",
        "author": "Team-BRAPA",
        "languages": ["en", "ja", "zh"],
        "primary_language": "en",
        "voice_style": "沉稳清朗英日中三语男声",
        "size_bytes": 299892736,
        "version": "v110",
        "license_summary": "Team BRAPA 开源声库，使用请署名",
        "homepage": "https://github.com/Team-BRAPA/diffsinger-models",
        "download_url": "https://github.com/Team-BRAPA/diffsinger-models/releases/download/i4/Apollo_DS_v110.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    # --- Team-BRAPA Iteration 04 (6 additional trilingual banks, bundled tgm_hifigan) ---
    {
        "id": "atena",
        "name": "Atena (Team BRAPA)",
        "author": "Team-BRAPA",
        "languages": ["en", "ja", "zh"],
        "primary_language": "en",
        "voice_style": "清亮灵动英日中三语女声（含常规与细腻双音色）",
        "size_bytes": 365410373,
        "version": "v100",
        "license_summary": "Team BRAPA 开源声库，使用请署名并遵循各声库 tou.txt 条款",
        "homepage": "https://github.com/Team-BRAPA/diffsinger-models",
        "download_url": "https://github.com/Team-BRAPA/diffsinger-models/releases/download/i4/Atena_DS_v100.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "evelyn",
        "name": "Evelyn (Team BRAPA)",
        "author": "Team-BRAPA",
        "languages": ["en", "ja", "zh"],
        "primary_language": "en",
        "voice_style": "柔美清澈英日中三语流行女声",
        "size_bytes": 288192276,
        "version": "v110",
        "license_summary": "Team BRAPA 开源声库，使用请署名并遵循各声库 tou.txt 条款",
        "homepage": "https://github.com/Team-BRAPA/diffsinger-models",
        "download_url": "https://github.com/Team-BRAPA/diffsinger-models/releases/download/i4/Evelyn_DS_v110.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "reo",
        "name": "Reo (Team BRAPA)",
        "author": "Team-BRAPA",
        "languages": ["en", "ja", "zh"],
        "primary_language": "en",
        "voice_style": "多音色摇滚/视觉系英日中三语男声（Normal/Vkei/Heavy/Shoegaze）",
        "size_bytes": 328108469,
        "version": "v120",
        "license_summary": "Team BRAPA 开源声库，使用请署名并遵循各声库 tou.txt 条款",
        "homepage": "https://github.com/Team-BRAPA/diffsinger-models",
        "download_url": "https://github.com/Team-BRAPA/diffsinger-models/releases/download/i4/Reo_DS_v120.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "umidaji",
        "name": "Umidaji (Team BRAPA)",
        "author": "Team-BRAPA",
        "languages": ["en", "ja", "zh"],
        "primary_language": "en",
        "voice_style": "多音色抒情英日中三语声线（Rainbow/Sun/Moon/Cloud）",
        "size_bytes": 363342409,
        "version": "v120",
        "license_summary": "Team BRAPA 开源声库，使用请署名并遵循各声库 tou.txt 条款",
        "homepage": "https://github.com/Team-BRAPA/diffsinger-models",
        "download_url": "https://github.com/Team-BRAPA/diffsinger-models/releases/download/i4/Umidaji_DS_v120.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "yohji",
        "name": "Yohji (Team BRAPA)",
        "author": "Team-BRAPA",
        "languages": ["en", "ja", "zh"],
        "primary_language": "en",
        "voice_style": "干脆利落英日中三语青年男声",
        "size_bytes": 289830260,
        "version": "v110",
        "license_summary": "Team BRAPA 开源声库，使用请署名并遵循各声库 tou.txt 条款",
        "homepage": "https://github.com/Team-BRAPA/diffsinger-models",
        "download_url": "https://github.com/Team-BRAPA/diffsinger-models/releases/download/i4/Yohji_DS_v110.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "yoko",
        "name": "Yoko / NIT070 (Team BRAPA)",
        "author": "Team-BRAPA",
        "languages": ["en", "ja", "zh"],
        "primary_language": "en",
        "voice_style": "通透明亮英日中三语流行女声",
        "size_bytes": 361266385,
        "version": "v100",
        "license_summary": "Team BRAPA 开源声库，使用请署名并遵循各声库 tou.txt 条款",
        "homepage": "https://github.com/Team-BRAPA/diffsinger-models",
        "download_url": "https://github.com/Team-BRAPA/diffsinger-models/releases/download/i4/Yoko_DS_v100.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    # --- Shisakune Demo (bundled nsf_hifigan) ---
    {
        "id": "shisakune_demo",
        "name": "试作音デモ (Shisakune Demo v4.5.1)",
        "author": "tuskinekinase",
        "languages": ["zh", "en", "ja"],
        "primary_language": "zh",
        "voice_style": "中英日三语全能声库，支持 Smooth/Solid/Symphonic 三音色与内置微调声码器",
        "size_bytes": 526448701,
        "version": "4.5.1",
        "license_summary": "开源声库，请遵循发布页署名与使用协议",
        "homepage": "https://github.com/tuskinekinase/shisakunedemo_ds",
        "download_url": "https://github.com/tuskinekinase/shisakunedemo_ds/releases/download/v4.5.1/Shisakune-Demo_CN.EN.JP_v4.5.1.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    # --- LIEE Immortal Idol (requires shared pc_nsf_hifigan) ---
    {
        "id": "liee",
        "name": "LIEE 理詠 (Immortal Idol MM2.8)",
        "author": "julieraptor",
        "languages": ["en", "ja", "zh"],
        "primary_language": "en",
        "voice_style": "低音微哑富磁性、高音柔美通透的宽音域中性流行声线（支持多语种）",
        "size_bytes": 609269753,
        "version": "MM2.8",
        "license_summary": "开源声库，使用请署名 julieraptor 并遵循压缩包内 Terms of Use",
        "homepage": "https://github.com/julieraptor/DIFFSINGER-LIEE-Immortal-Idol",
        "download_url": "https://github.com/julieraptor/DIFFSINGER-LIEE-Immortal-Idol/releases/download/MM2.8/Diffsinger.LIEE.Immortal.Idol.MM.2.8.JubiLIEE.2025.1.1.zip",
        "portrait_url": "https://raw.githubusercontent.com/julieraptor/DIFFSINGER-LIEE-Immortal-Idol/main/art/fullbody/LIEE_immortalIdol_2025.png",
        "mirror_kind": "github",
        "requires_vocoder": True,
        "vocoder_id": DEFAULT_VOCODER_ID,
    },
    # --- LUNAI Project (20 multilingual banks, bundled tgm_hifigan under configs/dsvocoder) ---
    {
        "id": "gahata_meiji",
        "name": "歌幡メイジ (Gahata Meiji v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "高人气力量感哥特女声，支持 standard/hunter/lilith/phantom 音色，多语通用",
        "size_bytes": 432066177,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Gahata_Meiji_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "aka_subaru",
        "name": "赤星河 (Aka Subaru v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "清朗饱满多语声线，支持 standard/soft/powerful 三音色",
        "size_bytes": 431982708,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Aka_Subaru_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "amaboshi_cipher",
        "name": "雨星サイファ (Amaboshi Cipher v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "张力与气声兼备的多语声线，支持 standard/strong/whisper/growl 音色",
        "size_bytes": 432141825,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Amaboshi_Cipher_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "karasu_yuutsukoe",
        "name": "湯鬱声からす (Karasu Yuutsukoe v160)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "沉郁冷峻暗黑系多语声线，支持 standard/core/defiant/grim 音色",
        "size_bytes": 330176421,
        "version": "v160",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Karasu_Yuutsukoe_v160.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "kuro_bousuku",
        "name": "黒昴宿 (Kuro Bousuku v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "深邃温润多语声线，支持 standard/soft/dark/warm 四音色",
        "size_bytes": 432560634,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Kuro_Bousuku_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "natsume_juli",
        "name": "夏目悠李 (Natsume Juli v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "清冷细腻多语声线，支持 standard/dark 双音色",
        "size_bytes": 431854496,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Natsume_Juli_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "ohne_kuno",
        "name": "大音クノ (Ohne Kuno v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "通透富有爆发力的多语声线，支持 standard/power/soft 三音色",
        "size_bytes": 433735298,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Ohne_Kuno_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "albus_korde",
        "name": "Albus Korde (LUNAI v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "戏剧张力多语声线，支持 standard/flos/acerbitas/ignis/growl 五音色",
        "size_bytes": 433184300,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Albus_Korde_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "allen_crow",
        "name": "Allen Crow (LUNAI v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "厚重与耳语兼具的多语声线，支持 standard/heavy/open/gentle/whisper 五音色",
        "size_bytes": 432198367,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Allen_Crow_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "denka_shaa",
        "name": "Denka Shaa (LUNAI v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "明亮清澈多语声线，支持 standard/soft 双音色",
        "size_bytes": 431983534,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Denka_Shaa_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "katyusha",
        "name": "Katyusha (LUNAI v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "柔和与力量兼具的多语女声，支持 standard/strong/delicate/lullaby 四音色",
        "size_bytes": 432332893,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Katyusha_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "keiro_revenant",
        "name": "Keiro Revenant (LUNAI v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "冷冽细腻多语声线，支持 standard/native/cold/fragile/mellow 五音色",
        "size_bytes": 433349930,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Keiro_Revenant_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "liam_thorne",
        "name": "Liam Thorne (LUNAI v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "深沉抒情多语男声，支持 standard/gentle/tired/deep/powerful 五音色",
        "size_bytes": 432479818,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Liam_Thorne_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "llane_crow",
        "name": "Llane Crow (LUNAI v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "优雅鲜明多语女声，支持 standard/lady/graceful/vivid/nasal 五音色",
        "size_bytes": 432220867,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Llane_Crow_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "m1nt0",
        "name": "M1NT0 (LUNAI v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "甜美与嘶吼反差多语声线，支持 standard/power/sweet/tired/growl 五音色",
        "size_bytes": 432791406,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/M1NT0_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "memoka_ater",
        "name": "Memoka Ater (LUNAI v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "深邃饱满多语声线，支持 standard/deep/powerful/tender/nasal 五音色",
        "size_bytes": 432614648,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Memoka_Ater_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "monone",
        "name": "Monone (LUNAI v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "假声与低沉兼具的多语中性声线，支持 standard/falsetto/locked/masculine/growl 五音色",
        "size_bytes": 432663846,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Monone_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "nero",
        "name": "Nero (LUNAI v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "气声抒情与扎实流行多语声线，支持 standard/airy/calm/ballad/solid 五音色",
        "size_bytes": 433235661,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Nero_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "nessie",
        "name": "Nessie (LUNAI v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "轻甜可爱多语声线，支持 standard/soft/cute 三音色",
        "size_bytes": 431973591,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/Nessie_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
    {
        "id": "saifa",
        "name": "SAiFA (LUNAI v170)",
        "author": "LUNAI Project",
        "languages": ["ja", "en", "zh"],
        "primary_language": "ja",
        "voice_style": "青春灵动多语声线，支持 standard/strong/youthful/cursive/soft 五音色",
        "size_bytes": 433991368,
        "version": "v170",
        "license_summary": "LUNAI Project 声库：非商用署名免费，商用需联系 lunaiproject@gmail.com 取得书面许可",
        "homepage": "https://github.com/lunaiproject/lunai_singers",
        "download_url": "https://github.com/lunaiproject/lunai_singers/releases/download/170/SAiFA_v170.zip",
        "mirror_kind": "github",
        "requires_vocoder": False,
        "vocoder_id": None,
    },
)


_STYLE_TEXT_TO_KEY: dict[str, str] = {}
_LICENSE_TEXT_TO_KEY: dict[str, str] = {}
for _msg_key, _translations in _VB_I18N_MESSAGES.items():
    if _msg_key.startswith("vb.style.") or _msg_key == "vb.local.voice_style":
        for _val in _translations.values():
            _clean_val = _val.strip()
            if _clean_val and _clean_val not in _STYLE_TEXT_TO_KEY:
                _STYLE_TEXT_TO_KEY[_clean_val] = _msg_key
    elif (
        _msg_key.startswith("vb.license.")
        or _msg_key.startswith("vb.vocoder.license.")
        or _msg_key == "vb.local.license_summary"
    ):
        for _val in _translations.values():
            _clean_val = _val.strip()
            if _clean_val and _clean_val not in _LICENSE_TEXT_TO_KEY:
                _LICENSE_TEXT_TO_KEY[_clean_val] = _msg_key

_LOCAL_AUTHOR_TEXTS: frozenset[str] = frozenset(
    val.strip() for val in _VB_I18N_MESSAGES.get("vb.local.author", {}).values() if val.strip()
)
_BUILTIN_SINGER_STYLE_KEYS: dict[str, str] = {
    item["id"]: f"vb.style.{item['id']}"
    for item in BUILTIN_SINGER_CATALOG
    if f"vb.style.{item['id']}" in _VB_I18N_MESSAGES
}
_BUILTIN_SINGER_LICENSE_KEYS: dict[str, str] = {
    item["id"]: _LICENSE_TEXT_TO_KEY[item["license_summary"]]
    for item in BUILTIN_SINGER_CATALOG
    if item["license_summary"] in _LICENSE_TEXT_TO_KEY
}
_BUILTIN_VOCODER_LICENSE_KEYS: dict[str, str] = {
    item["id"]: f"vb.vocoder.license.{item['id']}"
    for item in VOCODER_CATALOG
    if f"vb.vocoder.license.{item['id']}" in _VB_I18N_MESSAGES
}


def _extract_optional_i18n_map(raw: Any) -> Optional[dict[str, str]]:
    if not isinstance(raw, dict):
        return None
    out: dict[str, str] = {}
    for k, v in raw.items():
        if isinstance(k, str) and isinstance(v, str):
            ck = k.strip().lower()
            cv = v.strip()
            if ck in ("zh", "ja", "en") and cv:
                out[ck] = cv[:240]
    return out or None


def _pick_inline_i18n(raw_map: Any, lang: str) -> Optional[str]:
    if not isinstance(raw_map, dict):
        return None
    for cand in (lang, "zh", "en"):
        val = raw_map.get(cand)
        if isinstance(val, str) and val.strip():
            return val.strip()[:240]
    return None


def _localize_voice_style(
    bank_id: str,
    raw_text: str,
    *,
    is_local: bool = False,
    i18n_map: Any = None,
) -> str:
    lang = get_current_lang()
    inline = _pick_inline_i18n(i18n_map, lang)
    if inline:
        return inline
    clean = (raw_text or "").strip()
    builtin_key = _BUILTIN_SINGER_STYLE_KEYS.get(bank_id)
    if not clean:
        if builtin_key:
            return t(builtin_key, lang=lang)
        return t("vb.local.voice_style", lang=lang) if is_local else ""
    if builtin_key and clean in _VB_I18N_MESSAGES.get(builtin_key, {}).values():
        return t(builtin_key, lang=lang)
    matched_key = _STYLE_TEXT_TO_KEY.get(clean)
    if matched_key:
        return t(matched_key, lang=lang)
    return clean


def _localize_license_summary(
    bank_id: str,
    raw_text: str,
    *,
    kind: str = "singer",
    is_local: bool = False,
    i18n_map: Any = None,
) -> str:
    lang = get_current_lang()
    inline = _pick_inline_i18n(i18n_map, lang)
    if inline:
        return inline
    clean = (raw_text or "").strip()
    builtin_map = _BUILTIN_VOCODER_LICENSE_KEYS if kind == "vocoder" else _BUILTIN_SINGER_LICENSE_KEYS
    builtin_key = builtin_map.get(bank_id)
    if not clean:
        if builtin_key:
            return t(builtin_key, lang=lang)
        return t("vb.local.license_summary", lang=lang) if is_local else ""
    if builtin_key and clean in _VB_I18N_MESSAGES.get(builtin_key, {}).values():
        return t(builtin_key, lang=lang)
    matched_key = _LICENSE_TEXT_TO_KEY.get(clean)
    if matched_key:
        return t(matched_key, lang=lang)
    return clean


def validate_bank_id(bank_id: str) -> str:
    """Strictly validate a voicebank or vocoder identifier against the safe whitelist."""
    if not isinstance(bank_id, str) or not BANK_ID_RE.fullmatch(bank_id):
        raise ValueError(t("vb.error.invalid_bank_id"))
    return bank_id


def normalize_lang_code(raw: str) -> Optional[str]:
    low = (raw or "").strip().lower()
    if not low:
        return None
    if low in ("zh", "zh-cn", "zh-tw", "cn", "chn", "cmn", "mandarin", "chinese", "yue", "cantonese"):
        return "zh"
    if low in ("ja", "jp", "jpn", "japanese"):
        return "ja"
    if low in ("en", "en-us", "en-gb", "eng", "english"):
        return "en"
    return None


def _is_canonical_origin_host(host: str) -> bool:
    """Only allow canonical upstream release origins (never proxy mirrors)."""
    low = host.lower().rstrip(".")
    if low in _TRUSTED_ORIGIN_HOSTS:
        return True
    return any(low.endswith(sfx) for sfx in _TRUSTED_ORIGIN_SUFFIXES)


def _is_trusted_origin_host(host: str) -> bool:
    low = host.lower().rstrip(".")
    if _is_canonical_origin_host(low) or low in _MIRROR_HOSTS:
        return True
    return False


def _assert_safe_local_file(path: Path) -> None:
    """Verify a user-supplied local voicebank archive is a plain non-symlink regular file."""
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or _is_reparse_or_symlink(path):
        raise ValueError(t("vb.error.symlink_file_rejected"))
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(t("vb.error.invalid_local_file"))


def _assert_safe_local_dir(path: Path) -> None:
    """Verify a user-supplied local voicebank folder is a plain non-symlink directory."""
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or _is_reparse_or_symlink(path):
        raise ValueError(t("vb.error.symlink_dir_rejected"))
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError(t("vb.error.invalid_local_dir"))


def validate_public_download_url(
    url: str,
    *,
    allow_any_public_cdn: bool = False,
) -> urllib.parse.SplitResult:
    """Validate an HTTPS download URL and block private/loopback/LAN SSRF targets."""
    if not isinstance(url, str) or not url.strip() or len(url) > 2048:
        raise ValueError(t("vb.error.invalid_download_url"))
    parsed = urllib.parse.urlsplit(url.strip())
    if parsed.scheme != "https":
        raise ValueError(t("vb.error.https_only"))
    if parsed.username or parsed.password:
        raise ValueError(t("vb.error.url_credentials_forbidden"))
    if parsed.port not in (None, 443):
        raise ValueError(t("vb.error.port_443_only"))
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or len(host) > 253:
        raise ValueError(t("vb.error.invalid_download_host"))
    if host == "localhost" or any(host.endswith(sfx) for sfx in _BLOCKED_HOST_SUFFIXES):
        raise ValueError(t("vb.error.local_host_blocked"))

    # Reject literal non-public IP addresses immediately before DNS resolution
    try:
        is_pub = _is_public_ip(host)
    except ValueError:
        is_pub = None
    if is_pub is False:
        raise ValueError(t("vb.error.private_ip_blocked"))

    if not allow_any_public_cdn and not _is_trusted_origin_host(host):
        raise ValueError(t("vb.error.untrusted_host", host=host))

    # Resolve host and verify every address is globally routable (anti-SSRF)
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(t("vb.error.dns_resolve_failed", host=host)) from exc
    if not addresses or any(not _is_public_ip(item[4][0]) for item in addresses):
        raise ValueError(t("vb.error.non_public_ip_blocked", host=host))
    return parsed


class _VoicebankRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Allow HTTPS 3xx redirects to public CDN targets only, validating every hop."""

    max_redirections = 8

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        validate_public_download_url(newurl, allow_any_public_cdn=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_public_https(
    url: str,
    *,
    timeout: float = STREAM_TIMEOUT_SEC,
    allow_any_public_cdn: bool = False,
):
    validate_public_download_url(url, allow_any_public_cdn=allow_any_public_cdn)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"Utatan/{get_version()}",
            "Accept-Encoding": "identity",
        },
    )
    handlers: list[Any] = [_VoicebankRedirectHandler()]
    if not urllib.request.getproxies():
        handlers.append(_PublicHTTPSHandler())
    opener = urllib.request.build_opener(*handlers)
    resp = opener.open(req, timeout=timeout)
    if getattr(resp, "status", 200) != 200:
        resp.close()
        raise ValueError(t("vb.error.http_status", status=getattr(resp, "status", "unknown")))
    return resp


def build_candidate_urls(
    download_url: str,
    mirror_kind: str = "github",
    use_mirrors: bool = True,
) -> list[str]:
    """Build ordered candidate URLs with direct source first and mirror fallback pool."""
    urls = [download_url]
    if not use_mirrors:
        return urls
    if mirror_kind == "huggingface":
        if download_url.startswith("https://huggingface.co/"):
            urls.append(HF_MIRROR_PREFIX + download_url[len("https://huggingface.co/") :])
    elif mirror_kind == "github":
        for prefix in GITHUB_MIRRORS:
            clean = prefix.rstrip("/")
            urls.append(f"{clean}/{download_url}")
    return urls


def _validate_zip_member_relpath(orig_name: str) -> str:
    """Validate and normalize a ZIP member path to strictly prevent Zip Slip and invalid names."""
    if not orig_name or orig_name.startswith(("/", "\\")):
        raise ValueError(t("vb.error.zip_absolute_path"))
    if ":" in orig_name or "\x00" in orig_name:
        raise ValueError(t("vb.error.zip_invalid_drive_or_nul"))
    normalized = orig_name.replace("\\", "/")
    parts = normalized.split("/")
    clean_parts: list[str] = []
    for part in parts:
        if part in ("", ".", ".."):
            raise ValueError(t("vb.error.zip_path_traversal", name=orig_name))
        if part.endswith((".", " ")) or any(ord(ch) < 32 for ch in part):
            raise ValueError(t("vb.error.zip_invalid_filename", name=orig_name))
        if _WINDOWS_RESERVED_RE.match(part):
            raise ValueError(t("vb.error.zip_reserved_name", name=orig_name))
        clean_parts.append(part)
    rel = "/".join(clean_parts)
    if len(rel) > 240:
        raise ValueError(t("vb.error.zip_path_too_long"))
    return rel


def safe_extract_zip(
    zip_path: Path,
    dest_dir: Path,
    *,
    cancel_ev: Optional[threading.Event] = None,
    max_bytes: int = MAX_EXTRACTED_BYTES,
    max_entries: int = MAX_ZIP_ENTRIES,
) -> tuple[int, int]:
    """Extract a ZIP/OUDEP archive safely with Zip Slip, symlink, encryption, and bomb checks.

    Returns (extracted_bytes, entry_count).
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    _assert_private_path(dest_dir, expect_dir=True)
    dest_root = dest_dir.resolve()

    extracted_bytes = 0
    entry_count = 0

    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if cancel_ev is not None and cancel_ev.is_set():
                raise InterruptedError(t("vb.error.download_cancelled"))
            if info.is_dir():
                continue
            if info.flag_bits & 0x1:
                raise ValueError(t("vb.error.zip_encrypted_unsupported"))
            mode = info.external_attr >> 16
            fmt = stat.S_IFMT(mode)
            if fmt not in (0, stat.S_IFREG):
                raise ValueError(t("vb.error.zip_symlink_entry"))
            if info.external_attr & 0x400:
                raise ValueError(t("vb.error.zip_reparse_entry"))

            rel = _validate_zip_member_relpath(info.filename)
            entry_count += 1
            if entry_count > max_entries:
                raise ValueError(t("vb.error.zip_entry_count_limit"))
            if info.file_size > max_bytes:
                raise ValueError(t("vb.error.zip_entry_size_limit"))

            target = (dest_dir / rel).resolve()
            try:
                target.relative_to(dest_root)
            except ValueError as exc:
                raise ValueError(t("vb.error.zip_path_escape")) from exc

            target.parent.mkdir(parents=True, exist_ok=True)
            # Verify no intermediate directory became a symlink/reparse point
            cur = target.parent
            while cur != dest_root and cur != cur.parent:
                if _is_reparse_or_symlink(cur):
                    raise ValueError(t("vb.error.extract_symlink_dir"))
                cur = cur.parent

            with zf.open(info, "r") as src, target.open("wb") as out:
                while True:
                    if cancel_ev is not None and cancel_ev.is_set():
                        raise InterruptedError(t("vb.error.download_cancelled"))
                    chunk = src.read(256 * 1024)
                    if not chunk:
                        break
                    extracted_bytes += len(chunk)
                    if extracted_bytes > max_bytes:
                        raise ValueError(t("vb.error.zip_extracted_size_limit"))
                    out.write(chunk)

    return extracted_bytes, entry_count


def _safe_walk_no_symlinks(root: Path) -> list[Path]:
    """Collect all regular files under root while rejecting symlinks/reparse points."""
    root_resolved = root.resolve()
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root_resolved, followlinks=False):
        cur_dir = Path(dirpath)
        if _is_reparse_or_symlink(cur_dir):
            raise ValueError(t("vb.error.bank_dir_symlink"))
        # Ignore macOS resource fork metadata folders
        dirnames[:] = [d for d in dirnames if d != "__MACOSX"]
        for d in dirnames:
            sub = cur_dir / d
            if _is_reparse_or_symlink(sub):
                raise ValueError(t("vb.error.bank_subdir_symlink"))
        for fn in filenames:
            if fn.startswith("._"):
                continue
            fpath = cur_dir / fn
            if _is_reparse_or_symlink(fpath):
                raise ValueError(t("vb.error.bank_file_symlink"))
            files.append(fpath)
    return files


def _dir_has_onnx(directory: Path, max_depth: int = 2) -> bool:
    base_depth = len(directory.parts)
    for dirpath, dirnames, filenames in os.walk(directory, followlinks=False):
        cur = Path(dirpath)
        if _is_reparse_or_symlink(cur):
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if d != "__MACOSX"]
        if len(cur.parts) - base_depth > max_depth:
            dirnames[:] = []
            continue
        if any(fn.lower().endswith(".onnx") for fn in filenames):
            return True
    return False


def _is_singer_root(directory: Path) -> bool:
    if not directory.is_dir() or _is_reparse_or_symlink(directory):
        return False
    has_dsconfig = (
        (directory / "dsconfig.yaml").is_file()
        or (directory / "dsmain" / "dsconfig.yaml").is_file()
        or (directory / "configs" / "dsconfig.yaml").is_file()
    )
    has_character = (directory / "character.yaml").is_file() or (directory / "character.txt").is_file()
    has_acoustic = (
        (directory / "acoustic.onnx").is_file()
        or (directory / "dsmain" / "acoustic.onnx").is_file()
        or (directory / "model.onnx").is_file()
    )
    if has_dsconfig and _dir_has_onnx(directory, max_depth=2):
        return True
    if has_character and has_dsconfig:
        return True
    if has_character and has_acoustic:
        return True
    return False


def _locate_voicebank_root(search_root: Path) -> Optional[Path]:
    """Locate the shallowest directory containing a valid DiffSinger voicebank."""
    if _is_singer_root(search_root):
        return search_root
    candidates: list[tuple[int, int, Path]] = []
    base_depth = len(search_root.parts)
    for dirpath, dirnames, _ in os.walk(search_root, followlinks=False):
        cur = Path(dirpath)
        if _is_reparse_or_symlink(cur):
            dirnames[:] = []
            continue
        dirnames[:] = sorted(d for d in dirnames if d != "__MACOSX")
        depth = len(cur.parts) - base_depth
        if depth > 4:
            dirnames[:] = []
            continue
        if _is_singer_root(cur):
            # Prefer directories that have both character.yaml/txt and dsconfig.yaml (outer singer folder)
            has_char = 0 if ((cur / "character.yaml").is_file() or (cur / "character.txt").is_file()) else 1
            candidates.append((depth, has_char, cur))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1], str(item[2]).lower()))
    return candidates[0][2]


def _locate_vocoder_root(search_root: Path) -> Optional[Path]:
    """Locate the shallowest directory containing a vocoder ONNX model (e.g. pc_nsf_hifigan)."""
    candidates: list[tuple[int, int, Path]] = []
    base_depth = len(search_root.parts)
    for dirpath, dirnames, filenames in os.walk(search_root, followlinks=False):
        cur = Path(dirpath)
        if _is_reparse_or_symlink(cur):
            dirnames[:] = []
            continue
        dirnames[:] = sorted(d for d in dirnames if d != "__MACOSX")
        depth = len(cur.parts) - base_depth
        if depth > 4:
            dirnames[:] = []
            continue
        low_names = {fn.lower() for fn in filenames}
        has_onnx = any(fn.endswith(".onnx") for fn in low_names)
        if not has_onnx:
            continue
        has_yaml = 0 if ("vocoder.yaml" in low_names or "config.yaml" in low_names) else 1
        candidates.append((has_yaml, depth, cur))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1], str(item[2]).lower()))
    return candidates[0][2]


def _extract_archive_with_nesting(
    archive_path: Path,
    stage_dir: Path,
    *,
    kind: str,
    cancel_ev: Optional[threading.Event] = None,
    max_bytes: int = MAX_EXTRACTED_BYTES,
    max_entries: int = MAX_ZIP_ENTRIES,
    max_nested_archives: int = MAX_NESTED_ARCHIVES,
) -> Path:
    """Safely extract an archive and automatically unpack nested PACK.zip/.oudep archives."""
    locator = _locate_vocoder_root if kind == "vocoder" else _locate_voicebank_root
    remaining_bytes = max_bytes
    remaining_entries = max_entries
    unpacked_archives = 0

    def _unpack_level(src_zip: Path, out_dir: Path, depth: int) -> Optional[Path]:
        nonlocal remaining_bytes, remaining_entries, unpacked_archives
        used_bytes, used_entries = safe_extract_zip(
            src_zip,
            out_dir,
            cancel_ev=cancel_ev,
            max_bytes=remaining_bytes,
            max_entries=remaining_entries,
        )
        remaining_bytes = max(0, remaining_bytes - used_bytes)
        remaining_entries = max(0, remaining_entries - used_entries)
        found = locator(out_dir)
        if found is not None:
            return found
        if depth >= MAX_NESTED_ZIP_DEPTH:
            return None

        nested_archives: list[Path] = []
        for fpath in _safe_walk_no_symlinks(out_dir):
            if fpath.suffix.lower() in (".zip", ".oudep"):
                nested_archives.append(fpath)
        # Prefer larger nested archives first (real voicebank zips vs tiny readme/vocoder zips)
        nested_archives.sort(key=lambda p: p.stat().st_size, reverse=True)

        for inner in nested_archives:
            if cancel_ev is not None and cancel_ev.is_set():
                raise InterruptedError(t("vb.error.download_cancelled"))
            if unpacked_archives >= max_nested_archives:
                raise ValueError(t("vb.error.nested_zip_limit"))
            unpacked_archives += 1
            sub_out = stage_dir / f"nested_d{depth + 1}_{unpacked_archives}"
            try:
                inner_found = _unpack_level(inner, sub_out, depth + 1)
                if inner_found is not None:
                    return inner_found
            except zipfile.BadZipFile:
                continue
        return None

    level0 = stage_dir / "level0"
    found_root = _unpack_level(archive_path, level0, 0)
    if found_root is None:
        if kind == "vocoder":
            raise ValueError(t("vb.error.zip_missing_vocoder_onnx"))
        raise ValueError(t("vb.error.zip_missing_bank_structure"))
    return found_root


def _read_text_bounded(path: Path, max_bytes: int = MAX_TEXT_META_BYTES) -> Optional[str]:
    if not path.is_file() or _is_reparse_or_symlink(path):
        return None
    try:
        if path.stat().st_size > max_bytes:
            return None
        with path.open("rb") as fh:
            raw = fh.read(max_bytes + 1)
        if len(raw) > max_bytes:
            return None
        return raw.decode("utf-8", errors="replace")
    except OSError:
        return None


def _read_yaml_safe(path: Path) -> Any:
    text = _read_text_bounded(path, max_bytes=MAX_YAML_BYTES)
    if text is None:
        return None
    try:
        return yaml.load(text, Loader=_NoAliasSafeLoader)
    except _YamlAliasError:
        raise
    except Exception:
        return None


def _read_character_meta(bank_dir: Path) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Read (name, author, default_phonemizer) from character.yaml or character.txt."""
    name: Optional[str] = None
    author: Optional[str] = None
    phonemizer: Optional[str] = None
    bank_resolved = bank_dir.resolve()

    for rel_cy in ("character.yaml", "configs/character.yaml"):
        cy_path = _resolve_safe_file_inside(bank_resolved, rel_cy, bank_resolved)
        if cy_path is None:
            continue
        cy = _read_yaml_safe(cy_path)
        if isinstance(cy, dict):
            if not name and isinstance(cy.get("name"), str) and cy["name"].strip():
                name = cy["name"].strip()
            if not author and isinstance(cy.get("author"), str) and cy["author"].strip():
                author = cy["author"].strip()
            if not phonemizer and isinstance(cy.get("default_phonemizer"), str) and cy["default_phonemizer"].strip():
                phonemizer = cy["default_phonemizer"].strip()

    for rel_ct in ("character.txt", "configs/character.txt"):
        ct_path = _resolve_safe_file_inside(bank_resolved, rel_ct, bank_resolved)
        if ct_path is None:
            continue
        raw = ct_path.read_bytes()[:65536]
        text = None
        for enc in ("utf-8-sig", "utf-8", "cp932", "gbk"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text:
            for line in text.splitlines():
                if "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip().lower()
                v = v.strip()
                if not v:
                    continue
                if k == "name" and not name:
                    name = v
                elif k == "author" and not author:
                    author = v

    return name, author, phonemizer


_PORTRAIT_EXT_MIME: dict[str, str] = {
    ".png": "image/png",
    ".webp": "image/webp",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".bmp": "image/bmp",
}
_MIME_TO_PORTRAIT_EXT: dict[str, str] = {
    "image/png": ".png",
    "image/webp": ".webp",
    "image/jpeg": ".jpg",
    "image/bmp": ".bmp",
}
_PORTRAIT_CACHE_PREFIX = ".utatan-portrait"
_PORTRAIT_KEYWORDS = frozenset(
    {
        "portrait",
        "lihui",
        "tatie",
        "stand",
        "standing",
        "fullbody",
        "full",
        "bust",
        "立绘",
        "立ち絵",
    }
)
_ICON_EXACT_TOKENS = frozenset(
    {
        "icon",
        "ico",
        "head",
        "avatar",
        "thumb",
        "thumbnail",
        "favicon",
        "badge",
        "cursor",
        "logo",
        "overlay",
        "watermark",
        "banner",
        "256x256",
        "128x128",
        "100x100",
        "200",
        "mini",
        "chibi",
        "reference",
        "ref",
        "card",
    }
)
_ICON_SUBSTRINGS = ("icon", "avatar", "head", "thumb", "logo", "256x256", "128x128", "100x100", "watermark", "overlay")
_GENERIC_SPEAKER_NAMES = frozenset({"standard", "default", "normal", "main", "base", "voice", "01", "1"})
_NAME_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff\u3040-\u30ff\u3400-\u4dbf]+")
_SPEAKER_INDEX_PREFIX_RE = re.compile(r"^\d+\s*[:：\-_\.]\s*(.+)$")


def detect_image_mime(header: bytes) -> Optional[str]:
    """Identify image MIME type strictly from binary magic header bytes."""
    if not isinstance(header, (bytes, bytearray)) or len(header) < 2:
        return None
    if len(header) >= 8 and header[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"
    if len(header) >= 3 and header[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if header[:2] == b"BM":
        return "image/bmp"
    return None


def _probe_image_dimensions(header: bytes, mime: str) -> tuple[int, int]:
    """Best-effort fast dimension probe from the first 32 header bytes for heuristic ranking."""
    try:
        if mime == "image/png" and len(header) >= 24 and header[12:16] == b"IHDR":
            w, h = struct.unpack(">II", header[16:24])
            return int(w), int(h)
        if mime == "image/bmp" and len(header) >= 26:
            w, h = struct.unpack("<ii", header[18:26])
            return max(0, int(w)), abs(int(h))
        if mime == "image/webp" and len(header) >= 30:
            chunk = header[12:16]
            if chunk == b"VP8X":
                w = 1 + int.from_bytes(header[24:27], "little")
                h = 1 + int.from_bytes(header[27:30], "little")
                return w, h
            if chunk == b"VP8 " and header[23:26] == b"\x9d\x01\x2a":
                w, h = struct.unpack("<HH", header[26:30])
                return int(w & 0x3FFF), int(h & 0x3FFF)
            if chunk == b"VP8L" and header[20] == 0x2F:
                bits = int.from_bytes(header[21:25], "little")
                return int((bits & 0x3FFF) + 1), int(((bits >> 14) & 0x3FFF) + 1)
    except Exception:
        pass
    return 0, 0


def _clamp_portrait_opacity(raw: Any) -> Optional[float]:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        val = float(str(raw).strip()) if isinstance(raw, str) else float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(val):
        return None
    return round(max(0.1, min(1.0, val)), 4)


def _parse_portrait_height(raw: Any) -> tuple[bool, Optional[int]]:
    """Parse portrait_height; returns (was_present_and_valid, positive_int_or_None)."""
    if isinstance(raw, bool) or raw is None:
        return False, None
    try:
        val = float(str(raw).strip()) if isinstance(raw, str) else float(raw)
    except (TypeError, ValueError):
        return False, None
    if not math.isfinite(val):
        return False, None
    ival = int(round(val))
    if ival <= 0:
        return True, None
    return True, min(ival, 10000)


def _clean_rel_meta_path(raw: Any) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        s = s[1:-1].strip()
    return s or None


def _verify_contained_portrait_path(path: Path, boundary_root: Path) -> Optional[tuple[Path, os.stat_result]]:
    """Verify path is a plain regular file <= 16 MiB strictly inside boundary_root with zero symlink hops."""
    if not os.path.lexists(boundary_root) or _is_reparse_or_symlink(boundary_root):
        return None
    try:
        b_st = boundary_root.lstat()
        if not stat.S_ISDIR(b_st.st_mode):
            return None
    except OSError:
        return None
    if not os.path.lexists(path) or _is_reparse_or_symlink(path):
        return None

    boundary_resolved = boundary_root.resolve()
    try:
        cand = path.resolve()
        rel = cand.relative_to(boundary_resolved)
    except (ValueError, OSError):
        return None

    if not rel.parts:
        return None

    cur = boundary_resolved
    for part in rel.parts:
        cur = cur / part
        if not os.path.lexists(cur) or _is_reparse_or_symlink(cur):
            return None

    try:
        st = cand.lstat()
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode) or _is_reparse_or_symlink(cand):
        return None
    if st.st_size < 12 or st.st_size > MAX_PORTRAIT_BYTES:
        return None
    return cand, st


def validate_portrait_file_quick(
    path: Path,
    boundary_root: Path,
) -> Optional[tuple[Path, str, int, int, tuple[int, int]]]:
    """Validate portrait path containment, extension, size, and magic header (reads only first 32 bytes)."""
    ext = path.suffix.lower()
    expected_mime = _PORTRAIT_EXT_MIME.get(ext)
    if expected_mime is None:
        return None
    verified = _verify_contained_portrait_path(path, boundary_root)
    if verified is None:
        return None
    cand, st = verified
    try:
        with cand.open("rb") as fh:
            head = fh.read(32)
    except OSError:
        return None
    if detect_image_mime(head) != expected_mime:
        return None
    dims = _probe_image_dimensions(head, expected_mime)
    return cand, expected_mime, st.st_mtime_ns, st.st_size, dims


def read_safe_portrait_file(path: Path, boundary_root: Path) -> Optional[tuple[bytes, str, int]]:
    """Safely read a validated portrait image <= 16 MiB strictly inside boundary_root."""
    ext = path.suffix.lower()
    expected_mime = _PORTRAIT_EXT_MIME.get(ext)
    if expected_mime is None:
        return None
    verified = _verify_contained_portrait_path(path, boundary_root)
    if verified is None:
        return None
    cand, st = verified
    try:
        with cand.open("rb") as fh:
            raw = fh.read(MAX_PORTRAIT_BYTES + 1)
    except OSError:
        return None
    if len(raw) < 12 or len(raw) > MAX_PORTRAIT_BYTES:
        return None
    if detect_image_mime(raw[:16]) != expected_mime:
        return None
    return raw, expected_mime, st.st_mtime_ns


def _is_icon_like_name(rel_parts: tuple[str, ...]) -> bool:
    stem = Path(rel_parts[-1]).stem.lower()
    if any(sub in stem for sub in _ICON_SUBSTRINGS):
        return True
    tokens = set(_NAME_TOKEN_RE.findall(stem))
    if tokens & _ICON_EXACT_TOKENS:
        return True
    for parent in rel_parts[:-1]:
        ptoks = set(_NAME_TOKEN_RE.findall(parent.lower()))
        if ptoks & {"icon", "icons", "avatar", "avatars", "logo", "logos", "ref", "refs", "references"}:
            return True
    return False


def _is_portrait_keyword_name(rel_parts: tuple[str, ...]) -> bool:
    if _is_icon_like_name(rel_parts):
        return False
    stem = Path(rel_parts[-1]).stem.lower()
    if any(kw in stem for kw in _PORTRAIT_KEYWORDS):
        return True
    tokens = set(_NAME_TOKEN_RE.findall(stem))
    return bool(tokens & _PORTRAIT_KEYWORDS)


def _read_character_portrait_fields(
    bank_resolved: Path,
) -> tuple[
    Optional[tuple[Path, str, int, int, tuple[int, int]]],
    Optional[tuple[Path, str, int, int, tuple[int, int]]],
    float,
    Optional[int],
]:
    """Read OpenUtau portrait/portrait_opacity/portrait_height/image from character.yaml & character.txt."""
    declared_portrait: Optional[tuple[Path, str, int, int, tuple[int, int]]] = None
    declared_avatar: Optional[tuple[Path, str, int, int, tuple[int, int]]] = None
    opacity: Optional[float] = None
    height_set = False
    portrait_height: Optional[int] = None

    def _try_image_rel(base_dir: Path, raw_rel: Any) -> Optional[tuple[Path, str, int, int, tuple[int, int]]]:
        rel_str = _clean_rel_meta_path(raw_rel)
        if not rel_str:
            return None
        resolved = _resolve_safe_file_inside(base_dir, rel_str, bank_resolved)
        if resolved is None:
            return None
        return validate_portrait_file_quick(resolved, bank_resolved)

    for rel_cy in ("character.yaml", "configs/character.yaml"):
        cy_path = _resolve_safe_file_inside(bank_resolved, rel_cy, bank_resolved)
        if cy_path is None:
            continue
        try:
            cy = _read_yaml_safe(cy_path)
        except (_YamlAliasError, ValueError, OSError):
            cy = None
        if not isinstance(cy, dict):
            continue
        if declared_portrait is None and "portrait" in cy:
            declared_portrait = _try_image_rel(cy_path.parent, cy.get("portrait"))
        if declared_avatar is None and "image" in cy:
            declared_avatar = _try_image_rel(cy_path.parent, cy.get("image"))
        if opacity is None and "portrait_opacity" in cy:
            opacity = _clamp_portrait_opacity(cy.get("portrait_opacity"))
        if not height_set and "portrait_height" in cy:
            ok_h, parsed_h = _parse_portrait_height(cy.get("portrait_height"))
            if ok_h:
                height_set = True
                portrait_height = parsed_h

    for rel_ct in ("character.txt", "configs/character.txt"):
        ct_path = _resolve_safe_file_inside(bank_resolved, rel_ct, bank_resolved)
        if ct_path is None:
            continue
        try:
            raw = ct_path.read_bytes()[:65536]
        except OSError:
            continue
        text = None
        for enc in ("utf-8-sig", "utf-8", "cp932", "shift_jis", "gbk", "latin1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if not text:
            continue
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            k, v = stripped.split("=", 1)
            k = k.strip().lower()
            v = v.strip()
            if not v:
                continue
            if k == "portrait" and declared_portrait is None:
                declared_portrait = _try_image_rel(ct_path.parent, v)
            elif k == "image" and declared_avatar is None:
                declared_avatar = _try_image_rel(ct_path.parent, v)
            elif k == "portrait_opacity" and opacity is None:
                opacity = _clamp_portrait_opacity(v)
            elif k == "portrait_height" and not height_set:
                ok_h, parsed_h = _parse_portrait_height(v)
                if ok_h:
                    height_set = True
                    portrait_height = parsed_h

    return (
        declared_portrait,
        declared_avatar,
        opacity if opacity is not None else DEFAULT_PORTRAIT_OPACITY,
        portrait_height,
    )


def _find_cached_remote_portrait(
    bank_resolved: Path,
) -> Optional[tuple[Path, str, int, int, tuple[int, int]]]:
    for ext in (".png", ".webp", ".jpg", ".jpeg", ".bmp"):
        cand = bank_resolved / f"{_PORTRAIT_CACHE_PREFIX}{ext}"
        if os.path.lexists(cand):
            info = validate_portrait_file_quick(cand, bank_resolved)
            if info is not None:
                return info
    return None


def _enumerate_bank_portrait_images(
    bank_resolved: Path,
    *,
    max_depth: int = 3,
    max_files: int = 300,
) -> list[tuple[Path, tuple[str, ...], str, int, int, tuple[int, int]]]:
    """Safely enumerate non-hidden regular portrait-format images inside bank_resolved."""
    found: list[tuple[Path, tuple[str, ...], str, int, int, tuple[int, int]]] = []
    base_depth = len(bank_resolved.parts)
    seen = 0
    for dirpath, dirnames, filenames in os.walk(bank_resolved, followlinks=False):
        cur_dir = Path(dirpath)
        if _is_reparse_or_symlink(cur_dir):
            dirnames[:] = []
            continue
        depth = len(cur_dir.parts) - base_depth
        if depth > max_depth:
            dirnames[:] = []
            continue
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d != "__MACOSX" and not d.startswith(".") and not _is_reparse_or_symlink(cur_dir / d)
        )
        for fn in sorted(filenames):
            if fn.startswith("."):
                continue
            ext = Path(fn).suffix.lower()
            if ext not in _PORTRAIT_EXT_MIME:
                continue
            seen += 1
            if seen > max_files:
                return found
            fpath = cur_dir / fn
            quick = validate_portrait_file_quick(fpath, bank_resolved)
            if quick is None:
                continue
            cand, mime, mtime_ns, size, dims = quick
            try:
                rel_parts = cand.relative_to(bank_resolved).parts
            except ValueError:
                continue
            found.append((cand, rel_parts, mime, mtime_ns, size, dims))
    return found


def _find_heuristic_portrait(
    bank_resolved: Path,
    avatar_path: Optional[Path],
    images: Optional[list[tuple[Path, tuple[str, ...], str, int, int, tuple[int, int]]]] = None,
) -> Optional[tuple[Path, str, int, int, tuple[int, int]]]:
    """Heuristically pick a standalone portrait image inside bank_resolved (excluding small icons/avatars)."""
    items = images if images is not None else _enumerate_bank_portrait_images(bank_resolved)
    tier_keyword: list[tuple[int, int, str, tuple[Path, str, int, int, tuple[int, int]]]] = []
    tier_large: list[tuple[int, int, str, tuple[Path, str, int, int, tuple[int, int]]]] = []

    for cand, rel_parts, mime, mtime_ns, size, dims in items:
        if avatar_path is not None and cand == avatar_path:
            continue
        if _is_icon_like_name(rel_parts):
            continue
        depth = len(rel_parts) - 1
        rel_key = "/".join(rel_parts).lower()
        info = (cand, mime, mtime_ns, size, dims)
        if _is_portrait_keyword_name(rel_parts):
            tier_keyword.append((depth, -size, rel_key, info))
        elif size >= 16 * 1024 or dims[0] >= 300 or dims[1] >= 300:
            tier_large.append((depth, -size, rel_key, info))

    if tier_keyword:
        tier_keyword.sort(key=lambda item: (item[0], item[1], item[2]))
        return tier_keyword[0][3]
    if tier_large:
        tier_large.sort(key=lambda item: (item[0], item[1], item[2]))
        return tier_large[0][3]
    return None


def _normalize_speaker_keys(speaker: Optional[str]) -> list[str]:
    if not isinstance(speaker, str):
        return []
    raw = speaker.strip()
    if not raw or len(raw) > 128 or "\x00" in raw or ".." in raw:
        return []
    keys: list[str] = []

    def _add(val: str) -> None:
        cleaned = val.strip().casefold()
        if cleaned and cleaned not in keys:
            keys.append(cleaned)

    if "/" not in raw and "\\" not in raw:
        _add(raw)
    leaf = raw.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if leaf:
        _add(leaf)
        m = _SPEAKER_INDEX_PREFIX_RE.match(leaf)
        if m:
            _add(m.group(1))
    return keys


def _find_speaker_variant_portrait(
    speaker: Optional[str],
    bank_resolved: Path,
    avatar_path: Optional[Path],
    images: list[tuple[Path, tuple[str, ...], str, int, int, tuple[int, int]]],
) -> Optional[tuple[Path, str, int, int, tuple[int, int]]]:
    """Match a speaker-specific portrait variant strictly from already-enumerated safe bank images."""
    keys = _normalize_speaker_keys(speaker)
    if not keys:
        return None
    key_set = set(keys)
    non_generic_keys = {k for k in keys if len(k) >= 2 and k not in _GENERIC_SPEAKER_NAMES}
    matches: list[tuple[int, int, int, str, tuple[Path, str, int, int, tuple[int, int]]]] = []

    for cand, rel_parts, mime, mtime_ns, size, dims in images:
        if avatar_path is not None and cand == avatar_path:
            continue
        if _is_icon_like_name(rel_parts):
            continue
        stem = Path(rel_parts[-1]).stem.casefold()
        parent_names = [p.casefold() for p in rel_parts[:-1]]
        depth = len(rel_parts) - 1
        rel_key = "/".join(rel_parts).lower()
        info = (cand, mime, mtime_ns, size, dims)

        if stem in key_set:
            matches.append((0, depth, -size, rel_key, info))
            continue

        if any(p in key_set for p in parent_names):
            kw_rank = 0 if _is_portrait_keyword_name(rel_parts) else 1
            matches.append((1, kw_rank * 10 + depth, -size, rel_key, info))
            continue

        if non_generic_keys:
            stem_tokens = set(_NAME_TOKEN_RE.findall(stem))
            if stem_tokens & non_generic_keys:
                matches.append((2, depth, -size, rel_key, info))

    if not matches:
        return None
    matches.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
    return matches[0][4]


def validate_portrait_origin_url(url: str) -> urllib.parse.SplitResult:
    """Validate a remote portrait URL strictly against canonical trusted origins and anti-SSRF rules."""
    if not isinstance(url, str) or not url.strip() or len(url) > 2048:
        raise ValueError(t("vb.error.portrait_invalid_url"))
    parsed = urllib.parse.urlsplit(url.strip())
    if parsed.scheme != "https":
        raise ValueError(t("vb.error.portrait_https_only"))
    if parsed.username or parsed.password:
        raise ValueError(t("vb.error.portrait_credentials_forbidden"))
    if parsed.port not in (None, 443):
        raise ValueError(t("vb.error.portrait_port_443_only"))
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or len(host) > 253:
        raise ValueError(t("vb.error.portrait_invalid_host"))
    if host == "localhost" or any(host.endswith(sfx) for sfx in _BLOCKED_HOST_SUFFIXES):
        raise ValueError(t("vb.error.portrait_local_host_blocked"))
    try:
        is_pub = _is_public_ip(host)
    except ValueError:
        is_pub = None
    if is_pub is False:
        raise ValueError(t("vb.error.portrait_private_ip_blocked"))
    if not _is_canonical_origin_host(host):
        raise ValueError(t("vb.error.portrait_untrusted_host", host=host))
    path_ext = Path(urllib.parse.unquote(parsed.path)).suffix.lower()
    if path_ext not in _PORTRAIT_EXT_MIME:
        raise ValueError(
            t("vb.error.portrait_unsupported_ext", ext=path_ext or t("vb.common.none"))
        )
    return parsed


def fetch_and_cache_remote_portrait(
    bank_dir: Path,
    remote_url: str,
    *,
    mirror_kind: str = "github",
    use_mirrors: bool = True,
) -> Optional[tuple[bytes, str, Path]]:
    """Safely fetch a trusted remote portrait via _PublicHTTPSHandler and cache to .utatan-portrait.<ext>."""
    validate_portrait_origin_url(remote_url)
    if not os.path.lexists(bank_dir) or _is_reparse_or_symlink(bank_dir):
        return None
    _assert_private_path(bank_dir, expect_dir=True)
    bank_resolved = bank_dir.resolve()

    candidates = build_candidate_urls(remote_url, mirror_kind=mirror_kind, use_mirrors=use_mirrors)
    for url in candidates:
        try:
            with _open_public_https(url, timeout=PORTRAIT_FETCH_TIMEOUT_SEC) as resp:
                hdr_len = resp.headers.get("Content-Length")
                if hdr_len and hdr_len.isdigit() and int(hdr_len) > MAX_PORTRAIT_BYTES:
                    continue
                chunks: list[bytes] = []
                total = 0
                while True:
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_PORTRAIT_BYTES:
                        chunks = []
                        break
                    chunks.append(chunk)
                if not chunks:
                    continue
                data = b"".join(chunks)
            if len(data) < 12 or len(data) > MAX_PORTRAIT_BYTES:
                continue
            mime = detect_image_mime(data[:16])
            if mime is None or mime not in _MIME_TO_PORTRAIT_EXT:
                continue
            ext = _MIME_TO_PORTRAIT_EXT[mime]
            final_path = bank_resolved / f"{_PORTRAIT_CACHE_PREFIX}{ext}"
            tmp_path = bank_resolved / f"{_PORTRAIT_CACHE_PREFIX}.{uuid.uuid4().hex[:8]}.tmp"
            try:
                if os.path.lexists(final_path) and _is_reparse_or_symlink(final_path):
                    return None
                with tmp_path.open("wb") as fh:
                    fh.write(data)
                os.replace(tmp_path, final_path)
                for other_ext in (".png", ".webp", ".jpg", ".jpeg", ".bmp"):
                    if other_ext == ext:
                        continue
                    stale = bank_resolved / f"{_PORTRAIT_CACHE_PREFIX}{other_ext}"
                    if os.path.lexists(stale) and not _is_reparse_or_symlink(stale):
                        try:
                            stale.unlink(missing_ok=True)
                        except OSError:
                            pass
            finally:
                if os.path.lexists(tmp_path):
                    try:
                        tmp_path.unlink(missing_ok=True)
                    except OSError:
                        pass
            return data, mime, final_path
        except Exception as exc:
            logger.info("Remote portrait fetch skipped (%s): %s", url, exc)
            continue
    return None


def resolve_voicebank_portrait(
    bank_dir: Path,
    *,
    speaker: Optional[str] = None,
    remote_portrait_url: Optional[str] = None,
) -> dict[str, Any]:
    """Resolve local (or catalog-backed remote) voicebank portrait metadata safely inside bank_dir."""
    empty_res: dict[str, Any] = {
        "path": None,
        "avatar_path": None,
        "has_portrait": False,
        "portrait_kind": None,
        "portrait_opacity": DEFAULT_PORTRAIT_OPACITY,
        "portrait_height": None,
        "version_tag": None,
        "mtime_ns": None,
        "needs_remote_fetch": False,
        "remote_portrait_url": None,
    }
    if not os.path.lexists(bank_dir) or _is_reparse_or_symlink(bank_dir) or not bank_dir.is_dir():
        return empty_res
    bank_resolved = bank_dir.resolve()

    declared_portrait, declared_avatar, opacity, height = _read_character_portrait_fields(bank_resolved)
    avatar_path = declared_avatar[0] if declared_avatar is not None else None

    valid_remote_url: Optional[str] = None
    if isinstance(remote_portrait_url, str) and remote_portrait_url.strip():
        try:
            validate_portrait_origin_url(remote_portrait_url.strip())
            valid_remote_url = remote_portrait_url.strip()
        except ValueError:
            valid_remote_url = None

    enumerated_images: Optional[list[tuple[Path, tuple[str, ...], str, int, int, tuple[int, int]]]] = None
    selected: Optional[tuple[Path, str, int, int, tuple[int, int]]] = None
    kind: Optional[str] = None

    # 1. Optional speaker-specific portrait variant
    if speaker and speaker.strip():
        enumerated_images = _enumerate_bank_portrait_images(bank_resolved)
        variant = _find_speaker_variant_portrait(speaker, bank_resolved, avatar_path, enumerated_images)
        if variant is not None:
            selected = variant
            kind = "portrait"

    # 2. Declared OpenUtau portrait field
    if selected is None and declared_portrait is not None:
        selected = declared_portrait
        kind = "portrait"

    # 3. Heuristic standalone portrait fallback inside bank directory
    if selected is None:
        if enumerated_images is None:
            enumerated_images = _enumerate_bank_portrait_images(bank_resolved)
        heuristic = _find_heuristic_portrait(bank_resolved, avatar_path, enumerated_images)
        if heuristic is not None:
            selected = heuristic
            kind = "portrait"

    # 4. Cached remote portrait (.utatan-portrait.<ext>)
    if selected is None:
        cached = _find_cached_remote_portrait(bank_resolved)
        if cached is not None:
            selected = cached
            kind = "portrait"

    if selected is not None:
        return {
            "path": selected[0],
            "avatar_path": avatar_path,
            "has_portrait": True,
            "portrait_kind": kind,
            "portrait_opacity": opacity,
            "portrait_height": height,
            "version_tag": str(selected[2]),
            "mtime_ns": selected[2],
            "needs_remote_fetch": False,
            "remote_portrait_url": valid_remote_url,
        }

    # 5. On-demand remote official portrait from trusted catalog entry
    if valid_remote_url is not None:
        digest = hashlib.sha256(valid_remote_url.encode("utf-8")).hexdigest()[:12]
        return {
            "path": None,
            "avatar_path": avatar_path,
            "has_portrait": True,
            "portrait_kind": "portrait",
            "portrait_opacity": opacity,
            "portrait_height": height,
            "version_tag": f"remote_{digest}",
            "mtime_ns": None,
            "needs_remote_fetch": True,
            "remote_portrait_url": valid_remote_url,
        }

    # 6. Fallback to declared image avatar if no standalone portrait exists
    if declared_avatar is not None:
        return {
            "path": declared_avatar[0],
            "avatar_path": avatar_path,
            "has_portrait": True,
            "portrait_kind": "avatar",
            "portrait_opacity": opacity,
            "portrait_height": height,
            "version_tag": str(declared_avatar[2]),
            "mtime_ns": declared_avatar[2],
            "needs_remote_fetch": False,
            "remote_portrait_url": None,
        }

    return {
        **empty_res,
        "portrait_opacity": opacity,
        "portrait_height": height,
    }


_PHONEMIZER_TOKEN_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z]|$)|[A-Z]?[a-z]+|[0-9]+")
_ZH_UNPREFIXED_FINALS = frozenset(
    {"uang", "iang", "iong", "uai", "iao", "ian", "uan", "ang", "eng", "ong", "i0", "ir", "ve", "van", "vn"}
)
_EN_UNPREFIXED_VOWELS = frozenset(
    {"aa", "ae", "ah", "ao", "aw", "ay", "eh", "er", "ey", "ih", "iy", "ow", "oy", "uh", "uw"}
)
_JA_UNPREFIXED_MARKERS = frozenset({"cl", "N", "ky", "gy", "ny", "hy", "by", "py", "my", "ry", "ts"})


def _extract_bare_phonemes_from_text(text: str, *, is_json: bool) -> set[str]:
    """Extract unprefixed phoneme tokens from a bounded phonemes.txt or phonemes.json payload."""
    tokens: set[str] = set()
    if is_json:
        try:
            data = json.loads(text)
            raw_items = data.keys() if isinstance(data, dict) else (data if isinstance(data, list) else ())
            for item in raw_items:
                s = str(item).strip()
                if s and "/" not in s:
                    tokens.add(s)
            return tokens
        except Exception:
            return tokens
    for line in text.splitlines():
        entry = line.strip()
        if not entry:
            continue
        tok = entry.split()[0]
        if tok and "/" not in tok:
            tokens.add(tok)
    return tokens


def _resolve_safe_file_inside(
    base_dir: Path,
    rel_path: str,
    boundary_root: Path,
    *,
    required_suffix: Optional[str] = None,
) -> Optional[Path]:
    """Resolve a relative regular file strictly inside boundary_root, rejecting symlinks/reparse/UNC/traversal pre-resolve."""
    if not isinstance(rel_path, str) or not rel_path.strip():
        return None
    raw_stripped = rel_path.strip()
    if "\x00" in raw_stripped:
        return None
    cleaned = raw_stripped.replace("\\", "/")
    if (
        cleaned.startswith("/")
        or cleaned.startswith("//")
        or ":" in cleaned
        or Path(raw_stripped).is_absolute()
        or Path(cleaned).is_absolute()
    ):
        return None

    boundary_resolved = boundary_root.resolve()
    base_resolved = base_dir.resolve()
    try:
        base_resolved.relative_to(boundary_resolved)
    except ValueError:
        return None

    cur = base_resolved
    for part in cleaned.split("/"):
        if not part or part == ".":
            continue
        if part == "..":
            cur = cur.parent
            try:
                cur.relative_to(boundary_resolved)
            except ValueError:
                return None
            if _is_reparse_or_symlink(cur):
                return None
            continue
        cur = cur / part
        if not os.path.lexists(cur) or _is_reparse_or_symlink(cur):
            return None

    cand = cur.resolve()
    try:
        cand.relative_to(boundary_resolved)
    except ValueError:
        return None
    if not os.path.lexists(cand) or _is_reparse_or_symlink(cand):
        return None
    try:
        st = cand.lstat()
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    if required_suffix is not None and cand.suffix.lower() != required_suffix.lower():
        return None
    return cand


def _discover_bank_languages(bank_dir: Path, phonemizer: Optional[str] = None) -> list[str]:
    """Detect supported languages (zh/ja/en) from languages.json, dsdict-*.yaml, phonemes, and config."""
    found: list[str] = []

    def _add(code: Optional[str]) -> None:
        if code in _ALLOWED_LANGUAGES and code not in found:
            found.append(code)

    if not bank_dir.is_dir() or _is_reparse_or_symlink(bank_dir):
        return ["ja"]
    bank_resolved = bank_dir.resolve()

    def _safe_subdirs(candidates: tuple[Path, ...]) -> list[Path]:
        out: list[Path] = []
        for sub in candidates:
            if not sub.is_dir() or _is_reparse_or_symlink(sub):
                continue
            try:
                sub_res = sub.resolve()
                sub_res.relative_to(bank_resolved)
            except ValueError:
                continue
            out.append(sub_res)
        return out

    safe_std_dirs = _safe_subdirs(
        (
            bank_dir,
            bank_dir / "dsmain",
            bank_dir / "dsdur",
            bank_dir / "configs",
            bank_dir / "configs" / "dsdur",
            bank_dir / "files",
        )
    )
    safe_dict_dirs = _safe_subdirs(
        (
            bank_dir / "dsdur",
            bank_dir,
            bank_dir / "dsmain",
            bank_dir / "configs" / "dsdur",
            bank_dir / "configs",
        )
    )

    # 1. Inspect languages.json anywhere in root or safe module subdirs (bounded <= 2 MiB)
    for sub in safe_std_dirs:
        cand = sub / "languages.json"
        raw_text = _read_text_bounded(cand, max_bytes=MAX_TEXT_META_BYTES)
        if raw_text is not None:
            try:
                data = json.loads(raw_text)
                if isinstance(data, dict):
                    for k in data.keys():
                        _add(normalize_lang_code(str(k)))
                elif isinstance(data, list):
                    for k in data:
                        _add(normalize_lang_code(str(k)))
            except Exception:
                pass

    # 2. Inspect dsdict-*.yaml filenames across dsdur, root, and dsmain
    for sub in safe_dict_dirs:
        for fpath in sorted(sub.glob("dsdict-*.yaml")):
            if not fpath.is_file() or _is_reparse_or_symlink(fpath):
                continue
            try:
                fpath.resolve().relative_to(bank_resolved)
            except ValueError:
                continue
            tag = fpath.stem[len("dsdict-") :]
            _add(normalize_lang_code(tag))
            # Handle compound suffixes like zh-cn or en-us
            if "-" in tag:
                _add(normalize_lang_code(tag.split("-", 1)[0]))

    # 3. Inspect dsconfig.yaml languages & phoneme prefix hints (strict pre-resolve path validation)
    cfg_phoneme_texts: list[tuple[bool, str]] = []
    for sub in safe_std_dirs:
        cfg_path = sub / "dsconfig.yaml"
        cfg = _read_yaml_safe(cfg_path)
        if not isinstance(cfg, dict):
            continue
        langs = cfg.get("languages")
        if isinstance(langs, str):
            lang_file = _resolve_safe_file_inside(sub, langs, bank_resolved)
            if lang_file is not None:
                try:
                    lang_text = _read_text_bounded(lang_file, max_bytes=MAX_TEXT_META_BYTES)
                    if lang_text is not None:
                        data = json.loads(lang_text)
                        if isinstance(data, dict):
                            for k in data.keys():
                                _add(normalize_lang_code(str(k)))
                except Exception:
                    pass
        elif isinstance(langs, list):
            for item in langs:
                _add(normalize_lang_code(str(item)))

        ph_rel = cfg.get("phonemes")
        if isinstance(ph_rel, str):
            ph_path = _resolve_safe_file_inside(sub, ph_rel, bank_resolved)
            if ph_path is not None:
                try:
                    ph_text = _read_text_bounded(ph_path, max_bytes=MAX_TEXT_META_BYTES)
                    if ph_text is not None:
                        cfg_phoneme_texts.append((ph_path.suffix.lower() == ".json", ph_text))
                        for token in re.findall(r"\b([a-zA-Z]{2,3})/", ph_text):
                            _add(normalize_lang_code(token))
                except Exception:
                    pass

    # 4. Inspect phonemes.txt / phonemes.json directly across safe module subdirs (bounded <= 2 MiB)
    for ph_name in ("phonemes.txt", "phonemes.json"):
        for sub in safe_std_dirs:
            p = sub / ph_name
            text = _read_text_bounded(p, max_bytes=MAX_TEXT_META_BYTES)
            if text is not None:
                for token in re.findall(r"\b([a-zA-Z]{2,3})/", text):
                    _add(normalize_lang_code(token))

    # 5. Inspect default_phonemizer hint from character.yaml (short class name tokens only; avoids 'en' in 'OpenUtau')
    if not found and phonemizer:
        short_cls = phonemizer.strip().rsplit(".", 1)[-1]
        cls_tokens = {tok.lower() for tok in _PHONEMIZER_TOKEN_RE.findall(short_cls)}
        if cls_tokens & {"chinese", "mandarin", "cantonese", "zh", "cn", "chn", "cmn", "yue"}:
            _add("zh")
        if cls_tokens & {"japanese", "ja", "jp", "jpn"}:
            _add("ja")
        if cls_tokens & {"english", "en", "eng", "arpasing", "arpa"}:
            _add("en")

    # 6. Probe unprefixed phoneme inventory for monolingual banks (e.g. generic DiffSingerPhonemizer like YiNing)
    if not found:
        bare_phonemes: set[str] = set()
        for is_json_cfg, ph_text_cfg in cfg_phoneme_texts:
            bare_phonemes.update(_extract_bare_phonemes_from_text(ph_text_cfg, is_json=is_json_cfg))
        for ph_name in ("phonemes.txt", "phonemes.json"):
            is_json = ph_name.endswith(".json")
            for sub in safe_std_dirs:
                p = sub / ph_name
                text = _read_text_bounded(p, max_bytes=MAX_TEXT_META_BYTES)
                if text is not None:
                    bare_phonemes.update(_extract_bare_phonemes_from_text(text, is_json=is_json))
        if bare_phonemes:
            bare_low = {tok.lower() for tok in bare_phonemes}
            if len(bare_low & _ZH_UNPREFIXED_FINALS) >= 3:
                _add("zh")
            if len(bare_low & _EN_UNPREFIXED_VOWELS) >= 5:
                _add("en")
            if (
                not found
                and {"a", "i", "u", "e", "o"}.issubset(bare_low)
                and len(bare_phonemes & _JA_UNPREFIXED_MARKERS) >= 3
            ):
                _add("ja")

    return found or ["ja"]


def _discover_bank_speakers(bank_dir: Path) -> list[str]:
    """Scan dsconfig.yaml speakers list and .emb embedding files."""
    speakers: list[str] = []

    def _add(name: str) -> None:
        clean = name.strip()
        if clean and clean not in speakers:
            speakers.append(clean)

    bank_resolved = bank_dir.resolve()
    for cfg_path in (
        bank_dir / "dsconfig.yaml",
        bank_dir / "dsmain" / "dsconfig.yaml",
        bank_dir / "configs" / "dsconfig.yaml",
    ):
        if not cfg_path.is_file() or _is_reparse_or_symlink(cfg_path):
            continue
        try:
            cfg_path.resolve().relative_to(bank_resolved)
        except ValueError:
            continue
        cfg = _read_yaml_safe(cfg_path)
        if not isinstance(cfg, dict):
            continue
        raw_spks = cfg.get("speakers")
        if isinstance(raw_spks, list):
            for item in raw_spks:
                if isinstance(item, str):
                    _add(item)
                elif isinstance(item, dict) and isinstance(item.get("name"), str):
                    _add(item["name"])

    for sub in (
        bank_dir,
        bank_dir / "dsmain",
        bank_dir / "dsdur",
        bank_dir / "dsvariance",
        bank_dir / "configs" / "embeds",
    ):
        if not sub.is_dir() or _is_reparse_or_symlink(sub):
            continue
        try:
            sub.resolve().relative_to(bank_resolved)
        except ValueError:
            continue
        for emb in sorted(sub.glob("*.emb")):
            if emb.is_file() and not _is_reparse_or_symlink(emb):
                _add(emb.stem)

    return speakers


def _exact_positive_int(val: Any) -> Optional[int]:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val if val > 0 else None
    if isinstance(val, float):
        return int(val) if math.isfinite(val) and val.is_integer() and val > 0 else None
    if isinstance(val, str):
        s = val.strip()
        if s.isdigit():
            num = int(s)
            return num if num > 0 else None
    return None


def _resolve_safe_onnx_inside(base_dir: Path, rel_path: str, boundary_root: Path) -> Optional[Path]:
    """Resolve a relative ONNX path strictly inside boundary_root, rejecting symlinks/reparse/UNC/traversal."""
    return _resolve_safe_file_inside(base_dir, rel_path, boundary_root, required_suffix=".onnx")


def _is_compatible_shared_dsvocoder(dsvoc_dir: Path, bank_root: Path) -> bool:
    """Return True iff bank_root/dsvocoder is a safe, valid 44.1kHz/hop512/128-bin ONNX vocoder."""
    if not dsvoc_dir.is_dir() or _is_reparse_or_symlink(dsvoc_dir):
        return False
    bank_resolved = bank_root.resolve()
    dsvoc_resolved = dsvoc_dir.resolve()
    try:
        dsvoc_resolved.relative_to(bank_resolved)
    except ValueError:
        return False

    voc_yaml = dsvoc_resolved / "vocoder.yaml"
    if not voc_yaml.is_file() or _is_reparse_or_symlink(voc_yaml):
        return False
    try:
        voc_yaml.resolve().relative_to(dsvoc_resolved)
    except ValueError:
        return False

    try:
        voc_cfg = _read_yaml_safe(voc_yaml)
    except (_YamlAliasError, ValueError, OSError):
        return False
    if not isinstance(voc_cfg, dict):
        return False

    sr = _exact_positive_int(voc_cfg.get("sample_rate"))
    hop = _exact_positive_int(voc_cfg.get("hop_size"))
    raw_mels = voc_cfg.get("num_mel_bins") if "num_mel_bins" in voc_cfg else voc_cfg.get("audio_num_mel_bins")
    mels = _exact_positive_int(raw_mels)
    if sr != 44100 or hop != 512 or mels != 128:
        return False

    if "model" in voc_cfg and voc_cfg.get("model") is not None:
        model_rel = voc_cfg.get("model")
        if not isinstance(model_rel, str):
            return False
        return _resolve_safe_onnx_inside(dsvoc_resolved, model_rel, dsvoc_resolved) is not None

    try:
        for cand in sorted(dsvoc_resolved.glob("*.onnx")):
            if _is_reparse_or_symlink(cand):
                continue
            try:
                cand.resolve().relative_to(dsvoc_resolved)
                st = cand.lstat()
            except (ValueError, OSError):
                continue
            if stat.S_ISREG(st.st_mode):
                return True
    except OSError:
        return False
    return False


def _has_local_vocoder(bank_dir: Path) -> bool:
    bank_resolved = bank_dir.resolve()
    for sub in (bank_dir / "dsvocoder", bank_dir / "configs" / "dsvocoder", bank_dir):
        if not sub.is_dir() or _is_reparse_or_symlink(sub):
            continue
        try:
            sub_resolved = sub.resolve()
            sub_resolved.relative_to(bank_resolved)
        except ValueError:
            continue
        voc_yaml = sub_resolved / "vocoder.yaml"
        if voc_yaml.is_file() and not _is_reparse_or_symlink(voc_yaml):
            if _dir_has_onnx(sub_resolved, max_depth=1):
                return True
            try:
                voc_cfg = _read_yaml_safe(voc_yaml)
            except (_YamlAliasError, ValueError, OSError):
                voc_cfg = None
            if isinstance(voc_cfg, dict) and isinstance(voc_cfg.get("model"), str):
                if _resolve_safe_onnx_inside(sub_resolved, voc_cfg["model"], bank_resolved) is not None:
                    return True
        for f in sub_resolved.glob("*.onnx"):
            if _is_reparse_or_symlink(f):
                continue
            low = f.name.lower()
            if "hifigan" in low or "vocoder" in low:
                return True
    return False


def _compute_dir_size(root: Path) -> int:
    total = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        cur = Path(dirpath)
        if _is_reparse_or_symlink(cur):
            dirnames[:] = []
            continue
        for fn in filenames:
            fp = cur / fn
            try:
                if not _is_reparse_or_symlink(fp):
                    total += fp.stat().st_size
            except OSError:
                continue
    return total


def inspect_voicebank_dir(
    bank_dir: Path,
    bank_id: str,
    *,
    catalog_entry: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Inspect an installed DiffSinger voicebank directory and return normalized metadata."""
    meta_file = bank_dir / _BANK_META_FILE
    saved_meta: dict[str, Any] = {}
    if meta_file.is_file() and not _is_reparse_or_symlink(meta_file):
        try:
            parsed = json.loads(meta_file.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                saved_meta = parsed
        except Exception:
            saved_meta = {}

    char_name, char_author, phonemizer = _read_character_meta(bank_dir)
    detected_langs = _discover_bank_languages(bank_dir, phonemizer=phonemizer)
    speakers = _discover_bank_speakers(bank_dir)
    local_voc = _has_local_vocoder(bank_dir)

    source_entry = catalog_entry or {}
    languages: list[str] = []
    raw_langs = saved_meta.get("languages") or source_entry.get("languages") or detected_langs
    if isinstance(raw_langs, list):
        for lang in raw_langs:
            norm = normalize_lang_code(str(lang))
            if norm and norm not in languages:
                languages.append(norm)
    if not languages:
        languages = detected_langs

    primary_lang = (
        normalize_lang_code(str(saved_meta.get("primary_language") or source_entry.get("primary_language") or ""))
        or languages[0]
    )
    if primary_lang not in languages:
        languages.insert(0, primary_lang)

    is_local = bool(saved_meta.get("is_local", catalog_entry is None))
    name = (
        str(saved_meta.get("name") or "").strip()
        or str(source_entry.get("name") or "").strip()
        or char_name
        or bank_id
    )
    raw_author = (
        str(saved_meta.get("author") or "").strip()
        or str(source_entry.get("author") or "").strip()
        or char_author
        or ""
    )
    if not raw_author:
        author = t("vb.local.author") if is_local else ""
    elif is_local and raw_author in _LOCAL_AUTHOR_TEXTS:
        author = t("vb.local.author")
    else:
        author = raw_author

    raw_voice_style = (
        str(saved_meta.get("voice_style") or "").strip()
        or str(source_entry.get("voice_style") or "").strip()
    )
    voice_style = _localize_voice_style(
        bank_id,
        raw_voice_style,
        is_local=True,
        i18n_map=source_entry.get("voice_style_i18n"),
    )
    version = (
        str(saved_meta.get("version") or "").strip()
        or str(source_entry.get("version") or "").strip()
        or "local"
    )
    raw_license_summary = (
        str(saved_meta.get("license_summary") or "").strip()
        or str(source_entry.get("license_summary") or "").strip()
    )
    license_summary = _localize_license_summary(
        bank_id,
        raw_license_summary,
        kind="singer",
        is_local=True,
        i18n_map=source_entry.get("license_summary_i18n"),
    )
    size_bytes = saved_meta.get("size_bytes")
    if not isinstance(size_bytes, int) or size_bytes <= 0:
        size_bytes = _compute_dir_size(bank_dir)

    portrait_meta = resolve_voicebank_portrait(
        bank_dir,
        remote_portrait_url=source_entry.get("portrait_url"),
    )
    has_portrait = bool(portrait_meta["has_portrait"])
    version_tag = portrait_meta["version_tag"]
    portrait_api_url = (
        f"/api/voicebank/diffsinger/{bank_id}/portrait?v={version_tag}"
        if has_portrait and version_tag
        else None
    )

    return {
        "id": bank_id,
        "name": name,
        "author": author,
        "languages": languages,
        "primary_language": primary_lang,
        "voice_style": voice_style,
        "version": version,
        "license_summary": license_summary,
        "speakers": speakers,
        "requires_vocoder": not local_voc,
        "has_local_vocoder": local_voc,
        "is_local": is_local,
        "size_bytes": size_bytes,
        "has_portrait": has_portrait,
        "portrait_url": portrait_api_url,
        "portrait_opacity": portrait_meta["portrait_opacity"],
        "portrait_height": portrait_meta["portrait_height"],
        "portrait_kind": portrait_meta["portrait_kind"],
    }


def _slugify_bank_id(raw_name: str, existing_ids: set[str]) -> str:
    ascii_part = re.sub(r"[^a-z0-9_-]+", "_", (raw_name or "").lower()).strip("_-")
    if not ascii_part or not ascii_part[0].isalnum():
        ascii_part = f"local_{uuid.uuid4().hex[:8]}"
    base = ascii_part[:56]
    cand = base
    suffix = 2
    while cand in existing_ids or not BANK_ID_RE.fullmatch(cand):
        cand = f"{base[:50]}_{suffix}"
        suffix += 1
    return cand


def _filter_local_ort_providers(raw_providers: list[str]) -> list[str]:
    """Filter out cloud-only providers like AzureExecutionProvider and prioritize local backends."""
    filtered = [str(p) for p in raw_providers if str(p) not in _EXCLUDED_ORT_PROVIDERS]
    order_rank = {name: idx for idx, name in enumerate(_PREFERRED_ORT_ORDER)}
    filtered.sort(key=lambda name: (order_rank.get(name, len(_PREFERRED_ORT_ORDER)), name))
    return filtered


def _get_onnx_runtime_status() -> tuple[bool, list[str]]:
    try:
        import numpy as _np  # noqa: F401
        import onnxruntime as ort

        providers = _filter_local_ort_providers([str(p) for p in ort.get_available_providers()])
        return True, providers
    except Exception:
        return False, []


def _validate_remote_catalog_payload(payload: Any) -> tuple[list[dict[str, Any]], Optional[list[dict[str, Any]]]]:
    """Strictly validate remote voicebanks-catalog.json payload before accepting it."""
    if not isinstance(payload, dict):
        raise ValueError(t("vb.error.remote_catalog_not_object"))
    raw_singers = payload.get("singers")
    if not isinstance(raw_singers, list) or not raw_singers or len(raw_singers) > 200:
        raise ValueError(t("vb.error.remote_catalog_missing_singers"))

    singers: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in raw_singers:
        if not isinstance(item, dict):
            raise ValueError(t("vb.error.remote_singer_not_object"))
        bid = validate_bank_id(str(item.get("id", "")))
        if bid in seen_ids:
            raise ValueError(t("vb.error.remote_duplicate_id", bank_id=bid))
        seen_ids.add(bid)

        name = str(item.get("name", "")).strip()
        author = str(item.get("author", "")).strip()
        voice_style = str(item.get("voice_style", "")).strip()
        version = str(item.get("version", "")).strip()
        license_summary = str(item.get("license_summary", "")).strip()
        homepage = str(item.get("homepage", "")).strip()
        download_url = str(item.get("download_url", "")).strip()
        mirror_kind = str(item.get("mirror_kind", "github")).strip().lower()
        size_bytes = item.get("size_bytes")

        if not all((name, author, version, download_url)):
            raise ValueError(t("vb.error.remote_missing_fields", bank_id=bid))
        if mirror_kind not in ("github", "huggingface"):
            raise ValueError(t("vb.error.remote_invalid_mirror_kind", bank_id=bid))
        if type(size_bytes) is not int or not (0 < size_bytes <= MAX_DOWNLOAD_BYTES):
            raise ValueError(t("vb.error.remote_invalid_size", bank_id=bid))

        parsed_dl = urllib.parse.urlsplit(download_url)
        if (
            parsed_dl.scheme != "https"
            or parsed_dl.username
            or parsed_dl.password
            or parsed_dl.port not in (None, 443)
            or not _is_canonical_origin_host(parsed_dl.hostname or "")
        ):
            raise ValueError(t("vb.error.remote_untrusted_download_host", bank_id=bid))
        if homepage:
            parsed_hp = urllib.parse.urlsplit(homepage)
            if parsed_hp.scheme != "https" or parsed_hp.username or parsed_hp.password:
                raise ValueError(t("vb.error.remote_homepage_https_only", bank_id=bid))

        raw_portrait_url = item.get("portrait_url")
        portrait_url: Optional[str] = None
        if isinstance(raw_portrait_url, str) and raw_portrait_url.strip():
            validate_portrait_origin_url(raw_portrait_url.strip())
            portrait_url = raw_portrait_url.strip()

        raw_langs = item.get("languages")
        if not isinstance(raw_langs, list) or not raw_langs:
            raise ValueError(t("vb.error.remote_missing_languages", bank_id=bid))
        langs: list[str] = []
        for lang in raw_langs:
            norm = normalize_lang_code(str(lang))
            if norm and norm not in langs:
                langs.append(norm)
        if not langs:
            raise ValueError(t("vb.error.remote_invalid_languages", bank_id=bid))

        primary_lang = normalize_lang_code(str(item.get("primary_language", ""))) or langs[0]
        if primary_lang not in langs:
            langs.insert(0, primary_lang)

        req_voc = item.get("requires_vocoder", True)
        if isinstance(req_voc, str):
            voc_id = validate_bank_id(req_voc)
            requires_vocoder = True
        else:
            requires_vocoder = bool(req_voc)
            raw_vid = item.get("vocoder_id")
            voc_id = validate_bank_id(raw_vid) if isinstance(raw_vid, str) and raw_vid else DEFAULT_VOCODER_ID

        singer_entry: dict[str, Any] = {
            "id": bid,
            "name": name[:120],
            "author": author[:80],
            "languages": langs,
            "primary_language": primary_lang,
            "voice_style": voice_style[:240],
            "size_bytes": size_bytes,
            "version": version[:64],
            "license_summary": license_summary[:240],
            "homepage": homepage[:512],
            "download_url": download_url,
            "mirror_kind": mirror_kind,
            "requires_vocoder": requires_vocoder,
            "vocoder_id": voc_id if requires_vocoder else None,
        }
        vs_i18n = _extract_optional_i18n_map(item.get("voice_style_i18n"))
        if vs_i18n is not None:
            singer_entry["voice_style_i18n"] = vs_i18n
        lic_i18n = _extract_optional_i18n_map(item.get("license_summary_i18n"))
        if lic_i18n is not None:
            singer_entry["license_summary_i18n"] = lic_i18n
        if portrait_url is not None:
            singer_entry["portrait_url"] = portrait_url
        singers.append(singer_entry)

    vocoders: Optional[list[dict[str, Any]]] = None
    raw_vocs = payload.get("vocoders")
    if isinstance(raw_vocs, list) and raw_vocs:
        vocoders = []
        for v in raw_vocs[:16]:
            if not isinstance(v, dict):
                continue
            vid = validate_bank_id(str(v.get("id", "")))
            dl_url = str(v.get("download_url", "")).strip()
            p_dl = urllib.parse.urlsplit(dl_url)
            if (
                p_dl.scheme != "https"
                or p_dl.username
                or p_dl.password
                or p_dl.port not in (None, 443)
                or not _is_canonical_origin_host(p_dl.hostname or "")
            ):
                continue
            hp_url = str(v.get("homepage", "")).strip()
            if hp_url:
                p_hp = urllib.parse.urlsplit(hp_url)
                if p_hp.scheme != "https" or p_hp.username or p_hp.password:
                    continue
            sz = v.get("size_bytes")
            if type(sz) is not int or not (0 < sz <= MAX_DOWNLOAD_BYTES):
                continue
            voc_entry: dict[str, Any] = {
                "id": vid,
                "name": str(v.get("name", vid)).strip()[:120],
                "author": str(v.get("author", "")).strip()[:80],
                "version": str(v.get("version", "")).strip()[:64],
                "size_bytes": sz,
                "license_summary": str(v.get("license_summary", "")).strip()[:240],
                "homepage": hp_url[:512],
                "download_url": dl_url,
                "mirror_kind": "huggingface" if str(v.get("mirror_kind", "")).lower() == "huggingface" else "github",
                "kind": "vocoder",
            }
            v_lic_i18n = _extract_optional_i18n_map(v.get("license_summary_i18n"))
            if v_lic_i18n is not None:
                voc_entry["license_summary_i18n"] = v_lic_i18n
            vocoders.append(voc_entry)
        if not vocoders:
            vocoders = None

    return singers, vocoders


class VoicebankManager:
    """Thread-safe DiffSinger voicebank catalog, queued downloader, importer, and uninstaller."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._catalog: list[dict[str, Any]] = [dict(item) for item in BUILTIN_SINGER_CATALOG]
        self._vocoders: list[dict[str, Any]] = [dict(item) for item in VOCODER_CATALOG]
        self._catalog_source: str = "builtin"
        self._last_refreshed_at: Optional[float] = None
        self._last_error: Optional[str] = None

        self._queue: list[tuple[str, bool, str]] = []  # (bank_id, use_mirrors, lang)
        self._downloads: dict[str, dict[str, Any]] = {}
        self._active_bank_id: Optional[str] = None
        self._active_cancel: Optional[threading.Event] = None
        self._active_response: Optional[Any] = None
        self._uninstalling: set[str] = set()
        self._importing: set[str] = set()
        self._worker_thread: Optional[threading.Thread] = None
        self._wakeup = threading.Event()
        self._on_bank_changed: Optional[Callable[[str], None]] = None
        self._portrait_locks: dict[str, threading.Lock] = {}

    def set_bank_changed_callback(self, callback: Optional[Callable[[str], None]]) -> None:
        self._on_bank_changed = callback

    def _notify_bank_changed(self, bank_id: str) -> None:
        cb = self._on_bank_changed
        if cb is not None:
            try:
                cb(bank_id)
            except Exception:
                logger.debug("Bank changed callback failed for %s", bank_id, exc_info=True)
            return
        # Fallback lazy eviction so uninstall/reinstall always clears DiffSingerEngine sessions
        try:
            from app.audio.diffsinger_engine import diffsinger_engine

            diffsinger_engine.evict_bank(bank_id)
        except Exception:
            pass

    def _get_entry_unlocked(self, bank_id: str) -> tuple[Optional[dict[str, Any]], str]:
        for v in self._vocoders:
            if v["id"] == bank_id:
                return dict(v), "vocoder"
        for s in self._catalog:
            if s["id"] == bank_id:
                return dict(s), "singer"
        return None, ""

    def _is_vocoder_installed(self, vocoder_id: str = DEFAULT_VOCODER_ID) -> bool:
        vb_root = get_voicebanks_dir(create=False)
        if vb_root is None:
            return False
        vdir = vb_root / "vocoders" / vocoder_id
        if not vdir.is_dir() or _is_reparse_or_symlink(vdir):
            return False
        return _locate_vocoder_root(vdir) is not None

    def _any_vocoder_installed(self) -> Optional[str]:
        vb_root = get_voicebanks_dir(create=False)
        if vb_root is None:
            return None
        for v in self._vocoders:
            if self._is_vocoder_installed(v["id"]):
                return v["id"]
        voc_root = vb_root / "vocoders"
        if voc_root.is_dir() and not _is_reparse_or_symlink(voc_root):
            for child in sorted(voc_root.iterdir()):
                if child.is_dir() and BANK_ID_RE.fullmatch(child.name) and not _is_reparse_or_symlink(child):
                    if _locate_vocoder_root(child) is not None:
                        return child.name
        return None

    def get_installed_bank_dir(self, bank_id: str) -> Optional[Path]:
        validate_bank_id(bank_id)
        vb_root = get_voicebanks_dir(create=False)
        if vb_root is None:
            return None
        singers_root = vb_root / "singers"
        if not singers_root.is_dir() or _is_reparse_or_symlink(singers_root):
            return None
        target = singers_root / bank_id
        if not target.is_dir() or _is_reparse_or_symlink(target):
            return None
        try:
            target.resolve().relative_to(singers_root.resolve())
        except ValueError:
            return None
        return target

    def _get_portrait_lock(self, bank_id: str) -> threading.Lock:
        with self._lock:
            lock = self._portrait_locks.get(bank_id)
            if lock is None:
                lock = threading.Lock()
                self._portrait_locks[bank_id] = lock
            return lock

    def load_bank_portrait_bytes(
        self,
        bank_id: str,
        speaker: Optional[str] = None,
    ) -> Optional[tuple[bytes, str]]:
        """Load validated portrait image bytes (and MIME) for an installed DiffSinger bank."""
        clean_id = validate_bank_id(bank_id)
        bank_dir = self.get_installed_bank_dir(clean_id)
        if bank_dir is None:
            return None
        bank_resolved = bank_dir.resolve()

        with self._lock:
            catalog_entry, kind = self._get_entry_unlocked(clean_id)
        if kind != "singer":
            catalog_entry = None

        remote_url = catalog_entry.get("portrait_url") if isinstance(catalog_entry, dict) else None
        mirror_kind = str(catalog_entry.get("mirror_kind", "github")) if isinstance(catalog_entry, dict) else "github"

        meta = resolve_voicebank_portrait(
            bank_resolved,
            speaker=speaker,
            remote_portrait_url=remote_url,
        )

        # Serve local portrait (speaker variant / declared portrait / heuristic / cached remote) directly
        local_path = meta.get("path")
        if isinstance(local_path, Path) and not meta.get("needs_remote_fetch"):
            loaded = read_safe_portrait_file(local_path, bank_resolved)
            if loaded is not None:
                return loaded[0], loaded[1]

        # On-demand safe fetch & cache for catalog-configured official portrait URL
        if meta.get("needs_remote_fetch") and isinstance(meta.get("remote_portrait_url"), str):
            p_lock = self._get_portrait_lock(clean_id)
            with p_lock:
                # Re-check cache in case a concurrent request just fetched it
                cached = _find_cached_remote_portrait(bank_resolved)
                if cached is not None:
                    loaded = read_safe_portrait_file(cached[0], bank_resolved)
                    if loaded is not None:
                        return loaded[0], loaded[1]
                try:
                    fetched = fetch_and_cache_remote_portrait(
                        bank_resolved,
                        meta["remote_portrait_url"],
                        mirror_kind=mirror_kind,
                        use_mirrors=True,
                    )
                    if fetched is not None:
                        return fetched[0], fetched[1]
                except Exception as exc:
                    logger.info("On-demand portrait fetch rejected for %s: %s", clean_id, exc)

        # Graceful fallback to local declared image avatar if remote fetch failed or unavailable
        avatar_path = meta.get("avatar_path")
        if isinstance(avatar_path, Path):
            loaded = read_safe_portrait_file(avatar_path, bank_resolved)
            if loaded is not None:
                return loaded[0], loaded[1]

        return None

    def _find_compatible_singer_dsvocoder(self, vb_root: Path) -> Optional[Path]:
        """Fallback scan for a safe compatible 44.1kHz/hop512/128-bin dsvocoder inside installed singers."""
        singers_root = vb_root / "singers"
        if not singers_root.is_dir() or _is_reparse_or_symlink(singers_root):
            return None
        singers_resolved = singers_root.resolve()
        try:
            entries = sorted(singers_root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return None
        for bank_dir in entries:
            if not bank_dir.is_dir() or _is_reparse_or_symlink(bank_dir):
                continue
            if not BANK_ID_RE.fullmatch(bank_dir.name):
                continue
            try:
                bank_resolved = bank_dir.resolve()
                bank_resolved.relative_to(singers_resolved)
            except ValueError:
                continue
            dsvoc_dir = bank_resolved / "dsvocoder"
            if _is_compatible_shared_dsvocoder(dsvoc_dir, bank_resolved):
                return dsvoc_dir.resolve()
        return None

    def get_installed_vocoder_dir(self, preferred_id: str = DEFAULT_VOCODER_ID) -> Optional[Path]:
        vb_root = get_voicebanks_dir(create=False)
        if vb_root is None:
            return None
        voc_root = vb_root / "vocoders"
        if voc_root.is_dir() and not _is_reparse_or_symlink(voc_root):
            order = [preferred_id] + [v["id"] for v in self._vocoders if v["id"] != preferred_id]
            checked: set[str] = set()
            for vid in order:
                if not isinstance(vid, str) or not BANK_ID_RE.fullmatch(vid) or vid in checked:
                    continue
                checked.add(vid)
                cand = voc_root / vid
                if cand.is_dir() and not _is_reparse_or_symlink(cand):
                    found = _locate_vocoder_root(cand)
                    if found is not None:
                        return found
            try:
                for child in sorted(voc_root.iterdir(), key=lambda p: p.name.lower()):
                    if child.name in checked or not BANK_ID_RE.fullmatch(child.name):
                        continue
                    if child.is_dir() and not _is_reparse_or_symlink(child):
                        found = _locate_vocoder_root(child)
                        if found is not None:
                            return found
            except OSError:
                pass
        return self._find_compatible_singer_dsvocoder(vb_root)

    def _scan_installed_singers(self, catalog_by_id: dict[str, dict[str, Any]], any_voc_ready: bool) -> list[dict[str, Any]]:
        vb_root = get_voicebanks_dir(create=False)
        if vb_root is None:
            return []
        singers_root = vb_root / "singers"
        if not singers_root.is_dir() or _is_reparse_or_symlink(singers_root):
            return []

        installed: list[dict[str, Any]] = []
        try:
            entries = sorted(singers_root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return []

        for entry in entries:
            if not entry.is_dir() or _is_reparse_or_symlink(entry):
                continue
            bid = entry.name
            if not BANK_ID_RE.fullmatch(bid):
                continue
            if _locate_voicebank_root(entry) is None:
                continue
            try:
                info = inspect_voicebank_dir(entry, bid, catalog_entry=catalog_by_id.get(bid))
                info["vocoder_ready"] = bool(info.get("has_local_vocoder") or any_voc_ready or not info.get("requires_vocoder"))
                installed.append(info)
            except Exception:
                logger.warning("Skipping unreadable voicebank directory: %s", bid, exc_info=True)
                continue
        return installed

    def get_catalog_state(self) -> dict[str, Any]:
        """Return full catalog, shared vocoder status, installed voicebanks, and live download progress."""
        onnx_ready, onnx_providers = _get_onnx_runtime_status()
        with self._lock:
            catalog_snap = [dict(item) for item in self._catalog]
            vocoders_snap = [dict(item) for item in self._vocoders]
            downloads_snap = {k: dict(v) for k, v in self._downloads.items()}
            active_id = self._active_bank_id
            queue_ids = [item[0] for item in self._queue]
            catalog_source = self._catalog_source
            last_refreshed_at = self._last_refreshed_at
            last_error = self._last_error

        catalog_by_id = {c["id"]: c for c in catalog_snap}
        voc_statuses: list[dict[str, Any]] = []
        any_voc_installed = False
        for v in vocoders_snap:
            vid = v["id"]
            is_inst = self._is_vocoder_installed(vid)
            if is_inst:
                any_voc_installed = True
            dl = downloads_snap.get(vid)
            voc_statuses.append(
                {
                    "id": vid,
                    "name": v["name"],
                    "author": v.get("author", ""),
                    "installed": is_inst,
                    "size_bytes": v["size_bytes"],
                    "version": v["version"],
                    "license_summary": _localize_license_summary(
                        vid,
                        str(v.get("license_summary", "")),
                        kind="vocoder",
                        i18n_map=v.get("license_summary_i18n"),
                    ),
                    "homepage": v.get("homepage", ""),
                    "download_url": v.get("download_url", ""),
                    "mirror_kind": v.get("mirror_kind", "github"),
                    "status": dl["status"] if dl else ("completed" if is_inst else "idle"),
                    "progress_percent": dl["progress_percent"] if dl else (100.0 if is_inst else 0.0),
                    "received_bytes": dl["received_bytes"] if dl else (v["size_bytes"] if is_inst else 0),
                    "total_bytes": dl["total_bytes"] if dl else v["size_bytes"],
                    "error": dl.get("error") if dl else None,
                }
            )

        primary_voc = next((v for v in voc_statuses if v["id"] == DEFAULT_VOCODER_ID), voc_statuses[0])
        any_voc_ready = any_voc_installed or (self.get_installed_vocoder_dir() is not None)
        installed_banks = self._scan_installed_singers(catalog_by_id, any_voc_ready)
        installed_by_id = {b["id"]: b for b in installed_banks}

        enriched_catalog: list[dict[str, Any]] = []
        for c in catalog_snap:
            bid = c["id"]
            inst = installed_by_id.get(bid)
            dl = downloads_snap.get(bid)
            entry = dict(c)
            vs_i18n = entry.pop("voice_style_i18n", None)
            lic_i18n = entry.pop("license_summary_i18n", None)
            entry["voice_style"] = _localize_voice_style(
                bid,
                str(entry.get("voice_style", "")),
                is_local=False,
                i18n_map=vs_i18n,
            )
            entry["license_summary"] = _localize_license_summary(
                bid,
                str(entry.get("license_summary", "")),
                kind="singer",
                is_local=False,
                i18n_map=lic_i18n,
            )
            entry["installed"] = inst is not None
            entry["is_local"] = False
            entry["speakers"] = inst["speakers"] if inst else []
            entry["download_state"] = dl["status"] if dl else ("completed" if inst else "idle")
            entry["progress_percent"] = dl["progress_percent"] if dl else (100.0 if inst else 0.0)
            enriched_catalog.append(entry)

        active_download = downloads_snap.get(active_id) if active_id else None

        return {
            "vocoder": primary_voc,
            "vocoders": voc_statuses,
            "onnx_ready": onnx_ready,
            "onnx_providers": onnx_providers,
            "installed_banks": installed_banks,
            "catalog": enriched_catalog,
            "downloads": downloads_snap,
            "active_download": active_download,
            "queue": queue_ids,
            "catalog_source": catalog_source,
            "last_refreshed_at": last_refreshed_at,
            "error": last_error,
        }

    def refresh_remote_catalog(self, use_mirrors: bool = False) -> dict[str, Any]:
        """Try fetching remote voicebanks-catalog.json; mirror fallback requires >= 2 distinct apex consensus."""
        refreshed = False
        err_msg: Optional[str] = None

        def _fetch_and_validate(url: str) -> tuple[list[dict[str, Any]], Optional[list[dict[str, Any]]]]:
            with _open_public_https(url, timeout=METADATA_TIMEOUT_SEC) as resp:
                raw = resp.read(MAX_CATALOG_BYTES + 1)
            if len(raw) > MAX_CATALOG_BYTES:
                raise ValueError(t("vb.error.remote_catalog_too_large"))
            parsed = json.loads(raw.decode("utf-8"))
            return _validate_remote_catalog_payload(parsed)

        # 1. Direct canonical upstream fetch first
        try:
            singers, vocoders = _fetch_and_validate(REMOTE_CATALOG_URL)
            with self._lock:
                self._catalog = singers
                if vocoders:
                    self._vocoders = vocoders
                self._catalog_source = "remote"
                self._last_refreshed_at = time.time()
                self._last_error = None
            refreshed = True
        except Exception as exc:
            err_msg = str(exc) or t("vb.error.remote_refresh_failed")
            logger.info("Direct remote voicebank catalog fetch skipped: %s", err_msg)

        # 2. Opt-in mirror fallback requires >= 2 distinct apex-domain mirrors agreeing on exact canonical SHA-256
        if not refreshed and use_mirrors:
            mirror_urls = build_candidate_urls(REMOTE_CATALOG_URL, mirror_kind="github", use_mirrors=True)[1:]
            voters_by_digest: dict[str, set[str]] = {}
            payload_by_digest: dict[str, tuple[list[dict[str, Any]], Optional[list[dict[str, Any]]]]] = {}
            for url in mirror_urls:
                host = (urllib.parse.urlsplit(url).hostname or "").lower()
                if not host:
                    continue
                apex = _mirror_apex(host)
                try:
                    singers, vocoders = _fetch_and_validate(url)
                    canonical = json.dumps(
                        {"singers": singers, "vocoders": vocoders},
                        sort_keys=True,
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ).encode("utf-8")
                    digest = hashlib.sha256(canonical).hexdigest()
                    voters = voters_by_digest.setdefault(digest, set())
                    voters.add(apex)
                    payload_by_digest.setdefault(digest, (singers, vocoders))
                    if len(voters) >= 2:
                        win_singers, win_vocoders = payload_by_digest[digest]
                        with self._lock:
                            self._catalog = win_singers
                            if win_vocoders:
                                self._vocoders = win_vocoders
                            self._catalog_source = "remote_mirrors"
                            self._last_refreshed_at = time.time()
                            self._last_error = None
                        refreshed = True
                        break
                except Exception as exc:
                    err_msg = str(exc) or err_msg
                    logger.info("Mirror voicebank catalog fetch skipped (%s): %s", host, exc)
                    continue
            if not refreshed:
                err_msg = t("vb.notice.mirror_consensus_failed")

        if not refreshed:
            with self._lock:
                self._last_error = None  # Silent fallback: preserve built-in catalog cleanly
        state = self.get_catalog_state()
        state["refreshed"] = refreshed
        if not refreshed and err_msg:
            state["refresh_notice"] = err_msg
        return state

    def enqueue_downloads(self, bank_ids: list[str], use_mirrors: bool = True) -> dict[str, Any]:
        """Enqueue one or more catalog voicebanks/vocoders for background download.

        If any selected singer requires a shared vocoder that is not installed or already queued,
        pc_nsf_hifigan is automatically prepended to the queue.
        """
        req_lang = get_current_lang()
        if not isinstance(bank_ids, list) or not bank_ids:
            raise ValueError(t("vb.error.select_at_least_one"))

        clean_ids: list[str] = []
        for raw in bank_ids:
            bid = validate_bank_id(raw)
            if bid not in clean_ids:
                clean_ids.append(bid)

        vb_root = get_voicebanks_dir(create=True)
        if vb_root is None:
            raise ValueError(t("vb.error.storage_dir_unavailable"))

        vocoder_installed = self._any_vocoder_installed() is not None

        with self._lock:
            to_add: list[tuple[str, dict[str, Any], str]] = []
            need_default_vocoder = False
            for bid in clean_ids:
                if bid in self._uninstalling:
                    raise ValueError(t("vb.error.bank_uninstalling", bank_id=bid))
                if bid in self._importing:
                    raise ValueError(t("vb.error.bank_importing", bank_id=bid))
                entry, kind = self._get_entry_unlocked(bid)
                if entry is None:
                    raise ValueError(t("vb.error.bank_not_in_catalog", bank_id=bid))
                to_add.append((bid, entry, kind))
                if kind == "singer" and entry.get("requires_vocoder", True) and not vocoder_installed:
                    need_default_vocoder = True

            # Prepend shared vocoder pc_nsf_hifigan when needed and not already active/queued
            queued_set = {item[0] for item in self._queue}
            if self._active_bank_id:
                queued_set.add(self._active_bank_id)

            if (
                need_default_vocoder
                and DEFAULT_VOCODER_ID not in queued_set
                and not any(bid == DEFAULT_VOCODER_ID for bid, _, _ in to_add)
            ):
                voc_entry, voc_kind = self._get_entry_unlocked(DEFAULT_VOCODER_ID)
                if voc_entry is not None:
                    to_add.insert(0, (DEFAULT_VOCODER_ID, voc_entry, voc_kind))

            # Place vocoder ahead of any newly queued singers if prepended
            for bid, entry, kind in to_add:
                if bid in queued_set:
                    continue
                if kind == "vocoder":
                    self._queue.insert(0, (bid, bool(use_mirrors), req_lang))
                else:
                    self._queue.append((bid, bool(use_mirrors), req_lang))
                queued_set.add(bid)
                self._downloads[bid] = {
                    "bank_id": bid,
                    "name": entry["name"],
                    "kind": kind,
                    "status": "queued",
                    "received_bytes": 0,
                    "total_bytes": int(entry.get("size_bytes", 0)),
                    "progress_percent": 0.0,
                    "error": None,
                    "source": None,
                }

            self._ensure_worker_unlocked()

        return self.get_catalog_state()

    def _ensure_worker_unlocked(self) -> None:
        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._wakeup.set()
            return
        self._wakeup.set()
        t = threading.Thread(target=self._worker_loop, name="utatan-voicebank-dl", daemon=True)
        self._worker_thread = t
        t.start()

    def cancel_download(self, bank_id: Optional[str] = None) -> dict[str, Any]:
        """Cancel a specific queued/active download or all downloads, cleaning up .part files."""
        target_id: Optional[str] = None
        if bank_id is not None and str(bank_id).strip():
            target_id = validate_bank_id(str(bank_id).strip())

        cancelled_ids: list[str] = []
        resp_to_close: Optional[Any] = None
        with self._lock:
            if target_id is None:
                for item in self._queue:
                    bid = item[0]
                    cancelled_ids.append(bid)
                    if bid in self._downloads:
                        self._downloads[bid]["status"] = "cancelled"
                        self._downloads[bid]["error"] = None
                        self._downloads[bid]["received_bytes"] = 0
                        self._downloads[bid]["progress_percent"] = 0.0
                self._queue.clear()
                if self._active_bank_id and self._active_cancel is not None:
                    self._active_cancel.set()
                    resp_to_close = self._active_response
                    cancelled_ids.append(self._active_bank_id)
            else:
                new_q: list[tuple[str, bool, str]] = []
                for item in self._queue:
                    bid = item[0]
                    if bid == target_id:
                        cancelled_ids.append(bid)
                        if bid in self._downloads:
                            self._downloads[bid]["status"] = "cancelled"
                            self._downloads[bid]["error"] = None
                            self._downloads[bid]["received_bytes"] = 0
                            self._downloads[bid]["progress_percent"] = 0.0
                    else:
                        new_q.append(
                            (bid, item[1], item[2] if len(item) > 2 else get_current_lang())
                        )
                self._queue = new_q
                if self._active_bank_id == target_id and self._active_cancel is not None:
                    self._active_cancel.set()
                    resp_to_close = self._active_response
                    cancelled_ids.append(target_id)

        # Immediately abort any stalled active HTTP stream outside lock
        if resp_to_close is not None:
            try:
                fp = getattr(resp_to_close, "fp", None)
                raw = getattr(fp, "raw", None) if fp is not None else None
                sock = getattr(raw, "_sock", None) if raw is not None else None
                if sock is not None:
                    sock.close()
            except Exception:
                pass
            try:
                resp_to_close.close()
            except Exception:
                pass

        # Clean up any leftover .part files for cancelled items outside lock
        self._cleanup_part_files(cancelled_ids)
        return self.get_catalog_state()

    def _cleanup_part_files(self, bank_ids: list[str]) -> None:
        vb_root = get_voicebanks_dir(create=False)
        if vb_root is None:
            return
        dl_dir = vb_root / ".downloads"
        if not dl_dir.is_dir() or _is_reparse_or_symlink(dl_dir):
            return
        for bid in bank_ids:
            for part in dl_dir.glob(f"{bid}.*.part"):
                try:
                    if not _is_reparse_or_symlink(part):
                        part.unlink(missing_ok=True)
                except OSError:
                    pass

    def _worker_loop(self) -> None:
        while True:
            job: Optional[tuple[str, bool, str, dict[str, Any], str, threading.Event]] = None
            with self._lock:
                while self._queue:
                    queued = self._queue.pop(0)
                    bid, use_mirrors = queued[0], queued[1]
                    job_lang = queued[2] if len(queued) > 2 else get_current_lang()
                    entry, kind = self._get_entry_unlocked(bid)
                    if entry is None:
                        continue
                    cancel_ev = threading.Event()
                    self._active_bank_id = bid
                    self._active_cancel = cancel_ev
                    self._downloads[bid] = {
                        "bank_id": bid,
                        "name": entry["name"],
                        "kind": kind,
                        "status": "downloading",
                        "received_bytes": 0,
                        "total_bytes": int(entry.get("size_bytes", 0)),
                        "progress_percent": 0.0,
                        "error": None,
                        "source": None,
                    }
                    job = (bid, use_mirrors, job_lang, entry, kind, cancel_ev)
                    break
                if job is None:
                    self._active_bank_id = None
                    self._active_cancel = None
                    self._worker_thread = None
                    self._wakeup.clear()
                    return

            bid, use_mirrors, job_lang, entry, kind, cancel_ev = job
            with lang_context(job_lang):
                self._run_download_job(bid, use_mirrors, entry, kind, cancel_ev)

    def _run_download_job(
        self,
        bank_id: str,
        use_mirrors: bool,
        entry: dict[str, Any],
        kind: str,
        cancel_ev: threading.Event,
    ) -> None:
        part_path: Optional[Path] = None
        stage_dir: Optional[Path] = None
        try:
            vb_root = get_voicebanks_dir(create=True)
            if vb_root is None:
                raise ValueError(t("vb.error.storage_dir_unavailable"))
            dl_dir = vb_root / ".downloads"
            dl_dir.mkdir(parents=True, exist_ok=True)
            _assert_private_path(dl_dir, expect_dir=True)

            job_tag = uuid.uuid4().hex[:10]
            part_path = dl_dir / f"{bank_id}.{job_tag}.part"
            stage_dir = dl_dir / f"stage_{bank_id}_{job_tag}"

            candidates = build_candidate_urls(
                entry["download_url"],
                mirror_kind=str(entry.get("mirror_kind", "github")),
                use_mirrors=use_mirrors,
            )
            declared_size = int(entry.get("size_bytes", 0))
            downloaded = False
            last_err: Optional[Exception] = None

            for url in candidates:
                if cancel_ev.is_set():
                    raise InterruptedError(t("vb.error.download_cancelled"))
                source_host = urllib.parse.urlsplit(url).hostname or ""
                with self._lock:
                    if bank_id in self._downloads:
                        self._downloads[bank_id]["status"] = "downloading"
                        self._downloads[bank_id]["received_bytes"] = 0
                        self._downloads[bank_id]["total_bytes"] = declared_size
                        self._downloads[bank_id]["progress_percent"] = 0.0
                        self._downloads[bank_id]["source"] = source_host
                        self._downloads[bank_id]["error"] = None

                try:
                    received = 0
                    with _open_public_https(url, timeout=STREAM_TIMEOUT_SEC) as resp:
                        with self._lock:
                            self._active_response = resp
                        try:
                            if cancel_ev.is_set():
                                raise InterruptedError(t("vb.error.download_cancelled"))
                            hdr_len = resp.headers.get("Content-Length")
                            total_bytes = declared_size
                            if hdr_len and hdr_len.isdigit():
                                parsed_len = int(hdr_len)
                                if parsed_len > MAX_DOWNLOAD_BYTES:
                                    raise ValueError(t("vb.error.server_content_length_limit"))
                                if parsed_len > 0:
                                    total_bytes = parsed_len

                            with part_path.open("wb") as fh:
                                while True:
                                    if cancel_ev.is_set():
                                        raise InterruptedError(t("vb.error.download_cancelled"))
                                    try:
                                        chunk = resp.read(64 * 1024)
                                    except Exception:
                                        if cancel_ev.is_set():
                                            raise InterruptedError(t("vb.error.download_cancelled"))
                                        raise
                                    if not chunk:
                                        break
                                    received += len(chunk)
                                    if received > MAX_DOWNLOAD_BYTES:
                                        raise ValueError(t("vb.error.download_size_limit"))
                                    fh.write(chunk)
                                    pct = (
                                        min(99.0, round((received / total_bytes) * 100.0, 1))
                                        if total_bytes > 0
                                        else 0.0
                                    )
                                    with self._lock:
                                        if bank_id in self._downloads:
                                            self._downloads[bank_id]["received_bytes"] = received
                                            self._downloads[bank_id]["total_bytes"] = max(total_bytes, received)
                                            self._downloads[bank_id]["progress_percent"] = pct
                        finally:
                            with self._lock:
                                if self._active_response is resp:
                                    self._active_response = None

                    if cancel_ev.is_set():
                        raise InterruptedError(t("vb.error.download_cancelled"))
                    if received <= 0:
                        raise ValueError(t("vb.error.download_empty_file"))
                    if not zipfile.is_zipfile(part_path):
                        raise ValueError(t("vb.error.download_invalid_archive"))
                    downloaded = True
                    break
                except InterruptedError:
                    raise
                except Exception as exc:
                    if cancel_ev.is_set():
                        raise InterruptedError(t("vb.error.download_cancelled")) from exc
                    last_err = exc
                    logger.warning("Download attempt failed for %s via %s: %s", bank_id, source_host, exc)
                    try:
                        part_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    continue

            if not downloaded:
                raise ValueError(str(last_err) if last_err else t("vb.error.all_sources_failed"))

            if cancel_ev.is_set():
                raise InterruptedError(t("vb.error.download_cancelled"))

            with self._lock:
                if bank_id in self._downloads:
                    self._downloads[bank_id]["status"] = "extracting"
                    self._downloads[bank_id]["progress_percent"] = 99.0

            extracted_root = _extract_archive_with_nesting(
                part_path,
                stage_dir,
                kind=kind,
                cancel_ev=cancel_ev,
            )

            if cancel_ev.is_set():
                raise InterruptedError(t("vb.error.download_cancelled"))

            self._install_staged_directory(
                extracted_root,
                bank_id=bank_id,
                kind=kind,
                catalog_entry=entry if kind == "singer" else None,
                is_local=False,
            )

            with self._lock:
                if bank_id in self._downloads:
                    total_final = int(self._downloads[bank_id].get("total_bytes") or declared_size)
                    self._downloads[bank_id]["status"] = "completed"
                    self._downloads[bank_id]["received_bytes"] = total_final
                    self._downloads[bank_id]["progress_percent"] = 100.0
                    self._downloads[bank_id]["error"] = None

        except InterruptedError:
            with self._lock:
                if bank_id in self._downloads:
                    self._downloads[bank_id]["status"] = "cancelled"
                    self._downloads[bank_id]["received_bytes"] = 0
                    self._downloads[bank_id]["progress_percent"] = 0.0
                    self._downloads[bank_id]["error"] = None
        except Exception as exc:
            logger.warning("Voicebank download failed (%s): %s", bank_id, exc)
            with self._lock:
                if bank_id in self._downloads:
                    self._downloads[bank_id]["status"] = "error"
                    self._downloads[bank_id]["error"] = str(exc) or t("vb.error.download_or_extract_failed")
        finally:
            if part_path is not None and os.path.lexists(part_path):
                try:
                    part_path.unlink(missing_ok=True)
                except OSError:
                    pass
            if stage_dir is not None and os.path.lexists(stage_dir):
                shutil.rmtree(stage_dir, ignore_errors=True)
            with self._lock:
                if self._active_bank_id == bank_id:
                    self._active_bank_id = None
                    self._active_cancel = None
                    self._active_response = None

    def _install_staged_directory(
        self,
        source_root: Path,
        *,
        bank_id: str,
        kind: str,
        catalog_entry: Optional[dict[str, Any]],
        is_local: bool,
    ) -> dict[str, Any]:
        """Atomically move a staged singer or vocoder directory into voicebanks/singers or vocoders."""
        validate_bank_id(bank_id)
        vb_root = get_voicebanks_dir(create=True)
        if vb_root is None:
            raise ValueError(t("vb.error.storage_dir_unavailable"))

        category_dir = vb_root / ("vocoders" if kind == "vocoder" else "singers")
        category_dir.mkdir(parents=True, exist_ok=True)
        _assert_private_path(category_dir, expect_dir=True)

        final_dir = category_dir / bank_id
        tmp_dir = category_dir / f".staging_{bank_id}_{uuid.uuid4().hex[:8]}"
        backup_dir = category_dir / f".old_{bank_id}_{uuid.uuid4().hex[:8]}"

        def _safe_copy(src_file: str, dst_file: str) -> str:
            if _is_reparse_or_symlink(Path(src_file)):
                raise ValueError(t("vb.error.copy_symlink_rejected"))
            return shutil.copy2(src_file, dst_file)

        try:
            shutil.copytree(
                source_root,
                tmp_dir,
                symlinks=False,
                ignore=shutil.ignore_patterns("__MACOSX", "._*"),
                copy_function=_safe_copy,
            )
            info: dict[str, Any] = {}
            if kind == "singer":
                info = inspect_voicebank_dir(tmp_dir, bank_id, catalog_entry=catalog_entry)
                info["is_local"] = is_local
                info["installed_at"] = time.time()
                (tmp_dir / _BANK_META_FILE).write_text(
                    json.dumps(info, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            else:
                info = {
                    "id": bank_id,
                    "installed_at": time.time(),
                    "size_bytes": _compute_dir_size(tmp_dir),
                }
                (tmp_dir / _BANK_META_FILE).write_text(
                    json.dumps(info, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

            if os.path.lexists(final_dir):
                _assert_private_path(final_dir, expect_dir=True)
                os.replace(final_dir, backup_dir)
            os.replace(tmp_dir, final_dir)
        except Exception:
            if os.path.lexists(backup_dir) and not os.path.lexists(final_dir):
                try:
                    os.replace(backup_dir, final_dir)
                except OSError:
                    pass
            raise
        finally:
            if os.path.lexists(tmp_dir):
                shutil.rmtree(tmp_dir, ignore_errors=True)
            if os.path.lexists(backup_dir):
                shutil.rmtree(backup_dir, ignore_errors=True)

        self._notify_bank_changed(bank_id)
        return info

    def import_local_bank(self, path: Path) -> dict[str, Any]:
        """Import a local DiffSinger .zip/.oudep archive or extracted folder into voicebanks/singers/."""
        src = Path(path)
        if not os.path.lexists(src):
            raise FileNotFoundError(t("vb.error.local_path_not_found"))
        if _is_reparse_or_symlink(src):
            raise ValueError(t("vb.error.symlink_path_rejected"))

        vb_root = get_voicebanks_dir(create=True)
        if vb_root is None:
            raise ValueError(t("vb.error.storage_dir_unavailable"))

        singers_root = vb_root / "singers"
        singers_root.mkdir(parents=True, exist_ok=True)

        dl_dir = vb_root / ".downloads"
        dl_dir.mkdir(parents=True, exist_ok=True)
        stage_dir = dl_dir / f"import_{uuid.uuid4().hex[:10]}"
        reserved_bank_id: Optional[str] = None

        try:
            if src.is_file():
                _assert_safe_local_file(src)
                if src.suffix.lower() not in (".zip", ".oudep"):
                    raise ValueError(t("vb.error.local_archive_format_unsupported"))
                if src.stat().st_size > MAX_DOWNLOAD_BYTES:
                    raise ValueError(t("vb.error.local_archive_size_limit"))
                extracted_root = _extract_archive_with_nesting(src, stage_dir, kind="singer")
                hint_name = _read_character_meta(extracted_root)[0] or src.stem
            elif src.is_dir():
                _assert_safe_local_dir(src)
                files = _safe_walk_no_symlinks(src)
                if len(files) > MAX_ZIP_ENTRIES:
                    raise ValueError(t("vb.error.local_dir_file_count_limit"))
                total_sz = sum(f.stat().st_size for f in files)
                if total_sz > MAX_EXTRACTED_BYTES:
                    raise ValueError(t("vb.error.local_dir_size_limit"))
                located = _locate_voicebank_root(src)
                if located is None:
                    raise ValueError(t("vb.error.local_dir_missing_bank"))
                extracted_root = located
                hint_name = _read_character_meta(extracted_root)[0] or located.name or src.name
            else:
                raise ValueError(t("vb.error.local_path_type_unsupported"))

            with self._lock:
                existing_ids = {
                    p.name
                    for p in singers_root.iterdir()
                    if p.is_dir() and BANK_ID_RE.fullmatch(p.name)
                }
                existing_ids.update(self._importing)
                existing_ids.update(self._uninstalling)
                existing_ids.update(item[0] for item in self._queue)
                if self._active_bank_id:
                    existing_ids.add(self._active_bank_id)
                bank_id = _slugify_bank_id(hint_name, existing_ids)
                self._importing.add(bank_id)
                reserved_bank_id = bank_id

            info = self._install_staged_directory(
                extracted_root,
                bank_id=bank_id,
                kind="singer",
                catalog_entry=None,
                is_local=True,
            )
            info["vocoder_ready"] = bool(
                info.get("has_local_vocoder")
                or self.get_installed_vocoder_dir() is not None
                or not info.get("requires_vocoder")
            )
            return info
        finally:
            if reserved_bank_id is not None:
                with self._lock:
                    self._importing.discard(reserved_bank_id)
            if os.path.lexists(stage_dir):
                shutil.rmtree(stage_dir, ignore_errors=True)

    def uninstall_bank(self, bank_id: str) -> bool:
        """Strictly validate bank_id and remove an installed singer or vocoder directory."""
        validate_bank_id(bank_id)

        with self._lock:
            if self._active_bank_id == bank_id:
                raise ValueError(t("vb.error.uninstall_while_downloading"))
            if bank_id in self._importing:
                raise ValueError(t("vb.error.uninstall_while_importing"))
            if bank_id in self._uninstalling:
                raise ValueError(t("vb.error.uninstall_already_in_progress"))
            self._uninstalling.add(bank_id)
            self._queue = [item for item in self._queue if item[0] != bank_id]
            self._downloads.pop(bank_id, None)

        removed = False
        try:
            # Release ONNX sessions & file handles BEFORE deleting files on Windows
            self._notify_bank_changed(bank_id)

            vb_root = get_voicebanks_dir(create=False)
            if vb_root is None:
                return False

            for category in ("singers", "vocoders"):
                cat_dir = vb_root / category
                if not cat_dir.is_dir() or _is_reparse_or_symlink(cat_dir):
                    continue
                target = cat_dir / bank_id
                if not os.path.lexists(target):
                    continue
                _assert_private_path(target, expect_dir=True)
                resolved_cat = cat_dir.resolve()
                resolved_target = target.resolve()
                try:
                    resolved_target.relative_to(resolved_cat)
                except ValueError as exc:
                    raise ValueError(t("vb.error.uninstall_path_escape")) from exc
                if resolved_target == resolved_cat:
                    raise ValueError(t("vb.error.uninstall_path_invalid"))
                shutil.rmtree(target)
                removed = True
        finally:
            if removed:
                self._notify_bank_changed(bank_id)
            with self._lock:
                self._uninstalling.discard(bank_id)

        return removed


voicebank_manager = VoicebankManager()
