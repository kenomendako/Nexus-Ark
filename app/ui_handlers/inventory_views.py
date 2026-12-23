"""統合インベントリの一覧表示と選択値の対応。"""

from typing import Any, Dict, List

import gradio as gr

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _render_unified_inventory_table(rows: List[Dict[str, Any]]) -> str:
    """統合インベントリを軽量なHTMLテーブルとして描画する。"""
    from . import html

    if not rows:
        return "<p class='info-text'>インベントリにアイテムはありません。</p>"

    rendered_rows = []
    for row in rows:
        rendered_rows.append(
            "<tr>"
            f"<td>{html.escape(str(row.get('名前', '')))}</td>"
            f"<td>{html.escape(str(row.get('カテゴリ', '')))}</td>"
            f"<td>{html.escape(str(row.get('個数', '')))}</td>"
            f"<td>{html.escape(str(row.get('タイプ', '')))}</td>"
            f"<td>{html.escape(str(row.get('作成者', '')))}</td>"
            f"<td>{html.escape(str(row.get('状態', '')))}</td>"
            f"<td><code>{html.escape(str(row.get('ID', '')))}</code></td>"
            "</tr>"
        )

    return (
        "<table class='unified-inventory-table'>"
        "<thead><tr><th>名前</th><th>カテゴリ</th><th>個数</th><th>タイプ</th>"
        "<th>作成者</th><th>状態</th><th>ID</th></tr></thead>"
        f"<tbody>{''.join(rendered_rows)}</tbody>"
        "</table>"
    )


def _unified_inventory_selector_update(rows: List[Dict[str, Any]]):
    from . import gr

    choices = [
        f"{row.get('名前', 'Unknown')} (x{row.get('個数', 1)}) [{row.get('ID', '')}]"
        for row in rows
    ]
    return gr.update(choices=choices, value=None, interactive=bool(choices))


def handle_refresh_unified_inventory(room_name, target):
    """統合インベントリの一覧を軽量HTMLとして取得する。"""
    from . import _get_unified_inventory_rows, _render_unified_inventory_table

    rows = _get_unified_inventory_rows(room_name, target)
    return _render_unified_inventory_table(rows)


def handle_refresh_unified_inventory_with_selector(room_name, target):
    """統合インベントリの表示と選択Dropdownを同時に更新する。"""
    from . import (
        _get_unified_inventory_rows,
        _render_unified_inventory_table,
        _unified_inventory_selector_update,
    )

    rows = _get_unified_inventory_rows(room_name, target)
    return _render_unified_inventory_table(rows), _unified_inventory_selector_update(rows)


def handle_inventory_item_selection(choice_str):
    """インベントリDropdownの選択時にアイテムIDを保持する。"""
    from . import _extract_id_from_choice, gr

    item_id = _extract_id_from_choice(choice_str)
    if not item_id:
        return None, None, gr.update()
    item_name = str(choice_str).split(" [", 1)[0]
    return None, item_id, gr.update(value=f"📍 選択中: {item_name}", visible=True)


def handle_inventory_row_selection(df, evt: gr.SelectData):
    """インベントリの行選択時にインデックスを保持する"""
    from . import gr

    if evt.index is None or len(evt.index) < 1:
        return None, None, gr.update()

    row_idx = evt.index[0]
    try:
        item_id = df.iloc[row_idx]["ID"]
        item_name = df.iloc[row_idx]["名前"]
        status_msg = f"📍 選択中: {item_name}"
        return row_idx, item_id, gr.update(value=status_msg, visible=True)
    except:
        return row_idx, None, gr.update()


def _extract_id_from_choice(choice_str):
    if not choice_str or choice_str == "(なし)": return None
    import re
    # より柔軟な抽出 (後方に場所名などが付いていても良いように $ を削除)
    # 形式1: ... | ID:id (場所アイテムなど)
    m1 = re.search(r' \| ID:([a-f0-9\-]+)', choice_str)
    if m1: return m1.group(1)

    # 形式2: ... [id] (所持品など)
    m2 = re.search(r'\[([a-f0-9\-]+)\]', choice_str)
    return m2.group(1) if m2 else None
