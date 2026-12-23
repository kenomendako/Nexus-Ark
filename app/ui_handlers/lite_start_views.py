"""Lite入口の表示切替。"""


def handle_lite_start_choice(mode: str):
    """Liteの入口で選んだ使い方だけを開き、もう一方を閉じる。"""
    from . import gr

    independent = str(mode or "") == "independent"
    return (
        gr.update(open=not independent),
        gr.update(open=independent),
        gr.update(open=independent, visible=independent),
    )


def handle_lite_start_connected():
    from . import handle_lite_start_choice

    return handle_lite_start_choice("connected")


def handle_lite_start_independent():
    from . import handle_lite_start_choice

    return handle_lite_start_choice("independent")
