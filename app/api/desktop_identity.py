"""所有者向けの永続記憶と Purpose Profile の編集・提案レビュー。"""
from __future__ import annotations

import json
from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

import constants
import identity_edit_request_manager as requests
from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root, within
from file_lock_utils import _atomic_text_write, locked_file, Timeout
from note_storage import content_hash
from purpose_profile_manager import PERSONA_MUTABLE_FIELDS, STABLE_FIELDS, PurposeProfileManager

router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-identity")
_REVIEW_LOCK = Lock()


class TextUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(max_length=500_000)
    base_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "reject"]
    reason: str = Field(default="", max_length=1000)


def _error(status, message):
    return HTTPException(status, detail={"message": message}, headers={"Cache-Control": "no-store"})


def _paths(room_id):
    try:
        root = room_root(room_id)
        memory = within(root, root / "memory")
        names = (constants.IDENTITY_FILENAME, requests.REQUESTS_FILENAME, constants.PURPOSE_PROFILE_FILENAME)
        return [within(root, memory / name) for name in names]
    except RecordNotesError as exc:
        raise _error(exc.status_code, str(exc)) from None


def _read(path):
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeError):
        raise _error(503, "記憶ファイルを読み込めませんでした。") from None


def _allow(room_id):
    try:
        _ensure_main_mutation_allowed(room_id)
    except ValueError as exc:
        raise _error(409, str(exc)) from None


def _check_revision(raw, expected):
    if content_hash(raw) != expected:
        raise _error(409, "記憶が他の処理で更新されました。再取得して比較してください。")


def _identity(room_id):
    path, request_path, _ = _paths(room_id)
    raw = _read(path)
    if request_path.exists():
        try:
            if not isinstance(json.loads(_read(request_path)), list):
                raise ValueError
        except ValueError:
            raise _error(503, "永続記憶の提案を読み込めませんでした。") from None
    pending = [
        {key: row.get(key) for key in ("request_id", "modification_request", "intent", "created_at")}
        for row in requests.load_identity_edit_requests(room_id) if row.get("status") == "pending"
    ]
    return {"room_id": room_id, "content": raw, "base_hash": content_hash(raw), "requests": pending}


@router.get("")
def get_identity(room_id: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return _identity(room_id)


@router.put("")
def save_identity(room_id: str, body: TextUpdate, response: Response):
    response.headers["Cache-Control"] = "no-store"
    path, _, _ = _paths(room_id)
    _allow(room_id)
    if body.content.strip() == "None":
        raise _error(422, "永続記憶の本文を確認してください。")
    try:
        with _REVIEW_LOCK, locked_file(str(path)):
            _allow(room_id)
            raw = _read(path)
            _check_revision(raw, body.base_hash)
            if raw != body.content:
                if path.exists() and not requests._create_required_backup(room_id):
                    raise _error(503, "保存前のバックアップを作成できませんでした。")
                _atomic_text_write(str(path), body.content, durable=True)
    except (OSError, Timeout) as exc:
        raise _error(503, "永続記憶を保存できませんでした。") from exc
    return _identity(room_id)


@router.post("/requests/{request_id}/review")
def review_request(room_id: str, request_id: str, body: Review, response: Response):
    response.headers["Cache-Control"] = "no-store"
    _paths(room_id)
    _allow(room_id)
    with _REVIEW_LOCK:
        _allow(room_id)
        _identity(room_id)
        try:
            if body.action == "approve":
                requests.approve_identity_edit_request(room_id, request_id)
            else:
                requests.reject_identity_edit_request(room_id, request_id, body.reason)
        except ValueError:
            raise _error(409, "提案が見つからないか、承認待ちの状態ではありません。") from None
        except Exception:
            raise _error(503, "永続記憶の提案を処理できませんでした。") from None
    return _identity(room_id)


def _purpose(room_id):
    _, _, path = _paths(room_id)
    manager = PurposeProfileManager(room_id, create_directory=False)
    raw = _read(path)
    try:
        stored = json.loads(raw) if path.exists() else {}
        if not isinstance(stored, dict) or not isinstance(stored.get("proposed_changes", []), list):
            raise ValueError
    except ValueError:
        raise _error(503, "Purpose Profile のファイルを読み込めませんでした。") from None
    return manager, raw, stored


def _purpose_view(room_id):
    manager, raw, stored = _purpose(room_id)
    profile = manager._profile_with_defaults(stored)
    editable = {key: profile[key] for key in sorted(STABLE_FIELDS | (PERSONA_MUTABLE_FIELDS - {"proposed_changes"}))}
    return {"room_id": room_id, "content": json.dumps(editable, ensure_ascii=False, indent=2),
            "base_hash": content_hash(raw),
            "proposals": [item for item in profile["proposed_changes"] if isinstance(item, dict)]}


@router.get("/purpose-profile")
def get_purpose(room_id: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return _purpose_view(room_id)


@router.put("/purpose-profile")
def save_purpose(room_id: str, body: TextUpdate, response: Response):
    response.headers["Cache-Control"] = "no-store"
    _allow(room_id)
    manager, raw, stored = _purpose(room_id)
    _check_revision(raw, body.base_hash)
    fields = STABLE_FIELDS | (PERSONA_MUTABLE_FIELDS - {"proposed_changes"})
    try:
        patch = json.loads(body.content)
        if not isinstance(patch, dict) or set(patch) - fields or not all(
            isinstance(value, list) and all(isinstance(item, str) if key in STABLE_FIELDS else isinstance(item, (dict, str))
                                            for item in value)
            for key, value in patch.items()
        ):
            raise ValueError
    except ValueError:
        raise _error(422, "Purpose Profile の項目と JSON 配列の形式を確認してください。") from None
    try:
        full = {**manager._profile_with_defaults(stored), **patch}
        manager.save_profile_from_ui(full, expected_profile=stored)
    except ValueError:
        raise _error(409, "Purpose Profile が他の処理で更新されました。再取得してください。") from None
    except (OSError, Timeout):
        raise _error(503, "Purpose Profile を保存できませんでした。") from None
    return _purpose_view(room_id)


@router.post("/purpose-profile/proposals/{proposal_id}/review")
def review_purpose(room_id: str, proposal_id: str, body: Review, response: Response):
    response.headers["Cache-Control"] = "no-store"
    _allow(room_id)
    manager, _, stored = _purpose(room_id)
    if not any(row.get("id") == proposal_id and row.get("status") == "pending"
               for row in stored.get("proposed_changes", []) if isinstance(row, dict)):
        raise _error(409, "提案が見つからないか、承認待ちの状態ではありません。")
    try:
        if body.action == "approve":
            manager.approve_change(proposal_id, expected_profile=stored)
        else:
            manager.discard_change(proposal_id, body.reason, expected_profile=stored)
    except ValueError:
        raise _error(409, "提案が更新されたか、内容を処理できませんでした。") from None
    except (OSError, Timeout):
        raise _error(503, "Purpose Profile の提案を保存できませんでした。") from None
    return _purpose_view(room_id)
