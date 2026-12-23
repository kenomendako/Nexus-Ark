"""所持品からクローゼット登録欄への入力補助。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _get_inventory_item_for_closet(room_name: str, target: str, item_id: str):
    from src.features.item_manager import ItemManager
    if not room_name or not item_id:
        return None
    im = ItemManager(room_name)
    return im.get_item(item_id, is_user=(target == "ユーザー"))


def _inventory_item_description(item: dict) -> str:
    values = []
    for key in ("description", "base_info", "flavor_text"):
        value = str(item.get(key) or "").strip()
        if value:
            values.append(value)
    appearance = item.get("appearance") if isinstance(item.get("appearance"), dict) else {}
    for key in ("description", "design", "texture"):
        value = str(appearance.get(key) or "").strip()
        if value:
            values.append(value)
    return "\n".join(dict.fromkeys(values))


def handle_prepare_closet_bridge(room_name: str, target: str, item_id: str):
    from . import (
        _ensure_output_count,
        _get_inventory_item_for_closet,
        _inventory_item_description,
        gr,
    )

    item = _get_inventory_item_for_closet(room_name, target, item_id)
    if not item:
        return _ensure_output_count(("", "", "", gr.update(value="⚠️ アイテムを選択してください", visible=True)), 4)
    tags = [str(item.get("category") or "").strip()] if item.get("category") else []
    return _ensure_output_count(
        (
            item.get("name", ""),
            _inventory_item_description(item),
            ", ".join(tags),
            gr.update(value="クローゼット登録用に入力しました。", visible=True),
        ),
        4,
    )
