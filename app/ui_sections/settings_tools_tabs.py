"""デザイン・時間管理・ルーム管理・チャット支援・現在地のレイアウト。"""

import gradio as gr

import config_manager
import ui_handlers


def build_design_tab(wire_theme_background) -> dict:
    """デザインを構築し、本体の配線で使う部品を返す。"""
    with gr.TabItem("デザイン") as theme_tab:
        gr.Markdown("<small>💾 デザイン変更はプレビューされますが、自動保存されません。各ブロックの保存・適用ボタンを押してください。</small>")
        # チェックボックスをタブの最上部に配置
        room_theme_enabled_checkbox = gr.Checkbox(label="個別テーマを有効にする", value=False, interactive=True)
        gr.Markdown("このルーム専用の配色を設定・保存します。（未指定の場合は下記ベーステーマが適用されます）")

        with gr.Accordion("🎀 ルーム別デザイン", open=False):
            gr.Markdown("<small>💾 変更はその場でプレビューされます。保存するにはブロック末尾の「現在のテーマ設定をこのルームに保存」を押してください。</small>")
            with gr.Accordion("メイン配色", open=False):
                with gr.Row():
                    theme_primary_picker = gr.ColorPicker(label="メインカラー（強調・ローダー）", interactive=True)
                    theme_secondary_picker = gr.ColorPicker(label="サブカラー（AI発言・ラベル背景）", interactive=True)
                    theme_accent_soft_picker = gr.ColorPicker(label="ユーザー発言色", interactive=True)
                with gr.Row():
                    theme_background_picker = gr.ColorPicker(label="背景色", interactive=True)
                    theme_text_picker = gr.ColorPicker(label="文字色", interactive=True)

            with gr.Accordion("詳細配色", open=False):
                gr.Markdown("ドロップダウンやテキストボックス、コードブロック、ボタンなどの色を個別に設定できます。")
                with gr.Row():
                    theme_input_bg_picker = gr.ColorPicker(label="テキストボックス・スクロールバー", interactive=True)
                    theme_input_border_picker = gr.ColorPicker(label="入力欄の枠線色", interactive=True)
                    theme_code_bg_picker = gr.ColorPicker(label="コードブロック背景色", interactive=True)
                with gr.Row():
                    theme_subdued_text_picker = gr.ColorPicker(label="サブテキスト色（説明文など）", interactive=True)
                    theme_button_bg_picker = gr.ColorPicker(label="ボタン背景色", interactive=True)
                    theme_button_hover_picker = gr.ColorPicker(label="ボタンホバー色", interactive=True)
                with gr.Row():
                    theme_stop_button_bg_picker = gr.ColorPicker(label="停止ボタン背景色", interactive=True)
                    theme_stop_button_hover_picker = gr.ColorPicker(label="停止ボタンホバー色", interactive=True)
                    theme_checkbox_off_picker = gr.ColorPicker(label="未チェックボックス色 (Off)", value=None)
                theme_table_bg_picker = gr.ColorPicker(label="テーブル背景色", value=None)
                theme_radio_label_picker = gr.ColorPicker(label="ラジオ/チェックボックスのラベル背景色", value=None)
                theme_dropdown_list_bg_picker = gr.ColorPicker(label="ドロップダウンリスト背景色", value=None)

            with gr.Accordion("背景画像設定", open=False):
                gr.Markdown("ルームの背景に画像を設定します。")
                theme_ui_opacity_slider = gr.Slider(0.0, 1.0, value=0.7, step=0.05, label="UI背景の不透明度 (透明 0.0 - 1.0 不透明)")
                theme_bg_src_mode = gr.Radio(label="背景ソース", choices=["画像を指定 (Manual)", "現在地と連動 (Sync)"], value="現在地と連動 (Sync)", interactive=True)

                # Manual Mode Settings
                with gr.Group(visible=False) as manual_bg_settings_group:
                    theme_bg_image_picker = gr.Image(label="背景画像 (Manualモード用)", type="filepath", interactive=True, height=200)
                    with gr.Row():
                        theme_bg_opacity_slider = gr.Slider(label="不透明度 (Opacity)", minimum=0.0, maximum=1.0, step=0.1, value=0.3, interactive=True)
                        theme_bg_blur_slider = gr.Slider(label="ぼかし (Blur)", minimum=0, maximum=20, step=1, value=2, interactive=True)
                    with gr.Row():
                        theme_bg_size_dropdown = gr.Dropdown(label="サイズ", choices=["cover", "contain", "auto", "custom"], value="cover", interactive=True, allow_custom_value=True)
                        theme_bg_position_dropdown = gr.Dropdown(label="位置", choices=["center", "top", "bottom", "left", "right", "top left", "top right", "bottom left", "bottom right"], value="center", interactive=True, allow_custom_value=True)
                    with gr.Row():
                         theme_bg_repeat_dropdown = gr.Dropdown(label="繰り返し", choices=["no-repeat", "repeat"], value="no-repeat", interactive=True, allow_custom_value=True)
                         theme_bg_custom_width = gr.Textbox(label="カスタム幅 (custom時のみ)", placeholder="300px", value="300px", interactive=True)
                    with gr.Row():
                         theme_bg_radius_slider = gr.Slider(label="角丸 (%)", minimum=0, maximum=50, step=1, value=0, interactive=True)
                         theme_bg_mask_blur_slider = gr.Slider(label="エッジぼかし (px)", minimum=0, maximum=100, step=1, value=0, interactive=True)
                         theme_bg_overlay_checkbox = gr.Checkbox(label="前面に表示 (Overlay)", value=False, interactive=True)

                # Sync Mode Settings
                with gr.Group(visible=True) as sync_bg_settings_group:
                    gr.Markdown("※ 画像は現在地に合わせて自動選択されます。")
                    with gr.Row():
                        theme_bg_sync_opacity_slider = gr.Slider(label="不透明度 (Opacity)", minimum=0.0, maximum=1.0, step=0.1, value=0.3, interactive=True)
                        theme_bg_sync_blur_slider = gr.Slider(label="ぼかし (Blur)", minimum=0, maximum=20, step=1, value=2, interactive=True)
                    with gr.Row():
                        theme_bg_sync_size_dropdown = gr.Dropdown(label="サイズ", choices=["cover", "contain", "auto", "custom"], value="cover", interactive=True, allow_custom_value=True)
                        theme_bg_sync_position_dropdown = gr.Dropdown(label="位置", choices=["center", "top", "bottom", "left", "right", "top left", "top right", "bottom left", "bottom right"], value="center", interactive=True, allow_custom_value=True)
                    with gr.Row():
                         theme_bg_sync_repeat_dropdown = gr.Dropdown(label="繰り返し", choices=["no-repeat", "repeat"], value="no-repeat", interactive=True, allow_custom_value=True)
                         theme_bg_sync_custom_width = gr.Textbox(label="カスタム幅 (custom時のみ)", placeholder="300px", value="300px", interactive=True)
                    with gr.Row():
                         theme_bg_sync_radius_slider = gr.Slider(label="角丸 (%)", minimum=0, maximum=50, step=1, value=0, interactive=True)
                         theme_bg_sync_mask_blur_slider = gr.Slider(label="エッジぼかし (px)", minimum=0, maximum=100, step=1, value=0, interactive=True)
                         theme_bg_sync_overlay_checkbox = gr.Checkbox(label="前面に表示 (Overlay)", value=False, interactive=True)

                wire_theme_background(theme_bg_src_mode, manual_bg_settings_group, sync_bg_settings_group)

            save_room_theme_button = gr.Button("🎀 現在のテーマ設定をこのルームに保存", size="sm", variant="primary")

        with gr.Accordion("🏛️ ベーステーマ選択", open=False):
            gr.Markdown("<small>💾 選択時はプレビューのみです。「適用（要再起動）」を押すと保存されます。</small>")
            gr.Markdown("アプリ全体のテーマを変更します。適用には再起動が必要です。")
            theme_settings_state = gr.State({})
            with gr.Row():
                theme_selector = gr.Dropdown(label="テーマを選択", interactive=True, scale=3, allow_custom_value=True)
                apply_theme_button = gr.Button("適用（要再起動）", variant="primary", scale=1)

            # --- [サムネイル表示エリア] ---
            with gr.Row():
                with gr.Column():
                    gr.Markdown("##### ライトモード プレビュー")
                    theme_preview_light = gr.Image(label="Light Mode Preview", interactive=False, height=200)
                with gr.Column():
                    gr.Markdown("##### ダークモード プレビュー")
                    theme_preview_dark = gr.Image(label="Dark Mode Preview", interactive=False, height=200)

            # --- [カスタマイズ: 折り畳み可能] ---
            with gr.Accordion("🔧 カスタマイズ", open=False):
                gr.Markdown("<small>💾 「カスタムテーマとして保存」で保存します。ファイルへのエクスポートだけでは適用されません。</small>")
                gr.Markdown("選択したテーマをカスタマイズして、新しい名前で保存できます。\n※ファイルベースのテーマは直接編集できません。")
                AVAILABLE_HUES = [
                    "slate", "gray", "zinc", "neutral", "stone", "red", "orange", "amber",
                    "yellow", "lime", "green", "emerald", "teal", "cyan", "sky", "blue",
                    "indigo", "violet", "purple", "fuchsia", "pink", "rose"
                ]
                with gr.Row():
                    primary_hue_picker = gr.Dropdown(choices=AVAILABLE_HUES, label="プライマリカラー系統", value="blue", allow_custom_value=True)
                    secondary_hue_picker = gr.Dropdown(choices=AVAILABLE_HUES, label="セカンダリカラー系統", value="sky", allow_custom_value=True)
                    neutral_hue_picker = gr.Dropdown(choices=AVAILABLE_HUES, label="ニュートラルカラー系統", value="slate", allow_custom_value=True)

                AVAILABLE_FONTS = sorted([
                    "Alice", "Archivo", "Bitter", "Cabin", "Cormorant Garamond", "Crimson Pro",
                    "Dm Sans", "Eczar", "Fira Sans", "Glegoo", "IBM Plex Mono", "Inconsolata", "Inter",
                    "Jost", "Lato", "Libre Baskerville", "Libre Franklin", "Lora", "Merriweather",
                    "Montserrat", "Mulish", "Noto Sans", "Noto Sans JP", "Open Sans", "Playfair Display",
                    "Poppins", "Pt Sans", "Pt Serif", "Quattrocento", "Quicksand", "Raleway",
                    "Roboto", "Roboto Mono", "Rubik", "Source Sans Pro", "Source Serif Pro",
                    "Space Mono", "Spectral", "Sriracha", "Titillium Web", "Ubuntu", "Work Sans"
                ])
                font_dropdown = gr.Dropdown(choices=AVAILABLE_FONTS, label="メインフォント", value="Noto Sans JP", interactive=True, allow_custom_value=True)

                gr.Markdown("---")
                custom_theme_name_input = gr.Textbox(label="新しいテーマ名として保存", placeholder="例: My Cool Theme")

                with gr.Row():
                    save_theme_button = gr.Button("カスタムテーマとして保存", variant="primary")
                    export_theme_button = gr.Button("ファイルにエクスポート", variant="secondary")

    return {
        "theme_tab": theme_tab,
        "room_theme_enabled_checkbox": room_theme_enabled_checkbox,
        "theme_primary_picker": theme_primary_picker,
        "theme_secondary_picker": theme_secondary_picker,
        "theme_accent_soft_picker": theme_accent_soft_picker,
        "theme_background_picker": theme_background_picker,
        "theme_text_picker": theme_text_picker,
        "theme_input_bg_picker": theme_input_bg_picker,
        "theme_input_border_picker": theme_input_border_picker,
        "theme_code_bg_picker": theme_code_bg_picker,
        "theme_subdued_text_picker": theme_subdued_text_picker,
        "theme_button_bg_picker": theme_button_bg_picker,
        "theme_button_hover_picker": theme_button_hover_picker,
        "theme_stop_button_bg_picker": theme_stop_button_bg_picker,
        "theme_stop_button_hover_picker": theme_stop_button_hover_picker,
        "theme_checkbox_off_picker": theme_checkbox_off_picker,
        "theme_table_bg_picker": theme_table_bg_picker,
        "theme_radio_label_picker": theme_radio_label_picker,
        "theme_dropdown_list_bg_picker": theme_dropdown_list_bg_picker,
        "theme_ui_opacity_slider": theme_ui_opacity_slider,
        "theme_bg_src_mode": theme_bg_src_mode,
        "theme_bg_image_picker": theme_bg_image_picker,
        "theme_bg_opacity_slider": theme_bg_opacity_slider,
        "theme_bg_blur_slider": theme_bg_blur_slider,
        "theme_bg_size_dropdown": theme_bg_size_dropdown,
        "theme_bg_position_dropdown": theme_bg_position_dropdown,
        "theme_bg_repeat_dropdown": theme_bg_repeat_dropdown,
        "theme_bg_custom_width": theme_bg_custom_width,
        "theme_bg_radius_slider": theme_bg_radius_slider,
        "theme_bg_mask_blur_slider": theme_bg_mask_blur_slider,
        "theme_bg_overlay_checkbox": theme_bg_overlay_checkbox,
        "theme_bg_sync_opacity_slider": theme_bg_sync_opacity_slider,
        "theme_bg_sync_blur_slider": theme_bg_sync_blur_slider,
        "theme_bg_sync_size_dropdown": theme_bg_sync_size_dropdown,
        "theme_bg_sync_position_dropdown": theme_bg_sync_position_dropdown,
        "theme_bg_sync_repeat_dropdown": theme_bg_sync_repeat_dropdown,
        "theme_bg_sync_custom_width": theme_bg_sync_custom_width,
        "theme_bg_sync_radius_slider": theme_bg_sync_radius_slider,
        "theme_bg_sync_mask_blur_slider": theme_bg_sync_mask_blur_slider,
        "theme_bg_sync_overlay_checkbox": theme_bg_sync_overlay_checkbox,
        "save_room_theme_button": save_room_theme_button,
        "theme_selector": theme_selector,
        "apply_theme_button": apply_theme_button,
        "theme_preview_light": theme_preview_light,
        "theme_preview_dark": theme_preview_dark,
        "primary_hue_picker": primary_hue_picker,
        "secondary_hue_picker": secondary_hue_picker,
        "neutral_hue_picker": neutral_hue_picker,
        "font_dropdown": font_dropdown,
        "custom_theme_name_input": custom_theme_name_input,
        "save_theme_button": save_theme_button,
        "export_theme_button": export_theme_button,
    }


def build_time_tabs(effective_initial_room, initial_alarm_df_with_ids, room_list_on_startup) -> dict:
    """アラーム・タイマーを構築し、本体の配線で使う部品を返す。"""
    with gr.TabItem("アラーム"):
        gr.Markdown("ℹ️ **操作方法**: リストから操作したいアラームの行を選択し、下のボタンで操作します。")
        alarm_dataframe = gr.Dataframe(
            headers=["状態", "時刻", "予定", "ルーム", "内容"],
            datatype=["bool", "str", "str", "str", "str"],
            interactive=False,
            column_count=5,
            row_count=(10, "dynamic"),
            wrap=False,
            elem_id="alarm_list_table",
            value=ui_handlers.get_display_df(initial_alarm_df_with_ids)
        )
        selection_feedback_markdown = gr.Markdown("アラームを選択してください", elem_id="selection_feedback")
        with gr.Row():
            enable_button = gr.Button("✔️ 選択を有効化"); disable_button = gr.Button("❌ 選択を無効化"); delete_alarm_button = gr.Button("🗑️ 選択したアラームを削除", variant="stop")
        gr.Markdown("---"); gr.Markdown("#### 新規 / 更新")
        alarm_hour_dropdown = gr.Dropdown(choices=[str(i).zfill(2) for i in range(24)], label="時", value="08", allow_custom_value=True)
        alarm_minute_dropdown = gr.Dropdown(choices=[str(i).zfill(2) for i in range(60)], label="分", value="00", allow_custom_value=True)
        alarm_room_dropdown = gr.Dropdown(choices=room_list_on_startup, value=effective_initial_room, label="ルーム", allow_custom_value=True)
        alarm_context_input = gr.Textbox(label="内容", placeholder="AIに伝える内容や目的を簡潔に記述します。\n例：朝の目覚まし、今日も一日頑張ろう！", lines=3)
        alarm_emergency_checkbox = gr.Checkbox(label="緊急通知として送信 (マナーモードを貫通)", value=False, interactive=True)
        alarm_days_checkboxgroup = gr.CheckboxGroup(choices=["月", "火", "水", "木", "金", "土", "日"], label="曜日", value=[])
        with gr.Row():
            alarm_add_button = gr.Button("アラーム追加")
            cancel_edit_button = gr.Button("編集をキャンセル", visible=False)
    with gr.TabItem("タイマー"):
        timer_type_radio = gr.Radio(["通常タイマー", "ポモドーロタイマー"], label="タイマー種別", value="通常タイマー")
        with gr.Column(visible=True) as normal_timer_ui:
            timer_duration_number = gr.Number(label="タイマー時間 (分)", value=10, minimum=1, step=1); normal_timer_theme_input = gr.Textbox(label="通常タイマーのテーマ", placeholder="例: タイマー終了！")
        with gr.Column(visible=False) as pomo_timer_ui:
            pomo_work_number = gr.Number(label="作業時間 (分)", value=25, minimum=1, step=1); pomo_break_number = gr.Number(label="休憩時間 (分)", value=5, minimum=1, step=1); pomo_cycles_number = gr.Number(label="サイクル数", value=4, minimum=1, step=1); timer_work_theme_input = gr.Textbox(label="作業終了時テーマ", placeholder="作業終了！"); timer_break_theme_input = gr.Textbox(label="休憩終了時テーマ", placeholder="休憩終了！")
        timer_room_dropdown = gr.Dropdown(choices=room_list_on_startup, value=effective_initial_room, label="通知ルーム", interactive=True, allow_custom_value=True); timer_status_output = gr.Textbox(label="タイマー設定状況", interactive=False, placeholder="ここに設定内容が表示されます。"); timer_submit_button = gr.Button("タイマー開始", variant="primary")

    return {
        "alarm_dataframe": alarm_dataframe,
        "selection_feedback_markdown": selection_feedback_markdown,
        "enable_button": enable_button,
        "disable_button": disable_button,
        "delete_alarm_button": delete_alarm_button,
        "alarm_hour_dropdown": alarm_hour_dropdown,
        "alarm_minute_dropdown": alarm_minute_dropdown,
        "alarm_room_dropdown": alarm_room_dropdown,
        "alarm_context_input": alarm_context_input,
        "alarm_emergency_checkbox": alarm_emergency_checkbox,
        "alarm_days_checkboxgroup": alarm_days_checkboxgroup,
        "alarm_add_button": alarm_add_button,
        "cancel_edit_button": cancel_edit_button,
        "timer_type_radio": timer_type_radio,
        "normal_timer_ui": normal_timer_ui,
        "timer_duration_number": timer_duration_number,
        "normal_timer_theme_input": normal_timer_theme_input,
        "pomo_timer_ui": pomo_timer_ui,
        "pomo_work_number": pomo_work_number,
        "pomo_break_number": pomo_break_number,
        "pomo_cycles_number": pomo_cycles_number,
        "timer_work_theme_input": timer_work_theme_input,
        "timer_break_theme_input": timer_break_theme_input,
        "timer_room_dropdown": timer_room_dropdown,
        "timer_status_output": timer_status_output,
        "timer_submit_button": timer_submit_button,
    }


def build_room_management_tabs(room_list_on_startup) -> dict:
    """作成・管理・インポートを構築し、本体の配線で使う部品を返す。"""
    with gr.TabItem("作成") as create_room_tab:
        new_room_name = gr.Textbox(label="ルーム名（必須）", info="UIやグループ会話で表示される名前です。フォルダ名は自動で生成されます。")
        new_user_display_name = gr.Textbox(label="あなたの表示名（任意）", placeholder="デフォルト: ユーザー")
        new_agent_display_name = gr.Textbox(label="Agentの表示名（任意）", placeholder="AIのデフォルト表示名。未設定の場合はルーム名が使われます。")
        new_room_description = gr.Textbox(label="ルームの説明（任意）", lines=3, placeholder="このルームがどのような場所かをメモしておけます。")
        initial_system_prompt = gr.Textbox(label="初期システムプロンプト（任意）", lines=5, placeholder="このルームの基本的なルールやAIの役割などを設定します。")
        create_room_button = gr.Button("ルームを作成", variant="primary")

    with gr.TabItem("管理") as manage_room_tab:
        manage_room_selector = gr.Dropdown(label="管理するルームを選択", choices=room_list_on_startup, interactive=True, allow_custom_value=True)
        with gr.Column(visible=False) as manage_room_details:
            open_room_folder_button = gr.Button("📂 ルームフォルダを開く", variant="secondary")
            manage_room_name = gr.Textbox(label="ルーム名")
            manage_user_display_name = gr.Textbox(label="あなたの表示名")
            manage_agent_display_name = gr.Textbox(label="Agentの表示名")
            manage_room_description = gr.Textbox(label="ルームの説明", lines=3)
            manage_folder_name_display = gr.Textbox(label="フォルダ名（編集不可）", interactive=False)
            save_room_config_button = gr.Button("変更を保存", variant="primary")
            delete_room_button = gr.Button("このルームを削除", variant="stop")

    with gr.TabItem("インポート") as import_tab:
        with gr.Accordion("🔵 ChatGPT (公式)", open=False):
            gr.Markdown("### ChatGPTデータインポート\n`conversations.json` またはデータ全体のZIPファイルをアップロードして、過去の対話をNexus Arkにインポートします。")
            chatgpt_import_file = gr.File(label="`conversations.json` (または ZIP) をアップロード", file_types=[".json", ".zip"])
            with gr.Column(visible=False) as chatgpt_import_form:
                chatgpt_thread_dropdown = gr.Dropdown(label="インポートする会話スレッドを選択 (複数選択可)", interactive=True, multiselect=True, allow_custom_value=True)
                chatgpt_room_name_textbox = gr.Textbox(label="新しいルーム名", interactive=True)
                chatgpt_user_name_textbox = gr.Textbox(label="あなたの表示名（ルーム内）", value="ユーザー", interactive=True)
                chatgpt_import_button = gr.Button("この会話をNexus Arkにインポートする", variant="primary")
        with gr.Accordion("🟠 Claude (公式)", open=False):
            gr.Markdown("### Claudeデータインポート\n`conversations.json` またはデータ全体のZIPファイルをアップロードして、過去の対話をNexus Arkにインポートします。")
            claude_import_file = gr.File(label="`conversations.json` (または ZIP) をアップロード", file_types=[".json", ".zip"])
            with gr.Column(visible=False) as claude_import_form:
                claude_thread_dropdown = gr.Dropdown(label="インポートする会話スレッドを選択 (複数選択可)", interactive=True, multiselect=True, allow_custom_value=True)
                claude_room_name_textbox = gr.Textbox(label="新しいルーム名", interactive=True)
                claude_user_name_textbox = gr.Textbox(label="あなたの表示名（ルーム内）", value="ユーザー", interactive=True)
                claude_import_button = gr.Button("この会話をNexus Arkにインポートする", variant="primary")

        with gr.Accordion("📄 その他テキスト/JSON", open=False):
            gr.Markdown(
                "### 汎用インポーター\n"
                "ChatGPT Exporter形式のファイルや、任意の話者ヘッダーを持つテキストログをインポートします。"
            )
            generic_import_file = gr.File(label="JSON, MD, TXT ファイルをアップロード (複数可)", file_types=[".json", ".md", ".txt"], file_count="multiple")
            with gr.Column(visible=False) as generic_import_form:
                generic_room_name_textbox = gr.Textbox(label="新しいルーム名", interactive=True)
                generic_user_name_textbox = gr.Textbox(label="あなたの表示名（ルーム内）", interactive=True)
                gr.Markdown("---")
                gr.Markdown(
                    "**話者ヘッダーの指定**\n"
                    "ファイル内の、誰の発言かを示す行頭の文字列を正確に入力してください。"
                )
                generic_user_header_textbox = gr.Textbox(label="あなたの発言ヘッダー", placeholder="例: Prompt:")
                generic_agent_header_textbox = gr.Textbox(label="AIの発言ヘッダー", placeholder="例: Response:")
                generic_import_button = gr.Button("このファイルをインポートする", variant="primary")

    return {
        "new_room_name": new_room_name,
        "new_user_display_name": new_user_display_name,
        "new_agent_display_name": new_agent_display_name,
        "new_room_description": new_room_description,
        "initial_system_prompt": initial_system_prompt,
        "create_room_button": create_room_button,
        "manage_room_selector": manage_room_selector,
        "manage_room_details": manage_room_details,
        "open_room_folder_button": open_room_folder_button,
        "manage_room_name": manage_room_name,
        "manage_user_display_name": manage_user_display_name,
        "manage_agent_display_name": manage_agent_display_name,
        "manage_room_description": manage_room_description,
        "manage_folder_name_display": manage_folder_name_display,
        "save_room_config_button": save_room_config_button,
        "delete_room_button": delete_room_button,
        "chatgpt_import_file": chatgpt_import_file,
        "chatgpt_import_form": chatgpt_import_form,
        "chatgpt_thread_dropdown": chatgpt_thread_dropdown,
        "chatgpt_room_name_textbox": chatgpt_room_name_textbox,
        "chatgpt_user_name_textbox": chatgpt_user_name_textbox,
        "chatgpt_import_button": chatgpt_import_button,
        "claude_import_file": claude_import_file,
        "claude_import_form": claude_import_form,
        "claude_thread_dropdown": claude_thread_dropdown,
        "claude_room_name_textbox": claude_room_name_textbox,
        "claude_user_name_textbox": claude_user_name_textbox,
        "claude_import_button": claude_import_button,
        "generic_import_file": generic_import_file,
        "generic_import_form": generic_import_form,
        "generic_room_name_textbox": generic_room_name_textbox,
        "generic_user_name_textbox": generic_user_name_textbox,
        "generic_user_header_textbox": generic_user_header_textbox,
        "generic_agent_header_textbox": generic_agent_header_textbox,
        "generic_import_button": generic_import_button,
    }


def build_chat_tools_tabs() -> dict:
    """文字置き換え・ログ修正を構築し、本体の配線で使う部品を返す。"""
    with gr.TabItem("文字置き換え"):
        gr.Markdown("チャット履歴内の特定の文字列を、スクリーンショット用に一時的に別の文字列に置き換えます。**元のログファイルは変更されません。**")
        screenshot_mode_checkbox = gr.Checkbox(
            label="スクリーンショットモードを有効にする",
            info="有効にすると、下のルールに基づいてチャット履歴の表示が置き換えられます。"
        )
        with gr.Row():
            with gr.Column(scale=3):
                gr.Markdown("**現在のルールリスト**")
                redaction_rules_df = gr.Dataframe(
                    # 起動軽量化の高速ロードはこの表を出力に含めないため、
                    # 初期表示が空にならないよう構築時点でルールを反映しておく。
                    value=ui_handlers._create_redaction_df_from_rules(
                        config_manager.load_redaction_rules()
                    ),
                    headers=["元の文字列 (Find)", "置換後の文字列 (Replace)", "背景色"],
                    datatype=["str", "str", "str"],
                    row_count=(5, "dynamic"),
                    column_count=3,
                    interactive=False
                )
            with gr.Column(scale=2):
                gr.Markdown("**ルールの編集**")
                redaction_find_textbox = gr.Textbox(label="元の文字列 (Find)")
                redaction_replace_textbox = gr.Textbox(label="置換後の文字列 (Replace)")
                redaction_color_picker = gr.ColorPicker(label="背景色", value="#62827e")
                with gr.Row():
                    add_rule_button = gr.Button("ルールを追加/更新", variant="primary")
                    clear_rule_form_button = gr.Button("フォームをクリア")
                delete_rule_button = gr.Button("選択したルールを削除", variant="stop")
    with gr.TabItem("ログ修正"):
        gr.Markdown("選択した**発言**以降の**AIの応答**に含まれる読点（、）を、AIを使って自動で修正し、自然な文章に校正します。")
        gr.Markdown("⚠️ **注意:** この操作はログファイルを直接上書きするため、元に戻せません。処理の前に、ログファイルのバックアップが自動的に作成されます。")
        correct_punctuation_button = gr.Button("選択発言以降の読点をAIで修正", variant="secondary")
        correction_confirmed_state = gr.Textbox(visible=False)

    return {
        "screenshot_mode_checkbox": screenshot_mode_checkbox,
        "redaction_rules_df": redaction_rules_df,
        "redaction_find_textbox": redaction_find_textbox,
        "redaction_replace_textbox": redaction_replace_textbox,
        "redaction_color_picker": redaction_color_picker,
        "add_rule_button": add_rule_button,
        "clear_rule_form_button": clear_rule_form_button,
        "delete_rule_button": delete_rule_button,
        "correct_punctuation_button": correct_punctuation_button,
        "correction_confirmed_state": correction_confirmed_state,
    }


def build_location_tabs(effective_initial_room) -> dict:
    """🏠 仮想現在地・📍 一時的現在地を構築し、本体の配線で使う部品を返す。"""
    with gr.TabItem("🏠 仮想現在地", id="virtual_location_tab") as virtual_location_tab:
        # --- 情景ビジュアルセクション ---
        # [Gradio 6] show_fullscreen_button=False は非推奨のため、buttons=[] で代替
        scenery_image_display = gr.Image(label="現在の情景ビジュアル", interactive=False, height=200, show_label=False, buttons=[])
        current_scenery_display = gr.Textbox(
            interactive=False, lines=6, max_lines=30, show_label=False,
            placeholder="現在の情景が表示されます...",
            elem_id="current_scenery_display"
        )

        # --- 移動メニュー ---
        # [Fix] 初期化時にchoicesを設定
        # location_dropdown の正しい初期値を計算
        _loc_choices = ui_handlers._get_location_choices_for_ui(effective_initial_room)
        _loc_val = None
        if _loc_choices:
             # ヘッダー以外で最初の有効な値を探す
             valid_vals = [v for k, v in _loc_choices if not v.startswith("__AREA_HEADER_")]
             if valid_vals: _loc_val = valid_vals[0]

        location_dropdown = gr.Dropdown(
            label="現在地 / 移動先を選択",
            choices=_loc_choices,
            value=_loc_val,
            interactive=True, allow_custom_value=True)

        # --- 画像生成メニュー ---
        with gr.Accordion("🌄情景設定・生成", open=False):
            _initial_time_settings = ui_handlers._load_time_settings_for_room(effective_initial_room)
            _initial_custom_scenery_season, _initial_custom_scenery_time = ui_handlers._get_current_time_context_ui_values(effective_initial_room)
            with gr.Accordion("季節・時間を指定", open=False) as time_control_accordion:
                gr.Markdown("（この設定はルームごとに保存されます）", elem_id="time_control_note")
                time_mode_radio = gr.Radio(
                    choices=["リアル連動", "選択する"],
                    label="モード選択",
                    value=_initial_time_settings.get("mode", "リアル連動"),
                    interactive=True
                )
                with gr.Column(visible=(_initial_time_settings.get("mode", "リアル連動") == "選択する")) as fixed_time_controls:
                    fixed_season_dropdown = gr.Dropdown(
                        label="季節を選択",
                        choices=["春", "夏", "秋", "冬"],
                        value=_initial_time_settings.get("fixed_season_ja", "秋"),
                        interactive=True, allow_custom_value=True)
                    fixed_time_of_day_dropdown = gr.Dropdown(
                        label="時間帯を選択",
                        choices=["朝", "昼", "夕方", "夜"],
                        value=_initial_time_settings.get("fixed_time_of_day_ja", "夜"),
                        interactive=True, allow_custom_value=True)
                # ボタンを fixed_time_controls の外に移動し、常に表示されるようにする
                save_time_settings_button = gr.Button("このルームの時間設定を保存", variant="secondary")

            scenery_style_radio = gr.Dropdown(
                choices=["写真風 (デフォルト)", "イラスト風", "アニメ風", "水彩画風"],
                label="画風を選択", value="写真風 (デフォルト)", interactive=True, allow_custom_value=True)
            generate_scenery_image_button = gr.Button("情景画像を生成 / 更新", variant="secondary")
            refresh_scenery_button = gr.Button("情景テキストを更新", variant="secondary")

            with gr.Accordion("🎨 情景画像プロンプトを出力", open=False):
                gr.Markdown("外部の画像生成サービスで利用するための、現在の情景に基づいたプロンプトを生成します。")
                scenery_prompt_output_textbox = gr.Textbox(
                    label="生成されたプロンプト",
                    interactive=False,
                    lines=5, max_lines=20,
                    placeholder="下のボタンを押してプロンプトを生成します..."
                )
                generate_scenery_prompt_button = gr.Button("プロンプトを生成", variant="secondary")
                copy_scenery_prompt_button = gr.Button("プロンプトをコピー")

            with gr.Accordion("🏞️ カスタム情景画像の登録", open=False):
                gr.Markdown("AI生成の代わりに、ご自身で用意した画像を情景として登録します。")
                custom_scenery_location_dropdown = gr.Dropdown(
                    label="場所を選択",
                    choices=_loc_choices, # 上で計算したものを使用
                    interactive=True, allow_custom_value=True)
                with gr.Row():
                    custom_scenery_season_dropdown = gr.Dropdown(label="季節", choices=["春", "夏", "秋", "冬"], value=_initial_custom_scenery_season, interactive=True, allow_custom_value=True)
                    custom_scenery_time_dropdown = gr.Dropdown(label="時間帯", choices=["早朝", "朝", "昼前", "昼", "昼下がり", "夕方", "夜", "深夜"], value=_initial_custom_scenery_time, interactive=True, allow_custom_value=True)
                custom_scenery_image_upload = gr.Image(label="画像をアップロード", type="filepath", interactive=True)
                register_custom_scenery_button = gr.Button("この画像を情景として登録", variant="secondary")

    with gr.TabItem("📍 一時的現在地", id="temp_location_tab") as temp_location_tab:
        gr.Markdown("📍 今いる場所・景色をペルソナと共有")

        temp_location_applied_status = gr.Textbox(
            label="一時的現在地の状態",
            value="一時的現在地: 未適用（写真なし）",
            interactive=False, lines=1,
        )
        temp_location_name_input = gr.Textbox(
            label="場所名（任意）",
            placeholder="例: 駅に向かう並木道",
            info="保存名やAI向け補足とは別の表示名です。テキスト適用時に反映します。",
            lines=1,
            interactive=True,
            elem_id="temp_location_name_input",
        )

        # 一時的現在地の画像表示
        # [Gradio 6] show_fullscreen_button=False は非推奨のため、buttons=[] で代替
        temp_scenery_image_display = gr.Image(
            label="現在の場所のビジュアル", type="filepath", interactive=False,
            height=200, show_label=False, buttons=[]
        )
        # 現在の情景テキスト表示
        temp_scenery_display = gr.Textbox(
            label="現在の情景テキスト",
            interactive=False, lines=6, max_lines=20,
            placeholder="情景テキストが未設定です。画像をアップロードして生成するか、テキストを直接入力してください。",
            elem_id="temp_scenery_display"
        )

        # --- 編集・生成メニュー ---
        with gr.Accordion("📝 編集・生成", open=False):
            temp_image_upload = gr.Image(
                label="写真を添付", type="filepath",
                interactive=True, height=180
            )
            temp_user_hint_textbox = gr.Textbox(
                label="補足情報（AI向け・任意）",
                placeholder="例: 駅に向かう並木道",
                info="AIに渡す情景の補足です。場所名とは別に扱います。",
                lines=1, interactive=True
            )
            generate_temp_scenery_button = gr.Button(
                "🔄 画像から情景を生成", variant="primary"
            )
            temp_scenery_edit_textbox = gr.Textbox(
                label="情景テキストを編集",
                lines=5, max_lines=15, interactive=True,
                placeholder="AIが生成した情景テキストを編集できます。または直接入力してください。"
            )
            apply_temp_scenery_button = gr.Button(
                "✅ テキストを適用", variant="secondary"
            )

        # --- 保存・ロード ---
        with gr.Accordion("📂 保存・ロード", open=False):
            saved_locations_dropdown = gr.Dropdown(
                label="保存済みの場所",
                choices=[], interactive=True,
                allow_custom_value=False
            )
            with gr.Row():
                load_location_button = gr.Button("📥 ロード", scale=1)
                delete_location_button = gr.Button("🗑️ 削除", variant="stop", scale=1)
            save_location_name_input = gr.Textbox(
                label="保存名",
                placeholder="例: 駅に向かう並木道",
                info="一覧から呼び出す保存名です。現在地の場所名とは別に扱います。",
                lines=1, interactive=True
            )
            save_location_button = gr.Button("💾 現在の情景を保存", variant="secondary")
            temp_location_status = gr.Textbox(
                label="操作結果", interactive=False,
                lines=1, visible=True
            )

    return {
        "virtual_location_tab": virtual_location_tab,
        "scenery_image_display": scenery_image_display,
        "current_scenery_display": current_scenery_display,
        "location_dropdown": location_dropdown,
        "time_mode_radio": time_mode_radio,
        "fixed_time_controls": fixed_time_controls,
        "fixed_season_dropdown": fixed_season_dropdown,
        "fixed_time_of_day_dropdown": fixed_time_of_day_dropdown,
        "save_time_settings_button": save_time_settings_button,
        "scenery_style_radio": scenery_style_radio,
        "generate_scenery_image_button": generate_scenery_image_button,
        "refresh_scenery_button": refresh_scenery_button,
        "scenery_prompt_output_textbox": scenery_prompt_output_textbox,
        "generate_scenery_prompt_button": generate_scenery_prompt_button,
        "copy_scenery_prompt_button": copy_scenery_prompt_button,
        "custom_scenery_location_dropdown": custom_scenery_location_dropdown,
        "custom_scenery_season_dropdown": custom_scenery_season_dropdown,
        "custom_scenery_time_dropdown": custom_scenery_time_dropdown,
        "custom_scenery_image_upload": custom_scenery_image_upload,
        "register_custom_scenery_button": register_custom_scenery_button,
        "temp_location_tab": temp_location_tab,
        "temp_location_applied_status": temp_location_applied_status,
        "temp_location_name_input": temp_location_name_input,
        "temp_scenery_image_display": temp_scenery_image_display,
        "temp_scenery_display": temp_scenery_display,
        "temp_image_upload": temp_image_upload,
        "temp_user_hint_textbox": temp_user_hint_textbox,
        "generate_temp_scenery_button": generate_temp_scenery_button,
        "temp_scenery_edit_textbox": temp_scenery_edit_textbox,
        "apply_temp_scenery_button": apply_temp_scenery_button,
        "saved_locations_dropdown": saved_locations_dropdown,
        "load_location_button": load_location_button,
        "delete_location_button": delete_location_button,
        "save_location_name_input": save_location_name_input,
        "save_location_button": save_location_button,
        "temp_location_status": temp_location_status,
    }
