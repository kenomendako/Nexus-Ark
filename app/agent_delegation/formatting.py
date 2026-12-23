"""委任のレビュー文面、判定、SDK メッセージの表示用変換。"""

from __future__ import annotations

import re
from typing import Any


def _extract_llm_text(response: Any) -> str:
    """invoke_internal_llm のレスポンス（AIMessage 等）から本文テキストを取り出す。"""
    content = getattr(response, "content", response)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("text"):
                parts.append(str(block.get("text")))
        return "".join(parts)
    return str(content or "")


def _parse_review_verdict(text: str) -> str:
    """レビュー本文から PASS / REVISE を頑健に拾う。読めなければ unknown。"""
    for line in str(text or "").splitlines():
        stripped = line.strip()
        if re.match(r"^VERDICT\s*:", stripped, flags=re.IGNORECASE):
            upper = stripped.upper()
            if re.search(r"\bPASS\b", upper):
                return "pass"
            if re.search(r"\bREVISE\b", upper):
                return "revise"
    for line in str(text or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("判定"):
            upper = stripped.upper()
            if "PASS" in upper:
                return "pass"
            if "REVISE" in upper:
                return "revise"
    upper_all = str(text or "").upper()
    if "REVISE" in upper_all:
        return "revise"
    if "PASS" in upper_all:
        return "pass"
    return "unknown"


def _build_review_clarification_prompt(review_text: str) -> str:
    return (
        "前回のレビュー出力から判定を機械的に読み取れませんでした。\n"
        "次のレビュー本文を読み、PASS か REVISE のどちらか一語だけで判定し直してください。\n\n"
        f"# レビュー本文\n{str(review_text or '').strip()}\n\n"
        "出力は PASS または REVISE の一語のみ。"
    )


def _build_revise_description(task: dict[str, Any], feedback: str, iteration: int) -> str:
    description = str(task.get("task_description") or "").strip()
    expected = str(task.get("expected_output") or "").strip()
    summary = str(task.get("summary") or "").strip() or "（前回の成果の要約が空でした）"
    expected_block = f"\n# 期待アウトプット（再掲）\n{expected}\n" if expected else ""
    return (
        f"{description}\n\n"
        f"--- これは前回の委任の「直し」です（{iteration}巡目）---\n"
        f"# 前回の成果（要約）\n{summary}\n\n"
        f"# 直すべき点（レビュー指摘）\n{feedback.strip()}\n"
        f"{expected_block}\n"
        "前回の成果を土台に、上記の指摘を反映して期待アウトプットを満たすよう仕上げてください。"
    )


def _collect_text(message: Any) -> str:
    parts: list[str] = []
    for block in getattr(message, "content", []) or []:
        text = getattr(block, "text", None)
        if text:
            parts.append(str(text))
    return "".join(parts)


def _collect_tool_uses(message: Any) -> list[dict[str, Any]]:
    tool_uses = []
    for block in getattr(message, "content", []) or []:
        if type(block).__name__ == "ToolUseBlock":
            tool_uses.append({"name": getattr(block, "name", ""), "input": getattr(block, "input", {})})
    return tool_uses


def _is_result_message(message: Any) -> bool:
    return type(message).__name__ == "ResultMessage" or (
        hasattr(message, "is_error") and hasattr(message, "num_turns") and hasattr(message, "total_cost_usd")
    )


def _result_metadata(message: Any) -> dict[str, Any]:
    usage = getattr(message, "usage", None)
    return {
        "subtype": getattr(message, "subtype", None),
        "duration_ms": getattr(message, "duration_ms", None),
        "duration_api_ms": getattr(message, "duration_api_ms", None),
        "num_turns": getattr(message, "num_turns", None),
        "session_id": getattr(message, "session_id", None),
        "stop_reason": getattr(message, "stop_reason", None),
        "total_cost_usd": getattr(message, "total_cost_usd", None),
        "usage": usage,
        "model_usage": getattr(message, "model_usage", None),
    }


def _result_error_text(message: Any) -> str:
    parts = []
    result = getattr(message, "result", None)
    if result:
        parts.append(str(result))
    errors = getattr(message, "errors", None)
    if errors:
        parts.extend(str(error) for error in errors)
    return "\n".join(parts) or "Claude delegated agent returned an error result."


def _is_max_turns_error(error_text: str) -> bool:
    lowered = str(error_text or "").lower()
    return "maximum number of turns" in lowered or "max_turns" in lowered or "error_max_turns" in lowered


def _format_message_summary(message: Any, collect_text) -> dict[str, Any]:
    summary = {"type": type(message).__name__}
    if hasattr(message, "subtype"):
        summary["subtype"] = getattr(message, "subtype", None)
    if hasattr(message, "is_error"):
        summary["is_error"] = getattr(message, "is_error", None)
    text = collect_text(message)
    if text:
        summary["text"] = text[:500]
    return summary
