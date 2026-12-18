"""旧本体のアラーム保存先を使う所有者向け管理API。"""

from __future__ import annotations

import datetime as _datetime
import hashlib
import json
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from filelock import Timeout
from pydantic import BaseModel, ConfigDict, Field, field_validator

import alarm_manager
import constants
import lite_travel
import room_manager
from file_lock_utils import safe_json_update


_DAY_NAMES = {"月": "mon", "火": "tue", "水": "wed", "木": "thu", "金": "fri", "土": "sat", "日": "sun"}
_VALID_DAYS = set(_DAY_NAMES.values())


class AlarmCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    room_id: str = Field(min_length=1, max_length=160)
    context_memo: str = Field(default="時間になりました", max_length=4000)
    days: list[str] = Field(default_factory=list, max_length=7)
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    is_emergency: bool = False

    @field_validator("days", mode="before")
    @classmethod
    def validate_days(cls, value):
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("曜日は配列で指定してください。")
        normalized = []
        for item in value:
            token = _DAY_NAMES.get(str(item), str(item).lower()[:3])
            if token not in _VALID_DAYS:
                raise ValueError("曜日を確認してください。")
            if token not in normalized:
                normalized.append(token)
        return normalized

    @field_validator("date")
    @classmethod
    def validate_date(cls, value):
        if value is None:
            return value
        try:
            _datetime.date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("日付を確認してください。") from exc
        return value


class AlarmUpdate(AlarmCreate):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    enabled: bool = True


def _revision(alarms: list[dict[str, Any]]) -> str:
    payload = json.dumps(sorted(alarms, key=lambda row: row["id"]), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _load() -> list[dict[str, Any]]:
    return list(alarm_manager.load_alarms() or [])


def _snapshot() -> dict[str, Any]:
    alarms = _load()
    rows = [_public(row) for row in alarms]
    return {"alarms": rows, "revision": _revision(rows)}


def _public(row: dict[str, Any]) -> dict[str, Any]:
    days = [str(value).lower()[:3] for value in row.get("days", [])]
    return {
        "id": str(row.get("id", "")),
        "time": str(row.get("time", "")),
        "date": row.get("date"),
        "days": days,
        "room_id": str(row.get("character") or row.get("room_name") or ""),
        "context_memo": str(row.get("context_memo") or ""),
        "enabled": bool(row.get("enabled", True)),
        "is_emergency": bool(row.get("is_emergency", False)),
    }


def _check_room(room_id: str) -> str:
    try:
        room_id = lite_travel._validate_room_name(room_id)
        known = {folder for _, folder in room_manager.get_room_list_for_ui()}
        if room_id not in known:
            raise ValueError("対象ルームが見つかりません。")
        return room_id
    except Exception as exc:
        raise HTTPException(422, detail={"code": "alarm_room_invalid", "message": "対象ルームを確認してください。"}) from exc


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, Timeout):
        return HTTPException(503, detail={"code": "alarm_busy", "message": "アラームが別の画面で更新されています。少し待って再確認してください。"})
    if isinstance(exc, ValueError):
        return HTTPException(422, detail={"code": "alarm_invalid", "message": str(exc)})
    return HTTPException(503, detail={"code": "alarm_storage_error", "message": "アラームを保存できませんでした。"})


def _prepare(data: dict[str, Any], alarm_id: str, *, enabled: bool) -> dict[str, Any]:
    """旧 ``set_personal_alarm`` と同じく、曜日なしは次回の日付を持たせる。"""
    data = dict(data)
    data["id"] = alarm_id
    data["enabled"] = enabled
    data["days"] = list(data.get("days") or [])
    if data["days"]:
        data.pop("date", None)
    elif not data.get("date"):
        now = _datetime.datetime.now()
        target = _datetime.datetime.strptime(data["time"], "%H:%M").time()
        day = now.date() + _datetime.timedelta(days=1 if target <= now.time() else 0)
        data["date"] = day.isoformat()
    return data


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/desktop/alarms", dependencies=[Depends(require_owner)])

    @router.get("")
    def list_alarms(response: Response):
        response.headers["Cache-Control"] = "no-store"
        return _snapshot()

    @router.post("", status_code=201)
    def create(request: AlarmCreate, response: Response):
        response.headers["Cache-Control"] = "no-store"
        room_id = _check_room(request.room_id)
        data = request.model_dump()
        data["character"] = room_id
        data.pop("room_id", None)
        data = _prepare(data, str(uuid4()), enabled=True)
        try:
            if not alarm_manager.add_alarm_entry(data):
                raise HTTPException(409, detail={"code": "alarm_duplicate", "message": "同じ時刻・ルームのアラームが既にあります。"})
        except HTTPException:
            raise
        except Exception as exc:
            raise _error(exc) from exc
        return {"alarm": _public(data), **_snapshot()}

    @router.put("/{alarm_id}")
    def update(alarm_id: str, request: AlarmUpdate, response: Response):
        response.headers["Cache-Control"] = "no-store"
        room_id = _check_room(request.room_id)
        updated = request.model_dump()
        updated["character"] = room_id
        updated.pop("room_id", None)
        updated = _prepare(updated, alarm_id, enabled=request.enabled)
        def replace(data):
            rows = data.get("alarms", [])
            if _revision([_public(row) for row in rows]) != request.revision:
                raise HTTPException(409, detail={"code": "alarm_conflict", "message": "別の画面で更新されています。"})
            index = next((i for i, row in enumerate(rows) if str(row.get("id")) == alarm_id), None)
            if index is None:
                raise HTTPException(404, detail={"code": "alarm_missing", "message": "アラームが見つかりません。"})
            if alarm_manager.find_duplicate_alarm(updated, rows[:index] + rows[index + 1:]):
                raise HTTPException(409, detail={"code": "alarm_duplicate", "message": "予定が重なるアラームが既にあります。"})
            rows[index] = {**rows[index], **updated, "date": updated.get("date")}
            rows[index].pop("revision", None)
            if "room_name" in rows[index]:
                rows[index]["room_name"] = room_id
            return data

        try:
            safe_json_update(constants.ALARMS_FILE, replace, default={"alarms": [], "timers": []})
            alarm_manager.load_alarms()
        except HTTPException:
            raise
        except Exception as exc:
            raise _error(exc) from exc
        return {"alarm": _public(updated), **_snapshot()}

    @router.delete("/{alarm_id}")
    def delete(alarm_id: str, revision: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        current = _load()
        if _revision([_public(row) for row in current]) != revision:
            raise HTTPException(409, detail={"code": "alarm_conflict", "message": "別の画面で更新されています。入力内容を保持して再確認してください。"})
        if not any(str(row.get("id")) == alarm_id for row in current):
            raise HTTPException(404, detail={"code": "alarm_missing", "message": "アラームが見つかりません。"})
        removed = False

        def remove(data):
            nonlocal removed
            if not isinstance(data, dict):
                data = {"alarms": [], "timers": []}
            data.setdefault("alarms", [])
            data.setdefault("timers", [])
            if _revision([_public(row) for row in data["alarms"]]) != revision:
                raise HTTPException(409, detail={"code": "alarm_conflict", "message": "別の画面で更新されています。入力内容を保持して再確認してください。"})
            original = len(data["alarms"])
            data["alarms"] = [row for row in data["alarms"] if str(row.get("id")) != alarm_id]
            removed = len(data["alarms"]) != original
            return data

        try:
            safe_json_update(constants.ALARMS_FILE, remove, default={"alarms": [], "timers": []})
            alarm_manager.load_alarms()
        except HTTPException:
            raise
        except Exception as exc:
            raise _error(exc) from exc
        if not removed:
            raise HTTPException(404, detail={"code": "alarm_missing", "message": "アラームが見つかりません。"})
        return _snapshot()

    return router
