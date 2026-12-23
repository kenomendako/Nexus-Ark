"""ログ管理とコンテキスト管理のレイアウト。"""

import gradio as gr
import ui_handlers

def build_chat_management_tabs(effective_initial_room) -> dict:
    """ログ管理とコンテキスト管理を構築し、本体の配線で使う部品を返す。"""
    with gr.TabItem("📝 ログ管理") as chat_log_management_tab:
        gr.Markdown(
            "過去の会話ログの閲覧・編集・検索ができます。\n\n"
            "> **⚠️ 注意:** 保存前に自動バックアップが作成されますが、書式（## USER: 等）を崩すと表示が壊れる可能性があります。"
        )
        with gr.Row():
            chat_log_month_dropdown = gr.Dropdown(
                choices=["最新"],
                value="最新",
                label="表示する月を選択",
                interactive=True,
                scale=2, allow_custom_value=True)
            refresh_chat_log_months_button = gr.Button("🔄 一覧を更新", scale=1)

        with gr.Row():
            chat_log_search_textbox = gr.Textbox(
                label="ログ内をキーワード検索",
                placeholder="検索したい単語を入力（空欄で検索すると全件表示）",
                scale=3
            )
            chat_log_search_button = gr.Button("🔍 検索", variant="secondary", scale=1)

        with gr.Tabs():
            with gr.TabItem("📄 RAWエディタ"):
                reload_chat_log_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
                chat_log_raw_editor = gr.Code(
                    label="ログの内容 (Markdown形式)",
                    language="markdown",
                    interactive=True,
                    lines=25,
                    elem_id="chat_log_raw_editor"
                )
                with gr.Row():
                    save_chat_log_button = gr.Button("💾 編集内容を保存", variant="primary")
                gr.Markdown("<small>内容をすべて消して保存すると、選択中の月の会話ログを空にします。保存前の内容はバックアップされます。</small>")

            with gr.TabItem("💬 チャット形式プレビュー") as chat_log_preview_tab:
                chat_log_preview_chatbot = gr.Chatbot(
                    label="ログのプレビュー (閲覧専用)",
                    elem_id="chat_log_preview_chatbot",
                    height=600,
                    latex_delimiters=[],
                    preserved_by_key=[],
                )

        with gr.Accordion("💾 バックアップ & 復元", open=False):
            gr.Markdown(
                "会話ログのバックアップの作成と、過去のバックアップからの復元ができます。\n"
                "ルーム切替時・起動時・一定時間ごとにも自動でバックアップされます。"
            )
            refresh_backup_list_button = gr.Button("🔄 一覧を更新", variant="secondary")
            restore_backup_dropdown = gr.Dropdown(
                label="復元するバックアップを選択",
                choices=[],
                interactive=True,
                info="選択したバックアップの時点に会話ログを巻き戻します。現在のログは自動でバックアップされます。"
            )
            with gr.Row():
                manual_backup_button = gr.Button("📸 今すぐバックアップ", variant="secondary")
                restore_backup_button = gr.Button("⏪ 復元する", variant="stop")
            backup_status_markdown = gr.Markdown("")

    with gr.TabItem("📌 コンテキスト管理"):
        gr.Markdown("## コンテキスト管理\n現在の会話に直接影響を与える一時的な情報（添付ファイル、ワーキングメモリ、共有メモ）を管理します。")

        with gr.Accordion("📎 添付ファイルの管理", open=False) as attachment_tab:
            gr.Markdown(
                "過去にチャットに添付したファイルの一覧です。\n"
                "リストを選択して「アクティブ」にすることで、毎回の送信に自動で含められます。\n"
                "**⚠️注意:** ここでファイルを削除すると、チャット履歴の画像表示なども含めて参照が失われます。"
            )
            refresh_attachments_button = gr.Button("🔄 一覧を更新", variant="secondary")
            active_attachments_display = gr.Markdown("現在アクティブな添付ファイルはありません。")

            attachments_df = gr.Dataframe(
                headers=["ファイル名", "種類", "サイズ(KB)", "添付日時"],
                datatype=["str", "str", "str", "str"],
                row_count=(5, "dynamic"),
                column_count=4,
                interactive=True,  # 行選択を有効にする
                wrap=True
            )
            with gr.Row():
                open_attachments_folder_button = gr.Button("📂 添付ファイルフォルダを開く", variant="secondary")
                delete_attachment_button = gr.Button("選択したファイルを削除", variant="stop")

        with gr.Accordion("🧠 ワーキングメモリ (動的コンテキスト)", open=False):
            gr.Markdown("ペルソナの現在の状態、プラン、話題ごとのコンテキストが保持されるスペースです。")

            (
                _initial_wm_cleanup_visible,
                _initial_wm_cleanup_message,
                _initial_wm_cleanup_fingerprint,
            ) = ui_handlers.get_working_memory_cleanup_notice(
                effective_initial_room
            )
            working_memory_cleanup_notice_state = gr.State(
                _initial_wm_cleanup_fingerprint
            )
            with gr.Group(
                visible=_initial_wm_cleanup_visible
            ) as working_memory_cleanup_notice_group:
                working_memory_cleanup_notice = gr.Markdown(
                    _initial_wm_cleanup_message
                )
                with gr.Row():
                    working_memory_start_fresh_button = gr.Button(
                        "新しい作業メモを開始",
                        variant="primary",
                    )
                    working_memory_keep_current_button = gr.Button(
                        "そのまま使う",
                        variant="secondary",
                    )

            active_working_memory_status = gr.Markdown("現在使用中のスロットを確認中...", label="アクティブスロット")
            with gr.Row():
                working_memory_slot_dropdown = gr.Dropdown(
                    label="表示/編集する話題（スロット）",
                    choices=[],
                    allow_custom_value=True,
                    interactive=True,
                    scale=3
                )
                working_memory_new_slot_button = gr.Button("新規話題の作成", variant="secondary", scale=1)
            with gr.Row():
                reload_working_memory_button = gr.Button("🔄 読み込む", variant="secondary")

            working_memory_editor = gr.Textbox(
                label="ワーキングメモリの内容",
                interactive=True,
                elem_id="working_memory_editor_code",
                lines=15,
                max_lines=30,
                autoscroll=True,
                placeholder="ワーキングメモリは空です"
            )
            working_memory_edit_state = gr.State(
                {"room_name": "", "slot_name": "", "content_version": 0}
            )
            with gr.Row():
                save_working_memory_button = gr.Button("保存", variant="primary")
            with gr.Accordion("スロットメタデータ", open=False):
                reload_working_memory_metadata_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
                working_memory_metadata_editor = gr.Textbox(
                    label="working_memories/_metadata.json",
                    interactive=True,
                    lines=10,
                    max_lines=20,
                    autoscroll=True
                )
                with gr.Row():
                    save_working_memory_metadata_button = gr.Button("メタデータ保存", variant="secondary")
                working_memory_metadata_status = gr.Markdown("未読み込み")

        with gr.Accordion("📝 共有メモ帳（ホワイトボード）", open=False):
            gr.Markdown("ユーザーとペルソナが共有する一時的なメモ帳です。計画やリストの共有に便利です。")
            reload_notepad_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
            gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
            notepad_editor = gr.Textbox(label="メモ帳の内容", interactive=True, elem_id="notepad_editor_code", lines=15, autoscroll=True)
            notepad_snapshot_state = gr.State({"room_name": "", "content_hash": "", "loaded": False})
            notepad_status = gr.Markdown("未取得", elem_id="notepad_status")
            with gr.Row():
                save_notepad_button = gr.Button("保存", variant="secondary")
                clear_notepad_button = gr.Button("全削除", variant="stop")

        # ▼▼▼ アクションメモリーのUI追加 ▼▼▼
        with gr.Accordion("⚙️ Action Memory (直近のツール行動ログ)", open=False):
            gr.Markdown("AIが直近で実行したツール（検索やノートへの書き込み等）の履歴です。この情報はAIの現在の文脈に動的に追加されます。")
            refresh_action_memory_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
            with gr.Row():
                action_memory_display = gr.Textbox(
                    label="最近のアクション",
                    interactive=False,
                    lines=10,
                    placeholder="まだアクション記録はありません"
                )

    return {
        "chat_log_month_dropdown": chat_log_month_dropdown,
        "refresh_chat_log_months_button": refresh_chat_log_months_button,
        "chat_log_search_textbox": chat_log_search_textbox,
        "chat_log_search_button": chat_log_search_button,
        "reload_chat_log_button": reload_chat_log_button,
        "chat_log_raw_editor": chat_log_raw_editor,
        "save_chat_log_button": save_chat_log_button,
        "chat_log_preview_chatbot": chat_log_preview_chatbot,
        "refresh_backup_list_button": refresh_backup_list_button,
        "restore_backup_dropdown": restore_backup_dropdown,
        "manual_backup_button": manual_backup_button,
        "restore_backup_button": restore_backup_button,
        "backup_status_markdown": backup_status_markdown,
        "refresh_attachments_button": refresh_attachments_button,
        "active_attachments_display": active_attachments_display,
        "attachments_df": attachments_df,
        "open_attachments_folder_button": open_attachments_folder_button,
        "delete_attachment_button": delete_attachment_button,
        "working_memory_cleanup_notice_state": working_memory_cleanup_notice_state,
        "working_memory_cleanup_notice_group": working_memory_cleanup_notice_group,
        "working_memory_cleanup_notice": working_memory_cleanup_notice,
        "working_memory_start_fresh_button": working_memory_start_fresh_button,
        "working_memory_keep_current_button": working_memory_keep_current_button,
        "active_working_memory_status": active_working_memory_status,
        "working_memory_slot_dropdown": working_memory_slot_dropdown,
        "working_memory_new_slot_button": working_memory_new_slot_button,
        "reload_working_memory_button": reload_working_memory_button,
        "working_memory_editor": working_memory_editor,
        "working_memory_edit_state": working_memory_edit_state,
        "save_working_memory_button": save_working_memory_button,
        "reload_working_memory_metadata_button": reload_working_memory_metadata_button,
        "working_memory_metadata_editor": working_memory_metadata_editor,
        "save_working_memory_metadata_button": save_working_memory_metadata_button,
        "working_memory_metadata_status": working_memory_metadata_status,
        "reload_notepad_button": reload_notepad_button,
        "notepad_editor": notepad_editor,
        "notepad_snapshot_state": notepad_snapshot_state,
        "notepad_status": notepad_status,
        "save_notepad_button": save_notepad_button,
        "clear_notepad_button": clear_notepad_button,
        "refresh_action_memory_button": refresh_action_memory_button,
        "action_memory_display": action_memory_display,
    }
