"""独自UIの持続感情設定と応答ごとの感情履歴。"""
from datetime import datetime
import math
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Response
from filelock import Timeout
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt

from api.avatar_touch_feedback import reason as feedback_reason
from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root, within
from api.service import _daily_arousal, _persistent_emotion_status_from_catalog, _read_motivation_status_snapshot
from emotion_body_response import calculate_body_response
from emotion_definition_manager import EmotionDefinitionManager
from motivation_manager import MotivationManager

router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-record-emotions")
LEGACY_TIMEZONE = ZoneInfo("Asia/Tokyo")


class DecayPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    half_life_hours: StrictFloat = Field(ge=0.25, le=168)
    max_age_hours: StrictFloat = Field(ge=0.25, le=168)


class BodyWeights(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: StrictInt = Field(ge=1, le=1)
    excitation: StrictInt = Field(ge=0, le=100)
    calming: StrictInt = Field(ge=0, le=100)


class BodySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    heartbeat_enabled: StrictBool | None = None
    context_enabled: StrictBool | None = None
    touch_enabled: StrictBool | None = None


class BodyPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str | None
    body_response: BodyWeights
    intensity: StrictFloat | None = Field(default=None, ge=0, le=1)
    enabled: StrictBool = True


class EmotionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=EmotionDefinitionManager.MAX_NAME_LENGTH)
    description: str = Field(default="", max_length=EmotionDefinitionManager.MAX_DESCRIPTION_LENGTH)
    decay_policy: DecayPolicy
    body_response: BodyWeights | None = None


class EmotionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    name: str | None = Field(default=None, min_length=1, max_length=EmotionDefinitionManager.MAX_NAME_LENGTH)
    description: str | None = Field(default=None, max_length=EmotionDefinitionManager.MAX_DESCRIPTION_LENGTH)
    enabled: StrictBool | None = None
    decay_policy: DecayPolicy | None = None
    body_response: BodyWeights | None = None


def _manager(room_id):
    try:
        root = room_root(room_id)
        config = within(root, root / "room_config.json")
    except RecordNotesError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    if not config.is_file():
        raise HTTPException(404, "既存ルームの設定を確認してください。")
    return root, EmotionDefinitionManager(room_id)


def _definitions(catalog):
    return [
        {"id": item["category"], "name": item["name"], "description": item["description"],
         "enabled": item["enabled"], "valid": item["definition_valid"], "revision": item["definition_revision"],
         "decay_policy": item["configured_decay_policy"], "status": item["status"],
         "presented": item["presented"], "intensity": item.get("intensity"),
         "current_intensity": item.get("current_intensity"), "body_response": item["body_response"],
         "body_response_default": item["body_response_default"]}
        for item in catalog if "definition_revision" in item
    ]


def _points(history):
    points = []
    for row in history:
        timestamp, emotion, intensity = (row.get(key) for key in ("timestamp", "emotion", "intensity"))
        if not isinstance(timestamp, str) or not isinstance(emotion, str):
            continue
        if (not isinstance(intensity, (int, float)) or isinstance(intensity, bool)
                or not 0 <= intensity <= 1 or not math.isfinite(intensity)):
            continue
        try:
            instant = datetime.fromisoformat(timestamp)
        except ValueError:
            continue
        if instant.tzinfo is None:
            instant = instant.replace(tzinfo=LEGACY_TIMEZONE)
        points.append({"timestamp": instant.isoformat(), "emotion": emotion, "intensity": intensity})
    return points


@router.get("")
def read_emotions(room_id: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    root, manager = _manager(room_id)
    reader = MotivationManager(room_id, initialize=False)
    try:
        within(root, reader.state_file)
        within(root, reader.emotion_log_file)
        within(root, reader.persistent_emotion_log_file)
        catalog, persistent_history = reader.get_emotion_catalog_with_history()
        definitions = _definitions(catalog)
        settings = manager.get_body_settings()
        current = [_persistent_emotion_status_from_catalog(item) for item in catalog]
        points = _points(reader.get_persona_emotion_history(limit=50))
    except RecordNotesError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    except (OSError, ValueError, Timeout, AttributeError):
        raise HTTPException(503, "持続感情または感情履歴を読み込めませんでした。") from None
    return {
        "room_id": room_id, "body_response": settings, "touch_notice": feedback_reason(settings, catalog), "definitions": definitions, "points": points,
        "persistent_history": persistent_history,
        "persistent_emotions_available": True, "persistent_emotions": current,
    }


def _mutating_manager(room_id):
    _, manager = _manager(room_id)
    try:
        _ensure_main_mutation_allowed(room_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return manager


@router.post("", status_code=201)
def add_emotion(room_id: str, body: EmotionCreate):
    manager = _mutating_manager(room_id)
    try:
        definition = manager.add(**body.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except (OSError, Timeout):
        raise HTTPException(503, "感情項目を保存できませんでした。") from None
    return {"room_id": room_id, "definition": definition}


@router.put("/{category}")
def update_emotion(room_id: str, category: str, body: EmotionUpdate):
    manager = _mutating_manager(room_id)
    changes = body.model_dump(exclude_none=True, exclude={"revision"})
    try:
        definition = manager.update(category, expected_revision=body.revision, **changes)
    except ValueError as exc:
        status = 409 if "最新revision" in str(exc) else 422
        raise HTTPException(status, str(exc)) from None
    except (OSError, Timeout):
        raise HTTPException(503, "感情項目を保存できませんでした。") from None
    return {"room_id": room_id, "definition": definition}


@router.patch("")
def save_body_settings(room_id: str, body: BodySettings):
    manager = _mutating_manager(room_id)
    try:
        settings = manager.update_body_settings(**body.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(409 if "最新revision" in str(exc) else 422, str(exc)) from None
    except (OSError, Timeout):
        raise HTTPException(503, "身体反応の設定を保存できませんでした。") from None

    notice = ""
    if settings["touch_enabled"]:
        try:
            reader = MotivationManager(room_id, initialize=False)
            within(room_root(room_id), reader.state_file)
            notice = feedback_reason(settings, reader.get_emotion_catalog())
        except Exception:
            notice = "保存しましたが、一時的な変化の利用条件を確認できませんでした。"
    return {"body_response": settings, "touch_notice": notice}


@router.post("/preview")
def preview_body_response(room_id: str, body: BodyPreview, response: Response):
    response.headers["Cache-Control"] = "no-store"
    root, _ = _manager(room_id)
    reader = MotivationManager(room_id, initialize=False)
    try:
        within(root, reader.state_file)
        rows = reader.get_emotion_catalog()
        snapshot, _ = _read_motivation_status_snapshot(room_id)
        arousal, _, _ = _daily_arousal(room_id)
    except RecordNotesError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    except (OSError, ValueError, Timeout, AttributeError):
        raise HTTPException(503, "身体反応の試算に必要な状態を取得できませんでした。") from None

    if body.category is None:
        target = {"category": "preview", "status": "unreported"}
        rows.append(target)
    else:
        target = next((row for row in rows if row["category"] == body.category and "definition_revision" in row), None)
        if target is None:
            raise HTTPException(404, "感情項目を確認してください。")
    target.update(body_response=body.body_response.model_dump(), enabled=body.enabled)
    for row in rows:
        row["presentation_status"] = _persistent_emotion_status_from_catalog(row).presentation_status
    # 仮の強度は申告や経過時間を変更せず、選択項目だけを一時的に置き換える。
    if body.intensity is not None and body.enabled and target.get("definition_valid", True):
        target.update(current_intensity=body.intensity, status="active", presentation_status="active")
    result = calculate_body_response(rows, arousal=arousal, expression=str(snapshot.get("persona_emotion")))
    result["contribution"] = result.pop("contributions").get(target["category"], {"excitation": 0, "calming": 0})
    result["presentation_status"] = target["presentation_status"]
    return result
