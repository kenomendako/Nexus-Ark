"""ルーム内のStopWatch用静止画と割り当てを一緒に保存する。"""
from __future__ import annotations

import base64
import binascii
import hashlib
from pathlib import Path
import re
from typing import Literal

from pydantic import BaseModel, Field

from api.appearance_images import _ImageProblem, _inspect_image
from api.record_notes import RecordNotesError, room_root, within
from file_lock_utils import _atomic_json_write, get_file_lock
from settings_snapshot import read_settings_json, value_revision

MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_ENCODED = ((MAX_IMAGE_BYTES + 2) // 3) * 4
MAX_REQUEST_BYTES = MAX_ENCODED * 2 + 4096
KEY = "assignment"


class AnimationFraming(BaseModel):
    fit: Literal["contain", "cover"] = "contain"
    zoom: int = Field(default=100, ge=50, le=300, strict=True)
    x: int = Field(default=0, ge=-50, le=50, strict=True)
    y: int = Field(default=0, ge=-50, le=50, strict=True)


class SaveAnimation(BaseModel):
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    idle_source: Literal["avatar", "custom"]
    framing: AnimationFraming | None = None
    # null は保存済み画像を維持。空文字で割り当てを解除。
    idle: str | None = Field(default=None, max_length=MAX_ENCODED)
    grip: str | None = Field(default=None, max_length=MAX_ENCODED)


def _path(room: str) -> Path:
    root = room_root(room)
    path = root / "desktop_avatar_animation.json"
    if path.is_symlink() or path.with_suffix(".json.lock").is_symlink():
        raise RecordNotesError("animation_path_invalid", "保存先を確認できません。")
    return within(root, path)


def _read(path: Path) -> dict:
    if not path.exists():
        return {}
    if path.stat().st_size > MAX_REQUEST_BYTES:
        raise ValueError("invalid animation file size")
    assignment = read_settings_json(path).get(KEY)
    if not isinstance(assignment, dict) or assignment.get("idle_source") not in ("avatar", "custom"):
        raise ValueError("invalid animation assignment")
    for slot in ("idle", "grip"):
        image = assignment.get(slot)
        if image is not None and (
            not isinstance(image, dict) or not isinstance(image.get("data"), str)
            or len(image["data"]) > MAX_ENCODED
            or not isinstance(image.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", image["sha256"])
            or image.get("media_type") not in ("image/png", "image/jpeg", "image/webp")
        ):
            raise ValueError("invalid stored animation image")
    return assignment


def _revision(assignment: dict) -> str:
    return value_revision({KEY: assignment}, KEY)


def _view(room: str, assignment: dict) -> dict:
    return {
        "room_id": room, "revision": _revision(assignment),
        "idle_source": assignment.get("idle_source", "avatar"),
        "framing": AnimationFraming.model_validate(assignment.get("framing", {})).model_dump(),
        "idle": (assignment.get("idle") or {}).get("sha256"),
        "grip": (assignment.get("grip") or {}).get("sha256"),
    }


def get(room: str) -> dict:
    return _view(room, _read(_path(room)))


def _image(encoded: str) -> dict:
    try:
        data = base64.b64decode(encoded, validate=True)
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError("image too large")
        verified = _inspect_image(data, Path("image"))
    except (binascii.Error, ValueError, _ImageProblem) as exc:
        raise RecordNotesError("animation_image_invalid", "4 MiBまでの静止画（PNG・JPEG・WebP）を選んでください。", 422) from exc
    return {
        "data": base64.b64encode(data).decode("ascii"), "sha256": hashlib.sha256(data).hexdigest(),
        "media_type": verified.media_type,
    }


def save(room: str, request: SaveAnimation) -> dict:
    replacements = {
        slot: _image(encoded) if encoded else None
        for slot in ("idle", "grip") if (encoded := getattr(request, slot)) is not None
    }
    path = _path(room)
    with get_file_lock(str(path)):
        assignment = _read(_path(room))
        if request.revision != _revision(assignment):
            raise RecordNotesError("animation_conflict", "別の画面で更新されました。保存済み設定を読み直してください。", 409)
        updated = {**assignment, **replacements, "idle_source": request.idle_source}
        if request.framing is not None:
            updated["framing"] = request.framing.model_dump()
        if request.idle_source == "custom" and not updated.get("idle"):
            raise RecordNotesError("animation_idle_missing", "待機画像を選んでください。", 422)
        _atomic_json_write(str(path), {KEY: updated}, durable=True)
    return _view(room, updated)


def read_image(room: str, slot: str, revision: str) -> tuple[bytes, str]:
    assignment = _read(_path(room))
    if revision != _revision(assignment) or not (image := assignment.get(slot)):
        raise RecordNotesError("animation_image_missing", "保存済み画像を確認できません。", 404)
    data = base64.b64decode(image["data"], validate=True)
    if hashlib.sha256(data).hexdigest() != image["sha256"]:
        raise ValueError("invalid image data")
    return data, image["media_type"]
