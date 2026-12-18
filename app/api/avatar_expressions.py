"""本体の表情素材・構図と、旧本体と共用する動画・再生モード。"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from contextlib import nullcontext
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

import avatar_videos
import constants
import room_manager
from api import appearance_images, avatar_animation, avatar_touch_settings
from api.record_notes import RecordNotesError, room_root, within
from file_lock_utils import _atomic_json_write, get_file_lock
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision

NAME = re.compile(r"[\w-]{1,64}")
SLOTS = ("idle", "thinking")
KEY = "avatar_expressions"
MAX_STORE = 64 * 1024 * 1024


class AvatarBreathing(BaseModel):
    mode: Literal["legacy", "off", "region"] = "legacy"
    x: int = Field(default=50, ge=0, le=100)
    y: int = Field(default=66, ge=0, le=100)
    width: int = Field(default=40, ge=10, le=100)
    height: int = Field(default=25, ge=10, le=100)
    strength: int = Field(default=20, ge=1, le=100)
    parallax: int = Field(default=45, ge=0, le=100)
    parallax_y: int = Field(default=25, ge=0, le=100)
    depth: int = Field(default=25, ge=0, le=100)
    depth_y: int = Field(default=15, ge=0, le=100)
    depth_blur: int = Field(default=-1, ge=-1, le=20)
    depth_edge_extend: bool = True


class SaveExpressions(BaseModel):
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    framing: avatar_animation.AnimationFraming
    breathing: AvatarBreathing | None = None
    slot: str | None = Field(default=None, max_length=64)
    image: str | None = Field(default=None, max_length=avatar_animation.MAX_ENCODED)
    original_image: str | None = Field(default=None, max_length=avatar_animation.MAX_ENCODED)
    original_version: str | None = Field(default=None, max_length=80)
    touch_transfer: avatar_touch_settings.AvatarTouchTransfer | None = None


class SaveAvatarMode(BaseModel):
    mode: Literal["static", "video"]
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")


def _mode_info(root: Path) -> tuple[str, str]:
    try:
        config = appearance_images._room_config(root)
        common = appearance_images._common_config()
    except appearance_images._ImageProblem as exc:
        raise ValueError("avatar settings unavailable") from exc
    overrides = config.get("override_settings", {})
    return avatar_videos.mode_from_config(config, common), value_revision(overrides, avatar_videos.MODE_KEY)


def save_mode(room: str, request: SaveAvatarMode) -> dict:
    root = room_root(room)
    config_path = root / "room_config.json"
    if config_path.is_symlink() or not config_path.is_file():
        raise RecordNotesError("avatar_mode_unavailable", "ルーム設定を確認できません。", 409)
    try:
        changed = room_manager.update_room_override_key(
            room, avatar_videos.MODE_KEY, request.mode,
            expected_value_hashes={avatar_videos.MODE_KEY: request.revision},
        )
    except SettingsConflictError as exc:
        raise RecordNotesError("avatar_mode_conflict", "別の画面で表示モードが更新されました。", 409) from exc
    if changed is False:
        raise ValueError("avatar mode save failed")
    return get(room)


def save_video(room: str, slot: str, suffix: str, version: str | None, data: bytes) -> dict:
    root = room_root(room)
    if slot not in expression_names(root):
        raise RecordNotesError("avatar_slot_invalid", "差し替える表情を確認してください。", 422)
    folder = avatar_videos.directory(root)
    current = avatar_videos.asset_info(folder, slot)
    if version != current["version"]:
        raise RecordNotesError("avatar_video_conflict", "別の画面で動画が更新されました。", 409)
    try:
        avatar_videos.save(root, slot, suffix, data, expected=current)
    except avatar_videos.VideoConflict as exc:
        raise RecordNotesError("avatar_video_conflict", str(exc), 409) from exc
    except ValueError as exc:
        raise RecordNotesError("avatar_video_invalid", str(exc), 422) from exc
    return get(room)


def open_video(room: str, slot: str, version: str):
    root = room_root(room)
    if slot not in expression_names(root):
        raise RecordNotesError("avatar_slot_invalid", "動画が見つかりません。", 404)
    try:
        return avatar_videos.open_asset(avatar_videos.directory(root), slot, version)
    except FileNotFoundError as exc:
        raise RecordNotesError("avatar_video_missing", "動画が更新されたか、見つかりません。", 404) from exc


def _legacy_config(root: Path) -> dict:
    try:
        return read_settings_json(within(root, root / constants.EXPRESSIONS_FILE))
    except FileNotFoundError:
        return {}


def expression_names(root: Path) -> list[str]:
    return names_from_config(_legacy_config(root))


def names_from_config(config: dict) -> list[str]:
    legacy = config.get("expressions", [])
    if not isinstance(legacy, list):
        raise ValueError("invalid expressions")
    # 旧形式で省略されていた既定名は従来通り補う。明示的に外したものだけを除く。
    hidden = config.get("hidden_defaults", [])
    if not isinstance(hidden, list):
        raise ValueError("invalid hidden defaults")
    defaults = [name for name in constants.DEFAULT_EXPRESSIONS if name not in hidden]
    return list(dict.fromkeys(
        name for name in (*SLOTS, *defaults, *legacy)
        if isinstance(name, str) and NAME.fullmatch(name) and name != "profile"
    ))


def resolve_response_expression(room: str, response: str, fallback: str) -> str:
    root = room_root(room)
    names = expression_names(root)
    for pattern in (r"【表情】…([\w-]+)…", r'<persona_emotion\s+category=["\']([\w-]+)["\']'):
        match = re.search(pattern, response or "", re.IGNORECASE)
        if match and match[1].lower() in names:
            return match[1].lower()
    if fallback in names:
        return fallback
    config = _legacy_config(root)
    default = config.get("default_expression", "neutral")
    return default if default in names else "neutral"


def _path(root: Path) -> Path:
    path = root / "desktop_avatar_expressions.json"
    if path.is_symlink() or path.with_suffix(".json.lock").is_symlink():
        raise RecordNotesError("avatar_path_invalid", "画像の保存先を確認できません。")
    return within(root, path)


def _state(root: Path) -> dict:
    path = _path(root)
    if path.exists() and path.stat().st_size > MAX_STORE:
        raise RecordNotesError("avatar_image_capacity", "画像設定が保存上限に達しています。")
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_STORE + 1)
    except FileNotFoundError:
        return {}
    if len(raw) > MAX_STORE:
        raise ValueError("avatar state exceeds size limit")
    state = json.loads(raw)
    if not isinstance(state, dict) or not isinstance(state.get("images"), dict):
        raise ValueError("invalid avatar state")
    return state


def _revision(state: dict) -> str:
    return value_revision({KEY: state}, KEY)


def _legacy_asset(root: Path, slot: str) -> Path | None:
    if slot == "profile":
        path = root / constants.PROFILE_IMAGE_FILENAME
        return path if path.is_file() else None
    folder = within(root, root / constants.AVATAR_DIR)
    for suffix in appearance_images._STATIC_AVATAR_EXTENSIONS:
        path = folder / (slot + suffix)
        if path.is_file():
            return path
    return None


def _image_info(root: Path, images: dict, slot: str) -> dict:
    if slot in images:
        asset = images[slot]
        info = {"source": "registered", "version": asset["sha256"]}
        if asset.get("original_sha256"):
            info["original_sha256"] = asset["original_sha256"]
        return info
    path = _legacy_asset(root, slot)
    if path is None:
        return {"source": "missing", "version": None}
    stat = within(root, path).stat()
    return {"source": "legacy", "version": f"{stat.st_mtime_ns}-{stat.st_size}"}


def _view(room: str, root: Path, state: dict) -> dict:
    images = state.get("images", {})
    config = _legacy_config(root)
    slots = names_from_config(config)
    folder = avatar_videos.directory(root)
    mode, mode_revision = _mode_info(root)
    return {
        "room_id": room, "revision": _revision(state), "mode": mode, "mode_revision": mode_revision,
        "names_revision": _revision(config),
        "videos": {slot: avatar_videos.asset_info(folder, slot) for slot in slots},
        "framing": avatar_animation.AnimationFraming.model_validate(state.get("framing", {})).model_dump(),
        "breathing": AvatarBreathing.model_validate(state.get("breathing", {})).model_dump(),
        "images": {slot: _image_info(root, images, slot) for slot in (*slots, "profile")},
    }


def get(room: str) -> dict:
    root = room_root(room)
    return _view(room, root, _state(root))


def _cutout_original(room, request, state, image):
    from api.avatar_cutout import canvas

    if request.original_image is not None and request.original_version is not None:
        raise RecordNotesError("avatar_original_conflict", "元画像の指定を確認してください。", 422)
    if image is None or image["media_type"] != "image/png":
        raise RecordNotesError("avatar_cutout_png", "透過結果はPNGで保存してください。", 422)
    if request.original_image is not None:
        source = original = avatar_animation._image(request.original_image)
    else:
        source_data, _ = read_image(room, request.slot, request.original_version)
        source = avatar_animation._image(base64.b64encode(source_data).decode("ascii"))
        previous = state.get("images", {}).get(request.slot, {})
        original = state.get("originals", {}).get(previous.get("original_sha256")) or source
    result = canvas(base64.b64decode(image["data"]))
    if result.size != canvas(base64.b64decode(source["data"])).size or result.getchannel("A").getextrema()[0] == 255:
        raise RecordNotesError("avatar_cutout_canvas", "同じキャンバスの透過PNGを選んでください。", 422)
    return original



def _idle_touch_key(root: Path, images: dict) -> str | None:
    idle = images.get("idle")
    if idle:
        return idle.get("original_sha256") or idle["sha256"]
    for slot in ("idle", "profile"):
        path = _legacy_asset(root, slot)
        if path is not None:
            try:
                return hashlib.sha256(appearance_images._read_verified(root, path).content).hexdigest()
            except appearance_images._ImageProblem:
                continue
    return None


def save(room: str, request: SaveExpressions) -> dict:
    root = room_root(room)
    if (request.slot is None) != (request.image is None) or (
        request.slot is not None and (request.slot not in expression_names(root) or request.slot == "profile")
    ):
        raise RecordNotesError("avatar_slot_invalid", "差し替える表情を確認してください。", 422)
    image = avatar_animation._image(request.image) if request.image is not None else None
    path = _path(root)
    with get_file_lock(str(path)):
        if request.slot and request.slot not in expression_names(root):
            raise RecordNotesError("avatar_slot_invalid", "表情が変更されました。読み直してください。", 409)
        state = _state(root)
        if _revision(state) != request.revision:
            raise RecordNotesError("avatar_image_conflict", "別の画面で更新されました。", 409)
        images = dict(state.get("images", {}))
        originals = dict(state.get("originals", {}))
        if request.original_image is not None or request.original_version is not None:
            original = _cutout_original(room, request, state, image)
            originals[original["sha256"]] = original
            image["original_sha256"] = original["sha256"]
        transfer = request.touch_transfer
        transaction = nullcontext()
        if transfer:
            if not image or request.slot != "idle":
                raise RecordNotesError("avatar_touch_transfer_invalid", "基本画像の差し替え時に範囲を引き継げます。", 422)
            if transfer.source_image != _idle_touch_key(root, images):
                raise RecordNotesError("avatar_touch_transfer_conflict", "前の基本画像が変わりました。画像とタッチ範囲を読み直してください。", 409)
        if image is not None:
            images[request.slot] = image
        if sum(len(item["data"]) for item in (*images.values(), *originals.values())) > MAX_STORE - 65536:
            raise RecordNotesError("avatar_image_capacity", "ルームの画像が保存上限に達しています。", 413)
        updated = {"framing": request.framing.model_dump(), "images": images, "originals": originals}
        if request.breathing is not None:
            updated["breathing"] = request.breathing.model_dump()
        elif "breathing" in state:
            updated["breathing"] = state["breathing"]
        if transfer:
            transaction = avatar_touch_settings.stage_transfer(
                room, image.get("original_sha256") or image["sha256"], transfer,
                is_published=lambda: _state(root) == updated,
            )
        with transaction:
            _atomic_json_write(str(path), updated, durable=True)
    return _view(room, root, updated)


def read_image(room: str, slot: str, version: str, *, original: bool = False) -> tuple[bytes, str]:
    root = room_root(room)
    if slot not in (*expression_names(root), "profile"):
        raise RecordNotesError("avatar_slot_invalid", "画像が見つかりません。", 404)
    state = _state(root)
    images = state.get("images", {})
    if version != _image_info(root, images, slot)["version"]:
        raise RecordNotesError("avatar_image_changed", "画像が更新されました。", 404)
    if slot in images:
        asset = images[slot]
        if original:
            asset = state.get("originals", {}).get(asset.get("original_sha256"))
            if not asset:
                raise RecordNotesError("avatar_original_missing", "元画像が見つかりません。", 404)
        data = base64.b64decode(asset["data"], validate=True)
        if hashlib.sha256(data).hexdigest() != asset["sha256"] or asset["media_type"] not in {
            "image/png", "image/jpeg", "image/webp",
        }:
            raise ValueError("invalid stored avatar")
        return data, asset["media_type"]
    path = _legacy_asset(root, slot)
    if path is None:
        raise RecordNotesError("avatar_image_missing", "画像が見つかりません。", 404)
    try:
        verified = appearance_images._read_verified(root, path)
    except appearance_images._ImageProblem as exc:
        raise RecordNotesError("avatar_image_invalid", "静止画を読み込めません。", 422) from exc
    return verified.content, verified.media_type
