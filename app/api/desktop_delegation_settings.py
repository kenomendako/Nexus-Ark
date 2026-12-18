"""独自UIの所有者向け委任基本設定。"""
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from filelock import Timeout
from pydantic import BaseModel, Field, StringConstraints

import config_manager
import constants
import persona_contract
import room_manager
from agent_delegation import manager
from api.desktop_autonomy import _room
from api.desktop_model_settings import _conversation
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision
from ui_handlers.delegation import _delegation_model_choices

KEY = "agent_delegation_settings"
PROVIDERS = ("google", "openai", "openai_official", "anthropic", "local")
ModelText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)]


class Selection(BaseModel):
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    provider: Literal["", "google", "openai", "openai_official", "anthropic", "local"]
    connection: ModelText = ""
    model: ModelText = ""

    def patch(self, *, room=False):
        if self.provider and not self.model:
            raise HTTPException(422, "モデルを入力してください。")
        if self.provider == "openai" and self.connection and not config_manager.get_openai_setting_by_name(self.connection):
            raise HTTPException(422, "登録済みの接続先を選んでください。")
        return {
            "deleg_exec_provider_cat": self.provider or ("default" if room else ""),
            "deleg_exec_openai_profile": self.connection if self.provider in {"openai", "openai_official"} else "",
            "deleg_exec_model": self.model if self.provider else "",
        }


class Common(Selection):
    max_concurrent_tasks: int = Field(ge=1, le=4)
    max_turns: int = Field(ge=3, le=50)
    timeout_seconds: int = Field(ge=30, le=7200)
    deleg_auto_tune_limits: bool | None = None
    wake_chain_max_depth: int | None = Field(default=None, ge=0, le=10)
    wake_daily_cap: int | None = Field(default=None, ge=0, le=100)
    wake_min_interval_minutes: int | None = Field(default=None, ge=0, le=1440)
    task_model_tiers: dict[str, Literal["fast", "balanced", "deep"]] | None = None


class Room(Selection):
    enabled: bool
    wake_on_completion: bool
    permission_tier: Literal["read", "write", "full"] | None = None
    allow_web_tools: bool | None = None
    wake_respect_quiet_hours: bool | None = None
    deleg_review_iterations: int | None = Field(default=None, ge=0, le=3)
    deleg_review_provider_cat: Literal["", "default", "google", "openai", "openai_official", "anthropic", "local"] | None = None
    deleg_review_openai_profile: ModelText | None = None
    deleg_review_model: ModelText | None = None


class ContractUpdate(BaseModel):
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    enabled: bool = False
    persona_name: str = Field(default="", max_length=120)
    user_display_name: str = Field(default="", max_length=120)
    preferred_address_terms: list[str] = Field(default_factory=list, max_length=50)
    forbidden_address_terms: list[str] = Field(default_factory=list, max_length=50)
    required_terms: list[str] = Field(default_factory=list, max_length=100)
    forbidden_terms: list[str] = Field(default_factory=list, max_length=100)
    tone_rules: list[str] = Field(default_factory=list, max_length=100)
    forbidden_terms_severity: Literal["error", "warning", "info"] = "error"
    required_terms_severity: Literal["error", "warning", "info"] = "warning"
    address_terms_severity: Literal["error", "warning", "info"] = "warning"


def _read(room):
    try:
        config = read_settings_json(constants.CONFIG_FILE)
        record = read_settings_json(Path(constants.ROOMS_DIR) / room / "room_config.json")
        return config, record.get("override_settings") or {}
    except (ValueError, OSError) as exc:
        raise HTTPException(503, "委任設定を読み込めませんでした。") from exc


def _selection(settings):
    return {
        "provider": settings.get("deleg_exec_provider_cat") or "",
        "connection": settings.get("deleg_exec_openai_profile") or "",
        "model": settings.get("deleg_exec_model") or "",
    }


def _snapshot(room):
    config, overrides = _read(room)
    common = config.get(KEY) or {}
    local = overrides.get(KEY) or {}
    common_defaults = manager.get_agent_delegation_settings()
    effective = manager.get_agent_delegation_settings(room)
    selected = config_manager.get_effective_delegation_model(room)
    if selected:
        provider, model, profile = selected
        current = {
            "provider": provider, "model": model,
            "connection": profile if provider in {"openai", "openai_official"} else None,
        }
        source = "room" if config_manager._normalize_delegation_model_settings(local, room_scope=True) else "common"
    else:
        current = _conversation(config, overrides, room)
        if current["provider"] == "inherit":
            current = _conversation(config, {})
        if current["provider"] != "openai":
            current["connection"] = None
        source = "conversation"
    effective_room = config_manager.get_effective_settings(room)
    project = effective_room.get("project_explorer") or {}
    atelier = effective_room.get("persona_workspace") or {}
    profiles = [row["name"] for row in config_manager.get_openai_settings_list() if row.get("name")]
    return {
        "room_id": room,
        "common": {
            **_selection(common), "revision": value_revision(config, KEY),
            **{key: common.get(key, common_defaults[key]) for key in
               ("max_concurrent_tasks", "max_turns", "timeout_seconds",
                "deleg_auto_tune_limits", "wake_chain_max_depth",
                "wake_daily_cap", "wake_min_interval_minutes")},
            "task_model_tiers": dict(common.get("task_model_tiers") or common_defaults.get("task_model_tiers") or {}),
        },
        "room": {
            **_selection(local), "revision": value_revision(overrides, KEY),
            "enabled": effective["enabled"], "wake_on_completion": effective["wake_on_completion"],
            "permission_tier": effective["permission_tier"],
            "allow_web_tools": bool(effective.get("allow_web_tools", True)),
            "wake_respect_quiet_hours": bool(effective.get("wake_respect_quiet_hours", True)),
            "deleg_review_iterations": int(effective.get("deleg_review_iterations", 0) or 0),
            "deleg_review_provider_cat": str(local.get("deleg_review_provider_cat") or "default"),
            "deleg_review_openai_profile": str(local.get("deleg_review_openai_profile") or ""),
            "deleg_review_model": str(local.get("deleg_review_model") or ""),
        },
        "contract": {
            **persona_contract.get_room_persona_contract(room),
            "revision": value_revision(overrides, "persona_contract"),
        },
        "effective": {
            **current, "source": source, "max_turns": effective["max_turns"],
            "timeout_seconds": effective["timeout_seconds"], "auto_tune": effective["deleg_auto_tune_limits"],
            "respect_quiet_hours": effective["wake_respect_quiet_hours"],
        },
        "scope": {
            "project_path": project.get("root_path") or "",
            "project_tier": effective["permission_tier"],
            "atelier_enabled": bool(atelier.get("enabled", True)),
            "atelier_tier": atelier.get("permission_tier") or "write",
        },
        "profiles": profiles,
        "active_profile": config_manager.get_active_openai_profile_name(),
        "models": {provider: _delegation_model_choices(provider) for provider in PROVIDERS if provider != "openai"},
        "profile_models": {profile: _delegation_model_choices("openai", profile) for profile in profiles},
    }


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-delegation-settings",
                       dependencies=[Depends(require_owner)])

    @router.get("")
    def get(room_id: str):
        return _snapshot(_room(room_id))

    @router.put("/common")
    def save_common(room_id: str, request: Common):
        room = _room(room_id, write=True)
        config, _ = _read(room)
        patch = {
            **(config.get(KEY) or {}), **request.patch(),
            "max_concurrent_tasks": request.max_concurrent_tasks,
            "max_turns": request.max_turns, "timeout_seconds": request.timeout_seconds,
        }
        for opt_key in ("deleg_auto_tune_limits", "wake_chain_max_depth", "wake_daily_cap", "wake_min_interval_minutes"):
            val = getattr(request, opt_key)
            if val is not None:
                patch[opt_key] = val
        if request.task_model_tiers is not None:
            allowed_tasks = {"deep_research", "anthology", "review"}
            patch["task_model_tiers"] = {
                k: v for k, v in request.task_model_tiers.items() if k in allowed_tasks
            }
        try:
            config_manager.update_config_keys({KEY: patch}, expected_value_hashes={KEY: request.revision})
        except SettingsConflictError as exc:
            raise HTTPException(409, "別の画面で委任設定が更新されました。") from exc
        except (OSError, ValueError, Timeout) as exc:
            raise HTTPException(503, "共通の委任設定を保存できませんでした。") from exc
        return _snapshot(room)

    @router.put("/room")
    def save_room(room_id: str, request: Room):
        room = _room(room_id, write=True)
        _, overrides = _read(room)
        patch = {
            **(overrides.get(KEY) or {}),
            **request.patch(room=True),
            "enabled": request.enabled,
            "wake_on_completion": request.wake_on_completion,
        }
        for opt_key in (
            "permission_tier", "allow_web_tools", "wake_respect_quiet_hours",
            "deleg_review_iterations", "deleg_review_provider_cat",
            "deleg_review_openai_profile", "deleg_review_model",
        ):
            val = getattr(request, opt_key)
            if val is not None:
                patch[opt_key] = val
        if patch.get("deleg_review_provider_cat") in {"", "default"}:
            patch["deleg_review_provider_cat"] = "default"
            patch["deleg_review_openai_profile"] = ""
            patch["deleg_review_model"] = ""
        try:
            if not room_manager.update_room_override_nested(room, KEY, patch, expected_value_hashes={KEY: request.revision}):
                raise HTTPException(503, "ルームの委任設定を保存できませんでした。")
        except SettingsConflictError as exc:
            raise HTTPException(409, "別の画面で委任設定が更新されました。") from exc
        except (OSError, ValueError, Timeout) as exc:
            raise HTTPException(503, "ルームの委任設定を保存できませんでした。") from exc
        return _snapshot(room)

    @router.put("/contract")
    def save_contract(room_id: str, request: ContractUpdate):
        room = _room(room_id, write=True)
        clean = lambda items: list(dict.fromkeys(str(x).strip() for x in items if str(x).strip()))
        contract = persona_contract.normalize_contract({
            "enabled": request.enabled,
            "persona_name": request.persona_name.strip(),
            "user_display_name": request.user_display_name.strip(),
            "address_terms": {
                "preferred": clean(request.preferred_address_terms),
                "forbidden": clean(request.forbidden_address_terms),
            },
            "required_terms": clean(request.required_terms),
            "forbidden_terms": clean(request.forbidden_terms),
            "tone_rules": clean(request.tone_rules),
            "validation": {
                "forbidden_terms": request.forbidden_terms_severity,
                "required_terms": request.required_terms_severity,
                "address_terms": request.address_terms_severity,
                "tone_rules": "warning",
            },
        })
        try:
            if not room_manager.update_room_override_nested(
                room, "persona_contract", contract,
                expected_value_hashes={"persona_contract": request.revision},
            ):
                raise HTTPException(503, "Persona Contract を保存できませんでした。")
        except SettingsConflictError as exc:
            raise HTTPException(409, "別の画面で Persona Contract が更新されました。") from exc
        except (OSError, ValueError, Timeout) as exc:
            raise HTTPException(503, "Persona Contract を保存できませんでした。") from exc
        return _snapshot(room)

    return router
