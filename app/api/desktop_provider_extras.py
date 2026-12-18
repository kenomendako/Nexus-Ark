"""独自UI向けの Vertex AI接続・追加サービスキー・API使用量集計サービス。"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

import config_manager
import constants
import gemini_connection
import usage_ledger
from api.record_notes import RecordNotesError
from settings_snapshot import read_settings_json


SERVICE_KEY_DEFS = (
    {"id": "zhipu_api_key", "group": "ai", "label": "Zhipu AI (GLM)", "placeholder": "APIキーを入力"},
    {"id": "groq_api_key", "group": "ai", "label": "Groq", "placeholder": "gsk_..."},
    {"id": "moonshot_api_key", "group": "ai", "label": "Moonshot AI (Kimi)", "placeholder": "sk-..."},
    {"id": "nim_api_key", "group": "ai", "label": "Nvidia NIM", "placeholder": "nvapi-..."},
    {"id": "xai_api_key", "group": "ai", "label": "X.ai (Grok)", "placeholder": "xai-..."},
    {"id": "elevenlabs_api_key", "group": "media", "label": "ElevenLabs (TTS)", "placeholder": "APIキーを入力"},
    {"id": "huggingface_api_token", "group": "media", "label": "Hugging Face (画像生成/TTS)", "placeholder": "hf_..."},
    {"id": "pollinations_api_key", "group": "media", "label": "Pollinations.ai (画像生成)", "placeholder": "APIキーを入力"},
    {"id": "tavily_api_key", "group": "media", "label": "Tavily (Web検索)", "placeholder": "tvly-..."},
    {"id": "pushover_user_key", "group": "notify", "label": "Pushover User Key", "placeholder": "User Keyを入力"},
    {"id": "pushover_app_token", "group": "notify", "label": "Pushover App Token", "placeholder": "App Tokenを入力"},
    {"id": "notification_webhook_url", "group": "notify", "label": "Discord Webhook URL", "placeholder": "https://discord.com/api/webhooks/..."},
)
_SERVICE_KEY_MAP = {row["id"]: row for row in SERVICE_KEY_DEFS}

_PROFILE_PRESETS = {
    "nim_api_key": {"name": "Nvidia NIM", "base_url": "https://integrate.api.nvidia.com/v1"},
    "xai_api_key": {"name": "X.ai", "base_url": "https://api.x.ai/v1"},
}


class VertexConnectionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    auth_mode: Literal["adc", "api_key"]
    project: str = Field(default="", max_length=200)
    location: str = Field(default="global", max_length=120)
    api_key: Optional[str] = Field(default=None, max_length=4096)
    clear_api_key: bool = False
    activate_vertex: bool = False


class ServiceKeyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key_id: str = Field(min_length=1, max_length=80)
    value: Optional[str] = Field(default=None, max_length=4096)
    clear: bool = False


def _is_registered(value: Any) -> bool:
    return bool(isinstance(value, str) and value.strip() and not value.strip().startswith("YOUR_API_KEY"))


def get_vertex_connection() -> dict[str, Any]:
    cfg = read_settings_json(constants.CONFIG_FILE)
    raw = cfg.get(gemini_connection.CONNECTION_KEY)
    if not isinstance(raw, dict):
        raw = {}
    creds = raw.get("vertex_credentials")
    if not isinstance(creds, dict):
        creds = {}

    if raw.get("backend") == "vertex":
        auth_mode = str(raw.get("auth_mode") or creds.get("auth_mode") or "adc").strip().lower()
    else:
        auth_mode = str(creds.get("auth_mode") or raw.get("auth_mode") or "adc").strip().lower()
    if auth_mode not in {"adc", "api_key"}:
        auth_mode = "adc"

    if auth_mode == "api_key":
        project = str(creds.get("api_key_project") or raw.get("project") or "")
        location = str(creds.get("api_key_location") or raw.get("location") or "global")
    else:
        project = str(creds.get("project") or raw.get("project") or "")
        location = str(creds.get("location") or raw.get("location") or "global")

    saved_raw = creds.get("saved_api_keys")
    saved_keys = []
    if isinstance(saved_raw, dict):
        for ref, entry in saved_raw.items():
            if isinstance(entry, dict):
                saved_keys.append({
                    "ref": str(ref),
                    "label": str(entry.get("label") or ref),
                    "registered": _is_registered(entry.get("api_key")),
                })

    shared_registered = _is_registered(creds.get("api_key")) or _is_registered(raw.get("api_key"))
    any_registered = shared_registered or any(item["registered"] for item in saved_keys)
    return {
        "backend": str(raw.get("backend") or "developer"),
        "auth_mode": auth_mode,
        "project": project,
        "location": location or "global",
        "key_ref": str(raw.get("key_ref") or creds.get("key_ref") or "shared"),
        "api_key_registered": any_registered,
        "saved_keys": saved_keys,
    }


def save_vertex_connection(payload: VertexConnectionUpdate) -> dict[str, Any]:
    cfg = read_settings_json(constants.CONFIG_FILE)
    raw = deepcopy(cfg.get(gemini_connection.CONNECTION_KEY))
    if not isinstance(raw, dict):
        raw = {}
    creds = deepcopy(raw.get("vertex_credentials"))
    if not isinstance(creds, dict):
        creds = {}

    api_key_input = (payload.api_key or "").strip()
    if payload.clear_api_key:
        raw["api_key"] = ""
        creds["api_key"] = ""
        if isinstance(creds.get("saved_api_keys"), dict):
            creds["saved_api_keys"] = {}
        raw["vertex_credentials"] = creds
        config_manager.update_config_keys({gemini_connection.CONNECTION_KEY: raw})
    elif api_key_input:
        state = gemini_connection.read_state()
        gemini_connection.save_vertex_api_key(api_key_input, state=state)
        cfg = read_settings_json(constants.CONFIG_FILE)
        raw = deepcopy(cfg.get(gemini_connection.CONNECTION_KEY))
        if not isinstance(raw, dict):
            raw = {}
        creds = deepcopy(raw.get("vertex_credentials"))
        if not isinstance(creds, dict):
            creds = {}

    project = payload.project.strip()
    location = payload.location.strip() or "global"
    if payload.auth_mode == "adc" and not project:
        raise RecordNotesError("invalid_vertex_connection", "ADC認証を使う場合は Project ID を入力してください。", 422)

    creds["auth_mode"] = payload.auth_mode
    if payload.auth_mode == "api_key":
        creds["api_key_project"] = project
        creds["api_key_location"] = location
    else:
        creds["project"] = project
        creds["location"] = location

    next_raw = dict(raw)
    next_raw["vertex_credentials"] = creds
    use_vertex = payload.activate_vertex or raw.get("backend") == "vertex"
    if use_vertex:
        next_raw["backend"] = "vertex"
        next_raw["auth_mode"] = payload.auth_mode
        next_raw["project"] = project
        next_raw["location"] = location
        try:
            state = gemini_connection.read_state()
            gemini_connection.save_connection(next_raw, state=state)
        except gemini_connection.GeminiConnectionError as exc:
            raise RecordNotesError("vertex_connection_error", str(exc), 422) from exc
    else:
        config_manager.update_config_keys({gemini_connection.CONNECTION_KEY: next_raw})

    return get_vertex_connection()


def get_service_keys() -> dict[str, Any]:
    cfg = read_settings_json(constants.CONFIG_FILE)
    items = [
        {
            "id": item["id"],
            "group": item["group"],
            "label": item["label"],
            "placeholder": item["placeholder"],
            "registered": _is_registered(cfg.get(item["id"])),
        }
        for item in SERVICE_KEY_DEFS
    ]
    return {"keys": items}


def save_service_key(payload: ServiceKeyUpdate) -> dict[str, Any]:
    key_id = payload.key_id.strip()
    if key_id not in _SERVICE_KEY_MAP:
        raise RecordNotesError("invalid_service_key", "指定されたキー項目は変更できません。", 422)

    if payload.clear:
        new_value = ""
    else:
        new_value = (payload.value or "").strip()
        if not new_value or new_value.startswith("YOUR_API_KEY"):
            raise RecordNotesError("invalid_service_key", "有効な値を入力してください。", 422)
        if key_id == "notification_webhook_url" and not new_value.startswith(("https://", "http://")):
            raise RecordNotesError("invalid_service_key", "Webhook URL は http:// または https:// で指定してください。", 422)

    res = config_manager.update_config_keys({key_id: new_value})
    if res is False:
        raise OSError("サービスキーを保存できませんでした。")

    if not payload.clear and key_id in _PROFILE_PRESETS:
        cfg = read_settings_json(constants.CONFIG_FILE)
        profiles = cfg.get("openai_provider_settings", [])
        preset = _PROFILE_PRESETS[key_id]
        exists = isinstance(profiles, list) and any(
            isinstance(row, dict) and row.get("name") == preset["name"] for row in profiles
        )
        if not exists:
            config_manager.add_or_update_openai_profile({
                "name": preset["name"],
                "base_url": preset["base_url"],
                "api_key": new_value,
            })

    return get_service_keys()


def get_api_usage() -> dict[str, Any]:
    return {
        "today": usage_ledger.aggregate("today"),
        "week": usage_ledger.aggregate("week"),
        "month": usage_ledger.aggregate("month"),
    }
