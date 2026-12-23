"""Gemini のエラー判定、履歴解析、トークン見積もり用の変換。"""

import json
import re
from typing import Any, Dict, List


def _is_gemini_3_family_model(model_name: str) -> bool:
    return re.search(r"gemini[-_\s]?3(?:[.\-_]?\d+)?", (model_name or "").lower()) is not None


def _is_gemini_503_error(err_str: str, *, is_429: bool = False) -> bool:
    """429として確定したエラーを503再試行ルートへ誤分類しないための判定。"""
    if is_429:
        return False
    text = (err_str or "").upper()
    return "503" in text or "UNAVAILABLE" in text or "OVERLOADED" in text


def _outer_retry_policy(autonomous_action_mode: bool, gemini_retry_policy) -> tuple[int, bool]:
    """
    invoke_nexus_agent_stream 外側の503リトライ方針。

    agent_node 内でも同一キー短期リトライを行うため、UIから止めにくい自律行動では
    外側の再実行を最小限にし、503でキー総当たりしない。
    """
    if autonomous_action_mode:
        return 1, False
    return gemini_retry_policy.UNAVAILABLE_RETRIES, True


def _extract_recent_capability_category_impl(messages: List[Any], human_type, tool_type) -> str:
    """現在のユーザーターン内で最後に要求された能力カテゴリを抽出する。"""
    for msg in reversed(messages or []):
        if isinstance(msg, human_type):
            break
        if isinstance(msg, tool_type) and getattr(msg, "name", "") == "request_capability":
            content = msg.content if isinstance(msg.content, str) else str(msg.content)
            match = re.search(r"\{.*?\}", content, re.DOTALL)
            if not match:
                return ""
            try:
                payload = json.loads(match.group(0))
            except Exception:
                return ""
            return str(payload.get("category", "")).strip().lower()
    return ""


def _tool_names_since_last_human_impl(messages: List[Any], human_type, tool_type, ai_type) -> List[str]:
    names: List[str] = []
    for msg in reversed(messages or []):
        if isinstance(msg, human_type):
            break
        if isinstance(msg, tool_type):
            names.append(getattr(msg, "name", ""))
        elif isinstance(msg, ai_type):
            for call in getattr(msg, "tool_calls", []) or []:
                if isinstance(call, dict):
                    names.append(str(call.get("name", "")))
    return list(reversed([name for name in names if name]))


def _convert_lc_to_gg_for_count_impl(messages: List[Any], ai_type) -> List[Dict]:
    contents = []
    for msg in messages:
        role = "model" if isinstance(msg, ai_type) else "user"
        sdk_parts = []
        if isinstance(msg.content, str):
            sdk_parts.append({"text": msg.content})
        elif isinstance(msg.content, list):
            for part_data in msg.content:
                if not isinstance(part_data, dict): continue
                part_type = part_data.get("type")
                if part_type == "text": sdk_parts.append({"text": part_data.get("text", "")})
                elif part_type == "image_url":
                    url_data = part_data.get("image_url", {}).get("url", "")
                    if url_data.startswith("data:"):
                        try:
                            header, encoded = url_data.split(",", 1); mime_type = header.split(":")[1].split(";")[0]
                            sdk_parts.append({"inline_data": {"mime_type": mime_type, "data": encoded}})
                        except: pass
                elif part_type == "media_url":
                    url_data = part_data.get("media_url", "")
                    if url_data.startswith("data:"):
                        try:
                            header, encoded = url_data.split(",", 1)
                            mime_type = header.split(":")[1].split(";")[0]
                            sdk_parts.append({"inline_data": {"mime_type": mime_type, "data": encoded}})
                        except: pass
                elif part_type == "media": sdk_parts.append({"inline_data": {"mime_type": part_data.get("mime_type", "application/octet-stream"),"data": part_data.get("data", "")}})
        if sdk_parts: contents.append({"role": role, "parts": sdk_parts})
    return contents


def _compose_working_memory_token_section(
    active_slot: str,
    content: str,
    available_slots: List[str],
) -> str:
    """Gemini見積もり用WM節。terminal本文を含めず、他slot概要は保持する。"""
    body = str(content or "").strip()
    slots = [str(slot).strip() for slot in (available_slots or []) if str(slot).strip()]
    section = ""
    if body:
        section = (
            f"\n### 現在のプラン・ワーキングメモリ "
            f"(アクティブスロット: {active_slot})\n{body}\n"
        )
    if slots:
        section += f"\n※ 他の利用可能なスロット: {', '.join(slots)}\n"
    return section
