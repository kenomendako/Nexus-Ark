"""旧形式の月次バックアップを、所有者UIから安全に読み書きする。"""
from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from pathlib import Path
import re
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from filelock import Timeout
from pydantic import BaseModel, Field

from api import chat_food_reservation, service
from api.chat_execution_log import ChatLogError
from api.chat_execution_store import ChatExecutionError, ChatExecutionStore
from api.lite_runtime_controls import get_active_lite_requests
from api.record_notes import RecordNotesError, room_root
from chat_log_compat import RESTORE_INDEX_MARKER, replace_log_from_backup
import constants
from file_lock_utils import _atomic_text_write, locked_file
import room_manager
import utils

_STANDARD = re.compile(r"(?P<timestamp>\d{8}_\d{6})(?:_pre_restore_(?P<month>\d{4}-\d{2})_[0-9a-f]{32})?_log\.txt\.bak")
_ADJACENT = re.compile(r"(?P<month>\d{4}-\d{2})\.txt\.pre_restore_(?P<timestamp>\d{8}_\d{6})\.bak")
_HEX = r"^[0-9a-f]{64}$"


class RestoreRequest(BaseModel):
    backup_id: str = Field(max_length=130)
    backup_revision: str = Field(pattern=_HEX)
    log_revision: str = Field(pattern=_HEX)
    confirmed: bool


def _safe(root: Path, relative: str) -> Path:
    path = root / relative
    if not path.resolve().is_relative_to(root.resolve()) or any(
        candidate.is_symlink() for candidate in [path, *path.parents] if candidate == root or root in candidate.parents
    ):
        raise HTTPException(409, "保存先を安全に確認できません。")
    return path


def _describe(name: str):
    match = _STANDARD.fullmatch(name) or _ADJACENT.fullmatch(name)
    if match is None:
        return None
    try:
        when = datetime.strptime(match["timestamp"], "%Y%m%d_%H%M%S")
        month = match["month"] or when.strftime("%Y-%m")
        datetime.strptime(month, "%Y-%m")
    except ValueError:
        return None
    return {"backup_id": name, "created_at": when.isoformat(timespec="seconds"),
            "month": month, "before_restore": match["month"] is not None}


def _log(root, month):
    return _safe(root, f"{constants.LOGS_DIR_NAME}/{month}.txt")


def _resolve(root, backup_id):
    row = _describe(backup_id)
    if row is None:
        raise HTTPException(404, "バックアップが見つかりません。")
    folder = constants.LOGS_DIR_NAME if _ADJACENT.fullmatch(backup_id) else "backups/logs"
    path = _safe(root, f"{folder}/{backup_id}")
    if not path.is_file():
        raise HTTPException(404, "バックアップが見つかりません。")
    return row, path


def _rows(room, root):
    folder = _safe(root, "backups/logs")
    logs = _safe(root, constants.LOGS_DIR_NAME)
    files = [Path(name) for _, name in room_manager.list_log_backups(room)] if folder.is_dir() else []
    files.extend(logs.glob("*.txt.pre_restore_*.bak"))
    rows = []
    for path in files:
        row = _describe(path.name)
        if row and path.is_file() and not path.is_symlink():
            rows.append(row)
    return sorted(rows, key=lambda row: (row["created_at"], row["before_restore"]), reverse=True)


def _revision(room, backup_id, kind, value):
    return sha256("\0".join((room, backup_id, kind, value)).encode("utf-8")).hexdigest()


def _snapshot(room, root):
    return {"room_id": room, "current_month": datetime.now().strftime("%Y-%m"),
            "backups": _rows(room, root)}


def _guard_restore(room, root):
    from src.features.item_manager import pending_food_turns
    from api.chat_execution_service import _owner_stopped

    if service.lite_travel.is_presence_locked(room) or get_active_lite_requests(room):
        raise HTTPException(409, "使用中の会話処理が終わってから復元してください。")
    store = ChatExecutionStore(root)
    context = store.context()
    for record in store.list_records(context):
        # Completed responses are verified against the actual log by the receipt
        # reader. An unfinished projection may still append, so wait for resolution.
        if record["state"] not in {"completed", "cancelled"} and not (
            record.get("continuation_acknowledged") and _owner_stopped(record) and record["state"] in {"failed", "outcome_unknown", "interrupted"}
        ):
            raise HTTPException(409, "処理途中の送信や再生成があります。結果を確認してから復元してください。")
    if pending_food_turns(root, context):
        raise HTTPException(409, "取り置き中のアイテム処理を確認してから復元してください。")


def _run(room, callback):
    try:
        return JSONResponse(callback(room_root(room)), headers={"Cache-Control": "no-store"})
    except RecordNotesError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except (Timeout, OSError, UnicodeError, ChatExecutionError, ChatLogError) as exc:
        raise HTTPException(503, "ログまたは復旧記録を確認できませんでした。バックアップ一覧を読み直してください。") from exc


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/rooms/{room}/chat/backups", dependencies=[Depends(require_owner)])

    @router.get("")
    def read(room: str):
        return _run(room, lambda root: _snapshot(room, root))

    @router.post("")
    def backup(room: str):
        def run(root):
            _safe(root, "backups/logs")
            current = _log(root, datetime.now().strftime("%Y-%m"))
            if not current.is_file():
                raise HTTPException(409, "今月の会話ログがありません。")
            path = room_manager.create_backup(room, "log")
            return {**_snapshot(room, root), "created": bool(path and Path(path).is_file())}
        return _run(room, run)

    @router.get("/preview")
    def preview(room: str, backup_id: str):
        def run(root):
            row, source = _resolve(root, backup_id)
            target = _log(root, row["month"])
            raw = target.read_bytes().decode("utf-8") if target.exists() else ""
            return {"room_id": room, **row, "log_revision": _revision(room, backup_id, "log", raw),
                    "backup_revision": _revision(room, backup_id, "backup", source.read_bytes().decode("utf-8"))}
        return _run(room, run)

    @router.post("/restore")
    def restore(room: str, request: RestoreRequest):
        def run(root):
            if not request.confirmed:
                raise HTTPException(422, "復元する日時とルームを確認してください。")
            row, source = _resolve(root, request.backup_id)
            target = _log(root, row["month"])
            lock = service._get_room_lock(room)
            if not lock.acquire(blocking=False):
                raise HTTPException(409, "会話の処理が終わってから復元してください。")
            try:
                with chat_food_reservation.decision_lock(root):
                    _guard_restore(room, root)
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    name = f"{timestamp}_pre_restore_{row['month']}_{uuid4().hex}_log.txt.bak"
                    previous = _safe(root, f"backups/logs/{name}")
                    marker = _safe(root, f"rag_data/{RESTORE_INDEX_MARKER}")
                    previous.parent.mkdir(parents=True, exist_ok=True)
                    marker.parent.mkdir(parents=True, exist_ok=True)

                    def preserve(current, replacement):
                        log_matches = _revision(room, request.backup_id, "log", current) == request.log_revision
                        backup_matches = _revision(room, request.backup_id, "backup", replacement) == request.backup_revision
                        if not (log_matches and backup_matches):
                            raise HTTPException(409, "会話ログまたはバックアップが変更されました。もう一度内容を確認してください。")
                        _atomic_text_write(previous, current, newline="", durable=True)
                        _atomic_text_write(marker, uuid4().hex, durable=True)

                    with locked_file(marker):
                        replace_log_from_backup(source, target, before_replace=preserve, validate=None)
                        if target.stat().st_size:
                            utils.clear_chat_log_month_marker(str(target))
                        else:
                            utils.mark_chat_log_month_cleared(str(target))
                        utils.invalidate_chat_log_cache(str(target))
                    return {**_snapshot(room, root), "restored_month": row["month"],
                            "before_restore": _describe(name), "index_status": "held"}
            finally:
                lock.release()
        return _run(room, run)

    return router
