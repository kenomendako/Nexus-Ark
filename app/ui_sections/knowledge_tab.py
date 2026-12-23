"""知識のレイアウト。"""

import gradio as gr


def build_knowledge_tab() -> dict:
    """知識を構築し、本体のイベント配線で使う部品を返す。"""
    with gr.TabItem("知識", id="knowledge", key="top_tab_knowledge") as knowledge_tab:
        gr.Markdown("## 知識ベース (RAG)\nこのルームのAIが参照する知識ドキュメントを管理します。")

        with gr.Accordion("📚 知識ファイル", open=False):
            knowledge_refresh_button = gr.Button("🔄 一覧を更新", variant="primary")
            knowledge_file_list = gr.HTML(
                "<p class='info-text'>知識ファイル一覧はまだ読み込まれていません。過去にアップロードしたファイルを確認するには「🔄 一覧を更新」を押してください。</p>"
            )
            knowledge_file_dropdown = gr.Dropdown(
                label="削除するファイル（一覧更新後に選択）",
                choices=[],
                value=None,
                interactive=False,
            )

            with gr.Row():
                knowledge_upload_button = gr.UploadButton(
                    "ファイルをアップロード",
                    file_types=[".txt", ".md"],
                    file_count="multiple"
                )
                knowledge_delete_button = gr.Button("選択したファイルを削除", variant="stop")

            knowledge_reindex_button = gr.Button("索引を作成 / 更新", variant="primary")
            knowledge_status_output = gr.Textbox(
                label="ステータス",
                value="一覧は未読み込みです。現在の知識ファイルを確認するには「🔄 一覧を更新」を押してください。",
                interactive=False,
            )

        with gr.Accordion("🧩 Skills / 手順記憶", open=False):
            gr.Markdown(
                "AIが再利用する手順知を管理します。共通SkillにはAPI手順など人格に依存しない内容だけを保存し、"
                "口調・関係性・美学を含むものはルーム専用Skillにしてください。",
                elem_classes=["info-text"],
            )
            skill_refresh_button = gr.Button("🔄 一覧を更新", variant="secondary")
            skill_list_html = gr.HTML(
                "<p class='info-text'>Skillsはまだ読み込まれていません。「🔄 一覧を更新」を押してください。</p>"
            )
            skill_selector = gr.Dropdown(
                label="編集するSkill",
                choices=[],
                value=None,
                interactive=False,
            )
            with gr.Row():
                skill_new_button = gr.Button("新規テンプレート", variant="secondary")
                skill_save_button = gr.Button("保存", variant="primary")
                skill_delete_button = gr.Button("選択したSkillを削除", variant="stop")
            with gr.Row():
                skill_scope = gr.Radio(
                    label="Scope",
                    choices=["private", "shared"],
                    value="private",
                    interactive=True,
                )
                skill_id = gr.Textbox(
                    label="Skill ID",
                    value="",
                    interactive=True,
                    placeholder="例: deepen_research_thread",
                )
            skill_editor = gr.Textbox(
                label="Skill Markdown",
                lines=18,
                interactive=True,
                autoscroll=True,
                placeholder="一覧からSkillを選ぶか、新規テンプレートを作成してください。",
            )
            skill_status = gr.Textbox(label="Skillsステータス", interactive=False)

    return {
        "knowledge_refresh_button": knowledge_refresh_button,
        "knowledge_file_list": knowledge_file_list,
        "knowledge_file_dropdown": knowledge_file_dropdown,
        "knowledge_upload_button": knowledge_upload_button,
        "knowledge_delete_button": knowledge_delete_button,
        "knowledge_reindex_button": knowledge_reindex_button,
        "knowledge_status_output": knowledge_status_output,
        "skill_refresh_button": skill_refresh_button,
        "skill_list_html": skill_list_html,
        "skill_selector": skill_selector,
        "skill_new_button": skill_new_button,
        "skill_save_button": skill_save_button,
        "skill_delete_button": skill_delete_button,
        "skill_scope": skill_scope,
        "skill_id": skill_id,
        "skill_editor": skill_editor,
        "skill_status": skill_status,
    }
