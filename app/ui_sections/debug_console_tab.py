"""デバッグコンソールのレイアウト。"""

import gradio as gr


def build_debug_console_tab() -> dict:
    """デバッグコンソールを構築し、本体の配線で使う部品を返す。"""
    with gr.TabItem("デバッグコンソール", id="debug_console", key="top_tab_debug_console"):
        gr.Markdown("## デバッグコンソール\nアプリケーションの内部的な動作ログ（ターミナルに出力される内容）をここに表示します。")
        debug_console_output = gr.Textbox(
            label="コンソール出力",
            lines=30,
            interactive=False,
            autoscroll=True
        )
        clear_debug_console_button = gr.Button("コンソールをクリア", variant="secondary")

    return {
        "debug_console_output": debug_console_output,
        "clear_debug_console_button": clear_debug_console_button,
    }
