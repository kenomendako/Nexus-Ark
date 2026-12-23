"""会話のレイアウト。"""

import gradio as gr

import config_manager
import ui_handlers


def build_chat_conversation_tab(wire_chat_mask, wire_chess) -> dict:
    """会話を構築し、本体の配線で使う部品を返す。"""
    with gr.TabItem("💬 会話") as chat_conversation_tab:
        # --- 中央チャットエリア ---
        with gr.Column(scale=1):
            onboarding_guide = gr.Markdown(
                """
                                ## Nexus Arkへようこそ！
                                **まずはAIと対話するための準備をしましょう。**
                                1.  **Google AI Studio** などで **Gemini APIキー** を取得してください。
                                2.  左カラムの **「⚙️ 設定」** を開きます。
                                3.  **「共通」** タブ内の **「🔑 APIキー / Webhook管理」** を開きます。
                                4.  **「Gemini（AI Studio）」** を開き、キーの名前（管理用の半角英数字）と、取得したAPIキーの値を入力し、**「新しいキーを追加」** ボタンを押してください。

                                設定が完了すると、このメッセージは消え、チャットが利用可能になります。
                                """,
                visible=False, # 初期状態では非表示
                elem_id="onboarding_guide"
            )

            room_transition_status = gr.Markdown(
                "",
                elem_id="room_transition_status",
                visible=False
            )

            # [Gradio 6] Chatbotはmessages形式のみを受けるため、履歴変換はui_handlers側へ集約する。
            chatbot_display = gr.Chatbot(
                height=580,
                elem_id="chat_output_area",
                show_label=False,
                render_markdown=True,
                group_consecutive_messages=False,
                editable="all",
                preserved_by_key=[]
            )

            with gr.Row():
                audio_player = gr.Audio(label="音声プレーヤー", visible=False, autoplay=True, interactive=True, elem_id="main_audio_player")
            with gr.Column(visible=False) as action_button_group:
                with gr.Row():
                    rerun_button = gr.Button("🔄 再生成")
                    play_audio_button = gr.Button("🔊 選択した発言を再生")
                    tts_playback_mode_dropdown = gr.Dropdown(
                        choices=[
                            ("先頭再生", "trim"),
                            ("分割生成", "split"),
                        ],
                        value="trim",
                        label="音声",
                        interactive=True,
                        scale=1,
                    )
                with gr.Row():
                    tts_segment_dropdown = gr.Dropdown(
                        choices=[],
                        value=None,
                        label="分割音声",
                        interactive=False,
                        scale=3,
                    )
                    play_tts_segment_button = gr.Button("▶️ 分割再生", interactive=False, scale=1)
                tts_playlist_state = gr.State(value=[])
                tts_playlist_index_state = gr.State(value=0)
                auto_play_next_trigger_btn = gr.Button(visible=False, elem_id="auto_play_next_trigger_btn")
                with gr.Row():
                    translate_thought_button = gr.Button("🌐 翻訳", elem_id="translate_thought_button")
                    delete_selection_button = gr.Button("🗑️ 選択した発言を削除", variant="stop")
                    cancel_selection_button = gr.Button("✖️ 選択をキャンセル")

            chat_input_multimodal = gr.MultimodalTextbox(
                file_types=["image", "audio", "video", "text", ".pdf", ".md", ".py", ".json", ".html", ".css", ".js"],
                file_count="multiple",  # 複数ファイルの添付を許可
                max_plain_text_length=100000,
                placeholder="メッセージを入力してください (Shift+Enterで送信)",
                show_label=False,
                lines=3,
                interactive=True
            )

            with gr.Accordion("🎙️ 音声入力（Beta）", open=False):
                gr.Markdown(
                    "録音を停止すると自動で文字起こしします。確認モードでは入力欄へ入れるだけで、自動送信モードでは通常メッセージとして送ります。"
                    "\n\n"
                    "※スマホのブラウザでマイクを使うには、HTTPSなどの安全な接続で開く必要があります。"
                    "マイクが見つからない場合は、Tailscale FunnelやGradioの共有URLなどでHTTPS接続になっているか確認してください。"
                )
                with gr.Accordion("スマホでマイクを使うには", open=False):
                    gr.Markdown(
                        "- 通常のローカルURL（`http://192.168...` など）では、スマホブラウザがマイクを許可しないことがあります。\n"
                        "- Tailscale Funnel、Tailscale ServeのHTTPS、またはGradio共有URLなど、HTTPSのURLでNexus Arkを開いてください。\n"
                        "- 初回利用時は、ブラウザのマイク使用許可で「許可」を選んでください。\n"
                        "- 「マイクが見つかりません」と出る場合は、スマホ側のブラウザ設定でマイク権限を確認してください。\n"
                        "- iPhone/Safariでは、ページの再読み込み、ブラウザ再起動、ホーム画面追加後の開き直しで権限状態が更新されることがあります。"
                    )
                with gr.Row():
                    gradio_voice_audio_input = gr.Audio(
                        label="マイク録音",
                        sources=["microphone", "upload"],
                        type="filepath",
                        format="wav",
                        interactive=True,
                        scale=3,
                    )
                    gradio_voice_action_dropdown = gr.Dropdown(
                        label="動作",
                        choices=[
                            ("確認してから送信", "confirm"),
                            ("自動送信（録音停止後）", "auto"),
                        ],
                        value="confirm",
                        interactive=True,
                        scale=1,
                    )
                    gradio_voice_stt_provider_dropdown = gr.Dropdown(
                        label="STT",
                        choices=[
                            ("Gemini（既定）", "gemini"),
                            ("OpenAI Whisper", "openai_whisper"),
                        ],
                        value="gemini",
                        interactive=True,
                        scale=1,
                    )
                gradio_voice_status = gr.Markdown("")
                gradio_voice_auto_submit_state = gr.State(False)

            token_count_display = gr.Markdown(
                "実入力: - / 実合計: -",
                elem_id="token_count_display",
                visible=True
            )

            with gr.Row():
                stop_button = gr.Button("⏹️ ストップ", variant="stop", visible=False, scale=1)
                chat_reload_button = gr.Button("🔄 履歴を更新", scale=1)
                toggle_chat_mask_button = gr.Button("会話を隠す", scale=1, variant="secondary")


            # --- [Chat Masking States] ---
            chat_mask_state = gr.State(False)
            saved_chat_history_state = gr.State([])

            wire_chat_mask(
                toggle_chat_mask_button,
                chat_mask_state,
                chatbot_display,
                saved_chat_history_state,
            )

            with gr.Row():
                add_log_to_memory_queue_button = gr.Button("現在の対話を記憶に追加", scale=1, visible=False)

            # --- [新規] ユーザー用画像生成機能 ---
            with gr.Accordion("🖼️ 画像生成 (ユーザー用)", open=False):
                with gr.Row():
                    user_gen_image_provider = gr.Dropdown(
                        choices=[("Gemini", "gemini"), ("OpenAI互換", "openai"), ("Pollinations.ai", "pollinations"), ("Hugging Face", "huggingface")],
                        value=config_manager.CONFIG_GLOBAL.get("image_generation_provider", "gemini"),
                        label="プロバイダ", scale=2
                    )
                    # OpenAIプロファイル選択（OpenAI互換選択時のみ表示）
                    _openai_profiles = config_manager.get_image_openai_profile_names()
                    _current_profile = config_manager.CONFIG_GLOBAL.get("image_generation_openai_settings", {}).get("profile_name", "")
                    _initial_user_gen_openai_profile = _current_profile if _current_profile in _openai_profiles else (_openai_profiles[0] if _openai_profiles else None)
                    user_gen_image_openai_profile = gr.Dropdown(
                        choices=_openai_profiles,
                        value=_initial_user_gen_openai_profile,
                        label="プロファイル",
                        visible=(config_manager.CONFIG_GLOBAL.get("image_generation_provider") == "openai"),
                        scale=2
                    )
                    # モデルの初期リストは現在のプロバイダに基づき取得
                    _initial_provider = config_manager.CONFIG_GLOBAL.get("image_generation_provider", "gemini")
                    _initial_models = config_manager.CONFIG_GLOBAL.get("available_image_models", {}).get(_initial_provider, [])

                    # OpenAIプロファイルが選択されている場合はそのリストを優先
                    _initial_is_openrouter = False
                    if _initial_provider == "openai" and _initial_user_gen_openai_profile:
                        _profile_models = config_manager.get_image_models_for_openai_profile(_initial_user_gen_openai_profile)
                        if _profile_models:
                            _initial_models = _profile_models

                        _settings_list = config_manager.CONFIG_GLOBAL.get("openai_provider_settings", [])
                        _target = next((s for s in _settings_list if s["name"] == _initial_user_gen_openai_profile), None)
                        if _target and "openrouter.ai" in _target.get("base_url", "").lower():
                            _initial_is_openrouter = True

                    _current_global_model = config_manager.CONFIG_GLOBAL.get("image_generation_model", "")

                    with gr.Row():
                        user_gen_image_model = gr.Dropdown(
                            choices=_initial_models,
                            value=_current_global_model if _current_global_model in _initial_models else (_initial_models[0] if _initial_models else ""),
                            label="モデル", scale=5, allow_custom_value=True
                        )
                        user_gen_image_refresh_button = gr.Button("🔄", scale=1, variant="secondary", size="sm", elem_id="user_gen_image_refresh_btn")
                        user_gen_free_only_checkbox = gr.Checkbox(label="無料枠のみ", value=False, visible=_initial_is_openrouter, interactive=True)

                # --- [新規] AIプロンプト生成補助 ---
                with gr.Accordion("🪄 AIでプロンプト生成", open=False):
                    gr.Markdown("今のチャットの文脈から、AIが画像用プロンプトを生成します。依頼内容（テンプレート）は複数保存できます。")
                    with gr.Row():
                        _templates = config_manager.CONFIG_GLOBAL.get("user_image_gen_instruction_templates", [])
                        _template_choices = [t["name"] for t in _templates]
                        _selected_idx = config_manager.CONFIG_GLOBAL.get("user_image_gen_selected_template_index", 0)
                        _initial_template_val = _template_choices[_selected_idx] if 0 <= _selected_idx < len(_template_choices) else (_template_choices[0] if _template_choices else None)

                        user_gen_ai_instruction_dropdown = gr.Dropdown(
                            choices=_template_choices,
                            value=_initial_template_val,
                            label="保存済みテンプレートから選択", scale=3
                        )
                        user_gen_ai_instruction_name_textbox = gr.Textbox(
                            label="テンプレート名 (保存用)",
                            value=_initial_template_val or "",
                            scale=2
                        )
                        user_gen_ai_instruction_delete_btn = gr.Button("🗑️ 削除", scale=1, variant="stop", size="sm")

                    user_gen_ai_instruction_editor = gr.Textbox(
                        label="AIへの依頼内容 (プロンプト生成指示)",
                        value=_templates[_selected_idx]["instruction"] if 0 <= _selected_idx < len(_templates) else "",
                        lines=3
                    )

                    with gr.Row():
                        user_gen_ai_instruction_save_btn = gr.Button("💾 テンプレートを保存", variant="secondary")
                        user_gen_ai_prompt_generate_btn = gr.Button("✨ AIでプロンプトを生成", variant="primary")

                user_gen_image_prompt = gr.Textbox(
                    label="プロンプト (英語推奨)",
                    placeholder="例: A beautiful landscape of a futuristic city at sunset, highly detailed, digital art",
                    lines=2
                )
                user_gen_reference_status = gr.Markdown(
                    ui_handlers.user_gen_reference_status_message(
                        _initial_provider,
                        _current_global_model if _current_global_model in _initial_models else (_initial_models[0] if _initial_models else ""),
                        _initial_user_gen_openai_profile if _initial_provider == "openai" else None
                    )
                )
                user_gen_reference_files = gr.File(
                    label="参照画像（最大4枚 / png・jpg・webp）",
                    file_types=["image"],
                    file_count="multiple"
                )
                user_gen_use_scene_reference = gr.Checkbox(
                    label="現在の情景画像を参照に使う",
                    value=False
                )

                user_gen_image_button = gr.Button("🎨 画像を生成", variant="primary")
                user_gen_image_status = gr.Markdown("")

                user_gen_image_display = gr.Image(label="生成結果", interactive=False, visible=False)
                user_gen_image_path_state = gr.State("")
                user_gen_openai_profile_state = gr.State(_initial_user_gen_openai_profile if _initial_provider == "openai" else None)
                user_gen_image_attach_button = gr.Button("📎 チャットに添付", variant="secondary", visible=False)

            # --- 書き置き機能（自律行動時に伝えるメッセージ）---
            with gr.Accordion("📝 書き置き（自律行動時に伝える）", open=False):
                gr.Markdown("次回の自律行動時にAIに渡されます。送信後は自動でクリアされます。")
                user_memo_textbox = gr.Textbox(
                    label="書き置き内容",
                    lines=3,
                    placeholder="例: 今から外出するよ / 今日は仕事でバタバタ",
                    interactive=True
                )
                with gr.Row():
                    save_user_memo_button = gr.Button("💾 保存", size="sm", variant="primary")
                    clear_user_memo_button = gr.Button("🗑️ クリア", size="sm", variant="secondary")

            with gr.Accordion("📮 手紙箱", open=False):
                with gr.Row():
                    letterbox_open_button = gr.Button("📮 手紙箱を開く", variant="primary")
                    letterbox_status = gr.Markdown("📮 未読件数は開いた時に更新されます。")
                letterbox_df = gr.Dataframe(
                    headers=["タイトル", "日時", "状態"],
                    datatype=["str", "str", "str"],
                    interactive=False,
                    wrap=True,
                    row_count=(0, "dynamic"),
                    column_count=(3, "fixed"),
                    label="手紙一覧",
                )
                letterbox_dropdown = gr.Dropdown(
                    label="読む手紙",
                    choices=[],
                    value=None,
                    interactive=True,
                )
                letterbox_meta = gr.Markdown("")
                letterbox_body = gr.Textbox(
                    label="本文",
                    lines=10,
                    interactive=False,
                )
                letterbox_delete_button = gr.Button("🗑️ 選択中の手紙を削除", variant="stop")
                # confirmの結果を受ける通信路（自己リセット式・gradio_notes.md #19）
                letterbox_delete_confirmed_state = gr.Textbox(visible=False, interactive=False)

            # --- [新規] アイテム使用（自律行動・チャット） ---
            with gr.Accordion("🎁 アイテム使用（探索・管理）", open=False):
                with gr.Tabs():
                    with gr.TabItem("🎒 自分の所持品"):
                        gr.Markdown("インベントリのアイテムを消費したり、今の場所に置いたり、ペルソナに贈ることができます。")
                        with gr.Row():
                            food_use_item_dropdown = gr.Dropdown(label="使用するアイテムを選択", choices=["(なし)"], allow_custom_value=True, scale=3)
                            food_use_refresh_button = gr.Button("🔄 更新", size="sm", scale=0, min_width=40)
                            item_operation_amount = gr.Number(label="数量", value=1, minimum=1, precision=0, scale=1)
                            placed_at_furniture = gr.Textbox(label="置く場所の詳細（例: テーブルの上）", placeholder="📍 配置時のみ有効", scale=2)
                            food_use_item_image_preview = gr.Image(label="アイテムプレビュー", interactive=False, visible=False, scale=1)
                        with gr.Row():
                            food_attach_button = gr.Button("🎁 添付（贈る）", variant="primary")
                            food_consume_button = gr.Button("🍴 消費（食べる）", variant="secondary")
                            place_item_button = gr.Button("📍 この場所に置く", variant="secondary")
                        with gr.Row():
                            copy_inventory_item_button = gr.Button("👯 コピー", size="sm")
                            delete_inventory_item_button = gr.Button("🗑️ 削除", variant="stop", size="sm")
                        item_details_markdown = gr.Markdown("*(アイテムを選択すると詳細が表示されます)*")

                    with gr.TabItem("📍 この場所にある物"):
                        gr.Markdown("現在の場所に置かれている共有アイテムです。")
                        with gr.Row():
                             location_item_dropdown = gr.Dropdown(label="アイテムを選択", choices=["(なし)"], allow_custom_value=True, scale=3)
                             location_item_operation_amount = gr.Number(label="数量", value=1, minimum=1, precision=0, scale=1)
                             location_item_image_preview = gr.Image(label="アイテムプレビュー", interactive=False, visible=False, scale=1)
                             refresh_location_items_button = gr.Button("🔄 更新", size="sm", scale=0, min_width=40)
                        with gr.Row():
                             pickup_item_button = gr.Button("🤲 拾う", variant="primary")
                             consume_location_item_button = gr.Button("🍴 その場で食べる/使う", variant="secondary")
                        location_item_details_markdown = gr.Markdown("*(アイテムを選択すると詳細が表示されます)*")

                        # 削除確認用などの非表示ステート
                        item_op_confirm_state = gr.Textbox(visible=False)
                        location_item_selection_state = gr.State(None)

                food_use_status = gr.Markdown("", visible=False)

            # --- チェスアコーディオン ---
            with gr.Accordion("♟️ チェス（ペルソナと対戦）", open=False):
                gr.Markdown("駒を動かすと、ペルソナもそれを認識します。ツールを使ってペルソナに動かしてもらうことも可能です。")
                with gr.Row():
                    with gr.Column(scale=2):
                        chess_board_html = gr.HTML("""
                                            <div id="chess_board_container" style="width: 100%; max-width: 400px; margin: 0 auto;"></div>
                                            <link rel="stylesheet" href="https://unpkg.com/@chrisoakman/chessboardjs@1.0.0/dist/chessboard-1.0.0.min.css" />
                                        """)
                        init_board_button = gr.Button("チェス盤をセット・再開", variant="secondary", size="sm")

                    with gr.Column(scale=1):
                        reset_game_button = gr.Button("リセット", variant="secondary", size="sm")
                        free_move_mode_cb = gr.Checkbox(
                            label="フリームーブモード",
                            value=False,
                            info="有効にすると、ルールに関係なく自由に駒を配置できます"
                        )
                        toggle_turn_button = gr.Button("手番を切替", variant="secondary", size="sm", visible=False)
                        force_sync_button = gr.Button("盤面を強制同期", variant="secondary", size="sm", visible=False)
                        game_status_output = gr.Textbox(label="ステータス", interactive=False, value="チェス盤をセットしてください", lines=1)
                        # Hidden components for JS<->Python communication
                        user_move_input = gr.Textbox(visible=True, elem_id="user_move_input", lines=1, label="Debug Input (Do Not Edit)")
                        board_fen_state = gr.Textbox(visible=False, elem_id="board_fen_state")

                wire_chess(
                    init_board_button,
                    free_move_mode_cb,
                    board_fen_state,
                    game_status_output,
                    user_move_input,
                    reset_game_button,
                    toggle_turn_button,
                    force_sync_button,
                )

    return {
        "onboarding_guide": onboarding_guide,
        "room_transition_status": room_transition_status,
        "chatbot_display": chatbot_display,
        "audio_player": audio_player,
        "action_button_group": action_button_group,
        "rerun_button": rerun_button,
        "play_audio_button": play_audio_button,
        "tts_playback_mode_dropdown": tts_playback_mode_dropdown,
        "tts_segment_dropdown": tts_segment_dropdown,
        "play_tts_segment_button": play_tts_segment_button,
        "tts_playlist_state": tts_playlist_state,
        "tts_playlist_index_state": tts_playlist_index_state,
        "auto_play_next_trigger_btn": auto_play_next_trigger_btn,
        "translate_thought_button": translate_thought_button,
        "delete_selection_button": delete_selection_button,
        "cancel_selection_button": cancel_selection_button,
        "chat_input_multimodal": chat_input_multimodal,
        "gradio_voice_audio_input": gradio_voice_audio_input,
        "gradio_voice_action_dropdown": gradio_voice_action_dropdown,
        "gradio_voice_stt_provider_dropdown": gradio_voice_stt_provider_dropdown,
        "gradio_voice_status": gradio_voice_status,
        "gradio_voice_auto_submit_state": gradio_voice_auto_submit_state,
        "token_count_display": token_count_display,
        "stop_button": stop_button,
        "chat_reload_button": chat_reload_button,
        "add_log_to_memory_queue_button": add_log_to_memory_queue_button,
        "user_gen_image_provider": user_gen_image_provider,
        "user_gen_image_openai_profile": user_gen_image_openai_profile,
        "user_gen_image_model": user_gen_image_model,
        "user_gen_image_refresh_button": user_gen_image_refresh_button,
        "user_gen_free_only_checkbox": user_gen_free_only_checkbox,
        "user_gen_ai_instruction_dropdown": user_gen_ai_instruction_dropdown,
        "user_gen_ai_instruction_name_textbox": user_gen_ai_instruction_name_textbox,
        "user_gen_ai_instruction_delete_btn": user_gen_ai_instruction_delete_btn,
        "user_gen_ai_instruction_editor": user_gen_ai_instruction_editor,
        "user_gen_ai_instruction_save_btn": user_gen_ai_instruction_save_btn,
        "user_gen_ai_prompt_generate_btn": user_gen_ai_prompt_generate_btn,
        "user_gen_image_prompt": user_gen_image_prompt,
        "user_gen_reference_status": user_gen_reference_status,
        "user_gen_reference_files": user_gen_reference_files,
        "user_gen_use_scene_reference": user_gen_use_scene_reference,
        "user_gen_image_button": user_gen_image_button,
        "user_gen_image_status": user_gen_image_status,
        "user_gen_image_display": user_gen_image_display,
        "user_gen_image_path_state": user_gen_image_path_state,
        "user_gen_openai_profile_state": user_gen_openai_profile_state,
        "user_gen_image_attach_button": user_gen_image_attach_button,
        "user_memo_textbox": user_memo_textbox,
        "save_user_memo_button": save_user_memo_button,
        "clear_user_memo_button": clear_user_memo_button,
        "letterbox_open_button": letterbox_open_button,
        "letterbox_status": letterbox_status,
        "letterbox_df": letterbox_df,
        "letterbox_dropdown": letterbox_dropdown,
        "letterbox_meta": letterbox_meta,
        "letterbox_body": letterbox_body,
        "letterbox_delete_button": letterbox_delete_button,
        "letterbox_delete_confirmed_state": letterbox_delete_confirmed_state,
        "food_use_item_dropdown": food_use_item_dropdown,
        "food_use_refresh_button": food_use_refresh_button,
        "item_operation_amount": item_operation_amount,
        "placed_at_furniture": placed_at_furniture,
        "food_use_item_image_preview": food_use_item_image_preview,
        "food_attach_button": food_attach_button,
        "food_consume_button": food_consume_button,
        "place_item_button": place_item_button,
        "copy_inventory_item_button": copy_inventory_item_button,
        "delete_inventory_item_button": delete_inventory_item_button,
        "item_details_markdown": item_details_markdown,
        "location_item_dropdown": location_item_dropdown,
        "location_item_operation_amount": location_item_operation_amount,
        "location_item_image_preview": location_item_image_preview,
        "refresh_location_items_button": refresh_location_items_button,
        "pickup_item_button": pickup_item_button,
        "consume_location_item_button": consume_location_item_button,
        "location_item_details_markdown": location_item_details_markdown,
        "item_op_confirm_state": item_op_confirm_state,
        "food_use_status": food_use_status,
    }
