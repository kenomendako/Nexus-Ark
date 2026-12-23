"""直近の会話履歴とカーソルによる追加読込。"""
import os
import re
from typing import List, Optional

from api.schemas import ChatHistoryMessage, ChatHistoryResponse


def get_recent_chat_history(
    room_id: str,
    limit: int = 12,
    *,
    include_thoughts: bool = False,
) -> ChatHistoryResponse:
    # ページ取得と同様、旧サービスで差し替えられた読取・表示処理を呼出時に参照する。
    from api import service

    service._require_room(room_id)
    log_file, _, _, _, _, _, _ = service.room_manager.get_room_files_paths(room_id)
    if not log_file:
        raise ValueError(f"Room log path is not available: {room_id}")

    # The default history contract stays thought-free.  Even an explicit client
    # opt-in is bounded by the room's existing display policy so the API cannot
    # bypass the desktop setting.
    thoughts_enabled = False
    if include_thoughts is True:
        try:
            effective_settings = service.config_manager.get_effective_settings(room_id)
            thoughts_enabled = effective_settings.get("display_thoughts", True) is True
        except Exception as exc:
            service.logger.warning("Failed to read thought display setting for %s: %s", room_id, exc)

    try:
        log_dir = os.path.dirname(log_file)
        room_dir = os.path.dirname(log_dir) if os.path.basename(log_dir) == service.constants.LOGS_DIR_NAME else log_dir
        raw_messages, _ = service.utils.load_chat_log_lazy(room_dir, limit=max(limit * 2, 20), min_turns=limit)
    except Exception:
        raw_messages = service.utils.load_chat_log(log_file)[-(limit * 2):]

    client_messages: List[ChatHistoryMessage] = []
    pending_tool_attachments: List[str] = []
    for msg in raw_messages:
        if msg.get("_deleted"):
            continue
        raw_role = str(msg.get("role", "")).upper()
        responder = str(msg.get("responder", ""))
        role = service._message_role_for_client(raw_role, responder)
        raw_content = str(msg.get("_receipt_content", msg.get("content", "")))
        is_tool_result = role == "system" and (responder == "tool_result" or responder.startswith("tool_result:"))
        raw_marker = re.search(r"\[/?RAW_RESULT\b", raw_content)
        display_content = raw_content
        if role == "system" and raw_marker:
            # PC会話・自律行動は表示文と内部結果を同じエントリに保存する。
            # 内部結果以降は返さず、壊れた開きタグや孤立した閉じタグも保守的に扱う。
            if is_tool_result and not raw_marker.group().startswith("[/"):
                display_content = raw_content[:raw_marker.start()].strip()
            else:
                display_content = ""
        if is_tool_result:
            display_content = service.utils.clean_persona_text(display_content)
            if raw_marker and not re.match(
                r"^(?:🛠️|⚠️|#{1,6}\s*音楽推薦カード|新しい画像を生成しました。)(?:\s|$)",
                display_content,
            ):
                # 表示整形済みの案内だけを復元し、内部文が前置きされたログは除外。
                display_content = ""
        content = service._message_content_for_client(display_content, role)
        thoughts = service._message_thoughts_for_client(
            raw_content,
            role,
            include_thoughts=thoughts_enabled,
        )
        attachments = service._message_attachments_for_client(raw_content)
        if is_tool_result and attachments:
            pending_tool_attachments = service._merge_attachment_paths(pending_tool_attachments, attachments)
            # 案内文の行にも添付すると次のペルソナ応答と画像が二重になる。
            attachments = []
        if role == "system" and raw_marker and not display_content:
            continue
        if role == "user":
            pending_tool_attachments = []
        elif role == "agent" and pending_tool_attachments:
            attachments = service._merge_attachment_paths(pending_tool_attachments, attachments)
            pending_tool_attachments = []
        if not content and not attachments and not thoughts:
            continue
        client_messages.append(
            ChatHistoryMessage(
                role=role,
                speaker=responder if role != "user" else "user",
                content=content,
                thoughts=thoughts,
                message_id=service._message_id_for_client(raw_role, responder, raw_content),
                timestamp=service._message_metadata_for_client(raw_content, role)[0],
                model=service._message_metadata_for_client(raw_content, role)[1],
                client_message_id=service._client_message_id_for_client(raw_content) if role == "user" or service._parse_receipt_content(raw_content) else None,
                attachments=attachments,
            )
        )

    if pending_tool_attachments:
        attachment_payload = "\n".join(pending_tool_attachments)
        client_messages.append(
            ChatHistoryMessage(
                role="system",
                speaker="tool_result",
                content="",
                message_id=service._message_id_for_client("SYSTEM", "tool_result", attachment_payload),
                attachments=pending_tool_attachments,
            )
        )

    return ChatHistoryResponse(room_id=room_id, messages=client_messages[-limit:])


def get_chat_history_page(
    room_id: str,
    *,
    limit: int = 50,
    before_cursor: Optional[str] = None,
    after_cursor: Optional[str] = None,
    include_thoughts: bool = False,
):
    """追加読込用履歴ページ。既存の最新履歴APIとは別契約で提供する。"""

    from api.chat_history_pagination import get_history_page

    return get_history_page(
        room_id,
        limit=limit,
        before_cursor=before_cursor,
        after_cursor=after_cursor,
        include_thoughts=include_thoughts,
    )
