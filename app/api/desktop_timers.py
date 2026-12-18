"""所有者向けの通常タイマー・ポモドーロタイマー管理API。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

import config_manager
import lite_travel
import room_manager
import timers
from api.lite_features import _ensure_main_mutation_allowed


class TimerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: Literal["normal", "pomodoro"] = "normal"
    room_id: str = Field(min_length=1, max_length=160)
    duration_minutes: float = Field(default=10.0, gt=0, le=1440)
    theme: str = Field(default="時間になりました", max_length=500)
    work_minutes: float = Field(default=25.0, gt=0, le=240)
    break_minutes: float = Field(default=5.0, gt=0, le=120)
    cycles: int = Field(default=4, ge=1, le=12)
    work_end_theme: str = Field(default="作業終了。休憩に入ってください。", max_length=500)
    break_end_theme: str = Field(default="休憩終了。作業を再開しましょう。", max_length=500)

    @model_validator(mode="after")
    def _reject_autonomous_prefix(self) -> "TimerCreate":
        if self.theme.startswith("【自律行動】"):
            raise ValueError("「【自律行動】」で始まるテーマはシステム予約のため指定できません。")
        return self


def _check_room(room_id: str) -> str:
    try:
        normalized = lite_travel._validate_room_name(room_id)
        known = {folder for _, folder in room_manager.get_room_list_for_ui()}
        if normalized not in known:
            raise ValueError("対象ルームが見つかりません。")
        return normalized
    except Exception as exc:
        raise HTTPException(422, detail={"code": "timer_room_invalid", "message": "対象ルームを確認してください。"}) from exc


def _public_timer(timer: timers.UnifiedTimer) -> dict[str, Any]:
    is_pomo = timer.timer_type == "ポモドーロタイマー"
    remaining = max(0, int(round(timer.get_remaining_time())))
    payload: dict[str, Any] = {
        "id": str(getattr(timer, "timer_id", "") or ""),
        "kind": "pomodoro" if is_pomo else "normal",
        "timer_type": timer.timer_type,
        "room_id": str(timer.room_name or ""),
        "remaining_seconds": remaining,
        "started_at": timer.start_time,
    }
    if is_pomo:
        payload.update({
            "theme": f"作業 {timer.kwargs.get('work_minutes', 25)}分 / 休憩 {timer.kwargs.get('break_minutes', 5)}分 × {timer.cycles}回",
            "work_minutes": timer.kwargs.get("work_minutes", 25),
            "break_minutes": timer.kwargs.get("break_minutes", 5),
            "cycles": int(timer.cycles),
            "work_end_theme": str(timer.break_theme or ""),
            "break_end_theme": str(timer.work_theme or ""),
        })
    else:
        payload.update({
            "theme": str(timer.theme or "時間になりました"),
            "duration_minutes": timer.kwargs.get("duration_minutes", 10),
        })
    return payload


def _user_timers() -> list[dict[str, Any]]:
    rows = []
    for timer in list(timers.ACTIVE_TIMERS):
        if timers.is_autonomous_schedule_timer(timer):
            continue
        stop_event = getattr(timer, "_stop_event", None)
        if stop_event is not None and stop_event.is_set():
            continue
        rows.append(_public_timer(timer))
    return rows


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/desktop/timers", dependencies=[Depends(require_owner)])

    @router.get("")
    def list_timers(response: Response):
        response.headers["Cache-Control"] = "no-store"
        return {"timers": _user_timers()}

    @router.post("", status_code=201)
    def create_timer(request: TimerCreate, response: Response):
        response.headers["Cache-Control"] = "no-store"
        room_id = _check_room(request.room_id)
        try:
            _ensure_main_mutation_allowed(room_id)
        except ValueError as exc:
            raise HTTPException(409, detail={"code": "timer_room_locked", "message": str(exc)}) from exc

        api_key_name = config_manager.get_latest_api_key_name_from_config() or ""
        if request.kind == "pomodoro":
            for active in list(timers.ACTIVE_TIMERS):
                if active.room_name == room_id and active.timer_type == "ポモドーロタイマー":
                    raise HTTPException(409, detail={"code": "pomodoro_already_running", "message": "このルームでは既にポモドーロタイマーが実行中です。"})
            # UnifiedTimer のポモドーロ実装は作業終了時に break_theme、休憩終了時に work_theme を発火する。
            timer = timers.UnifiedTimer(
                timer_type="ポモドーロタイマー",
                room_name=room_id,
                api_key_name=api_key_name,
                work_minutes=request.work_minutes,
                break_minutes=request.break_minutes,
                cycles=request.cycles,
                work_theme=request.break_end_theme or "休憩終了。作業を再開しましょう。",
                break_theme=request.work_end_theme or "作業終了。休憩に入ってください。",
            )
        else:
            timer = timers.UnifiedTimer(
                timer_type="通常タイマー",
                room_name=room_id,
                api_key_name=api_key_name,
                duration_minutes=request.duration_minutes,
                normal_timer_theme=request.theme or "時間になりました",
            )
        timer.start()
        return {"timer": _public_timer(timer), "timers": _user_timers()}

    @router.delete("/{timer_id}")
    def cancel_timer(timer_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        target = next(
            (
                t
                for t in list(timers.ACTIVE_TIMERS)
                if str(getattr(t, "timer_id", "")) == timer_id and not timers.is_autonomous_schedule_timer(t)
            ),
            None,
        )
        if target is None:
            raise HTTPException(404, detail={"code": "timer_missing", "message": "タイマーが見つかりません。"})
        target.stop()
        return {"timers": _user_timers()}

    return router
