"""Discord のメッセージとコマンドの文字列処理。"""

import datetime
import re
from typing import Any, Dict, List, Optional


def _parse_id_list(value) -> List[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    return []


def _is_openai_voice_stt_model(model_name: str) -> bool:
    value = (model_name or "").strip().lower()
    return value == "whisper-1" or value.startswith("openai:") or value.startswith("openai/")


def _normalize_openai_voice_stt_model(model_name: str) -> str:
    value = (model_name or "").strip()
    lowered = value.lower()
    if lowered.startswith("openai:"):
        value = value.split(":", 1)[1].strip()
    elif lowered.startswith("openai/"):
        value = value.split("/", 1)[1].strip()
    return value or "whisper-1"


def _extract_log_timestamp(content: str) -> Optional[str]:
    match = re.search(
        r"(\d{4}-\d{2}-\d{2}\s*\([^)]+\)\s*\d{2}:\d{2}:\d{2})(?:\s*\|.*)?\s*$",
        content or "",
        re.MULTILINE,
    )
    return match.group(1) if match else None


def _parse_log_timestamp(value: Optional[str]) -> Optional[datetime.datetime]:
    if not value:
        return None
    try:
        cleaned = re.sub(r"\s*\([^)]+\)\s*", " ", value).strip()
        return datetime.datetime.strptime(cleaned, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def _chunk_text(text: str, limit: int = 1900) -> List[str]:
    if not text:
        return []
    return [text[i:i + limit] for i in range(0, len(text), limit)]


def _safe_discord_group_log_part(value: Any) -> str:
    return re.sub(r"[^0-9A-Za-z_.-]+", "_", str(value or "unknown")).strip("_") or "unknown"


def _parse_group_rounds(command_content: str, *, max_rounds) -> int:
    match = re.search(r"(?:rounds|巡)\s*[:=]\s*(\d+)", command_content or "", re.IGNORECASE)
    if not match:
        return 1
    try:
        return max(1, min(int(match.group(1)), max_rounds))
    except Exception:
        return 1


def replace_mention(normalized: str, user_id: Any, label: str) -> str:
    return re.sub(rf"<@!?{re.escape(str(user_id))}>", label, normalized)


def _format_group_turn_context(turn_entries: List[Dict[str, str]], *, clean_text, remove_timestamp) -> str:
    lines = []
    for entry in turn_entries:
        speaker = str(entry.get("speaker") or "").strip()
        text = clean_text(remove_timestamp(str(entry.get("text") or ""))).strip()
        text = re.sub(r"\n{3,}", "\n\n", text)
        if speaker and text:
            lines.append(f"{speaker}: {text}")
    if not lines:
        return ""
    return "【今回のDiscordグループ会話の共有ログ】\n" + "\n\n".join(lines)


def command_content_without_mentions(content: str) -> str:
    return re.sub(r"<@!?\d+>", "", content or "").strip()
