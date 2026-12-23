"""外部会話インポートのスレッド選択表示。"""

import gradio as gr

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def handle_claude_thread_selection(choices_list: list, selected_ids: list) -> gr.update:
    """
    Claudeの会話スレッドが選択されたとき、そのタイトルをルーム名テキストボックスにコピーする。
    multiselect=Trueに対応し、最後に選択された（リストの最後の）スレッドのタイトルを使用する。
    """
    from . import gr

    if not selected_ids:
        return gr.update()

    # 最後に選択されたIDを取得 (Gradioのmultiselect listは値のリスト)
    target_id = selected_ids[-1] if isinstance(selected_ids, list) else selected_ids

    for name, uuid in choices_list:
        if uuid == target_id:
            return gr.update(value=name)
    return gr.update()


def handle_chatgpt_thread_selection(choices_list: list, selected_ids: list) -> gr.update:
    """
    会話スレッドが選択されたとき、そのタイトルをルーム名テキストボックスにコピーする。
    multiselect=Trueに対応し、最後に選択された（リストの最後の）スレッドのタイトルを使用する。
    """
    from . import gr

    try:
        if not selected_ids:
            return gr.update()

        # 最後に選択されたIDを取得 (multiselectのリスト順序は選択順とは限らないが、Gradioの仕様による)
        # ここではリストの最後の要素を「主」として扱う
        target_id = selected_ids[-1]

        # choices_listの中から、IDが一致するもののタイトルを探す
        for title, convo_id in choices_list:
            if convo_id == target_id:
                return gr.update(value=title)

    except Exception as e:
        print(f"[WARNING] handle_chatgpt_thread_selection failed: {e}")
        return gr.update()

    return gr.update() # 見つからなかった場合は何もしない
