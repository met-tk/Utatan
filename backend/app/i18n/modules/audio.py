"""Audio synthesis engine and compute runtime i18n messages (zh / ja / en)."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    # --- DiffSinger ONNX engine ---
    "audio.ds.bank_not_installed": {
        "zh": "声库未安装: {bank_id}",
        "ja": "ボイスバンクが未インストールです: {bank_id}",
        "en": "Voicebank is not installed: {bank_id}",
    },
    "audio.ds.missing_acoustic_model": {
        "zh": "声库 {bank_id} 缺少声学模型 (acoustic.onnx / model.onnx)",
        "ja": "ボイスバンク {bank_id} に音響モデル (acoustic.onnx / model.onnx) がありません",
        "en": "Voicebank {bank_id} is missing an acoustic model (acoustic.onnx / model.onnx)",
    },
    "audio.ds.missing_shared_vocoder": {
        "zh": "尚未安装共享声码器 pc_nsf_hifigan，请先在声库中心下载",
        "ja": "共有ボコーダー pc_nsf_hifigan が未インストールです。先にボイスバンクハブからダウンロードしてください",
        "en": "Shared vocoder pc_nsf_hifigan is not installed. Please download it in the Voicebank Hub first",
    },
    "audio.ds.vocoder_missing_onnx": {
        "zh": "声码器目录缺少有效 ONNX 模型",
        "ja": "ボコーダーディレクトリに有効な ONNX モデルがありません",
        "en": "Vocoder directory is missing a valid ONNX model",
    },
    "audio.ds.no_active_notes": {
        "zh": "没有可供合成的有效音符",
        "ja": "合成可能な有効ノートがありません",
        "en": "No active notes available for synthesis",
    },
    "audio.ds.no_renderable_notes_in_window": {
        "zh": "有效时间窗内没有可渲染音符",
        "ja": "有効時間ウィンドウ内にレンダリング可能なノートがありません",
        "en": "No renderable notes inside the active time window",
    },
    "audio.ds.ort_unavailable_curves": {
        "zh": "ONNX Runtime 或 NumPy 不可用，无法执行 DiffSinger 曲线预测",
        "ja": "ONNX Runtime または NumPy が利用できないため、DiffSinger のカーブ予測を実行できません",
        "en": "ONNX Runtime or NumPy is unavailable; cannot run DiffSinger curve prediction",
    },
    "audio.ds.ort_unavailable_render": {
        "zh": "ONNX Runtime 或 NumPy 不可用，无法执行 DiffSinger 渲染",
        "ja": "ONNX Runtime または NumPy が利用できないため、DiffSinger のレンダリングを実行できません",
        "en": "ONNX Runtime or NumPy is unavailable; cannot run DiffSinger synthesis",
    },
    "audio.ds.acoustic_no_mel": {
        "zh": "声学模型未返回梅尔频谱输出",
        "ja": "音響モデルからメルスペクトログラム出力が返されませんでした",
        "en": "Acoustic model returned no mel-spectrogram output",
    },
    "audio.ds.acoustic_invalid_mel_shape": {
        "zh": "声学模型返回的梅尔频谱维度非法: {shape}",
        "ja": "音響モデルが返したメルスペクトログラムの形状が不正です: {shape}",
        "en": "Acoustic model returned an invalid mel-spectrogram shape: {shape}",
    },
    "audio.ds.vocoder_no_waveform": {
        "zh": "声码器未返回波形输出",
        "ja": "ボコーダーから波形出力が返されませんでした",
        "en": "Vocoder returned no waveform output",
    },
    # --- Embedded VOICEVOX Core engine ---
    "audio.voicevox.singer_sing_name": {
        "zh": "{character}（歌唱 · {style}）",
        "ja": "{character}（歌唱 · {style}）",
        "en": "{character} (Singing - {style})",
    },
    "audio.voicevox.singer_decode_name": {
        "zh": "{character}（{style}）",
        "ja": "{character}（{style}）",
        "en": "{character} ({style})",
    },
    "audio.voicevox.runtime_dir_missing": {
        "zh": "内置 VOICEVOX 运行时目录缺失",
        "ja": "内蔵 VOICEVOX ランタイムディレクトリが見つかりません",
        "en": "Embedded VOICEVOX runtime directory is missing",
    },
    "audio.voicevox.ort_dll_missing": {
        "zh": "内置运行时中未找到 voicevox_onnxruntime.dll",
        "ja": "内蔵ランタイム内に voicevox_onnxruntime.dll が見つかりません",
        "en": "voicevox_onnxruntime.dll not found in embedded runtime",
    },
    "audio.voicevox.openjtalk_dic_missing": {
        "zh": "内置运行时中未找到 OpenJTalk 词典",
        "ja": "内蔵ランタイム内に OpenJTalk 辞書が見つかりません",
        "en": "OpenJTalk dictionary not found in embedded runtime",
    },
    "audio.voicevox.vvm_missing": {
        "zh": "内置运行时中未找到歌唱 .vvm 模型（如 s0.vvm）",
        "ja": "内蔵ランタイム内に歌唱用 .vvm モデル（s0.vvm 等）が見つかりません",
        "en": "No singing .vvm model (e.g. s0.vvm) found in embedded runtime",
    },
    "audio.voicevox.vvm_no_singing_styles": {
        "zh": "已加载的 .vvm 模型不包含任何歌唱声线",
        "ja": "読み込まれた .vvm モデルに歌唱スタイルが含まれていません",
        "en": "Loaded .vvm models contain zero singing styles",
    },
    "audio.voicevox.init_failed": {
        "zh": "内置 AI 歌唱运行时初始化失败",
        "ja": "内蔵 AI 歌唱ランタイムの初期化に失敗しました",
        "en": "Embedded AI singing runtime failed to initialize",
    },
    "audio.voicevox.engine_unavailable": {
        "zh": "内置 AI 歌唱引擎不可用",
        "ja": "内蔵 AI 歌唱エンジンは利用できません",
        "en": "Embedded AI singing engine is not available",
    },
    "audio.voicevox.no_active_notes": {
        "zh": "没有可供合成的有效音符",
        "ja": "合成可能な有効ノートがありません",
        "en": "No active notes to synthesize",
    },
    "audio.voicevox.no_renderable_notes": {
        "zh": "有效时间窗内没有可渲染音符",
        "ja": "有効時間ウィンドウ内にレンダリング可能なノートがありません",
        "en": "No renderable notes inside active window",
    },
    "audio.voicevox.curve_predict_failed": {
        "zh": "内置 AI 曲线预测失败",
        "ja": "内蔵 AI のカーブ予測に失敗しました",
        "en": "Embedded AI curve prediction failed",
    },
    "audio.voicevox.synthesis_failed": {
        "zh": "内置 AI 歌唱合成失败",
        "ja": "内蔵 AI の歌唱合成に失敗しました",
        "en": "Embedded AI singing synthesis failed",
    },
    # --- Local VOICEVOX HTTP bridge ---
    "audio.voicevox_bridge.redirect_forbidden": {
        "zh": "本地 VOICEVOX 桥接禁止 HTTP 重定向",
        "ja": "ローカル VOICEVOX ブリッジでは HTTP リダイレクトが禁止されています",
        "en": "HTTP redirects are not permitted for local VOICEVOX bridge",
    },
    "audio.voicevox_bridge.response_too_large": {
        "zh": "VOICEVOX 响应体积超出安全上限",
        "ja": "VOICEVOX のレスポンスサイズが安全上限を超えています",
        "en": "VOICEVOX response exceeded safety size limit",
    },
    "audio.voicevox_bridge.no_notes": {
        "zh": "没有可供合成的音符",
        "ja": "合成するノートがありません",
        "en": "No notes to synthesize",
    },
    "audio.voicevox_bridge.default_singer_name": {
        "zh": "歌手",
        "ja": "シンガー",
        "en": "Singer",
    },
}
