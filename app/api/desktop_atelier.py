"""所有者向けアトリエ閲覧。作品の公開状態とアプリ配信は既存処理を使う。"""
import ipaddress
from pathlib import Path
import re
import tempfile
from urllib.parse import quote
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask
from filelock import Timeout
from pydantic import BaseModel, Field

import atelier_app_grants as grants
import constants
import curation_manager
from atelier_file_access import AtelierFiles
from api.desktop_autonomy import _room
from atelier_serve.server import list_atelier_apps, server_status
from file_lock_utils import locked_file
import room_manager
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision
from tools import path_policy
from ui_handlers import atelier


SETTINGS_KEY = "atelier_serve_settings"


class ServeSettings(BaseModel):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    enabled: bool
    host: str = Field(min_length=1, max_length=253)
    port: int = Field(ge=1, le=65535)
    tailscale_https_port: int = Field(ge=1, le=65535)
    auto_start_tailscale_serve: bool | None = None
    api_integration_enabled: bool | None = None


class RoomPolicyUpdate(BaseModel):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    https_only: bool


class WorkspacePolicyUpdate(BaseModel):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    enabled: bool
    permission_tier: Literal["read", "write", "full"] = "write"
    exclude_dirs: list[str] = Field(default_factory=list, max_length=100)
    exclude_files: list[str] = Field(default_factory=list, max_length=100)


class PermissionAction(BaseModel):
    action: Literal["grant", "deny", "revoke"]
    app_id: str = Field(min_length=1, max_length=80)
    scope: str = Field(min_length=1, max_length=40)
    write_confirmed: bool = False
    outward_confirmed: bool = False


def _permission_snapshot(room):
    pending = grants.pending_requests(room)
    active = grants.active_grants(room)
    for row in pending + active:
        scope = row["scope"]
        row["label"] = atelier._atelier_scope_label(scope)
        if scope in grants.OUTWARD_SCOPES:
            row["category"] = "outward"
            row["warning"] = atelier._atelier_outward_scope_warning(scope, room)
        elif scope in grants.WRITE_SCOPES:
            row["category"] = "write"
            row["warning"] = atelier._atelier_write_scope_warning(scope)
        else:
            row["category"] = "read"
    return {"room_id": room, "pending": pending, "active": active}


def _bind_host(value):
    value = value.strip()
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", value):
            return value
    raise HTTPException(422, "ホスト名またはIPアドレスを入力してください。")


def _serve_snapshot(room, *, operation=None):
    try:
        raw = read_settings_json(constants.CONFIG_FILE)
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "配信設定を読み込めませんでした。") from exc
    try:
        room_record = read_settings_json(Path(constants.ROOMS_DIR) / room / "room_config.json")
        room_overrides = room_record.get("override_settings") if isinstance(room_record, dict) else {}
        if not isinstance(room_overrides, dict):
            room_overrides = {}
    except (OSError, ValueError):
        room_overrides = {}
    settings = atelier._atelier_serve_settings()
    settings.update(raw.get(SETTINGS_KEY) or {})
    runtime = operation["runtime"] if operation else server_status()
    port = runtime.get("port", int(settings.get("port") or 8765))
    https_port = int(settings.get("tailscale_https_port") or 8443)
    tailscale = atelier.atelier_tailscale_status(port, https_port)
    if not re.fullmatch(r"[A-Za-z0-9.-]+\.ts\.net", tailscale["dns_name"]):
        tailscale["dns_name"] = ""
        tailscale["configured"] = False
    return {
        "room_id": room, "enabled": bool(settings["enabled"]), "runtime": runtime,
        "host": settings["host"], "port": int(settings["port"]), "tailscale_https_port": https_port,
        "https_only": atelier._room_atelier_https_only(room),
        "https_only_revision": value_revision(room_overrides, "atelier_app_api"),
        "auto_tailscale": bool(settings["auto_start_tailscale_serve"]),
        "api_integration": bool(settings["api_integration_enabled"]),
        "tailscale": tailscale, "revision": value_revision(raw, SETTINGS_KEY),
        "saved": operation is not None,
    }


def _workspace_policy_snapshot(room: str) -> dict:
    try:
        room_record = read_settings_json(Path(constants.ROOMS_DIR) / room / "room_config.json")
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "アトリエ作業領域の設定を読み込めませんでした。") from exc
    overrides = (room_record.get("override_settings") if isinstance(room_record, dict) else {}) or {}
    ws = (overrides.get("persona_workspace") or {}) if isinstance(overrides, dict) else {}
    return {
        "room_id": room,
        "enabled": bool(ws.get("enabled", True)),
        "permission_tier": ws.get("permission_tier") if ws.get("permission_tier") in {"read", "write", "full"} else "write",
        "exclude_dirs": list(ws.get("exclude_dirs") if ws.get("exclude_dirs") is not None else [".git", "__pycache__"]),
        "exclude_files": list(ws.get("exclude_files") if ws.get("exclude_files") is not None else ["*.pyc"]),
        "revision": value_revision(overrides if isinstance(overrides, dict) else {}, "persona_workspace"),
    }


def _app_urls(room, name, state):
    runtime = state["runtime"]
    if runtime["state"] != "running":
        return None, None
    bind = runtime["host"]
    http = None
    if not state["https_only"]:
        host = {"0.0.0.0":"127.0.0.1", "::":"[::1]"}.get(bind, bind)
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        http = atelier._atelier_app_url(room, name, host, port=runtime["port"])
    https = None
    tailscale = state["tailscale"]
    if tailscale["configured"] and bind in {"localhost", "127.0.0.1", "0.0.0.0"}:
        https = atelier._atelier_https_app_url(room, name, dns_name=tailscale["dns_name"])
    return http, https


def _files(room):
    root = atelier._atelier_workspace_root(room)
    if root is None:
        raise FileNotFoundError
    return AtelierFiles(room, root)


def _file_operation(action):
    try:
        return action()
    except (FileNotFoundError, PermissionError, NotADirectoryError) as exc:
        raise HTTPException(404, "このルームで取り出せるファイルまたはフォルダーが見つかりません。") from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, "アトリエのファイルを確認できませんでした。") from exc


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-atelier",
                       dependencies=[Depends(require_owner)])

    @router.get("/works")
    def works(room_id: str, view: Literal["active", "archived"] = "active"):
        room = _room(room_id)
        records = curation_manager.list_atelier_works(room)
        rows = atelier._atelier_works_dataframe(records, view_state=view)
        return {"room_id": room, "works": rows.to_dict(orient="records")}

    @router.get("/works/{work_id}")
    def work(room_id: str, work_id: str):
        room = _room(room_id)
        # 旧画面はパス・タスクIDでも選択できる。独自UIは一覧の完全一致IDに限定する。
        record = next((row for row in curation_manager.list_atelier_works(room) if row.get("id") == work_id), None)
        if not record:
            raise HTTPException(404, "このルームの作品が見つかりません。")
        if record.get("state") != "unlocked":
            raise HTTPException(403, "この作品は本文を閲覧できません。")
        return {"room_id": room, "work_id": work_id, "body": curation_manager.format_atelier_work_record(record)}

    @router.delete("/works/{work_id}")
    def delete_work(room_id: str, work_id: str):
        room = _room(room_id, write=True)
        try:
            curation_manager.delete_archived_atelier_work(room, work_id)
        except KeyError as exc:
            raise HTTPException(404, "このルームの作品が見つかりません。") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        records = curation_manager.list_atelier_works(room)
        rows = atelier._atelier_works_dataframe(records, view_state="archived")
        return {"room_id": room, "works": rows.to_dict(orient="records")}

    @router.get("/apps")
    def apps(room_id: str):
        room = _room(room_id)
        state = _serve_snapshot(room)
        items = []
        for app in list_atelier_apps(room):
            http, https = _app_urls(room, app["name"], state)
            items.append({"name": app["name"], "http_url": http, "https_url": https})
        return {**state, "apps": items}

    @router.get("/apps/{app_name}/qr")
    def qr(room_id: str, app_name: str):
        room = _room(room_id)
        if not any(app["name"] == app_name for app in list_atelier_apps(room)):
            raise HTTPException(404, "配信中のアプリが見つかりません。")
        _, https = _app_urls(room, app_name, _serve_snapshot(room))
        if not https:
            raise HTTPException(404, "スマホ用の接続先を確認できません。")
        source = atelier._atelier_app_qr_source(https)
        if not source:
            raise HTTPException(503, "QRコードを生成できませんでした。")
        return {"room_id": room, "app": app_name, "source": source}

    @router.get("/permissions")
    def permissions(room_id: str):
        room = _room(room_id)
        return _permission_snapshot(room)

    @router.post("/permissions")
    def update_permissions(room_id: str, body: PermissionAction):
        room = _room(room_id, write=True)
        try:
            app_id = grants.normalize_app_id(body.app_id)
            scope = grants._valid_scope(body.scope)
        except ValueError as exc:
            raise HTTPException(422, "対象アプリと権限を確認してください。") from exc
        try:
            with locked_file(str(grants.grants_path(room))):
                rows = grants.active_grants(room) if body.action == "revoke" else grants.pending_requests(room)
                if not any(row["app_id"] == app_id and row["scope"] == scope for row in rows):
                    raise HTTPException(409, "対象の権限が更新されました。一覧を読み直してください。")
                if body.action == "grant":
                    if scope in grants.OUTWARD_SCOPES and not body.outward_confirmed:
                        raise HTTPException(422, "外部発信の確認が必要です。")
                    if scope in grants.WRITE_SCOPES and not body.write_confirmed:
                        raise HTTPException(422, "書き込みの確認が必要です。")
                    grants.grant_scope(room, app_id, scope)
                elif body.action == "deny":
                    grants.deny_scope(room, app_id, scope)
                else:
                    grants.revoke_scope(room, app_id, scope)
                return _permission_snapshot(room)
        except (OSError, Timeout) as exc:
            raise HTTPException(503, "権限の更新結果を確認できませんでした。一覧を読み直してください。") from exc

    @router.put("/serve")
    def save_serve(room_id: str, body: ServeSettings):
        room = _room(room_id, write=True)
        optional = {}
        if body.auto_start_tailscale_serve is not None:
            optional["auto_start_tailscale_serve"] = body.auto_start_tailscale_serve
        if body.api_integration_enabled is not None:
            optional["api_integration_enabled"] = body.api_integration_enabled
        try:
            outcome = atelier.apply_atelier_serve_settings(
                body.enabled, _bind_host(body.host), body.port, body.tailscale_https_port,
                room, expected_revision=body.revision, **optional,
            )
        except SettingsConflictError as exc:
            raise HTTPException(409, "別の画面で配信設定が変更されました。一覧を更新してください。") from exc
        except (OSError, ValueError, Timeout) as exc:
            raise HTTPException(503, "配信設定を保存できませんでした。") from exc
        return _serve_snapshot(room, operation=outcome)

    @router.put("/room-policy")
    def save_room_policy(room_id: str, body: RoomPolicyUpdate):
        room = _room(room_id, write=True)
        try:
            if not room_manager.update_room_override_nested(
                room, "atelier_app_api", {"https_only": body.https_only},
                expected_value_hashes={"atelier_app_api": body.revision},
            ):
                raise HTTPException(503, "HTTPS限定設定を保存できませんでした。")
        except SettingsConflictError as exc:
            raise HTTPException(409, "別の画面でHTTPS限定設定が変更されました。") from exc
        except (OSError, ValueError, Timeout) as exc:
            raise HTTPException(503, "HTTPS限定設定を保存できませんでした。") from exc
        return _serve_snapshot(room)

    @router.get("/workspace-policy")
    def get_workspace_policy(room_id: str):
        return _workspace_policy_snapshot(_room(room_id))

    @router.put("/workspace-policy")
    def save_workspace_policy(room_id: str, body: WorkspacePolicyUpdate):
        room = _room(room_id, write=True)
        payload = {
            "enabled": body.enabled,
            "permission_tier": body.permission_tier,
            "exclude_dirs": path_policy.normalize_exclude_list(body.exclude_dirs),
            "exclude_files": path_policy.normalize_exclude_list(body.exclude_files),
        }
        try:
            if not room_manager.update_room_override_nested(
                room, "persona_workspace", payload,
                expected_value_hashes={"persona_workspace": body.revision},
            ):
                raise HTTPException(503, "アトリエ作業領域の権限設定を保存できませんでした。")
        except SettingsConflictError as exc:
            raise HTTPException(409, "別の画面でアトリエ作業領域の権限設定が変更されました。") from exc
        except (OSError, ValueError, Timeout) as exc:
            raise HTTPException(503, "アトリエ作業領域の権限設定を保存できませんでした。") from exc
        return _workspace_policy_snapshot(room)

    @router.post("/apps/{app_name}/icon")
    def set_app_icon(
        room_id: str,
        app_name: str,
        normal_file: UploadFile = File(...),
        maskable_file: UploadFile | None = File(default=None),
    ):
        room = _room(room_id, write=True)
        if not any(app["name"] == app_name for app in list_atelier_apps(room)):
            raise HTTPException(404, "対象のWebアプリが見つかりません。")
        max_bytes = 8 * 1024 * 1024
        normal_bytes = normal_file.file.read(max_bytes + 1)
        if not normal_bytes or len(normal_bytes) > max_bytes:
            raise HTTPException(422, "通常アイコン画像は8 MiB以下で指定してください。")
        maskable_bytes = b""
        if maskable_file is not None:
            maskable_bytes = maskable_file.file.read(max_bytes + 1)
            if len(maskable_bytes) > max_bytes:
                raise HTTPException(422, "枠いっぱいアイコン画像は8 MiB以下で指定してください。")
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp_path = Path(tmp_dir)
                normal_path = tmp_path / "normal.png"
                normal_path.write_bytes(normal_bytes)
                maskable_path = ""
                if maskable_bytes:
                    m_path = tmp_path / "maskable.png"
                    m_path.write_bytes(maskable_bytes)
                    maskable_path = str(m_path)
                msg = atelier.apply_atelier_app_icon(room, app_name, str(normal_path), maskable_path)
        except Exception as exc:
            raise HTTPException(422, f"アイコン画像を設定できませんでした: {exc}") from exc
        if not str(msg).startswith("✅"):
            raise HTTPException(422, str(msg))
        return {"room_id": room, "app": app_name, "message": msg}

    @router.post("/serve/tailscale")
    def configure_tailscale(room_id: str):
        room = _room(room_id, write=True)
        result = atelier.configure_atelier_tailscale_https(running_only=True)
        if not result["ok"]:
            raise HTTPException(409, result["message"])
        return {"room_id": room, "message": result["message"]}

    @router.get("/files")
    def files(room_id: str, folder: str = Query("", max_length=4096)):
        room = _room(room_id)
        entries = _file_operation(lambda: _files(room).entries(folder))
        return {"room_id": room, "folder": folder, "entries": entries}

    @router.get("/files/download")
    def download(room_id: str, path: str = Query(min_length=1, max_length=4096)):
        room = _room(room_id)
        handle, filename = _file_operation(lambda: _files(room).open_file(path))

        def chunks():
            with handle:
                while chunk := handle.read(256 * 1024):
                    yield chunk

        return StreamingResponse(chunks(), media_type="application/octet-stream", headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(filename, safe=""),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        }, background=BackgroundTask(handle.close))

    return router
