"""独自UI向けのバックアップ設定・ログ最適化・ネットワーク安全設定・チャット表示詳細サービス。"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

import config_manager
import constants
import room_manager
import utils
from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision


_legacy_gradio_port = 7860


def set_legacy_gradio_port(port: int) -> None:
    global _legacy_gradio_port
    _legacy_gradio_port = port


class SystemExtrasUpdate(BaseModel):
    desktop_ui_launch_mode: Literal["desktop", "gradio"] = "desktop"
    model_config = ConfigDict(extra="forbid")
    backup_rotation_count: int = Field(default=10, ge=1, le=200)
    log_backup_rotation_count: int = Field(default=30, ge=1, le=365)
    periodic_backup_interval: int = Field(default=10800, ge=0, le=86400)
    voice_input_audio_rotation_count: int = Field(default=10, ge=0, le=200)
    log_archive_threshold_mb: int = Field(default=10, ge=1, le=500)
    log_keep_size_mb: int = Field(default=5, ge=1, le=500)
    allow_external_connection: bool = False
    rate_limit_enabled: bool = True
    audit_enabled: bool = True
    auto_start_tailscale_serve: bool = False


class ChatDisplaySettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    add_timestamp: bool = True
    send_current_time: bool = True
    chat_style: Literal["Chat (Default)", "Novel (Text only)"] = "Chat (Default)"
    line_height: float = Field(default=1.6, ge=1.0, le=3.0)
    use_common_prompt: bool = True
    enable_scenery_system: bool = True


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def get_system_extras() -> dict[str, Any]:
    cfg = read_settings_json(constants.CONFIG_FILE)
    gw = cfg.get("api_gateway_settings")
    if not isinstance(gw, dict):
        gw = {}
    return {
        "backup": {
            "backup_rotation_count": _safe_int(cfg.get("backup_rotation_count"), 10),
            "log_backup_rotation_count": _safe_int(cfg.get("log_backup_rotation_count"), 30),
            "periodic_backup_interval": _safe_int(cfg.get("periodic_backup_interval"), 10800),
            "voice_input_audio_rotation_count": _safe_int(cfg.get("voice_input_audio_rotation_count"), 10),
        },
        "logs": {
            "log_archive_threshold_mb": _safe_int(cfg.get("log_archive_threshold_mb"), 10),
            "log_keep_size_mb": _safe_int(cfg.get("log_keep_size_mb"), 5),
        },
        "network": {
            "desktop_ui_launch_mode": config_manager.desktop_launch_mode(cfg),
            "legacy_gradio_url": f"http://127.0.0.1:{_legacy_gradio_port}",
            "allow_external_connection": bool(cfg.get("allow_external_connection", False)),
            "rate_limit_enabled": bool(gw.get("rate_limit_enabled", True)),
            "audit_enabled": bool(gw.get("audit_enabled", True)),
            "auto_start_tailscale_serve": bool(gw.get("auto_start_tailscale_serve", False)),
            "gateway_readonly": {
                "enabled": bool(gw.get("enabled", False)),
                "host": str(gw.get("host") or "127.0.0.1"),
                "port": _safe_int(gw.get("port"), 8000),
                "require_auth": bool(gw.get("require_auth", True)),
            },
        },
    }


def save_system_extras(payload: SystemExtrasUpdate) -> dict[str, Any]:
    if payload.log_keep_size_mb >= payload.log_archive_threshold_mb:
        raise RecordNotesError(
            "invalid_log_archive_sizes",
            "アーカイブ後の保持サイズは閾値より小さくしてください。",
            422,
        )
    cfg = read_settings_json(constants.CONFIG_FILE)
    gw = deepcopy(cfg.get("api_gateway_settings"))
    if not isinstance(gw, dict):
        gw = {}
    # 自己ロックアウトを防ぐため host / port / enabled / require_auth / auth_token は変更しない
    gw["rate_limit_enabled"] = bool(payload.rate_limit_enabled)
    gw["audit_enabled"] = bool(payload.audit_enabled)
    gw["auto_start_tailscale_serve"] = bool(payload.auto_start_tailscale_serve)

    # 同時に再発行されたTokenを古い設定で巻き戻さない。
    try:
        res = config_manager.update_config_keys({
            **({"desktop_ui_launch_mode": payload.desktop_ui_launch_mode}
               if "desktop_ui_launch_mode" in payload.model_fields_set else {}),
            "backup_rotation_count": int(payload.backup_rotation_count),
            "log_backup_rotation_count": int(payload.log_backup_rotation_count),
            "periodic_backup_interval": int(payload.periodic_backup_interval),
            "voice_input_audio_rotation_count": int(payload.voice_input_audio_rotation_count),
            "log_archive_threshold_mb": int(payload.log_archive_threshold_mb),
            "log_keep_size_mb": int(payload.log_keep_size_mb),
            "allow_external_connection": bool(payload.allow_external_connection),
            "api_gateway_settings": gw,
        }, expected_value_hashes={"api_gateway_settings": value_revision(cfg, "api_gateway_settings")})
    except SettingsConflictError as exc:
        raise RecordNotesError("gateway_changed", "本体接続の設定が更新されました。再読込してください。", 409) from exc
    if res is False:
        raise OSError("システム・ネットワーク詳細設定を保存できませんでした。")
    return get_system_extras()


def repair_logs() -> dict[str, Any]:
    report = utils.repair_and_optimize_logs()
    return {"report": str(report or "ログの検証・最適化が完了しました。")}


def _require_room(room_id: str) -> dict[str, Any]:
    room_root(room_id)
    room_cfg = room_manager.get_room_config(room_id)
    if not isinstance(room_cfg, dict):
        raise RecordNotesError("room_not_found", "指定されたルームが見つかりません。", 404)
    return room_cfg


def get_chat_display_settings(room_id: str) -> dict[str, Any]:
    room_cfg = _require_room(room_id)
    overrides = room_cfg.get("override_settings", {})
    if not isinstance(overrides, dict):
        overrides = {}
    style = str(overrides.get("chat_style") or "Chat (Default)")
    if style not in {"Chat (Default)", "Novel (Text only)"}:
        style = "Chat (Default)"
    return {
        "room_id": room_id,
        "add_timestamp": bool(overrides.get("add_timestamp", True)),
        "send_current_time": bool(overrides.get("send_current_time", True)),
        "chat_style": style,
        "line_height": _safe_float(overrides.get("line_height"), 1.6),
        "use_common_prompt": bool(overrides.get("use_common_prompt", True)),
        "enable_scenery_system": bool(overrides.get("enable_scenery_system", True)),
    }


def save_chat_display_settings(room_id: str, payload: ChatDisplaySettingsUpdate) -> dict[str, Any]:
    _require_room(room_id)
    _ensure_main_mutation_allowed(room_id)
    saved = room_manager.update_room_config(
        room_id,
        {
            "override_settings": {
                "add_timestamp": bool(payload.add_timestamp),
                "send_current_time": bool(payload.send_current_time),
                "chat_style": payload.chat_style,
                "line_height": round(float(payload.line_height), 2),
                "use_common_prompt": bool(payload.use_common_prompt),
                "enable_scenery_system": bool(payload.enable_scenery_system),
            }
        },
    )
    if saved is False:
        raise OSError("チャット表示詳細設定を保存できませんでした。")
    return get_chat_display_settings(room_id)
