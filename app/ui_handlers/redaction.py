"""伏せ字ルールの表示・編集と表示用テキストへの適用。"""

from typing import Dict, List, Optional, Tuple

import gradio as gr
import pandas as pd

# パッケージ側で差し替えられる依存は、初期化後の呼び出し時に取得する。


def _create_redaction_df_from_rules(rules: List[Dict]) -> pd.DataFrame:
    """
    ルールの辞書リストから、UI表示用のDataFrameを作成するヘルパー関数。
    この関数で、キーと列名のマッピングを完結させる。
    """
    from . import pd

    if not rules:
        return pd.DataFrame(columns=["元の文字列 (Find)", "置換後の文字列 (Replace)", "背景色"])
    df_data = [
        {
            "元の文字列 (Find)": r.get("find", ""),
            "置換後の文字列 (Replace)": r.get("replace", ""),
            "背景色": r.get("color", "#FFFF00")
        } for r in rules
    ]
    return pd.DataFrame(df_data)


def _apply_redaction_rules_to_display_content(content: str, rules: List[Dict]) -> str:
    from . import html, re

    if not content or not rules:
        return content
    redacted = content
    for rule in rules:
        find_str = rule.get("find")
        if not find_str:
            continue
        replace_str = rule.get("replace", "")
        color = rule.get("color")
        escaped_replace = html.escape(str(replace_str))
        replacement = f'<span style="background-color: {color};">{escaped_replace}</span>' if color else escaped_replace
        if rule.get("regex"):
            try:
                redacted = re.sub(str(find_str), replacement, redacted)
            except re.error:
                redacted = redacted.replace(html.escape(str(find_str)), replacement)
        else:
            redacted = redacted.replace(html.escape(str(find_str)), replacement)
    return redacted


def handle_redaction_rule_select(rules_df: pd.DataFrame, evt: gr.SelectData) -> Tuple[Optional[int], str, str, str]:
    """DataFrameの行が選択されたときに、その内容を編集フォームに表示する。"""
    if not evt.index:
        # 選択が解除された場合
        return None, "", "", "#FFFF00"
    try:
        selected_index = evt.index[0]
        if rules_df is None or not (0 <= selected_index < len(rules_df)):
             return None, "", "", "#FFFF00"

        selected_row = rules_df.iloc[selected_index]
        find_text = selected_row.get("元の文字列 (Find)", "")
        replace_text = selected_row.get("置換後の文字列 (Replace)", "")
        color = selected_row.get("背景色", "#FFFF00")
        # 選択された行のインデックスを返す
        return selected_index, str(find_text), str(replace_text), str(color)
    except (IndexError, KeyError) as e:
        print(f"ルール選択エラー: {e}")
        return None, "", "", "#FFFF00"


def handle_add_or_update_redaction_rule(
    current_rules: List[Dict],
    selected_index: Optional[int],
    find_text: str,
    replace_text: str,
    color: str
) -> Tuple[pd.DataFrame, List[Dict], None, str, str, str]:
    """ルールを追加または更新し、ファイルに保存してUIを更新する。"""
    from . import _create_redaction_df_from_rules, config_manager, gr

    find_text = find_text.strip()
    replace_text = replace_text.strip()

    if not find_text:
        gr.Warning("「元の文字列」は必須です。")
        df = _create_redaction_df_from_rules(current_rules)
        return df, current_rules, selected_index, find_text, replace_text, color

    if current_rules is None:
        current_rules = []

    new_rule = {"find": find_text, "replace": replace_text, "color": color}

    # 更新モード
    if selected_index is not None and 0 <= selected_index < len(current_rules):
        # findの値が、自分以外のルールで既に使われていないかチェック
        for i, rule in enumerate(current_rules):
            if i != selected_index and rule["find"] == find_text:
                gr.Warning(f"ルール「{find_text}」は既に存在します。")
                df = _create_redaction_df_from_rules(current_rules)
                return df, current_rules, selected_index, find_text, replace_text, color
        current_rules[selected_index] = new_rule
        gr.Info(f"ルール「{find_text}」を更新しました。")
    # 新規追加モード
    else:
        if any(rule["find"] == find_text for rule in current_rules):
            gr.Warning(f"ルール「{find_text}」は既に存在します。更新する場合はリストから選択してください。")
            df = _create_redaction_df_from_rules(current_rules)
            return df, current_rules, selected_index, find_text, replace_text, color
        current_rules.append(new_rule)
        gr.Info(f"新しいルール「{find_text}」を追加しました。")

    config_manager.save_redaction_rules(current_rules)

    df_for_ui = _create_redaction_df_from_rules(current_rules)

    return df_for_ui, current_rules, None, "", "", "#62827e"


def handle_delete_redaction_rule(
    current_rules: List[Dict],
    selected_index: Optional[int]
) -> Tuple[pd.DataFrame, List[Dict], None, str, str, str]:
    """選択されたルールを削除する。"""
    from . import _create_redaction_df_from_rules, config_manager, gr

    if current_rules is None:
        current_rules = []

    if selected_index is None or not (0 <= selected_index < len(current_rules)):
        gr.Warning("削除するルールをリストから選択してください。")
        df = _create_redaction_df_from_rules(current_rules)
        return df, current_rules, None, "", "", "#62827e"

    # Pandasの.dropではなく、Pythonのdel文でリストの要素を直接削除する
    deleted_rule_name = current_rules[selected_index]["find"]
    del current_rules[selected_index]

    config_manager.save_redaction_rules(current_rules)
    gr.Info(f"ルール「{deleted_rule_name}」を削除しました。")

    df_for_ui = _create_redaction_df_from_rules(current_rules)

    # フォームと選択状態をリセット
    return df_for_ui, current_rules, None, "", "", "#62827e"
