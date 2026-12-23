"""記憶・ノートのレイアウト。"""

import gradio as gr

import constants
from emotion_ui import build_emotion_panel


def build_memory_notes_tab() -> dict:
    """記憶・ノートを構築し、本体のイベント配線で使う部品を返す。"""
    with gr.TabItem("記憶・ノート", id="memory_notes", key="top_tab_memory_notes"):
        gr.Markdown("## 記憶・ノート\nルームの根幹をなす記憶ファイルとノートを、ここで直接編集できます。")
        with gr.Tabs():
            with gr.TabItem("記憶"):
                # 本文と同じ応答で読込元を更新する。軽量起動では未読込のまま保持する。
                system_prompt_editor_room = gr.State(None)
                core_memory_editor_room = gr.State(None)
                gr.Markdown("編集対象は左のルーム選択で確認してください。新規作成後は対象ルームを選び直してから編集します。")
                # --- システムプロンプト (Accordion) ---
                with gr.Accordion("📜 システムプロンプト (ペルソナ設定)", open=False) as system_prompt_accordion:
                    reload_prompt_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                    gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
                    system_prompt_editor = gr.Textbox(label="SystemPrompt.txt", interactive=True, elem_id="system_prompt_editor", lines=15, autoscroll=True)
                    with gr.Row():
                        save_prompt_button = gr.Button("保存", variant="secondary")

                # --- コアメモリ (Accordion) ---
                with gr.Accordion("💎 コアメモリ (自己同一性の核)", open=False) as core_memory_accordion:
                    reload_core_memory_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                    gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
                    core_memory_editor = gr.Textbox(
                        label="core_memory.txt - AIの自己同一性の核",
                        interactive=True,
                        elem_id="core_memory_editor_code",
                        lines=15,
                        autoscroll=True
                    )
                    with gr.Row():
                        save_core_memory_button = gr.Button("保存", variant="secondary")

                # --- Purpose Profile ---
                with gr.Accordion("🎯 Purpose Profile (目的意識)", open=False):
                    gr.Markdown("ペルソナの長期関心、現在の関心、避けたい行動、変更提案を管理します。")
                    with gr.Row():
                        init_purpose_profile_button = gr.Button("🔄 読み込む", variant="primary")
                        reload_purpose_profile_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                    gr.Markdown("<small>※ 最新の状態に更新すると、編集中の未保存内容は失われます。</small>")
                    purpose_profile_editor = gr.Textbox(
                        label="purpose_profile.json",
                        interactive=True,
                        lines=18,
                        max_lines=35,
                        autoscroll=True,
                        elem_id="purpose_profile_editor"
                    )
                    with gr.Row():
                        save_purpose_profile_button = gr.Button("保存", variant="secondary")
                    with gr.Row():
                        purpose_proposal_id_input = gr.Textbox(
                            label="承認/破棄する proposal_id",
                            interactive=True,
                            scale=3
                        )
                        approve_purpose_change_button = gr.Button("提案を承認", variant="secondary", scale=1)
                        discard_purpose_change_button = gr.Button("提案を破棄", variant="secondary", scale=1)
                    purpose_profile_status = gr.Markdown("未読み込み")

                # --- 永続記憶・属性 (Identity) ---
                with gr.Accordion("🪪 永続記憶・属性 (Identity)", open=False) as identity_accordion:
                    gr.Markdown("ペルソナの基本的な属性、ユーザーのプロフィール、世界観の不変的な設定など。")
                    reload_identity_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                    gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
                    identity_editor = gr.Textbox(
                        label="memory_identity.txt",
                        interactive=True,
                        lines=15,
                        max_lines=30,
                        autoscroll=True,
                        elem_id="identity_editor"
                    )
                    with gr.Row():
                        save_identity_button = gr.Button("保存", variant="secondary")
                        reflect_identity_to_core_button = gr.Button("コアメモリに反映", variant="secondary")
                    with gr.Accordion("ペルソナからの編集提案", open=False):
                        identity_edit_request_id_state = gr.State("")
                        refresh_identity_edit_requests_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                        identity_edit_requests_df = gr.Dataframe(
                            headers=["ID", "時刻", "状態", "提案内容"],
                            datatype=["str", "str", "str", "str"],
                            label="承認待ちの提案",
                            interactive=False,
                            wrap=True,
                        )
                        identity_edit_proposal_text = gr.Textbox(
                            label="提案内容",
                            interactive=False,
                            lines=5,
                            max_lines=12,
                            autoscroll=True,
                        )
                        identity_edit_request_detail = gr.Markdown("※ 提案が選択されていません")
                        identity_edit_reject_reason = gr.Textbox(
                            label="却下理由（任意）",
                            interactive=True,
                            lines=2,
                            placeholder="ペルソナへ伝える理由があれば入力してください",
                        )
                        with gr.Row():
                            approve_identity_edit_request_button = gr.Button("承認して反映", variant="primary")
                            reject_identity_edit_request_button = gr.Button("却下", variant="stop")

                # --- 主観的記憶（日記） (Diary) ---
                with gr.Accordion("📝 主観的記憶（日記）", open=False) as memory_main_accordion:
                    gr.Markdown("ペルソナの主観的な記録です。感情、思考、重要な出来事を書き留めます。")
                    with gr.Row():
                        refresh_diary_button = gr.Button("🔄 読み込む", variant="primary")
                        show_latest_diary_button = gr.Button("📄 最新を表示", variant="secondary")
                        core_memory_update_button = gr.Button("コアメモリを更新", variant="secondary")

                    with gr.Row():
                        diary_year_filter = gr.Dropdown(label="年で絞り込む", choices=["すべて"], value="すべて", scale=1, allow_custom_value=True)
                        diary_month_filter = gr.Dropdown(label="月で絞り込む", choices=["すべて"], value="すべて", scale=1, allow_custom_value=True)

                    with gr.Row():
                        with gr.Column(scale=1):
                            diary_entry_dropdown = gr.Dropdown(
                                label="エントリを選択",
                                choices=[],
                                interactive=True,
                                info="最新のエントリが上に表示されます", allow_custom_value=True)
                        with gr.Column(scale=2):
                            reload_memory_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                            gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
                            memory_txt_editor = gr.Textbox(
                                label="エントリの内容",
                                interactive=True,
                                elem_id="memory_txt_editor_code",
                                lines=15,
                                max_lines=20,
                                placeholder="エントリを選択するか、「RAW編集」で直接編集してください"
                            )

                    with gr.Row():
                        save_memory_button = gr.Button("選択エントリを保存", variant="secondary")

                    with gr.Accordion("📝 RAW編集（全文）", open=False):
                        reload_diary_raw_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                        gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
                        diary_raw_editor = gr.Textbox(
                            label="memory_diary.txt 全文",
                            interactive=True,
                            lines=15,
                            max_lines=25,
                            autoscroll=True,
                            elem_id="diary_raw_editor",
                            placeholder="ファイル全体を直接編集できます"
                        )
                        with gr.Row():
                            save_diary_raw_button = gr.Button("RAW全文を保存", variant="primary")

                    # --- 古い日記のアーカイブ ---
                    with gr.Accordion("📦 古い日記をアーカイブする", open=False) as memory_archive_accordion:
                        gr.Markdown(
                            "指定した日付**まで**の日記を要約し、別ファイルに保存して、このメインファイルから削除します。\n"
                            "**⚠️注意:** この操作は`memory_diary.txt`を直接変更します（処理前にバックアップは作成されます）。"
                        )
                        archive_date_dropdown = gr.Dropdown(label="この日付までをアーカイブ", interactive=True, allow_custom_value=True)

                        archive_confirm_state = gr.Textbox(visible=False) # 確認ダイアログ用
                        archive_memory_button = gr.Button("アーカイブを実行", variant="stop")

                # --- [Phase 14] エピソード記憶閲覧 ---
                with gr.Accordion("📚 エピソード記憶（中期記憶）の管理", open=False):
                    episodic_memory_info_display = gr.Markdown("昨日までの会話ログを日ごとに要約し、中期記憶として保存します。\n**最新の記憶:** (未取得)")
                    with gr.Row():
                        refresh_episodic_button = gr.Button("🔄 読み込む", variant="primary")
                        show_latest_episodic_button = gr.Button("📄 最新を表示", variant="secondary")

                    with gr.Row():
                        episodic_year_filter = gr.Dropdown(label="年で絞り込む", choices=["すべて"], value="すべて", scale=1, allow_custom_value=True)
                        episodic_month_filter = gr.Dropdown(label="月で絞り込む", choices=["すべて"], value="すべて", scale=1, allow_custom_value=True)

                    with gr.Row():
                        with gr.Column(scale=1):
                            episodic_date_dropdown = gr.Dropdown(
                                label="閲覧するエピソードの日付を選択",
                                choices=[],
                                interactive=True,
                                info="最新のエピソードが上に表示されます。", allow_custom_value=True)
                        with gr.Column(scale=2):
                            episodic_detail_text = gr.Textbox(
                                label="エピソードの内容",
                                lines=15,
                                interactive=False,
                                autoscroll=False,
                                placeholder="日付を選択すると、ここに詳細が表示されます。"
                            )

                # --- 夢日記 ---
                with gr.Accordion("🌙 夢日記 (Dream Journal)", open=False):
                    gr.Markdown("AIが通知禁止時間帯（寝ている間）に見た夢の記録です。\n過去の記憶と直近の出来事を照らし合わせ、AIが得た「洞察」や「深層心理」を閲覧できます。")
                    with gr.Row():
                        refresh_dream_button = gr.Button("🔄 読み込む", variant="primary")
                        show_latest_dream_button = gr.Button("📄 最新を表示", variant="secondary")

                    with gr.Row():
                        dream_year_filter = gr.Dropdown(label="年で絞り込む", choices=["すべて"], value="すべて", scale=1, allow_custom_value=True)
                        dream_month_filter = gr.Dropdown(label="月で絞り込む", choices=["すべて"], value="すべて", scale=1, allow_custom_value=True)

                    with gr.Row():
                        with gr.Column(scale=1):
                            dream_date_dropdown = gr.Dropdown(
                                label="閲覧する日記の日付を選択",
                                choices=[],
                                interactive=True,
                                info="最新の日記が上に表示されます。", allow_custom_value=True)
                        with gr.Column(scale=2):
                            dream_detail_text = gr.Textbox(
                                label="夢の詳細・深層心理",
                                lines=15,
                                interactive=False,
                                placeholder="日付を選択すると、ここに詳細が表示されます。"
                            )

                # --- 📌 エンティティ記憶 (Entity Memory) ---
                with gr.Accordion("📌 エンティティ記憶 (Entity Memory)", open=False):
                    with gr.Accordion("使い方", open=False):
                        gr.Markdown(
                            "会話から抽出された重要な物事や人物（エンティティ）に関する詳細な記録です。\n\n"
                            "**基本の流れ**\n"
                            "1. 「エンティティ一覧を読み込む」で現在の記憶を表示する\n"
                            "2. 左でエンティティを選び、中央の本文を編集して保存する\n"
                            "3. 似た記憶が増えたら、休眠・復帰・統合で整理する\n"
                            "4. 右側の `index` で状態や利用回数を確認する\n\n"
                            "**自動整理**\n"
                            "- 睡眠時記憶整理で自動更新される\n"
                            "- 週次以上の省察では全件メンテナンスが走る\n"
                            "- `merge_candidates` は自動統合せず、確認用に残る"
                        )
                    refresh_entity_button = gr.Button("🔄 読み込む", variant="primary")

                    with gr.Row():
                        with gr.Column(scale=1):
                            entity_dropdown = gr.Dropdown(
                                label="エンティティを選択",
                                choices=[],
                                interactive=True,
                                info="自動・手動で作成されたエンティティが一覧表示されます。", allow_custom_value=False)
                            with gr.Row():
                                save_entity_button = gr.Button("変更を保存", variant="secondary")
                                delete_entity_button = gr.Button("削除", variant="stop")
                            with gr.Row():
                                dormant_entity_button = gr.Button("休眠にする", variant="secondary")
                                restore_entity_button = gr.Button("復帰する", variant="secondary")
                        with gr.Column(scale=2):
                            entity_content_editor = gr.Textbox(
                                label="記録内容 (.md)",
                                lines=15,
                                max_lines=30,
                                interactive=True,
                                elem_id="entity_content_editor",
                                placeholder="エンティティを選択すると、ここに内容が表示されます。直接編集して保存することも可能です。"
                            )
                            merge_target_entity_dropdown = gr.Dropdown(
                                label="統合先エンティティ名",
                                choices=[],
                                interactive=True,
                                allow_custom_value=False,
                                info="左で選んだ記憶を、候補から選んだ相手へ統合します。"
                            )
                            with gr.Row():
                                merge_entity_button = gr.Button("選択中を統合", variant="secondary")
                    with gr.Accordion("🔀 マージ候補レビュー", open=False):
                        entity_merge_candidate_status = gr.Markdown("候補はまだ読み込まれていません。")
                        entity_merge_candidate_load_button = gr.Button("🔄 読み込む", variant="secondary")
                        entity_merge_candidate_df = gr.Dataframe(
                            headers=["残す側名", "統合される側名", "類似度", "記録日"],
                            datatype=["str", "str", "number", "str"],
                            row_count=(5, "dynamic"),
                            column_count=4,
                            interactive=False,
                            wrap=True,
                        )
                        entity_merge_candidate_dropdown = gr.Dropdown(
                            label="レビューする候補",
                            choices=[],
                            value=None,
                            interactive=True,
                            allow_custom_value=False,
                        )
                        entity_merge_candidate_note = gr.Markdown("候補を選択するとマージ方向を表示します。")
                        with gr.Row():
                            entity_merge_keep_preview = gr.Textbox(
                                label="残す側の本文",
                                lines=12,
                                max_lines=20,
                                interactive=False,
                                autoscroll=True,
                            )
                            entity_merge_source_preview = gr.Textbox(
                                label="統合される側の本文",
                                lines=12,
                                max_lines=20,
                                interactive=False,
                                autoscroll=True,
                            )
                        with gr.Row():
                            entity_merge_approve_button = gr.Button("✅ 統合する", variant="primary")
                            entity_merge_dismiss_button = gr.Button("❌ 候補から外す", variant="stop")
                    with gr.Row():
                        with gr.Column(scale=1):
                            entity_metadata_editor = gr.Textbox(
                                label="選択中エンティティのメタデータ",
                                lines=10,
                                max_lines=20,
                                interactive=False,
                                placeholder="選択中のエンティティの状態がここに表示されます。"
                            )
                        with gr.Column(scale=1):
                            entity_index_viewer = gr.Textbox(
                                label="エンティティ index (_index.json)",
                                lines=10,
                                max_lines=20,
                                interactive=False,
                                placeholder="index の全体がここに表示されます。"
                            )
                    with gr.Row():
                        show_entity_index_button = gr.Button("index を表示", variant="secondary")

                # --- 🎯 目標 (Goals) ---
                with gr.Accordion("🎯 目標 (Goals)", open=False):
                    gr.Markdown("ペルソナが睡眠時省察で自発的に立てた目標です。短期目標と長期目標を確認できます。")
                    refresh_goals_button = gr.Button("🔄 読み込む", variant="primary")

                    with gr.Row():
                        with gr.Column(scale=1):
                            gr.Markdown("#### 短期目標")
                            short_term_goals_display = gr.Textbox(
                                label="",
                                lines=5,
                                max_lines=10,
                                interactive=False,
                                placeholder="目標を読み込むと表示されます"
                            )
                        with gr.Column(scale=1):
                            gr.Markdown("#### 長期目標")
                            long_term_goals_display = gr.Textbox(
                                label="",
                                lines=5,
                                max_lines=10,
                                interactive=False,
                                placeholder="目標を読み込むと表示されます"
                            )

                    with gr.Row():
                        goals_meta_display = gr.Textbox(
                            label="省察メタデータ",
                            lines=2,
                            interactive=False,
                            placeholder="最終省察レベル、週次/月次省察の日付が表示されます"
                        )

                # --- 🧠 自己意識 (Self-Awareness) ---
                with gr.Accordion("🧠 自己意識 (Self-Awareness)", open=False):
                    gr.Markdown("ペルソナの内発的な動機と、気になっている話題を確認できます。")
                    refresh_internal_state_button = gr.Button("🔄 読み込む", variant="primary")

                    gr.Markdown("#### 📊 現在の動機レベル")
                    with gr.Row():
                        with gr.Column(scale=1):
                            boredom_level_display = gr.Slider(
                                label="退屈 (Boredom)", minimum=0, maximum=1, value=0,
                                interactive=False, info="無操作時間に比例"
                            )
                            curiosity_level_display = gr.Slider(
                                label="好奇心 (Curiosity)", minimum=0, maximum=1, value=0,
                                interactive=False, info="未解決の問いに比例"
                            )
                        with gr.Column(scale=1):
                            goal_achievement_level_display = gr.Slider(
                                label="目標達成欲 (Goal Drive)", minimum=0, maximum=1, value=0,
                                interactive=False, info="アクティブな目標に比例"
                            )
                            devotion_level_display = gr.Slider(
                                label="関係への思い (Relatedness)", minimum=0, maximum=1, value=0,
                                interactive=False, info="本人が記録した関係の気がかり・望みに基づく"
                            )

                    dominant_drive_display = gr.Textbox(
                        label="現在の最強動機",
                        lines=3,
                        interactive=False,
                        placeholder="読み込むと表示されます"
                    )

                    gr.Markdown("#### ❓ 未解決の問い（好奇心の源泉）")
                    gr.Markdown("行を選択してから操作ボタンをクリックしてください。", elem_id="open_questions_hint")
                    open_questions_display = gr.Dataframe(
                        headers=["話題", "背景・文脈", "優先度", "尋ねた日時"],
                        datatype=["str", "str", "number", "str"],
                        row_count=(3, "dynamic"),
                        column_count=4,
                        interactive=True,  # 選択可能に
                        wrap=True
                    )
                    selected_question_topics_state = gr.State([])  # 選択された話題リスト

                    with gr.Row():
                        resolve_selected_questions_button = gr.Button("✅ 選択を解決済みに", variant="secondary")
                        delete_selected_questions_button = gr.Button("🗑️ 選択を削除", variant="stop")
                        clear_open_questions_button = gr.Button("🗑️ 全てクリア", variant="stop")

                    open_questions_status = gr.Markdown("---")

                    emotion_panel = build_emotion_panel()

                    gr.Markdown("#### 📈 感情モニタリング")
                    gr.Markdown("このグラフは各応答の感情タグの履歴です。上の持続中の感情一覧とは別に記録します。")
                    # [Gradio 6] 起動互換性のため width, interactive を削除。デフォルトサイズを使用。
                    user_emotion_history_plot = gr.ScatterPlot(
                        x="timestamp",
                        y="intensity",
                        color="emotion",
                        title="ペルソナ感情の推移",
                        tooltip=["timestamp", "emotion", "intensity"],
                        height=250
                    )

                    internal_state_last_update = gr.Markdown("最終更新: ---")

                with gr.Accordion("💫 睡眠時記憶整理 (Sleep Consolidation)", open=False):

                    gr.Markdown(
                        "**発生条件:** 自律行動が有効で、通知禁止時間帯（デフォルト: 0:00〜7:00）に無操作時間を超過すると、AIは「眠り」に入り夢日記を作成します。\n\n"
                        "夢日記を作成する際に、以下の処理も連続して実行します。（チェックを変更すると即座に保存されます）"
                    )
                    sleep_consolidation_episodic_cb = gr.Checkbox(
                        label="エピソード記憶を作成・更新する",
                        value=True,
                        interactive=True
                    )
                    sleep_consolidation_memory_index_cb = gr.Checkbox(
                        label="記憶の索引を更新する",
                        value=True,
                        interactive=True
                    )
                    sleep_consolidation_current_log_cb = gr.Checkbox(
                        label="現行ログの索引を更新する（時間がかかります）",
                        value=False,  # デフォルトOFF（時間がかかるため）
                        interactive=True
                    )
                    sleep_consolidation_entity_memory_cb = gr.Checkbox(
                        label="エンティティ記憶を更新する",
                        value=True,
                        interactive=True,
                        info="会話から重要な対象（人物・事物）の情報を整理"
                    )
                    # Parameters moved to Maintenance Accordion
                    sleep_consolidation_compress_cb = gr.Checkbox(
                        label="📦 古い記憶を圧縮する",
                        value=False,  # デフォルトOFF（破壊的操作のため）
                        interactive=True,
                        info="3日以上前のエピソード記憶を週単位に統合"
                    )
                    sleep_consolidation_extract_questions_cb = gr.Checkbox(
                        label="❓ 未解決の問いを抽出する",
                        value=True,  # デフォルトON
                        interactive=True,
                        info="会話から「気になること」を抽出し、好奇心の源泉として記録"
                    )


                # --- [Phase 14] 🛠️ 記憶のメンテナンス (手動実行) ---
                with gr.Accordion("🛠️ 記憶のメンテナンス (手動実行)", open=False) as maintenance_accordion:
                    gr.Markdown("大規模な記憶の更新や、データの最適化を手動で実行します。")

                    gr.Markdown("### 🌙 睡眠時記憶整理の一括実行")
                    gr.Markdown("夜間の睡眠時整理と同じ処理（夢想→エピソード→索引→圧縮）を今すぐ実行します。")
                    with gr.Row():
                        manual_sleep_maintenance_button = gr.Button("睡眠時記憶整理を今すぐ実行", variant="primary")
                        refresh_sleep_maintenance_status_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                    sleep_maintenance_status_display = gr.Textbox(
                        label="最終整理結果",
                        lines=6,
                        interactive=False,
                        placeholder="まだ記録がありません"
                    )

                    gr.Markdown("---")

                    with gr.Row():
                        with gr.Column():
                            gr.Markdown("### 📚 エピソード記憶の更新")
                            update_episodic_memory_button = gr.Button("エピソード記憶を今すぐ更新", variant="primary")
                            episodic_update_status = gr.Textbox(label="エピソード更新ステータス", interactive=False, placeholder="更新を実行すると、ここに最終処理日等が表示されます")

                        with gr.Column():
                            gr.Markdown("### 📌 エンティティ記憶 (Entity Memory) の更新")
                            with gr.Row():
                                manual_dream_button = gr.Button("エンティティ記憶を更新（睡眠時記憶整理を実行）", variant="primary")
                                manual_insight_button = gr.Button("夢日記のみ生成（高速テスト）", variant="secondary")
                            dream_status_display = gr.Textbox(label="最終実行日時", interactive=False, placeholder="まだ実行されていません")



                    gr.Markdown("---")
                    with gr.Row():
                        with gr.Column():
                            gr.Markdown("### 🔍 記憶索引 (RAG) の再構築")
                            memory_reindex_button = gr.Button("記憶の索引を更新", variant="secondary")
                            full_reindex_button = gr.Button("🗑️ 索引を初期化して再構築", variant="stop")
                            gr.Markdown("<small>⚠️ 旧preview索引は、全件再構築をしなくても登録済み文書をローカルのキーワード検索で参照できます。意味検索と索引更新を戻したい場合だけ、この操作を選んでください。旧索引を保護・検証してから作り直します。Embedding APIの利用料金と時間がかかる場合があります。会話と記憶の原本は削除しません。</small>")
                            memory_reindex_status = gr.Textbox(label="記憶索引ステータス", interactive=False)

                        with gr.Column():
                            gr.Markdown("### 🔍 現行ログの索引更新")
                            current_log_reindex_button = gr.Button("現行ログの索引を更新", variant="secondary")
                            current_log_reindex_status = gr.Textbox(label="現行ログ索引ステータス", interactive=False)

                    gr.Markdown("---")
                    gr.Markdown("### 📦 記憶の圧縮 (Archive)")
                    gr.Markdown("3日以上経過した記憶を週・月単位に圧縮し、RAGの検索効率を向上させます。")
                    compress_episodes_button = gr.Button("古い記憶を手動で圧縮する", variant="secondary")
                    compress_episodes_status = gr.Textbox(label="圧縮ステータス", interactive=False)

                    gr.Markdown("---")
                    gr.Markdown("### 🧠 内部状態のリセット")
                    gr.Markdown("動機レベル、未解決の問い、最終発火時刻をすべてリセットします。")
                    reset_internal_state_button = gr.Button("🧹 内部状態をリセット", variant="stop")
                    reset_internal_state_status = gr.Textbox(label="リセットステータス", interactive=False)



            with gr.TabItem("創作・分析ノート"):

                # --- 創作ノートアコーディオン ---
                with gr.Accordion("🎨 創作ノート", open=False):
                    creative_note_kind = gr.State("creative")
                    creative_note_edit_state = gr.State(None)
                    creative_note_raw_state = gr.State(None)
                    gr.Markdown("ペルソナの創作活動専用スペースです。詩、物語、アイデアスケッチなど。")
                    gr.Markdown(
                        f"ノートが{constants.NOTES_MAX_SIZE_BYTES // 1024}KB以上になると、次回の追記時などに過去分を別ファイルへ保存します。"
                        "記録は削除されず、この一覧から引き続き閲覧できます。"
                    )
                    creative_notes_summary = gr.Markdown(
                        "「🔄 一覧を更新」を押すと、過去分を含む記録を読み込みます。",
                        elem_id="creative_notes_summary",
                    )
                    with gr.Row():
                        refresh_creative_notes_button = gr.Button("🔄 一覧を更新", variant="primary", scale=1)
                        show_latest_creative_button = gr.Button("📄 最新", variant="secondary", scale=1)

                    with gr.Row():
                        creative_year_filter = gr.Dropdown(label="年で絞り込む", choices=["すべて"], value="すべて", scale=1, allow_custom_value=False)
                        creative_month_filter = gr.Dropdown(label="月で絞り込む", choices=["すべて"], value="すべて", scale=1, allow_custom_value=False)

                    with gr.Row():
                        with gr.Column(scale=1):
                            creative_entry_dropdown = gr.Dropdown(
                                label="記録を選択",
                                choices=[],
                                interactive=True,
                                info="過去分も含め、新しい記録から表示します", allow_custom_value=False)
                        with gr.Column(scale=2):
                            reload_creative_notes_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                            gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
                            creative_notes_editor = gr.Textbox(
                                label="記録の内容",
                                interactive=True,
                                elem_id="creative_notes_editor_code",
                                lines=15,
                                max_lines=20,
                                placeholder="一覧を更新し、記録を選択してください"
                            )

                    with gr.Row():
                        save_creative_notes_button = gr.Button("選択した記録を保存", variant="secondary")


                    with gr.Accordion("📝 ファイル単位の編集（詳細）", open=False) as creative_notes_details:
                        gr.Markdown("ファイルごとに全文を編集できます。このファイル選択は、上の記録一覧には影響しません。")
                        with gr.Row():
                            creative_notes_file_dropdown = gr.Dropdown(
                                label="編集するファイル", choices=[constants.CREATIVE_NOTES_FILENAME],
                                value=constants.CREATIVE_NOTES_FILENAME, scale=3,
                                allow_custom_value=False,
                            )
                            refresh_creative_file_list_button = gr.Button("🔄 ファイル一覧を更新", scale=1)
                        reload_creative_raw_button = gr.Button("🔄 ファイルを読み込む", variant="secondary")
                        gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
                        creative_notes_raw_editor = gr.Textbox(
                            label="ファイルの全文",
                            interactive=True,
                            lines=15,
                            max_lines=25,
                            autoscroll=True,
                            elem_id="creative_notes_raw_editor",
                            placeholder="ファイル全体を直接編集できます"
                        )
                        with gr.Row():
                            save_creative_raw_button = gr.Button("ファイル全文を保存", variant="primary")

                # --- 研究・分析ノートアコーディオン ---
                with gr.Accordion("🔬 研究・分析ノート", open=False):
                    research_note_kind = gr.State("research")
                    research_note_edit_state = gr.State(None)
                    research_note_raw_state = gr.State(None)
                    gr.Markdown("Web巡回ツールによる分析結果や洞察が蓄積されるスペースです。AIが自律的に更新します。")
                    gr.Markdown(
                        f"ノートが{constants.NOTES_MAX_SIZE_BYTES // 1024}KB以上になると、次回の追記時などに過去分を別ファイルへ保存します。"
                        "記録は削除されず、この一覧から引き続き閲覧できます。"
                    )
                    research_notes_summary = gr.Markdown(
                        "「🔄 一覧を更新」を押すと、過去分を含む記録を読み込みます。",
                        elem_id="research_notes_summary",
                    )
                    with gr.Row():
                        refresh_research_notes_button = gr.Button("🔄 一覧を更新", variant="primary", scale=1)
                        show_latest_research_button = gr.Button("📄 最新", variant="secondary", scale=1)

                    with gr.Row():
                        research_year_filter = gr.Dropdown(label="年で絞り込む", choices=["すべて"], value="すべて", scale=1, allow_custom_value=False)
                        research_month_filter = gr.Dropdown(label="月で絞り込む", choices=["すべて"], value="すべて", scale=1, allow_custom_value=False)

                    with gr.Row():
                        with gr.Column(scale=1):
                            research_entry_dropdown = gr.Dropdown(
                                label="記録を選択",
                                choices=[],
                                interactive=True,
                                info="過去分も含め、新しい記録から表示します", allow_custom_value=False)
                        with gr.Column(scale=2):
                            reload_research_notes_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                            gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
                            research_notes_editor = gr.Textbox(
                                label="記録の内容",
                                interactive=True,
                                elem_id="research_notes_editor_code",
                                lines=15,
                                max_lines=20,
                                placeholder="一覧を更新し、記録を選択してください"
                            )

                    with gr.Row():
                        save_research_notes_button = gr.Button("選択した記録を保存", variant="secondary")

                    with gr.Accordion("📝 ファイル単位の編集（詳細）", open=False) as research_notes_details:
                        gr.Markdown("ファイルごとに全文を編集できます。このファイル選択は、上の記録一覧には影響しません。")
                        with gr.Row():
                            research_notes_file_dropdown = gr.Dropdown(
                                label="編集するファイル", choices=[constants.RESEARCH_NOTES_FILENAME],
                                value=constants.RESEARCH_NOTES_FILENAME, scale=3,
                                allow_custom_value=False,
                            )
                            refresh_research_file_list_button = gr.Button("🔄 ファイル一覧を更新", scale=1)
                        reload_research_raw_button = gr.Button("🔄 ファイルを読み込む", variant="secondary")
                        gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
                        research_notes_raw_editor = gr.Textbox(
                            label="ファイルの全文",
                            interactive=True,
                            lines=15,
                            max_lines=25,
                            autoscroll=True,
                            elem_id="research_notes_raw_editor",
                            placeholder="ファイル全体を直接編集できます"
                        )
                        with gr.Row():
                            save_research_raw_button = gr.Button("ファイル全文を保存", variant="primary")

                    with gr.Accordion("🧵 Research Threads（継続研究スレッド）", open=False):
                        refresh_research_threads_button = gr.Button("🔄 一覧を更新", variant="primary")
                        with gr.Row():
                            research_thread_dropdown = gr.Dropdown(
                                label="スレッド",
                                choices=[],
                                value=None,
                                interactive=True,
                                scale=3
                            )
                        reload_research_thread_body_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                        gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
                        research_thread_body_editor = gr.Textbox(
                            label="スレッド本文",
                            interactive=True,
                            lines=16,
                            max_lines=30,
                            autoscroll=True,
                            elem_id="research_thread_body_editor"
                        )
                        with gr.Row():
                            save_research_thread_body_button = gr.Button("スレッド本文を保存", variant="secondary")
                        with gr.Accordion("index.json 編集", open=False):
                            research_threads_index_editor = gr.Textbox(
                                label="research_threads/index.json",
                                interactive=True,
                                lines=14,
                                max_lines=25,
                                autoscroll=True,
                                elem_id="research_threads_index_editor"
                            )
                            save_research_threads_index_button = gr.Button("index.jsonを保存", variant="secondary")
                        research_threads_status = gr.Markdown("未読み込み")

    return {
        "system_prompt_editor_room": system_prompt_editor_room,
        "core_memory_editor_room": core_memory_editor_room,
        "reload_prompt_button": reload_prompt_button,
        "system_prompt_editor": system_prompt_editor,
        "save_prompt_button": save_prompt_button,
        "reload_core_memory_button": reload_core_memory_button,
        "core_memory_editor": core_memory_editor,
        "save_core_memory_button": save_core_memory_button,
        "init_purpose_profile_button": init_purpose_profile_button,
        "reload_purpose_profile_button": reload_purpose_profile_button,
        "purpose_profile_editor": purpose_profile_editor,
        "save_purpose_profile_button": save_purpose_profile_button,
        "purpose_proposal_id_input": purpose_proposal_id_input,
        "approve_purpose_change_button": approve_purpose_change_button,
        "discard_purpose_change_button": discard_purpose_change_button,
        "purpose_profile_status": purpose_profile_status,
        "reload_identity_button": reload_identity_button,
        "identity_editor": identity_editor,
        "save_identity_button": save_identity_button,
        "reflect_identity_to_core_button": reflect_identity_to_core_button,
        "identity_edit_request_id_state": identity_edit_request_id_state,
        "refresh_identity_edit_requests_button": refresh_identity_edit_requests_button,
        "identity_edit_requests_df": identity_edit_requests_df,
        "identity_edit_proposal_text": identity_edit_proposal_text,
        "identity_edit_request_detail": identity_edit_request_detail,
        "identity_edit_reject_reason": identity_edit_reject_reason,
        "approve_identity_edit_request_button": approve_identity_edit_request_button,
        "reject_identity_edit_request_button": reject_identity_edit_request_button,
        "refresh_diary_button": refresh_diary_button,
        "show_latest_diary_button": show_latest_diary_button,
        "core_memory_update_button": core_memory_update_button,
        "diary_year_filter": diary_year_filter,
        "diary_month_filter": diary_month_filter,
        "diary_entry_dropdown": diary_entry_dropdown,
        "reload_memory_button": reload_memory_button,
        "memory_txt_editor": memory_txt_editor,
        "save_memory_button": save_memory_button,
        "reload_diary_raw_button": reload_diary_raw_button,
        "diary_raw_editor": diary_raw_editor,
        "save_diary_raw_button": save_diary_raw_button,
        "memory_archive_accordion": memory_archive_accordion,
        "archive_date_dropdown": archive_date_dropdown,
        "archive_confirm_state": archive_confirm_state,
        "archive_memory_button": archive_memory_button,
        "episodic_memory_info_display": episodic_memory_info_display,
        "refresh_episodic_button": refresh_episodic_button,
        "show_latest_episodic_button": show_latest_episodic_button,
        "episodic_year_filter": episodic_year_filter,
        "episodic_month_filter": episodic_month_filter,
        "episodic_date_dropdown": episodic_date_dropdown,
        "episodic_detail_text": episodic_detail_text,
        "refresh_dream_button": refresh_dream_button,
        "show_latest_dream_button": show_latest_dream_button,
        "dream_year_filter": dream_year_filter,
        "dream_month_filter": dream_month_filter,
        "dream_date_dropdown": dream_date_dropdown,
        "dream_detail_text": dream_detail_text,
        "refresh_entity_button": refresh_entity_button,
        "entity_dropdown": entity_dropdown,
        "save_entity_button": save_entity_button,
        "delete_entity_button": delete_entity_button,
        "dormant_entity_button": dormant_entity_button,
        "restore_entity_button": restore_entity_button,
        "entity_content_editor": entity_content_editor,
        "merge_target_entity_dropdown": merge_target_entity_dropdown,
        "merge_entity_button": merge_entity_button,
        "entity_merge_candidate_status": entity_merge_candidate_status,
        "entity_merge_candidate_load_button": entity_merge_candidate_load_button,
        "entity_merge_candidate_df": entity_merge_candidate_df,
        "entity_merge_candidate_dropdown": entity_merge_candidate_dropdown,
        "entity_merge_candidate_note": entity_merge_candidate_note,
        "entity_merge_keep_preview": entity_merge_keep_preview,
        "entity_merge_source_preview": entity_merge_source_preview,
        "entity_merge_approve_button": entity_merge_approve_button,
        "entity_merge_dismiss_button": entity_merge_dismiss_button,
        "entity_metadata_editor": entity_metadata_editor,
        "entity_index_viewer": entity_index_viewer,
        "show_entity_index_button": show_entity_index_button,
        "refresh_goals_button": refresh_goals_button,
        "short_term_goals_display": short_term_goals_display,
        "long_term_goals_display": long_term_goals_display,
        "goals_meta_display": goals_meta_display,
        "refresh_internal_state_button": refresh_internal_state_button,
        "boredom_level_display": boredom_level_display,
        "curiosity_level_display": curiosity_level_display,
        "goal_achievement_level_display": goal_achievement_level_display,
        "devotion_level_display": devotion_level_display,
        "dominant_drive_display": dominant_drive_display,
        "open_questions_display": open_questions_display,
        "selected_question_topics_state": selected_question_topics_state,
        "resolve_selected_questions_button": resolve_selected_questions_button,
        "delete_selected_questions_button": delete_selected_questions_button,
        "clear_open_questions_button": clear_open_questions_button,
        "open_questions_status": open_questions_status,
        "emotion_panel": emotion_panel,
        "user_emotion_history_plot": user_emotion_history_plot,
        "internal_state_last_update": internal_state_last_update,
        "sleep_consolidation_episodic_cb": sleep_consolidation_episodic_cb,
        "sleep_consolidation_memory_index_cb": sleep_consolidation_memory_index_cb,
        "sleep_consolidation_current_log_cb": sleep_consolidation_current_log_cb,
        "sleep_consolidation_entity_memory_cb": sleep_consolidation_entity_memory_cb,
        "sleep_consolidation_compress_cb": sleep_consolidation_compress_cb,
        "sleep_consolidation_extract_questions_cb": sleep_consolidation_extract_questions_cb,
        "maintenance_accordion": maintenance_accordion,
        "manual_sleep_maintenance_button": manual_sleep_maintenance_button,
        "refresh_sleep_maintenance_status_button": refresh_sleep_maintenance_status_button,
        "sleep_maintenance_status_display": sleep_maintenance_status_display,
        "update_episodic_memory_button": update_episodic_memory_button,
        "episodic_update_status": episodic_update_status,
        "manual_dream_button": manual_dream_button,
        "manual_insight_button": manual_insight_button,
        "dream_status_display": dream_status_display,
        "memory_reindex_button": memory_reindex_button,
        "full_reindex_button": full_reindex_button,
        "memory_reindex_status": memory_reindex_status,
        "current_log_reindex_button": current_log_reindex_button,
        "current_log_reindex_status": current_log_reindex_status,
        "compress_episodes_button": compress_episodes_button,
        "compress_episodes_status": compress_episodes_status,
        "reset_internal_state_button": reset_internal_state_button,
        "reset_internal_state_status": reset_internal_state_status,
        "creative_note_kind": creative_note_kind,
        "creative_note_edit_state": creative_note_edit_state,
        "creative_note_raw_state": creative_note_raw_state,
        "creative_notes_summary": creative_notes_summary,
        "refresh_creative_notes_button": refresh_creative_notes_button,
        "show_latest_creative_button": show_latest_creative_button,
        "creative_year_filter": creative_year_filter,
        "creative_month_filter": creative_month_filter,
        "creative_entry_dropdown": creative_entry_dropdown,
        "reload_creative_notes_button": reload_creative_notes_button,
        "creative_notes_editor": creative_notes_editor,
        "save_creative_notes_button": save_creative_notes_button,
        "creative_notes_details": creative_notes_details,
        "creative_notes_file_dropdown": creative_notes_file_dropdown,
        "refresh_creative_file_list_button": refresh_creative_file_list_button,
        "reload_creative_raw_button": reload_creative_raw_button,
        "creative_notes_raw_editor": creative_notes_raw_editor,
        "save_creative_raw_button": save_creative_raw_button,
        "research_note_kind": research_note_kind,
        "research_note_edit_state": research_note_edit_state,
        "research_note_raw_state": research_note_raw_state,
        "research_notes_summary": research_notes_summary,
        "refresh_research_notes_button": refresh_research_notes_button,
        "show_latest_research_button": show_latest_research_button,
        "research_year_filter": research_year_filter,
        "research_month_filter": research_month_filter,
        "research_entry_dropdown": research_entry_dropdown,
        "reload_research_notes_button": reload_research_notes_button,
        "research_notes_editor": research_notes_editor,
        "save_research_notes_button": save_research_notes_button,
        "research_notes_details": research_notes_details,
        "research_notes_file_dropdown": research_notes_file_dropdown,
        "refresh_research_file_list_button": refresh_research_file_list_button,
        "reload_research_raw_button": reload_research_raw_button,
        "research_notes_raw_editor": research_notes_raw_editor,
        "save_research_raw_button": save_research_raw_button,
        "refresh_research_threads_button": refresh_research_threads_button,
        "research_thread_dropdown": research_thread_dropdown,
        "reload_research_thread_body_button": reload_research_thread_body_button,
        "research_thread_body_editor": research_thread_body_editor,
        "save_research_thread_body_button": save_research_thread_body_button,
        "research_threads_index_editor": research_threads_index_editor,
        "save_research_threads_index_button": save_research_threads_index_button,
        "research_threads_status": research_threads_status,
    }
