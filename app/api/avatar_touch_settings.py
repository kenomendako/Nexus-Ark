"""ルーム内のアバター画像ごとに共有するタッチ設定。

端末の下書きはブラウザへ保持し、保存した確定値だけを専用ファイルへ
CASで保存する。読取時に初期化せず、他のルーム設定にも触れない。
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from file_lock_utils import _atomic_json_write, get_file_lock
from settings_snapshot import read_settings_json
from api.schemas import AVATAR_CONTACT_ID_PATTERN, AVATAR_TOUCH_PARTICLES
from api.record_notes import RecordNotesError, room_root, within


SETTINGS_FILE = "avatar_touch_settings.json"
IMAGE_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
REGION_WORDING_KEYS = frozenset(("poke", "hold", "slow", "normal", "fast"))
REGION_KEYS = frozenset(("x", "y", "width", "height", "enabled", "name", "wording", "particles", "reaction"))
SETTINGS_KEYS = frozenset(("regions", "wording", "two_finger", "particles"))
CONTACT_ID = re.compile(AVATAR_CONTACT_ID_PATTERN)


class AvatarTouchSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_revision: str = Field(..., min_length=64, max_length=64)
    settings: dict[str, Any]


def _image_sha256(value: str) -> str:
    if not isinstance(value, str) or IMAGE_SHA256.fullmatch(value) is None:
        raise RecordNotesError("invalid_avatar_image", "アバター画像の識別子を確認してください。", 422)
    return value


def _wording(value: Any) -> dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, dict) or any(key not in REGION_WORDING_KEYS for key in value):
        raise RecordNotesError("invalid_avatar_touch_settings", "タッチ表現の設定を確認してください。", 422)
    result: dict[str, str] = {}
    for key, text in value.items():
        if (not isinstance(text, str) or not 1 <= len(text) <= 32
                or not text.isprintable() or text.strip() != text
                or not text.rstrip("。").strip()):
            raise RecordNotesError("invalid_avatar_touch_settings", "タッチ表現の設定を確認してください。", 422)
        result[key] = text
    return result


def _particles(value: Any) -> dict[str, str]:
    if not isinstance(value, dict) or any(
        key not in REGION_WORDING_KEYS or not isinstance(particle, str) or particle not in AVATAR_TOUCH_PARTICLES
        for key, particle in value.items()
    ):
        raise RecordNotesError("invalid_avatar_touch_settings", "助詞の設定を確認してください。", 422)
    return dict(value)


def _region(key: str, value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or any(name not in REGION_KEYS for name in value):
        raise RecordNotesError("invalid_avatar_touch_settings", "触れる範囲の設定を確認してください。", 422)
    required = ("x", "y", "width", "height", "enabled")
    if any(name not in value for name in required):
        raise RecordNotesError("invalid_avatar_touch_settings", "触れる範囲の設定を確認してください。", 422)
    for name in ("x", "y"):
        if type(value[name]) is not int or not 0 <= value[name] <= 100:
            raise RecordNotesError("invalid_avatar_touch_settings", "触れる範囲の設定を確認してください。", 422)
    if type(value["width"]) is not int or not 4 <= value["width"] <= 100:
        raise RecordNotesError("invalid_avatar_touch_settings", "触れる範囲の設定を確認してください。", 422)
    if type(value["height"]) is not int or not 4 <= value["height"] <= 100:
        raise RecordNotesError("invalid_avatar_touch_settings", "触れる範囲の設定を確認してください。", 422)
    if type(value["enabled"]) is not bool:
        raise RecordNotesError("invalid_avatar_touch_settings", "触れる範囲の設定を確認してください。", 422)
    if key not in {"cheek", "hand"}:
        try:
            identifier = uuid.UUID(key)
        except (ValueError, AttributeError):
            identifier = None
        if identifier is None or identifier.version != 4 or str(identifier) != key:
            raise RecordNotesError("invalid_avatar_touch_settings", "追加部位の識別子を確認してください。", 422)
    if "name" in value or key not in {"cheek", "hand"}:
        name = value.get("name")
        if (not isinstance(name, str) or not 1 <= len(name) <= 24
                or name.strip() != name or not name.isprintable()):
            raise RecordNotesError("invalid_avatar_touch_settings", "部位の名前を確認してください。", 422)
    result = {name: value[name] for name in required}
    if "name" in value:
        result["name"] = value["name"]
    if "wording" in value:
        result["wording"] = _wording(value["wording"])
    if "particles" in value:
        result["particles"] = _particles(value["particles"])
    if "reaction" in value:
        reaction = value["reaction"]
        if reaction not in ("hand", "cheek", "heartbeat", "none"):
            raise RecordNotesError("invalid_avatar_touch_settings", "専用反応の設定を確認してください。", 422)
        result["reaction"] = reaction
    return result


def _settings(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or any(key not in SETTINGS_KEYS for key in value):
        raise RecordNotesError("invalid_avatar_touch_settings", "タッチ設定を確認してください。", 422)
    regions = value.get("regions", {})
    if not isinstance(regions, dict) or len(regions) > 14:
        raise RecordNotesError("invalid_avatar_touch_settings", "触れる範囲の数を確認してください。", 422)
    normalized_regions = {key: _region(key, region) for key, region in regions.items()}
    result: dict[str, Any] = {"regions": normalized_regions}
    if "wording" in value:
        result["wording"] = _wording(value["wording"])
    if "particles" in value:
        result["particles"] = _particles(value["particles"])
    if "two_finger" in value:
        contact = value["two_finger"]
        if contact is not None and (not isinstance(contact, str) or CONTACT_ID.fullmatch(contact) is None):
            raise RecordNotesError("invalid_avatar_touch_settings", "2本指タップの割り当てを確認してください。", 422)
        result["two_finger"] = contact
    return result


def _path(room: str) -> Path:
    root = room_root(room)
    return within(root, root / SETTINGS_FILE)


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    if path.is_symlink():
        raise RecordNotesError("avatar_touch_settings_read_failed", "タッチ設定の保存先を確認できません。")
    try:
        value = read_settings_json(path)
    except (OSError, ValueError, UnicodeError) as exc:
        raise RecordNotesError("avatar_touch_settings_read_failed", "タッチ設定を取得できません。") from exc
    if any(not isinstance(key, str) or IMAGE_SHA256.fullmatch(key) is None for key in value):
        raise RecordNotesError("avatar_touch_settings_read_failed", "タッチ設定の画像識別子を確認できません。")
    for settings in value.values():
        _settings(settings)
    return value


def _revision(mapping: dict[str, Any], image_sha256: str) -> str:
    payload = {"state": "value", "value": mapping[image_sha256]} if image_sha256 in mapping else {"state": "absent"}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def get_settings(room: str, image_sha256: str) -> dict[str, Any]:
    image_sha256 = _image_sha256(image_sha256)
    path = _path(room)
    try:
        # JSONはatomic replaceで保存するため、GETはlock sidecarを作らず純読取する。
        mapping = _read(path)
    except RecordNotesError:
        raise
    except OSError as exc:
        raise RecordNotesError("avatar_touch_settings_read_failed", "タッチ設定を取得できません。") from exc
    return {"room_id": room, "image_sha256": image_sha256,
            "revision": _revision(mapping, image_sha256),
            "settings": mapping.get(image_sha256)}


def put_settings(room: str, image_sha256: str, request: AvatarTouchSettingsUpdate) -> dict[str, Any]:
    image_sha256 = _image_sha256(image_sha256)
    if IMAGE_SHA256.fullmatch(request.base_revision) is None:
        raise RecordNotesError("avatar_touch_settings_revision_required", "取得済みのタッチ設定から保存してください。", 422)
    normalized = _settings(request.settings)
    path = _path(room)
    try:
        with get_file_lock(path.as_posix()):
            mapping = _read(path)
            if _revision(mapping, image_sha256) != request.base_revision:
                raise RecordNotesError("avatar_touch_settings_conflict", "別の端末でタッチ設定が更新されました。現在の調整を保持して、最新の設定を確認してください。", 409)
            mapping[image_sha256] = normalized
            _atomic_json_write(path.as_posix(), mapping, indent=2, durable=True)
            revision = _revision(mapping, image_sha256)
    except RecordNotesError:
        raise
    except OSError as exc:
        raise RecordNotesError("avatar_touch_settings_save_unconfirmed", "タッチ設定の保存結果を確認できません。調整内容を保持します。") from exc
    return {"room_id": room, "image_sha256": image_sha256, "revision": revision,
            "settings": mapping.get(image_sha256)}


class AvatarTouchTransfer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_image: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    regions: dict[str, Any]


@contextmanager
def stage_transfer(room: str, destination: str, request: AvatarTouchTransfer, *, is_published=lambda: False):
    """Prepare a new image's regions while holding the same lock as ordinary touch edits."""
    path = _path(room)
    with get_file_lock(path.as_posix()):
        mapping = _read(path)
        if destination in mapping:
            yield
            return
        source = mapping.get(request.source_image)
        if not source or _revision(mapping, request.source_image) != request.source_revision:
            raise RecordNotesError("avatar_touch_transfer_conflict", "前の画像の範囲が変わりました。最新の設定を読み直してください。", 409)
        source_regions = source.get("regions", {})
        if not request.regions or request.regions.keys() != source_regions.keys():
            raise RecordNotesError("avatar_touch_transfer_invalid", "引き継ぐ範囲を確認してください。", 422)
        regions = {}
        for key, previous in source_regions.items():
            submitted = request.regions[key]
            if not isinstance(submitted, dict):
                raise RecordNotesError("avatar_touch_transfer_invalid", "引き継ぐ範囲を確認してください。", 422)
            regions[key] = {**previous, **{field: submitted.get(field) for field in ("x", "y", "width", "height")}}
        normalized = _settings({**source, "regions": regions})
        _atomic_json_write(path.as_posix(), {**mapping, destination: normalized}, indent=2, durable=True)
        try:
            yield
        except Exception:
            # 置換後の同期だけに失敗した場合、すでに公開された画像の範囲を残す。
            if not is_published():
                _atomic_json_write(path.as_posix(), mapping, indent=2, durable=True)
            raise
