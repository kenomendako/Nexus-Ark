"""Lite初回準備。確認済みの計画・資格情報への参照は本体内だけに保持する。"""
from __future__ import annotations

import html
import platform
import re
import secrets
import subprocess
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool

import config_manager
import constants
import lite_cloud_setup
import lite_travel
import lite_travel_operations
from api.desktop_lite_setup import _PrivateRoute, _error
from update_manager import UPDATE_OPERATION_LOCK, UpdateManager
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision

router = APIRouter(prefix="/api/v1/desktop/lite-setup", route_class=_PrivateRoute)
_lock = threading.Lock()


class CloudStep(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["open", "check", "login", "account", "plan", "prepare", "publish", "register", "route"]
    ticket: str = Field(default="", max_length=64)
    confirmed: StrictBool = False
    selection: int = Field(default=-1, ge=-1, le=10000)
    subdomain: str = Field(default="", max_length=255)
    model: str = Field(default="", max_length=200)


@dataclass
class Review:
    ticket: str
    expires: float
    revision: str
    state: dict
    actions: list[str]
    accounts: list[str]
    registrations: list[tuple[str, str, str]]
    profiles: list[str]


# 1台の本体で公開対象は常に一つ。別タブで開き直すと前の確認は失効する。
_review: Review | None = None


def _revision():
    return value_revision({"setup": [
        read_settings_json(constants.CONFIG_FILE),
        lite_cloud_setup.resume_latest_setup_operation(),
    ]}, "setup")


def _text(value):
    return html.unescape(str(value or "")).replace("**", "").replace("`", "")


def _account_id(operation):
    value = str((operation.get("account") or {}).get("id") or "")
    return value if re.fullmatch("[a-f0-9]{32}", value) else None


def _target_changed():
    return _error(409, "lite_target_changed", "接続先や準備記録が一致しません。設定と作成記録を確認してください。")


def _guard_setup(ui, state):
    """古い作成記録の再開で別の接続や手入力した鍵を採用しない。"""
    operation = state.get("plan") or state
    current = lite_travel.get_settings()
    if not _account_id(operation) or ui._lite_cloud_setup_connection_conflicts_with_operation(current, operation):
        raise _target_changed()
    if state.get("plan"):
        if operation.get("plan_digest") != lite_cloud_setup.resource_plan_digest(operation):
            raise _target_changed()
    else:
        saved = lite_cloud_setup.resume_latest_setup_operation() or {}
        if (not operation.get("operation_id")
                or any(saved.get(key) != operation.get(key) for key in (
                    "operation_id", "version_id", "worker_url", "config_path", "resource_plan_digest", "account",
                ))):
            raise _target_changed()
    keys_saved = "local_connection_keys_saved" in (operation.get("completed_steps") or [])
    if any(current.get(key) for key in ("owner_token", "bundle_signing_key")):
        if (not keys_saved or not operation.get("config_path")
                or current.get("wrangler_config_path") != operation.get("config_path")):
            raise _target_changed()


def _registration_config():
    # 接続先だけを手動で差し替えた場合、以前のWorkerへキーを送らない。
    settings = lite_travel.get_settings()
    operation = lite_cloud_setup.resume_latest_setup_operation() or {}
    url = str(settings.get("worker_url") or "").rstrip("/")
    if (operation.get("state") not in {"verified", "connected", "provider_ready", "paired", "standby_ready"}
            or not url or url != str(operation.get("worker_url") or "").rstrip("/")):
        return None
    path = lite_travel_operations.configured_wrangler_config_path()
    if not path or operation.get("config_path") != path:
        return None
    resolved = lite_travel._resolve_wrangler_config(path)[1]
    account = _account_id(operation)
    config = lite_cloud_setup._read_json(resolved)
    if (not account or not lite_travel_operations._config_matches_current_worker(resolved, url)
            or config.get("account_id", account) != account
            or (config.get("vars") or {}).get("LITE_ALLOWED_ORIGIN") != url
            or config.get("name") != (operation.get("worker") or {}).get("name")):
        return None
    return path, account


def _ai_options(ui, public, registrations, profiles):
    settings = lite_travel.get_settings()
    public["worker"] = ui._lite_cloud_setup_normalize_connection_url(settings.get("worker_url"))
    if not public["worker"]:
        return
    if _registration_config():
        for provider in sorted(lite_travel.PROVIDER_SECRET_METADATA):
            for label, ref in lite_travel.get_local_key_choices(provider):
                for slot, binding in lite_travel.get_provider_registration_choices(provider):
                    registrations.append((provider, ref, binding))
                    public["keys"].append(f"{provider} ／ {label} → {slot}")
    current = settings.get("credential_profile_id")
    for item in settings.get("registered_provider_profiles") or []:
        if not isinstance(item, dict) or not item.get("credential_profile_id"):
            continue
        profile = item["credential_profile_id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,99}", profile) or not lite_travel.infer_provider_from_profile_id(profile):
            continue
        profiles.append(profile)
        model = settings.get("model_id") if current == profile else ""
        public["profiles"].append({
            "label": item.get("display_name") or profile,
            "models": [value for _, value in ui.build_lite_travel_model_choices(profile, model)],
            "current": model,
        })


def _present(ui, updates, notice=""):
    """Gradio共通処理の出力から公開用ラベルと次に許される操作だけを抽出する。"""
    global _review
    (state, summary, details, check, choices, account, new, existing, plan, plan_text, url,
     prepare, prepare_button, publish, publish_text, consent, publish_button, manual,
     _, _, _) = updates
    actions, accounts, registrations, profiles = [], [], [], []
    public = {
        "summary": _text(summary), "details": _text(details), "notice": notice,
        "release": _text(ui.build_lite_cloud_setup_release_gate_notice()),
        "actions": actions, "accounts": [], "keys": [], "profiles": [],
    }
    if check.get("interactive"):
        actions.append("check")
        public["check_label"] = _text(check.get("value"))
    if existing.get("interactive"):
        public["details"] = "下の「作成済みクラウドの接続情報を手動で設定」でURLと確認キー2種を入力してください。"
    if state.get("state") == "authentication_required":
        public["summary"] = "本体PCで確認欄にチェックし、「Cloudflareにログインする」を押してください。"
    if state.get("state") == "connected":
        public["details"] = "接続状況の確認には「安全診断を実行」を使います。"
    if account.get("interactive"):
        for label, account_id in choices["choices"]:
            accounts.append(account_id)
            public["accounts"].append(label)
        actions.append("account")
    if manual.get("visible"):
        public["details"] = "アカウント候補が見つかりません。手動復旧には旧画面を使用してください。"
    if accounts or manual.get("visible") or state.get("state") == "authentication_required":
        actions.append("login")
    if new.get("interactive"):
        actions.append("plan")
    if plan.get("visible") and prepare.get("interactive"):
        public.update(plan=_text(plan_text["value"]), subdomain=url.get("value", ""),
                      consent=ui.build_lite_cloud_setup_prepare_consent_label(),
                      button=prepare_button["value"])
        if ui.LITE_CLOUD_NEW_SETUP_RELEASE_ENABLED:
            actions.append("prepare")
    if publish.get("visible") and consent.get("interactive"):
        public.update(publication=_text(publish_text["value"]), button=publish_button["value"])
        if ui.LITE_CLOUD_NEW_SETUP_RELEASE_ENABLED:
            actions.append("publish")
    if state.get("state") in {"connected", "verified", "provider_ready", "paired", "standby_ready"}:
        _ai_options(ui, public, registrations, profiles)
        if registrations:
            actions.append("register")
        if profiles:
            actions.append("route")
    ticket = secrets.token_urlsafe(24)
    _review = Review(ticket, time.monotonic() + 1800, _revision(), state, actions,
                     accounts, registrations, profiles)
    return {**public, "ticket": ticket}


def _choice(values, index):
    if not 0 <= index < len(values):
        raise _error(422, "lite_choice_required", "一覧から対象を選択してください。")
    return values[index]


def _step(ui, payload):
    global _review
    action = payload.action
    if action == "open":
        return _present(ui, ui.build_lite_cloud_setup_initial_view())
    review = _review
    if (not review or not payload.ticket.isascii() or not secrets.compare_digest(review.ticket, payload.ticket)
            or review.expires <= time.monotonic() or review.revision != _revision()
            or action not in review.actions):
        raise _error(409, "lite_review_expired", "準備状況が変わりました。状態を確認し直してください。")
    if action in {"login", "prepare", "publish", "register", "route"} and not payload.confirmed:
        raise _error(422, "lite_confirmation_required", "対象と内容を確認してください。")
    # 長時間処理中の切断や結果不明の際、同じ確認で変更を再実行しない。
    _review = None
    state = review.state
    notice = ""
    if action == "check":
        updates = ui.handle_lite_cloud_setup_check(state)
    elif action == "login":
        _, *updates = ui.handle_lite_cloud_setup_login(True, state)
        if not isinstance(updates[0], dict) or not updates[0].get("state"):
            raise _error(502, "lite_login_failed", "ログイン結果を確認できません。接続状態を確認してください。")
    elif action == "account":
        updates = ui.handle_lite_cloud_setup_confirm_account(state, _choice(review.accounts, payload.selection))
    elif action == "plan":
        updates = ui.handle_lite_cloud_setup_select_new(state)
    elif action in {"prepare", "publish"}:
        _guard_setup(ui, state)
        saved_revision = value_revision(read_settings_json(constants.CONFIG_FILE), "lite_travel_settings")

        def guard_progress(fraction, **_):
            # 外部処理の待ち時間に手動接続が変更されたら、次の変更工程へ進めない。
            if fraction < 1 and saved_revision != value_revision(
                read_settings_json(constants.CONFIG_FILE), "lite_travel_settings"
            ):
                raise _target_changed()

        if action == "prepare":
            updates = ui.handle_lite_cloud_setup_prepare(state, payload.subdomain, True, progress=guard_progress)
        else:
            updates = ui.handle_lite_cloud_setup_publish(state, True, progress=guard_progress)
    elif action == "register":
        provider, ref, binding = _choice(review.registrations, payload.selection)
        defaults = lite_travel.get_provider_registration_defaults(provider, binding)
        target = _registration_config()
        if not target or not defaults:
            raise _target_changed()
        path, account = target

        def run_checked(command, **kwargs):
            if _revision() != review.revision or _registration_config() != target:
                raise _target_changed()
            return subprocess.run(command, **kwargs)

        lite_travel.register_provider_secret(
            provider, ref, binding, defaults["credential_profile_id"], defaults["display_name"], path,
            runner=lite_cloud_setup._account_fixed_runner(run_checked, account),
        )
        notice = "選んだキーを登録しました。使う接続とモデルを選んで保存してください。"
        updates = ui.build_lite_cloud_setup_initial_view()
    else:
        profile = _choice(review.profiles, payload.selection)
        model = payload.model.strip()
        if not model or any(ord(c) < 32 or ord(c) == 127 for c in model):
            raise _error(422, "lite_model_required", "モデルIDを入力してください。")
        config = read_settings_json(constants.CONFIG_FILE)
        if _revision() != review.revision:
            raise _target_changed()
        if not config_manager.update_nested_config_keys(
            "lite_travel_settings", {"credential_profile_id": profile, "model_id": model},
            expected_value_hashes={"lite_travel_settings": value_revision(config, "lite_travel_settings")},
        ):
            raise _error(503, "lite_route_failed", "モデル設定を保存できませんでした。")
        notice = "接続とモデルを保存しました。次はスマホの端末登録に進んでください。"
        updates = ui.build_lite_cloud_setup_initial_view()
    return _present(ui, updates, notice)


@router.post("/cloud")
def cloud_step(payload: CloudStep):
    if not _lock.acquire(blocking=False):
        raise _error(409, "lite_cloud_busy", "別の準備を実行中です。完了後に状態を確認してください。")
    try:
        import ui_handlers

        return _step(ui_handlers, payload)
    except SettingsConflictError:
        raise _target_changed() from None
    except HTTPException:
        raise
    except Exception:
        # 外部ツールの出力・パス・キーをブラウザへ渡さない。
        raise _error(503, "lite_cloud_unknown", "結果を確認できません。再実行の前に状態を確認してください。") from None
    finally:
        _lock.release()


class RuntimeApply(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ticket: str = Field(min_length=1, max_length=64)
    confirmed: StrictBool


@dataclass(frozen=True)
class RuntimeReview:
    ticket: str
    expires: float
    mode: str
    version: str | None
    state: str


_runtime_review: RuntimeReview | None = None
_MIGRATE = "legacy_update_host_migration_required"
_BOOTSTRAP = "runtime_bootstrap_required"
_REPAIR = "signed_update_required"
_ACTIONS = {
    _MIGRATE: ("新しい更新方式へ移行", "移行を準備し、完了案内の後に本体を通常終了します。"),
    _BOOTSTRAP: ("署名済み準備ツールを導入", "現在の本体に対応する署名済み準備ツールをダウンロードして追加します。"),
    _REPAIR: ("署名済み修復を実行", "作業を保存しました。本体・Python環境・準備ツールの更新と再起動に同意します。"),
}


@contextmanager
def _runtime_operation():
    # クラウド準備中のツール差し替えと、本体更新との競合を防ぐ。
    if not _lock.acquire(blocking=False):
        raise _error(409, "lite_cloud_busy", "別の準備を実行中です。")
    try:
        if not UPDATE_OPERATION_LOCK.acquire(blocking=False):
            raise _error(409, "update_busy", "本体の更新処理が終わってから再度確認してください。")
        try:
            yield
        finally:
            UPDATE_OPERATION_LOCK.release()
    finally:
        _lock.release()


def _runtime_status():
    try:
        data = lite_cloud_setup.bundled_runtime_status()
    except (Exception, SystemExit):
        data = {"state": "error"}
    source = data.get("runtime_source")
    codes = set(data.get("failure_codes") or [])
    if source == "development":
        if data.get("state") == "ready" and data.get("development_runtime_ready") is True:
            state, detail = "development_ready", "開発用NodeとLite用Wranglerを確認しました。"
        else:
            state, detail = "development_not_ready", "開発用Nodeの指定とLite用Wranglerを確認してください。"
    elif data.get("state") == "unsupported_platform":
        state, detail = "unsupported_platform", "自動導入・修復はWindows x64配布版が対象です。ソース版では開発用Nodeを指定してください。"
    elif data.get("state") == "error" or source != "bundled":
        state, detail = "error", "状態を確認できませんでした。本体を再起動して再度お試しください。"
    elif data.get("state") == "ready" and data.get("bundled_runtime_ready") is True:
        state, detail = "ready", "準備済みです。署名済みの内容とNode・Wranglerの動作を確認しました。"
    elif _MIGRATE in codes:
        state, detail = _MIGRATE, "新しい更新方式への移行が必要です。"
    elif "bundled_runtime_missing" in codes:
        state, detail = _BOOTSTRAP, "初回導入が必要です。現在の本体に準備ツールを追加できます。"
    else:
        state = "repair_required"
        detail = ("クラウド配布ファイルが不足しています。" if "relay_resources_missing" in codes
                  else "準備ツールの内容や互換性を確認できません。") + "署名済みの本体更新で修復します。"
    return {"state": state, "title": "Liteの準備ツール（Node / Wrangler）",
            "summary": detail, "detail": "状態確認ではCloudflare・設定・記憶を変更しません。",
            "can_check_repair": state in {_MIGRATE, _BOOTSTRAP, "repair_required"},
            "runtime_source": source if source in ("development", "bundled") else "unknown"}


@router.get("/runtime")
def runtime_status():
    with _runtime_operation():
        return _runtime_status()


@router.post("/runtime/check")
def check_runtime():
    global _runtime_review
    with _runtime_operation():
        _runtime_review = None
        status = _runtime_status()
        if not status["can_check_repair"]:
            return {**status, "repair_mode": status["state"]}
        try:
            manager = UpdateManager(cleanup_old_archives=False)
            mode = manager.runtime_repair_mode()
            version = None
            if mode == "ready":
                return {"repair_mode": mode, "summary": "導入済みです。状態を再確認してください。"}
            if mode not in _ACTIONS or (mode == _REPAIR and not manager.is_configured()):
                return {"repair_mode": "not_configured", "summary": "修復用の更新情報を確認できません。"}
            if mode == _REPAIR:
                result = manager.check_for_updates_result()
                if result.get("state") == "no_update":
                    return {"repair_mode": mode, "summary": "新しい更新がありません。公式配布パッケージから復旧してください。"}
                version = result.get("version")
                if result.get("state") != "available" or not re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", version or ""):
                    return {"repair_mode": mode, "summary": "更新の確認に失敗しました。通信状態を確認してください。"}
        except (Exception, SystemExit):
            raise _error(503, "runtime_check_failed", "手順を確認できません。状態を再確認してください。") from None
        label, agreement = _ACTIONS[mode]
        review = RuntimeReview(secrets.token_urlsafe(24), time.monotonic() + 600, mode, version, status["state"])
        _runtime_review = review
        return {"repair_mode": mode, "ticket": review.ticket, "expires_in": 600,
                "summary": f"署名済み更新 v{version} を確認しました。" if version else status["summary"],
                "label": label, "agreement": agreement}


@router.post("/runtime/apply")
def apply_runtime(payload: RuntimeApply):
    global _runtime_review
    if not payload.confirmed:
        raise _error(422, "runtime_confirmation_required", "実行内容に同意してください。")
    with _runtime_operation():
        review = _runtime_review
        stale = _error(409, "runtime_review_expired", "手順をもう一度確認してください。")
        if (not review or time.monotonic() >= review.expires or not payload.ticket.isascii()
                or not secrets.compare_digest(review.ticket, payload.ticket)):
            raise stale
        _runtime_review = None
        if _runtime_status()["state"] != review.state:
            raise stale
        try:
            manager = UpdateManager(cleanup_old_archives=False)
            if manager.runtime_repair_mode() != review.mode:
                raise stale
            if review.mode == _MIGRATE:
                success, _ = manager.prepare_legacy_update_host_migration()
                message = "移行を準備しました。本体を通常終了し、移行完了後に同じStart.batから起動して状態を確認してください。"
            elif review.mode == _BOOTSTRAP:
                success, _ = manager.bootstrap_bound_runtime()
                message = "署名済み準備ツールを導入しました。状態を再確認してください。"
            else:
                success, _ = manager.download_and_apply(require_runtime=True, expected_version=review.version)
                if success and platform.system() != "Windows":
                    manager.trigger_restart()
                message = "署名済み修復を準備しました。再起動後に状態を確認してください。"
        except HTTPException as error:
            if error is stale:
                raise
            success = False
        except (Exception, SystemExit):
            success = False
        return {"success": success, "restarting": success and review.mode == _REPAIR,
                "summary": message if success else "操作を完了できませんでした。再実行の前に状態を確認してください。"}
