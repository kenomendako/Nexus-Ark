"""旧本体と共通のルーム別送信コンテキスト設定。"""
import hashlib
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

import config_manager
import constants
import room_manager
from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root, within
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision


class MemoryContextUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    changes: dict[str, Any]


_CHOICES = {
    "api_history_limit": constants.API_HISTORY_LIMIT_OPTIONS,
    "episode_memory_lookback_days": constants.EPISODIC_MEMORY_OPTIONS,
}


def _read(room):
    if room_manager.is_system_room_dir(room):
        raise RecordNotesError("invalid_room", "ルームを確認できません。", 404)
    path = room_root(room)
    config = read_settings_json(within(path, path / "room_config.json"))
    overrides = config.get("override_settings", {})
    if not isinstance(overrides, dict):
        raise ValueError("invalid room settings")
    hashes = {key: value_revision(overrides, key) for key in config_manager.MEMORY_CONTEXT_DEFAULTS}
    values = {key: overrides[key] if overrides.get(key) is not None else default
              for key, default in config_manager.MEMORY_CONTEXT_DEFAULTS.items()}
    revision = hashlib.sha256(json.dumps([room, hashes], sort_keys=True).encode()).hexdigest()
    return {
        "room_id": room, "room_name": config.get("room_name") or room,
        "revision": revision, "values": values, "choices": _CHOICES,
        "summary_min": constants.AUTO_SUMMARY_MIN_THRESHOLD,
        "summary_max": constants.AUTO_SUMMARY_MAX_THRESHOLD,
    }, hashes


def get(room):
    return _read(room)[0]


def put(room, request):
    try:
        _ensure_main_mutation_allowed(room)
    except ValueError as exc:
        raise RecordNotesError("presence_locked", str(exc), 409) from exc
    changes = request.changes
    defaults = config_manager.MEMORY_CONTEXT_DEFAULTS
    if not changes or changes.keys() - defaults.keys():
        raise RecordNotesError("memory_context_invalid", "変更項目を確認してください。", 422)
    for key, value in changes.items():
        if key in _CHOICES:
            valid = isinstance(value, str) and value in _CHOICES[key]
        elif key == "auto_summary_threshold":
            valid = type(value) is int and constants.AUTO_SUMMARY_MIN_THRESHOLD <= value <= constants.AUTO_SUMMARY_MAX_THRESHOLD
        else:
            valid = type(value) is bool
        if not valid:
            raise RecordNotesError("memory_context_invalid", "設定値を確認してください。", 422)
    snapshot, hashes = _read(room)
    if request.revision != snapshot["revision"]:
        raise SettingsConflictError("memory context changed")
    if room_manager.update_room_config(room, {"override_settings": changes}, expected_value_hashes=hashes) is False:
        raise ValueError("room settings were not saved")
    return get(room)
