"""インベントリから通常・食べ物フォームへの編集内容の読み込み。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def handle_load_food_item_to_editor(room_name, selection_idx):
    """インベントリで選択した食べ物アイテムの情報を作成画面に読み込む"""
    from . import _get_food_inventory_df, gr, os

    if selection_idx is None: return [gr.update()] * 22 + [gr.update(value="読み込むアイテムを一覧から選択してください", visible=True)]

    try:
        food_df = _get_food_inventory_df(room_name)
        row_idx = selection_idx
        if row_idx >= len(food_df): return [gr.update()] * 22 + [gr.update(value="無効な選択です", visible=True)]

        item_id = food_df.iloc[row_idx]["ID"]
        from src.features.item_manager import ItemManager
        im = ItemManager(room_name)
        it = im.get_item(item_id, is_user=True)

        if not it: return [gr.update()] * 22 + [gr.update(value="アイテムデータの取得に失敗しました", visible=True)]

        tp = it.get("taste_profile", {})
        ps = it.get("physical_sensation", {})
        ti = it.get("time_profile", {})
        sy = it.get("synesthesia", {})

        return (
            gr.update(value=it.get("name", "")),
            gr.update(value=it.get("image_path") if it.get("image_path") and os.path.exists(it.get("image_path")) else None),
            gr.update(value=it.get("category", "料理")),
            gr.update(value=it.get("amount", 1)),
            gr.update(value=it.get("description", "")),
            gr.update(value=tp.get("sweetness", 0)),
            gr.update(value=tp.get("saltiness", 0)),
            gr.update(value=tp.get("sourness", 0)),
            gr.update(value=tp.get("bitterness", 0)),
            gr.update(value=tp.get("umami", 0)),
            gr.update(value=tp.get("description", "")),
            gr.update(value=ps.get("temperature", 0.5)),
            gr.update(value=ps.get("astringency", 0)),
            gr.update(value=ps.get("viscosity", 0)),
            gr.update(value=ps.get("weight", 0.5)),
            gr.update(value=ps.get("description", "")),
            gr.update(value=ti.get("top", "")),
            gr.update(value=ti.get("middle", "")),
            gr.update(value=ti.get("last", "")),
            gr.update(value=sy.get("color", "")),
            gr.update(value=sy.get("emotion", "")),
            gr.update(value=sy.get("landscape", "")),
            gr.update(value=it.get("flavor_text", "")),
            gr.update(value=it), # JSON State 用
            gr.update(value=f"「{it.get('name')}」のデータを読み込みました。ID: {item_id}", visible=True)
        )
    except Exception as e:
        return [gr.update()] * 23 + [gr.update(value=f"読み込みエラー: {e}", visible=True)]


def handle_load_food_item_to_editor_by_id(room_name, selected_item_id, inventory_target="ユーザー"):
    """Dropdown式インベントリで選択中の食べ物アイテムを作成画面に読み込む。"""
    from . import gr, os

    empty = [gr.update()] * 24
    if inventory_target != "ユーザー":
        return empty + [gr.update(value="編集読込はユーザーの所持品を選択している時だけ使用できます。", visible=True)]
    if not selected_item_id:
        return empty + [gr.update(value="読み込むアイテムをインベントリで選択してください。", visible=True)]

    try:
        from src.features.item_manager import ItemManager
        im = ItemManager(room_name)
        it = im.get_item(selected_item_id, is_user=True)
        if not it:
            return empty + [gr.update(value="アイテムデータの取得に失敗しました。", visible=True)]
        if "taste_profile" not in it:
            return empty + [gr.update(value="選択中のアイテムは食べ物ではありません。", visible=True)]

        tp = it.get("taste_profile", {})
        ps = it.get("physical_sensation", {})
        ti = it.get("time_profile", {})
        sy = it.get("synesthesia", {})

        return (
            gr.update(value=it.get("name", "")),
            gr.update(value=it.get("image_path") if it.get("image_path") and os.path.exists(it.get("image_path")) else None),
            gr.update(value=it.get("category", "料理")),
            gr.update(value=it.get("amount", 1)),
            gr.update(value=it.get("description", "")),
            gr.update(value=tp.get("sweetness", 0)),
            gr.update(value=tp.get("saltiness", 0)),
            gr.update(value=tp.get("sourness", 0)),
            gr.update(value=tp.get("bitterness", 0)),
            gr.update(value=tp.get("umami", 0)),
            gr.update(value=tp.get("description", "")),
            gr.update(value=ps.get("temperature", 0.5)),
            gr.update(value=ps.get("astringency", 0)),
            gr.update(value=ps.get("viscosity", 0)),
            gr.update(value=ps.get("weight", 0.5)),
            gr.update(value=ps.get("description", "")),
            gr.update(value=ti.get("top", "")),
            gr.update(value=ti.get("middle", "")),
            gr.update(value=ti.get("last", "")),
            gr.update(value=sy.get("color", "")),
            gr.update(value=sy.get("emotion", "")),
            gr.update(value=sy.get("landscape", "")),
            gr.update(value=it.get("flavor_text", "")),
            gr.update(value=it),
            gr.update(value=f"「{it.get('name')}」のデータを読み込みました。ID: {selected_item_id}", visible=True),
        )
    except Exception as e:
        return empty + [gr.update(value=f"読み込みエラー: {e}", visible=True)]


def handle_load_std_item_to_editor(room_name, selection_idx):
    """インベントリで選択した通常アイテムの情報を作成画面に読み込む"""
    from . import _get_std_inventory_df, gr, os

    if selection_idx is None: return [gr.update()] * 13 + [gr.update(value="読み込むアイテムを一覧から選択してください", visible=True)]

    try:
        std_df = _get_std_inventory_df(room_name)
        row_idx = selection_idx
        if row_idx >= len(std_df): return [gr.update()] * 13 + [gr.update(value="無効な選択です", visible=True)]

        item_id = std_df.iloc[row_idx]["ID"]
        from src.features.item_manager import ItemManager
        im = ItemManager(room_name)
        it = im.get_item(item_id, is_user=True)

        if not it: return [gr.update()] * 13 + [gr.update(value="アイテムデータの取得に失敗しました", visible=True)]

        app = it.get("appearance", {})
        phys = it.get("physical", {})

        return (
            gr.update(value=it.get("name", "")),
            gr.update(value=it.get("image_path") if it.get("image_path") and os.path.exists(it.get("image_path")) else None),
            gr.update(value=it.get("category", "雑貨")),
            gr.update(value=it.get("amount", 1)),
            gr.update(value=it.get("description", "")),
            gr.update(value=app.get("description", "")),
            gr.update(value=app.get("color", "")),
            gr.update(value=app.get("design_detail", "")),
            gr.update(value=phys.get("texture", "")),
            gr.update(value=phys.get("weight", "")),
            gr.update(value=phys.get("temperature", "")),
            gr.update(value=it.get("flavor_text", "")),
            gr.update(value=it), # JSON State 用
            gr.update(value=f"「{it.get('name')}」のデータを読み込みました。ID: {item_id}", visible=True)
        )
    except Exception as e:
        return [gr.update()] * 13 + [gr.update(value=f"読み込みエラー: {e}", visible=True)]


def handle_load_std_item_to_editor_by_id(room_name, selected_item_id, inventory_target="ユーザー"):
    """Dropdown式インベントリで選択中の通常アイテムを作成画面に読み込む。"""
    from . import gr, os

    empty = [gr.update()] * 13
    if inventory_target != "ユーザー":
        return empty + [gr.update(value="編集読込はユーザーの所持品を選択している時だけ使用できます。", visible=True)]
    if not selected_item_id:
        return empty + [gr.update(value="読み込むアイテムをインベントリで選択してください。", visible=True)]

    try:
        from src.features.item_manager import ItemManager
        im = ItemManager(room_name)
        it = im.get_item(selected_item_id, is_user=True)
        if not it:
            return empty + [gr.update(value="アイテムデータの取得に失敗しました。", visible=True)]
        if "taste_profile" in it:
            return empty + [gr.update(value="選択中のアイテムは食べ物です。食べ物フォームで読み込んでください。", visible=True)]

        app = it.get("appearance", {})
        phys = it.get("physical", {})

        return (
            gr.update(value=it.get("name", "")),
            gr.update(value=it.get("image_path") if it.get("image_path") and os.path.exists(it.get("image_path")) else None),
            gr.update(value=it.get("category", "雑貨")),
            gr.update(value=it.get("amount", 1)),
            gr.update(value=it.get("description", "")),
            gr.update(value=app.get("description", "")),
            gr.update(value=app.get("color", "")),
            gr.update(value=app.get("design_detail", "")),
            gr.update(value=phys.get("texture", "")),
            gr.update(value=phys.get("weight", "")),
            gr.update(value=phys.get("temperature", "")),
            gr.update(value=it.get("flavor_text", "")),
            gr.update(value=it),
            gr.update(value=f"「{it.get('name')}」のデータを読み込みました。ID: {selected_item_id}", visible=True),
        )
    except Exception as e:
        return empty + [gr.update(value=f"読み込みエラー: {e}", visible=True)]


def _inventory_edit_form_response(
    item_tabs_update,
    creation_tabs_update,
    status_update,
    std_updates,
    food_updates,
):
    return (item_tabs_update, creation_tabs_update, status_update, *std_updates, *food_updates)


def handle_inventory_edit_to_creation_form(room_name, selected_item_id, inventory_target="ユーザー"):
    """インベントリの編集ボタンから、選択中アイテムを適切な作成フォームへ読み込む。"""
    from . import (
        _inventory_edit_form_response,
        gr,
        handle_load_food_item_to_editor_by_id,
        handle_load_std_item_to_editor_by_id,
    )

    empty_std = [gr.update()] * 14
    empty_food = [gr.update()] * 25

    if inventory_target != "ユーザー":
        msg = "編集はユーザーの所持品を選択している時だけ使用できます。"
        return _inventory_edit_form_response(gr.update(), gr.update(), gr.update(value=msg, visible=True), empty_std, empty_food)
    if not selected_item_id:
        msg = "編集するアイテムをインベントリで選択してください。"
        return _inventory_edit_form_response(gr.update(), gr.update(), gr.update(value=msg, visible=True), empty_std, empty_food)

    try:
        from src.features.item_manager import ItemManager
        im = ItemManager(room_name)
        it = im.get_item(selected_item_id, is_user=True)
        if not it:
            msg = "アイテムデータの取得に失敗しました。"
            return _inventory_edit_form_response(gr.update(), gr.update(), gr.update(value=msg, visible=True), empty_std, empty_food)

        if "taste_profile" in it:
            food_updates = handle_load_food_item_to_editor_by_id(room_name, selected_item_id, inventory_target)
            msg = f"「{it.get('name', 'Unknown')}」を食べ物フォームへ読み込みました。"
            return _inventory_edit_form_response(
                gr.update(selected="item_creation_tab"),
                gr.update(selected="food_item_placeholder_tab"),
                gr.update(value=msg, visible=True),
                empty_std,
                food_updates,
            )

        std_updates = handle_load_std_item_to_editor_by_id(room_name, selected_item_id, inventory_target)
        msg = f"「{it.get('name', 'Unknown')}」を通常アイテムフォームへ読み込みました。"
        return _inventory_edit_form_response(
            gr.update(selected="item_creation_tab"),
            gr.update(selected="std_item_placeholder_tab"),
            gr.update(value=msg, visible=True),
            std_updates,
            empty_food,
        )
    except Exception as e:
        msg = f"読み込みエラー: {e}"
        return _inventory_edit_form_response(gr.update(), gr.update(), gr.update(value=msg, visible=True), empty_std, empty_food)
