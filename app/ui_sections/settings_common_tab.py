"""共通設定のレイアウト。"""

import gradio as gr

import config_manager
import constants
import ui_handlers


def build_settings_common_tab(_get_internal_initial_choices, wire_system_optimization) -> dict:
    """共通を構築し、本体の配線で使う部品を返す。"""
    with gr.TabItem("共通") as common_settings_tab:
        common_settings_status = gr.Markdown("共通設定: 最新状態を読み込み済み", elem_classes=["settings-save-status"])
        refresh_common_settings_button = gr.Button(
            "🔄 共通設定を最新の状態に更新",
            variant="secondary",
            size="sm",
        )
        gr.Markdown(
            "<small>PC・スマホなど別のブラウザで変更した共通設定を、設定ファイルから再取得します。</small>"
        )
        with gr.Accordion("🔑 APIキー / Webhook管理", open=False):
            gr.Markdown("<small>💾 APIキーとWebhookは各保存ボタンで保存します。有料キーの指定は変更時に自動保存されます。</small>")
            with gr.Accordion("Gemini（AI Studio）", open=False):
                gemini_key_name_input = gr.Textbox(label="キーの名前（管理用の半角英数字）", placeholder="例: my_personal_key")
                gemini_key_value_input = gr.Textbox(label="APIキーの値", type="password")
                with gr.Row():
                    save_gemini_key_button = gr.Button("新しいキーを追加", variant="primary")
                gr.Markdown("---")
                gemini_delete_key_dropdown = gr.Dropdown(
                    label="削除するキーを選択",
                    choices=config_manager.get_api_key_choices_for_ui(),
                    interactive=True
                )
                delete_gemini_key_button = gr.Button("選択したキーを削除", variant="secondary")
                gr.Markdown("---")
                gr.Markdown("#### 登録済みAPIキーリスト\nチェックを入れたキーが、有料プラン（Pay-as-you-go）として扱われます。")
                paid_keys_checkbox_group = gr.CheckboxGroup(
                    label="有料プランのキーを選択",
                    choices=[pair[1] for pair in config_manager.get_api_key_choices_for_ui()],
                    value=config_manager.CONFIG_GLOBAL.get("paid_api_key_names", []),
                    interactive=True
                )
            from gemini_connection_ui import build_vertex_key_management_panel
            vertex_key_management_panel = build_vertex_key_management_panel()

            # [新規追加] OpenAI 公式
            with gr.Accordion("OpenAI 公式 APIキー", open=False) as openai_official_api_key_group:
                gr.Markdown("💡 **OpenAI APIキー**: [platform.openai.com](https://platform.openai.com/api-keys) で取得してください。\n\n※保存すると「OpenAI」プロファイルとして登録・更新されます。")
                # 初期値取得 (OpenAIプロファイルがあればそのキーを表示。過去互換のため OpenAI Official も探す)
                _openai_profile = config_manager.get_openai_setting_by_name("OpenAI") or config_manager.get_openai_setting_by_name("OpenAI Official")
                _openai_key = _openai_profile.get("api_key", "") if _openai_profile else ""

                openai_official_api_key_input = gr.Textbox(
                    label="OpenAI APIキー",
                    type="password",
                    placeholder="sk-proj-...",
                    value=_openai_key,
                    interactive=True
                )
                save_openai_official_key_button = gr.Button("OpenAI APIキーを保存", variant="primary", size="sm")

            # Anthropic (Claude) [Phase 4]
            with gr.Accordion("Anthropic (Claude)", open=False) as anthropic_api_key_group:
                gr.Markdown("💡 **Anthropic APIキー**: [console.anthropic.com](https://console.anthropic.com/) でAPIキーを取得してください。")
                anthropic_api_key_input_simple = gr.Textbox(
                    label="Anthropic APIキー",
                    type="password",
                    placeholder="sk-ant-...",
                    value=config_manager.ANTHROPIC_API_KEY or "",
                    interactive=True
                )
                save_anthropic_key_button = gr.Button("Anthropic APIキーを保存", variant="primary", size="sm")

            # Zhipu AI [Phase 3]
            with gr.Accordion("Zhipu AI", open=False) as zhipu_api_key_group:
                gr.Markdown("💡 **Zhipu AI APIキー**: `https://open.bigmodel.cn/usercenter/apikeys` でAPIキーを取得してください（登録で500万トークン無料）。")
                zhipu_api_key_input = gr.Textbox(
                    label="Zhipu APIキー",
                    type="password",
                    placeholder="[API_KEY_ID].[API_KEY_SECRET]",
                    value=config_manager.ZHIPU_API_KEY or "",
                    interactive=True
                )
                save_zhipu_key_button = gr.Button("Zhipu APIキーを保存", variant="primary", size="sm")

            # Groq [Phase 3b]
            with gr.Accordion("Groq", open=False) as groq_api_key_group:
                gr.Markdown("💡 **Groq APIキー**: console.groq.com/keys でAPIキーを取得してください（無料枠あり・毎日リセット）。")
                groq_api_key_input = gr.Textbox(
                    label="Groq APIキー",
                    type="password",
                    placeholder="gsk_...",
                    value=config_manager.GROQ_API_KEY or "",
                    interactive=True
                )
                save_groq_key_button = gr.Button("Groq APIキーを保存", variant="primary", size="sm")

            # Moonshot AI (Kimi) [Phase 3d]
            with gr.Accordion("Moonshot AI (Kimi)", open=False) as moonshot_api_key_group:
                gr.Markdown("💡 **Moonshot APIキー**: `https://platform.moonshot.cn` で取得")
                moonshot_api_key_input = gr.Textbox(
                    label="Moonshot APIキー",
                    type="password",
                    placeholder="sk-...",
                    value=config_manager.MOONSHOT_API_KEY or "",
                    interactive=True
                )
                save_moonshot_key_button = gr.Button("Moonshot APIキーを保存", variant="primary", size="sm")


            # [Phase 4] Nvidia NIM
            with gr.Accordion("Nvidia NIM", open=False) as nim_api_key_group:
                gr.Markdown("💡 **Nvidia NIM APIキー**: [build.nvidia.com](https://build.nvidia.com/) でAPIキーを取得してください。\n\n※保存すると自動的にOpenAI互換プロファイルとして登録されます。")
                nim_api_key_input = gr.Textbox(
                    label="Nvidia NIM APIキー",
                    type="password",
                    placeholder="nvapi-...",
                    value=config_manager.NIM_API_KEY or "",
                    interactive=True
                )
                save_nim_key_button = gr.Button("Nvidia NIM APIキーを保存", variant="primary", size="sm")

            # [Phase 4] X.ai (Grok)
            with gr.Accordion("X.ai (Grok)", open=False) as xai_api_key_group:
                gr.Markdown("💡 **X.ai APIキー**: [console.x.ai](https://console.x.ai/) でAPIキーを取得してください。\n\n※保存すると自動的にOpenAI互換プロファイルとして登録されます。")
                xai_api_key_input = gr.Textbox(
                    label="X.ai APIキー",
                    type="password",
                    placeholder="xai-...",
                    value=config_manager.XAI_API_KEY or "",
                    interactive=True
                )
                save_xai_key_button = gr.Button("X.ai APIキーを保存", variant="primary", size="sm")

            # ElevenLabs (TTS)
            with gr.Accordion("ElevenLabs (TTS)", open=False) as elevenlabs_api_key_group:
                gr.Markdown("💡 **ElevenLabs APIキー**: [elevenlabs.io/app/settings/api-keys](https://elevenlabs.io/app/settings/api-keys) でAPIキーを取得してください。\n\n※音声設定でTTSプロバイダにElevenLabsを選んだ場合に使用されます。")
                elevenlabs_api_key_input = gr.Textbox(
                    label="ElevenLabs APIキー",
                    type="password",
                    placeholder="sk_...",
                    value=config_manager.CONFIG_GLOBAL.get("elevenlabs_api_key", ""),
                    interactive=True
                )
                save_elevenlabs_key_button = gr.Button("ElevenLabs APIキーを保存", variant="primary", size="sm")

            # Hugging Face
            with gr.Accordion("Hugging Face", open=False):
                gr.Markdown("💡 **Hugging Face APIキー**: [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens) で取得してください。\n\n※設定すると、画像生成とテキスト生成の両方で共通して利用できるようになります。\n※下のボタンから、テキスト生成用のカスタムOpenAI互換プロバイダーとして追加できます。")
                huggingface_api_token_input_main = gr.Textbox(
                    label="Hugging Face APIキー",
                    type="password",
                    placeholder="hf_...",
                    value=config_manager.CONFIG_GLOBAL.get("image_generation_settings", {}).get("huggingface_api_token", ""),
                    interactive=True
                )
                with gr.Row():
                    save_huggingface_key_button_main = gr.Button("Hugging Face APIキーを保存", variant="primary", size="sm")
                    add_hf_preset_button = gr.Button("🗂️ テキスト生成用プリセットを追加", variant="secondary", size="sm")

            # Pollinations.ai
            with gr.Accordion("Pollinations.ai", open=False):
                gr.Markdown("💡 **Pollinations.ai**: 最新モデル（qwen-coder 等）の利用には [enter.pollinations.ai](https://enter.pollinations.ai) で無料取得できるAPIキーの入力が必要です。\n\n※取得したキーは下記の入力欄に保存してください。\n※下のボタンから、テキスト生成用のカスタムOpenAI互換プロバイダーとして追加できます。")
                pollinations_api_key_input_main = gr.Textbox(
                    label="Pollinations APIキー",
                    type="password",
                    placeholder="キーをお持ちの場合に入力してください",
                    value=config_manager.CONFIG_GLOBAL.get("image_generation_settings", {}).get("pollinations_api_key", ""),
                    interactive=True
                )
                with gr.Row():
                    save_pollinations_key_button_main = gr.Button("Pollinations APIキーを保存", variant="primary", size="sm")
                    add_pollinations_preset_button = gr.Button("🐝 テキスト生成用プリセットを追加", variant="secondary", size="sm")

            # [Phase 4] カスタムOpenAI互換プロバイダの追加
            with gr.Accordion("🔌 カスタムOpenAI互換プロバイダーの追加", open=False):
                gr.Markdown("💡 VLLM, LM Studio, またはその他のOpenAI互換APIを提供するサーバーを登録します。")
                custom_openai_name_input = gr.Textbox(label="プロパティ名 (例: LM Studio, My Server)", placeholder="My Local Server")
                custom_openai_url_input = gr.Textbox(label="Base URL", placeholder="http://localhost:1234/v1")
                custom_openai_key_input = gr.Textbox(label="APIキー (不要な場合は空欄)", type="password", placeholder="sk-...")
                add_custom_openai_button = gr.Button("このプロバイダーを追加・保存", variant="primary", size="sm")

            # Webhook管理
            with gr.Accordion("Pushover", open=False):
                pushover_user_key_input = gr.Textbox(label="Pushover User Key", type="password", value=config_manager.CONFIG_GLOBAL.get("pushover_user_key", ""), interactive=True)
                pushover_app_token_input = gr.Textbox(label="Pushover App Token/Key", type="password", value=config_manager.CONFIG_GLOBAL.get("pushover_app_token", ""), interactive=True)
                save_pushover_config_button = gr.Button("Pushover設定を保存", variant="primary")
            with gr.Accordion("Discord", open=False):
                discord_webhook_input = gr.Textbox(label="Discord Webhook URL", type="password", value=config_manager.CONFIG_GLOBAL.get("notification_webhook_url", ""), interactive=True)
                save_discord_webhook_button = gr.Button("Discord Webhookを保存", variant="primary")

            # ローカルLLM (Ollama)
            with gr.Accordion("💻 ローカルLLM (Ollama / GGUF)", open=False) as local_llm_group:
                open_local_llm_guide_btn = gr.Button("📖 導入ガイドを表示", variant="secondary", size="sm")
                gr.Markdown(
                    "💡 **ローカルLLM**: ローカルでモデルを動かす場合は **Ollama** または **直接GGUFロード** が利用可能です。\n"
                    "1. Ollamaを使う場合: <a href='https://ollama.com/' target='_blank' style='color: #4da6ff; text-decoration: underline;'>公式サイト</a> からインストールし、接続設定を追加します。\n"
                    "2. GGUFを直接使う場合: 下記のパス指定欄にモデルファイルのパスを入力して保存してください。"
                )
                add_ollama_profile_button = gr.Button("Ollama用の接続設定を追加", variant="primary", size="sm")
                gr.Markdown("---", elem_classes=["separator"])
                gr.Markdown(
                    "🚀 **直接GGUFモデルをロードする場合 (VRAM 4GB以下推奨)**:"
                )
                local_model_path_input = gr.Textbox(
                    label="GGUFモデルパス",
                    placeholder="/path/to/model.gguf",
                    value=config_manager.LOCAL_MODEL_PATH or "",
                    info="ローカルに保存したGGUFモデルファイルの絶対パス",
                    interactive=True
                )
                save_local_model_path_button = gr.Button("モデルパスを保存", variant="primary", size="sm")

            # Tavily (Web Search) [Phase 3]
            with gr.Accordion("Tavily (Web検索)", open=False) as tavily_api_key_group:
                gr.Markdown("💡 **Tavily APIキー**: [tavily.com](https://tavily.com) で無料アカウントを作成してAPIキーを取得してください（月1000クレジット無料）。")
                tavily_api_key_input = gr.Textbox(
                    label="Tavily APIキー",
                    type="password",
                    placeholder="tvly-...",
                    value=config_manager.TAVILY_API_KEY or "",
                    interactive=True
                )
                save_tavily_key_button = gr.Button("Tavily APIキーを保存", variant="primary", size="sm")



            gr.Markdown("⚠️ **注意:** APIキーやWebhook URLはPC上の `config.json` ファイルに平文で保存されます。取り扱いには十分ご注意ください。")

        with gr.Accordion("📊 API使用量の概算", open=False):
            gr.Markdown("<small>ℹ️ 表示専用です。読み込んでも設定は変更されません。</small>")
            usage_summary_markdown = gr.Markdown(
                '<span class="usage-summary-compact">「🔄 最新の状態に更新」で概算を表示します。</span>'
            )
            open_usage_detail_button = gr.Button("📊 詳細をポップアップで表示", variant="primary", size="sm")
            refresh_usage_summary_button = gr.Button("🔄 最新の状態に更新", variant="secondary", size="sm")

        with gr.Accordion("⚡ AIモデルプロバイダ設定（デフォルト）", open=False) as common_provider_accordion:
            gr.Markdown("<small>💾 Google設定は変更時に自動保存されます。OpenAI互換・Anthropic・Claudeサブスク・ローカル設定は各保存ボタンを押してください。</small>")
            gr.Markdown("会話に使用するAIモデルのプロバイダを切り替えます。")

            from ui_handlers import provider_connections as provider_connection_handlers
            current_provider = provider_connection_handlers.service.provider_choice()

            provider_radio = gr.Radio(
                choices=provider_connection_handlers.PROVIDER_CHOICES,
                value=current_provider,
                label="共通の接続先",
                elem_id="global_provider_connection",
                interactive=True
            )

            from gemini_connection_ui import build_gemini_connection_panel

            # --- Google設定エリア ---
            with gr.Group(visible=(current_provider in {"google", "vertex"})) as google_settings_group:
                gr.Markdown(
                    "内部処理のGeminiも共通の接続先を使います。ルームの応答は「個別」で変更できます。"
                )
                model_dropdown = gr.Dropdown(
                    choices=config_manager.AVAILABLE_MODELS_GLOBAL,
                    value=config_manager.get_current_global_model(),
                    label="デフォルトAIモデル",
                    interactive=True,
                    allow_custom_value=True
                )
                thinking_level_dropdown = gr.Dropdown(
                    choices=list(constants.THINKING_LEVEL_OPTIONS.values()),
                    value=constants.THINKING_LEVEL_OPTIONS.get(
                        config_manager.CONFIG_GLOBAL.get("thinking_level", constants.DEFAULT_THINKING_LEVEL),
                        constants.THINKING_LEVEL_OPTIONS[constants.DEFAULT_THINKING_LEVEL]
                    ),
                    label="Thinking レベル (Gemini 3系)",
                    visible=False,  # 互換値は保持し、操作は統一推論パネルへ集約。
                    info="思考モデルの予算を指定します。高いほど深い推論が可能ですが、待ち時間や不安定化のリスクも増えます。",
                    interactive=True,
                    allow_custom_value=True
                )
                with gr.Row():
                    fetch_gemini_models_button = gr.Button("📥 モデルリスト取得", variant="secondary", size="sm")
                with gr.Group(elem_id="global_ai_studio_settings",
                              elem_classes=[] if current_provider == "google" else ["gemini-connection-hidden"]) as global_ai_studio_settings:
                    api_key_dropdown = gr.Dropdown(
                        label="使用するGemini APIキー（Developer API）",
                        elem_id="global_ai_studio_key",
                        choices=config_manager.get_api_key_choices_for_ui(),
                        value=config_manager.CONFIG_GLOBAL.get("last_api_key_name"),
                        interactive=True, allow_custom_value=True)
                    api_test_button = gr.Button("API接続をテスト", variant="secondary")
                    # [Phase 1.5] ローテーション設定
                    settings_rotation_checkbox = gr.Checkbox(
                        label="APIキー自動ローテーションを有効にする",
                        value=config_manager.CONFIG_GLOBAL.get("enable_api_key_rotation", True),
                        interactive=True,
                        info="Developer APIでレート制限 (429) が発生した場合、他の有効なキーに切り替えます。"
                    )

                global_gemini_connection_panel = build_gemini_connection_panel()

            # --- OpenAI互換設定エリア ---
            with gr.Group(visible=(current_provider == "openai")) as openai_settings_group:
                gr.Markdown("OpenAI・OpenRouter・Groqなどの接続プロファイルを選びます。",
                            elem_id="global_openai_provider_hint")
                openai_profiles = [s["name"] for s in config_manager.get_openai_settings_list()]
                current_openai_profile = config_manager.get_active_openai_profile_name()
                _current_openai_setting = config_manager.get_active_openai_setting() or {}

                openai_profile_dropdown = gr.Dropdown(
                    choices=openai_profiles,
                    value=current_openai_profile,
                    label="プロファイル選択",
                    interactive=True,
                    allow_custom_value=True # 新規追加されたプロファイルを許容
                )

                # --- 詳細パラメータパネル ---
                with gr.Accordion("⚙️ 詳細パラメータ設定", open=False):
                    gr.Markdown("💡 Temperatureなどの生成パラメータをプロファイルごとに保存します。")

                    with gr.Row():
                        openai_temperature_slider = gr.Slider(
                            minimum=0.0, maximum=2.0, step=0.1,
                            value=_current_openai_setting.get("temperature", 1.0), label="Temperature (生成温度)",
                            info="高いほど創造的、低いほど決定論的な回答になります。"
                        )
                        openai_top_p_slider = gr.Slider(
                            minimum=0.0, maximum=1.0, step=0.05,
                            value=_current_openai_setting.get("top_p", 1.0), label="Top P",
                            info="出力候補の多様性を制御します。"
                        )
                    with gr.Row():
                        openai_max_tokens_input = gr.Number(
                            label="Max Tokens",
                            value=_current_openai_setting.get("max_tokens"),
                            info="最大生成トークン数（空欄で制限なし / モデルのデフォルト）"
                        )

                with gr.Row():
                    openai_base_url_input = gr.Textbox(label="Base URL", value=_current_openai_setting.get("base_url", ""), placeholder="例: https://openrouter.ai/api/v1")
                    openai_api_key_input = gr.Textbox(label="API Key", value=_current_openai_setting.get("api_key", ""), type="password", placeholder="sk-...")

                # モデル選択をDropdownに変更
                # 現在のプロファイルからモデルリストを取得
                _current_models = _current_openai_setting.get("available_models", [])
                _current_default_model = _current_openai_setting.get("default_model", "")

                openai_model_dropdown = gr.Dropdown(
                    choices=_current_models,
                    value=_current_default_model,
                    label="デフォルトモデル",
                    interactive=True,
                    allow_custom_value=True,  # カスタム値の直接入力も許可
                    info="リストから選択するか、新しいモデル名を直接入力できます"
                )

                with gr.Row():
                    fetch_models_button = gr.Button("📥 モデルリスト取得", variant="secondary", size="sm")
                    _is_or_initial = "openrouter.ai" in _current_openai_setting.get("base_url", "").lower()
                    openai_free_only_checkbox = gr.Checkbox(label="無料枠のみ (OpenRouter等)", value=False, visible=_is_or_initial, interactive=True)
                    toggle_favorite_button = gr.Button("⭐ お気に入りに追加/削除", variant="secondary", size="sm")
                gr.Markdown("⚠️ すべてのモデルがNexus Arkで動作するわけではありません。", elem_id="common_openai_model_warning")

                # 【ツール不使用モード】ツール使用チェックボックス
                _tool_use_enabled = _current_openai_setting.get("tool_use_enabled", True)
                openai_tool_use_checkbox = gr.Checkbox(
                    label="ツール使用（Function Calling）を有効にする",
                    value=_tool_use_enabled,
                    interactive=True,
                    info="OFFにすると、AIはWeb検索・画像生成・記憶編集などのツールを使用できなくなりますが、ツール非対応モデルでも会話できるようになります。"
                )

                save_openai_config_button = gr.Button("このプロファイル設定を保存", variant="primary")

            # --- Anthropic設定エリア ---
            with gr.Group(visible=(current_provider == "anthropic")) as anthropic_settings_group:
                gr.Markdown("#### 🎭 Anthropic (Claude) 設定")
                anthropic_api_key_input = gr.Textbox(
                    label="Anthropic API Key",
                    type="password",
                    placeholder="sk-ant-...",
                    value=config_manager.ANTHROPIC_API_KEY
                )
                anthropic_model_dropdown = gr.Dropdown(
                    choices=["claude-3-7-sonnet-20250219", "claude-3-5-sonnet-20241022", "claude-3-5-haiku-20241022", "claude-3-opus-20240229"],
                    value=config_manager.CONFIG_GLOBAL.get("anthropic_default_model", "claude-3-7-sonnet-20250219"),
                    label="デフォルトモデル",
                    interactive=True,
                    allow_custom_value=True
                )
                fetch_anthropic_models_button = gr.Button("📥 最新モデルを取得", variant="secondary", size="sm")
                save_anthropic_config_button = gr.Button("Anthropic設定を保存", variant="primary")

            # --- Claude サブスクリプション設定エリア ---
            with gr.Group(visible=False) as claude_subscription_settings_group:
                gr.Markdown("#### Claude サブスクリプション (Pro/Max) 設定")
                gr.Markdown(
                    "`claude setup-token` で生成した OAuth token を貼り付けます。空欄の場合は、このPCの Claude Code ログイン情報を使用します。"
                )
                claude_subscription_oauth_token_input = gr.Textbox(
                    label="Claude Code OAuth Token",
                    type="password",
                    placeholder="sk-ant-oat01-...",
                    value=config_manager.CONFIG_GLOBAL.get("claude_subscription_oauth_token", ""),
                    interactive=True
                )
                claude_subscription_model_dropdown = gr.Dropdown(
                    choices=["sonnet", "opus", "claude-sonnet-4-6", "claude-opus-4-6"],
                    value=config_manager.CONFIG_GLOBAL.get("claude_subscription_default_model", "sonnet"),
                    label="デフォルトモデル",
                    interactive=True,
                    allow_custom_value=True
                )
                with gr.Row():
                    fetch_claude_subscription_models_button = gr.Button("📥 モデルリスト取得", variant="secondary", size="sm")
                    save_claude_subscription_config_button = gr.Button("Claudeサブスク設定を保存", variant="primary")
                    test_claude_subscription_button = gr.Button("接続テスト", variant="secondary")
                claude_subscription_status = gr.Markdown("Claudeサブスクリプション: 未テスト")

            # --- ローカル (GGUF) 設定エリア ---
            with gr.Group(visible=(current_provider == "local")) as common_local_settings_group:
                gr.Markdown("#### 💻 ローカル (GGUF直接ロード) 設定")
                gr.Markdown(
                    "llama.cpp を使用して、PC上のGGUFファイルを直接読み込みます。\n"
                    "※ この機能を使用するには、適切な共有ライブラリがセットアップされている必要があります。"
                 )
                common_local_model_path_input = gr.Textbox(
                    label="GGUFモデルファイルのパス",
                    placeholder="例: models/Llama-3-8B-Instruct-Q4_K_M.gguf",
                    value=config_manager.LOCAL_MODEL_PATH
                )
                common_local_n_ctx_input = gr.Number(
                    label="コンテキスト長 (n_ctx)",
                    value=config_manager.CONFIG_GLOBAL.get("local_n_ctx", 4096),
                    precision=0
                )
                save_common_local_config_button = gr.Button("ローカル設定を保存", variant="primary")

            from response_reasoning_ui import build_response_reasoning_panel
            global_reasoning_panel = build_response_reasoning_panel()

        with gr.Accordion("🔧 内部処理モデル設定", open=False):
            gr.Markdown("<small>💾 変更後、ブロック末尾の「設定を保存」を押してください。</small>")
            gr.Markdown(
                "要約・RAGクエリ生成・エンベディングなど、バックグラウンド処理に使用するモデルを設定します。\n"
                "各タスクごとにプロバイダとモデルを自由に組み合わせできます。"
            )

            _internal_settings = config_manager.get_internal_model_settings()
            print(f"--- [DEBUG] UI構築時の内部モデル設定: {_internal_settings.get('summarization_provider_cat')} ---")
            _openai_profiles = [s.get("name", "") for s in config_manager.CONFIG_GLOBAL.get("openai_provider_settings", [])]
            _cat_choices = [
                ("Google (Gemini)", "google"),
                ("OpenAI (公式)", "openai_official"),
                ("OpenAI互換", "openai"),
                ("Anthropic (Claude)", "anthropic"),
                ("ローカル (GGUF直接ロード)", "local")
            ]

            # --- 処理モデル（軽量タスク用） ---
            gr.Markdown("### 🚀 処理モデル（軽量タスク）")
            gr.Markdown("RAGクエリ生成、Intent分類、グループ会話の司会などに使用します。", elem_classes=["info-text"])


            with gr.Row():
                internal_processing_category = gr.Dropdown(
                    choices=_cat_choices,
                    value=_internal_settings.get("processing_provider_cat", "google"),
                    label="プロバイダ種別",
                    allow_custom_value=True,
                    scale=1,
                    interactive=True
                )
                internal_processing_profile = gr.Dropdown(
                    choices=_openai_profiles,
                    value=_internal_settings.get("processing_openai_profile", _openai_profiles[0] if _openai_profiles else ""),
                    label="OpenAIプロファイル",
                    scale=1,
                    visible=(_internal_settings.get("processing_provider_cat") in ["openai", "openai_official"]),
                    allow_custom_value=True,
                    interactive=True
                )
                with gr.Column(scale=2):
                    with gr.Row():
                        internal_processing_model = gr.Dropdown(
                            choices=_get_internal_initial_choices(
                                _internal_settings.get("processing_provider_cat", "google"),
                                _internal_settings.get("processing_openai_profile", _openai_profiles[0] if _openai_profiles else "")
                            ),
                            value=_internal_settings.get("processing_model", constants.INTERNAL_PROCESSING_MODEL),
                            label="モデル",
                            scale=8,
                            allow_custom_value=True,
                            interactive=True
                        )
                        fetch_processing_models_btn = gr.Button("🔄", scale=1, min_width=40)

            # --- 要約モデル（文章生成用） ---
            gr.Markdown("### 📝 要約モデル（文章生成）")
            gr.Markdown("日次/週次要約、コアメモリ圧縮、ペルソナデータ圧縮などに使用します。", elem_classes=["info-text"])
            with gr.Row():
                internal_summarization_category = gr.Dropdown(
                    choices=_cat_choices,
                    value=_internal_settings.get("summarization_provider_cat", "google"),
                    label="プロバイダ種別",
                    allow_custom_value=True,
                    scale=1,
                    interactive=True
                )
                internal_summarization_profile = gr.Dropdown(
                    choices=_openai_profiles,
                    value=_internal_settings.get("summarization_openai_profile", _openai_profiles[0] if _openai_profiles else ""),
                    label="OpenAIプロファイル",
                    scale=1,
                    visible=(_internal_settings.get("summarization_provider_cat") in ["openai", "openai_official"]),
                    allow_custom_value=True,
                    interactive=True
                )
                with gr.Column(scale=2):
                    with gr.Row():
                        internal_summarization_model = gr.Dropdown(
                            choices=_get_internal_initial_choices(
                                _internal_settings.get("summarization_provider_cat", "google"),
                                _internal_settings.get("summarization_openai_profile", _openai_profiles[0] if _openai_profiles else "")
                            ),
                            value=_internal_settings.get("summarization_model", constants.SUMMARIZATION_MODEL),
                            label="モデル",
                            scale=8,
                            allow_custom_value=True,
                            interactive=True
                         )
                        fetch_summarization_models_btn = gr.Button("🔄", scale=1, min_width=40)

            # --- 思考ログ翻訳モデル ---
            gr.Markdown("### 🌐 思考ログ翻訳モデル")
            gr.Markdown("思考ログ（THOUGHT）を日本語に翻訳する処理のみに使用します。", elem_classes=["info-text"])
            with gr.Row():
                internal_translation_category = gr.Dropdown(
                    choices=_cat_choices,
                    value=_internal_settings.get("translation_provider_cat", "google"),
                    label="プロバイダ種別",
                    allow_custom_value=True,
                    scale=1,
                    interactive=True
                )
                internal_translation_profile = gr.Dropdown(
                    choices=_openai_profiles,
                    value=_internal_settings.get("translation_openai_profile", _openai_profiles[0] if _openai_profiles else ""),
                    label="OpenAIプロファイル",
                    scale=1,
                    visible=(_internal_settings.get("translation_provider_cat") in ["openai", "openai_official"]),
                    allow_custom_value=True,
                    interactive=True
                )
                with gr.Column(scale=2):
                    with gr.Row():
                        internal_translation_model = gr.Dropdown(
                            choices=_get_internal_initial_choices(
                                _internal_settings.get("translation_provider_cat", "google"),
                                _internal_settings.get("translation_openai_profile", _openai_profiles[0] if _openai_profiles else "")
                            ),
                            value=_internal_settings.get("translation_model", constants.INTERNAL_PROCESSING_MODEL),
                            label="モデル",
                            scale=8,
                            allow_custom_value=True,
                            interactive=True
                        )
                        fetch_translation_models_btn = gr.Button("🔄", scale=1, min_width=40)

            # --- エンベディング（ベクトル化） ---
            gr.Markdown("### 🧠 エンベディング（ベクトル化）")
            gr.Markdown("会話ログや知識ベースを、AIが検索しやすい「ベクトルデータ」に変換します。", elem_classes=["info-text"])
            with gr.Row():
                internal_embedding_provider = gr.Dropdown(
                    choices=[
                        ("Google (Generative AI API)", "google"),
                        ("OpenAI (Embedding API)", "openai"),
                        ("ローカル (PCリソース / Hugging Face)", "local")
                    ],
                    value=_internal_settings.get("embedding_provider", "local"),
                    label="プロバイダ",
                    allow_custom_value=True,
                    scale=1,
                    interactive=True
                )
                internal_embedding_model = gr.Dropdown(
                    choices=[
                        ("multilingual-e5-large (推奨)", "intfloat/multilingual-e5-large"),
                        ("multilingual-e5-base", "intfloat/multilingual-e5-base"),
                        ("multilingual-e5-small", "intfloat/multilingual-e5-small"),
                        ("text-embedding-3-small (OpenAI)", "text-embedding-3-small"),
                        ("text-embedding-3-large (OpenAI)", "text-embedding-3-large"),
                        ("gemini-embedding-2 (最新・推奨 / Google)", "gemini-embedding-2"),
                        ("gemini-embedding-001 (旧推奨・8月廃止予定 / Google)", "gemini-embedding-001")
                    ],
                    value=_internal_settings.get("embedding_model", "intfloat/multilingual-e5-large"),
                    label="モデル",
                    scale=2,
                    allow_custom_value=True,
                    interactive=True
                )

            # --- フォールバック設定 ---
            gr.Markdown("---")
            internal_fallback_checkbox = gr.Checkbox(
                label="フォールバック有効（プロバイダ障害時にGoogleへ自動切替）",
                value=_internal_settings.get("fallback_enabled", True),
                info="プライマリプロバイダでエラーが発生した場合、Google (Gemini) にフォールバック",
                interactive=True
            )

            with gr.Row():
                reset_internal_model_button = gr.Button("デフォルトに戻す", variant="secondary", size="sm")
                save_internal_model_button = gr.Button("設定を保存", variant="primary", size="sm")

            internal_model_status = gr.Markdown("", visible=False)

        with gr.Accordion("🎨 画像生成設定", open=False):
            gr.Markdown("<small>💾 プロバイダ選択は自動保存されます。モデル・APIキー等は「画像生成設定を保存」を押してください。</small>")
            # Configから現在の設定を読み込む
            current_img_provider = config_manager.CONFIG_GLOBAL.get("image_generation_provider", "gemini")
            current_img_model = config_manager.CONFIG_GLOBAL.get("image_generation_model", "gemini-2.5-flash-image")
            available_gemini_models = config_manager.CONFIG_GLOBAL.get("available_image_models", {}).get("gemini", ["gemini-2.5-flash-image", "gemini-3-pro-image-preview"])
            available_openai_models = config_manager.CONFIG_GLOBAL.get("available_image_models", {}).get("openai", ["gpt-image-1", "dall-e-3"])
            openai_settings = config_manager.CONFIG_GLOBAL.get("image_generation_openai_settings", {})

            image_gen_provider_radio = gr.Radio(
                choices=[
                    ("Gemini", "gemini"),
                    ("OpenAI互換", "openai"),
                    ("Pollinations.ai (無料)", "pollinations"),
                    ("Hugging Face", "huggingface"),
                    ("無効", "disabled")
                ],
                value=current_img_provider,
                label="画像生成プロバイダ",
                interactive=True,
                info="「無効」にすると、AIのプロンプトからも画像生成に関する項目が削除されます。"
            )

            # [v1.0] 画像生成用APIキー選択（プロバイダ直下に配置し、カラム外で制御）
            image_gen_api_key_dropdown = gr.Dropdown(
                choices=[("現在の選択キーを使用", "")] + config_manager.get_api_key_choices_for_ui(),
                value=config_manager.CONFIG_GLOBAL.get("image_generation_api_key_name", ""),
                label="画像生成に使用するAPIキー",
                interactive=True,
                allow_custom_value=True,
                visible=(current_img_provider == "gemini"),
                elem_id="image_gen_api_key_selector_v2",
                info="画像生成には有料プランのAPIキーが必要です。未指定の場合は現在の選択キーを使用します。"
            )

            # Geminiモデル選択
            with gr.Column(visible=(current_img_provider == "gemini")) as gemini_model_section:
                gemini_image_model_dropdown = gr.Dropdown(
                    choices=available_gemini_models,
                    value=current_img_model if current_img_model in available_gemini_models else available_gemini_models[0],
                    label="Gemini画像生成モデル",
                    interactive=True, allow_custom_value=True)

            # OpenAI互換設定
            with gr.Column(visible=(current_img_provider == "openai")) as openai_image_section:
                # 既存のOpenAI互換プロファイルから選択
                openai_provider_names = config_manager.get_image_openai_profile_names()
                openai_image_profile_dropdown = gr.Dropdown(
                    choices=openai_provider_names,
                    value=openai_settings.get("profile_name") if openai_settings.get("profile_name") in openai_provider_names else (openai_provider_names[0] if openai_provider_names else None),
                    label="使用するプロファイル（APIキー/Webhook管理で設定）",
                    interactive=True,
                    info="プロファイルのAPIキーとBase URLを使用します", allow_custom_value=True)
                openai_image_model_dropdown = gr.Dropdown(
                    choices=available_openai_models,
                    value=openai_settings.get("model", "gpt-image-1"),
                    label="OpenAI画像生成モデル",
                    interactive=True,
                    allow_custom_value=True,
                    info="カスタムモデル名も入力可能（ComfyUI等）"
                )

            # Pollinations.ai 設定
            available_pollinations_models = config_manager.CONFIG_GLOBAL.get("available_image_models", {}).get("pollinations", ["flux", "zimage", "klein"])
            with gr.Column(visible=(current_img_provider == "pollinations")) as pollinations_image_section:
                gr.Markdown("💡 APIキーは [enter.pollinations.ai](https://enter.pollinations.ai) で無料取得できます。")
                pollinations_api_key_input = gr.Textbox(
                    value=config_manager.CONFIG_GLOBAL.get("pollinations_api_key", ""),
                    label="Pollinations APIキー (sk_...)",
                    type="password",
                    interactive=True,
                    info="シークレットキー (sk_) を入力してください"
                )
                pollinations_image_model_dropdown = gr.Dropdown(
                    choices=available_pollinations_models,
                    value=config_manager.CONFIG_GLOBAL.get("image_generation_pollinations_model", "flux"),
                    label="Pollinationsモデル",
                    interactive=True,
                    allow_custom_value=True,
                    info="flux (高品質), zimage (高速), klein (FLUX.2 4B) 等"
                )

            # Hugging Face 設定
            available_hf_models = config_manager.CONFIG_GLOBAL.get("available_image_models", {}).get("huggingface", ["black-forest-labs/FLUX.1-schnell"])
            with gr.Column(visible=(current_img_provider == "huggingface")) as huggingface_image_section:
                gr.Markdown("💡 トークンは [Hugging Face Settings](https://huggingface.co/settings/tokens) で取得できます（Read権限）。")
                huggingface_api_token_input = gr.Textbox(
                    value=config_manager.CONFIG_GLOBAL.get("huggingface_api_token", ""),
                    label="Hugging Face APIトークン (hf_...)",
                    type="password",
                    interactive=True,
                    info="Read権限のアクセストークンを入力してください"
                )
                huggingface_image_model_dropdown = gr.Dropdown(
                    choices=available_hf_models,
                    value=config_manager.CONFIG_GLOBAL.get("image_generation_huggingface_model", "black-forest-labs/FLUX.1-schnell"),
                    label="Hugging Faceモデル",
                    interactive=True,
                    allow_custom_value=True,
                    info="Hub上のtext-to-imageモデルIDを直接入力可能"
                )

            # 一括取得ボタン
            with gr.Row():
                fetch_image_models_button = gr.Button("📥 最新のモデルリストを取得", variant="secondary", size="sm")
                save_image_gen_button = gr.Button("画像生成設定を保存", variant="primary", size="sm")

        with gr.Accordion("🔍 検索プロバイダ設定", open=False):
            gr.Markdown("<small>✓ 変更は自動保存されます。</small>")
            current_search_provider = config_manager.CONFIG_GLOBAL.get("search_provider", constants.DEFAULT_SEARCH_PROVIDER)
            # constants.pyの定数からUI用の選択肢を生成
            search_provider_choices = [(label, key) for key, label in constants.SEARCH_PROVIDER_OPTIONS.items()]
            search_provider_radio = gr.Radio(
                choices=search_provider_choices,
                value=current_search_provider,
                label="Web検索プロバイダ (web_search_tool)",
                interactive=True,
                info="AIがWeb検索を行う際に使用するサービスを選択します。"
            )

            current_search_model = config_manager.CONFIG_GLOBAL.get("search_model", constants.SEARCH_MODEL)
            # 起動時の候補は固定リストと現在値の和集合（取得ボタンで最新化できる）
            _search_model_choices = list(dict.fromkeys(list(constants.SEARCH_MODEL_OPTIONS) + [current_search_model]))
            search_model_dropdown = gr.Dropdown(
                choices=_search_model_choices,
                value=current_search_model,
                label="検索モデル（Google〔Gemini Native〕利用時）",
                interactive=True,
                allow_custom_value=True,
                info=(
                    "プロバイダが Google のときに検索（グラウンディング）へ使うGeminiモデルです。"
                    "「📥 モデルリスト取得」で最新候補を取得できます（Geminiの基本設定で選んだAPIキーを使用）。"
                    "プラン・キー・モデルの組み合わせによっては検索に使えない場合があります（無料キーのPro系など）。"
                    "「🔎 検索テスト」で実際に使えるかを確認してください。廃止・移行時は新しいモデル名を直接入力もできます。"
                ),
            )
            with gr.Row():
                fetch_search_models_button = gr.Button("📥 モデルリスト取得", variant="secondary", size="sm")
                test_search_model_button = gr.Button("🔎 検索テスト", variant="secondary", size="sm")

            # キー入力欄は「APIキー / Webhook管理」に移動しました
            pass


        with gr.Accordion("📢 通知サービス設定", open=False):
            gr.Markdown("<small>✓ 変更は自動保存されます。</small>")
            legacy_notification_service = config_manager.CONFIG_GLOBAL.get("notification_service", "discord")
            alarm_notification_service_radio = gr.Radio(
                choices=["Discord", "Pushover"],
                label="アラームに使用するサービス",
                value=config_manager.CONFIG_GLOBAL.get("alarm_notification_service", legacy_notification_service).capitalize(),
                interactive=True
            )
            user_notification_service_radio = gr.Radio(
                choices=["Discord", "Pushover"],
                label="通知に使用するサービス",
                value=config_manager.CONFIG_GLOBAL.get("user_notification_service", legacy_notification_service).capitalize(),
                interactive=True
            )
            gr.Markdown("---")

        with gr.Accordion("💾 バックアップ設定", open=False):
            gr.Markdown("<small>✓ 変更は自動保存されます。</small>")
            backup_rotation_count_number = gr.Number(
                label="バックアップの最大保存件数（世代数）",
                value=config_manager.CONFIG_GLOBAL.get("backup_rotation_count", 10),
                step=1,
                minimum=1,
                interactive=True,
                info="ファイル（記憶、ノートなど）ごとに、ここで指定した数だけ最新のバックアップが保持されます。"
            )
            log_backup_rotation_count_number = gr.Number(
                label="会話ログのバックアップ最大保存件数",
                value=config_manager.CONFIG_GLOBAL.get("log_backup_rotation_count", 10),
                step=1, minimum=1,
                interactive=True,
                info="会話ログは重要度が高いため、他のファイルとは別に世代数を設定できます。"
            )
            periodic_backup_interval_dropdown = gr.Dropdown(
                choices=[
                    ("無効", "0"),
                    ("1時間ごと", "3600"),
                    ("3時間ごと（推奨）", "10800"),
                    ("6時間ごと", "21600"),
                ],
                label="定期バックアップ間隔（会話ログ）",
                value=str(config_manager.CONFIG_GLOBAL.get("periodic_backup_interval", 0)),
                info="開いているルームの会話ログを指定間隔で自動バックアップします。",
                interactive=True
            )
            gr.Markdown("💡 **会話ログの手動バックアップ・復元**は、チャットタブの「📝 ログ管理」から行えます。")
            open_backup_folder_button = gr.Button("現在のルームのバックアップフォルダを開く", variant="secondary")

        # --- ネットワーク設定 ---
        with gr.Accordion("🌐 ネットワーク設定", open=False):
            gr.Markdown("<small>✓ 変更は自動保存され、アプリ再起動後に反映されます。</small>")
            gr.Markdown("⚠️ **設定変更後はアプリの再起動が必要です。**")
            allow_external_connection_checkbox = gr.Checkbox(
                label="外部接続を許可（同じネットワーク内の他デバイスからアクセス可能）",
                value=config_manager.CONFIG_GLOBAL.get("allow_external_connection", False),
                interactive=True,
                info="有効にすると、スマホなど他のデバイスからアクセスできます。"
            )

        # --- メンテナンス設定 ---
        with gr.Accordion("🔧 システム最適化・データ修復", open=False):
            gr.Markdown("過去のバージョンの不具合で肥大化したログ重複の自動修復や、不要なバックアップファイルを一掃しストレージを解放します。")
            run_system_optimization_button = gr.Button("過去ログの重複修復・ストレージ最適化を実行", variant="primary")
            system_optimization_result = gr.Markdown("実行結果がここに表示されます。")

            wire_system_optimization(run_system_optimization_button, system_optimization_result)

        # --- 天気・環境連携設定 ---
        with gr.Accordion("🌤️ 天気・環境連携設定", open=False):
            gr.Markdown("<small>💾 変更後、ブロック末尾の「天気・環境設定を保存」を押してください。</small>")
            gr.Markdown("居住地の天気をOpen-Meteoから自動取得し、AIペルソナの会話コンテキストや空間描写に反映させます。")
            weather_config = config_manager.CONFIG_GLOBAL.get("weather_settings", {})

            with gr.Row():
                weather_city_input = gr.Textbox(
                    label="都市名 (日本語・英語どちらでも可)",
                    placeholder="例: 東京, Tokyo, Osaka",
                    value=weather_config.get("city_name", ""),
                    scale=3
                )
                weather_search_btn = gr.Button("🔍 都市を検索", variant="secondary", scale=1)

            # 検索結果から緯度経度を選択するドロップダウン
            initial_choice = []
            current_lat = weather_config.get("latitude")
            current_lon = weather_config.get("longitude")
            if current_lat is not None and current_lon is not None:
                current_display = f"{weather_config.get('city_name', '現在の設定場所')} (緯度: {current_lat:.2f}, 経度: {current_lon:.2f})"
                initial_choice = [(current_display, f"{current_lat},{current_lon}|{weather_config.get('city_name')}")]

            weather_candidate_dropdown = gr.Dropdown(
                label="検索結果（正しい場所を選んでください）",
                choices=initial_choice,
                value=initial_choice[0][1] if initial_choice else None,
                interactive=True,
                info="都市名を入力して検索ボタンを押し、リストから場所を選んでください。"
            )

            with gr.Row():
                weather_lat_display = gr.Number(label="緯度 (Latitude)", value=current_lat, interactive=False)
                weather_lon_display = gr.Number(label="経度 (Longitude)", value=current_lon, interactive=False)

            with gr.Row():
                enable_weather_context_cb = gr.Checkbox(
                    label="ペルソナの会話へ反映",
                    value=weather_config.get("enable_persona_context", False),
                    interactive=True
                )
                enable_weather_scenery_cb = gr.Checkbox(
                    label="情景描写にリアル天気を反映",
                    value=weather_config.get("enable_scenery_reflection", False),
                    interactive=True
                )

            # 初期状態のプレビューを取得
            initial_preview_md = ui_handlers.get_weather_status_preview_html()
            weather_status_preview = gr.Markdown(
                value=initial_preview_md,
                elem_id="weather-status-preview"
            )
            with gr.Row():
                weather_refresh_btn = gr.Button("🔄 最新の天気に更新", variant="secondary")
                weather_save_btn = gr.Button("天気・環境設定を保存", variant="primary")

        # --- Googleカレンダー連携設定 ---
        with gr.Accordion("🗓️ Googleカレンダー連携設定", open=False):
            gr.Markdown("<small>💾 有効化は自動保存されます。認証情報・同期対象・同期間隔等は「Googleカレンダー設定を保存」を押してください。</small>")
            gcal_config = config_manager.CONFIG_GLOBAL.get("google_calendar_settings", {})
            gr.Markdown(
                "ご自身のGoogleカレンダーをペルソナが参照できるようにします。"
                "予定はバックグラウンドで同期され、ローカルキャッシュから高速に読み取られます。"
            )
            open_gcal_guide_btn = gr.Button("📖 設定ガイドを表示", variant="secondary", size="sm")
            gcal_enabled_cb = gr.Checkbox(
                label="Googleカレンダー連携を有効にする",
                value=gcal_config.get("enabled", False),
                interactive=True
            )
            gcal_status_md = gr.Markdown(ui_handlers.get_gcal_status_md())

            with gr.Accordion("🔑 OAuth認証", open=False):
                gr.Markdown(
                    "ご自身のGCPプロジェクトで発行した認証情報を使用します（Nexus Ark共通のものは埋め込みません）。\n"
                    "⚠️ OAuth同意画面が『テスト』のままだと、Google仕様でリフレッシュトークンが約7日で失効します。"
                    "継続利用するには同意画面を『本番』に公開してください。"
                )
                gcal_client_id = gr.Textbox(
                    label="Client ID", type="password",
                    value=gcal_config.get("client_id", ""), interactive=True
                )
                gcal_client_secret = gr.Textbox(
                    label="Client Secret", type="password",
                    value=gcal_config.get("client_secret", ""), interactive=True
                )
                gcal_generate_url_btn = gr.Button("① 認証URLを生成", variant="secondary")
                gcal_auth_url_box = gr.Textbox(
                    label="認証URL",
                    interactive=False,
                    placeholder="「① 認証URLを生成」を押すと、ここにURLが表示されます",
                    info="このURLをブラウザで開き、Googleアカウントで承認してください。"
                )
                gr.Markdown(
                    "承認すると、ブラウザは `http://localhost/?code=…` へ移動し「このサイトにアクセスできません」と表示されます（正常です）。"
                    "アドレスバーの **`code=` の後ろの値**（`&scope` の手前まで）をコピーして、下の欄に貼り付けてください。"
                )
                gcal_code_input = gr.Textbox(label="② 認証コード（code= の値）", interactive=True)
                with gr.Row():
                    gcal_auth_btn = gr.Button("③ 認証する", variant="primary")
                    gcal_revoke_btn = gr.Button("認証を解除", variant="stop")

            with gr.Row():
                gcal_calendar_select = gr.CheckboxGroup(
                    label="同期対象カレンダー（読み取り）",
                    choices=[(c, c) for c in (gcal_config.get("selected_calendars") or [])],
                    value=list(gcal_config.get("selected_calendars") or []),
                    interactive=True
                )
                gcal_refresh_calendars_btn = gr.Button("🔄 カレンダー一覧を取得", variant="secondary", scale=0)

            gcal_sync_interval = gr.Number(
                label="同期間隔（分）", value=gcal_config.get("sync_interval_minutes", 30),
                minimum=5, step=5, interactive=True
            )
            _gcal_pf = gcal_config.get("privacy_filter_default", {})
            gcal_exclude_keywords = gr.Textbox(
                label="除外キーワード（カンマ区切り）",
                value=", ".join(_gcal_pf.get("exclude_keywords", [])),
                info="タイトル・説明・場所にこれらを含む予定はペルソナから隠されます（時間は埋まっている扱い）。",
                interactive=True
            )
            with gr.Row():
                gcal_mask_private_cb = gr.Checkbox(
                    label="Googleで非公開設定の予定を隠す",
                    value=_gcal_pf.get("mask_private_events", True), interactive=True
                )
                gcal_reminder_sync_cb = gr.Checkbox(
                    label="通知設定のある予定をリマインドさせる",
                    value=gcal_config.get("reminder_sync_enabled", True), interactive=True
                )
            gcal_save_btn = gr.Button("Googleカレンダー設定を保存", variant="primary")
            gr.Markdown(
                "---\n"
                "💡 **ペルソナごとの設定は「個別」タブから**\n"
                "- 予定サマリーをそのペルソナに見せるか、リマインダーを受け取るか\n"
                "- ペルソナが自由に書き込める**専用カレンダー**の指定\n\n"
                "上部の **「個別」タブ →「🗓️ カレンダー連携（このルーム）」** で、"
                "現在選択中のルームごとに設定できます。"
            )

        # --- デバッグ設定 ---
        debug_mode_checkbox = gr.Checkbox(label="デバッグモードを有効化 (デバッグコンソールにシステムプロンプトを出力)", value=config_manager.CONFIG_GLOBAL.get("debug_mode", False), interactive=True)

    return {
        "common_settings_tab": common_settings_tab,
        "common_settings_status": common_settings_status,
        "refresh_common_settings_button": refresh_common_settings_button,
        "gemini_key_name_input": gemini_key_name_input,
        "gemini_key_value_input": gemini_key_value_input,
        "save_gemini_key_button": save_gemini_key_button,
        "gemini_delete_key_dropdown": gemini_delete_key_dropdown,
        "delete_gemini_key_button": delete_gemini_key_button,
        "paid_keys_checkbox_group": paid_keys_checkbox_group,
        "vertex_key_management_panel": vertex_key_management_panel,
        "openai_official_api_key_input": openai_official_api_key_input,
        "save_openai_official_key_button": save_openai_official_key_button,
        "anthropic_api_key_input_simple": anthropic_api_key_input_simple,
        "save_anthropic_key_button": save_anthropic_key_button,
        "zhipu_api_key_input": zhipu_api_key_input,
        "save_zhipu_key_button": save_zhipu_key_button,
        "groq_api_key_input": groq_api_key_input,
        "save_groq_key_button": save_groq_key_button,
        "moonshot_api_key_input": moonshot_api_key_input,
        "save_moonshot_key_button": save_moonshot_key_button,
        "nim_api_key_input": nim_api_key_input,
        "save_nim_key_button": save_nim_key_button,
        "xai_api_key_input": xai_api_key_input,
        "save_xai_key_button": save_xai_key_button,
        "elevenlabs_api_key_input": elevenlabs_api_key_input,
        "save_elevenlabs_key_button": save_elevenlabs_key_button,
        "huggingface_api_token_input_main": huggingface_api_token_input_main,
        "save_huggingface_key_button_main": save_huggingface_key_button_main,
        "add_hf_preset_button": add_hf_preset_button,
        "pollinations_api_key_input_main": pollinations_api_key_input_main,
        "save_pollinations_key_button_main": save_pollinations_key_button_main,
        "add_pollinations_preset_button": add_pollinations_preset_button,
        "custom_openai_name_input": custom_openai_name_input,
        "custom_openai_url_input": custom_openai_url_input,
        "custom_openai_key_input": custom_openai_key_input,
        "add_custom_openai_button": add_custom_openai_button,
        "pushover_user_key_input": pushover_user_key_input,
        "pushover_app_token_input": pushover_app_token_input,
        "save_pushover_config_button": save_pushover_config_button,
        "discord_webhook_input": discord_webhook_input,
        "save_discord_webhook_button": save_discord_webhook_button,
        "open_local_llm_guide_btn": open_local_llm_guide_btn,
        "add_ollama_profile_button": add_ollama_profile_button,
        "local_model_path_input": local_model_path_input,
        "save_local_model_path_button": save_local_model_path_button,
        "tavily_api_key_input": tavily_api_key_input,
        "save_tavily_key_button": save_tavily_key_button,
        "usage_summary_markdown": usage_summary_markdown,
        "open_usage_detail_button": open_usage_detail_button,
        "refresh_usage_summary_button": refresh_usage_summary_button,
        "common_provider_accordion": common_provider_accordion,
        "provider_radio": provider_radio,
        "google_settings_group": google_settings_group,
        "model_dropdown": model_dropdown,
        "thinking_level_dropdown": thinking_level_dropdown,
        "fetch_gemini_models_button": fetch_gemini_models_button,
        "global_ai_studio_settings": global_ai_studio_settings,
        "api_key_dropdown": api_key_dropdown,
        "api_test_button": api_test_button,
        "settings_rotation_checkbox": settings_rotation_checkbox,
        "global_gemini_connection_panel": global_gemini_connection_panel,
        "openai_settings_group": openai_settings_group,
        "openai_profile_dropdown": openai_profile_dropdown,
        "openai_temperature_slider": openai_temperature_slider,
        "openai_top_p_slider": openai_top_p_slider,
        "openai_max_tokens_input": openai_max_tokens_input,
        "openai_base_url_input": openai_base_url_input,
        "openai_api_key_input": openai_api_key_input,
        "openai_model_dropdown": openai_model_dropdown,
        "fetch_models_button": fetch_models_button,
        "openai_free_only_checkbox": openai_free_only_checkbox,
        "toggle_favorite_button": toggle_favorite_button,
        "openai_tool_use_checkbox": openai_tool_use_checkbox,
        "save_openai_config_button": save_openai_config_button,
        "anthropic_settings_group": anthropic_settings_group,
        "anthropic_api_key_input": anthropic_api_key_input,
        "anthropic_model_dropdown": anthropic_model_dropdown,
        "fetch_anthropic_models_button": fetch_anthropic_models_button,
        "save_anthropic_config_button": save_anthropic_config_button,
        "claude_subscription_settings_group": claude_subscription_settings_group,
        "claude_subscription_oauth_token_input": claude_subscription_oauth_token_input,
        "claude_subscription_model_dropdown": claude_subscription_model_dropdown,
        "fetch_claude_subscription_models_button": fetch_claude_subscription_models_button,
        "save_claude_subscription_config_button": save_claude_subscription_config_button,
        "test_claude_subscription_button": test_claude_subscription_button,
        "claude_subscription_status": claude_subscription_status,
        "common_local_settings_group": common_local_settings_group,
        "common_local_model_path_input": common_local_model_path_input,
        "common_local_n_ctx_input": common_local_n_ctx_input,
        "save_common_local_config_button": save_common_local_config_button,
        "global_reasoning_panel": global_reasoning_panel,
        "internal_processing_category": internal_processing_category,
        "internal_processing_profile": internal_processing_profile,
        "internal_processing_model": internal_processing_model,
        "fetch_processing_models_btn": fetch_processing_models_btn,
        "internal_summarization_category": internal_summarization_category,
        "internal_summarization_profile": internal_summarization_profile,
        "internal_summarization_model": internal_summarization_model,
        "fetch_summarization_models_btn": fetch_summarization_models_btn,
        "internal_translation_category": internal_translation_category,
        "internal_translation_profile": internal_translation_profile,
        "internal_translation_model": internal_translation_model,
        "fetch_translation_models_btn": fetch_translation_models_btn,
        "internal_embedding_provider": internal_embedding_provider,
        "internal_embedding_model": internal_embedding_model,
        "internal_fallback_checkbox": internal_fallback_checkbox,
        "reset_internal_model_button": reset_internal_model_button,
        "save_internal_model_button": save_internal_model_button,
        "internal_model_status": internal_model_status,
        "image_gen_provider_radio": image_gen_provider_radio,
        "image_gen_api_key_dropdown": image_gen_api_key_dropdown,
        "gemini_model_section": gemini_model_section,
        "gemini_image_model_dropdown": gemini_image_model_dropdown,
        "openai_image_section": openai_image_section,
        "openai_provider_names": openai_provider_names,
        "openai_image_profile_dropdown": openai_image_profile_dropdown,
        "openai_image_model_dropdown": openai_image_model_dropdown,
        "pollinations_image_section": pollinations_image_section,
        "pollinations_api_key_input": pollinations_api_key_input,
        "pollinations_image_model_dropdown": pollinations_image_model_dropdown,
        "huggingface_image_section": huggingface_image_section,
        "huggingface_api_token_input": huggingface_api_token_input,
        "huggingface_image_model_dropdown": huggingface_image_model_dropdown,
        "fetch_image_models_button": fetch_image_models_button,
        "save_image_gen_button": save_image_gen_button,
        "search_provider_radio": search_provider_radio,
        "search_model_dropdown": search_model_dropdown,
        "fetch_search_models_button": fetch_search_models_button,
        "test_search_model_button": test_search_model_button,
        "alarm_notification_service_radio": alarm_notification_service_radio,
        "user_notification_service_radio": user_notification_service_radio,
        "backup_rotation_count_number": backup_rotation_count_number,
        "log_backup_rotation_count_number": log_backup_rotation_count_number,
        "periodic_backup_interval_dropdown": periodic_backup_interval_dropdown,
        "open_backup_folder_button": open_backup_folder_button,
        "allow_external_connection_checkbox": allow_external_connection_checkbox,
        "weather_city_input": weather_city_input,
        "weather_search_btn": weather_search_btn,
        "weather_candidate_dropdown": weather_candidate_dropdown,
        "weather_lat_display": weather_lat_display,
        "weather_lon_display": weather_lon_display,
        "enable_weather_context_cb": enable_weather_context_cb,
        "enable_weather_scenery_cb": enable_weather_scenery_cb,
        "weather_status_preview": weather_status_preview,
        "weather_refresh_btn": weather_refresh_btn,
        "weather_save_btn": weather_save_btn,
        "open_gcal_guide_btn": open_gcal_guide_btn,
        "gcal_enabled_cb": gcal_enabled_cb,
        "gcal_status_md": gcal_status_md,
        "gcal_client_id": gcal_client_id,
        "gcal_client_secret": gcal_client_secret,
        "gcal_generate_url_btn": gcal_generate_url_btn,
        "gcal_auth_url_box": gcal_auth_url_box,
        "gcal_code_input": gcal_code_input,
        "gcal_auth_btn": gcal_auth_btn,
        "gcal_revoke_btn": gcal_revoke_btn,
        "gcal_calendar_select": gcal_calendar_select,
        "gcal_refresh_calendars_btn": gcal_refresh_calendars_btn,
        "gcal_sync_interval": gcal_sync_interval,
        "gcal_exclude_keywords": gcal_exclude_keywords,
        "gcal_mask_private_cb": gcal_mask_private_cb,
        "gcal_reminder_sync_cb": gcal_reminder_sync_cb,
        "gcal_save_btn": gcal_save_btn,
        "debug_mode_checkbox": debug_mode_checkbox,
    }
