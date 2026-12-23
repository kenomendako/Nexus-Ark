"""場所別のアイテム一覧と選択肢。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _get_location_items_df(room_name, location_name):
    """場所にあるアイテムのDataFrameを取得"""
    from . import pd

    try:
        from src.features.item_manager import ItemManager
        im = ItemManager(room_name)
        items = im.list_placed_items(room_name, location_name)
        data = [[it.get("name", ""), it.get("amount", 1), it.get("placed_at_furniture", ""), it.get("id", "")] for it in items]
        return pd.DataFrame(data, columns=["アイテム名", "数量", "家具/場所", "ID"])
    except:
        return pd.DataFrame(columns=["アイテム名", "数量", "家具/場所", "ID"])


def handle_refresh_location_items(room_name, location_name):
    """場所にあるアイテムのドロップダウンを更新する"""
    from . import _get_location_items_choices, gr

    choices = _get_location_items_choices(room_name, location_name)
    return gr.update(value="(なし)", choices=choices)


def _get_location_items_choices(room_name, location_name):
    """現在の場所にあるアイテムをドロップダウン用の選択肢リストにして返す"""
    try:
        from src.features.item_manager import ItemManager
        im = ItemManager(room_name)
        items = im.list_placed_items(room_name, location_name)
        choices = []
        for it in items:
            furniture = f" [{it.get('placed_at_furniture')}]" if it.get('placed_at_furniture') else ""
            label = f"{it.get('name')} (x{it.get('amount')}){furniture} | ID:{it.get('id')}"
            choices.append(label)

        choices.insert(0, "(なし)")
        return choices
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"Error getting location choices: {e}")
        return ["(なし)"]
