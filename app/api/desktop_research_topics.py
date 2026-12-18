"""所有者向けリサーチ・テーマ管理。実行は既存の委任経路を使用する。"""
import datetime as _datetime
import logging
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Path
from filelock import Timeout
from pydantic import BaseModel, Field, field_validator

import alarm_manager
import config_manager
import constants
from agent_delegation import manager as delegation
from api.lite_features import _ensure_main_mutation_allowed, _require_room
from file_lock_utils import locked_file
from research_subscription_manager import ResearchSubscriptionManager
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision

logger = logging.getLogger(__name__)
TopicID = Annotated[str, Path(pattern=r"^sub_[0-9a-f]{12}$")]


class Topic(BaseModel):
    topic: str = Field(min_length=1, max_length=160)
    focus: str = Field(default="", max_length=4000)
    frequency: str = constants.RESEARCH_SUBSCRIPTION_DEFAULT_FREQUENCY
    depth: str = constants.RESEARCH_SUBSCRIPTION_DEFAULT_DEPTH
    run_time: str = Field(default=constants.RESEARCH_SUBSCRIPTION_DEFAULT_RUN_TIME,
                          pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    seed_urls: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("topic")
    @classmethod
    def title(cls, value):
        if not value.strip():
            raise ValueError("テーマ名を入力してください。")
        return value.strip()

    @field_validator("frequency", "depth")
    @classmethod
    def options(cls, value, info):
        choices = (constants.RESEARCH_SUBSCRIPTION_FREQUENCY_OPTIONS if info.field_name == "frequency"
                   else constants.RESEARCH_SUBSCRIPTION_DEPTH_OPTIONS)
        if value not in choices:
            raise ValueError("選択肢を確認してください。")
        return value

    @field_validator("seed_urls")
    @classmethod
    def urls(cls, values):
        parsed_values = []
        for value in values:
            value = value.strip()
            parsed = urlsplit(value)
            if (len(value) > 4096 or parsed.scheme not in {"http", "https"} or not parsed.hostname
                    or parsed.username is not None or parsed.password is not None):
                raise ValueError("参照URLにはHTTPまたはHTTPSのURLを指定してください。")
            parsed_values.append(value)
        return list(dict.fromkeys(parsed_values))


class Enabled(BaseModel):
    enabled: bool


class DailyCapUpdate(BaseModel):
    daily_cap: int = Field(ge=1, le=50)
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")


def _operation(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except (OSError, ValueError, Timeout) as exc:
        logger.warning("Research topics operation failed", exc_info=True)
        raise HTTPException(503, "リサーチ・テーマの処理結果を確認できませんでした。") from exc


def _manager(room_id, *, write=False):
    try:
        room = _require_room(room_id)
    except ValueError as exc:
        raise HTTPException(404, "ルームが見つかりません。") from exc
    if write:
        try:
            _ensure_main_mutation_allowed(room)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
    return _operation(ResearchSubscriptionManager, room)


def _task_states(room):
    latest = {}
    for task in delegation._load_tasks()["tasks"].values():
        if not isinstance(task, dict) or task.get("room_name") != room or task.get("triggered_by") != "research_subscription":
            continue
        metadata = task.get("metadata")
        sub_id = metadata.get("research_subscription_id") if isinstance(metadata, dict) else None
        created = task.get("created_at") or ""
        if sub_id and (sub_id not in latest or created >= latest[sub_id][0]):
            raw = task.get("status")
            status = {"done":"completed", "partial":"partial", "failed":"failed",
                      "cancelled":"failed", "needs_clarification":"failed",
                      "pending":"running", "queued":"running", "running":"running"}.get(raw, "unknown")
            latest[sub_id] = (created, status)
    return {key: value[1] for key, value in latest.items()}


def _daily_cap_revision() -> str:
    try:
        raw = read_settings_json(constants.CONFIG_FILE)
    except (FileNotFoundError, OSError, ValueError):
        raw = {}
    return value_revision(raw, "research_subscription_daily_cap")


def _snapshot(manager):
    rows = _operation(manager.list_subscriptions)
    tasks = _task_states(manager.room_name)
    defaults = {name: field.get_default(call_default_factory=True)
                for name, field in Topic.model_fields.items() if not field.is_required()}
    today = _datetime.date.today().isoformat()
    return {
        "room_id": manager.room_name,
        "topics": [
            {**{key: row.get(key, value) for key, value in defaults.items()},
             "id": row["id"], "topic": row.get("topic", ""), "enabled": row.get("enabled", True),
             "last_run": row.get("last_run"), "run_status": tasks.get(row["id"])}
            for row in rows
        ],
        "defaults": defaults,
        "frequency": constants.RESEARCH_SUBSCRIPTION_FREQUENCY_OPTIONS,
        "depth": constants.RESEARCH_SUBSCRIPTION_DEPTH_OPTIONS,
        "daily_cap": int(alarm_manager.get_research_subscription_daily_cap()),
        "daily_cap_revision": _daily_cap_revision(),
        "today_runs": int(manager.count_runs_on(today)),
    }


def _require_topic(manager, sub_id):
    row = _operation(manager.get_subscription, sub_id)
    if not row or row["id"] != sub_id:
        raise HTTPException(404, "テーマが見つかりません。")
    return row


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-research-topics",
                       dependencies=[Depends(require_owner)])

    @router.get("")
    def index(room_id: str):
        return _snapshot(_manager(room_id))

    @router.put("/daily-cap")
    def update_daily_cap(room_id: str, request: DailyCapUpdate):
        manager = _manager(room_id, write=True)
        try:
            config_manager.update_config_keys(
                {"research_subscription_daily_cap": request.daily_cap},
                expected_value_hashes={"research_subscription_daily_cap": request.revision},
            )
        except SettingsConflictError as exc:
            raise HTTPException(409, "別の画面で上限設定が変更されました。一覧を更新してください。") from exc
        except (OSError, ValueError, Timeout) as exc:
            raise HTTPException(503, "1日の自動実行上限を保存できませんでした。") from exc
        return _snapshot(manager)

    @router.post("", status_code=201)
    def create(room_id: str, request: Topic):
        manager = _manager(room_id, write=True)
        saved = _operation(manager.add_subscription, **request.model_dump())
        if saved.get("_limit_exceeded"):
            raise HTTPException(409, f"テーマの上限は{saved['limit']}件です。")
        if saved.get("_dedup_skipped"):
            raise HTTPException(409, "同名または似たテーマが登録済みです。")
        return _snapshot(manager)

    @router.put("/{sub_id}")
    def update(room_id: str, sub_id: TopicID, request: Topic):
        manager = _manager(room_id, write=True)
        with locked_file(manager.path):
            _require_topic(manager, sub_id)
            if any(row["id"] != sub_id and row.get("topic") == request.topic
                   for row in manager.list_subscriptions()):
                raise HTTPException(409, "同じ名前のテーマが登録済みです。")
            _operation(manager.update_subscription, sub_id, **request.model_dump())
        return _snapshot(manager)

    @router.put("/{sub_id}/enabled")
    def enable(room_id: str, sub_id: TopicID, request: Enabled):
        manager = _manager(room_id, write=True)
        _require_topic(manager, sub_id)
        if _operation(manager.update_subscription, sub_id, enabled=request.enabled) is None:
            raise HTTPException(404, "テーマが見つかりません。")
        return _snapshot(manager)

    @router.delete("/{sub_id}")
    def delete(room_id: str, sub_id: TopicID):
        manager = _manager(room_id, write=True)
        _require_topic(manager, sub_id)
        if not _operation(manager.remove_subscription, sub_id):
            raise HTTPException(404, "テーマが見つかりません。")
        return _snapshot(manager)

    @router.get("/{sub_id}/preview")
    def preview(room_id: str, sub_id: TopicID):
        manager = _manager(room_id)
        _require_topic(manager, sub_id)
        return {"room_id":manager.room_name, "body":_operation(manager.preview, sub_id)}

    @router.post("/{sub_id}/run", status_code=202)
    def run(room_id: str, sub_id: TopicID):
        manager = _manager(room_id, write=True)
        _require_topic(manager, sub_id)
        result = _operation(alarm_manager.run_research_subscription_now, manager.room_name, sub_id)
        if not result.get("ok"):
            message = result.get("message", "")
            if message.startswith("委任の投入に失敗"):
                message = "委任を開始できませんでした。委任設定と稼働状況を確認してください。"
            raise HTTPException(409, message or "調査を開始できませんでした。")
        return _snapshot(manager)

    return router
