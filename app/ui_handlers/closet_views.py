"""クローゼットの参照画像・一覧・詳細表示。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _closet_image_gallery_value(reference_images: list) -> list:
    from . import os

    gallery_items = []
    for rel_path in reference_images or []:
        if rel_path and os.path.exists(rel_path):
            gallery_items.append(rel_path)
    return gallery_items


def _closet_image_dropdown_update(reference_images: list):
    from . import gr

    choices = list(reference_images or [])
    return gr.update(choices=choices, value=choices[0] if choices else None)


def _closet_catalog_selector_update(items: list):
    from . import gr

    choices = [f"{item.get('name', '名称未設定')} [{item.get('part', 'その他')}] [{item.get('id', '')}]" for item in items]
    return gr.update(choices=choices, value=choices[0] if choices else None, interactive=bool(choices))


def _extract_closet_id_from_choice(choice_str):
    if not choice_str:
        return None
    import re
    matches = re.findall(r"\[([^\]]+)\]", str(choice_str))
    return matches[-1] if matches else None


def _render_closet_catalog_table(room_name: str) -> str:
    from . import closet_manager, html

    items = closet_manager.list_closet_items(room_name) if room_name else []
    profile = closet_manager.load_persona_profile(room_name) if room_name else {}
    worn_ids = set((profile.get("current", {}) or {}).get("worn") or [])
    if not items:
        return "<p class='info-text'>着用可能なクローゼット項目はまだありません。</p>"
    rows = []
    for item in items:
        worn = "着用中" if item.get("id") in worn_ids else ""
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(item.get('name', '名称未設定')))}</td>"
            f"<td>{html.escape(str(item.get('part', 'その他')))}</td>"
            f"<td>{html.escape(worn)}</td>"
            f"<td>{html.escape(str(item.get('source', '')))}</td>"
            f"<td>{html.escape(str(item.get('linked_item_id', '')))}</td>"
            f"<td><code>{html.escape(str(item.get('id', '')))}</code></td>"
            "</tr>"
        )
    return (
        "<table class='unified-inventory-table'>"
        "<thead><tr><th>名前</th><th>部位</th><th>状態</th><th>由来</th><th>リンク元</th><th>ID</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody>"
        "</table>"
    )


def _closet_item_detail_markdown(room_name: str, closet_id: str) -> str:
    from . import closet_manager

    item = closet_manager.get_closet_item(room_name, closet_id) if room_name and closet_id else None
    if not item:
        return "クローゼット項目を選択してください。"
    lines = [
        f"### {item.get('name', '名称未設定')}",
        f"- ID: `{item.get('id', '')}`",
        f"- 部位: {item.get('part', 'その他')}",
        f"- 由来: {item.get('source', '')}",
    ]
    if item.get("linked_item_id"):
        lines.append(f"- リンク元アイテムID: `{item.get('linked_item_id')}`")
    if item.get("description"):
        lines.extend(["", item.get("description")])
    if item.get("reference_image"):
        lines.append(f"\n参照画像: `{item.get('reference_image')}`")
    tags = item.get("tags") or []
    if tags:
        lines.append(f"タグ: {', '.join(tags)}")
    return "\n".join(lines)


def _current_outfit_markdown(room_name: str) -> str:
    from . import closet_manager

    if not room_name:
        return "現在の装い: ルーム未選択"
    profile = closet_manager.load_persona_profile(room_name)
    current = profile.get("current", {}) or {}
    worn_ids = current.get("worn") or []
    lines = ["### 現在の装い"]
    note = str(current.get("note") or "").strip()
    lines.append(f"メモ: {note}" if note else "メモ: （未入力）")
    if not worn_ids:
        lines.append("着用中: （なし）")
        return "\n".join(lines)
    lines.append("着用中:")
    for closet_id in worn_ids:
        item = closet_manager.get_closet_item(room_name, closet_id)
        if item:
            lines.append(f"- {item.get('name')} [{item.get('part')}] `{closet_id}`")
    return "\n".join(lines)


def load_closet_catalog_ui(room_name: str):
    """Load closet catalog values for the item tab."""
    from . import (
        _closet_catalog_selector_update,
        _closet_item_detail_markdown,
        _current_outfit_markdown,
        _ensure_output_count,
        _render_closet_catalog_table,
        closet_manager,
        gr,
        traceback,
    )

    if not room_name:
        return _ensure_output_count(
            ("<p class='info-text'>ルームを選択してください。</p>", gr.update(choices=[], value=None, interactive=False), "クローゼット項目を選択してください。", "", "現在の装い: ルーム未選択", "クローゼット: ルーム未選択"),
            6,
        )
    try:
        items = closet_manager.list_closet_items(room_name)
        profile = closet_manager.load_persona_profile(room_name)
        current = profile.get("current", {}) or {}
        selected = items[0].get("id") if items else None
        return _ensure_output_count(
            (
                _render_closet_catalog_table(room_name),
                _closet_catalog_selector_update(items),
                _closet_item_detail_markdown(room_name, selected),
                current.get("note", ""),
                _current_outfit_markdown(room_name),
                "クローゼット: 読み込み済み",
            ),
            6,
        )
    except Exception as e:
        traceback.print_exc()
        return _ensure_output_count((gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), f"クローゼット: 読み込み失敗 ({e})"), 6)


def handle_closet_catalog_selection(room_name: str, choice_str: str):
    from . import _closet_item_detail_markdown, _extract_closet_id_from_choice

    closet_id = _extract_closet_id_from_choice(choice_str)
    return closet_id, _closet_item_detail_markdown(room_name, closet_id)
