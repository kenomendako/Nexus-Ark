"""既存の索引progressメッセージを成功・保留・部分完了・失敗へ分類する。

索引へのI/Oは行わず、既存3要素progress契約を変更しない。
"""


def classify_index_message(message: str) -> str:
    text = str(message or "").strip()
    if not text:
        return "failure"
    if any(marker in text for marker in ("保留", "完全再構築待ち")):
        return "held"
    if any(marker in text for marker in ("途中保存", "部分完了")):
        return "partial"
    if text.startswith("⚠️") or any(
        marker in text for marker in ("失敗", "エラー", "中止", "中断", "日次上限")
    ):
        return "failure"
    return "success"
