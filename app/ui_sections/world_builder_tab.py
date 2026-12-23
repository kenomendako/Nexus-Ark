"""ワールド・ビルダーのレイアウト。"""

import gradio as gr


def build_world_builder_tab() -> dict:
    """ワールド・ビルダーを構築し、本体の配線で使う部品を返す。"""
    with gr.TabItem("ワールド・ビルダー", id="world_builder", key="top_tab_world_builder") as world_builder_tab:
        gr.Markdown("## ワールド・ビルダー\n`world_settings.txt` の内容を、直感的に、または直接的に編集・確認できます。")
        load_world_builder_button = gr.Button("🔄 読み込む", variant="secondary")

        with gr.Tabs():
            with gr.TabItem("構造化エディタ"):
                gr.Markdown("エリアと場所を選択して、その内容をピンポイントで編集します。")
                with gr.Row(equal_height=False):
                    with gr.Column(scale=1, min_width=250):
                        gr.Markdown("### 1. 編集対象を選択")
                        area_selector = gr.Dropdown(label="エリア (`##`)", interactive=True, allow_custom_value=True)
                        place_selector = gr.Dropdown(label="場所 (`###`)", interactive=True, allow_custom_value=True)
                        gr.Markdown("---")
                        add_area_button = gr.Button("エリアを新規作成")
                        add_place_button = gr.Button("場所を新規作成")
                        with gr.Column(visible=False) as new_item_form:
                            new_item_form_title = gr.Markdown("#### 新規作成")
                            new_item_type = gr.Textbox(visible=False)
                            new_item_name = gr.Textbox(label="エリア名 / 場所名 (必須)", placeholder="例: メインエントランス")
                            with gr.Row():
                                confirm_add_button = gr.Button("決定", variant="primary")
                                cancel_add_button = gr.Button("キャンセル")
                    with gr.Column(scale=3):
                        gr.Markdown("### 2. 内容を編集")
                        content_editor = gr.Textbox(label="世界設定を記述", lines=20, interactive=True, visible=False)
                        with gr.Row(visible=False) as save_button_row:
                            save_button = gr.Button("この場所の設定を保存", variant="primary")
                            delete_place_button = gr.Button("この場所を削除", variant="stop")

            with gr.TabItem("RAWテキストエディタ"):
                gr.Markdown("世界設定ファイル (`world_settings.txt`) の全体像を直接編集します。**書式（`##`や`###`）を崩さないようご注意ください。**")
                reload_raw_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                gr.Markdown("<small>※ 編集中の未保存内容は失われます。</small>")
                world_settings_raw_editor = gr.Code( # 変数名を _raw_display から _raw_editor に変更
                    label="world_settings.txt",
                    language="markdown",
                    interactive=True, # 編集可能に
                    lines=25
                )
                with gr.Row():
                    save_raw_button = gr.Button("RAWテキスト全体を保存", variant="primary")

    return {
        "load_world_builder_button": load_world_builder_button,
        "area_selector": area_selector,
        "place_selector": place_selector,
        "add_area_button": add_area_button,
        "add_place_button": add_place_button,
        "new_item_form": new_item_form,
        "new_item_form_title": new_item_form_title,
        "new_item_type": new_item_type,
        "new_item_name": new_item_name,
        "confirm_add_button": confirm_add_button,
        "cancel_add_button": cancel_add_button,
        "content_editor": content_editor,
        "save_button_row": save_button_row,
        "save_button": save_button,
        "delete_place_button": delete_place_button,
        "reload_raw_button": reload_raw_button,
        "world_settings_raw_editor": world_settings_raw_editor,
        "save_raw_button": save_raw_button,
    }
