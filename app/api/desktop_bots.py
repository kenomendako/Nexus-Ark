"""所有者向けの Discord / LINE Bot 設定と起動・停止。"""
from __future__ import annotations

import importlib
import logging
import threading
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

import config_manager
import constants
import room_manager
from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root, within
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision

logger = logging.getLogger(__name__)
_mutations = threading.Lock()
_HEADERS = {"Cache-Control": "no-store"}
_DISCORD_PATH = "/api/v1/rooms/{room_id}/desktop-discord-bot"
_LINE_PATH = "/api/v1/desktop/line-bot"
_DISCORD_KEY = "discord_bot_settings"
_LINE_KEYS = {
    "enabled": "line_bot_enabled",
    "token": "line_channel_access_token",
    "secret": "line_channel_secret",
    "authorized_user_ids": "line_authorized_user_ids",
    "linked_room": "line_bot_linked_room",
    "webhook_port": "line_bot_port",
}
_SHORT_TEXT = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
_ID = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
_IDS = Annotated[list[_ID], Field(max_length=500)]
_SECRET = Annotated[SecretStr, Field(max_length=8192)]


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message}, headers=_HEADERS)


class _BotRoute(APIRoute):
    """認証情報を含む入力値は、検証・処理の失敗時も応答へ返さない。"""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def safe_handler(request: Request):
            try:
                response = await handler(request)
            except RequestValidationError as exc:
                raise _error(422, "invalid_bot_settings", "Bot設定の入力値を確認してください。") from exc
            except RecordNotesError as exc:
                raise _error(exc.status_code, exc.code, str(exc)) from exc
            except SettingsConflictError as exc:
                raise _error(409, "bot_settings_changed", "Bot設定が更新されました。読み直してください。") from exc
            except HTTPException:
                raise
            except Exception as exc:
                logger.warning("Bot設定の処理に失敗しました (%s)", type(exc).__name__)
                raise _error(503, "bot_operation_failed", "Botの設定または操作を処理できませんでした。") from exc
            response.headers.update(_HEADERS)
            return response

        return safe_handler


router = APIRouter(route_class=_BotRoute)


class DiscordSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    token: _SECRET | None = None
    clear_token: bool = False
    authorized_user_ids: _IDS | None = None
    allowed_channel_ids: _IDS | None = None
    default_channel_id: _SHORT_TEXT | None = None
    mention_only: bool | None = None
    channel_response_modes: dict[_ID, Literal["always", "mention", "ignore"]] | None = Field(
        default=None, max_length=500
    )
    allow_autonomous_send: bool | None = None
    persona_webhook_url: _SECRET | None = None
    clear_persona_webhook_url: bool = False
    approval_command_allowlist: _IDS | None = None
    voice_input_enabled: bool | None = None
    voice_input_confirm_transcript: bool | None = None
    voice_input_timeout_minutes: int | None = Field(default=None, ge=1, le=180)
    voice_input_stt_model: _SHORT_TEXT | None = None


class LineSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    token: _SECRET | None = None
    secret: _SECRET | None = None
    clear_token: bool = False
    clear_secret: bool = False
    authorized_user_ids: _IDS | None = None
    linked_room: _SHORT_TEXT | None = None
    webhook_port: int | None = Field(default=None, ge=1, le=65535)


def _manager(name: Literal["discord", "line"]):
    try:
        return importlib.import_module(f"{name}_manager")
    except ImportError:
        return None


def _status(manager, *args):
    return manager.bot_status(*args) if manager is not None else "unavailable"


def _read_room(room_id: str) -> dict:
    root = room_root(room_id)
    try:
        return read_settings_json(within(root, root / "room_config.json"))
    except FileNotFoundError as exc:
        raise _error(404, "room_not_found", "指定されたルームの設定が見つかりません。") from exc


def _overrides(room: dict) -> dict:
    overrides = room.get("override_settings", {})
    if not isinstance(overrides, dict):
        raise ValueError("Invalid room overrides")
    return overrides


def _discord_settings(raw: dict) -> dict:
    # 補完と旧形式 ID の読み替えは Bot 本体と同じ規則を使う。
    return config_manager._normalize_discord_bot_settings(raw.get(_DISCORD_KEY))


def _registered(secret) -> bool:
    return isinstance(secret, str) and bool(secret.strip())


def _ids(values) -> list[str]:
    if isinstance(values, str):
        values = values.split(",")
    if not isinstance(values, list):
        return []
    return [str(value).strip() for value in values if str(value).strip()]


def _discord_public(room_id: str, settings: dict, config: dict, manager) -> dict:
    global_settings = _discord_settings(config)
    return {
        "room_id": room_id,
        "enabled": bool(settings["enabled"]),
        "status": _status(manager, room_id),
        "token_registered": _registered(settings["token"]),
        "persona_webhook_url_registered": _registered(settings["persona_webhook_url"]),
        "authorized_user_ids": _ids(settings["authorized_user_ids"]),
        "allowed_channel_ids": _ids(settings["allowed_channel_ids"]),
        "default_channel_id": str(settings["default_channel_id"] or ""),
        "mention_only": bool(settings["mention_only"]),
        "channel_response_modes": settings["channel_response_modes"],
        "allow_autonomous_send": bool(settings["allow_autonomous_send"]),
        "approval_command_allowlist": _ids(settings["approval_command_allowlist"]),
        "voice_input_enabled": settings["voice_input_enabled"],
        "voice_input_confirm_transcript": settings["voice_input_confirm_transcript"],
        "voice_input_timeout_minutes": settings["voice_input_timeout_minutes"],
        "voice_input_stt_model": settings["voice_input_stt_model"],
        "legacy_global": {
            "configured": bool(config.get(_DISCORD_KEY)),
            "enabled": bool(global_settings["enabled"]),
            "token_registered": _registered(global_settings["token"]),
            "linked_room": global_settings["linked_room"],
            "authorized_user_count": len(_ids(global_settings["authorized_user_ids"])),
            "allowed_channel_count": len(_ids(global_settings["allowed_channel_ids"])),
        },
    }


def _line_port(config: dict) -> int:
    try:
        port = int(config.get(_LINE_KEYS["webhook_port"], 7862))
    except (ValueError, TypeError):
        port = 7862
    return port if 1 <= port <= 65535 else 7862


def _room_choices() -> list[dict]:
    base = Path(constants.ROOMS_DIR)
    if not base.is_dir():
        return []
    rooms = []
    for folder in sorted(base.iterdir()):
        if not folder.is_dir() or folder.is_symlink() or folder.name.startswith("."):
            continue
        try:
            room = _read_room(folder.name)
        except (RecordNotesError, HTTPException, ValueError, OSError):
            continue
        rooms.append({"id": folder.name, "label": str(room.get("room_name") or folder.name)})
    return rooms


def _line_public(config: dict, manager) -> dict:
    return {
        "enabled": bool(config.get(_LINE_KEYS["enabled"])),
        "status": _status(manager),
        "token_registered": _registered(config.get(_LINE_KEYS["token"])),
        "secret_registered": _registered(config.get(_LINE_KEYS["secret"])),
        "authorized_user_ids": _ids(config.get(_LINE_KEYS["authorized_user_ids"])),
        "linked_room": config.get(_LINE_KEYS["linked_room"]) or None,
        "webhook_port": _line_port(config),
        "webhook_path": "/api/line/webhook",
        "rooms": _room_choices(),
    }


def _updates(payload: BaseModel, private_fields: tuple[str, ...]) -> dict:
    excluded = set(private_fields) | {f"clear_{field}" for field in private_fields}
    updates = payload.model_dump(exclude=excluded, exclude_unset=True, exclude_none=True)
    for field in private_fields:
        secret = getattr(payload, field)
        value = secret.get_secret_value().strip() if secret is not None else ""
        if getattr(payload, f"clear_{field}"):
            if value:
                raise _error(422, "bot_secret_conflict", "認証情報の登録と削除は別々に指定してください。")
            updates[field] = ""
        elif value:
            updates[field] = value
    return updates


def _validate_enabled(updates: dict, settings: dict, *required: str) -> None:
    current = {**settings, **updates}
    if current.get("enabled") and not all(_registered(current.get(key)) for key in required):
        if updates.get("enabled") is True:
            raise _error(409, "bot_credentials_required", "起動には認証情報の登録が必要です。")
        updates["enabled"] = False


def _refresh_runtime(manager, before: str, enabled: bool, *, start, stop, changed: bool, command: str | None):
    if manager is None:
        return
    if before in {"starting", "running", "stopping"} and (changed or command == "stop" or not enabled):
        if stop() is False:
            raise _error(503, "bot_stop_pending", "Botの停止が完了していません。状態を確認してください。")
        before = "stopped"
    if enabled and before == "stopped" and (changed or command == "start"):
        start()


def _write_discord(room_id: str, overrides: dict, updates: dict) -> None:
    if not updates:
        return
    if not room_manager.update_room_override_nested(
        room_id, _DISCORD_KEY, updates,
        expected_value_hashes={_DISCORD_KEY: value_revision(overrides, _DISCORD_KEY)},
    ):
        raise OSError("Discord settings write failed")


def _guard_discord(room_id: str) -> None:
    try:
        _ensure_main_mutation_allowed(room_id)
    except ValueError as exc:
        raise _error(409, "bot_room_locked", str(exc)) from exc


@router.get(_DISCORD_PATH)
def get_discord(room_id: str) -> dict:
    room = _read_room(room_id)
    return _discord_public(
        room_id, _discord_settings(_overrides(room)), read_settings_json(constants.CONFIG_FILE), _manager("discord")
    )


def _save_discord(room_id: str, payload: DiscordSettingsUpdate, command: str | None = None) -> dict:
    with _mutations:
        overrides = _overrides(_read_room(room_id))
        _guard_discord(room_id)
        settings = _discord_settings(overrides)
        config = read_settings_json(constants.CONFIG_FILE)
        manager = _manager("discord")
        before = _status(manager, room_id)
        updates = _updates(payload, ("token", "persona_webhook_url"))
        if updates.get("voice_input_stt_model") == "":
            updates["voice_input_stt_model"] = constants.DISCORD_VOICE_STT_MODEL
        _validate_enabled(updates, settings, "token")
        enabled = bool(updates.get("enabled", settings["enabled"]))
        token = updates.get("token", settings["token"])
        if enabled and (command == "start" or token != settings["token"] or not settings["enabled"]):
            if manager is None:
                raise _error(503, "bot_unavailable", "Discord連携ライブラリを読み込めませんでした。")
            if config_manager.find_duplicate_discord_bot_tokens(room_id, token):
                raise _error(409, "discord_token_in_use", "同じBotトークンが有効な別の設定で使われています。")
        changes = {key: value for key, value in updates.items() if settings.get(key) != value}
        _write_discord(room_id, overrides, changes)
        _refresh_runtime(
            manager, before, enabled,
            start=lambda: manager.start_bot(room_name=room_id),
            stop=lambda: manager.stop_bot(room_name=room_id), changed=bool(changes), command=command,
        )
        return _discord_public(room_id, {**settings, **changes}, config, manager)


@router.put(_DISCORD_PATH)
def save_discord(room_id: str, payload: DiscordSettingsUpdate) -> dict:
    return _save_discord(room_id, payload)


@router.post(_DISCORD_PATH + "/start")
def start_discord(room_id: str) -> dict:
    return _save_discord(room_id, DiscordSettingsUpdate(enabled=True), "start")


@router.post(_DISCORD_PATH + "/stop")
def stop_discord(room_id: str) -> dict:
    return _save_discord(room_id, DiscordSettingsUpdate(enabled=False), "stop")


def _legacy_action(room_id: str, *, migrate: bool) -> dict:
    with _mutations:
        _read_room(room_id)
        _guard_discord(room_id)
        manager = _manager("discord")
        before = _status(manager, room_id)
        action = (
            config_manager.migrate_global_discord_bot_settings_to_room
            if migrate else config_manager.copy_global_discord_common_settings_to_room
        )
        saved, _ = action(room_id)
        if not saved:
            raise _error(409, "discord_legacy_action_failed", "旧共通設定を反映できませんでした。設定を確認してください。")
        if migrate and manager is not None and manager.stop_global_bot() is False:
            raise _error(503, "bot_stop_pending", "旧共通Botの停止が完了していません。")
        config = read_settings_json(constants.CONFIG_FILE)
        settings = _discord_settings(_overrides(_read_room(room_id)))
        _refresh_runtime(
            manager, before, bool(settings["enabled"] and settings["token"]),
            start=lambda: manager.start_bot(room_name=room_id),
            stop=lambda: manager.stop_bot(room_name=room_id), changed=True, command=None,
        )
        return _discord_public(room_id, settings, config, manager)


@router.post(_DISCORD_PATH + "/migrate-global")
def migrate_discord_global(room_id: str) -> dict:
    return _legacy_action(room_id, migrate=True)


@router.post(_DISCORD_PATH + "/copy-global")
def copy_discord_global(room_id: str) -> dict:
    return _legacy_action(room_id, migrate=False)


@router.get(_LINE_PATH)
def get_line() -> dict:
    return _line_public(read_settings_json(constants.CONFIG_FILE), _manager("line"))


def _save_line(payload: LineSettingsUpdate, command: str | None = None) -> dict:
    with _mutations:
        config = read_settings_json(constants.CONFIG_FILE)
        manager = _manager("line")
        before = _status(manager)
        updates = _updates(payload, ("token", "secret"))
        if "linked_room" in payload.model_fields_set:
            updates["linked_room"] = payload.linked_room or None
            if updates["linked_room"]:
                _read_room(updates["linked_room"])
        _validate_enabled(updates, {key: config.get(value) for key, value in _LINE_KEYS.items()}, "token", "secret")
        changes = {
            _LINE_KEYS[key]: value for key, value in updates.items()
            if config.get(_LINE_KEYS[key]) != value
        }
        next_config = {**config, **changes}
        enabled = bool(next_config.get(_LINE_KEYS["enabled"]))
        if enabled and manager is None and (command == "start" or payload.enabled is True):
            raise _error(503, "bot_unavailable", "LINE連携ライブラリを読み込めませんでした。")
        if changes:
            if not config_manager.update_config_keys(
                changes, expected_value_hashes={key: value_revision(config, key) for key in _LINE_KEYS.values()},
            ):
                raise OSError("LINE settings write failed")
        config_manager.sync_line_bot_settings(next_config)
        _refresh_runtime(
            manager, before, enabled, start=lambda: manager.start_bot(port=_line_port(next_config)),
            stop=lambda: manager.stop_bot(wait=True), changed=bool(changes), command=command,
        )
        return _line_public(next_config, manager)


@router.put(_LINE_PATH)
def save_line(payload: LineSettingsUpdate) -> dict:
    return _save_line(payload)


@router.post(_LINE_PATH + "/start")
def start_line() -> dict:
    return _save_line(LineSettingsUpdate(enabled=True), "start")


@router.post(_LINE_PATH + "/stop")
def stop_line() -> dict:
    return _save_line(LineSettingsUpdate(enabled=False), "stop")
