"""Anthropic向けの履歴キャッシュ境界とメッセージ変換。"""
import copy

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage


def _message_has_tool_calls(message: BaseMessage) -> bool:
    return bool(getattr(message, "tool_calls", None))


def _message_text_content(message: BaseMessage) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        texts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                texts.append(str(block.get("text", "")))
        return "\n".join(text for text in texts if text)
    return str(content or "")


def _with_anthropic_cache_control(
    message: BaseMessage, *, has_tool_calls=_message_has_tool_calls, text_content=_message_text_content,
) -> BaseMessage | None:
    if isinstance(message, ToolMessage) or has_tool_calls(message):
        return None
    if not isinstance(message, (HumanMessage, AIMessage)):
        return None
    if not text_content(message).strip():
        return None

    updated = copy.deepcopy(message)
    content = updated.content
    if isinstance(content, str):
        updated.content = [{
            "type": "text",
            "text": content,
            "cache_control": {"type": "ephemeral"},
        }]
        return updated
    if isinstance(content, list):
        blocks = [dict(block) if isinstance(block, dict) else block for block in content]
        for index in range(len(blocks) - 1, -1, -1):
            block = blocks[index]
            if isinstance(block, dict) and block.get("type") == "text" and str(block.get("text", "")).strip():
                block["cache_control"] = {"type": "ephemeral"}
                updated.content = blocks
                return updated
    return None


def _anthropic_history_cache_boundary_index(messages: list[BaseMessage]) -> int:
    latest_human_index = len(messages)
    for idx in range(len(messages) - 1, -1, -1):
        if isinstance(messages[idx], HumanMessage):
            latest_human_index = idx
            break

    dynamic_index = latest_human_index
    for idx in range(latest_human_index - 1, -1, -1):
        msg = messages[idx]
        if isinstance(msg, HumanMessage) and isinstance(msg.content, str) and msg.content.startswith("【このターンの動的コンテキスト】"):
            dynamic_index = idx
            break
    return dynamic_index


def _add_anthropic_history_cache_control(
    messages: list[BaseMessage], *,
    find_boundary=_anthropic_history_cache_boundary_index,
    with_cache_control=_with_anthropic_cache_control,
) -> list[BaseMessage]:
    boundary_index = find_boundary(messages)
    for idx in range(boundary_index - 1, -1, -1):
        candidate = messages[idx]
        updated = with_cache_control(candidate)
        if updated is None:
            continue
        out = list(messages)
        out[idx] = updated
        return out
    return messages


def _count_anthropic_cache_control_blocks(messages: list[BaseMessage]) -> int:
    count = 0
    for message in messages:
        content = getattr(message, "content", None)
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("cache_control"):
                    count += 1
    return count
