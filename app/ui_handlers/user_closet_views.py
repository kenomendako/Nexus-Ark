"""ユーザーの共通・ルーム別クローゼット表示。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _user_closet_scope_for_room(room_name: str) -> str:
    from . import closet_manager

    return "common" if closet_manager.is_user_closet_common(room_name) else "room"


def _user_closet_items(scope: str, room_name: str) -> list:
    from . import closet_manager

    return closet_manager.list_user_closet_items_for_scope(scope, room_name)


def _user_closet_profile(scope: str, room_name: str) -> dict:
    from . import closet_manager

    return closet_manager.load_user_profile_for_scope(scope, room_name)


def _user_closet_selector_update(items: list):
    from . import gr

    choices = [f"{item.get('name', '名称未設定')} [{item.get('part', 'その他')}] [{item.get('id', '')}]" for item in items]
    return gr.update(choices=choices, value=choices[0] if choices else None, interactive=bool(choices))


def _render_user_closet_table(scope: str, room_name: str) -> str:
    from . import _user_closet_items, _user_closet_profile, html

    items = _user_closet_items(scope, room_name)
    profile = _user_closet_profile(scope, room_name)
    worn_ids = set((profile.get("current", {}) or {}).get("worn") or [])
    if not items:
        return "<p class='info-text'>ユーザークローゼット項目はまだありません。</p>"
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


def _user_closet_detail_markdown(scope: str, room_name: str, closet_id: str) -> str:
    from . import closet_manager

    item = closet_manager.get_user_closet_item(scope, room_name, closet_id) if closet_id else None
    if not item:
        return "ユーザークローゼット項目を選択してください。"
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


def _user_current_outfit_markdown(scope: str, room_name: str) -> str:
    from . import _user_closet_profile, closet_manager

    profile = _user_closet_profile(scope, room_name)
    current = profile.get("current", {}) or {}
    worn_ids = current.get("worn") or []
    lines = ["### ユーザーの現在の装い"]
    note = str(current.get("note") or "").strip()
    lines.append(f"メモ: {note}" if note else "メモ: （未入力）")
    if not worn_ids:
        lines.append("着用中: （なし）")
        return "\n".join(lines)
    lines.append("着用中:")
    for closet_id in worn_ids:
        item = closet_manager.get_user_closet_item(scope, room_name, closet_id)
        if item:
            lines.append(f"- {item.get('name')} [{item.get('part')}] `{closet_id}`")
    return "\n".join(lines)


def _load_user_closet_scope_values(scope: str, room_name: str, status: str):
    from . import (
        _closet_image_dropdown_update,
        _closet_image_gallery_value,
        _render_user_closet_table,
        _user_closet_detail_markdown,
        _user_closet_items,
        _user_closet_profile,
        _user_closet_selector_update,
        _user_current_outfit_markdown,
    )

    profile = _user_closet_profile(scope, room_name)
    base = profile.get("base", {}) or {}
    images = base.get("reference_images") or []
    items = _user_closet_items(scope, room_name)
    selected = items[0].get("id") if items else None
    return (
        bool(profile.get("enabled", False)),
        base.get("description", ""),
        _closet_image_gallery_value(images),
        _closet_image_dropdown_update(images),
        _render_user_closet_table(scope, room_name),
        _user_closet_selector_update(items),
        _user_closet_detail_markdown(scope, room_name, selected),
        (profile.get("current", {}) or {}).get("note", ""),
        _user_current_outfit_markdown(scope, room_name),
        status,
    )


def load_user_closet_common_ui():
    from . import _ensure_output_count, _load_user_closet_scope_values, gr, traceback

    try:
        return _ensure_output_count(_load_user_closet_scope_values("common", "", "ユーザー外見（共通）: 読み込み済み"), 10)
    except Exception as e:
        traceback.print_exc()
        return _ensure_output_count((False, "", [], gr.update(choices=[], value=None), gr.update(), gr.update(), gr.update(), "", gr.update(), f"ユーザー外見（共通）: 読み込み失敗 ({e})"), 10)


def load_user_closet_room_ui(room_name: str):
    from . import (
        _ensure_output_count,
        _load_user_closet_scope_values,
        closet_manager,
        gr,
        traceback,
    )

    if not room_name:
        return _ensure_output_count((True,) + (gr.update(),) * 9 + ("ユーザー外見（このルーム）: ルーム未選択", gr.update()), 12)
    try:
        use_common = closet_manager.is_user_closet_common(room_name)
        scope = "common" if use_common else "room"
        status = "ユーザー外見（このルーム）: 共通設定を表示中" if use_common else "ユーザー外見（このルーム）: ルーム専用設定を表示中"
        values = _load_user_closet_scope_values(scope, room_name, status)
        interactive = not use_common
        return _ensure_output_count(
            (
                use_common,
                gr.update(value=values[0], interactive=interactive),
                gr.update(value=values[1], interactive=interactive),
                values[2],
                values[3],
                values[4],
                values[5],
                values[6],
                gr.update(value=values[7], interactive=interactive),
                values[8],
                values[9],
                gr.update(interactive=interactive),
            ),
            12,
        )
    except Exception as e:
        traceback.print_exc()
        return _ensure_output_count((gr.update(),) * 10 + (f"ユーザー外見（このルーム）: 読み込み失敗 ({e})", gr.update()), 12)


def handle_user_closet_selection(scope: str, room_name: str, choice_str: str):
    from . import _extract_closet_id_from_choice, _user_closet_detail_markdown

    closet_id = _extract_closet_id_from_choice(choice_str)
    return closet_id, _user_closet_detail_markdown(scope, room_name, closet_id)
