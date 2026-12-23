"""ターン料金の表示。"""

from typing import Optional


def _estimate_turn_cost(usage: dict) -> Optional[dict]:
    from . import pricing

    return pricing.estimate_turn_cost(usage)


def _format_usd_estimate(value: float) -> str:
    from . import pricing

    return pricing.format_usd_estimate(value)


def _format_turn_cost_display(usage: dict) -> str:
    from . import _estimate_turn_cost, _format_usd_estimate

    estimate = _estimate_turn_cost(usage)
    if not estimate:
        if usage.get("model_name") or usage.get("model"):
            return " / 💰 概算なし（料金・使用量未確認）"
        return ""
    basis = estimate.get("cost_estimate_basis")
    if basis == "provider_reported":
        display = f" / 💰 OpenRouter報告 ${float(estimate['cost']):.6f}"
    elif basis == "vertex_list_before_credits":
        display = f" / 💰 概算（クレジット適用前） {_format_usd_estimate(float(estimate['cost']))}"
    else:
        display = f" / 💰 概算 {_format_usd_estimate(float(estimate['cost']))}"
    savings = float(estimate.get("savings") or 0.0)
    if estimate.get("is_registration"):
        suffix = "（新規登録ターン）" if estimate.get("storage_excluded") else "（登録コスト）"
    elif savings > 0:
        suffix = f"（節約 {_format_usd_estimate(savings)}）"
    else:
        suffix = ""
    if estimate.get("storage_excluded"):
        suffix += "（保存料別）"
    if estimate.get("is_paid") is False:
        suffix += "（無料キー・課金なし／参考）"
    if suffix:
        return f"{display}{suffix}"
    return display
