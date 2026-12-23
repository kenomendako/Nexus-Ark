"""表の行選択。"""

from typing import Optional

import gradio as gr
import pandas as pd


def handle_row_selection(df: pd.DataFrame, evt: gr.SelectData) -> Optional[int]:
    """【教訓21】DataFrameの行選択イベントを処理し、選択された行のインデックスを返す汎用ハンドラ。"""
    return evt.index[0] if evt.index else None
