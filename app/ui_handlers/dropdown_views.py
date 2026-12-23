"""ドロップダウンの値補完とノート選択。"""

import gradio as gr


def _ensure_value_in_choices(choices: list, value) -> list:
    """valueがchoicesに含まれない場合、先頭に追加したリストを返す。"""
    if value and value not in choices:
        return [value] + list(choices)
    return list(choices)


def _get_safe_dropdown_update(room_name: str, note_type: str, default_filename: str) -> gr.update:
    """ドロップダウンの選択肢に値が含まれているか確認し、安全な更新オブジェクトを返すヘルパー"""
    from . import gr, room_manager

    choices = room_manager.get_note_files(room_name, note_type)
    if default_filename in choices:
        return gr.update(choices=choices, value=default_filename)
    elif choices:
        return gr.update(choices=choices, value=choices[0]) # デフォルトがない場合は先頭
    else:
        # 選択肢がない場合はNoneにする（警告回避）
        return gr.update()
