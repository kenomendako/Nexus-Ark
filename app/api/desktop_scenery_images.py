"""Owner-only scenery image actions for Desktop."""
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator

from agent import scenery_manager
import config_manager
import room_manager
import scenery_images as scenery
import utils
from api import lite_features, service
from api.appearance_images import _ImageProblem
from api.record_notes import RecordNotesError
from file_lock_utils import safe_json_update
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision


class SceneryAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    location: str = Field(min_length=1, max_length=200)
    style: Literal["photo", "illustration", "anime", "watercolor"] = "photo"


class TimeControlsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    mode: Literal["realtime", "fixed"]
    fixed_season: str = Field(default="spring", max_length=40)
    fixed_time_of_day: str = Field(default="daytime", max_length=40)

    @field_validator("fixed_season")
    @classmethod
    def _valid_season(cls, value: str) -> str:
        if value not in scenery.SEASONS:
            raise ValueError("季節の指定を確認してください。")
        return value

    @field_validator("fixed_time_of_day")
    @classmethod
    def _valid_time(cls, value: str) -> str:
        if value not in scenery.TIMES:
            raise ValueError("時間帯の指定を確認してください。")
        return value


def _call(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except scenery.SceneryImageError as exc:
        raise HTTPException(exc.status, detail={"message": str(exc)}) from exc
    except RecordNotesError as exc:
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except _ImageProblem as exc:
        raise HTTPException(409, detail={"message": exc.message}) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, detail={"message": "情景画像の処理を確認できませんでした。"}) from exc


def _require_writable(room):
    try:
        lite_features._ensure_main_mutation_allowed(room)
    except ValueError as exc:
        raise scenery.SceneryImageError("独立モードを終了してから情景画像を更新してください。", 409) from exc


def _items(values):
    return [{"id": id_, "label": label} for id_, label in values.items()]


def _with_active(choices, extended, active):
    return choices | ({active: extended[active]} if active in extended else {})


def _result(room_id, scene):
    return {"room_id": room_id, "location": scene.location, "season": scene.season, "time_of_day": scene.time_of_day}


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/rooms/{room_id}/scenery/image-controls", dependencies=[Depends(require_owner)])

    @router.get("")
    def controls(room_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        scene, places = _call(scenery.current_scene, room_id)
        return {**_result(room_id, scene), "locations": list(places), "seasons": _items(_with_active(scenery.SEASONS, scenery.SPECIAL_SEASONS, scene.season)),
                "times": _items(_with_active(scenery.TIMES, scenery.SPECIAL_TIMES, scene.time_of_day)), "styles": _items({key: value[0] for key, value in scenery.STYLES.items()}),
                "generation_enabled": _call(scenery.generation_enabled)}

    @router.post("/prompt")
    def prompt(room_id: str, body: SceneryAction, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return {"room_id": room_id, "prompt": _call(scenery.prompt, room_id, body.location, body.style)}

    @router.post("/generate")
    def generate(room_id: str, body: SceneryAction, response: Response):
        response.headers["Cache-Control"] = "no-store"
        _call(_require_writable, room_id)
        scene, _ = _call(scenery.generate, room_id, body.location, body.style, cache_only=True,
                         check_write=lambda: _require_writable(room_id))
        return _result(room_id, scene)

    @router.post("/custom")
    def register(room_id: str, response: Response, location: str = Form(..., min_length=1, max_length=200),
                 season: str = Form(..., max_length=40), time_of_day: str = Form(..., max_length=40),
                 file: UploadFile = File(...)):
        response.headers["Cache-Control"] = "no-store"
        _call(_require_writable, room_id)
        content = _call(file.file.read, scenery.MAX_UPLOAD + 1)
        scene, _ = _call(scenery.register, room_id, location, season, time_of_day, content,
                         check_write=lambda: _require_writable(room_id))
        return _result(room_id, scene)

    return router


def _time_settings_snapshot(room_id: str) -> dict:
    try:
        config_path = room_manager._room_profile_path(room_id)
        raw = read_settings_json(config_path)
    except FileNotFoundError as exc:
        raise HTTPException(404, detail={"message": "ルーム設定が見つかりません。"}) from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(503, detail={"message": "時間設定を読み込めませんでした。"}) from exc
    raw_time = raw.get("time_settings")
    if not isinstance(raw_time, dict) or not raw_time:
        overrides = raw.get("override_settings") if isinstance(raw.get("override_settings"), dict) else {}
        raw_time = overrides.get("time_settings") if isinstance(overrides.get("time_settings"), dict) else {}
    mode = "fixed" if raw_time.get("mode") == "fixed" else "realtime"
    fixed_season = raw_time.get("fixed_season") if raw_time.get("fixed_season") in scenery.SEASONS else "spring"
    fixed_time = raw_time.get("fixed_time_of_day") if raw_time.get("fixed_time_of_day") in scenery.TIMES else "daytime"
    effective_season, effective_time = utils._get_current_time_context(room_id, cache_only_weather=True)
    return {
        "room_id": room_id,
        "revision": value_revision(raw, "time_settings"),
        "mode": mode,
        "fixed_season": fixed_season,
        "fixed_time_of_day": fixed_time,
        "effective_season": effective_season,
        "effective_time_of_day": effective_time,
        "seasons": _items(scenery.SEASONS),
        "times": _items(scenery.TIMES),
    }


def create_scenery_controls_router(require_owner):
    router = APIRouter(prefix="/api/v1/rooms/{room_id}/scenery", dependencies=[Depends(require_owner)])

    @router.get("/time-controls")
    def get_time_controls(room_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        service._require_room(room_id)
        return _time_settings_snapshot(room_id)

    @router.put("/time-controls")
    def update_time_controls(room_id: str, body: TimeControlsUpdate, response: Response):
        response.headers["Cache-Control"] = "no-store"
        service._require_room(room_id)
        _call(_require_writable, room_id)
        try:
            config_path = room_manager._room_profile_path(room_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, detail={"message": "ルーム設定が見つかりません。"}) from exc
        new_settings = (
            {"mode": "realtime"}
            if body.mode == "realtime"
            else {
                "mode": "fixed",
                "fixed_season": body.fixed_season,
                "fixed_time_of_day": body.fixed_time_of_day,
            }
        )

        def _apply(data: dict) -> dict:
            if not isinstance(data, dict):
                data = {}
            if value_revision(data, "time_settings") != body.base_revision:
                raise SettingsConflictError("別の画面で時間設定が変更されました。")
            data["time_settings"] = new_settings
            overrides = data.get("override_settings")
            if isinstance(overrides, dict) and "time_settings" in overrides:
                overrides.pop("time_settings", None)
            return data

        try:
            safe_json_update(str(config_path), _apply, default={})
        except SettingsConflictError as exc:
            raise HTTPException(409, detail={"code": "time_settings_conflict", "message": str(exc)}) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(503, detail={"message": "時間設定を保存できませんでした。"}) from exc
        return _time_settings_snapshot(room_id)

    @router.post("/regenerate")
    def regenerate_scenery(room_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        service._require_room(room_id)
        _call(_require_writable, room_id)
        effective = config_manager.get_effective_settings(room_id) or {}
        api_key_name = str(effective.get("api_key_name") or config_manager.get_latest_api_key_name_from_config() or "").strip()
        if not api_key_name:
            raise HTTPException(409, detail={"code": "api_key_missing", "message": "情景テキストの生成に使うGemini APIキーが設定されていません。"})
        try:
            result = scenery_manager.generate_scenery_context(room_id, api_key_name, force_regenerate=True)
        except Exception as exc:
            raise HTTPException(502, detail={"message": f"情景テキストの再生成に失敗しました: {exc}"}) from exc
        if result is None:
            raise HTTPException(502, detail={"message": "情景テキストを再生成できませんでした。"})
        return service.get_current_scenery(room_id)

    return router
