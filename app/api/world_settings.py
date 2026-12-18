"""所有者向けワールド・ビルダー。旧本体と同じ保存先へ限定編集する。"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from filelock import Timeout
from pydantic import BaseModel, ConfigDict, Field

from api import lite_features
from api.record_notes import RecordNotesError, room_root
import world_settings_editor as editor


class WorldSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    operation: Literal["upsert_place", "delete_place", "add_area", "raw"]
    area: str = Field(default="", max_length=120)
    place: str = Field(default="", max_length=120)
    content: str = Field(default="", max_length=2 * 1024 * 1024)
    raw: str = Field(default="", max_length=2 * 1024 * 1024)


def _call(room_id, request=None):
    room_root(room_id)
    if request is None:
        return editor.get_world_settings(room_id)
    try:
        lite_features._ensure_main_mutation_allowed(room_id)
    except ValueError as exc:
        raise RecordNotesError("world_settings_locked", "外出中、または外出状態を確認できないため保存を保留しました。", 409) from exc
    return editor.save_world_settings(
        room_id, request.version, request.operation,
        area=request.area, place=request.place, content=request.content, raw=request.raw,
    )


def create_router(require_owner):
    router = APIRouter(dependencies=[Depends(require_owner)])

    def execute(room_id, response, request=None):
        response.headers["Cache-Control"] = "no-store"
        try:
            return _call(room_id, request)
        except RecordNotesError as exc:
            raise HTTPException(exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
        except editor.WorldSettingsConflictError as exc:
            raise HTTPException(409, detail={
                "code": "world_settings_conflict", "message": "別の画面で世界設定が更新されました。入力を保持したまま最新の内容を確認してください。",
            }) from exc
        except editor.WorldSettingsValidationError as exc:
            raise HTTPException(422, detail={"code": "invalid_world_settings", "message": str(exc)}) from exc
        except (OSError, UnicodeError, ValueError, RuntimeError, Timeout) as exc:
            raise HTTPException(503, detail={
                "code": "world_settings_unconfirmed", "message": "世界設定の読み書きを確認できませんでした。編集中の内容を保持してください。",
            }) from exc

    @router.get("/api/v1/rooms/{room_id}/world-settings")
    def get_world_settings(room_id: str, response: Response):
        return execute(room_id, response)

    @router.put("/api/v1/rooms/{room_id}/world-settings")
    def save_world_settings(room_id: str, request: WorldSettingsUpdate, response: Response):
        return execute(room_id, response, request)

    return router
