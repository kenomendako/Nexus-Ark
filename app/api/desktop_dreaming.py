"""独自UIの睡眠時記憶整理設定と実行状態。"""
from datetime import date

from fastapi import APIRouter, HTTPException, Response
from filelock import Timeout
from pydantic import BaseModel, ConfigDict, Field, StrictBool

import alarm_manager
import config_manager
import room_manager
from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root, within
from dreaming_manager import DreamingManager
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision

router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-dreaming")
SETTINGS_KEY = "sleep_consolidation"


class DreamingOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    update_episodic_memory: StrictBool = True
    update_memory_index: StrictBool = True
    update_current_log_index: StrictBool = True
    update_entity_memory: StrictBool = True
    compress_old_episodes: StrictBool = True


class DreamingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    settings: DreamingOptions
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")


class DreamingRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: StrictBool


def _read_room(room_id):
    try:
        root = room_root(room_id)
        path = within(root, root / "room_config.json")
        overrides = read_settings_json(path).get("override_settings", {})
        if not isinstance(overrides, dict):
            raise ValueError
        return root, overrides
    except RecordNotesError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    except (OSError, ValueError):
        raise HTTPException(503, "睡眠時記憶整理の設定を読み込めませんでした。") from None


def _require_mutation(room_id):
    try:
        _ensure_main_mutation_allowed(room_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


def _jobs(room_id):
    try:
        data = read_settings_json(alarm_manager._maintenance_status_path())
    except FileNotFoundError:
        return {}, False
    except (OSError, ValueError):
        return {}, True

    rooms = data.get("rooms", {})
    room = rooms.get(room_id, {}) if isinstance(rooms, dict) else None
    jobs = room.get("jobs", {}) if isinstance(room, dict) else None
    if not isinstance(jobs, dict):
        return {}, True
    fields = ("label", "last_status", "last_message", "last_success_at", "last_failure_at")
    return {
        key: {field: job[field] for field in fields if isinstance(job.get(field), str)}
        for key, job in jobs.items() if isinstance(job, dict)
    }, False


def _state(room_id, overrides):
    stored = overrides.get(SETTINGS_KEY)
    stored = stored if isinstance(stored, dict) else {}
    jobs, status_unavailable = _jobs(room_id)
    return {
        "room_id": room_id,
        "settings": {key: bool(stored.get(key, True)) for key in DreamingOptions.model_fields},
        "revision": value_revision(overrides, SETTINGS_KEY),
        "running": alarm_manager.is_sleep_maintenance_running(room_id),
        "jobs": jobs,
        "status_unavailable": status_unavailable,
    }


@router.get("")
def read_dreaming(room_id: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    _, overrides = _read_room(room_id)
    return _state(room_id, overrides)


@router.put("")
def save_dreaming(room_id: str, body: DreamingUpdate):
    _read_room(room_id)
    _require_mutation(room_id)
    try:
        saved = room_manager.update_room_config(
            room_id,
            {SETTINGS_KEY: body.settings.model_dump(exclude_unset=True)},
            expected_value_hashes={SETTINGS_KEY: body.revision},
        )
    except SettingsConflictError:
        raise HTTPException(409, "睡眠時記憶整理の設定が変更されています。再読込してください。") from None
    except (OSError, ValueError, Timeout):
        saved = False
    if not saved:
        raise HTTPException(503, "睡眠時記憶整理の設定を保存できませんでした。")
    _, overrides = _read_room(room_id)
    return _state(room_id, overrides)


@router.post("/run")
def run_dreaming(room_id: str, body: DreamingRun):
    root, overrides = _read_room(room_id)
    _require_mutation(room_id)
    if not body.confirmed:
        raise HTTPException(422, "睡眠時記憶整理の実行を確認してください。")

    state = _state(room_id, overrides)
    if state["running"]:
        return {**state, "accepted": False}

    memory = root / "memory"
    dreaming = memory / "dreaming"
    try:
        within(root, dreaming)
        within(root, memory / "insights.json")
        for path in dreaming.glob("*.json"):
            within(root, path)
    except RecordNotesError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None

    api_key_name = config_manager.get_active_gemini_api_key_name(room_id)
    api_key = config_manager.GEMINI_API_KEYS.get(api_key_name)
    if not api_key or str(api_key).startswith("YOUR_API_KEY"):
        raise HTTPException(409, "有効なGemini APIキーをルームに設定してください。")

    try:
        settings = config_manager.get_effective_settings(room_id)
        manager = DreamingManager(room_id, api_key)
        has_dreamed = alarm_manager._has_real_dream_today(manager._load_insights(), date.today())
        accepted = alarm_manager.submit_sleep_maintenance(
            room_id, settings, api_key_name, api_key, motivation_log=None,
            has_dreamed_today=has_dreamed, skip_quiet_action=True,
        )
    except Exception:
        raise HTTPException(503, "睡眠時記憶整理を開始できませんでした。") from None
    return {**_state(room_id, overrides), "accepted": accepted}
