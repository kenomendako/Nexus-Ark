"""API使用量の集計結果をサイドバーと詳細画面向けに整形する。"""

import datetime
from typing import Any

import pricing


def _format_token_number(value: Any) -> str:
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        number = 0
    if number <= 0:
        return "-"
    return f"{number / 1000:.1f}k" if number >= 1000 else str(number)


def _usage_provider_label(provider: str) -> str:
    return {
        "anthropic": "Anthropic",
        "openai": "OpenAI",
        "openrouter": "OpenRouter",
        "vertex": "Vertex AI",
        "mixed": "複数接続先",
        "gemini_implicit": "Gemini暗黙",
        "gemini_explicit": "Gemini明示",
        "gemini_image": "Gemini画像",
        "openai_image": "OpenAI画像",
        "pollinations_image": "Pollinations画像",
        "huggingface_image": "Hugging Face画像",
    }.get(str(provider or ""), str(provider or "不明"))


def _usage_source_label(source: str) -> str:
    return {
        "chat": "本処理",
        "autonomous": "自律",
        "internal": "内部処理",
        "delegation": "委任",
        "image": "画像生成",
        "travel": "お出かけ",
    }.get(str(source or ""), str(source or "不明"))


def _usage_table_cell(value: object) -> str:
    """API使用量のMarkdown表で区切り文字が列を壊さないようにする。"""
    return str(value or "-").replace("|", "\\|").replace("\n", " ")


def _usage_bucket_amount(data: dict) -> str:
    amount = pricing.format_usd_estimate(float(data.get("cost") or 0.0))
    unknown = int(data.get("unknown_price_count") or 0)
    if unknown:
        return f"{amount}＋不明{unknown}件" if float(data.get("cost") or 0.0) else f"不明{unknown}件"
    return amount


def _usage_period_label(period: str, aggregate: dict, *, include_month: bool = False) -> str:
    label = str(aggregate.get("period_label") or period)
    if include_month and period == "month":
        label = f"{label}（{datetime.datetime.now().month}月）"
    return label


def _format_usage_detail_card(period: str, aggregate: dict) -> str:
    label = _usage_period_label(period, aggregate, include_month=True)
    count = int(aggregate.get("count") or 0)

    lines = [f"### {label}"]
    if count <= 0:
        lines.append("まだ記録がありません。")
        return "\n".join(lines)
    unknown_price_count = int(aggregate.get("unknown_price_count") or 0)
    if unknown_price_count:
        lines.append(f"⚠️ 金額不明: **{unknown_price_count}件**（既知額へは加算していません）")

    # 内訳（用途別・モデル別・プロバイダ別）は有料キー分のみ集計される。
    # 有料利用が無い期間は見出しだけが浮いて次セクションと紛らわしいため、明示する。
    if float(aggregate.get("total_cost_paid") or 0.0) <= 0.0 and not (aggregate.get("by_model") or {}):
        free_cost = pricing.format_usd_estimate(float(aggregate.get("total_cost_free") or 0.0))
        lines.append(f"この期間は有料キーの利用がありません（無料キー参考: {free_cost}・{count}回）。")
        return "\n".join(lines)

    by_source = aggregate.get("by_source") or {}
    if by_source:
        lines.extend(["", "#### 用途別", "| 用途 | 概算（有料キー） |", "|---|---:|"])
        for source, data in sorted(by_source.items()):
            lines.append(
                f"| {_usage_table_cell(_usage_source_label(source))} | "
                f"{_usage_bucket_amount(data)} |"
            )

    by_model = aggregate.get("by_model") or {}
    if by_model:
        lines.extend([
            "",
            "#### モデル別",
            "| モデル | プロバイダ | 概算 | 節約 | 回数 | 入力 | 出力 |",
            "|---|---|---:|---:|---:|---:|---:|",
        ])
        for model, data in sorted(by_model.items(), key=lambda item: float(item[1].get("cost") or 0.0), reverse=True):
            lines.append(
                f"| `{_usage_table_cell(model)}` | "
                f"{_usage_table_cell(_usage_provider_label(data.get('provider', '')))} | "
                f"{_usage_bucket_amount(data)} | "
                f"{pricing.format_usd_estimate(max(0.0, float(data.get('savings') or 0.0)))} | "
                f"{int(data.get('count') or 0)} | {_format_token_number(data.get('prompt_tokens'))} | "
                f"{_format_token_number(data.get('completion_tokens'))} |"
            )

    by_provider = aggregate.get("by_provider") or {}
    if by_provider:
        lines.extend(["", "#### プロバイダ別", "| プロバイダ | 概算 | 節約 |", "|---|---:|---:|"])
        for provider, data in sorted(by_provider.items()):
            lines.append(
                f"| {_usage_table_cell(_usage_provider_label(provider))} | "
                f"{_usage_bucket_amount(data)} | "
                f"{pricing.format_usd_estimate(max(0.0, float(data.get('savings') or 0.0)))} |"
            )
    return "\n".join(lines)


def _format_usage_compact_cost(value: object) -> str:
    amount = float(value or 0.0)
    if amount == 0:
        return "$0.00"
    if abs(amount) < 0.01:
        return pricing.format_usd_estimate(amount)
    return f"≈${amount:.2f}"


def _format_usage_summary_compact(period_aggregates: list[tuple[str, dict]]) -> str:
    items = []
    for period, aggregate in period_aggregates:
        label = _usage_period_label(period, aggregate)
        # 有料キー基準の金額のみ表示（`or`での無料額フォールバックは誤表示になるため禁止）
        amount = _format_usage_compact_cost(aggregate.get("total_cost_paid") or 0.0)
        unknown = int(aggregate.get("unknown_price_count") or 0)
        if unknown:
            amount += f"＋金額不明{unknown}件"
        items.append(
            f'<span class="usage-summary-period">{_usage_table_cell(label)} '
            f'<span class="usage-summary-amount">{amount}</span></span>'
        )
    return f'<span class="usage-summary-compact">{"".join(items)}</span>'


def _format_usage_summary_detail(period_aggregates: list[tuple[str, dict]]) -> str:
    parts = [
        "# 📊 API使用量の概算",
        "",
        "## 概算サマリー",
        "| 期間 | 概算（有料キー） | 金額不明 | 節約 | 無料キー参考 | 回数 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for period, aggregate in period_aggregates:
        # 注意: `or` フォールバック禁止。有料額0のとき無料額を「有料キー」列に
        # 出してしまい、「今日 > 今週」のような矛盾表示になる実害があった（2026-07-10）。
        parts.append(
            f"| {_usage_table_cell(_usage_period_label(period, aggregate, include_month=True))} | "
            f"{pricing.format_usd_estimate(float(aggregate.get('total_cost_paid') or 0.0))} | "
            f"{int(aggregate.get('unknown_price_count') or 0)}件 | "
            f"{pricing.format_usd_estimate(max(0.0, float(aggregate.get('total_savings_paid') or 0.0)))} | "
            f"{pricing.format_usd_estimate(float(aggregate.get('total_cost_free') or 0.0))} | "
            f"{int(aggregate.get('count') or 0)} |"
        )
    for period, aggregate in period_aggregates:
        parts.extend(["", _format_usage_detail_card(period, aggregate)])
    parts.extend([
        "",
        "---",
        "⚠️ 概算は接続先別の登録料金で計算します。料金不明分は合計に含みません。Vertexはクレジット適用前、明示キャッシュの保存料は別です。",
        "本処理・自律・内部処理・委任・画像生成・お出かけを集計し、金額は有料キー基準、無料キー分は参考表示です。",
        "料金・使用量が未確認の呼出は0円とみなさず、既知額とは別に件数を表示します。",
        "画像生成は登録済みモデルの代表的な1枚単価で概算し、単価未登録モデルは金額0で回数だけ記録します。",
        "音声合成（TTS）は集計に含みません。料金不明のテキスト・ローカル呼出は件数だけ記録し、概算額の合計には加算しません。最終的な請求は各プロバイダの画面で確認してください。",
    ])
    return "\n".join(parts)
