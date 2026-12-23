"""API使用量の期間集計とサイドバー・詳細表示。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _get_usage_period_aggregates() -> list[tuple[str, dict]]:
    from . import usage_ledger

    return [
        (period, usage_ledger.aggregate(period))
        for period in ("today", "week", "month")
    ]


def handle_refresh_usage_summary() -> str:
    """サイドバー用のAPI使用量概算を一行で更新する。"""
    from . import (
        _format_usage_summary_compact,
        _get_usage_period_aggregates,
        _usage_table_cell,
        traceback,
    )

    try:
        return _format_usage_summary_compact(_get_usage_period_aggregates())
    except Exception as e:
        traceback.print_exc()
        return f'<span class="usage-summary-compact">⚠️ 読み込み失敗: {_usage_table_cell(e)}</span>'


def open_usage_detail():
    """API使用量の詳細を既存のドキュメントビューアーへ表示する。"""
    from . import _format_usage_summary_detail, _get_usage_period_aggregates, gr, traceback

    try:
        content = _format_usage_summary_detail(_get_usage_period_aggregates())
    except Exception as e:
        traceback.print_exc()
        content = f"# 📊 API使用量の概算\n\n⚠️ 使用量概算の読み込みに失敗しました: {e}"
    return gr.update(visible=True), content
