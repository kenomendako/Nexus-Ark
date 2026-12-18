"""独自UIの所有者向け Lite 接続管理。"""
from __future__ import annotations

from ipaddress import IPv4Address, IPv4Network
import re
from typing import Literal

from file_lock_utils import Timeout

from fastapi import APIRouter, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, SecretStr

import constants
import lite_cloud_setup
import lite_travel
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision


def _error(status, code, message):
    return HTTPException(status, {"code": code, "message": message}, headers={"Cache-Control": "no-store"})


class _PrivateRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def handler(request: Request):
            try:
                result = await handle(request)
            except RequestValidationError:
                raise _error(422, "invalid_lite_setup", "入力欄と操作内容を確認してください。") from None
            except (OSError, ValueError, Timeout):
                raise _error(503, "lite_setup_failed", "Lite の設定を読み込み、または保存できませんでした。") from None
            result.headers["Cache-Control"] = "no-store"
            return result

        return handler


router = APIRouter(prefix="/api/v1/desktop/lite-setup", route_class=_PrivateRoute)


class SetupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    worker_url: SecretStr | None = Field(default=None, max_length=2048)
    owner_token: SecretStr | None = Field(default=None, max_length=8192)
    bundle_signing_key: SecretStr | None = Field(default=None, max_length=8192)
    gateway_enabled: bool | None = None
    require_auth: bool | None = None


class DeviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["list", "pairing_code", "revoke", "revoke_owner", "revoke_all"]
    device_id: str | None = Field(default=None, max_length=100)
    ttl_minutes: Literal[5, 15, 30] = 15


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _gateway(config):
    gw = _mapping(config.get("api_gateway_settings"))
    port = gw.get("port", 8000)
    return {
        "running": True, "enabled": bool(gw.get("enabled")),
        "port": port if type(port) is int and 0 < port <= 65535 else 8000,
        "require_auth": bool(gw.get("require_auth", True)),
        "token_registered": bool(gw.get("auth_token")),
        "rate_limit_enabled": bool(gw.get("rate_limit_enabled", True)),
        "audit_enabled": bool(gw.get("audit_enabled", True)),
        "local_only": gw.get("host", "127.0.0.1") in {"127.0.0.1", "::1", "localhost"},
    }


def _public(cfg=None):
    if cfg is None:
        cfg = read_settings_json(constants.CONFIG_FILE)
    saved = _mapping(cfg.get("lite_travel_settings"))
    operation = lite_cloud_setup.resume_latest_setup_operation()
    return {
        "gateway": _gateway(cfg),
        "cloudflare": {
            "worker_url_registered": bool(saved.get("worker_url")),
            "owner_token_registered": bool(saved.get("owner_token")),
            "bundle_signing_key_registered": bool(saved.get("bundle_signing_key")),
            "setup_record_saved": bool(operation),
        },
        "tailscale": {"state": "unchecked"},
    }


@router.get("")
def status():
    return _public()


@router.put("")
def save(payload: SetupRequest):
    if payload.gateway_enabled is False or payload.require_auth is False:
        raise _locked()
    if not any(item is not None for item in (payload.worker_url, payload.owner_token, payload.bundle_signing_key)):
        return _public()
    cfg = read_settings_json(constants.CONFIG_FILE)
    saved = _mapping(cfg.get("lite_travel_settings"))
    updates = {
        name: getattr(payload, name).get_secret_value().strip() if getattr(payload, name) is not None
        else str(saved.get(name) or "")
        for name in ("worker_url", "owner_token", "bundle_signing_key")
    }
    if updates["worker_url"].rstrip("/") != str(saved.get("worker_url") or "").rstrip("/") and (
        payload.owner_token is None or payload.bundle_signing_key is None
    ):
        raise _error(422, "lite_new_endpoint_secrets_required", "接続先を変更するときは、本体確認キーと帰宅データ確認キーを入力してください。")
    try:
        result = lite_travel.save_initial_connection_settings(
            **updates,
            wrangler_config_path=saved.get("wrangler_config_path") or "cloud/lite-relay/wrangler.phase2.jsonc",
            expected_value_hashes={"lite_travel_settings": value_revision(cfg, "lite_travel_settings")},
        )
    except SettingsConflictError:
        raise _error(409, "lite_setup_conflict", "接続設定が更新されました。画面を開き直してください。") from None
    except (lite_travel.LiteTravelError, ValueError):
        raise _error(422, "invalid_lite_connection", "Worker URL はパスなしの HTTPS URL、本体確認キーと帰宅データ確認キーは異なる16文字以上の値を指定してください。") from None
    if not result:
        raise _error(503, "lite_setup_failed", "接続設定を保存できませんでした。")
    return _public()


def _locked():
    return _error(409, "desktop_owner_lockout", "この画面から API Gateway の停止・認証無効化・所有者の失効は実行できません。")


def _tailscale_status(port):
    from ui_handlers._tailscale import (
        _get_tailscale_dns_name, _get_tailscale_serve_status_json, _tailscale_serve_points_to_port,
    )

    dns = _get_tailscale_dns_name()
    status = _get_tailscale_serve_status_json(strict=True) if dns else None
    if not dns:
        return {"state": "unavailable"}
    active = _tailscale_serve_points_to_port("", status or {}, port)
    public = bool(status and any(_mapping(status.get("AllowFunnel")).values()))
    result = {"state": "ready" if active else "not_served", "public_funnel": public}
    if active and re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.ts\.net", dns):
        result["lite_url"] = f"https://{dns}/lite/"
    return result


_WORKER = {
    "ready": "Lite 用クラウドへ接続できました。",
    "maintenance_overdue": "クラウドには接続できます。メンテナンス状態を確認してください。",
    "unreachable": "Worker URL、ネットワーク、クラウドの稼働状態を確認してください。",
    "unauthorized": "本体確認キーをクラウド側の設定と照合してください。",
    "worker_update_required": "Lite 用クラウドを更新してください。",
    "client_update_required": "対応する本体の版を確認してください。",
    "migration_required": "Lite 用クラウドの保存領域を確認してください。",
    "secret_action_required": "Lite 用クラウドの必須キー設定を確認してください。",
    "unknown_schema": "Lite 用クラウドの版と接続先を確認してください。",
}


def _lan_origin(config, port):
    """旧画面と同じ候補を使い、待受範囲内のプライベートIPv4だけを案内する。"""
    host = _mapping(config.get("api_gateway_settings")).get("host")
    if host == "0.0.0.0":
        from ui_handlers import _get_lan_ipv4
        host = _get_lan_ipv4()
    if not isinstance(host, str):
        return None
    try:
        address = IPv4Address(host)
    except ValueError:
        return None
    if any(address in IPv4Network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        return f"http://{address}:{port}"
    return None


@router.post("/diagnose")
def diagnose():
    cfg = read_settings_json(constants.CONFIG_FILE)
    result = _public(cfg)
    gateway = result["gateway"]
    if gateway["token_registered"] and gateway["require_auth"]:
        gateway["lan_origin"] = _lan_origin(cfg, gateway["port"])
    tail = _tailscale_status(gateway["port"])
    result["tailscale"] = tail
    warnings = []
    if not gateway["token_registered"] or not gateway["require_auth"]:
        warnings.append("API Gateway の Token 認証と登録状況を確認してください。")
    if gateway["local_only"]:
        warnings.append("同一 Wi-Fi からの直接接続には公開範囲の設定が必要です。Tailscale Serve でも接続できます。")
    if not gateway["rate_limit_enabled"] or not gateway["audit_enabled"]:
        warnings.append("レート制限と監査ログを有効にする設定を検討してください。")
    if tail["state"] == "unavailable":
        warnings.append("Tailscale が稼働しているか、同じネットワークに参加しているか確認してください。")
    if tail["state"] == "not_served":
        warnings.append("Tailscale Serve の対象ポートを確認してください。")
    if tail.get("public_funnel"):
        warnings.append("Tailscale Funnel の公開範囲を確認してください。")
    worker = lite_travel.diagnose_worker() if result["cloudflare"]["worker_url_registered"] else {"state": "not_configured"}
    state = worker.get("state")
    state = state if state in _WORKER or state == "not_configured" else "unknown_schema"
    result["cloudflare"]["state"] = state
    result["cloudflare"]["message"] = _WORKER.get(state, "独立モードを使う場合は Lite 用クラウドの接続設定を保存してください。")
    result["warnings"] = warnings
    return result


def _known_devices():
    return [
        {
            "device_id": item["device_id"],
            "display_name": str(item.get("display_name") or "")[:120],
            "revoked": bool(item.get("revoked_at")),
            "last_used_at": _device_date(item.get("last_used_at")),
            "refresh_expires_at": _device_date(item.get("refresh_expires_at")),
        }
        for item in lite_travel.list_remote_devices()
        if isinstance(item.get("device_id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{8,100}", item["device_id"])
    ]


def _device_date(value):
    return value if isinstance(value, str) and re.fullmatch(r"[0-9TZ.:+\-]{10,35}", value) else None


@router.post("/devices")
def devices(payload: DeviceRequest):
    if payload.action in {"revoke_owner", "revoke_all"} or (
        payload.action == "revoke" and payload.device_id in {"owner", "current", "current_owner"}
    ):
        raise _locked()
    try:
        if payload.action == "pairing_code":
            result = lite_travel.create_pairing_code(payload.ttl_minutes)
            code = result.get("code")
            if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", code, re.I):
                raise _error(502, "pairing_code_invalid", "登録コードを確認できませんでした。")
            return {"code": code, "ttl_minutes": payload.ttl_minutes, "expires_at": _device_date(result.get("expires_at"))}
        registered = _known_devices()
        if payload.action == "revoke":
            if not any(item["device_id"] == payload.device_id for item in registered):
                raise _error(404, "lite_device_not_found", "指定された Lite 端末は登録されていません。")
            result = lite_travel.revoke_remote_device(payload.device_id)
            return {"revoked": bool(result.get("revoked"))}
        return {"devices": registered}
    except lite_travel.LiteTravelError:
        raise _error(502, "lite_devices_unavailable", "Lite 用クラウドの接続状態と本体確認キーを確認してください。") from None
