"""独自UI向けの推論設定・生成パラメータ・キャッシュ・画像/検索設定サービス。"""
from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator

import config_manager
import constants
import gemini_explicit_cache_manager
import response_reasoning_settings
import room_manager
from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root
from settings_snapshot import read_settings_json


SAFETY_VALUES = (
    "BLOCK_NONE",
    "BLOCK_LOW_AND_ABOVE",
    "BLOCK_MEDIUM_AND_ABOVE",
    "BLOCK_ONLY_HIGH",
)
SAFETY_KEYS = (
    "safety_block_threshold_harassment",
    "safety_block_threshold_hate_speech",
    "safety_block_threshold_sexually_explicit",
    "safety_block_threshold_dangerous_content",
)
IMAGE_PROVIDERS = ("gemini", "openai", "pollinations", "huggingface", "disabled")
SEARCH_PROVIDERS = ("google", "tavily", "ddg", "disabled")


class ReasoningSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Literal["common", "room"]
    effort: Optional[str] = Field(default=None, max_length=40)
    budget_tokens: Optional[int] = Field(default=None, ge=1, le=1000000)
    inherit: bool = False


class GenerationSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    temperature: float = Field(ge=0.0, le=2.0)
    top_p: float = Field(ge=0.0, le=1.0)
    max_output_tokens: Optional[int] = Field(default=None, ge=1, le=65536)
    safety_block_threshold_harassment: str
    safety_block_threshold_hate_speech: str
    safety_block_threshold_sexually_explicit: str
    safety_block_threshold_dangerous_content: str
    local_model_path: Optional[str] = Field(default=None, max_length=1024)
    local_n_ctx: Optional[int] = Field(default=None, ge=512, le=131072)

    @model_validator(mode="after")
    def _validate_safety(self) -> "GenerationSettingsUpdate":
        for key in SAFETY_KEYS:
            if getattr(self, key) not in SAFETY_VALUES:
                raise ValueError(f"Invalid safety threshold for {key}")
        return self


class ExplicitCacheUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["save", "pause", "delete"] = "save"
    enabled: bool = False
    ttl_minutes: int = Field(default=30, ge=5, le=60)
    tool_limit: int = Field(default=12, ge=3, le=20)


class MediaSearchSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    image_generation_provider: Literal["gemini", "openai", "pollinations", "huggingface", "disabled"]
    image_generation_api_key_name: str = Field(default="", max_length=120)
    image_generation_model: str = Field(default="gemini-2.5-flash-image", max_length=240)
    image_generation_openai_profile: str = Field(default="", max_length=240)
    image_generation_openai_model: str = Field(default="gpt-image-1", max_length=240)
    image_generation_pollinations_model: str = Field(default="flux", max_length=240)
    image_generation_huggingface_model: str = Field(default="black-forest-labs/FLUX.1-schnell", max_length=240)
    search_provider: Literal["google", "tavily", "ddg", "disabled"]
    search_model: str = Field(default="gemini-2.5-flash", max_length=240)


class FetchImageModelsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["gemini", "openai", "pollinations", "huggingface"]
    api_key_name: str = Field(default="", max_length=120)
    openai_profile_name: str = Field(default="", max_length=240)


def _require_room(room_id: str) -> dict[str, Any]:
    room_root(room_id)
    room_cfg = room_manager.get_room_config(room_id)
    if not isinstance(room_cfg, dict):
        raise RecordNotesError("room_not_found", "指定されたルームが見つかりません。", 404)
    return room_cfg


def _key_registered(value: Any) -> bool:
    return bool(isinstance(value, str) and value.strip() and not value.startswith("YOUR_API_KEY"))


def _openai_profile_map(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = cfg.get("openai_provider_settings", [])
    if not isinstance(rows, list):
        return {}
    return {
        str(row.get("name")).strip(): row
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("name"), str) and row.get("name").strip()
    }


def _reasoning_target_for_scope(
    cfg: dict[str, Any],
    room_cfg: dict[str, Any],
    room_id: str,
    scope: Literal["common", "room"],
) -> dict[str, Any]:
    profiles = _openai_profile_map(cfg)
    overrides = room_cfg.get("override_settings", {})
    if not isinstance(overrides, dict):
        overrides = {}

    if scope == "common":
        provider = str(cfg.get("active_provider") or "google").strip().lower()
        if provider == "google":
            model = str(cfg.get("last_model") or cfg.get("default_model") or config_manager.DEFAULT_MODEL_GLOBAL)
            return response_reasoning_settings.make_gemini_target(model, room_name=None)
        if provider == "anthropic":
            model = str(cfg.get("anthropic_default_model") or "claude-3-7-sonnet-20250219")
            return response_reasoning_settings.make_target("anthropic", model)
        if provider in {"openai", "openai_official"}:
            profile_name = str(cfg.get("active_openai_profile") or "OpenRouter").strip()
            profile = profiles.get(profile_name, {})
            model = str(profile.get("default_model") or "gpt-3.5-turbo")
            base_url = str(profile.get("base_url") or "")
            return response_reasoning_settings.make_target(provider, model, base_url, profile_name)
        return response_reasoning_settings.make_target(provider, "")

    raw_provider = overrides.get("provider")
    room_provider = config_manager.normalize_room_provider_override(raw_provider) if isinstance(raw_provider, str) else None
    provider = room_provider or str(cfg.get("active_provider") or "google").strip().lower()
    if provider == "google":
        model = str(overrides.get("model_name") or cfg.get("last_model") or cfg.get("default_model") or config_manager.DEFAULT_MODEL_GLOBAL)
        return response_reasoning_settings.make_gemini_target(model, room_name=room_id)
    if provider == "anthropic":
        anth = overrides.get("anthropic_settings", {})
        anth = anth if isinstance(anth, dict) else {}
        model = str(anth.get("model") or cfg.get("anthropic_default_model") or "claude-3-7-sonnet-20250219")
        return response_reasoning_settings.make_target("anthropic", model)
    if provider in {"openai", "openai_official"}:
        saved = overrides.get("openai_settings", {})
        saved = saved if isinstance(saved, dict) else {}
        profile_name = str(config_manager.room_openai_profile_name(saved) or cfg.get("active_openai_profile") or "OpenRouter").strip()
        profile = profiles.get(profile_name, {})
        model = str(saved.get("model") or profile.get("default_model") or "gpt-3.5-turbo")
        base_url = str(saved.get("base_url") or profile.get("base_url") or "")
        return response_reasoning_settings.make_target(provider, model, base_url, profile_name)
    if provider == "zhipu":
        model = str(overrides.get("zhipu_model") or "glm-4.7-flash")
        return response_reasoning_settings.make_target("openai", model, "https://open.bigmodel.cn/api/paas/v4", "Zhipu AI")
    return response_reasoning_settings.make_target(provider, "")


def _reasoning_snapshot(
    cfg: dict[str, Any],
    room_cfg: dict[str, Any],
    room_id: str,
    scope: Literal["common", "room"],
) -> dict[str, Any]:
    target = _reasoning_target_for_scope(cfg, room_cfg, room_id, scope)
    caps = response_reasoning_settings.get_capabilities(target)
    state = response_reasoning_settings.read_state(target, room_name=room_id if scope == "room" else None)
    baseline = state.get("baseline") or {}
    return {
        "scope": scope,
        "target": target,
        "target_key": state.get("target_key"),
        "capabilities": caps,
        "effective": state.get("effective"),
        "source": state.get("source"),
        "inherit": state.get("source") != "room" if scope == "room" else False,
        "legacy_thinking_level": state.get("legacy_thinking_level"),
    }


def _safe_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_int(value: Any, default: Optional[int]) -> Optional[int]:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def get_model_extras(room_id: str) -> dict[str, Any]:
    room_cfg = _require_room(room_id)
    cfg = read_settings_json(constants.CONFIG_FILE)
    overrides = room_cfg.get("override_settings", {})
    if not isinstance(overrides, dict):
        overrides = {}

    safety = {
        key: (overrides.get(key) if overrides.get(key) in SAFETY_VALUES else "BLOCK_ONLY_HIGH")
        for key in SAFETY_KEYS
    }
    cache_settings = gemini_explicit_cache_manager.get_room_settings(room_id)
    cache_state = gemini_explicit_cache_manager.load_state(room_id)
    active_cache = None
    if isinstance(cache_state, dict) and cache_state.get("cache_name"):
        active_cache = {
            "cache_name": str(cache_state.get("cache_name")),
            "expires_at": cache_state.get("expires_at"),
            "model_name": cache_state.get("model_name"),
            "tool_count": len(cache_state.get("tool_names", []) or []),
        }

    return {
        "room_id": room_id,
        "reasoning": {
            "common": _reasoning_snapshot(cfg, room_cfg, room_id, "common"),
            "room": _reasoning_snapshot(cfg, room_cfg, room_id, "room"),
        },
        "generation": {
            "temperature": _safe_float(overrides.get("temperature"), 1.0),
            "top_p": _safe_float(overrides.get("top_p"), 0.95),
            "max_output_tokens": _safe_int(overrides.get("max_output_tokens"), None),
            **safety,
        },
        "local_gguf": {
            "local_model_path": str(cfg.get("local_model_path") or ""),
            "local_n_ctx": _safe_int(cfg.get("local_n_ctx"), 4096) or 4096,
        },
        "explicit_cache": {
            "enabled": bool(cache_settings.get("enabled", False)),
            "ttl_minutes": int(cache_settings.get("ttl_minutes", 30)),
            "tool_limit": int(cache_settings.get("tool_limit", 12)),
            "disabled_reason": gemini_explicit_cache_manager.get_disabled_reason(room_id),
            "active_cache": active_cache,
        },
    }


def save_reasoning_settings(room_id: str, payload: ReasoningSettingsUpdate) -> dict[str, Any]:
    room_cfg = _require_room(room_id)
    if payload.scope == "room":
        _ensure_main_mutation_allowed(room_id)
    cfg = read_settings_json(constants.CONFIG_FILE)
    target = _reasoning_target_for_scope(cfg, room_cfg, room_id, payload.scope)
    room_arg = room_id if payload.scope == "room" else None
    state = response_reasoning_settings.read_state(target, room_name=room_arg)
    if payload.inherit:
        pref = None
    else:
        effort = (payload.effort or "default").strip().lower()
        pref: dict[str, Any] = {"effort": effort}
        if effort == "budget" and payload.budget_tokens is not None:
            pref["budget_tokens"] = payload.budget_tokens
    try:
        response_reasoning_settings.save_preference(target, pref, room_name=room_arg, state=state)
    except response_reasoning_settings.ResponseReasoningConflictError as exc:
        raise RecordNotesError("reasoning_conflict", str(exc), 409) from exc
    except ValueError as exc:
        raise RecordNotesError("invalid_reasoning_settings", str(exc), 422) from exc
    return get_model_extras(room_id)


def save_generation_settings(room_id: str, payload: GenerationSettingsUpdate) -> dict[str, Any]:
    _require_room(room_id)
    _ensure_main_mutation_allowed(room_id)

    override_patch: dict[str, Any] = {
        "temperature": round(float(payload.temperature), 4),
        "top_p": round(float(payload.top_p), 4),
        "max_output_tokens": payload.max_output_tokens,
    }
    for key in SAFETY_KEYS:
        override_patch[key] = getattr(payload, key)

    saved = room_manager.update_room_config(room_id, {"override_settings": override_patch})
    if saved is False:
        raise OSError("ルームの生成パラメータを保存できませんでした。")

    global_patch: dict[str, Any] = {}
    if payload.local_model_path is not None:
        global_patch["local_model_path"] = payload.local_model_path.strip()
    if payload.local_n_ctx is not None:
        global_patch["local_n_ctx"] = int(payload.local_n_ctx)
    if global_patch:
        res = config_manager.update_config_keys(global_patch)
        if res is False:
            raise OSError("ローカルLLM設定を保存できませんでした。")
    return get_model_extras(room_id)


def save_explicit_cache_settings(room_id: str, payload: ExplicitCacheUpdate) -> dict[str, Any]:
    _require_room(room_id)
    _ensure_main_mutation_allowed(room_id)
    current = gemini_explicit_cache_manager.get_room_settings(room_id)

    if payload.action == "delete":
        gemini_explicit_cache_manager.delete_cache(room_id)
        new_settings = {
            "enabled": False,
            "ttl_minutes": payload.ttl_minutes,
            "tool_limit": payload.tool_limit,
        }
    elif payload.action == "pause":
        new_settings = {
            "enabled": False,
            "ttl_minutes": current.get("ttl_minutes", payload.ttl_minutes),
            "tool_limit": current.get("tool_limit", payload.tool_limit),
        }
    else:
        changed_shape = (
            payload.ttl_minutes != current.get("ttl_minutes")
            or payload.tool_limit != current.get("tool_limit")
        )
        if not payload.enabled or changed_shape:
            gemini_explicit_cache_manager.delete_cache(room_id)
        new_settings = {
            "enabled": bool(payload.enabled),
            "ttl_minutes": payload.ttl_minutes,
            "tool_limit": payload.tool_limit,
        }

    saved = room_manager.update_room_config(
        room_id,
        {"override_settings": {gemini_explicit_cache_manager.SETTINGS_KEY: new_settings}},
    )
    if saved is False:
        raise OSError("Explicitキャッシュ設定を保存できませんでした。")
    return get_model_extras(room_id)


def get_media_search_settings() -> dict[str, Any]:
    cfg = read_settings_json(constants.CONFIG_FILE)
    gemini_keys = [
        name for name, val in (cfg.get("gemini_api_keys") or {}).items()
        if isinstance(name, str) and name.strip() and _key_registered(val)
    ]
    openai_profiles = sorted(_openai_profile_map(cfg).keys())
    openai_img = cfg.get("image_generation_openai_settings")
    if not isinstance(openai_img, dict):
        openai_img = {}
    avail_img = cfg.get("available_image_models")
    if not isinstance(avail_img, dict):
        avail_img = {}

    provider = str(cfg.get("image_generation_provider") or "gemini")
    if provider not in IMAGE_PROVIDERS:
        provider = "gemini"
    search_provider = str(cfg.get("search_provider") or constants.DEFAULT_SEARCH_PROVIDER)
    if search_provider not in SEARCH_PROVIDERS:
        search_provider = constants.DEFAULT_SEARCH_PROVIDER

    return {
        "image_generation_provider": provider,
        "image_generation_api_key_name": str(cfg.get("image_generation_api_key_name") or ""),
        "image_generation_model": str(cfg.get("image_generation_model") or "gemini-2.5-flash-image"),
        "image_generation_openai_profile": str(openai_img.get("profile_name") or ""),
        "image_generation_openai_model": str(openai_img.get("model") or "gpt-image-1"),
        "image_generation_pollinations_model": str(cfg.get("image_generation_pollinations_model") or "flux"),
        "image_generation_huggingface_model": str(cfg.get("image_generation_huggingface_model") or "black-forest-labs/FLUX.1-schnell"),
        "available_image_models": avail_img,
        "gemini_key_names": sorted(gemini_keys),
        "openai_profile_names": openai_profiles,
        "pollinations_registered": _key_registered(cfg.get("pollinations_api_key")),
        "huggingface_registered": _key_registered(cfg.get("huggingface_api_token")),
        "search_provider": search_provider,
        "search_model": str(cfg.get("search_model") or constants.SEARCH_MODEL),
        "search_model_options": list(getattr(constants, "SEARCH_MODEL_OPTIONS", ["gemini-2.5-flash", "gemini-2.5-pro"])),
        "tavily_registered": _key_registered(cfg.get("tavily_api_key")),
    }


def save_media_search_settings(payload: MediaSearchSettingsUpdate) -> dict[str, Any]:
    updates = {
        "image_generation_provider": payload.image_generation_provider,
        "image_generation_api_key_name": payload.image_generation_api_key_name.strip(),
        "image_generation_model": payload.image_generation_model.strip() or "gemini-2.5-flash-image",
        "image_generation_openai_settings": {
            "profile_name": payload.image_generation_openai_profile.strip(),
            "model": payload.image_generation_openai_model.strip() or "gpt-image-1",
        },
        "image_generation_pollinations_model": payload.image_generation_pollinations_model.strip() or "flux",
        "image_generation_huggingface_model": payload.image_generation_huggingface_model.strip() or "black-forest-labs/FLUX.1-schnell",
        "search_provider": payload.search_provider,
        "search_model": payload.search_model.strip() or constants.SEARCH_MODEL,
    }
    res = config_manager.update_config_keys(updates)
    if res is False:
        raise OSError("画像生成・検索設定を保存できませんでした。")
    return get_media_search_settings()


def fetch_image_models_action(payload: FetchImageModelsRequest) -> dict[str, Any]:
    cfg = read_settings_json(constants.CONFIG_FILE)
    provider = payload.provider
    base_url = ""
    api_key = ""
    if provider == "gemini":
        keys = cfg.get("gemini_api_keys") or {}
        key_name = payload.api_key_name.strip() or str(cfg.get("image_generation_api_key_name") or cfg.get("last_api_key_name") or "")
        api_key = str(keys.get(key_name) or "")
    elif provider == "openai":
        profiles = _openai_profile_map(cfg)
        profile = profiles.get(payload.openai_profile_name.strip() or str(cfg.get("active_openai_profile") or ""), {})
        base_url = str(profile.get("base_url") or "")
        api_key = str(profile.get("api_key") or "")
    elif provider == "pollinations":
        api_key = str(cfg.get("pollinations_api_key") or "")
    elif provider == "huggingface":
        api_key = str(cfg.get("huggingface_api_token") or "")

    models = config_manager.fetch_image_models(provider, base_url=base_url, api_key=api_key)
    avail = dict(cfg.get("available_image_models") or {})
    if provider == "openai" and payload.openai_profile_name.strip():
        openai_profiles = dict(avail.get("openai_profiles") or {})
        openai_profiles[payload.openai_profile_name.strip()] = list(models)
        avail["openai_profiles"] = openai_profiles
    else:
        avail[provider] = list(models)
    config_manager.update_config_keys({"available_image_models": avail})
    data = get_media_search_settings()
    data["fetched_models"] = list(models)
    return data
