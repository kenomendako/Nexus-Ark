"""個別設定のレイアウト。"""

import gradio as gr

import config_manager
import constants
import ui_handlers


def build_settings_individual_tab(effective_initial_room) -> dict:
    """個別を構築し、本体の配線で使う部品を返す。"""
    from ui_handlers import provider_connections as provider_connection_handlers
    from gemini_connection_ui import build_gemini_connection_panel
    from response_reasoning_ui import build_response_reasoning_panel

    with gr.TabItem("個別") as individual_settings_tab:
        room_settings_info = gr.Markdown("ℹ️ *現在選択中のルーム「...」にのみ適用されます。多くの項目は自動保存され、例外は各ブロックに表示されます。*")
        room_settings_save_status = gr.Markdown("個別設定: 最新状態を読み込み済み", elem_classes=["settings-save-status"])
        refresh_room_settings_button = gr.Button(
            "🔄 このルームの設定を最新の状態に更新",
            variant="secondary",
            size="sm",
        )
        gr.Markdown(
            "<small>PC・スマホなど別のブラウザで変更した設定は、ここから設定ファイルの最新値を再取得できます。</small>"
        )

        # --- [Phase 3] 個別設定用AIモデルプロバイダ設定 (一番上に配置) ---
        with gr.Accordion("⚡ AIモデルプロバイダ設定（このルーム）", open=False) as room_provider_accordion:
            gr.Markdown("<small>✓ 変更はこのルームに自動保存されます。</small>")
            gr.Markdown("このルームの応答に使う接続先を選びます。内部処理のGeminiは共通設定を使います。")

            room_provider_radio = gr.Radio(
                choices=provider_connection_handlers.ROOM_PROVIDER_CHOICES,
                value="default",
                label="このルームの応答に使う接続先",
                elem_id="room_provider_connection",
                interactive=True
            )

            # --- Google設定グループ ---
            with gr.Group(visible=False) as room_google_settings_group:
                room_model_dropdown = gr.Dropdown(
                    choices=config_manager.AVAILABLE_MODELS_GLOBAL,
                    label="このルームで使用するAIモデル",
                    info="Gemini APIで使用するモデルを選択します。",
                    interactive=True,
                    allow_custom_value=True
                )

                with gr.Row():
                    room_fetch_gemini_models_button = gr.Button("📥 モデルリスト取得", variant="secondary", size="sm")

                with gr.Group(elem_id="room_ai_studio_settings",
                              elem_classes=[] if provider_connection_handlers.service.provider_choice(effective_initial_room) == "google" else ["gemini-connection-hidden"]) as room_ai_studio_settings:
                    room_api_key_dropdown = gr.Dropdown(
                        choices=config_manager.get_api_key_choices_for_ui(),
                        label="このルームで使用するAPIキー",
                        elem_id="room_ai_studio_key",
                        info="Developer API用。共通設定で登録したAPIキーから選択します。",
                        interactive=True, allow_custom_value=True)
                    # [Phase 1.5] 個別ローテーション設定
                    room_rotation_dropdown = gr.Dropdown(
                        choices=[("共通設定に従う", None), ("有効", True), ("無効", False)],
                        value=None,
                        label="このルームでローテーションを有効にする",
                        interactive=True, allow_custom_value=False)

                    room_thinking_level_dropdown = gr.Dropdown(
                        choices=list(constants.THINKING_LEVEL_OPTIONS.values()),
                        label="Thinking レベル (Gemini 3系)",
                        visible=False,  # 互換値は保持し、操作は統一推論パネルへ集約。
                        info="思考モデルの予算を指定します。高いほど深い推論が可能ですが、待ち時間が長くなります。",
                        interactive=True, allow_custom_value=True)

                    _initial_gemini_explicit_cache = ui_handlers.load_room_gemini_explicit_cache_settings(effective_initial_room)
                    with gr.Accordion("Gemini Explicit キャッシュ（有料・実験）", open=False):
                        open_explicit_cache_guide_btn = gr.Button(
                            "📖 詳しい説明を見る", variant="secondary", size="sm"
                        )
                        room_gemini_explicit_cache_enabled_checkbox = gr.Checkbox(
                            label="このルームでExplicitキャッシュを使う",
                            value=bool(_initial_gemini_explicit_cache[0].get("value", False)),
                            interactive=True,
                        )
                        room_gemini_explicit_cache_pause_button = gr.Button(
                            "一時停止（TTLまで保持）", variant="secondary", size="sm"
                        )
                        with gr.Row():
                            room_gemini_explicit_cache_ttl_slider = gr.Slider(
                                minimum=5,
                                maximum=60,
                                step=5,
                                label="TTL（分）",
                                value=int(_initial_gemini_explicit_cache[1].get("value", 30)),
                                interactive=True,
                            )
                            room_gemini_explicit_cache_tool_limit_slider = gr.Slider(
                                minimum=3,
                                maximum=20,
                                step=1,
                                label="焼き込みツール上限",
                                value=int(_initial_gemini_explicit_cache[2].get("value", 12)),
                                interactive=True,
                            )
                        gr.Markdown(
                            "ON時は静的プロンプトと使用頻度上位のツールをGemini Explicit Cacheへ保存します。"
                            "保存料が発生するため、同じルームで短時間に続けて会話する場合向けです。"
                        )
                        room_gemini_explicit_cache_status = gr.Markdown(
                            value=_initial_gemini_explicit_cache[3].get("value", "現在の状態: OFF"),
                            elem_classes=["settings-save-status"],
                        )

                room_gemini_connection_panel = build_gemini_connection_panel(
                    scope="room", room_name=effective_initial_room,
                )

            # --- OpenAI互換設定グループ ---
            with gr.Group(visible=False) as room_openai_settings_group:
                gr.Markdown("OpenAI・OpenRouter・Groqなどの接続プロファイルを選びます。",
                            elem_id="room_openai_provider_hint")
                # プロファイル選択
                room_openai_profile_dropdown = gr.Dropdown(
                    choices=[s["name"] for s in config_manager.get_openai_settings_list()],
                    label="プロファイル選択",
                    info="共通設定で登録したプロファイルを使用します。APIキーは共通設定で管理されます。",
                    interactive=True, allow_custom_value=True)

                # Base URL/API Keyは非表示（共通設定で一元管理）
                with gr.Row(visible=False):
                    room_openai_base_url_input = gr.Textbox(
                        label="Base URL",
                        placeholder="例: https://openrouter.ai/api/v1",
                        interactive=True
                    )
                    room_openai_api_key_input = gr.Textbox(
                        label="API Key",
                        type="password",
                        placeholder="sk-...",
                        interactive=True
                    )

                # モデル選択（Dropdown + カスタム値入力可能）
                # 起動時に最初のプロファイルのモデルリストを取得しておく
                _room_openai_settings_list = config_manager.get_openai_settings_list()
                _room_initial_models = _room_openai_settings_list[0].get("available_models", []) if _room_openai_settings_list else []
                _room_initial_default_model = _room_openai_settings_list[0].get("default_model", "") if _room_openai_settings_list else ""
                room_openai_model_dropdown = gr.Dropdown(
                    choices=_room_initial_models,
                    value=_room_initial_default_model,
                    label="デフォルトモデル",
                    interactive=True,
                    allow_custom_value=True,
                    info="プロファイル選択で自動入力されるか、直接入力できます"
                )

                with gr.Row():
                    room_fetch_models_button = gr.Button("📥 モデルリスト取得", variant="secondary", size="sm")
                    room_openai_free_only_checkbox = gr.Checkbox(label="無料枠のみ (OpenRouter等)", value=False, interactive=True)
                    room_toggle_favorite_button = gr.Button("⭐ お気に入りに追加/削除", variant="secondary", size="sm")
                gr.Markdown("⚠️ すべてのモデルがNexus Arkで動作するわけではありません。", elem_id="openai_model_warning")

                # ツール使用オンオフ
                room_openai_tool_use_checkbox = gr.Checkbox(
                    label="ツール使用（Function Calling）を有効にする",
                    value=True,
                    interactive=True,
                    info="OFFにすると、AIはWeb検索・画像生成・記憶編集などのツールを使用できなくなりますが、ツール非対応モデルでも会話できるようになります。"
                )

            # --- Anthropic設定グループ ---
            with gr.Group(visible=False) as room_anthropic_settings_group:
                room_anthropic_model_dropdown = gr.Dropdown(
                    choices=["claude-3-7-sonnet-20250219", "claude-3-5-sonnet-20241022", "claude-3-5-haiku-20241022", "claude-3-opus-20240229"],
                    label="このルームで使用するAnthropicモデル",
                    interactive=True,
                    allow_custom_value=True
                )
                room_fetch_anthropic_models_button = gr.Button("📥 最新モデルを取得", variant="secondary", size="sm")

            # --- Claude サブスクリプション設定グループ ---
            with gr.Group(visible=False) as room_claude_subscription_settings_group:
                room_claude_subscription_delegation_warning = gr.Markdown(
                    "⚠️ Claudeサブスク通常会話プロバイダはツール呼び出し非対応のため、会話中に委任ツールを呼べません。委任を使う場合はツール対応プロバイダ、または今後の委任実行モデル分離設定を使ってください。",
                    visible=False,
                )
                room_claude_subscription_model_dropdown = gr.Dropdown(
                    choices=[
                        ("Default (default)", "default"),
                        ("Sonnet (sonnet)", "sonnet"),
                        ("Opus (opus)", "opus"),
                        ("Haiku (haiku)", "haiku"),
                    ],
                    label="このルームで使用するClaudeサブスクモデル",
                    interactive=True,
                    allow_custom_value=True,
                    info="共通設定のOAuth tokenまたはClaude Codeログイン情報で取得したモデルを選択できます"
                )
                room_fetch_claude_subscription_models_button = gr.Button("📥 モデルリスト取得", variant="secondary", size="sm")
                room_claude_subscription_status = gr.Markdown("Claudeサブスクリプション: 未テスト")

            # ローカル (GGUF) 用の案内
            with gr.Column(visible=False) as room_local_settings_group:
                gr.Markdown("#### 💻 ローカル (GGUF直接ロード) 設定")
                gr.Markdown(
                    "✅ **共通設定のパスを使用します**\n"
                    "このモードでは、[共通]タブの「🔑 APIキー / Webhook管理」で設定したGGUFモデルパスのファイルが使用されます。\n"
                    "（ルームごとに別のGGUFファイルを指定する機能は現在準備中です）"
                )

            room_reasoning_panel = build_response_reasoning_panel(
                scope="room", room_name=effective_initial_room,
            )

        with gr.Accordion("🖼️ 情景描写設定", open=False):
            gr.Markdown("<small>✓ 変更はこのルームに自動保存されます。</small>")
            enable_scenery_system_checkbox = gr.Checkbox(
                label="🖼️ このルームで情景描写システムを有効にする",
                info="有効にすると、チャット画面右側に情景が表示され、AIもそれを認識します。",
                interactive=True
            )
        with gr.Accordion("🗓️ カレンダー連携（このルーム）", open=False):
            gr.Markdown("<small>✓ 変更はこのルームに自動保存されます。</small>")
            gr.Markdown(
                "このルームのペルソナにカレンダーをどう見せるかを設定します。"
                "（共通設定でGoogleカレンダー連携が有効な場合のみ機能します）"
            )
            room_gcal_inject_cb = gr.Checkbox(
                label="このルームに本日の予定サマリーを見せる",
                info="ペルソナの状況認識に予定を注入し、会話で予定に触れられるようにします。",
                value=False, interactive=True
            )
            room_gcal_reminder_cb = gr.Checkbox(
                label="このルームでカレンダーのリマインダーを受け取る",
                info="通知が設定された予定の時刻前に、ペルソナがアラームで声かけします（既定: オフ）。",
                value=False, interactive=True
            )
            room_gcal_read_mode = gr.Radio(
                label="このペルソナが読み取れるカレンダー",
                choices=[
                    ("共通の読み取り設定を継承", "inherit"),
                    ("このルームだけ個別に選択", "custom"),
                    ("カレンダーを一切見せない", "none"),
                ],
                value="inherit",
                info="個別に選択すると、ほかのペルソナ専用カレンダーをこのルームから隠せます。",
                interactive=True,
            )
            room_gcal_read_calendars = gr.CheckboxGroup(
                label="このルームから読み取れるカレンダー",
                choices=[], value=[], interactive=False,
                info="共通設定の同期対象から、このペルソナに見せるカレンダーだけを選びます。",
            )
            gr.Markdown(
                "⚠️ **書き込み先に指定したカレンダーは、ペルソナが承認なしで自由に編集・登録できます**"
                "（会話中だけでなく自律行動中も。ささやかなサプライズになることがあります）。"
                "そのため、**普段お使いのカレンダーとは分けた『ペルソナ専用カレンダー』を新規作成して指定することを強くお勧めします**。"
                "未指定のルームでは書き込みは無効で、メインカレンダー等には決して書き込まれません。"
            )
            room_gcal_write_dropdown = gr.Dropdown(
                label="ペルソナ専用の書き込み先カレンダー（任意）",
                info="未指定なら書き込みは無効です。書いた予定も読ませる場合は、上の個別読み取り対象にも同じカレンダーを選んでください。",
                choices=[("（書き込み無効）", "")], value="", interactive=True
            )
        with gr.Accordion("📜 チャット表示設定", open=False):
            gr.Markdown("<small>💾 逐次表示設定は自動保存されます。スタイル・文字サイズ・行間はプレビューのみで、「デザイン」→「ルーム別デザイン」の保存ボタンを押すまで保存されません。</small>")
            with gr.Group():
                gr.Markdown("##### 逐次表示設定")
                enable_typewriter_effect_checkbox = gr.Checkbox(
                    label="タイプライター風の逐次表示を有効化",
                    value=True,
                    interactive=True,
                )
                streaming_speed_slider = gr.Slider(
                    minimum=0.0, maximum=0.1, step=0.001, value=constants.DEFAULT_STREAMING_SPEED,
                    label="1文字あたりの待ち時間（秒）",
                    info="値が小さいほど速く、大きいほどゆっくり表示されます。0は一括表示です。この設定は表示演出の待ち時間で、AIの生成速度は変わりません。",
                    interactive=True
                )

            with gr.Group():
                gr.Markdown("##### 表示モード")
                # --- [v19] Novel Mode Toggle ---
                chat_style_radio = gr.Radio(
                    choices=["Chat (Default)", "Novel (Text only)"],
                    label="スタイル選択",
                    value="Chat (Default)",
                    interactive=True,
                    info="「Novel」にすると吹き出しや枠線が消え、小説のような表示になります。"
                )

            with gr.Group():
                gr.Markdown("##### 文字サイズ・行間")
                font_size_slider = gr.Slider(minimum=10, maximum=30, value=15, step=1, label="文字サイズ (px)", interactive=True)
                line_height_slider = gr.Slider(minimum=1.0, maximum=3.0, value=1.6, step=0.1, label="行間", interactive=True)

            # style_injector moved to Palette tab to ensure active rendering
        with gr.Accordion("🎤 音声設定", open=False):
            gr.Markdown("<small>✓ 変更はこのルームに自動保存されます。</small>")
            gr.Markdown("チャットの発言を選択して、ここで設定した声で再生できます。")
            room_tts_provider_dropdown = gr.Dropdown(
                label="TTSプロバイダ",
                choices=config_manager.get_tts_provider_choices_for_ui(),
                value=config_manager.tts_provider_display_from_key("gemini"),
                interactive=True,
                allow_custom_value=False
            )
            openai_provider_names = [s["name"] for s in config_manager.get_openai_settings_list()]
            room_tts_profile_dropdown = gr.Dropdown(
                label="使用するOpenAI互換プロファイル",
                choices=openai_provider_names,
                value=openai_provider_names[0] if openai_provider_names else None,
                visible=False,
                interactive=True,
                allow_custom_value=True
            )
            with gr.Row():
                room_tts_model_dropdown = gr.Dropdown(
                    label="TTSモデル",
                    choices=config_manager.get_tts_model_choices("gemini"),
                    value="gemini-3.1-flash-tts-preview",
                    interactive=True,
                    allow_custom_value=True,
                    scale=4
                )
                room_fetch_tts_models_button = gr.Button("📥 TTSモデル取得", variant="secondary", size="sm", scale=1)
            with gr.Row():
                room_voice_dropdown = gr.Dropdown(
                    label="声を選択（個別）",
                    choices=config_manager.get_tts_voice_choices("gemini"),
                    interactive=True,
                    allow_custom_value=True,
                    scale=4
                )
                room_refresh_speakers_button = gr.Button("🔄 話者リスト更新", size="sm", variant="secondary", scale=1)
            room_voice_style_prompt_textbox = gr.Textbox(label="音声スタイル / 指示プロンプト", placeholder="例：囁くように、楽しそうに、落ち着いたトーンで", interactive=True)
            with gr.Accordion("🔊 ローカルTTS（VOICEVOX等）音響パラメータ調整", open=False):
                room_voice_speed_slider = gr.Slider(minimum=0.5, maximum=2.0, step=0.05, value=1.0, label="話速", info="音声の速度を調整します。(デフォルト: 1.0)", interactive=True)
                room_voice_pitch_slider = gr.Slider(minimum=-0.15, maximum=0.15, step=0.01, value=0.0, label="音高", info="音声の高さを調整します。(デフォルト: 0.0)", interactive=True)
                room_voice_intonation_slider = gr.Slider(minimum=0.0, maximum=2.0, step=0.05, value=1.0, label="抑揚", info="音声の抑揚（メロディの強さ）を調整します。(デフォルト: 1.0)", interactive=True)
                room_voice_volume_slider = gr.Slider(minimum=0.5, maximum=2.0, step=0.05, value=1.0, label="音量", info="音声の大きさを調整します。(デフォルト: 1.0)", interactive=True)
            with gr.Row():
                room_preview_text_textbox = gr.Textbox(value="こんにちは、Nexus Arkです。これは音声のテストです。", show_label=False, scale=3)
                room_preview_voice_button = gr.Button("試聴", scale=1)
            open_audio_folder_button = gr.Button("📂 現在のルームの音声フォルダを開く", variant="secondary")
        with gr.Accordion("🔬 AI生成パラメータ調整", open=False):
            gr.Markdown("<small>✓ 変更はこのルームに自動保存されます。</small>")
            gr.Markdown("このルームの応答の「創造性」と「安全性」を調整します。")
            room_temperature_slider = gr.Slider(minimum=0.0, maximum=2.0, step=0.05, value=1.0, label="Temperature", info="値が高いほど、AIの応答がより創造的で多様になります。(推奨: 0.7 ~ 0.9)")
            room_top_p_slider = gr.Slider(minimum=0.0, maximum=1.0, step=0.01, value=0.95, label="Top-P", info="値が低いほど、ありふれた単語が選ばれやすくなります。(推奨: 0.95)")
            safety_choices = ["ブロックしない", "低リスク以上をブロック", "中リスク以上をブロック", "高リスクのみブロック"]
            with gr.Row():
                room_safety_harassment_dropdown = gr.Dropdown(choices=safety_choices, label="嫌がらせコンテンツ", interactive=True, allow_custom_value=True)
                room_safety_hate_speech_dropdown = gr.Dropdown(choices=safety_choices, label="ヘイトスピーチ", interactive=True, allow_custom_value=True)
            with gr.Row():
                room_safety_sexually_explicit_dropdown = gr.Dropdown(choices=safety_choices, label="性的コンテンツ", interactive=True, allow_custom_value=True)
                room_safety_dangerous_content_dropdown = gr.Dropdown(choices=safety_choices, label="危険なコンテンツ", interactive=True, allow_custom_value=True)

        with gr.Accordion("📡 送信コンテキスト設定", open=False):
            gr.Markdown("<small>✓ 変更はこのルームに自動保存されます。</small>")
            room_api_history_limit_dropdown = gr.Dropdown(
                choices=list(constants.API_HISTORY_LIMIT_OPTIONS.values()),
                label="APIへの履歴送信（短期記憶の長さ）",
                info="AIに送信する直近の会話ログの長さを設定します。",
                interactive=True, allow_custom_value=True)

            # --- 自動会話要約設定 ---
            room_auto_summary_checkbox = gr.Checkbox(
                label="本日分が長くなったら自動で要約する",
                info="閾値を超えると、古い会話を要約してAPIコストを削減します。",
                interactive=True
            )
            room_auto_summary_threshold_slider = gr.Slider(
                minimum=constants.AUTO_SUMMARY_MIN_THRESHOLD,
                maximum=constants.AUTO_SUMMARY_MAX_THRESHOLD,
                step=1000,
                value=constants.AUTO_SUMMARY_DEFAULT_THRESHOLD,
                label="要約閾値（文字数）",
                info="この文字数を超えたら要約を開始します。",
                interactive=True,
                visible=False  # チェックボックスONで表示
            )

            room_episode_memory_days_dropdown = gr.Dropdown(
                choices=list(constants.EPISODIC_MEMORY_OPTIONS.values()),
                label="エピソード記憶の参照期間（中期記憶）",
                info="生ログより前の期間について、要約された記憶をどれくらい遡って参照するか設定します。",
                interactive=True, allow_custom_value=True)

            room_enable_retrieval_checkbox = gr.Checkbox(
                label="記憶の想起（長期記憶）を有効化",
                info="▼AIが応答する前に、記憶や過去ログから関連情報を自律的に検索・想起します。",
                interactive=True
            )

            room_include_knowledge_retrieval_checkbox = gr.Checkbox(
                label="ナレッジも自動想起に含める（関連時のみ）",
                info="『記憶の想起』が有効なとき、会話に関連するナレッジを最大3件、応答の参考情報として自動検索します。",
                value=False,
                interactive=True
            )

            room_display_thoughts_checkbox = gr.Checkbox(
                label="AIの思考過程 [THOUGHT] をチャットに表示する",
                interactive=True
            )
            room_send_thoughts_checkbox = gr.Checkbox(label="思考過程をAPIに送信", interactive=True)

            room_add_timestamp_checkbox = gr.Checkbox(label="メッセージにタイムスタンプを追加", interactive=True)
            room_send_current_time_checkbox = gr.Checkbox(
                label="現在時刻をAPIに送信",
                info="▼挨拶の自然さを向上させますが、特定の時間帯を演じたい場合はOFFにしてください。",
                interactive=True
            )

            room_send_notepad_checkbox = gr.Checkbox(label="メモ帳の内容をAPIに送信", interactive=True)
            room_use_common_prompt_checkbox = gr.Checkbox(label="共通ツールプロンプトを送信", interactive=True)
            room_send_core_memory_checkbox = gr.Checkbox(label="コアメモリをAPIに送信", interactive=True)
            room_send_scenery_checkbox = gr.Checkbox(
                label="情景画像をAIに共有",
                info="▼現在の景色をAIに見せます。送信タイミングは下で選択。",
                interactive=True,
                visible=True
            )
            room_scenery_send_mode_dropdown = gr.Dropdown(
                choices=["変更時のみ", "毎ターン"],
                value="変更時のみ",
                label="送信タイミング",
                info="「変更時のみ」=場所移動・画像更新時、「毎ターン」=毎回送信",
                interactive=True,
                visible=True, allow_custom_value=True)
            auto_memory_enabled_checkbox = gr.Checkbox(label="対話の自動記憶を有効化", interactive=True, visible=False)
            room_enable_self_awareness_checkbox = gr.Checkbox(
                label="自己意識機能（動機・感情検出・夢の指針・目標）",
                info="▼AIが動機や感情を認識し、夢の指針や目標をコンテキストに含めます。OFFにするとAPIコストを削減できます。",
                interactive=True,
                value=True
            )

    return {
        "room_settings_info": room_settings_info,
        "room_settings_save_status": room_settings_save_status,
        "refresh_room_settings_button": refresh_room_settings_button,
        "room_provider_accordion": room_provider_accordion,
        "room_provider_radio": room_provider_radio,
        "room_google_settings_group": room_google_settings_group,
        "room_model_dropdown": room_model_dropdown,
        "room_fetch_gemini_models_button": room_fetch_gemini_models_button,
        "room_ai_studio_settings": room_ai_studio_settings,
        "room_api_key_dropdown": room_api_key_dropdown,
        "room_rotation_dropdown": room_rotation_dropdown,
        "room_thinking_level_dropdown": room_thinking_level_dropdown,
        "open_explicit_cache_guide_btn": open_explicit_cache_guide_btn,
        "room_gemini_explicit_cache_enabled_checkbox": room_gemini_explicit_cache_enabled_checkbox,
        "room_gemini_explicit_cache_pause_button": room_gemini_explicit_cache_pause_button,
        "room_gemini_explicit_cache_ttl_slider": room_gemini_explicit_cache_ttl_slider,
        "room_gemini_explicit_cache_tool_limit_slider": room_gemini_explicit_cache_tool_limit_slider,
        "room_gemini_explicit_cache_status": room_gemini_explicit_cache_status,
        "room_gemini_connection_panel": room_gemini_connection_panel,
        "room_openai_settings_group": room_openai_settings_group,
        "room_openai_profile_dropdown": room_openai_profile_dropdown,
        "room_openai_base_url_input": room_openai_base_url_input,
        "room_openai_api_key_input": room_openai_api_key_input,
        "room_openai_model_dropdown": room_openai_model_dropdown,
        "room_fetch_models_button": room_fetch_models_button,
        "room_openai_free_only_checkbox": room_openai_free_only_checkbox,
        "room_toggle_favorite_button": room_toggle_favorite_button,
        "room_openai_tool_use_checkbox": room_openai_tool_use_checkbox,
        "room_anthropic_settings_group": room_anthropic_settings_group,
        "room_anthropic_model_dropdown": room_anthropic_model_dropdown,
        "room_fetch_anthropic_models_button": room_fetch_anthropic_models_button,
        "room_claude_subscription_settings_group": room_claude_subscription_settings_group,
        "room_claude_subscription_delegation_warning": room_claude_subscription_delegation_warning,
        "room_claude_subscription_model_dropdown": room_claude_subscription_model_dropdown,
        "room_fetch_claude_subscription_models_button": room_fetch_claude_subscription_models_button,
        "room_claude_subscription_status": room_claude_subscription_status,
        "room_local_settings_group": room_local_settings_group,
        "room_reasoning_panel": room_reasoning_panel,
        "enable_scenery_system_checkbox": enable_scenery_system_checkbox,
        "room_gcal_inject_cb": room_gcal_inject_cb,
        "room_gcal_reminder_cb": room_gcal_reminder_cb,
        "room_gcal_read_mode": room_gcal_read_mode,
        "room_gcal_read_calendars": room_gcal_read_calendars,
        "room_gcal_write_dropdown": room_gcal_write_dropdown,
        "enable_typewriter_effect_checkbox": enable_typewriter_effect_checkbox,
        "streaming_speed_slider": streaming_speed_slider,
        "chat_style_radio": chat_style_radio,
        "font_size_slider": font_size_slider,
        "line_height_slider": line_height_slider,
        "room_tts_provider_dropdown": room_tts_provider_dropdown,
        "room_tts_profile_dropdown": room_tts_profile_dropdown,
        "room_tts_model_dropdown": room_tts_model_dropdown,
        "room_fetch_tts_models_button": room_fetch_tts_models_button,
        "room_voice_dropdown": room_voice_dropdown,
        "room_refresh_speakers_button": room_refresh_speakers_button,
        "room_voice_style_prompt_textbox": room_voice_style_prompt_textbox,
        "room_voice_speed_slider": room_voice_speed_slider,
        "room_voice_pitch_slider": room_voice_pitch_slider,
        "room_voice_intonation_slider": room_voice_intonation_slider,
        "room_voice_volume_slider": room_voice_volume_slider,
        "room_preview_text_textbox": room_preview_text_textbox,
        "room_preview_voice_button": room_preview_voice_button,
        "open_audio_folder_button": open_audio_folder_button,
        "room_temperature_slider": room_temperature_slider,
        "room_top_p_slider": room_top_p_slider,
        "room_safety_harassment_dropdown": room_safety_harassment_dropdown,
        "room_safety_hate_speech_dropdown": room_safety_hate_speech_dropdown,
        "room_safety_sexually_explicit_dropdown": room_safety_sexually_explicit_dropdown,
        "room_safety_dangerous_content_dropdown": room_safety_dangerous_content_dropdown,
        "room_api_history_limit_dropdown": room_api_history_limit_dropdown,
        "room_auto_summary_checkbox": room_auto_summary_checkbox,
        "room_auto_summary_threshold_slider": room_auto_summary_threshold_slider,
        "room_episode_memory_days_dropdown": room_episode_memory_days_dropdown,
        "room_enable_retrieval_checkbox": room_enable_retrieval_checkbox,
        "room_include_knowledge_retrieval_checkbox": room_include_knowledge_retrieval_checkbox,
        "room_display_thoughts_checkbox": room_display_thoughts_checkbox,
        "room_send_thoughts_checkbox": room_send_thoughts_checkbox,
        "room_add_timestamp_checkbox": room_add_timestamp_checkbox,
        "room_send_current_time_checkbox": room_send_current_time_checkbox,
        "room_send_notepad_checkbox": room_send_notepad_checkbox,
        "room_use_common_prompt_checkbox": room_use_common_prompt_checkbox,
        "room_send_core_memory_checkbox": room_send_core_memory_checkbox,
        "room_send_scenery_checkbox": room_send_scenery_checkbox,
        "room_scenery_send_mode_dropdown": room_scenery_send_mode_dropdown,
        "auto_memory_enabled_checkbox": auto_memory_enabled_checkbox,
        "room_enable_self_awareness_checkbox": room_enable_self_awareness_checkbox,
    }
