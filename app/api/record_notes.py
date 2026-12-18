"""記録画面の副作用なし読取と、共有メモ帳の取得hash必須CAS。"""
from __future__ import annotations

from datetime import datetime, timezone
import re
from pathlib import Path
import uuid

import constants
from file_lock_utils import get_file_lock, _atomic_text_write
from note_storage import content_hash
from api.schemas import NoteResponse


class RecordNotesError(ValueError):
    def __init__(self, code, message, status_code=503):
        self.code, self.status_code = code, status_code
        super().__init__(message)


def room_root(room):
    if not isinstance(room, str) or room in {"", ".", ".."} or "/" in room or "\\" in room:
        raise RecordNotesError("invalid_room", "ルームを確認できません。", 404)
    base = Path(constants.ROOMS_DIR).absolute()
    root = base / room
    if root.is_symlink() or not root.resolve().is_relative_to(base.resolve()) or not root.is_dir():
        raise RecordNotesError("record_path_invalid", "記録の保存先を確認できません。")
    return root


def within(root, path):
    if not path.resolve().is_relative_to(root.resolve()):
        raise RecordNotesError("record_path_invalid", "記録の保存先がルーム外を指しています。")
    return path


def text_path(room, kind):
    root = room_root(room)
    relative = {"notepad": f"{constants.NOTES_DIR_NAME}/{constants.NOTEPAD_FILENAME}",
                "research": f"{constants.NOTES_DIR_NAME}/{constants.RESEARCH_NOTES_FILENAME}",
                "creative": f"{constants.NOTES_DIR_NAME}/{constants.CREATIVE_NOTES_FILENAME}",
                "diary": f"memory/{constants.DIARY_FILENAME}"}
    if kind not in relative:
        raise RecordNotesError("invalid_record_kind", "対象外の記録です。", 404)
    canonical = within(root, root / relative[kind])
    legacy = within(root, root / canonical.name)
    # GETではensure_room_filesや移行を呼ばない。旧保存先は閲覧だけ。
    return root, canonical, legacy if not canonical.exists() and legacy.exists() else canonical


def _frame(room, kind, content, path, *, editable=False):
    exists = path.exists()
    stat = path.stat() if exists else None
    return NoteResponse(room_id=room, note_type=kind,
        title={"diary": "日記", "notepad": "共有メモ帳", "creative": "創作ノート", "research": "研究ノート"}[kind],
        content=content, content_hash=content_hash(content), editable=editable,
        updated_at=datetime.fromtimestamp(stat.st_mtime, timezone.utc) if stat else None,
        size=stat.st_size if stat else 0)


_DIARY_DATE = re.compile(
    r"^(?:#{1,6}[ \t]+|\*+[ \t]*)?(\d{4}-\d{2}-\d{2})(?:[（(][^\n）)]*[）)])?[:：* \t]*$",
    re.MULTILINE,
)
_DIARY_TIME = re.compile(r"^\[(\d{2}:\d{2})\][ \t]*", re.MULTILINE)
_DIARY_SECTION = re.compile(r"^#{1,2}[ \t]+", re.MULTILINE)


def _diary_entries(content):
    """日記writerの日付と時刻を読み、日付見出しの保存順に依存せず最新順にする。"""
    dates = list(_DIARY_DATE.finditer(content))
    entries = []
    for index, day in enumerate(dates):
        end = dates[index + 1].start() if index + 1 < len(dates) else len(content)
        section = content[day.end():end]
        boundary = _DIARY_SECTION.search(section)
        if boundary:
            section = section[:boundary.start()]
        times = list(_DIARY_TIME.finditer(section))
        if not times and section.strip():
            entries.append({"timestamp": day[1], "content": section.strip()})
        for position, stamp in enumerate(times):
            end = times[position + 1].start() if position + 1 < len(times) else len(section)
            body = section[stamp.end():end].strip()
            if body:
                entries.append({"timestamp": f"{day[1]} {stamp[1]}", "content": body})
    return sorted(reversed(entries), key=lambda entry: entry["timestamp"], reverse=True)


def read_text_note(room, kind, *, headings_only=False, heading="", latest=False):
    root, canonical, path = text_path(room, kind)
    editable = kind in {"notepad", "research", "creative"} and path == canonical
    try:
        if path.exists():
            with get_file_lock(path.as_posix()):
                content = path.read_text(encoding="utf-8")
                response = _frame(room, kind, content, path, editable=editable)
        else:
            response = _frame(room, kind, "", path, editable=editable)
    except (OSError, UnicodeError) as exc:
        raise RecordNotesError("record_read_failed", "記録を取得できませんでした。空の記録として扱わず保留します。") from exc
    from api.service import _parse_notes_entries
    entries = _diary_entries(response.content) if kind == "diary" else _parse_notes_entries(response.content)
    if latest and not heading:
        entries = entries[:1]
    labels = []
    for entry in entries:
        preview = entry["content"][:30].replace("\n", " ") + ("..." if len(entry["content"]) > 30 else "")
        labels.append(f"{entry['timestamp']} - {preview}" if entry["timestamp"] != "日付なし" else preview[:30])
    response.headings = labels
    if headings_only:
        response.content = ""
        response.editable = False
    elif heading:
        response.editable = False
        matches = [entry["content"] for label, entry in zip(labels, entries) if heading in {label, entry["timestamp"]}]
        response.content = matches[0] if matches else "指定された記録が見つかりませんでした。"
    elif latest:
        if entries:
            response.content = entries[0]["content"]
        elif kind == "diary" and response.content.strip():
            response.content = "日付の区切りが見つかりません。全文で確認できます。"
        else:
            response.content = ""
        response.editable = False
    return response


def save_notepad(room, content, base_hash):
    if not isinstance(base_hash, str) or re.fullmatch(r"[0-9a-f]{64}", base_hash) is None:
        raise RecordNotesError("notepad_base_hash_required", "取得済みの更新確認情報が必要です。", 422)
    if not isinstance(content, str) or "\x00" in content or len(content) > 150_000:
        raise RecordNotesError("invalid_notepad_content", "メモ帳本文は15万文字以内にしてください。", 422)
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    root, path, selected = text_path(room, "notepad")
    if selected != path:
        raise RecordNotesError("legacy_notepad_read_only", "旧保存先のメモ帳は閲覧のみです。自動移行は行いません。", 409)
    path.parent.mkdir(parents=True, exist_ok=True)
    with get_file_lock(path.as_posix()):
        current = path.read_text(encoding="utf-8") if path.exists() else ""
        if content_hash(current) != base_hash:
            raise RecordNotesError("notepad_conflict", "別の画面またはペルソナが更新しました。編集内容を保持し、最新の内容と比較してください。", 409)
        if current != content:
            if path.exists():
                backup = within(root, root / "backups" / "notepads" / f"{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex}_notepad.md.bak")
                _atomic_text_write(str(backup), current, durable=True, newline="")
            _atomic_text_write(str(path), content, durable=True, newline="")
        return _frame(room, "notepad", content, path, editable=True)
