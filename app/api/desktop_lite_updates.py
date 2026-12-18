"""保存済みLite接続の更新と既存の認証復旧を、所有者UIへ公開する。"""
from __future__ import annotations

import logging
import threading
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import lite_travel_operations as operations
import lite_update_recovery as recovery

logger = logging.getLogger(__name__)


class CheckRequest(BaseModel):
    room_id: str = Field(default="", max_length=255)


class UpdateRequest(BaseModel):
    offer_id: UUID
    action: Literal["apply", "resume", "reauthenticate"]
    confirmed: bool


def _offer_action(offer):
    if offer.get("auth_recovery_available") is True:
        return "reauthenticate"
    if offer.get("state") == "update_required" and offer.get("can_update") is True:
        return "resume" if offer.get("resume_available") is True else "apply"
    return None


class DesktopLiteUpdate:
    def __init__(self):
        self._lock = threading.Lock()
        self._offer = {}
        self._offer_id = None
        self._room = ""
        self._phase = "idle"
        self._message = ""

    def _status_locked(self):
        offer = self._offer
        return {
            "phase": self._phase, "message": self._message, "offer_id": self._offer_id,
            "offer": {key: str(offer.get(key) or "") for key in (
                "state", "reason", "worker_url", "database_name", "remote_ui_build", "ui_build",
            )},
            "action": _offer_action(offer),
            "core_update_required": offer.get("remote_state") == "client_update_required",
        }

    def status(self):
        with self._lock:
            return self._status_locked()

    def _set_offer(self, offer, phase, message=""):
        with self._lock:
            self._offer = offer
            self._offer_id = str(uuid4())
            self._phase = phase
            self._message = message
            return self._status_locked()

    def _phase_message(self, phase, message):
        with self._lock:
            self._phase = phase
            self._message = message

    def check(self, room):
        with self._lock:
            if self._phase in {"checking", "applying", "verifying", "authenticating"}:
                return self._status_locked()
            self._offer = {}
            self._offer_id = None
            self._room = room
            self._phase = "checking"
            self._message = "スマホ版Liteの更新を確認中…"
        try:
            offer = self._check(room)
            return self._set_offer(offer, "checked")
        except Exception:
            logger.warning("Desktop Lite update check failed", exc_info=True)
            return self._set_offer({}, "failed", "スマホ版Liteの更新を確認できませんでした。")

    @staticmethod
    def _check(room):
        return recovery.decorate_offer(operations.get_update_offer(room_name=room))

    def start(self, request):
        with self._lock:
            if not request.confirmed:
                raise HTTPException(422, "接続先と更新先を確認してください。")
            if str(request.offer_id) != self._offer_id:
                raise HTTPException(409, "更新候補が変わりました。現在の対象を確認してください。")
            if self._phase in {"checking", "applying", "verifying", "authenticating"}:
                return self._status_locked()
            offer = self._offer
            action = request.action
            if action != _offer_action(offer):
                raise HTTPException(409, "実行できる操作をもう一度確認してください。")
            self._phase, self._message = {
                "apply": ("applying", "保存済みの接続先へLiteの更新を適用中…"),
                "resume": ("verifying", "クラウドへ反映済みの結果を確認中…"),
                "reauthenticate": ("authenticating", "Cloudflareへの接続を確認中です。公式画面が開いたら、同じ管理アカウントで接続を許可してください。"),
            }[action]
            worker = threading.Thread(target=self._run, args=(action, offer, self._room), daemon=True)
            try:
                worker.start()
            except RuntimeError:
                self._phase = "failed"
                self._message = "操作を開始できませんでした。"
            return self._status_locked()

    def _run(self, action, offer, room):
        try:
            if action == "reauthenticate":
                refreshed = recovery.recover_authentication(offer, confirmed=True, room_name=room)
                validated = refreshed.get("auth_recovery_status") == "validated"
                message = ("接続先と更新先を確認しました。実行前に対象を確認してください。"
                           if validated else "Cloudflareとの再接続を確認できませんでした。")
                self._set_offer(refreshed, "checked" if validated else "failed", message)
                return

            def waiting(progress):
                attempt = progress["attempt"]
                total = progress["total_attempts"]
                self._phase_message("verifying", f"クラウドへの反映を確認中…（{attempt}/{total}）")

            result = operations.run_connected_update(
                offer, confirmed=True, room_name=room, on_postflight_retry=waiting,
            )
            if result.get("status") not in {"completed", "up_to_date"}:
                raise operations.LiteTravelOperationError("更新の完了を確認できませんでした。")
            completed = {**offer, "state": "up_to_date", "remote_ui_build": offer["ui_build"],
                         "can_update": False, "resume_available": False, "reason": ""}
            message = "Liteの更新を確認しました。スマホに更新案内が出たら「画面を更新」を押してください。"
            if warning := result.get("postflight_warning"):
                message += f" {warning}"
            self._set_offer(completed, "completed", message)
        except operations.LiteTravelOperationError as exc:
            try:
                refreshed = self._check(room)
            except Exception:
                refreshed = {}
            self._set_offer(refreshed, "failed", str(exc))
        except Exception:
            logger.warning("Desktop Lite update operation failed", exc_info=True)
            self._set_offer({}, "failed", "操作結果を確認できませんでした。Liteの更新状況を確認してください。")


def create_router(require_owner):
    service = DesktopLiteUpdate()
    router = APIRouter(prefix="/api/v1/desktop/lite-update", dependencies=[Depends(require_owner)])

    def reply(data, status=200):
        return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})

    @router.get("")
    def status():
        return reply(service.status())

    @router.post("/check")
    def check(request: CheckRequest):
        return reply(service.check(request.room_id))

    @router.post("/operations")
    def start(request: UpdateRequest):
        return reply(service.start(request), 202)

    return router
