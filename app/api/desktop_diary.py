"""独自UIの日記編集・アーカイブ。"""
from datetime import date

from fastapi import APIRouter, HTTPException, Response
from filelock import Timeout
from pydantic import BaseModel, ConfigDict, Field

import config_manager
import diary_storage
from api.lite_features import _ensure_main_mutation_allowed
import room_manager
from api.record_notes import RecordNotesError, text_path, within
from note_storage import content_hash

router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-diary")


class RawEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(max_length=1_000_000)
    base_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class EntryEdit(RawEdit):
    id: int = Field(ge=0)


class ArchiveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    until: date
    key_name: str = Field(min_length=1, max_length=200)
    base_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirmed: bool


def _keys():
    return {name: value for name, value in config_manager.GEMINI_API_KEYS.items()
            if isinstance(value, str) and value.strip() and not value.startswith("YOUR_API_KEY")}


def _path(room_id, *, write=False):
    try:
        _, canonical, selected = text_path(room_id, "diary")
    except RecordNotesError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    if write:
        if canonical != selected:
            raise HTTPException(409, "旧保存先の日記は閲覧のみです。")
        try:
            _ensure_main_mutation_allowed(room_id)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
    return canonical, selected


def _result(room, canonical, selected, content):
    return {
        "room_id": room,
        "content": content,
        "content_hash": content_hash(content),
        "editable": canonical == selected,
        "key_names": sorted(_keys()),
        "entries": [
            {"id": i, "date": day, "content": content[start:stop].strip()}
            for i, (day, _, start, stop) in enumerate(diary_storage.day_spans(content))
        ],
    }


@router.get("")
def get_diary(room_id: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    canonical, selected = _path(room_id)
    try:
        return _result(room_id, canonical, selected, diary_storage.read(selected))
    except (OSError, UnicodeError):
        raise HTTPException(503, "日記を読み込めませんでした。") from None


def _backup(room_id):
    root, path, _ = text_path(room_id, "diary")
    folder = within(root, root / "backups" / "memories")
    if room_manager.create_backup(room_id, "diary", strict=True):
        return
    current = diary_storage.read(path)
    if not any(not candidate.is_symlink() and diary_storage.read(candidate) == current
               for candidate in folder.glob(f"*_{path.name}.bak")):
        raise OSError("日記のバックアップに失敗しました。")


def _save(room_id, body, *, entry_id=None):
    path, _ = _path(room_id, write=True)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        content = diary_storage.save(path, body.content, base_hash=body.base_hash, entry_id=entry_id,
                                     backup=lambda: _backup(room_id))
    except diary_storage.DiaryConflict as exc:
        raise HTTPException(409, str(exc)) from None
    except (OSError, Timeout, UnicodeError):
        raise HTTPException(503, "日記を保存できませんでした。") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return _result(room_id, path, path, content)


@router.put("")
def save_raw(room_id: str, body: RawEdit):
    return _save(room_id, body)


@router.put("/entry")
def save_entry(room_id: str, body: EntryEdit):
    return _save(room_id, body, entry_id=body.id)


@router.post("/archive")
def archive_diary(room_id: str, body: ArchiveRequest):
    path, _ = _path(room_id, write=True)
    if not body.confirmed:
        raise HTTPException(422, "アーカイブの確認が必要です。")
    key = _keys().get(body.key_name)
    if not key:
        raise HTTPException(422, "登録済みの Gemini API キーを選択してください。")
    try:
        count, filename = diary_storage.archive(path, body.until.isoformat(), key, base_hash=body.base_hash,
                                               backup=lambda: _backup(room_id))
        content = diary_storage.read(path)
    except diary_storage.DiaryConflict as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError:
        raise HTTPException(422, "アーカイブ対象の日付または要約結果を確認してください。") from None
    except Exception:
        raise HTTPException(503, "日記をアーカイブできませんでした。接続設定と保存先を確認してください。") from None
    return {**_result(room_id, path, path, content), "archived_count": count, "archive_filename": filename}
