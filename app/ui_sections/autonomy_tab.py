"""自律行動（このルーム）のレイアウト。"""

import gradio as gr

import constants
import ui_handlers


def build_room_autonomy_tab() -> dict:
    """自律行動（このルーム）を構築し、本体のイベント配線で使う部品を返す。"""
    with gr.TabItem("自律行動（このルーム）"):
        with gr.Accordion("✨ 自律行動設定（このルーム）", open=False):
            gr.Markdown(
                "ユーザーからの入力がない間も、AIが自律的に思考し、行動（日記の整理、検索、発話など）を行います。\n"
                "**注意:** 設定した頻度で自動的にAPIを呼び出すため、コストにご注意ください。"
            )
            room_enable_autonomous_checkbox = gr.Checkbox(
                label="自律行動モードを有効化",
                interactive=True
            )
            room_autonomous_inactivity_slider = gr.Number(
                minimum=10, maximum=constants.MAX_AUTONOMOUS_INTERVAL_MINUTES, step=10, value=120,
                label="無操作判定時間（分）",
                info="最後の活動から最低でもこの時間を空けます。経過後も、動機が十分な場合だけ行動します。",
                precision=0,
                interactive=True
            )
            room_autonomous_inactivity_preset = gr.Dropdown(
                choices=[
                    ("30分", 30), ("1時間", 60), ("2時間", 120),
                    ("6時間", 360), ("12時間", 720), ("1日", 1440),
                    ("3日", 4320), ("7日", 10080),
                ],
                value=None,
                label="無操作時間のプリセット",
                info="選ぶと上の分数へ反映されます。停止には「自律行動モードを有効化」のOFFを使ってください。",
                interactive=True,
            )
            room_allow_schedule_tool_checkbox = gr.Checkbox(
                label="AIによる次行動の予約を許可",
                value=True,
                interactive=True,
                info="OFFにすると、AIが schedule_next_action ツールで自らタイマーを設定することを禁止します。"
            )
            room_schedule_cooldown_slider = gr.Slider(
                minimum=10, maximum=constants.MAX_SCHEDULE_COOLDOWN_MINUTES, step=10, value=60,
                label="自律行動タイマーの最小間隔・クールダウン（分）",
                info="AI自身がタイマーを予約する際、最低でもこの時間だけ間隔を空けるように制限します。",
                interactive=True
            )
            room_autonomous_guidelines_textbox = gr.Textbox(
                label="📝 自律行動の指針",
                placeholder="例: 一人の時間は読書や創作に集中する。ユーザーの行動を想像で描写しない。通知は本当に大切なことだけ。",
                info="パートナーと相談して決めた、自律行動中のルールをここに書いてください。AIはこの指針を常に参照します。",
                lines=4,
                interactive=True
            )

            gr.Markdown("#### 🌙 通知禁止時間帯（このルーム）")
            gr.Markdown(
                "この時間帯にAIが行動した場合、通知（Discord/Pushover）は送信されません。\n"
                "また、この時間帯はAIの「睡眠時間」とみなされ、夢日記の作成と睡眠時記憶整理が実行されます。"
            )
            with gr.Row():
                time_options = [f"{i:02d}:00" for i in range(24)]
                room_quiet_hours_start = gr.Dropdown(choices=time_options, value="00:00", label="開始時刻", interactive=True, allow_custom_value=True)
                room_quiet_hours_end = gr.Dropdown(choices=time_options, value="07:00", label="終了時刻", interactive=True, allow_custom_value=True)

        with gr.Accordion("📋 ウォッチリスト管理（このルーム）", open=False) as watchlist_accordion:
            gr.Markdown("監視対象URLを管理します。AIに「〇〇を監視リストに追加して」と言うこともできます。")
            with gr.Tabs():
                with gr.TabItem("URL一覧"):
                    watchlist_refresh_button = gr.Button("🔄 一覧を更新", variant="secondary")
                    with gr.Row():
                        watchlist_url_input = gr.Textbox(label="URL", placeholder="https://example.com/page", scale=3)
                        watchlist_name_input = gr.Textbox(label="表示名", placeholder="例: 公式ブログ", scale=2)
                        watchlist_interval_dropdown = gr.Dropdown(
                            choices=[
                                ("手動のみ", "manual"),
                                ("1時間ごと", "hourly_1"),
                                ("3時間ごと", "hourly_3"),
                                ("6時間ごと", "hourly_6"),
                                ("12時間ごと", "hourly_12"),
                                ("毎日指定時刻", "daily"),
                            ],
                            value="manual",
                            label="監視頻度",
                            scale=1,
                            allow_custom_value=True,
                        )
                    with gr.Row(visible=False) as watchlist_daily_time_row:
                        watchlist_daily_time = gr.Dropdown(
                            choices=[f"{i:02d}:00" for i in range(24)],
                            value="09:00",
                            label="📅 毎日のチェック時刻",
                            info="「毎日指定時刻」を選択した場合の実行時刻",
                            scale=1,
                            allow_custom_value=True,
                        )
                    with gr.Row():
                        watchlist_add_button = gr.Button("➕ 追加/更新", variant="primary", scale=1)
                        watchlist_check_button = gr.Button("🔄 全件チェック", variant="secondary", scale=1)
                    watchlist_status = gr.Textbox(label="ステータス", interactive=False, max_lines=2)
                    gr.Markdown("### 登録済みURL一覧")
                    watchlist_dataframe = gr.Dataframe(
                        headers=["ID", "名前", "URL", "頻度", "最終確認", "有効", "グループ"],
                        datatype=["str", "str", "str", "str", "str", "bool", "str"],
                        interactive=False,
                        wrap=True,
                        row_count=(5, "dynamic"),
                        column_count=7,
                    )
                    with gr.Row():
                        watchlist_selected_id = gr.Textbox(label="選択中のID", visible=False)
                        watchlist_move_group_dropdown = gr.Dropdown(choices=[("グループなし", "")], label="グループに移動", scale=2, allow_custom_value=True)
                        watchlist_move_button = gr.Button("📁 移動", variant="secondary", scale=1)
                        watchlist_delete_button = gr.Button("🗑️ 削除", variant="stop", scale=1)

                with gr.TabItem("グループ管理"):
                    gr.Markdown("グループを作成すると、複数のURLの巡回時刻を一括で変更できます。")
                    with gr.Row():
                        group_name_input = gr.Textbox(label="グループ名", placeholder="例: AI技術ニュース", scale=2)
                        group_description_input = gr.Textbox(label="説明（任意）", placeholder="例: 機械学習・AI関連のブログ", scale=3)
                    with gr.Row():
                        group_interval_dropdown = gr.Dropdown(
                            choices=[
                                ("手動のみ", "manual"),
                                ("1時間ごと", "hourly_1"),
                                ("3時間ごと", "hourly_3"),
                                ("6時間ごと", "hourly_6"),
                                ("12時間ごと", "hourly_12"),
                                ("毎日指定時刻", "daily"),
                            ],
                            value="manual",
                            label="巡回頻度",
                            scale=1,
                            allow_custom_value=True,
                        )
                        group_daily_time = gr.Dropdown(choices=[f"{i:02d}:00" for i in range(24)], value="09:00", label="時刻（毎日指定時刻用）", scale=1, visible=True, allow_custom_value=True)
                        group_create_button = gr.Button("➕ グループ作成", variant="primary", scale=1)
                    group_status = gr.Textbox(label="ステータス", interactive=False, max_lines=2)
                    gr.Markdown("### グループ一覧")
                    group_dataframe = gr.Dataframe(
                        headers=["ID", "名前", "説明", "頻度", "件数", "有効"],
                        datatype=["str", "str", "str", "str", "number", "bool"],
                        interactive=False,
                        wrap=True,
                        row_count=(3, "dynamic"),
                        column_count=6,
                    )
                    with gr.Row():
                        group_selected_id = gr.Textbox(label="選択中のグループID", visible=False)
                        group_new_interval_dropdown = gr.Dropdown(
                            choices=[
                                ("手動のみ", "manual"),
                                ("1時間ごと", "hourly_1"),
                                ("3時間ごと", "hourly_3"),
                                ("6時間ごと", "hourly_6"),
                                ("12時間ごと", "hourly_12"),
                                ("毎日指定時刻", "daily"),
                            ],
                            label="新しい巡回頻度",
                            scale=1,
                            allow_custom_value=True,
                        )
                        group_new_daily_time = gr.Dropdown(choices=[f"{i:02d}:00" for i in range(24)], value="09:00", label="時刻", scale=1, allow_custom_value=True)
                        group_update_interval_button = gr.Button("⏰ 時刻一括変更", variant="secondary", scale=1)
                        group_delete_button = gr.Button("🗑️ グループ削除", variant="stop", scale=1)
                    gr.Markdown("---")
                    gr.Markdown("### 🤖 AI自動リスト作成")
                    gr.Markdown("ジャンルを指定すると、AIがWeb検索で関連サイトを収集し、候補リストを作成します。")
                    with gr.Row():
                        ai_genre_input = gr.Textbox(label="ジャンル", placeholder="例: AI技術ニュース、機械学習ブログ", scale=3)
                        ai_generate_button = gr.Button("🔍 候補を検索", variant="secondary", scale=1)
                    ai_generate_status = gr.Textbox(label="検索ステータス", interactive=False, max_lines=2)
                    ai_candidates_checkboxgroup = gr.CheckboxGroup(choices=[], label="📋 候補サイト（追加するものを選択）", visible=False)
                    ai_candidates_data = gr.State([])
                    with gr.Row(visible=False) as ai_add_row:
                        ai_add_to_group_dropdown = gr.Dropdown(choices=[("グループなし", "")], label="追加先グループ", scale=2, allow_custom_value=True)
                        ai_add_button = gr.Button("✅ 選択したサイトを追加", variant="primary", scale=1)

        with gr.Accordion("🔬 リサーチ・テーマ（継続調査・このルーム）", open=False):
            gr.Markdown(
                "「欲しい情報のテーマ」を登録すると、ペルソナが定期的に自動で検索・巡回し、"
                "継続研究スレッドへ重複を避けて追記していきます。URLでなく**関心の言葉**でOKです。"
                "登録したテーマは設定した頻度・実行時刻で自動実行され、完了するとペルソナが結果を研究ノートにまとめます。"
            )
            research_sub_refresh_button = gr.Button("🔄 一覧を更新", variant="secondary")
            with gr.Row():
                research_sub_topic_input = gr.Textbox(label="テーマ", placeholder="例: 長期記憶のための知識", scale=3)
                research_sub_focus_input = gr.Textbox(label="特に知りたい点（任意）", placeholder="例: RAG・記憶圧縮・長期文脈", scale=3)
            with gr.Row():
                research_sub_frequency_dropdown = gr.Dropdown(
                    choices=[(v, k) for k, v in constants.RESEARCH_SUBSCRIPTION_FREQUENCY_OPTIONS.items()],
                    value=constants.RESEARCH_SUBSCRIPTION_DEFAULT_FREQUENCY, label="頻度", scale=1)
                research_sub_depth_dropdown = gr.Dropdown(
                    choices=[(v, k) for k, v in constants.RESEARCH_SUBSCRIPTION_DEPTH_OPTIONS.items()],
                    value=constants.RESEARCH_SUBSCRIPTION_DEFAULT_DEPTH, label="深さ", scale=1)
                research_sub_runtime_input = gr.Dropdown(
                    choices=[f"{i:02d}:00" for i in range(24)],
                    value=constants.RESEARCH_SUBSCRIPTION_DEFAULT_RUN_TIME, label="実行時刻", scale=1, allow_custom_value=True)
            with gr.Row():
                research_sub_seed_urls_input = gr.Textbox(label="種URL（任意・カンマ区切り）", placeholder="必ず見たいサイトがあれば", scale=3)
                research_sub_import_watchlist_button = gr.Button("📥 ウォッチリストURLを取り込む", variant="secondary", scale=1)
            with gr.Row():
                research_sub_add_button = gr.Button("➕ テーマを追加/更新", variant="primary", scale=1)
            research_sub_status = gr.Textbox(label="ステータス", interactive=False, max_lines=2)
            research_sub_dataframe = gr.Dataframe(
                headers=["ID", "テーマ", "特に知りたい点", "頻度", "深さ", "有効", "最終実行"],
                datatype=["str", "str", "str", "str", "str", "bool", "str"],
                interactive=False, wrap=True, row_count=(3, "dynamic"), column_count=7,
            )
            with gr.Row():
                research_sub_selected_id = gr.Textbox(label="選択中のID", visible=False)
                research_sub_run_now_button = gr.Button("🔬 今すぐ調べる", variant="primary", scale=1)
                research_sub_toggle_button = gr.Button("⏯️ 有効/無効を切替", variant="secondary", scale=1)
                research_sub_delete_button = gr.Button("🗑️ 削除", variant="stop", scale=1)
            research_sub_preview = gr.Textbox(
                label="このテーマの研究ノート（最新部分のプレビュー）",
                interactive=False, lines=8, max_lines=16,
                placeholder="一覧でテーマを選ぶと、これまでの調査の蓄積（最新部分）が表示されます")
            with gr.Row():
                research_sub_daily_cap_input = gr.Number(
                    label="1日あたりの自動リサーチ上限（全テーマ合計・全ルーム共通の既定）",
                    value=ui_handlers.handle_research_daily_cap_load(),
                    precision=0, minimum=0, maximum=50, scale=2)
                research_sub_daily_cap_save_button = gr.Button("💾 上限を保存", variant="secondary", scale=1)

    return {
        "room_enable_autonomous_checkbox": room_enable_autonomous_checkbox,
        "room_autonomous_inactivity_slider": room_autonomous_inactivity_slider,
        "room_autonomous_inactivity_preset": room_autonomous_inactivity_preset,
        "room_allow_schedule_tool_checkbox": room_allow_schedule_tool_checkbox,
        "room_schedule_cooldown_slider": room_schedule_cooldown_slider,
        "room_autonomous_guidelines_textbox": room_autonomous_guidelines_textbox,
        "room_quiet_hours_start": room_quiet_hours_start,
        "room_quiet_hours_end": room_quiet_hours_end,
        "watchlist_refresh_button": watchlist_refresh_button,
        "watchlist_url_input": watchlist_url_input,
        "watchlist_name_input": watchlist_name_input,
        "watchlist_interval_dropdown": watchlist_interval_dropdown,
        "watchlist_daily_time_row": watchlist_daily_time_row,
        "watchlist_daily_time": watchlist_daily_time,
        "watchlist_add_button": watchlist_add_button,
        "watchlist_check_button": watchlist_check_button,
        "watchlist_status": watchlist_status,
        "watchlist_dataframe": watchlist_dataframe,
        "watchlist_selected_id": watchlist_selected_id,
        "watchlist_move_group_dropdown": watchlist_move_group_dropdown,
        "watchlist_move_button": watchlist_move_button,
        "watchlist_delete_button": watchlist_delete_button,
        "group_name_input": group_name_input,
        "group_description_input": group_description_input,
        "group_interval_dropdown": group_interval_dropdown,
        "group_daily_time": group_daily_time,
        "group_create_button": group_create_button,
        "group_status": group_status,
        "group_dataframe": group_dataframe,
        "group_selected_id": group_selected_id,
        "group_new_interval_dropdown": group_new_interval_dropdown,
        "group_new_daily_time": group_new_daily_time,
        "group_update_interval_button": group_update_interval_button,
        "group_delete_button": group_delete_button,
        "ai_genre_input": ai_genre_input,
        "ai_generate_button": ai_generate_button,
        "ai_generate_status": ai_generate_status,
        "ai_candidates_checkboxgroup": ai_candidates_checkboxgroup,
        "ai_candidates_data": ai_candidates_data,
        "ai_add_row": ai_add_row,
        "ai_add_to_group_dropdown": ai_add_to_group_dropdown,
        "ai_add_button": ai_add_button,
        "research_sub_refresh_button": research_sub_refresh_button,
        "research_sub_topic_input": research_sub_topic_input,
        "research_sub_focus_input": research_sub_focus_input,
        "research_sub_frequency_dropdown": research_sub_frequency_dropdown,
        "research_sub_depth_dropdown": research_sub_depth_dropdown,
        "research_sub_runtime_input": research_sub_runtime_input,
        "research_sub_seed_urls_input": research_sub_seed_urls_input,
        "research_sub_import_watchlist_button": research_sub_import_watchlist_button,
        "research_sub_add_button": research_sub_add_button,
        "research_sub_status": research_sub_status,
        "research_sub_dataframe": research_sub_dataframe,
        "research_sub_selected_id": research_sub_selected_id,
        "research_sub_run_now_button": research_sub_run_now_button,
        "research_sub_toggle_button": research_sub_toggle_button,
        "research_sub_delete_button": research_sub_delete_button,
        "research_sub_preview": research_sub_preview,
        "research_sub_daily_cap_input": research_sub_daily_cap_input,
        "research_sub_daily_cap_save_button": research_sub_daily_cap_save_button,
    }
