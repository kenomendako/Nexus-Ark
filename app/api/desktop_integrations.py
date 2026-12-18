"""独自UI向けの通知・Web Push・天気・Googleカレンダー連携設定サービス。"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict
from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

import config_manager
import constants
import google_auth_helper
import google_calendar_service
import room_manager
import weather_service
from api import service
from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root
from api.schemas import EventNotificationSettingsRequest
from settings_snapshot import read_settings_json


_GCAL_REDIRECT_URI = "http://localhost"


class DesktopNotificationsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alarm_notification_service: Literal["discord", "pushover"] = "discord"
    user_notification_service: Literal["discord", "pushover"] = "discord"
    room_webhook_url: Optional[str] = Field(default=None, max_length=2048)
    clear_room_webhook: bool = False
    event_notifications_enabled: bool = True
    event_notification_minimum_importance: Literal["high", "critical"] = "high"
    event_notification_default_cooldown_seconds: int = Field(default=300, ge=0, le=86400)
    response_preview_enabled: bool = True


class WeatherSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    city_name: str = Field(default="", max_length=200)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    enable_persona_context: bool = False
    enable_scenery_reflection: bool = False


class WeatherSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=200)


class GoogleCalendarSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    client_id: str = Field(default="", max_length=512)
    client_secret: Optional[str] = Field(default=None, max_length=512)
    clear_client_secret: bool = False
    selected_calendars: list[str] = Field(default_factory=list)
    sync_interval_minutes: int = Field(default=30, ge=5, le=1440)
    past_days: int = Field(default=1, ge=0, le=90)
    future_days: int = Field(default=14, ge=1, le=365)
    exclude_keywords: list[str] = Field(default_factory=list)
    mask_private_events: bool = True
    reminder_sync_enabled: bool = True
    return_prediction_enabled: bool = True
    room_inject_context: bool = False
    room_reminder_enabled: bool = False
    room_persona_write_calendar_id: str = Field(default="", max_length=256)
    room_persona_write_requires_approval: bool = True


class GoogleCalendarAuthUrlRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: Optional[str] = Field(default=None, max_length=512)
    client_secret: Optional[str] = Field(default=None, max_length=512)


class GoogleCalendarExchangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=2048)
    client_id: Optional[str] = Field(default=None, max_length=512)
    client_secret: Optional[str] = Field(default=None, max_length=512)


def _require_room(room_id: str) -> dict[str, Any]:
    room_root(room_id)
    room_cfg = room_manager.get_room_config(room_id)
    if not isinstance(room_cfg, dict):
        raise RecordNotesError("room_not_found", "指定されたルームが見つかりません。", 404)
    return room_cfg


def _is_registered(value: Any) -> bool:
    return bool(isinstance(value, str) and value.strip() and not value.strip().startswith("YOUR_API_KEY"))


def _service_choice(value: Any, fallback: Any) -> str:
    raw = str(value or fallback or "discord").strip().lower()
    return raw if raw in {"discord", "pushover"} else "discord"


def get_desktop_notifications(room_id: str) -> dict[str, Any]:
    room_cfg = _require_room(room_id)
    cfg = read_settings_json(constants.CONFIG_FILE)
    overrides = room_cfg.get("override_settings", {})
    if not isinstance(overrides, dict):
        overrides = {}
    discord_bot = overrides.get("discord_bot_settings", {})
    if not isinstance(discord_bot, dict):
        discord_bot = {}

    ev = service.get_event_notification_settings()
    try:
        push_status = service.get_push_status(room_id).model_dump()
    except Exception:
        push_status = {"subscription_count": 0, "last_sent_at": None, "failure_count": 0}

    fallback = cfg.get("notification_service", "discord")
    return {
        "room_id": room_id,
        "alarm_notification_service": _service_choice(cfg.get("alarm_notification_service"), fallback),
        "user_notification_service": _service_choice(cfg.get("user_notification_service"), fallback),
        "room_webhook_registered": _is_registered(discord_bot.get("persona_webhook_url")),
        "global_webhook_registered": _is_registered(cfg.get("notification_webhook_url")),
        "pushover_registered": _is_registered(cfg.get("pushover_user_key")) and _is_registered(cfg.get("pushover_app_token")),
        "event_notifications": {
            "enabled": bool(ev.enabled),
            "minimum_importance": ev.minimum_importance,
            "default_cooldown_seconds": int(ev.default_cooldown_seconds),
            "response_preview_enabled": bool(ev.response_preview_enabled),
        },
        "web_push": push_status,
    }


def save_desktop_notifications(room_id: str, payload: DesktopNotificationsUpdate) -> dict[str, Any]:
    room_cfg = _require_room(room_id)
    _ensure_main_mutation_allowed(room_id)

    res = config_manager.update_config_keys({
        "alarm_notification_service": payload.alarm_notification_service,
        "user_notification_service": payload.user_notification_service,
    })
    if res is False:
        raise OSError("通知先サービス設定を保存できませんでした。")

    if payload.clear_room_webhook or (payload.room_webhook_url is not None and payload.room_webhook_url.strip()):
        overrides = room_cfg.get("override_settings", {})
        discord_bot = dict(overrides.get("discord_bot_settings") or {}) if isinstance(overrides, dict) else {}
        if payload.clear_room_webhook:
            discord_bot["persona_webhook_url"] = ""
        else:
            url = payload.room_webhook_url.strip()
            if not url.startswith(("https://", "http://")):
                raise RecordNotesError("invalid_webhook_url", "Webhook URL は http:// または https:// で指定してください。", 422)
            discord_bot["persona_webhook_url"] = url
        saved = room_manager.update_room_config(room_id, {"override_settings": {"discord_bot_settings": discord_bot}})
        if saved is False:
            raise OSError("ルーム個別の Webhook URL を保存できませんでした。")

    existing_ev = service.get_event_notification_settings()
    service.update_event_notification_settings(
        EventNotificationSettingsRequest(
            enabled=payload.event_notifications_enabled,
            minimum_importance=payload.event_notification_minimum_importance,
            default_cooldown_seconds=payload.event_notification_default_cooldown_seconds,
            source_cooldowns=dict(existing_ev.source_cooldowns or {}),
            response_preview_enabled=payload.response_preview_enabled,
        )
    )
    return get_desktop_notifications(room_id)


def _weather_payload(cfg: dict[str, Any], cached: Optional[weather_service.WeatherData]) -> dict[str, Any]:
    raw = cfg.get("weather_settings")
    if not isinstance(raw, dict):
        raw = {}
    return {
        "city_name": str(raw.get("city_name") or ""),
        "latitude": raw.get("latitude"),
        "longitude": raw.get("longitude"),
        "enable_persona_context": bool(raw.get("enable_persona_context", False)),
        "enable_scenery_reflection": bool(raw.get("enable_scenery_reflection", False)),
        "current_weather": asdict(cached) if cached else None,
    }


def get_weather_settings() -> dict[str, Any]:
    cfg = read_settings_json(constants.CONFIG_FILE)
    cached = weather_service.WeatherService().get_cached_weather(cache_only=True)
    return _weather_payload(cfg, cached)


def save_weather_settings(payload: WeatherSettingsUpdate) -> dict[str, Any]:
    new_settings = {
        "city_name": payload.city_name.strip(),
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "enable_persona_context": bool(payload.enable_persona_context),
        "enable_scenery_reflection": bool(payload.enable_scenery_reflection),
    }
    res = config_manager.update_config_keys({"weather_settings": new_settings})
    if res is False:
        raise OSError("天気設定を保存できませんでした。")
    return get_weather_settings()


def search_weather_cities(payload: WeatherSearchRequest) -> dict[str, Any]:
    candidates = weather_service.WeatherService().search_city(payload.query.strip())
    return {"candidates": candidates}


def refresh_weather() -> dict[str, Any]:
    cfg = read_settings_json(constants.CONFIG_FILE)
    cached = weather_service.WeatherService().get_cached_weather(force_refresh=True)
    return _weather_payload(cfg, cached)


def _gcal_global(cfg: dict[str, Any]) -> dict[str, Any]:
    raw = cfg.get("google_calendar_settings")
    return deepcopy(raw) if isinstance(raw, dict) else {}


def get_google_calendar_settings(room_id: str) -> dict[str, Any]:
    room_cfg = _require_room(room_id)
    cfg = read_settings_json(constants.CONFIG_FILE)
    gcal = _gcal_global(cfg)
    retention = gcal.get("retention_window") if isinstance(gcal.get("retention_window"), dict) else {}
    privacy = gcal.get("privacy_filter_default") if isinstance(gcal.get("privacy_filter_default"), dict) else {}

    overrides = room_cfg.get("override_settings", {})
    room_cal = overrides.get("google_calendar", {}) if isinstance(overrides, dict) else {}
    if not isinstance(room_cal, dict):
        room_cal = {}

    return {
        "room_id": room_id,
        "enabled": bool(gcal.get("enabled", False)),
        "client_id": str(gcal.get("client_id") or ""),
        "client_secret_registered": _is_registered(gcal.get("client_secret")),
        "refresh_token_registered": _is_registered(gcal.get("refresh_token")),
        "selected_calendars": list(gcal.get("selected_calendars") or []),
        "sync_interval_minutes": int(gcal.get("sync_interval_minutes") or 30),
        "past_days": int(retention.get("past_days", 1)),
        "future_days": int(retention.get("future_days", 14)),
        "exclude_keywords": list(privacy.get("exclude_keywords") or ["[Private]", "[非公開]"]),
        "mask_private_events": bool(privacy.get("mask_private_events", True)),
        "reminder_sync_enabled": bool(gcal.get("reminder_sync_enabled", True)),
        "return_prediction_enabled": bool(gcal.get("return_prediction_enabled", True)),
        "room_inject_context": bool(room_cal.get("inject_context", False)),
        "room_reminder_enabled": bool(room_cal.get("reminder_enabled", False)),
        "room_persona_write_calendar_id": str(room_cal.get("persona_write_calendar_id") or ""),
        "room_persona_write_requires_approval": bool(room_cal.get("persona_write_requires_approval", True)),
    }


def save_google_calendar_settings(room_id: str, payload: GoogleCalendarSettingsUpdate) -> dict[str, Any]:
    room_cfg = _require_room(room_id)
    _ensure_main_mutation_allowed(room_id)
    cfg = read_settings_json(constants.CONFIG_FILE)
    gcal = _gcal_global(cfg)

    gcal["enabled"] = bool(payload.enabled)
    gcal["client_id"] = payload.client_id.strip()
    if payload.clear_client_secret:
        gcal["client_secret"] = ""
    elif payload.client_secret is not None and payload.client_secret.strip():
        gcal["client_secret"] = payload.client_secret.strip()
    gcal["selected_calendars"] = [str(c).strip() for c in payload.selected_calendars if str(c).strip()]
    gcal["sync_interval_minutes"] = int(payload.sync_interval_minutes)
    gcal["retention_window"] = {"past_days": int(payload.past_days), "future_days": int(payload.future_days)}
    gcal["privacy_filter_default"] = {
        "exclude_keywords": [str(k).strip() for k in payload.exclude_keywords if str(k).strip()],
        "mask_private_events": bool(payload.mask_private_events),
    }
    gcal["reminder_sync_enabled"] = bool(payload.reminder_sync_enabled)
    gcal["return_prediction_enabled"] = bool(payload.return_prediction_enabled)

    res = config_manager.update_config_keys({"google_calendar_settings": gcal})
    if res is False:
        raise OSError("Googleカレンダー共通設定を保存できませんでした。")

    overrides = room_cfg.get("override_settings", {})
    room_cal = dict(overrides.get("google_calendar") or {}) if isinstance(overrides, dict) else {}
    room_cal.update({
        "inject_context": bool(payload.room_inject_context),
        "reminder_enabled": bool(payload.room_reminder_enabled),
        "persona_write_calendar_id": payload.room_persona_write_calendar_id.strip(),
        "persona_write_requires_approval": bool(payload.room_persona_write_requires_approval),
    })
    saved = room_manager.update_room_config(room_id, {"override_settings": {"google_calendar": room_cal}})
    if saved is False:
        raise OSError("ルームのGoogleカレンダー設定を保存できませんでした。")

    return get_google_calendar_settings(room_id)


def generate_google_calendar_auth_url(payload: GoogleCalendarAuthUrlRequest) -> dict[str, Any]:
    cfg = read_settings_json(constants.CONFIG_FILE)
    gcal = _gcal_global(cfg)
    client_id = (payload.client_id or gcal.get("client_id") or "").strip()
    client_secret = (payload.client_secret or gcal.get("client_secret") or "").strip()
    if not client_id or not client_secret:
        raise RecordNotesError("missing_oauth_credentials", "Client ID と Client Secret を先に入力・保存してください。", 422)
    url = google_auth_helper.generate_auth_url(client_id, client_secret, _GCAL_REDIRECT_URI)
    return {"auth_url": url}


def exchange_google_calendar_code(payload: GoogleCalendarExchangeRequest) -> dict[str, Any]:
    cfg = read_settings_json(constants.CONFIG_FILE)
    gcal = _gcal_global(cfg)
    client_id = (payload.client_id or gcal.get("client_id") or "").strip()
    client_secret = (payload.client_secret or gcal.get("client_secret") or "").strip()
    if not client_id or not client_secret:
        raise RecordNotesError("missing_oauth_credentials", "Client ID と Client Secret が不足しています。", 422)
    tokens = google_auth_helper.exchange_code(client_id, client_secret, _GCAL_REDIRECT_URI, payload.code.strip())
    refresh_token = str((tokens or {}).get("refresh_token") or "").strip()
    if not refresh_token:
        raise RecordNotesError("oauth_exchange_failed", "Refresh Token を取得できませんでした。", 422)
    gcal["client_id"] = client_id
    gcal["client_secret"] = client_secret
    gcal["refresh_token"] = refresh_token
    config_manager.update_config_keys({"google_calendar_settings": gcal})
    return {"refresh_token_registered": True}


def refresh_google_calendar_list() -> dict[str, Any]:
    calendars = google_calendar_service.GoogleCalendarService().list_calendars()
    return {"calendars": calendars}


def revoke_google_calendar() -> dict[str, Any]:
    cfg = read_settings_json(constants.CONFIG_FILE)
    gcal = _gcal_global(cfg)
    token = str(gcal.get("refresh_token") or "").strip()
    if token:
        try:
            google_auth_helper.revoke_token(token)
        except Exception:
            pass
    gcal["refresh_token"] = ""
    config_manager.update_config_keys({"google_calendar_settings": gcal})
    return {"refresh_token_registered": False}
