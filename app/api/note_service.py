"""ノートの一覧生成・本文取得と競合検出付き更新。"""
import datetime
from pathlib import Path
from typing import Any, Dict, List

from api.schemas import NoteResponse, NoteUpdateRequest


class NoteConflictError(ValueError):
    """Raised when a Lite note update is based on an outdated content hash."""


def _parse_notes_entries(content: str) -> List[Dict[str, Any]]:
    """タイムスタンプセクションでノートをパースしてエントリリストを返す。"""
    import re
    entries = []
    # 区切り線(---)の後にタイムスタンプが続く場合のみ分割
    sections = re.split(r'\n---+\n\s*(?=📝|\[)', content)

    for section in sections:
        section = section.strip()
        if not section:
            continue

        match1 = re.search(r'📝\s*(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})', section)
        match2 = re.search(r'\[(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\]', section)

        if match1:
            date_str = match1.group(1)
            time_str = match1.group(2)
            timestamp = f"{date_str} {time_str}"
            content_start = match1.end()
            entry_content = section[content_start:].strip()
        elif match2:
            date_str = match2.group(1)
            time_str = match2.group(2)
            timestamp = f"{date_str} {time_str}"
            content_start = match2.end()
            entry_content = section[content_start:].strip()
        else:
            timestamp = "日付なし"
            date_str = ""
            entry_content = section

        if entry_content:
            entries.append({
                "timestamp": timestamp,
                "date": date_str,
                "content": entry_content,
                "raw_section": section
            })

    return entries[::-1]


def get_note(
    room_id: str, note_type: str, *, require_room, room_manager, note_storage,
    safe_text_read, parse_entries, headings_only: bool = False, heading: str = "",
) -> NoteResponse:
    require_room(room_id)
    normalized_type = str(note_type or "").strip().lower()
    if normalized_type not in {"research", "creative", "diary", "notepad"}:
        raise ValueError("note_type must be research, creative, diary or notepad")
    paths = room_manager.get_room_files_paths(room_id)
    if normalized_type == "research":
        note_path = Path(paths[6]) if paths and paths[6] else None
        title = "研究ノート"
    elif normalized_type == "creative":
        note_path = Path(room_manager.get_creative_notes_path(room_id))
        title = "創作ノート"
    elif normalized_type == "diary":
        note_path = Path(paths[4]) if paths and paths[4] else None
        title = "日記"
    else:
        note_path = Path(paths[5]) if paths and paths[5] else None
        title = "メモ帳"

    content = ""
    full_content = ""
    current_hash = note_storage.content_hash(full_content)
    updated_at = None
    size = 0
    headings: List[str] = []
    if note_path and note_path.exists():
        size = note_path.stat().st_size
        full_content = safe_text_read(note_path.as_posix())
        current_hash = note_storage.content_hash(full_content)
        updated_at = datetime.datetime.fromtimestamp(note_path.stat().st_mtime, datetime.timezone.utc)

        entries = parse_entries(full_content)

        # エントリのラベル（ヘッダー）を作成
        headings = []
        for entry in entries:
            preview = entry["content"][:30].replace("\n", " ")
            if len(entry["content"]) > 30:
                preview += "..."
            label = f"{entry['timestamp']} - {preview}" if entry['timestamp'] != "日付なし" else preview[:30]
            headings.append(label)

        if headings_only:
            content = ""
        elif heading:
            matched_content = ""
            # 完全一致での探索
            for entry, label in zip(entries, headings):
                if label == heading or entry['timestamp'] == heading:
                    matched_content = entry["content"]
                    break

            # 部分一致（タイムスタンプ一致など）での探索
            if not matched_content:
                for entry, label in zip(entries, headings):
                    if heading.startswith(entry['timestamp']) or entry['timestamp'].startswith(heading):
                        matched_content = entry["content"]
                        break

            content = matched_content if matched_content else f"指定されたエントリ「{heading}」が見つかりませんでした。"
        else:
            content = full_content

    return NoteResponse(
        room_id=room_id,
        note_type=normalized_type,
        title=title,
        content=content,
        content_hash=current_hash,
        updated_at=updated_at,
        size=size,
        headings=headings,
        editable=normalized_type in {"research", "creative"},
    )


def update_note(
    room_id: str, note_type: str, request: NoteUpdateRequest, *,
    require_room, note_storage, get_note, conflict_error=NoteConflictError,
) -> NoteResponse:
    """Replace a user-editable Lite note.

    Only the GET-supported research/creative notes are writable here. Append-only
    or system-managed notes such as diaries are excluded because full replacement
    would contradict their data model.
    """
    require_room(room_id)
    normalized_type = note_storage.normalize_note_type(note_type)
    current_content = note_storage.read_note_content(room_id, normalized_type)
    current_hash = note_storage.content_hash(current_content)
    if request.base_hash and request.base_hash != current_hash:
        raise conflict_error("Note was updated elsewhere. Reload before saving.")
    try:
        note_storage.write_note_content(room_id, normalized_type, request.content, expected_hash=request.base_hash)
    except note_storage.NoteWriteConflictError as e:
        raise conflict_error(str(e)) from e
    return get_note(room_id, normalized_type)
