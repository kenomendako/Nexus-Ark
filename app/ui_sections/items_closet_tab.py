"""クローゼット・アイテムのレイアウト。"""

import gradio as gr

import closet_manager
import ui_handlers


def build_items_closet_tab(effective_initial_room) -> dict:
    """クローゼット・アイテムを構築し、本体の配線で使う部品を返す。"""
    with gr.TabItem("クローゼット・アイテム", id="items", key="top_tab_items") as item_root_tab:
        with gr.Tabs(selected="item_creation_tab") as item_sub_tabs:
            with gr.TabItem("アイテム作成", id="item_creation_tab"):
                with gr.Tabs(selected="std_item_placeholder_tab") as item_creation_tabs:
                    with gr.TabItem("通常アイテム", id="std_item_placeholder_tab"):
                        gr.Markdown("## 📦 通常アイテム作成\n装飾品、雑貨、家具などのアイテムを作成できます。")

                        with gr.Accordion("📝 新規作成", open=True):
                            with gr.Row():
                                std_item_name_input = gr.Textbox(label="アイテム名", placeholder="例: 銀の懐中時計", scale=2)
                                std_item_category_input = gr.Dropdown(
                                    label="カテゴリ",
                                    choices=["アクセサリー", "服飾", "雑貨", "容器", "食器", "家具", "道具", "その他"],
                                    value="雑貨",
                                    allow_custom_value=True,
                                    scale=1
                                )
                                std_item_amount_input = gr.Number(label="個数", value=1, minimum=1, maximum=99, precision=0, scale=1)

                            with gr.Row():
                                std_item_base_info = gr.Textbox(
                                    label="詳細・エピソード（任意）",
                                    placeholder="例: 代々受け継がれてきた、裏蓋に獅子の刻印がある銀製の懐中時計。",
                                    lines=3,
                                    scale=3
                                )
                                std_item_image_input = gr.Image(label="アイテムの画像 (オプション)", type="filepath", scale=1)

                            with gr.Accordion("🎨 画像を生成", open=False):
                                std_item_image_gen_prompt = gr.Textbox(
                                    label="画像生成プロンプト",
                                    placeholder="例: A small antique silver pocket watch with a lion engraving, product photo, detailed",
                                    lines=2
                                )
                                std_item_image_gen_refs = gr.File(
                                    label="参照画像（任意・最大4枚）",
                                    file_types=["image"],
                                    file_count="multiple"
                                )
                                std_item_image_gen_button = gr.Button("🎨 画像を生成", variant="secondary")

                            std_item_generate_button = gr.Button("✨ AIで詳細を生成", variant="primary")
                            std_item_status = gr.Markdown("", visible=False)

                            with gr.Accordion("🎨 外見と質感", open=False):
                                with gr.Row():
                                    std_item_appearance_desc = gr.Textbox(label="外見の説明", placeholder="例: 鈍い銀の光沢を放つ、円形の金属ケース。")
                                    std_item_appearance_color = gr.Textbox(label="基調の色", placeholder="例: 曇った銀色")
                                    std_item_appearance_design = gr.Textbox(label="意匠・装飾", placeholder="例: 裏蓋の獅子刻印")
                                with gr.Row():
                                    std_item_texture = gr.Textbox(label="質感・手触り", placeholder="例: 滑らかで冷んやりとした金属感")
                                    std_item_weight = gr.Textbox(label="重量感", placeholder="例: 手のひらに心地よい重み")
                                    std_item_temp = gr.Textbox(label="温度感", placeholder="例: 常に冷たい")

                            std_item_flavor_text = gr.Textbox(label="フレーバーテキスト（情景描写用）", lines=3)
                            std_item_raw_json_state = gr.State(value=None)

                            with gr.Row():
                                std_item_save_button = gr.Button("💾 保存 / 上書き", variant="primary", scale=2)
                                std_item_save_as_new_button = gr.Button("➕ 別アイテムとして保存", variant="secondary", scale=2)
                                load_std_item_to_editor_button = gr.Button("📝 選択中のアイテムを読み込む", variant="secondary", scale=1)

                    with gr.TabItem("食べ物", id="food_item_placeholder_tab"):
                        gr.Markdown("## 🍳 食べ物アイテム作成\nAIアシストを使って、味覚データ付きの食べ物アイテムを作成できます。")

                        with gr.Accordion("📝 新規作成", open=True):
                            with gr.Row():
                                food_item_name_input = gr.Textbox(label="アイテム名", placeholder="例: 手作りクッキー", scale=2)
                                food_item_category_input = gr.Dropdown(
                                    label="カテゴリ",
                                    choices=["料理", "お菓子", "飲み物", "果物", "パン", "その他"],
                                    value="料理",
                                    allow_custom_value=True,
                                    scale=1
                                )
                                food_item_amount_input = gr.Number(label="個数", value=1, minimum=1, maximum=99, precision=0, scale=1)

                            with gr.Row():
                                food_item_base_info = gr.Textbox(
                                    label="詳細・エピソード（任意）",
                                    placeholder="例: 心を込めて焼いたチョコチップクッキー。少し焦げがある。",
                                    lines=3,
                                    scale=3
                                )
                                food_item_image_input = gr.Image(label="アイテムの画像 (オプション)", type="filepath", scale=1)

                            with gr.Accordion("🎨 画像を生成", open=False):
                                food_item_image_gen_prompt = gr.Textbox(
                                    label="画像生成プロンプト",
                                    placeholder="例: Freshly baked chocolate chip cookies on a small plate, warm lighting, appetizing",
                                    lines=2
                                )
                                food_item_image_gen_refs = gr.File(
                                    label="参照画像（任意・最大4枚）",
                                    file_types=["image"],
                                    file_count="multiple"
                                )
                                food_item_image_gen_button = gr.Button("🎨 画像を生成", variant="secondary")

                            food_item_generate_button = gr.Button("✨ AIで味覚データを生成", variant="primary")
                            food_item_status = gr.Markdown("", visible=False)

                            with gr.Accordion("🔬 味覚パラメータ", open=False):
                                with gr.Row():
                                    food_sweetness = gr.Slider(0, 1, step=0.1, label="甘味", value=0)
                                    food_saltiness = gr.Slider(0, 1, step=0.1, label="塩味", value=0)
                                    food_sourness = gr.Slider(0, 1, step=0.1, label="酸味", value=0)
                                with gr.Row():
                                    food_bitterness = gr.Slider(0, 1, step=0.1, label="苦味", value=0)
                                    food_umami = gr.Slider(0, 1, step=0.1, label="旨味", value=0)
                                food_taste_description = gr.Textbox(label="味の詳細説明", lines=2)

                            with gr.Accordion("🌡️ 物理感覚 (食感・温度)", open=False):
                                with gr.Row():
                                    food_temp = gr.Slider(0, 1, step=0.1, label="温度 (低↔高)", value=0.5)
                                    food_astringency = gr.Slider(0, 1, step=0.1, label="渋み", value=0)
                                    food_viscosity = gr.Slider(0, 1, step=0.1, label="とろみ", value=0)
                                    food_weight = gr.Slider(0, 1, step=0.1, label="重み/密度", value=0.5)
                                food_phys_description = gr.Textbox(label="物理的な感触の説明", lines=2)

                            with gr.Accordion("⏳ 香り・味の時間的変化", open=False):
                                with gr.Row():
                                    food_time_top = gr.Textbox(label="第一印象 (Top)", placeholder="例: 鮮烈な柑橘の香り")
                                    food_time_middle = gr.Textbox(label="広がり (Middle)", placeholder="例: 包み込むような甘さ")
                                    food_time_last = gr.Textbox(label="余韻 (Last)", placeholder="例: 仄かな苦味と郷愁")

                            with gr.Accordion("🎨 共感覚・イメージ", open=False):
                                with gr.Row():
                                    food_syn_color = gr.Textbox(label="浮かぶ色", placeholder="例: 深い琥珀色")
                                    food_syn_emotion = gr.Textbox(label="呼び起こす感情", placeholder="例: 静かな安堵、憧憬")
                                food_syn_landscape = gr.Textbox(label="連想する風景", placeholder="夕暮れの古い図書館")

                            food_flavor_text = gr.Textbox(label="短評・フレーバーテキスト（食べた時の演出文）", lines=3)
                            food_raw_json_state = gr.State(value=None)

                            with gr.Row():
                                food_item_save_button = gr.Button("💾 保存 / 上書き", variant="primary", scale=2)
                                food_item_save_as_new_button = gr.Button("➕ 別アイテムとして保存", variant="secondary", scale=2)
                                load_food_item_to_editor_button = gr.Button("📝 選択中のアイテムを読み込む", variant="secondary", scale=1)

            with gr.TabItem("インベントリ", id="inventory_tab"):
                gr.Markdown("## 📦 インベントリ管理\nユーザーとペルソナの所持品を一括管理できます。")
                with gr.Row():
                    inventory_target_radio = gr.Radio(
                        ["ユーザー", "ペルソナ"],
                        label="表示対象",
                        value="ユーザー",
                        interactive=True
                    )
                    inventory_refresh_btn = gr.Button("🔄 最新の状態に更新", variant="secondary")

                unified_inventory_df = gr.HTML(
                    "<p class='info-text'>「最新の状態に更新」を押すとインベントリを読み込みます。</p>",
                    elem_id="unified_inventory_df"
                )
                inventory_item_dropdown = gr.Dropdown(
                    label="操作するアイテム",
                    choices=[],
                    value=None,
                    interactive=False,
                )

                inventory_status = gr.Markdown("", visible=False)

                with gr.Row():
                    inventory_edit_btn = gr.Button("📝 編集", variant="secondary")
                    inventory_copy_btn = gr.Button("👯 複製", variant="secondary")
                    inventory_delete_btn = gr.Button("🗑️ 削除", variant="stop")
                    inventory_transfer_btn = gr.Button("🎁 相手に渡す", variant="primary")

                with gr.Accordion("👕 クローゼットに登録（着用可能にする）", open=False):
                    with gr.Row():
                        closet_bridge_part_dropdown = gr.Dropdown(
                            label="部位",
                            choices=list(closet_manager.CLOSET_PARTS),
                            value="その他",
                            interactive=True,
                            scale=1,
                        )
                        closet_bridge_name_input = gr.Textbox(label="登録名", scale=2)
                    closet_bridge_description_input = gr.Textbox(label="説明", lines=3, max_lines=8)
                    closet_bridge_tags_input = gr.Textbox(label="タグ（カンマ区切り）")
                    with gr.Row():
                        closet_bridge_prefill_button = gr.Button("選択アイテム情報を入力", variant="secondary")
                        closet_bridge_register_button = gr.Button("👕 クローゼットに登録", variant="primary")
                        user_closet_bridge_register_button = gr.Button("👤 ユーザー外見に登録", variant="secondary")

                inventory_selected_idx = gr.State(None)
                inventory_selected_item_id = gr.State(None)

            with gr.TabItem("クローゼット", id="closet_catalog_tab"):
                gr.Markdown("## 👕 クローゼット")
                closet_scope_radio = gr.Radio(
                    ["ユーザー", "ペルソナ"],
                    label="表示対象",
                    value="ユーザー",
                    interactive=True,
                )

                with gr.Column(visible=True) as closet_user_group:
                    _initial_user_common_closet = ui_handlers.load_user_closet_common_ui()
                    _initial_user_room_closet = ui_handlers.load_user_closet_room_ui(effective_initial_room)
                    with gr.Accordion("🪞 姿見", open=False):
                        _initial_user_appearance = ui_handlers.load_current_appearance_ui(effective_initial_room, "user")
                        _initial_user_appearance_image = (
                            _initial_user_appearance[0].get("value")
                            if isinstance(_initial_user_appearance[0], dict)
                            else _initial_user_appearance[0]
                        )
                        user_appearance_preview = gr.Image(
                            label="現在の姿",
                            value=_initial_user_appearance_image,
                            type="filepath",
                            interactive=False,
                            height=640,
                        )
                        user_appearance_status = gr.Markdown(_initial_user_appearance[1])
                        user_appearance_extra_prompt = gr.Textbox(
                            label="生成時の補足（任意）",
                            lines=2,
                            max_lines=6,
                            placeholder="ポーズ、構図、背景、画風などを必要に応じて指定",
                        )
                        user_appearance_use_current_state = gr.State(True)
                        user_appearance_reset_reference_state = gr.State(False)
                        with gr.Row():
                            user_appearance_generate_button = gr.Button("🔄 この姿をもとに再生成", variant="secondary")
                            user_appearance_reset_button = gr.Button("🎨 基準画像から作り直す", variant="primary")
                        with gr.Accordion("共通既定", open=False):
                            user_common_closet_enabled = gr.Checkbox(
                                label="ユーザー外見を使う",
                                value=bool(_initial_user_common_closet[0]),
                                interactive=True,
                            )
                            user_common_closet_description = gr.Textbox(
                                label="ベース外見",
                                value=_initial_user_common_closet[1],
                                lines=5,
                                max_lines=14,
                                placeholder="髪型・髪色・目・服装の基調・体格・年齢感など",
                                interactive=True,
                            )
                            with gr.Row():
                                user_common_closet_save_button = gr.Button("ユーザー外見を保存", variant="primary")
                                user_common_closet_upload_button = gr.UploadButton("参照画像を追加", file_types=["image"], scale=1)
                            user_common_closet_gallery = gr.Gallery(
                                label="登録済み参照画像",
                                value=_initial_user_common_closet[2],
                                columns=2,
                                height=360,
                                object_fit="contain",
                            )
                            with gr.Row():
                                user_common_closet_delete_ref_dropdown = gr.Dropdown(
                                    label="削除する参照画像",
                                    choices=getattr(_initial_user_common_closet[3], "get", lambda _k, _d=None: _d)("choices", []),
                                    value=getattr(_initial_user_common_closet[3], "get", lambda _k, _d=None: _d)("value", None),
                                    interactive=True,
                                    allow_custom_value=False,
                                    scale=3,
                                )
                                user_common_closet_delete_ref_button = gr.Button("選択画像を削除", variant="stop", scale=1)
                            user_common_current_note = gr.Textbox(
                                label="現在の装いメモ",
                                value=_initial_user_common_closet[7],
                                lines=2,
                                max_lines=6,
                                interactive=True,
                            )
                            user_common_current_note_save_button = gr.Button("現在の装いメモを保存", variant="secondary")
                            user_common_current_outfit = gr.Markdown(_initial_user_common_closet[8])
                            user_common_closet_status = gr.Markdown(_initial_user_common_closet[9])

                        with gr.Accordion("このルーム", open=True):
                            user_room_use_common = gr.Checkbox(
                                label="共通設定を使う",
                                value=bool(_initial_user_room_closet[0]),
                                interactive=True,
                            )
                            user_room_closet_enabled = gr.Checkbox(
                                label="このルーム専用のユーザー外見を使う",
                                value=getattr(_initial_user_room_closet[1], "get", lambda _k, _d=None: _d)("value", False),
                                interactive=getattr(_initial_user_room_closet[1], "get", lambda _k, _d=None: _d)("interactive", True),
                            )
                            user_room_closet_description = gr.Textbox(
                                label="ベース外見",
                                value=getattr(_initial_user_room_closet[2], "get", lambda _k, _d=None: _d)("value", ""),
                                lines=5,
                                max_lines=14,
                                placeholder="共通設定を使わない場合、このルームだけのユーザー外見を設定します。",
                                interactive=getattr(_initial_user_room_closet[2], "get", lambda _k, _d=None: _d)("interactive", True),
                            )
                            with gr.Row():
                                user_room_closet_save_button = gr.Button("このルームのユーザー外見を保存", variant="primary")
                                user_room_closet_upload_button = gr.UploadButton("参照画像を追加", file_types=["image"], scale=1)
                                user_room_promote_to_common_button = gr.Button("この設定を共通にする", variant="secondary")
                            user_room_closet_gallery = gr.Gallery(
                                label="登録済み参照画像",
                                value=_initial_user_room_closet[3],
                                columns=2,
                                height=360,
                                object_fit="contain",
                            )
                            with gr.Row():
                                user_room_closet_delete_ref_dropdown = gr.Dropdown(
                                    label="削除する参照画像",
                                    choices=getattr(_initial_user_room_closet[4], "get", lambda _k, _d=None: _d)("choices", []),
                                    value=getattr(_initial_user_room_closet[4], "get", lambda _k, _d=None: _d)("value", None),
                                    interactive=True,
                                    allow_custom_value=False,
                                    scale=3,
                                )
                                user_room_closet_delete_ref_button = gr.Button("選択画像を削除", variant="stop", scale=1)
                            user_room_current_note = gr.Textbox(
                                label="現在の装いメモ",
                                value=getattr(_initial_user_room_closet[8], "get", lambda _k, _d=None: _d)("value", ""),
                                lines=2,
                                max_lines=6,
                                interactive=getattr(_initial_user_room_closet[8], "get", lambda _k, _d=None: _d)("interactive", True),
                            )
                            user_room_current_note_save_button = gr.Button("現在の装いメモを保存", variant="secondary")
                            user_room_current_outfit = gr.Markdown(_initial_user_room_closet[9])
                            user_room_closet_status = gr.Markdown(_initial_user_room_closet[10])

                    with gr.Accordion("📋 クローゼット管理", open=False):
                        with gr.Accordion("共通既定", open=False):
                            user_common_closet_html = gr.HTML(_initial_user_common_closet[4])
                            user_common_closet_dropdown = gr.Dropdown(
                                label="操作する項目",
                                choices=getattr(_initial_user_common_closet[5], "get", lambda _k, _d=None: _d)("choices", []),
                                value=getattr(_initial_user_common_closet[5], "get", lambda _k, _d=None: _d)("value", None),
                                interactive=True,
                                allow_custom_value=False,
                            )
                            user_common_closet_selected_id = gr.State(None)
                            user_common_closet_detail = gr.Markdown(_initial_user_common_closet[6])
                            with gr.Row():
                                user_common_closet_wear_button = gr.Button("着用", variant="primary")
                                user_common_closet_takeoff_button = gr.Button("脱ぐ", variant="secondary")
                                user_common_closet_delete_button = gr.Button("削除", variant="stop")
                            with gr.Accordion("リアル服を登録", open=False):
                                user_common_real_image = gr.Image(label="服の画像", type="filepath")
                                with gr.Row():
                                    user_common_real_name = gr.Textbox(label="名前", scale=2)
                                    user_common_real_part = gr.Dropdown(
                                        label="部位",
                                        choices=list(closet_manager.CLOSET_PARTS),
                                        value="その他",
                                        scale=1,
                                    )
                                user_common_real_description = gr.Textbox(label="説明", lines=3)
                                user_common_real_tags = gr.Textbox(label="タグ（カンマ区切り）")
                                user_common_real_register_button = gr.Button("リアル服を登録", variant="primary")

                        with gr.Accordion("このルーム", open=True):
                            user_room_closet_html = gr.HTML(_initial_user_room_closet[5])
                            user_room_closet_dropdown = gr.Dropdown(
                                label="操作する項目",
                                choices=getattr(_initial_user_room_closet[6], "get", lambda _k, _d=None: _d)("choices", []),
                                value=getattr(_initial_user_room_closet[6], "get", lambda _k, _d=None: _d)("value", None),
                                interactive=True,
                                allow_custom_value=False,
                            )
                            user_room_closet_selected_id = gr.State(None)
                            user_room_closet_detail = gr.Markdown(_initial_user_room_closet[7])
                            with gr.Row():
                                user_room_closet_wear_button = gr.Button("着用", variant="primary")
                                user_room_closet_takeoff_button = gr.Button("脱ぐ", variant="secondary")
                                user_room_closet_delete_button = gr.Button("削除", variant="stop")
                            with gr.Accordion("リアル服を登録", open=False):
                                user_room_real_image = gr.Image(label="服の画像", type="filepath")
                                with gr.Row():
                                    user_room_real_name = gr.Textbox(label="名前", scale=2)
                                    user_room_real_part = gr.Dropdown(
                                        label="部位",
                                        choices=list(closet_manager.CLOSET_PARTS),
                                        value="その他",
                                        scale=1,
                                    )
                                user_room_real_description = gr.Textbox(label="説明", lines=3)
                                user_room_real_tags = gr.Textbox(label="タグ（カンマ区切り）")
                                user_room_real_register_button = gr.Button("リアル服を登録", variant="primary")

                with gr.Column(visible=False) as closet_persona_group:
                    with gr.Accordion("🪞 姿見", open=False):
                        _initial_persona_appearance = ui_handlers.load_current_appearance_ui(effective_initial_room, "persona")
                        _initial_persona_appearance_image = (
                            _initial_persona_appearance[0].get("value")
                            if isinstance(_initial_persona_appearance[0], dict)
                            else _initial_persona_appearance[0]
                        )
                        persona_appearance_preview = gr.Image(
                            label="現在の姿",
                            value=_initial_persona_appearance_image,
                            type="filepath",
                            interactive=False,
                            height=640,
                        )
                        persona_appearance_status = gr.Markdown(_initial_persona_appearance[1])
                        persona_appearance_extra_prompt = gr.Textbox(
                            label="生成時の補足（任意）",
                            lines=2,
                            max_lines=6,
                            placeholder="ポーズ、構図、背景、画風などを必要に応じて指定",
                        )
                        persona_appearance_use_current_state = gr.State(True)
                        persona_appearance_reset_reference_state = gr.State(False)
                        with gr.Row():
                            persona_appearance_generate_button = gr.Button("🔄 この姿をもとに再生成", variant="secondary")
                            persona_appearance_reset_button = gr.Button("🎨 基準画像から作り直す", variant="primary")
                        _initial_closet_profile = ui_handlers.load_closet_profile_ui(effective_initial_room)
                        closet_enabled_checkbox = gr.Checkbox(
                            label="このペルソナでクローゼットを使う",
                            value=bool(_initial_closet_profile[0]),
                            interactive=True,
                        )
                        closet_description_textbox = gr.Textbox(
                            label="ベース外見",
                            value=_initial_closet_profile[1],
                            lines=6,
                            max_lines=18,
                            placeholder="髪型・髪色・目・服装の基調・体格・年齢感など",
                            interactive=True,
                        )
                        with gr.Row():
                            closet_save_button = gr.Button("クローゼットを保存", variant="primary")
                            closet_image_upload_button = gr.UploadButton(
                                "参照画像を追加",
                                file_types=["image"],
                                scale=1,
                            )
                        closet_reference_gallery = gr.Gallery(
                            label="登録済み参照画像",
                            value=_initial_closet_profile[2],
                            columns=2,
                            height=360,
                            object_fit="contain",
                        )
                        with gr.Row():
                            closet_reference_delete_dropdown = gr.Dropdown(
                                label="削除する参照画像",
                                choices=getattr(_initial_closet_profile[3], "get", lambda _k, _d=None: _d)("choices", []),
                                value=getattr(_initial_closet_profile[3], "get", lambda _k, _d=None: _d)("value", None),
                                interactive=True,
                                allow_custom_value=False,
                                scale=3,
                            )
                            closet_reference_delete_button = gr.Button("選択画像を削除", variant="stop", scale=1)
                        closet_status_markdown = gr.Markdown(_initial_closet_profile[4])

                    with gr.Accordion("📋 クローゼット管理", open=False):
                        _initial_closet_catalog = ui_handlers.load_closet_catalog_ui(effective_initial_room)
                        gr.Markdown("## 👕 クローゼット管理")
                        with gr.Row():
                            closet_catalog_refresh_button = gr.Button("🔄 最新の状態に更新", variant="secondary")
                        closet_catalog_html = gr.HTML(_initial_closet_catalog[0], elem_id="closet_catalog_table")
                        closet_catalog_dropdown = gr.Dropdown(
                            label="操作するクローゼット項目",
                            choices=getattr(_initial_closet_catalog[1], "get", lambda _k, _d=None: _d)("choices", []),
                            value=getattr(_initial_closet_catalog[1], "get", lambda _k, _d=None: _d)("value", None),
                            interactive=True,
                            allow_custom_value=False,
                        )
                        closet_selected_item_id = gr.State(None)
                        closet_catalog_detail = gr.Markdown(_initial_closet_catalog[2])
                        with gr.Row():
                            closet_wear_button = gr.Button("着用", variant="primary")
                            closet_take_off_button = gr.Button("脱ぐ", variant="secondary")
                            closet_delete_button = gr.Button("削除", variant="stop")
                        closet_current_note_textbox = gr.Textbox(
                            label="現在の装いメモ",
                            value=_initial_closet_catalog[3],
                            lines=2,
                            max_lines=6,
                            interactive=True,
                        )
                        closet_current_note_save_button = gr.Button("現在の装いメモを保存", variant="secondary")
                        closet_current_outfit_markdown = gr.Markdown(_initial_closet_catalog[4])
                        closet_catalog_status = gr.Markdown(_initial_closet_catalog[5])

    return {
        "item_sub_tabs": item_sub_tabs,
        "item_creation_tabs": item_creation_tabs,
        "std_item_name_input": std_item_name_input,
        "std_item_category_input": std_item_category_input,
        "std_item_amount_input": std_item_amount_input,
        "std_item_base_info": std_item_base_info,
        "std_item_image_input": std_item_image_input,
        "std_item_image_gen_prompt": std_item_image_gen_prompt,
        "std_item_image_gen_refs": std_item_image_gen_refs,
        "std_item_image_gen_button": std_item_image_gen_button,
        "std_item_generate_button": std_item_generate_button,
        "std_item_status": std_item_status,
        "std_item_appearance_desc": std_item_appearance_desc,
        "std_item_appearance_color": std_item_appearance_color,
        "std_item_appearance_design": std_item_appearance_design,
        "std_item_texture": std_item_texture,
        "std_item_weight": std_item_weight,
        "std_item_temp": std_item_temp,
        "std_item_flavor_text": std_item_flavor_text,
        "std_item_raw_json_state": std_item_raw_json_state,
        "std_item_save_button": std_item_save_button,
        "std_item_save_as_new_button": std_item_save_as_new_button,
        "load_std_item_to_editor_button": load_std_item_to_editor_button,
        "food_item_name_input": food_item_name_input,
        "food_item_category_input": food_item_category_input,
        "food_item_amount_input": food_item_amount_input,
        "food_item_base_info": food_item_base_info,
        "food_item_image_input": food_item_image_input,
        "food_item_image_gen_prompt": food_item_image_gen_prompt,
        "food_item_image_gen_refs": food_item_image_gen_refs,
        "food_item_image_gen_button": food_item_image_gen_button,
        "food_item_generate_button": food_item_generate_button,
        "food_item_status": food_item_status,
        "food_sweetness": food_sweetness,
        "food_saltiness": food_saltiness,
        "food_sourness": food_sourness,
        "food_bitterness": food_bitterness,
        "food_umami": food_umami,
        "food_taste_description": food_taste_description,
        "food_temp": food_temp,
        "food_astringency": food_astringency,
        "food_viscosity": food_viscosity,
        "food_weight": food_weight,
        "food_phys_description": food_phys_description,
        "food_time_top": food_time_top,
        "food_time_middle": food_time_middle,
        "food_time_last": food_time_last,
        "food_syn_color": food_syn_color,
        "food_syn_emotion": food_syn_emotion,
        "food_syn_landscape": food_syn_landscape,
        "food_flavor_text": food_flavor_text,
        "food_raw_json_state": food_raw_json_state,
        "food_item_save_button": food_item_save_button,
        "food_item_save_as_new_button": food_item_save_as_new_button,
        "load_food_item_to_editor_button": load_food_item_to_editor_button,
        "inventory_target_radio": inventory_target_radio,
        "inventory_refresh_btn": inventory_refresh_btn,
        "unified_inventory_df": unified_inventory_df,
        "inventory_item_dropdown": inventory_item_dropdown,
        "inventory_status": inventory_status,
        "inventory_edit_btn": inventory_edit_btn,
        "inventory_copy_btn": inventory_copy_btn,
        "inventory_delete_btn": inventory_delete_btn,
        "inventory_transfer_btn": inventory_transfer_btn,
        "closet_bridge_part_dropdown": closet_bridge_part_dropdown,
        "closet_bridge_name_input": closet_bridge_name_input,
        "closet_bridge_description_input": closet_bridge_description_input,
        "closet_bridge_tags_input": closet_bridge_tags_input,
        "closet_bridge_prefill_button": closet_bridge_prefill_button,
        "closet_bridge_register_button": closet_bridge_register_button,
        "user_closet_bridge_register_button": user_closet_bridge_register_button,
        "inventory_selected_idx": inventory_selected_idx,
        "inventory_selected_item_id": inventory_selected_item_id,
        "closet_scope_radio": closet_scope_radio,
        "closet_user_group": closet_user_group,
        "user_appearance_preview": user_appearance_preview,
        "user_appearance_status": user_appearance_status,
        "user_appearance_extra_prompt": user_appearance_extra_prompt,
        "user_appearance_use_current_state": user_appearance_use_current_state,
        "user_appearance_reset_reference_state": user_appearance_reset_reference_state,
        "user_appearance_generate_button": user_appearance_generate_button,
        "user_appearance_reset_button": user_appearance_reset_button,
        "user_common_closet_enabled": user_common_closet_enabled,
        "user_common_closet_description": user_common_closet_description,
        "user_common_closet_save_button": user_common_closet_save_button,
        "user_common_closet_upload_button": user_common_closet_upload_button,
        "user_common_closet_gallery": user_common_closet_gallery,
        "user_common_closet_delete_ref_dropdown": user_common_closet_delete_ref_dropdown,
        "user_common_closet_delete_ref_button": user_common_closet_delete_ref_button,
        "user_common_current_note": user_common_current_note,
        "user_common_current_note_save_button": user_common_current_note_save_button,
        "user_common_current_outfit": user_common_current_outfit,
        "user_common_closet_status": user_common_closet_status,
        "user_room_use_common": user_room_use_common,
        "user_room_closet_enabled": user_room_closet_enabled,
        "user_room_closet_description": user_room_closet_description,
        "user_room_closet_save_button": user_room_closet_save_button,
        "user_room_closet_upload_button": user_room_closet_upload_button,
        "user_room_promote_to_common_button": user_room_promote_to_common_button,
        "user_room_closet_gallery": user_room_closet_gallery,
        "user_room_closet_delete_ref_dropdown": user_room_closet_delete_ref_dropdown,
        "user_room_closet_delete_ref_button": user_room_closet_delete_ref_button,
        "user_room_current_note": user_room_current_note,
        "user_room_current_note_save_button": user_room_current_note_save_button,
        "user_room_current_outfit": user_room_current_outfit,
        "user_room_closet_status": user_room_closet_status,
        "user_common_closet_html": user_common_closet_html,
        "user_common_closet_dropdown": user_common_closet_dropdown,
        "user_common_closet_selected_id": user_common_closet_selected_id,
        "user_common_closet_detail": user_common_closet_detail,
        "user_common_closet_wear_button": user_common_closet_wear_button,
        "user_common_closet_takeoff_button": user_common_closet_takeoff_button,
        "user_common_closet_delete_button": user_common_closet_delete_button,
        "user_common_real_image": user_common_real_image,
        "user_common_real_name": user_common_real_name,
        "user_common_real_part": user_common_real_part,
        "user_common_real_description": user_common_real_description,
        "user_common_real_tags": user_common_real_tags,
        "user_common_real_register_button": user_common_real_register_button,
        "user_room_closet_html": user_room_closet_html,
        "user_room_closet_dropdown": user_room_closet_dropdown,
        "user_room_closet_selected_id": user_room_closet_selected_id,
        "user_room_closet_detail": user_room_closet_detail,
        "user_room_closet_wear_button": user_room_closet_wear_button,
        "user_room_closet_takeoff_button": user_room_closet_takeoff_button,
        "user_room_closet_delete_button": user_room_closet_delete_button,
        "user_room_real_image": user_room_real_image,
        "user_room_real_name": user_room_real_name,
        "user_room_real_part": user_room_real_part,
        "user_room_real_description": user_room_real_description,
        "user_room_real_tags": user_room_real_tags,
        "user_room_real_register_button": user_room_real_register_button,
        "closet_persona_group": closet_persona_group,
        "persona_appearance_preview": persona_appearance_preview,
        "persona_appearance_status": persona_appearance_status,
        "persona_appearance_extra_prompt": persona_appearance_extra_prompt,
        "persona_appearance_use_current_state": persona_appearance_use_current_state,
        "persona_appearance_reset_reference_state": persona_appearance_reset_reference_state,
        "persona_appearance_generate_button": persona_appearance_generate_button,
        "persona_appearance_reset_button": persona_appearance_reset_button,
        "closet_enabled_checkbox": closet_enabled_checkbox,
        "closet_description_textbox": closet_description_textbox,
        "closet_save_button": closet_save_button,
        "closet_image_upload_button": closet_image_upload_button,
        "closet_reference_gallery": closet_reference_gallery,
        "closet_reference_delete_dropdown": closet_reference_delete_dropdown,
        "closet_reference_delete_button": closet_reference_delete_button,
        "closet_status_markdown": closet_status_markdown,
        "closet_catalog_refresh_button": closet_catalog_refresh_button,
        "closet_catalog_html": closet_catalog_html,
        "closet_catalog_dropdown": closet_catalog_dropdown,
        "closet_selected_item_id": closet_selected_item_id,
        "closet_catalog_detail": closet_catalog_detail,
        "closet_wear_button": closet_wear_button,
        "closet_take_off_button": closet_take_off_button,
        "closet_delete_button": closet_delete_button,
        "closet_current_note_textbox": closet_current_note_textbox,
        "closet_current_note_save_button": closet_current_note_save_button,
        "closet_current_outfit_markdown": closet_current_outfit_markdown,
        "closet_catalog_status": closet_catalog_status,
    }
