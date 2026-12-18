"""既存の月次ログを対象に、版照合付きで読み書きする。"""
import re

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, StrictBool

import constants
import utils
from api.chat_history_pagination import invalidate_month_cache
from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root, within
from chat_log_compat import LegacyChatWriteBlocked, assert_text_rewrite_allowed
from file_lock_utils import _atomic_text_write, locked_file
from note_storage import content_hash

router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-monthly-log")
MONTH = re.compile(r"\d{4}-(?:0[1-9]|1[0-2])")
HEADER = re.compile(r"^## (?:USER|AGENT|SYSTEM):[^\S\r\n]*\S+", re.MULTILINE)


class LogUpdate(BaseModel):
    content: str = Field(max_length=16 * 1024 * 1024)
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirmed: StrictBool = False


def _directory(room_id):
    try:
        root = room_root(room_id)
        return within(root, root / constants.LOGS_DIR_NAME)
    except RecordNotesError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


def _path(room_id, month):
    if not MONTH.fullmatch(month):
        raise HTTPException(404, "指定の月次ログが見つかりません。")
    path = _directory(room_id) / f"{month}.txt"
    if path.is_symlink() or not path.is_file():
        raise HTTPException(404, "指定の月次ログが見つかりません。")
    return path


def _frame(month, content):
    try:
        assert_text_rewrite_allowed(content)
        editable = True
    except LegacyChatWriteBlocked:
        editable = False
    return {"month": month, "content": content, "revision": content_hash(content),
            "entry_count": len(HEADER.findall(content)), "editable": editable}


@router.get("")
def list_months(room_id: str):
    directory = _directory(room_id)
    months = [path.stem for path in directory.glob("*.txt")
              if MONTH.fullmatch(path.stem) and not path.is_symlink() and path.is_file()]
    return {"months": sorted(months, reverse=True)}


@router.get("/{month}")
def read_month(room_id: str, month: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    path = _path(room_id, month)
    try:
        # 保存は原子的に置き換える。GETではファイルロックの補助ファイルも作らない。
        return _frame(month, path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeError) as exc:
        raise HTTPException(503, "ログを読み込めませんでした。") from exc


@router.put("/{month}")
def update_month(room_id: str, month: str, payload: LogUpdate):
    if payload.confirmed is not True:
        raise HTTPException(400, "月次ログの書き換えには確認が必要です。")
    path = _path(room_id, month)
    try:
        _ensure_main_mutation_allowed(room_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    marker = path.with_name(f".cleared-{month}")
    if marker.is_symlink() or path.with_suffix(".txt.lock").is_symlink():
        raise HTTPException(409, "月次ログの保存先にリンクがあります。")
    text = payload.content
    if not text.strip():
        text = ""
    elif not text.endswith("\n"):
        text += "\n"
    try:
        assert_text_rewrite_allowed(text)
        if text and (not HEADER.match(text.lstrip()) or "\x00" in text
                     or not utils._parse_chat_log_content(text, path.as_posix())):
            raise HTTPException(422, "月次ログは発言見出し（## USER: 等）から始めてください。")
        with locked_file(path.as_posix()):
            current = _path(room_id, month).read_bytes().decode("utf-8")
            if content_hash(current) != payload.revision:
                raise HTTPException(409, "ログが更新されました。下書きを控えてから読み込み直してください。")
            assert_text_rewrite_allowed(current, text)
            if current == text:
                return _frame(month, current)
            # 旧RAWエディタが作る隣接バックアップに、同じロック下で編集対象月を退避。
            _atomic_text_write(path.with_suffix(".txt.bak"), current, newline="", durable=True)
            _atomic_text_write(path, text, newline="", durable=True)
            if text:
                utils.clear_chat_log_month_marker(path.as_posix())
            else:
                utils.mark_chat_log_month_cleared(path.as_posix())
    except LegacyChatWriteBlocked as exc:
        raise HTTPException(409, str(exc)) from exc
    except (OSError, UnicodeError, TimeoutError) as exc:
        raise HTTPException(503, "月次ログを保存できませんでした。") from exc
    utils.invalidate_chat_log_cache(path.as_posix())
    invalidate_month_cache(path.as_posix())
    return _frame(month, text)
