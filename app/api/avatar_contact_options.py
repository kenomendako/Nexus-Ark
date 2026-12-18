"""Owner-managed room-wide options for the body part used to touch an avatar."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from api.record_notes import RecordNotesError, room_root, within
from api.schemas import AVATAR_CONTACT_NAMES, AvatarContactId, valid_avatar_contact_name
from file_lock_utils import _atomic_json_write, get_file_lock
from settings_snapshot import read_settings_json

FILE_NAME = "avatar_contact_options.json"
MAX_OPTIONS = 15


class ContactOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: AvatarContactId
    name: str = Field(min_length=1, max_length=24)


class ContactOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    options: list[ContactOption] = Field(min_length=1, max_length=MAX_OPTIONS)

    @model_validator(mode="after")
    def check_options(self):
        ids = {option.id for option in self.options}
        names = {option.name for option in self.options}
        if len(ids) != len(self.options):
            raise ValueError("重複のない部位の一覧を指定してください。")
        if len(names) != len(self.options) or not all(valid_avatar_contact_name(name) for name in names):
            raise ValueError("部位名は重複せず、1〜24文字で指定してください。")
        return self


class ContactOptionsUpdate(ContactOptions):
    base_revision: str = Field(pattern=r"^[0-9a-f]{64}$")


def _path(room: str) -> Path:
    root = room_root(room)
    return within(root, root / FILE_NAME)


def _read(path: Path) -> ContactOptions:
    if path.is_symlink():
        raise RecordNotesError("avatar_contact_options_read_failed", "部位一覧の保存先を確認できません。")
    try:
        raw = read_settings_json(path)
    except FileNotFoundError:
        return ContactOptions(options=[ContactOption(id=key, name=name) for key, name in AVATAR_CONTACT_NAMES.items()])
    return ContactOptions.model_validate(raw)


def _snapshot(room: str, settings: ContactOptions) -> dict:
    values = settings.model_dump()
    encoded = json.dumps(values, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return {"room_id": room, "revision": hashlib.sha256(encoded).hexdigest(), **values}


def get_options(room: str) -> dict:
    return _snapshot(room, _read(_path(room)))


def put_options(room: str, request: ContactOptionsUpdate) -> dict:
    path = _path(room)
    with get_file_lock(path.as_posix()):
        if request.base_revision != _snapshot(room, _read(path))["revision"]:
            raise RecordNotesError("avatar_contact_options_conflict", "別の端末で部位一覧が更新されました。", 409)
        settings = ContactOptions(options=request.options)
        _atomic_json_write(path.as_posix(), settings.model_dump(), indent=2, durable=True)
        return _snapshot(room, settings)
