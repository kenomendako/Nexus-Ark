# generic_importer.py

import json
import os
import re
import traceback
from typing import Optional, Dict, List

import room_manager

def parse_metadata_from_file(file_path: str) -> Dict[str, str]:
    """
    アップロードされたファイルから、メタ情報（タイトル、ユーザー名など）を自動抽出する。
    ChatGPT ExporterのJSON, MD形式に対応。
    """
    metadata = {"title": os.path.basename(file_path), "user": "ユーザー"}
    file_content = ""
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            file_content = f.read()
    except Exception:
        return metadata

    if file_path.endswith(".json"):
        try:
            data = json.loads(file_content)
            if isinstance(data, dict) and isinstance(data.get("metadata"), dict):
                meta = data["metadata"]
                metadata["title"] = meta.get("title", metadata["title"])
                if "user" in meta and isinstance(meta["user"], dict) and "name" in meta["user"]:
                    metadata["user"] = meta["user"]["name"]
            elif isinstance(data, dict) and "title" in data: # ChatGPT公式エクスポート形式
                 metadata["title"] = data.get("title", metadata["title"])
            return metadata
        except json.JSONDecodeError:
            pass

    title_match = re.search(r"^#\s+(.+)$", file_content, re.MULTILINE)
    user_match = re.search(r"^\*\*User:\*\*\s+(.+?)\s*\(", file_content, re.MULTILINE)
    if title_match:
        metadata["title"] = title_match.group(1).strip()
    if user_match:
        metadata["user"] = user_match.group(1).strip()

    return metadata

def default_speaker_headers(file_path: str) -> tuple[str, str]:
    with open(file_path, encoding="utf-8", errors="ignore") as source:
        head = source.read(4096)
    if file_path.endswith(".json"):
        if re.search(r'"role"\s*:\s*"Prompt"', head) and re.search(r'"role"\s*:\s*"Response"', head):
            return "role:Prompt", "role:Response"
        if re.search(r'"from"\s*:\s*"human"', head) and re.search(r'"from"\s*:\s*"gpt"', head):
            return "from:human", "from:gpt"
    elif "## Prompt:" in head and "## Response:" in head:
        return "## Prompt:", "## Response:"
    elif "Human:" in head and "Assistant:" in head:
        return "Human:", "Assistant:"
    return "## USER:", "## AGENT:"


def iter_generic_messages(file_path: str, user_header: str, agent_header: str):
    """汎用インポートと確認表示で既存の話者抽出を共用する。"""
    with open(file_path, encoding="utf-8") as source:
        content = source.read()
    if file_path.endswith(".json") and (user_header, agent_header) == ("role:Prompt", "role:Response"):
        for message in json.loads(content).get("messages", []):
            role = {"Prompt": "user", "Response": "agent"}.get(message.get("role"))
            text = message.get("say", "").strip()
            if role and text:
                yield role, text
        return
    if file_path.endswith(".json") and (user_header, agent_header) == ("from:human", "from:gpt"):
        data = json.loads(content)
        conversations = data if isinstance(data, list) else [data]
        for conversation in conversations:
            for message in conversation.get("conversations", conversation.get("messages", [])):
                role = {"human": "user", "gpt": "agent"}.get(message.get("from"))
                text = message.get("value", message.get("text", "")).strip()
                if role and text:
                    yield role, text
        return
    footer = "Powered by ChatGPT Exporter (https://www.chatgptexporter.com)"
    parts = re.split(f"(^{re.escape(user_header)}|^{re.escape(agent_header)})",
                     content.split(footer, 1)[0], flags=re.MULTILINE)
    for header, body in zip(parts[1::2], parts[2::2]):
        if body.strip():
            yield ("user" if header == user_header else "agent"), body.strip()


def import_from_generic_text(
    file_paths: List[str], room_name: str, user_display_name: str, user_header: str, agent_header: str,
    *, desktop: bool = False,
) -> Optional[str]:
    """任意のテキストファイル群と話者ヘッダーから、新しいルームを作る。"""
    if isinstance(file_paths, str):
        file_paths = [file_paths]
    if not all([file_paths, room_name, user_display_name, user_header, agent_header]) or user_header == agent_header:
        return "ERROR: MISSING_ARGS"

    try:
        messages = []
        for path in file_paths:
            try:
                messages.extend(iter_generic_messages(path, user_header, agent_header))
            except (ValueError, OSError, TypeError, AttributeError):
                if desktop:
                    raise
                traceback.print_exc()
        if not messages:
            return "ERROR: NO_MESSAGES"

        desc_files = os.path.basename(file_paths[0])
        if len(file_paths) > 1:
            desc_files += f" (+{len(file_paths)-1} files)"
        description = f"汎用インポーターから取り込まれた会話ログです。\nOriginal File: {desc_files}"
        return room_manager.save_imported_room(room_name, user_display_name, description, messages, desktop=desktop)
    except Exception:
        if desktop:
            raise
        traceback.print_exc()
        return "ERROR: UNEXPECTED"
