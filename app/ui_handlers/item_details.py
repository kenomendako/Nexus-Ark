"""所持品・配置アイテムの詳細と画像プレビュー。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def handle_food_item_select(choice_str, room_name):
    """ドロップダウンでアイテムが変更された時にプレビュー画像を更新する"""
    from . import _extract_id_from_choice, gr

    if not choice_str or choice_str == "(なし)": return gr.update(value=None, visible=False)

    item_id = _extract_id_from_choice(choice_str)
    if not item_id: return gr.update(value=None, visible=False)

    try:
        from src.features.item_manager import ItemManager
        import os
        im = ItemManager(room_name)
        item_data = im.get_item(item_id, is_user=True)

        if item_data and "image_path" in item_data:
            img_path = item_data.get("image_path")
            if img_path and os.path.exists(img_path):
                return gr.update(value=img_path, visible=True)

        return gr.update(value=None, visible=False)
    except:
        return gr.update(value=None, visible=False)


def handle_get_item_details(room_name, item_choice, is_location=False):
    """
    選択されたアイテムの詳細情報を取得し、Markdown形式で整形して返す。
    食べ物アイテムかつ `is_new=True` の場合は情報を隠蔽する。
    """
    from . import _extract_id_from_choice, gr, logger, os

    if not item_choice or item_choice == "(なし)":
        return "*(アイテムを選択すると詳細が表示されます)*", gr.update(visible=False)

    item_id = _extract_id_from_choice(item_choice)
    if not item_id:
        return "*(アイテム情報の取得に失敗しました)*", gr.update(visible=False)

    try:
        from src.features.item_manager import ItemManager
        im = ItemManager(room_name)

        item_data = None
        if is_location:
            # 場所アイテムは ID で全探索（ItemManager の構造 {"locations": {...}} に合わせる）
            placed_data = im._load_placed_items(room_name)
            locations_dict = placed_data.get("locations", {})
            for loc_name, items in locations_dict.items():
                if not isinstance(items, list): continue
                for it in items:
                    if str(it.get("id")) == str(item_id):
                        item_data = it
                        break
                if item_data: break
        else:
            # 所持品
            item_data = im.get_item(item_id, is_user=True)

        if not item_data:
            return "*(アイテムデータが見つかりません)*", gr.update(visible=False)

        name = item_data.get("name", "名称不明")
        category = item_data.get("category", "カテゴリ不明")
        amount = item_data.get("amount", 1)
        flavor = item_data.get("flavor_text") or item_data.get("description", "")
        img_path = item_data.get("image_path")

        # 食べ物かどうかの判定を厳格化（味覚データが存在する場合のみ）
        is_food = "taste_profile" in item_data and isinstance(item_data.get("taste_profile"), dict)

        # Markdown 整形
        md = ""
        # 画像表示は Markdown 内ではなく、専用コンポーネントで行う形式に変更

        md += f"### 📦 {name}\n"
        md += f"- **カテゴリ**: {category}\n"
        md += f"- **現在数**: {amount}\n"

        if is_location and item_data.get("placed_at_furniture"):
             md += f"- **配置場所**: {item_data.get('placed_at_furniture')}\n"

        md += f"- **説明**: {flavor}\n\n"

        if is_food:
            md += "--- \n"
            md += "#### 🍎 食べ物アイテム\n"
            md += "> 🍽️ **味覚・感覚データは「味わう(消費)」ことで確認できます。**\n"
            md += "> 持ち歩いている間や、その場にある状態では、詳細な味や感触は分かりません。\n"

        # 画像プレビューの更新情報を生成 (Gradioコンポーネントのupdate)
        img_update = gr.update(value=None, visible=False)
        if img_path and os.path.exists(img_path):
             abs_img_path = os.path.abspath(img_path)
             img_update = gr.update(value=abs_img_path, visible=True)
             logger.info(f"[handle_get_item_details] Providing image for component: {abs_img_path}")

        return md, img_update

    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"*(エラーが発生しました: {e})*", gr.update(visible=False)
