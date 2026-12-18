"""旧ルーム設定と共有する所有者向けの作成・プロフィール管理。"""
from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Response
from filelock import Timeout
from pydantic import BaseModel, ConfigDict, Field, field_validator

import room_manager
import timers
from agent_delegation import manager as delegation_manager
from api import lite_runtime_controls
from api.lite_features import _ensure_main_mutation_allowed


class RoomProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    room_name: str = Field(min_length=1, max_length=80)
    user_display_name: str = Field(default="", max_length=80)
    agent_display_name: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=4000)


class RoomCreate(RoomProfile):
    model_config = ConfigDict(str_strip_whitespace=False)

    system_prompt: str = Field(default="", max_length=100000)

    @field_validator("system_prompt", mode="before")
    @classmethod
    def check_prompt(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("システムプロンプトに使用できない文字が含まれています。")
        return value


class RoomUpdate(RoomProfile):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")


PersonaKind = Literal["system_prompt", "core_memory"]


class PersonaUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    loaded_room_id: str
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    body: str = Field(max_length=100000)


class RoomDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirm_room_id: str = Field(min_length=1, max_length=80)
    confirmed: bool = False


def _call(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except room_manager.RoomNameConflict as exc:
        raise HTTPException(409, detail={"code": "room_name_conflict", "message": str(exc)}) from exc
    except room_manager.PersonaTextConflict as exc:
        raise HTTPException(409, detail={"code": "persona_text_conflict", "message": str(exc)}) from exc
    except room_manager.RoomProfileConflict as exc:
        raise HTTPException(409, detail={"code": "room_profile_conflict", "message": str(exc)}) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, detail={"code": "room_profile_missing", "message": "ルーム設定を確認できません。"}) from exc
    except (OSError, ValueError, Timeout) as exc:
        raise HTTPException(422 if isinstance(exc, ValueError) else 503,
                            detail={"code": "room_profile_error", "message": "ルーム名と設定を確認してください。"}) from exc


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/desktop/rooms", dependencies=[Depends(require_owner)])

    @router.post("", status_code=201)
    def create(request: RoomCreate, response: Response):
        response.headers["Cache-Control"] = "no-store"
        room_id = _call(room_manager.create_room_with_content, **request.model_dump())
        return _call(room_manager.read_room_profile, room_id)

    @router.get("/{room_id}")
    def profile(room_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return _call(room_manager.read_room_profile, room_id)

    @router.put("/{room_id}")
    def update(room_id: str, request: RoomUpdate, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            _ensure_main_mutation_allowed(room_id)
        except ValueError as exc:
            raise HTTPException(409, detail={"code": "room_profile_locked",
                                            "message": "外出中のルーム設定は帰宅後に変更できます。"}) from exc
        return _call(room_manager.save_room_profile, room_id, request.model_dump(exclude={"revision"}),
                     revision=request.revision)

    @router.get("/{room_id}/persona/{kind}")
    def persona_text(room_id: str, kind: PersonaKind, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return _call(room_manager.read_persona_text, room_id, kind)

    @router.put("/{room_id}/persona/{kind}")
    def update_persona_text(room_id: str, kind: PersonaKind, request: PersonaUpdate, response: Response):
        response.headers["Cache-Control"] = "no-store"
        if request.loaded_room_id != room_id:
            raise HTTPException(409, "読込元と保存先のルームが一致しません。")
        try:
            _ensure_main_mutation_allowed(room_id)
        except ValueError as exc:
            raise HTTPException(409, "外出中のルーム設定は帰宅後に変更できます。") from exc
        return _call(room_manager.save_persona_text, room_id, kind, request.body, revision=request.revision)

    @router.delete("/{room_id}")
    def delete_room(room_id: str, response: Response, request: RoomDeleteRequest = Body(...)):
        response.headers["Cache-Control"] = "no-store"
        if not request.confirmed or request.confirm_room_id != room_id:
            raise HTTPException(422, detail={"code": "room_delete_unconfirmed", "message": "削除確認のため、対象のルームIDを正確に入力してください。"})
        profile = _call(room_manager.read_room_profile, room_id)
        if profile.get("revision") != request.revision:
            raise HTTPException(409, detail={"code": "room_profile_conflict", "message": "別の画面でルーム設定が変更されました。読み直してから再確認してください。"})
        try:
            _ensure_main_mutation_allowed(room_id)
        except ValueError as exc:
            raise HTTPException(409, detail={"code": "room_profile_locked", "message": "外出中のルームは帰宅後に削除できます。"}) from exc
        if lite_runtime_controls.get_active_lite_requests(room_id):
            raise HTTPException(409, detail={"code": "room_busy", "message": "進行中のチャット応答が完了してから削除してください。"})
        try:
            tasks = delegation_manager._load_tasks().get("tasks", {})
            if any(
                isinstance(task, dict)
                and task.get("room_name") == room_id
                and task.get("status") in {"pending", "queued", "running"}
                for task in tasks.values()
            ):
                raise HTTPException(409, detail={"code": "room_busy", "message": "実行中の委任タスクが完了してから削除してください。"})
        except HTTPException:
            raise
        except Exception:
            pass
        for active_timer in list(timers.ACTIVE_TIMERS):
            if getattr(active_timer, "room_name", "") == room_id:
                try:
                    active_timer.stop()
                except Exception:
                    pass
        if not room_manager.delete_room(room_id):
            raise HTTPException(503, detail={"code": "room_delete_failed", "message": "ルームをゴミ箱へ移動できませんでした。"})
        return {"deleted_room_id": room_id, "status": "trashed"}

    return router
