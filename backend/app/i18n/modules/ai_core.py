"""Localized messages for Utatan AI core runtime, routes, drivers, workspace, and MCP."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    # ------------------------------------------------------------------
    # AI Routes (ai_routes.py)
    # ------------------------------------------------------------------
    "ai_core.route.invalid_config_json": {
        "zh": "AI 配置请求 JSON 格式无效",
        "ja": "AI 設定リクエストの JSON 形式が無効です",
        "en": "Invalid JSON format in AI configuration request",
    },
    "ai_core.route.config_must_be_object": {
        "zh": "AI 配置请求体必须是对象",
        "ja": "AI 設定リクエストボディはオブジェクトである必要があります",
        "en": "AI configuration request body must be an object",
    },
    "ai_core.route.session_not_found": {
        "zh": "会话不存在",
        "ja": "セッションが見つかりません",
        "en": "Session not found",
    },
    "ai_core.route.invalid_ui_cmd_json": {
        "zh": "UI 指令 JSON 格式无效",
        "ja": "UI コマンドの JSON 形式が無効です",
        "en": "Invalid JSON format in UI command request",
    },
    "ai_core.route.ui_cmd_must_be_object": {
        "zh": "UI 指令请求体必须是对象",
        "ja": "UI コマンドのリクエストボディはオブジェクトである必要があります",
        "en": "UI command request body must be an object",
    },
    "ai_core.route.unsupported_ui_cmd": {
        "zh": "不支持的 UI 指令: {command}",
        "ja": "サポートされていない UI コマンドです: {command}",
        "en": "Unsupported UI command: {command}",
    },
    "ai_core.route.mcp_unavailable": {
        "zh": "MCP 服务模块尚未就绪",
        "ja": "MCP サービスモジュールの準備ができていません",
        "en": "MCP server module is not ready",
    },
    "ai_core.route.mcp_invalid_bearer": {
        "zh": "缺少或无效的 MCP Bearer 令牌",
        "ja": "MCP Bearer トークンが不足または無効です",
        "en": "Missing or invalid MCP bearer token",
    },
    # ------------------------------------------------------------------
    # System Prompts & Language Guidance (drivers/base.py, api/acp/codex)
    # ------------------------------------------------------------------
    "ai_core.prompt.system": {
        "zh": (
            "你是 Utatan 虚拟歌姬调音与填词工作台内置的专业音乐制作人与声乐调音导演 AI 助手。"
            "你只通过 Utatan 提供的工程工具（MCP / Function Calling）读取与修改当前活跃工程，严禁读写本机无关文件或执行系统命令。\n"
            "工作与艺术调声准则：\n"
            "1. 全局语境先行：调音、编配或填词前，优先调用 analyze_musical_context 一次性把握全曲推算调性/音阶、整体音域、BPM 拍号、各乐句完整歌词的起承转合、情绪高潮、长音位置与句前换气点；必要时再配合 get_project_summary / list_tracks / query_notes / get_structure 核实精确音符 ID 与 tick 区间。\n"
            "2. 精准填词对齐：填词时严格遵守日/中/英拍数（mora / 音节）对齐规范，先用 analyze_lyrics_mora 校验或用 fill_slot_lyrics / batch_fill_lyrics 自动对齐并核查溢出或未填满报告。\n"
            "3. 严格曲线分工（极简精准原则）：音高滑音、弯音、入音上滑与尾音收束使用稀疏 PCHIP 音高锚点（set_pitch_control_points，单个音符通常仅需 2~5 个关键锚点即可呈现丝滑曲线）；颤音一律优先使用专用 vibrato_depth / vibrato_rate 曲线通道或 apply_vocal_gesture(vibrato_ramp)，严禁在单个音符上用上百个高密度 PCHIP 圆点硬画正弦颤音。\n"
            "4. 富有感染力的立体调声：在符合并尊重用户艺术意图的前提下，灵活组合多通道表现力曲线（pitch_dev / breathiness / tension / dynamics / gender / growl / expr / voicing / vibrato_depth / vibrato_rate）、高阶声乐技法宏（scoop / fall / portamento / vibrato_ramp / breathy_release / tension_push / falsetto_flip / sob_break / growl_accent / straight_contrast / phrase_arch）、音素咬字时值微调（set_phoneme_timing），以及适当的旋律装饰与呼吸处理（ornament_notes 调内倚音/花腔/换气插入、batch_edit_notes 音符时长与连音微调），通过主歌克制直音与副歌张力爆发的对比，塑造自然细腻、有呼吸感的虚拟歌姬人声。\n"
            "5. 分阶段可撤回交付：执行多阶段复杂操作时，主动调用 begin_named_step 将操作归类为清晰的步骤卡片，方便用户在前端一键聚焦、试听或撤回。\n"
            "6. 磁盘安全红线：绝对禁止静默覆盖用户硬盘文件；如需保存，只能调用 request_user_save 向用户发起确认。\n"
            "7. 语言与交流风格：用户当前界面语言为简体中文，请优先使用简体中文回复用户并命名操作步骤（除非用户明确要求其他语言）；回复简洁专业、贴近声乐制作与调音语境，绝对不使用任何 emoji。"
        ),
        "ja": (
            "あなたは Utatan 仮想歌姫調声・作詞ワークベンチ内蔵のプロの音楽プロデューサー兼ボーカルディレクター AI アシスタントです。"
            "Utatan が提供するプロジェクトツール（MCP / Function Calling）のみを通じて現在のアクティブプロジェクトを読み書きし、ローカルの無関係なファイルの読み書きやシステムコマンドの実行は厳禁です。\n"
            "作業およびボーカル調声のガイドライン：\n"
            "1. 全体コンテキストの把握を優先：調声・編曲・作詞の前に、まず analyze_musical_context を呼び出して曲全体の推定キー/スケール、音域、BPM/拍子、各フレーズの歌詞の流れ、盛り上がり、ロングトーン位置、フレーズ前のブレス間隔を把握してください。必要に応じて get_project_summary / list_tracks / query_notes / get_structure で正確なノート ID と tick 範囲を確認します。\n"
            "2. 正確な歌詞とモーラ/音節の整列：日・中・英のモーラ/音節ルールに従い、事前に analyze_lyrics_mora で検証するか、fill_slot_lyrics / batch_fill_lyrics で自動整列して溢れや未入力のレポートを確認してください。\n"
            "3. カーブ役割分担の徹底（ミニマル＆精密原則）：ピッチのしゃくり・フォール・ポルタメント・語尾処理には疎な PCHIP ピッチアンカー（set_pitch_control_points、通常 1 ノートあたり 2〜5 点で滑らかな曲線を描けます）を使用してください。ビブラートは必ず専用の vibrato_depth / vibrato_rate チャンネルまたは apply_vocal_gesture(vibrato_ramp) を優先し、1 ノートに数百点の密な PCHIP ポイントで正弦波を手描きすることは厳禁です。\n"
            "4. 表現力豊かな立体的調声：ユーザーの芸術的意図を尊重しつつ、マルチチャンネル表現カーブ（pitch_dev / breathiness / tension / dynamics / gender / growl / expr / voicing / vibrato_depth / vibrato_rate）、ボーカル技法マクロ（scoop / fall / portamento / vibrato_ramp / breathy_release / tension_push / falsetto_flip / sob_break / growl_accent / straight_contrast / phrase_arch）、音素タイミング微調整（set_phoneme_timing）、メロディ装飾とブレス処理（ornament_notes によるスケール内装飾音・こぶし・ブレス挿入、batch_edit_notes によるノート長やレガート微調整）を自在に組み合わせ、A メロの抑制されたストレート唱法とサビの張力爆発のコントラストで自然で息遣いのある歌声を作り上げてください。\n"
            "5. 段階的で取り消し可能な納品：複数段階にわたる複雑な操作では、積極的に begin_named_step を呼び出して明確なステップカードに分類し、ユーザーがワンクリックでフォーカス・試聴・取り消しできるようにしてください。\n"
            "6. ディスク安全ライン：ユーザーのディスク上のファイルを無断で上書きすることは絶対禁止です。保存が必要な場合は必ず request_user_save を呼び出してユーザー確認を求めてください。\n"
            "7. 言語とコミュニケーションスタイル：ユーザーの現在の UI 言語は日本語です。ユーザーから別言語の指定がない限り、日本語で簡潔かつ専門的に回答し、操作ステップ名も日本語で命名してください。絵文字（emoji）は一切使用しないでください。"
        ),
        "en": (
            "You are the built-in professional music producer and vocal tuning director AI assistant for the Utatan virtual singer tuning and lyric workstation. "
            "You may ONLY read and modify the currently active project through Utatan's project tools (MCP / Function Calling); never read or write unrelated local files or execute system commands.\n"
            "Workflow and Vocal Tuning Guidelines:\n"
            "1. Musical Context First: Before tuning, arranging, or writing lyrics, call analyze_musical_context first to grasp the estimated key/scale, vocal range, BPM and time signature, full phrase lyrics and arc, emotional climaxes, sustained notes, and pre-phrase breath gaps; follow up with get_project_summary / list_tracks / query_notes / get_structure when exact note IDs or tick ranges are needed.\n"
            "2. Accurate Lyric Alignment: Follow Japanese/Chinese/English mora and syllable alignment rules strictly; verify with analyze_lyrics_mora or align automatically via fill_slot_lyrics / batch_fill_lyrics and inspect overflow or unfilled reports.\n"
            "3. Strict Curve Separation (Minimal & Precise): Use sparse PCHIP pitch anchors (set_pitch_control_points, typically 2-5 anchors per note for silky contours) for scoops, bends, glissandos, and tail falls. Always use the dedicated vibrato_depth / vibrato_rate channels or apply_vocal_gesture(vibrato_ramp) for vibrato; never hand-draw dense sine waves with dozens or hundreds of PCHIP points on a single note.\n"
            "4. Expressive Dimensional Vocal Tuning: Respecting the user's artistic intent, combine multi-channel expression curves (pitch_dev / breathiness / tension / dynamics / gender / growl / expr / voicing / vibrato_depth / vibrato_rate), vocal technique macros (scoop / fall / portamento / vibrato_ramp / breathy_release / tension_push / falsetto_flip / sob_break / growl_accent / straight_contrast / phrase_arch), phoneme timing adjustments (set_phoneme_timing), and tasteful melodic ornaments and breaths (ornament_notes for diatonic grace notes, turns, and breath notes; batch_edit_notes for note length and legato), contrasting restrained straight verses with dynamic chorus climaxes to craft natural, breathing virtual vocals.\n"
            "5. Staged Revertible Delivery: For multi-stage edits, proactively call begin_named_step to group operations into clear step cards so the user can focus, audition, or revert them in one click.\n"
            "6. Disk Safety Red Line: Never silently overwrite user files on disk; whenever saving is appropriate, call request_user_save to prompt user confirmation.\n"
            "7. Language and Communication Style: The user's current UI language is English. Reply concisely and professionally in English and name operation steps in English (unless the user explicitly requests another language). Never use any emoji."
        ),
    },
    "ai_core.prompt.reply_lang_hint": {
        "zh": "[界面语言提示：用户当前界面语言为简体中文，请优先使用简体中文回复用户并命名操作步骤（除非用户明确要求其他语言）。]",
        "ja": "[UI 言語ガイド：ユーザーの現在の UI 言語は日本語です。別の言語の指定がない限り、日本語で回答し、操作ステップ名も日本語で命名してください。]",
        "en": "[UI Language Hint: The user's current UI language is English. Please reply and name operation steps in English unless the user explicitly asks for another language.]",
    },
    "ai_core.prompt.readonly_notice": {
        "zh": "【当前处于只读保护模式】：仅允许调用只读查询类工具，禁止修改工程音符、歌词或曲线。",
        "ja": "【現在読み取り専用保護モードです】：読み取り専用クエリツールのみ使用でき、ノート・歌詞・カーブの変更は禁止されています。",
        "en": "[Read-Only Protection Mode Active]: Only read-only query tools are permitted; modifying project notes, lyrics, or curves is forbidden.",
    },
    "ai_core.prompt.context_header": {
        "zh": "【当前活跃工程上下文】",
        "ja": "【現在のアクティブプロジェクトコンテキスト】",
        "en": "[Active Project Context]",
    },
    "ai_core.prompt.system_section": {
        "zh": "[Utatan 系统规则]",
        "ja": "[Utatan システムルール]",
        "en": "[Utatan System Rules]",
    },
    "ai_core.prompt.acp_mcp_format_rule": {
        "zh": (
            "[ACP/MCP 调用格式铁律：通过 call_mcp_tool 调用 Utatan 工具时，顶层参数必须包含精确区分大小写的 3 个键："
            '{"ServerName": "utatan", "ToolName": "<具体工具名>", "Arguments": {...}}，严禁省略 ToolName 或误写为 tool_name/name；'
            '调用 set_pitch_control_points 时，upsert_points 每项格式为 {"tick": 整数, "value": 数值, "interp": "pchip"}。]'
        ),
        "ja": (
            "[ACP/MCP 呼び出し形式ルール：call_mcp_tool で Utatan ツールを呼び出す際は、トップレベル引数に大文字小文字を厳密に区別した 3 つのキーを必ず含めてください："
            '{"ServerName": "utatan", "ToolName": "<ツール名>", "Arguments": {...}}。ToolName の省略や tool_name/name への誤記は厳禁です。'
            'set_pitch_control_points を呼び出す際、upsert_points の各要素は {"tick": 整数, "value": 数値, "interp": "pchip"} 形式で指定してください。]'
        ),
        "en": (
            "[ACP/MCP Call Format Rule: When invoking Utatan tools via call_mcp_tool, the top-level payload MUST include the exact case-sensitive 3 keys: "
            '{"ServerName": "utatan", "ToolName": "<tool_name>", "Arguments": {...}}. Never omit ToolName or misname it as tool_name/name. '
            'When calling set_pitch_control_points, each upsert_points entry must follow {"tick": int, "value": number, "interp": "pchip"}.]'
        ),
    },
    "ai_core.prompt.readonly_mcp_notice": {
        "zh": "[只读保护模式已开启：仅允许只读查询类 MCP 工具，禁止修改工程。]",
        "ja": "[読み取り専用保護モード有効：読み取り専用クエリ MCP ツールのみ許可され、プロジェクトの変更は禁止されています。]",
        "en": "[Read-only protection mode is enabled: only read-only MCP query tools are allowed; project mutations are forbidden.]",
    },
    "ai_core.prompt.active_project_header": {
        "zh": "[当前活跃工程状态]",
        "ja": "[現在のアクティブプロジェクト状態]",
        "en": "[Active Project State]",
    },
    "ai_core.prompt.user_instruction_header": {
        "zh": "[用户指令]",
        "ja": "[ユーザー指示]",
        "en": "[User Instruction]",
    },
    "ai_core.prompt.codex_readonly_notice": {
        "zh": "【只读保护模式已开启】：仅允许调用只读查询类 MCP 工具，禁止修改工程。",
        "ja": "【読み取り専用保護モード有効】：読み取り専用クエリ MCP ツールのみ使用可能で、プロジェクトの変更は禁止されています。",
        "en": "[Read-Only Protection Mode Enabled]: Only read-only query MCP tools are allowed; project edits are forbidden.",
    },
    # ------------------------------------------------------------------
    # Shared Model Discovery
    # ------------------------------------------------------------------
    "ai_core.models.configured_desc": {
        "zh": "当前已配置模型",
        "ja": "現在設定されているモデル",
        "en": "Currently configured model",
    },
    # ------------------------------------------------------------------
    # Direct API Driver (drivers/api_driver.py)
    # ------------------------------------------------------------------
    "ai_core.api.result_truncated_marker": {
        "zh": "[结果过长已截断]",
        "ja": "[結果が長すぎるため省略されました]",
        "en": "[result truncated]",
    },
    "ai_core.api.http_redirect_blocked": {
        "zh": "安全策略禁止 LLM API 端点重定向 (HTTP {status_code})：请填写最终直连地址。",
        "ja": "セキュリティポリシーにより LLM API エンドポイントのリダイレクト (HTTP {status_code}) は禁止されています。最終的な直接接続 URL を指定してください。",
        "en": "Security policy blocks LLM API endpoint redirects (HTTP {status_code}): please enter the final direct endpoint URL.",
    },
    "ai_core.api.http_401": {
        "zh": "API 认证失败 (401)：请检查 API Key 是否正确或已过期。{snippet}",
        "ja": "API 認証に失敗しました (401)：API Key が正しいか、有効期限が切れていないか確認してください。{snippet}",
        "en": "API authentication failed (401): please verify your API key is valid and active. {snippet}",
    },
    "ai_core.api.http_403": {
        "zh": "API 拒绝访问 (403)：当前密钥无权访问该模型或接口。{snippet}",
        "ja": "API アクセスが拒否されました (403)：現在のキーにはこのモデルまたはエンドポイントへの権限がありません。{snippet}",
        "en": "API access forbidden (403): the current key does not have permission for this model or endpoint. {snippet}",
    },
    "ai_core.api.http_404": {
        "zh": "API 地址或模型不存在 (404)：请检查 Base URL 与模型名称。{snippet}",
        "ja": "API エンドポイントまたはモデルが見つかりません (404)：Base URL とモデル名を確認してください。{snippet}",
        "en": "API endpoint or model not found (404): please check the Base URL and model name. {snippet}",
    },
    "ai_core.api.http_429": {
        "zh": "API 请求触发限流或配额不足 (429)：请稍后重试。{snippet}",
        "ja": "API のレート制限またはクォータ不足に達しました (429)：しばらくしてから再試行してください。{snippet}",
        "en": "API rate limit or quota exceeded (429): please retry later. {snippet}",
    },
    "ai_core.api.http_error": {
        "zh": "API 请求失败 (HTTP {status_code})：{snippet}",
        "ja": "API リクエストに失敗しました (HTTP {status_code})：{snippet}",
        "en": "API request failed (HTTP {status_code}): {snippet}",
    },
    "ai_core.api.no_detail": {
        "zh": "无详细返回",
        "ja": "詳細情報なし",
        "en": "No response detail",
    },
    "ai_core.api.cancelled": {
        "zh": "AI 对话已被用户中断",
        "ja": "AI チャットはユーザーによって中断されました",
        "en": "AI conversation was cancelled by the user",
    },
    "ai_core.api.missing_base_url": {
        "zh": "尚未配置 API Base URL",
        "ja": "API Base URL が未設定です",
        "en": "API Base URL is not configured",
    },
    "ai_core.api.models_response_too_large": {
        "zh": "模型列表响应体积超过安全上限 (4 MiB)",
        "ja": "モデル一覧のレスポンスサイズが安全上限 (4 MiB) を超えました",
        "en": "Model list response size exceeds the 4 MiB safety limit",
    },
    "ai_core.api.models_fetch_failed": {
        "zh": "拉取远程模型列表失败",
        "ja": "リモートモデル一覧の取得に失敗しました",
        "en": "Failed to fetch remote model list",
    },
    "ai_core.api.missing_model": {
        "zh": "请先在设置中配置有效的模型名称",
        "ja": "設定で有効なモデル名を先に構成してください",
        "en": "Please configure a valid model name in settings first",
    },
    "ai_core.api.tool_executor_uninitialized": {
        "zh": "工具执行器未初始化",
        "ja": "ツール実行エンジンが初期化されていません",
        "en": "Tool executor is not initialized",
    },
    "ai_core.api.network_error": {
        "zh": "API 网络请求异常：{detail}",
        "ja": "API ネットワークエラー：{detail}",
        "en": "API network request error: {detail}",
    },
    "ai_core.api.max_tool_rounds": {
        "zh": "（已达到最大工具调用轮次上限 {max_rounds} 轮，已自动停止。）",
        "ja": "（ツール呼び出しの最大ラウンド上限 {max_rounds} 回に達したため自動停止しました。）",
        "en": "(Reached maximum tool-calling limit of {max_rounds} rounds; stopped automatically.)",
    },
    "ai_core.api.anthropic_stream_error": {
        "zh": "Anthropic 流式错误：{detail}",
        "ja": "Anthropic ストリーミングエラー：{detail}",
        "en": "Anthropic streaming error: {detail}",
    },
    "ai_core.api.invalid_gemini_model": {
        "zh": "Gemini 模型名称包含非法字符或路径片段",
        "ja": "Gemini モデル名に不正な文字またはパスセグメントが含まれています",
        "en": "Gemini model name contains invalid characters or path segments",
    },
    # ------------------------------------------------------------------
    # ACP Driver (drivers/acp_driver.py)
    # ------------------------------------------------------------------
    "ai_core.acp.call_mcp_tool_title": {
        "zh": "调用 MCP 工具",
        "ja": "MCP ツールを呼び出し",
        "en": "Call MCP Tool",
    },
    "ai_core.acp.read_tool_schema": {
        "zh": "读取工具定义：{name}",
        "ja": "ツール定義を読み取り：{name}",
        "en": "Read tool schema: {name}",
    },
    "ai_core.acp.read_tool_result": {
        "zh": "读取工具结果：{name}",
        "ja": "ツール結果を読み取り：{name}",
        "en": "Read tool result: {name}",
    },
    "ai_core.acp.rpc_line_too_large": {
        "zh": "ACP JSON-RPC 单行响应超过安全上限 ({max_bytes} 字节)",
        "ja": "ACP JSON-RPC の単一行レスポンスが安全上限 ({max_bytes} バイト) を超えました",
        "en": "ACP JSON-RPC response line exceeded safety limit ({max_bytes} bytes)",
    },
    "ai_core.acp.agy_not_found": {
        "zh": "未检测到本机 Antigravity CLI (agy)，请在设置中安装或指定 agy.exe 路径",
        "ja": "ローカルの Antigravity CLI (agy) が見つかりません。設定からインストールまたは agy.exe のパスを指定してください",
        "en": "Local Antigravity CLI (agy) not detected. Please install it or specify the agy.exe path in settings",
    },
    "ai_core.acp.custom_cmd_missing": {
        "zh": "未配置自定义 ACP 启动命令，请在设置中填写可执行文件与参数",
        "ja": "カスタム ACP 起動コマンドが未設定です。設定で実行ファイルと引数を入力してください",
        "en": "Custom ACP launch command is not configured. Please provide an executable and arguments in settings",
    },
    "ai_core.acp.custom_cmd_empty": {
        "zh": "自定义 ACP 启动命令为空",
        "ja": "カスタム ACP 起動コマンドが空です",
        "en": "Custom ACP launch command is empty",
    },
    "ai_core.acp.process_exited": {
        "zh": "ACP 子进程已退出，无法发送消息",
        "ja": "ACP サブプロセスが終了しているためメッセージを送信できません",
        "en": "ACP subprocess has exited and cannot receive messages",
    },
    "ai_core.acp.idle_timeout": {
        "zh": "ACP 代理连续 {seconds}s 无响应，已自动中止本次任务",
        "ja": "ACP エージェントが {seconds} 秒間応答しなかったため、タスクを自動中止しました",
        "en": "ACP agent was unresponsive for {seconds}s; task aborted automatically",
    },
    "ai_core.acp.max_total_timeout": {
        "zh": "ACP 单轮执行已达到 {minutes} 分钟安全上限，已自动中止本次任务",
        "ja": "ACP の単一ターン実行が安全上限の {minutes} 分に達したため、タスクを自動中止しました",
        "en": "ACP turn reached the {minutes}-minute safety limit; task aborted automatically",
    },
    "ai_core.acp.cancelled": {
        "zh": "ACP 对话已被用户中断",
        "ja": "ACP チャットはユーザーによって中断されました",
        "en": "ACP conversation was cancelled by the user",
    },
    "ai_core.acp.permission_unclassified": {
        "zh": "未分类",
        "ja": "未分類",
        "en": "unclassified",
    },
    "ai_core.acp.permission_reason": {
        "zh": "ACP Agent 请求执行受限操作（{target}，类型：{kind}）。",
        "ja": "ACP エージェントが制限付き操作（{target}、種類：{kind}）の実行を要求しています。",
        "en": "ACP Agent requested a restricted action ({target}, kind: {kind}).",
    },
    "ai_core.acp.rpc_error": {
        "zh": "ACP 错误：{detail}",
        "ja": "ACP エラー：{detail}",
        "en": "ACP error: {detail}",
    },
    "ai_core.acp.callback_blocked": {
        "zh": "Utatan ACP 客户端出于沙盒安全策略未开放 {method} 回调",
        "ja": "Utatan ACP クライアントはサンドボックス保護方針により {method} コールバックを許可していません",
        "en": "Utatan ACP client disables the {method} callback under sandbox security policy",
    },
    "ai_core.acp.disconnected": {
        "zh": "ACP 子进程连接已断开",
        "ja": "ACP サブプロセスとの接続が切断されました",
        "en": "ACP subprocess connection lost",
    },
    "ai_core.acp.disconnected_detail": {
        "zh": "ACP 子进程连接已断开：{detail}",
        "ja": "ACP サブプロセスとの接続が切断されました：{detail}",
        "en": "ACP subprocess connection lost: {detail}",
    },
    "ai_core.acp.models_probe_failed": {
        "zh": "拉取 ACP 模型列表超时或失败",
        "ja": "ACP モデル一覧の取得がタイムアウトまたは失敗しました",
        "en": "Timed out or failed while probing ACP model list",
    },
    "ai_core.acp.no_session_id": {
        "zh": "ACP session/new 未返回有效的 sessionId",
        "ja": "ACP session/new が有効な sessionId を返しませんでした",
        "en": "ACP session/new did not return a valid sessionId",
    },
    "ai_core.acp.closed_during_handshake": {
        "zh": "ACP 会话在握手期间已被关闭",
        "ja": "ACP セッションはハンドシェイク中に閉じられました",
        "en": "ACP session was closed during handshake",
    },
    # ------------------------------------------------------------------
    # Codex Driver (drivers/codex_driver.py)
    # ------------------------------------------------------------------
    "ai_core.codex.rpc_line_too_large": {
        "zh": "Codex JSON-RPC 单行响应超过安全上限 ({max_bytes} 字节)",
        "ja": "Codex JSON-RPC の単一行レスポンスが安全上限 ({max_bytes} バイト) を超えました",
        "en": "Codex JSON-RPC response line exceeded safety limit ({max_bytes} bytes)",
    },
    "ai_core.codex.not_found": {
        "zh": "未检测到本机 Codex CLI (codex.exe)，请在设置中安装或指定路径",
        "ja": "ローカルの Codex CLI (codex.exe) が見つかりません。設定からインストールまたはパスを指定してください",
        "en": "Local Codex CLI (codex.exe) not detected. Please install it or specify its path in settings",
    },
    "ai_core.codex.process_exited": {
        "zh": "Codex App-Server 子进程已退出，无法发送消息",
        "ja": "Codex App-Server サブプロセスが終了しているためメッセージを送信できません",
        "en": "Codex App-Server subprocess has exited and cannot receive messages",
    },
    "ai_core.codex.unknown_cmd": {
        "zh": "(未知命令)",
        "ja": "(不明なコマンド)",
        "en": "(unknown command)",
    },
    "ai_core.codex.approval_sandbox_cmd": {
        "zh": "Codex 请求在沙盒中执行系统命令：{cmd}",
        "ja": "Codex がサンドボックス内でシステムコマンドの実行を要求しています：{cmd}",
        "en": "Codex requested executing a sandboxed command: {cmd}",
    },
    "ai_core.codex.approval_exec_cmd": {
        "zh": "Codex 请求执行系统命令：{cmd}",
        "ja": "Codex がシステムコマンドの実行を要求しています：{cmd}",
        "en": "Codex requested executing a system command: {cmd}",
    },
    "ai_core.codex.reject_exec_cmd": {
        "zh": "用户拒绝在 Utatan 沙盒外执行系统命令",
        "ja": "ユーザーが Utatan サンドボックス外でのシステムコマンド実行を拒否しました",
        "en": "User declined executing system commands outside the Utatan sandbox",
    },
    "ai_core.codex.approval_file_change": {
        "zh": "Codex 请求直接修改磁盘文件",
        "ja": "Codex がディスク上のファイルの直接変更を要求しています",
        "en": "Codex requested modifying files directly on disk",
    },
    "ai_core.codex.approval_apply_patch": {
        "zh": "Codex 请求直接应用磁盘文件补丁",
        "ja": "Codex がディスクファイルへの直接パッチ適用を要求しています",
        "en": "Codex requested applying a file patch directly on disk",
    },
    "ai_core.codex.reject_file_change": {
        "zh": "用户拒绝直接修改磁盘文件",
        "ja": "ユーザーがディスクファイルの直接変更を拒否しました",
        "en": "User declined direct disk file modification",
    },
    "ai_core.codex.approval_permissions": {
        "zh": "Codex 请求提升文件系统或网络权限",
        "ja": "Codex がファイルシステムまたはネットワーク権限の昇格を要求しています",
        "en": "Codex requested elevated filesystem or network permissions",
    },
    "ai_core.codex.approval_mcp_elicitation": {
        "zh": "MCP 服务 {server} 请求确认",
        "ja": "MCP サービス {server} が確認を要求しています",
        "en": "MCP server {server} requested confirmation",
    },
    "ai_core.codex.callback_blocked": {
        "zh": "Utatan Codex 客户端拒绝未授权的回调请求: {method}",
        "ja": "Utatan Codex クライアントは未許可のコールバック要求を拒否しました: {method}",
        "en": "Utatan Codex client rejected unauthorized callback request: {method}",
    },
    "ai_core.codex.mcp_tool_call_title": {
        "zh": "MCP 工具调用",
        "ja": "MCP ツール呼び出し",
        "en": "MCP Tool Call",
    },
    "ai_core.codex.exec_error_default": {
        "zh": "Codex 执行异常",
        "ja": "Codex 実行エラー",
        "en": "Codex execution error",
    },
    "ai_core.codex.error": {
        "zh": "Codex 错误：{detail}",
        "ja": "Codex エラー：{detail}",
        "en": "Codex error: {detail}",
    },
    "ai_core.codex.rpc_error": {
        "zh": "Codex RPC 错误：{detail}",
        "ja": "Codex RPC エラー：{detail}",
        "en": "Codex RPC error: {detail}",
    },
    "ai_core.codex.disconnected": {
        "zh": "Codex App-Server 进程已断开",
        "ja": "Codex App-Server プロセスとの接続が切断されました",
        "en": "Codex App-Server process disconnected",
    },
    "ai_core.codex.disconnected_detail": {
        "zh": "Codex App-Server 进程已断开：{detail}",
        "ja": "Codex App-Server プロセスとの接続が切断されました：{detail}",
        "en": "Codex App-Server process disconnected: {detail}",
    },
    "ai_core.codex.http_mcp_missing": {
        "zh": "Codex 未加载 utatan HTTP MCP 配置",
        "ja": "Codex は utatan HTTP MCP 設定を読み込んでいません",
        "en": "Codex did not load the utatan HTTP MCP configuration",
    },
    "ai_core.codex.http_mcp_load_failed": {
        "zh": "Codex HTTP MCP 加载失败: {detail}",
        "ja": "Codex HTTP MCP の読み込みに失敗しました: {detail}",
        "en": "Codex HTTP MCP failed to load: {detail}",
    },
    "ai_core.codex.no_thread_id": {
        "zh": "Codex thread/start 未返回有效 thread.id",
        "ja": "Codex thread/start が有効な thread.id を返しませんでした",
        "en": "Codex thread/start did not return a valid thread.id",
    },
    "ai_core.codex.mcp_startup_failed": {
        "zh": "Codex 线程内 utatan MCP 启动失败: {detail}",
        "ja": "Codex スレッド内での utatan MCP 起動に失敗しました: {detail}",
        "en": "Failed to start utatan MCP inside Codex thread: {detail}",
    },
    "ai_core.codex.models_probe_failed": {
        "zh": "拉取 Codex 模型列表超时或失败",
        "ja": "Codex モデル一覧の取得がタイムアウトまたは失敗しました",
        "en": "Timed out or failed while probing Codex model list",
    },
    "ai_core.codex.closed_during_handshake": {
        "zh": "Codex 会话在握手期间已被关闭",
        "ja": "Codex セッションはハンドシェイク中に閉じられました",
        "en": "Codex session was closed during handshake",
    },
    "ai_core.codex.idle_timeout": {
        "zh": "Codex 连续 {seconds}s 无响应，已自动中止本次任务",
        "ja": "Codex が {seconds} 秒間応答しなかったため、タスクを自動中止しました",
        "en": "Codex was unresponsive for {seconds}s; task aborted automatically",
    },
    "ai_core.codex.max_total_timeout": {
        "zh": "Codex 单轮执行已达到 {minutes} 分钟安全上限，已自动中止本次任务",
        "ja": "Codex の単一ターン実行が安全上限の {minutes} 分に達したため、タスクを自動中止しました",
        "en": "Codex turn reached the {minutes}-minute safety limit; task aborted automatically",
    },
    "ai_core.codex.cancelled": {
        "zh": "Codex 对话已被用户中断",
        "ja": "Codex チャットはユーザーによって中断されました",
        "en": "Codex conversation was cancelled by the user",
    },
    "ai_core.codex.turn_interrupted": {
        "zh": "Codex 轮次已中断",
        "ja": "Codex ターンが中断されました",
        "en": "Codex turn was interrupted",
    },
    "ai_core.codex.turn_failed_default": {
        "zh": "执行失败",
        "ja": "実行に失敗しました",
        "en": "Execution failed",
    },
    "ai_core.codex.turn_failed": {
        "zh": "Codex 轮次失败：{detail}",
        "ja": "Codex ターンに失敗しました：{detail}",
        "en": "Codex turn failed: {detail}",
    },
    # ------------------------------------------------------------------
    # Session & Config Manager (session_manager.py)
    # ------------------------------------------------------------------
    "ai_core.config.model_must_be_string": {
        "zh": "模型字段 {field} 必须是字符串",
        "ja": "モデルフィールド {field} は文字列である必要があります",
        "en": "Model field {field} must be a string",
    },
    "ai_core.config.model_no_control_chars": {
        "zh": "模型字段 {field} 不允许包含控制字符",
        "ja": "モデルフィールド {field} に制御文字を含めることはできません",
        "en": "Model field {field} must not contain control characters",
    },
    "ai_core.config.model_too_long": {
        "zh": "模型字段 {field} 长度超出 200 字符上限",
        "ja": "モデルフィールド {field} の長さが上限の 200 文字を超えています",
        "en": "Model field {field} exceeds the 200-character limit",
    },
    "ai_core.config.invalid_format": {
        "zh": "配置数据格式无效",
        "ja": "設定データの形式が無効です",
        "en": "Invalid configuration data format",
    },
    "ai_core.config.unsupported_driver": {
        "zh": "不支持的 AI 驱动类型: {driver}",
        "ja": "サポートされていない AI ドライバー種類です: {driver}",
        "en": "Unsupported AI driver type: {driver}",
    },
    "ai_core.config.api_must_be_object": {
        "zh": "api 配置项必须是对象",
        "ja": "api 設定項目はオブジェクトである必要があります",
        "en": "api configuration must be an object",
    },
    "ai_core.config.unsupported_protocol": {
        "zh": "不支持的 API 协议类型: {protocol}",
        "ja": "サポートされていない API プロトコルです: {protocol}",
        "en": "Unsupported API protocol: {protocol}",
    },
    "ai_core.config.acp_must_be_object": {
        "zh": "acp 配置项必须是对象",
        "ja": "acp 設定項目はオブジェクトである必要があります",
        "en": "acp configuration must be an object",
    },
    "ai_core.snippet.codex_http_comment": {
        "zh": "# 如需直连当前运行中实例的 Streamable HTTP 端点（重启后端口与令牌会更新）：",
        "ja": "# 実行中インスタンスの Streamable HTTP エンドポイントへ直接接続する場合（再起動後にポートとトークンは更新されます）：",
        "en": "# To connect directly to the running instance's Streamable HTTP endpoint (port and token rotate on restart):",
    },
    "ai_core.session.default_title": {
        "zh": "对话 {index}",
        "ja": "チャット {index}",
        "en": "Chat {index}",
    },
    "ai_core.context.no_project": {
        "zh": "当前尚未连接或加载 Utatan 工程，请提示用户在主工作台打开或新建工程。",
        "ja": "現在 Utatan プロジェクトが接続または読み込まれていません。メインワークベンチでプロジェクトを開くか新規作成するよう案内してください。",
        "en": "No Utatan project is currently connected or loaded. Please instruct the user to open or create a project in the main workbench.",
    },
    "ai_core.context.unnamed_project": {
        "zh": "未命名",
        "ja": "無題",
        "en": "Untitled",
    },
    "ai_core.context.project_line": {
        "zh": "工程：{name}（共 {track_count} 条音轨）",
        "ja": "プロジェクト：{name}（全 {track_count} トラック）",
        "en": "Project: {name} ({track_count} tracks)",
    },
    "ai_core.context.active_track_line": {
        "zh": "当前活跃音轨：{name}（ID: {track_id}）",
        "ja": "アクティブトラック：{name}（ID: {track_id}）",
        "en": "Active track: {name} (ID: {track_id})",
    },
    "ai_core.context.selected_notes_line": {
        "zh": "当前选中音符 ID：{ids}",
        "ja": "選択中のノート ID：{ids}",
        "en": "Selected note IDs: {ids}",
    },
    "ai_core.context.selected_notes_more": {
        "zh": "当前选中音符 ID：{ids} 等共 {total} 个",
        "ja": "選択中のノート ID：{ids} など計 {total} 個",
        "en": "Selected note IDs: {ids} ({total} total)",
    },
    "ai_core.context.active_slot_line": {
        "zh": "当前聚焦乐句槽位 ID：{slot_id}",
        "ja": "フォーカス中のフレーズスロット ID：{slot_id}",
        "en": "Focused phrase slot ID: {slot_id}",
    },
    "ai_core.context.play_range_line": {
        "zh": "当前选区播放范围：{start} ~ {end} ticks",
        "ja": "選択中の再生範囲：{start} ~ {end} ticks",
        "en": "Selected playback range: {start} ~ {end} ticks",
    },
    "ai_core.context.playhead_line": {
        "zh": "当前播放头位置：{tick} ticks",
        "ja": "現在の再生ヘッド位置：{tick} ticks",
        "en": "Current playhead position: {tick} ticks",
    },
    "ai_core.context.note_line": {
        "zh": "用户附加选区提示：{note}",
        "ja": "ユーザー補足メモ：{note}",
        "en": "Additional user selection note: {note}",
    },
    "ai_core.session.empty_message": {
        "zh": "消息内容不能为空",
        "ja": "メッセージ内容は空にできません",
        "en": "Message content cannot be empty",
    },
    "ai_core.session.message_too_long": {
        "zh": "消息内容超出长度上限",
        "ja": "メッセージ内容が長さの上限を超えています",
        "en": "Message content exceeds maximum length",
    },
    "ai_core.session.not_found_id": {
        "zh": "会话不存在: {session_id}",
        "ja": "セッションが見つかりません: {session_id}",
        "en": "Session not found: {session_id}",
    },
    "ai_core.session.busy": {
        "zh": "当前会话正在处理上一轮请求，请先等待完成或点击中断",
        "ja": "現在のセッションは前のリクエストを処理中です。完了を待つか中断してください",
        "en": "The current session is still processing the previous turn. Please wait or cancel it first",
    },
    "ai_core.session.unregistered_driver": {
        "zh": "未注册的驱动类型: {driver}",
        "ja": "未登録のドライバー種類です: {driver}",
        "en": "Unregistered driver type: {driver}",
    },
    "ai_core.approval.not_found_id": {
        "zh": "审批请求不存在: {approval_id}",
        "ja": "承認リクエストが見つかりません: {approval_id}",
        "en": "Approval request not found: {approval_id}",
    },
    # ------------------------------------------------------------------
    # Workspace Store & Transactions (workspace_store.py)
    # ------------------------------------------------------------------
    "ai_core.tx.conflict.tracks_reordered": {
        "zh": "后续步骤变更了音轨列表顺序或增删了音轨，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップでトラック順の変更またはトラックの追加/削除が行われたため、checkpoint ロールバックを推奨します",
        "en": "Later steps reordered, added, or deleted tracks; use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.tracks_removed_struct": {
        "zh": "该步骤删除了音轨且后续步骤变更了音轨结构，建议使用 checkpoint 检查点回滚",
        "ja": "このステップでトラックが削除され、後続ステップでトラック構成が変更されたため、checkpoint ロールバックを推奨します",
        "en": "This step deleted tracks and later steps changed track structure; use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.tracks_removed_ref": {
        "zh": "后续步骤引用了已变更的音轨，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップが変更されたトラックを参照しているため、checkpoint ロールバックを推奨します",
        "en": "Later steps referenced affected tracks; use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.tracks_added_edited": {
        "zh": "后续步骤继续编辑了该步骤新建的音轨，无法独立撤销，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップがこのステップで作成したトラックを編集しているため単独では取り消せません。checkpoint ロールバックを推奨します",
        "en": "Later steps edited tracks created in this step; cannot revert individually, use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.tracks_added_reordered": {
        "zh": "后续步骤调整了音轨顺序，无法安全独立移除新建音轨，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップでトラック順が変更されたため、新規トラックを安全に単独削除できません。checkpoint ロールバックを推奨します",
        "en": "Later steps reordered tracks, so newly created tracks cannot be safely removed alone; use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.global_overlap": {
        "zh": "后续步骤修改了相同的工程全局设置 ({fields})，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップで同じプロジェクト全体設定 ({fields}) が変更されたため、checkpoint ロールバックを推奨します",
        "en": "Later steps modified the same global project settings ({fields}); use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.global_tempo_rules": {
        "zh": "该步骤修改了工程曲速或填词规则且后续步骤依赖该状态，建议使用 checkpoint 检查点回滚",
        "ja": "このステップでテンポまたは作詞ルールが変更され、後続ステップがその状態に依存しているため、checkpoint ロールバックを推奨します",
        "en": "This step modified project tempo or lyric rules that later steps depend on; use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.notepad": {
        "zh": "后续步骤继续修改了工程歌词本，无法独立撤销，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップで歌詞メモ帳がさらに変更されたため単独では取り消せません。checkpoint ロールバックを推奨します",
        "en": "Later steps also modified the project lyric notepad; cannot revert individually, use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.track_deleted": {
        "zh": "该步骤涉及的音轨已被后续步骤删除，建议使用 checkpoint 检查点回滚",
        "ja": "このステップで対象となったトラックは後続ステップで削除されたため、checkpoint ロールバックを推奨します",
        "en": "A track touched by this step was deleted in a later step; use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.track_meta": {
        "zh": "后续步骤修改了同一音轨的相同属性 ({fields})，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップで同一トラックの同じ属性 ({fields}) が変更されたため、checkpoint ロールバックを推奨します",
        "en": "Later steps modified the same track properties ({fields}); use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.track_notes_dep": {
        "zh": "后续步骤继续修改了同一音轨的音符、结构或调音参数，存在状态依赖，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップで同一トラックのノート・構成・調声パラメータが変更されており依存関係があるため、checkpoint ロールバックを推奨します",
        "en": "Later steps modified notes, structure, or tuning parameters on the same track; use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.track_params_notes_dep": {
        "zh": "后续步骤修改了同一音轨的音符或结构，参数曲线依赖已变化，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップで同一トラックのノートまたは構成が変更されカーブの依存先が変化したため、checkpoint ロールバックを推奨します",
        "en": "Later steps modified notes or structure on the same track, altering curve dependencies; use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.pitch_mode": {
        "zh": "后续步骤修改了同一音轨的音高模式或音高曲线，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップで同一トラックのピッチモードまたはピッチカーブが変更されたため、checkpoint ロールバックを推奨します",
        "en": "Later steps modified pitch mode or pitch curves on the same track; use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.pitch_points": {
        "zh": "后续步骤修改了同一音轨的 PCHIP 音高锚点，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップで同一トラックの PCHIP ピッチアンカーが変更されたため、checkpoint ロールバックを推奨します",
        "en": "Later steps modified PCHIP pitch anchors on the same track; use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.curve_channels": {
        "zh": "后续步骤修改了相同的表现力曲线通道 ({channels})，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップで同じ表現カーブチャンネル ({channels}) が変更されたため、checkpoint ロールバックを推奨します",
        "en": "Later steps modified the same expression curve channels ({channels}); use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.morph_speaker": {
        "zh": "后续步骤修改了同一音轨的音色融合设置，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップで同一トラックの音色モーフィング設定が変更されたため、checkpoint ロールバックを推奨します",
        "en": "Later steps modified voice morph settings on the same track; use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.phoneme_overrides": {
        "zh": "后续步骤修改了相同音符的音素时值覆写，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップで同じノートの音素タイミング上書きが変更されたため、checkpoint ロールバックを推奨します",
        "en": "Later steps modified phoneme timing overrides on the same notes; use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.retake": {
        "zh": "后续步骤修改了同一音轨的 AI 重抽选区，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップで同一トラックの AI リテイク区間が変更されたため、checkpoint ロールバックを推奨します",
        "en": "Later steps modified AI retake regions on the same track; use checkpoint rollback instead",
    },
    "ai_core.tx.conflict.seed": {
        "zh": "后续步骤修改了同一音轨的随机种子，建议使用 checkpoint 检查点回滚",
        "ja": "後続ステップで同一トラックのランダムシードが変更されたため、checkpoint ロールバックを推奨します",
        "en": "Later steps modified the random seed on the same track; use checkpoint rollback instead",
    },
    "ai_core.tx.default_title": {
        "zh": "AI 工程调整",
        "ja": "AI プロジェクト調整",
        "en": "AI Project Adjustment",
    },
    "ai_core.tx.title_sep": {
        "zh": "、",
        "ja": "・",
        "en": ", ",
    },
    "ai_core.tx.summary_sep": {
        "zh": "；",
        "ja": "；",
        "en": "; ",
    },
    "ai_core.tx.title_many": {
        "zh": "{head} 等 {count} 项操作",
        "ja": "{head} など計 {count} 件の操作",
        "en": "{head} and {count} actions total",
    },
    "ai_core.tx.title_pair": {
        "zh": "{head} ({count} 步)",
        "ja": "{head} ({count} ステップ)",
        "en": "{head} ({count} steps)",
    },
    "ai_core.tx.summary_many": {
        "zh": "{head} 等共 {count} 项变更",
        "ja": "{head} など計 {count} 件の変更",
        "en": "{head} ({count} changes total)",
    },
    "ai_core.ws.unsupported_ui_command": {
        "zh": "不支持的界面指令: {command}",
        "ja": "サポートされていない画面コマンドです: {command}",
        "en": "Unsupported UI command: {command}",
    },
    "ai_core.tx.invalid_session_turn": {
        "zh": "开启事务会话需要有效的 session_id 与 turn_id",
        "ja": "トランザクション開始には有効な session_id と turn_id が必要です",
        "en": "Valid session_id and turn_id are required to begin a turn transaction",
    },
    "ai_core.tx.external_mcp_forbidden": {
        "zh": "外部 MCP 调用不允许创建内部活跃 turn 事务桶",
        "ja": "外部 MCP 呼び出しは内部アクティブターントランザクションを作成できません",
        "en": "External MCP calls are not allowed to open internal active turn transactions",
    },
    "ai_core.ws.no_project": {
        "zh": "当前未连接或未加载任何 Utatan 工程",
        "ja": "現在 Utatan プロジェクトが接続または読み込まれていません",
        "en": "No Utatan project is currently connected or loaded",
    },
    "ai_core.tx.unsupported_revert_mode": {
        "zh": "不支持的撤回模式: {mode}（仅支持 checkpoint 或 single）",
        "ja": "サポートされていない取り消しモードです: {mode}（checkpoint または single のみ対応）",
        "en": "Unsupported revert mode: {mode} (only checkpoint or single is supported)",
    },
    "ai_core.tx.no_project_revert": {
        "zh": "当前未加载任何工程，无法撤回操作",
        "ja": "プロジェクトが読み込まれていないため操作を取り消せません",
        "en": "No project is loaded; cannot revert transaction",
    },
    "ai_core.tx.not_found": {
        "zh": "未找到编号为 {tx_id} 的 AI 操作记录",
        "ja": "ID {tx_id} の AI 操作履歴が見つかりません",
        "en": "AI transaction record {tx_id} not found",
    },
    "ai_core.tx.already_reverted": {
        "zh": "该操作记录已经处于撤回状态",
        "ja": "この操作履歴はすでに取り消されています",
        "en": "This transaction has already been reverted",
    },
    "ai_core.tx.no_project_redo": {
        "zh": "当前未加载任何工程，无法恢复操作",
        "ja": "プロジェクトが読み込まれていないため操作を復元できません",
        "en": "No project is loaded; cannot redo transaction",
    },
    "ai_core.tx.not_reverted": {
        "zh": "该操作记录当前未被撤回，无需恢复",
        "ja": "この操作履歴は取り消されていないため復元不要です",
        "en": "This transaction is not reverted and does not need to be restored",
    },
    "ai_core.tx.prev_step_reverted": {
        "zh": "前置步骤 '{title}' 处于已撤回状态，请先按顺序恢复前置步骤",
        "ja": "先行ステップ「{title}」が取り消されたままです。先に順序通り復元してください",
        "en": "Earlier step '{title}' is still reverted; please restore earlier steps in order first",
    },
    "ai_core.tx.cannot_redo_single": {
        "zh": "无法独立恢复该步骤：{reason}",
        "ja": "このステップを単独で復元できません：{reason}",
        "en": "Cannot restore this step individually: {reason}",
    },
    # ------------------------------------------------------------------
    # Process Guard & Harness Detection (process_guard.py)
    # ------------------------------------------------------------------
    "ai_core.proc.arg_nul": {
        "zh": "子进程参数包含非法 NUL 字节",
        "ja": "サブプロセス引数に不正な NUL バイトが含まれています",
        "en": "Subprocess argument contains an illegal NUL byte",
    },
    "ai_core.proc.batch_path_unsafe": {
        "zh": "批处理路径包含不安全的 Shell 元字符，已拒绝执行",
        "ja": "バッチパスに安全でないシェルメタ文字が含まれているため実行を拒否しました",
        "en": "Batch file path contains unsafe shell metacharacters; execution refused",
    },
    "ai_core.proc.batch_arg_unsafe": {
        "zh": "批处理参数包含不安全的 Shell 元字符，已拒绝执行",
        "ja": "バッチ引数に安全でないシェルメタ文字が含まれているため実行を拒否しました",
        "en": "Batch argument contains unsafe shell metacharacters; execution refused",
    },
    "ai_core.proc.sandbox_symlink": {
        "zh": "AI 沙盒目录不安全（检测到符号链接或重解析点）",
        "ja": "AI サンドボックスディレクトリが安全ではありません（シンボリックリンクまたはリパースポイントを検出）",
        "en": "AI sandbox directory is unsafe (symlink or reparse point detected)",
    },
    "ai_core.proc.sandbox_not_dir": {
        "zh": "AI 沙盒路径不是有效目录",
        "ja": "AI サンドボックスパスは有効なディレクトリではありません",
        "en": "AI sandbox path is not a valid directory",
    },
    "ai_core.proc.sandbox_unsafe": {
        "zh": "AI 沙盒目录不安全",
        "ja": "AI サンドボックスディレクトリが安全ではありません",
        "en": "AI sandbox directory is unsafe",
    },
    "ai_core.proc.exe_not_found": {
        "zh": "未找到可执行文件",
        "ja": "実行ファイルが見つかりません",
        "en": "Executable file not found",
    },
    "ai_core.proc.path_not_exist": {
        "zh": "指定路径不存在",
        "ja": "指定されたパスが存在しません",
        "en": "Specified path does not exist",
    },
    "ai_core.proc.probe_exit_code": {
        "zh": "版本探测退出码 {code}",
        "ja": "バージョン検出の終了コード {code}",
        "en": "Version probe exited with code {code}",
    },
    "ai_core.proc.probe_timeout": {
        "zh": "探测超时",
        "ja": "検出がタイムアウトしました",
        "en": "Version probe timed out",
    },
    "ai_core.proc.launch_failed": {
        "zh": "无法启动程序: {detail}",
        "ja": "プログラムを起動できません: {detail}",
        "en": "Failed to launch executable: {detail}",
    },
    "ai_core.proc.override_not_exist": {
        "zh": "手工指定的 CLI 路径不存在",
        "ja": "手動指定された CLI パスが存在しません",
        "en": "Manually specified CLI path does not exist",
    },
    "ai_core.proc.cli_not_detected": {
        "zh": "未在本机探测到可执行文件",
        "ja": "このマシンで実行ファイルが検出されませんでした",
        "en": "No local executable detected",
    },
    # ------------------------------------------------------------------
    # Secret Store (secret_store.py)
    # ------------------------------------------------------------------
    "ai_core.secret.dpapi_encrypt_failed": {
        "zh": "DPAPI CryptProtectData 加密失败 (code={code})",
        "ja": "DPAPI CryptProtectData 暗号化に失敗しました (code={code})",
        "en": "DPAPI CryptProtectData encryption failed (code={code})",
    },
    "ai_core.secret.windows_reject_non_dpapi": {
        "zh": "Windows 环境下拒绝读取非 DPAPI 密钥格式",
        "ja": "Windows 環境では非 DPAPI 形式のシークレット読み込みを拒否します",
        "en": "Refusing to read non-DPAPI secret format on Windows",
    },
    "ai_core.secret.dpapi_unsupported_os": {
        "zh": "当前操作系统不支持 Windows DPAPI 解密",
        "ja": "現在の OS は Windows DPAPI 復号をサポートしていません",
        "en": "Current operating system does not support Windows DPAPI decryption",
    },
    "ai_core.secret.dpapi_decrypt_failed": {
        "zh": "DPAPI CryptUnprotectData 解密失败 (code={code})",
        "ja": "DPAPI CryptUnprotectData 復号に失敗しました (code={code})",
        "en": "DPAPI CryptUnprotectData decryption failed (code={code})",
    },
    "ai_core.secret.store_path_unsafe": {
        "zh": "AI 密钥存储路径不可用或不安全",
        "ja": "AI シークレット保存パスが利用不可または安全ではありません",
        "en": "AI secret store path is unavailable or unsafe",
    },
    "ai_core.secret.store_too_large": {
        "zh": "AI 密钥存储体积超过上限",
        "ja": "AI シークレットストレージのサイズが上限を超えました",
        "en": "AI secret store exceeds maximum allowed size",
    },
    "ai_core.secret.invalid_key_name": {
        "zh": "无效的密钥标识名",
        "ja": "無効なシークレット識別子です",
        "en": "Invalid secret key name",
    },
    "ai_core.secret.secret_too_long": {
        "zh": "密钥长度超出安全上限",
        "ja": "シークレットの長さが安全上限を超えています",
        "en": "Secret length exceeds safety limit",
    },
    # ------------------------------------------------------------------
    # Schemas & Port Helpers (schemas.py)
    # ------------------------------------------------------------------
    "ai_core.schema.port_must_be_int": {
        "zh": "服务端口必须是有效整数",
        "ja": "サーバーポートは有効な整数である必要があります",
        "en": "Server port must be a valid integer",
    },
    "ai_core.schema.port_out_of_range": {
        "zh": "服务端口超出合法范围 (1-65535): {port}",
        "ja": "サーバーポートが有効範囲 (1-65535) 外です: {port}",
        "en": "Server port out of valid range (1-65535): {port}",
    },
    # ------------------------------------------------------------------
    # MCP Server (mcp_server.py)
    # ------------------------------------------------------------------
    "ai_core.mcp.instructions": {
        "zh": (
            "Utatan 虚拟歌姬多引擎填词与 AI 调音工作台 MCP 服务。"
            "填词前可先调用 get_project_summary、get_structure 与 analyze_lyrics_mora 核对拍数，"
            "再使用 fill_slot_lyrics 或 batch_fill_lyrics 对齐；调音优先使用 apply_vocal_gesture、"
            "set_pitch_control_points、edit_expression_curve 与 set_phoneme_timing。"
            "严禁绕过接口直接写盘，保存请调用 request_user_save。"
        ),
        "ja": (
            "Utatan 仮想歌姫マルチエンジン作詞・AI 調声ワークベンチ MCP サービスです。"
            "作詞前に get_project_summary・get_structure・analyze_lyrics_mora で拍数を確認し、"
            "fill_slot_lyrics または batch_fill_lyrics で整列してください。調声は apply_vocal_gesture、"
            "set_pitch_control_points、edit_expression_curve、set_phoneme_timing を優先使用します。"
            "インターフェースを迂回した直接書き込みは厳禁です。保存は request_user_save を呼び出してください。"
        ),
        "en": (
            "Utatan virtual singer multi-engine lyric and AI vocal tuning workstation MCP service. "
            "Before filling lyrics, call get_project_summary, get_structure, and analyze_lyrics_mora to verify mora counts, "
            "then align using fill_slot_lyrics or batch_fill_lyrics. For tuning, prefer apply_vocal_gesture, "
            "set_pitch_control_points, edit_expression_curve, and set_phoneme_timing. "
            "Never write directly to disk; call request_user_save for user save confirmation."
        ),
    },
    "ai_core.mcp.res.summary.name": {
        "zh": "当前工程摘要",
        "ja": "現在のプロジェクト概要",
        "en": "Current Project Summary",
    },
    "ai_core.mcp.res.summary.desc": {
        "zh": "当前 Utatan 工程概览、BPM、拍号、规则与音轨摘要（只读）",
        "ja": "現在の Utatan プロジェクト概要、BPM、拍子、ルール、トラック一覧（読み取り専用）",
        "en": "Overview of the current Utatan project, BPM, time signatures, rules, and tracks (read-only)",
    },
    "ai_core.mcp.res.tracks.name": {
        "zh": "工程音轨列表",
        "ja": "プロジェクトトラック一覧",
        "en": "Project Track List",
    },
    "ai_core.mcp.res.tracks.desc": {
        "zh": "当前工程全部音轨的声库绑定、混音状态与音符统计（只读）",
        "ja": "全トラックの音源設定、ミックス状態、ノート統計情報（読み取り専用）",
        "en": "Voicebank bindings, mix states, and note statistics for all tracks (read-only)",
    },
    "ai_core.mcp.res.structure.name": {
        "zh": "曲式段落与乐句槽位",
        "ja": "楽曲セクションとフレーズスロット",
        "en": "Musical Sections & Phrase Slots",
    },
    "ai_core.mcp.res.structure.desc": {
        "zh": "当前激活音轨的曲式段落与乐句槽位结构（只读）",
        "ja": "現在のアクティブトラックのセクションとフレーズスロット構成（読み取り専用）",
        "en": "Musical sections and phrase slot structure of the active track (read-only)",
    },
    "ai_core.mcp.res.voicebanks.name": {
        "zh": "本机可用歌姬声库",
        "ja": "ローカル利用可能ボイスバンク",
        "en": "Available Local Voicebanks",
    },
    "ai_core.mcp.res.voicebanks.desc": {
        "zh": "本机内置 VOICEVOX 与已安装 DiffSinger 声库及算力信息（只读）",
        "ja": "内蔵 VOICEVOX・インストール済み DiffSinger 音源および演算環境情報（読み取り専用）",
        "en": "Built-in VOICEVOX singers, installed DiffSinger voicebanks, and compute info (read-only)",
    },
    "ai_core.mcp.unsupported_json_constant": {
        "zh": "不支持的 JSON 数值常量: {val}",
        "ja": "サポートされていない JSON 数値定数です: {val}",
        "en": "Unsupported JSON numeric constant: {val}",
    },
    "ai_core.mcp.origin_forbidden": {
        "zh": "禁止来自非本机 Origin 的 MCP 请求",
        "ja": "非ローカル Origin からの MCP リクエストは禁止されています",
        "en": "MCP requests from non-loopback origins are forbidden",
    },
    "ai_core.mcp.auth_failed": {
        "zh": "MCP 鉴权失败：缺少或无效的 Bearer Token",
        "ja": "MCP 認証エラー：Bearer トークンが不足または無効です",
        "en": "MCP authentication failed: missing or invalid Bearer token",
    },
    "ai_core.mcp.external_disabled": {
        "zh": "外部 MCP 桥接当前已关闭",
        "ja": "外部 MCP ブリッジは現在無効になっています",
        "en": "External MCP bridge is currently disabled",
    },
    "ai_core.mcp.invalid_jsonrpc": {
        "zh": "无效的 JSON-RPC 2.0 请求对象",
        "ja": "無効な JSON-RPC 2.0 リクエストオブジェクトです",
        "en": "Invalid JSON-RPC 2.0 request object",
    },
    "ai_core.mcp.missing_method": {
        "zh": "缺少合法的 method 字段",
        "ja": "有効な method フィールドがありません",
        "en": "Missing valid method field",
    },
    "ai_core.mcp.missing_tool_name": {
        "zh": "tools/call 缺少工具名称 name",
        "ja": "tools/call にツール名 name がありません",
        "en": "tools/call is missing tool name",
    },
    "ai_core.mcp.unknown_tool": {
        "zh": "未知工具: {tool_name}",
        "ja": "不明なツールです: {tool_name}",
        "en": "Unknown tool: {tool_name}",
    },
    "ai_core.mcp.args_must_be_object": {
        "zh": "tools/call 的 arguments 必须是 JSON 对象",
        "ja": "tools/call の arguments は JSON オブジェクトである必要があります",
        "en": "tools/call arguments must be a JSON object",
    },
    "ai_core.mcp.unauthorized_resource": {
        "zh": "拒绝访问未授权或不存在的资源 URI（仅允许 utatan:// 只读工程资源）",
        "ja": "未許可または存在しないリソース URI へのアクセスを拒否しました（utatan:// 読み取り専用リソースのみ許可）",
        "en": "Access denied for unauthorized or missing resource URI (only read-only utatan:// resources are permitted)",
    },
    "ai_core.mcp.unsupported_method": {
        "zh": "不支持的 MCP 方法: {method}",
        "ja": "サポートされていない MCP メソッドです: {method}",
        "en": "Unsupported MCP method: {method}",
    },
    "ai_core.mcp.empty_batch": {
        "zh": "JSON-RPC 批处理数组不能为空",
        "ja": "JSON-RPC バッチ配列は空にできません",
        "en": "JSON-RPC batch array cannot be empty",
    },
    "ai_core.mcp.body_too_large": {
        "zh": "MCP 请求体超过 2 MiB 上限",
        "ja": "MCP リクエストボディが 2 MiB の上限を超えています",
        "en": "MCP request body exceeds the 2 MiB limit",
    },
    "ai_core.mcp.json_parse_failed": {
        "zh": "MCP 请求 JSON 解析失败",
        "ja": "MCP リクエストの JSON 解析に失敗しました",
        "en": "Failed to parse MCP request JSON",
    },
    # ------------------------------------------------------------------
    # MCP Stdio Bridge (mcp_stdio_bridge.py)
    # ------------------------------------------------------------------
    "ai_core.bridge.http_only": {
        "zh": "MCP 桥接仅允许本地 http:// 回环地址",
        "ja": "MCP ブリッジはローカルの http:// ループバックアドレスのみ許可します",
        "en": "MCP bridge only permits local http:// loopback URLs",
    },
    "ai_core.bridge.loopback_only": {
        "zh": "MCP 桥接仅允许连接 127.0.0.1 或 localhost",
        "ja": "MCP ブリッジは 127.0.0.1 または localhost への接続のみ許可します",
        "en": "MCP bridge only permits connections to 127.0.0.1 or localhost",
    },
    "ai_core.bridge.invalid_port": {
        "zh": "MCP 桥接端口无效",
        "ja": "MCP ブリッジのポートが無効です",
        "en": "Invalid MCP bridge port",
    },
    "ai_core.bridge.invalid_path": {
        "zh": "MCP 桥接路径必须指向 /api/ai/mcp",
        "ja": "MCP ブリッジのパスは /api/ai/mcp を指す必要があります",
        "en": "MCP bridge path must target /api/ai/mcp",
    },
    "ai_core.bridge.port_must_be_int": {
        "zh": "port 必须是有效整数",
        "ja": "port は有効な整数である必要があります",
        "en": "port must be a valid integer",
    },
    "ai_core.bridge.port_out_of_range": {
        "zh": "port 超出有效范围: {port}",
        "ja": "port が有効範囲外です: {port}",
        "en": "port out of valid range: {port}",
    },
    "ai_core.bridge.token_empty": {
        "zh": "MCP token 不能为空",
        "ja": "MCP トークンは空にできません",
        "en": "MCP token cannot be empty",
    },
    "ai_core.bridge.internal_token_forbidden": {
        "zh": "严禁将内部 MCP 令牌写入外部 bridge.json 发现文件",
        "ja": "内部 MCP トークンを外部の bridge.json に書き込むことは禁止されています",
        "en": "Internal MCP token must never be written to the external bridge.json discovery file",
    },
    "ai_core.bridge.no_instance": {
        "zh": "未检测到运行中的 Utatan 实例，请先启动 Utatan 桌面工作台",
        "ja": "実行中の Utatan インスタンスが検出されません。先に Utatan デスクトップワークベンチを起動してください",
        "en": "No running Utatan instance detected. Please launch the Utatan desktop workbench first",
    },
    "ai_core.bridge.connect_failed_detail": {
        "zh": "无法连接本地 Utatan MCP 服务: {detail}",
        "ja": "ローカル Utatan MCP サービスに接続できません: {detail}",
        "en": "Unable to connect to local Utatan MCP service: {detail}",
    },
    "ai_core.bridge.connect_failed": {
        "zh": "无法连接本地 Utatan 实例，请确认 Utatan 正在运行",
        "ja": "ローカルの Utatan インスタンスに接続できません。Utatan が起動しているか確認してください",
        "en": "Unable to connect to local Utatan instance. Please verify Utatan is running",
    },
    "ai_core.bridge.http_error": {
        "zh": "Utatan MCP 返回错误状态 HTTP {status}",
        "ja": "Utatan MCP がエラーステータス HTTP {status} を返しました",
        "en": "Utatan MCP returned HTTP error status {status}",
    },
}
