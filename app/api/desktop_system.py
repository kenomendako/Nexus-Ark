"""所有者向けの既存アップデート・再起動処理への入口。"""
from __future__ import annotations

import logging
import platform
import re
import threading
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4
from urllib.request import urlopen

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from update_manager import UPDATE_OPERATION_LOCK, UpdateManager, inspect_update_host_status
from version_manager import VersionManager

logger = logging.getLogger(__name__)
_ROOT = Path(__file__).resolve().parents[1]
_OFFICIAL_UPDATE_URL = UpdateManager.DEFAULT_UPDATE_URL
_UPDATE_ALLOWED = {"ready", "not_required"}
_RESTART_ALLOWED = _UPDATE_ALLOWED | {"migration_required"}


class SystemAction(BaseModel):
    action: Literal["update", "restart"]
    request_id: UUID
    boot_id: UUID
    target_version: str | None = Field(default=None, max_length=100)


def _notes_section(source: str, version: str) -> str:
    for section in re.split(r"(?m)(?=^## )", source):
        if section.startswith(f"## [{version}]"):
            return section.strip()[:16000]
    return ""


def _notes(version: str) -> str:
    try:
        with (_ROOT / "RELEASE_NOTES.md").open(encoding="utf-8") as handle:
            return _notes_section(handle.read(256 * 1024), version)
    except (OSError, UnicodeError):
        return ""


def _published_notes(manager, version: str) -> str:
    # Existing custom channels can include notes in signed TUF metadata.
    # Only the bundled official channel uses the public notes fallback.
    official = _OFFICIAL_UPDATE_URL
    if getattr(manager, "update_url", None) != official:
        return ""
    try:
        url = official.removesuffix("updates/") + "RELEASE_NOTES.md"
        with urlopen(url, timeout=4) as response:
            return _notes_section(response.read(256 * 1024).decode("utf-8", errors="ignore"), version)
    except (OSError, ValueError):
        return ""


class DesktopSystem:
    def __init__(self, *, lock=UPDATE_OPERATION_LOCK):
        self.version = str(VersionManager.get_current_version())
        self.boot_id = uuid4()
        self.lock = lock
        self.state_lock = threading.Lock()
        self.offer = None
        self.operation = None

    def status(self):
        host = inspect_update_host_status()
        with self.state_lock:
            operation = self.operation
        return {"current_version": self.version, "boot_id": str(self.boot_id),
                "can_restart": host["state"] in _RESTART_ALLOWED,
                "can_check": host["state"] in _UPDATE_ALLOWED,
                "host_message": host["message"] if host["state"] not in _UPDATE_ALLOWED else "",
                "operation": operation, "release_notes": _notes(self.version)}

    def check(self):
        if not self.lock.acquire(blocking=False):
            raise HTTPException(409, "本体の更新または再起動を処理中です。")
        try:
            self.offer = None
            host = inspect_update_host_status()
            if host["state"] not in _UPDATE_ALLOWED:
                return {"state": "blocked", "message": host["message"]}
            try:
                manager = UpdateManager(cleanup_old_archives=False)
                result = manager.check_for_updates_result()
            except (Exception, SystemExit):
                logger.warning("Desktop update check failed", exc_info=True)
                return {"state": "check_failed"}
            version = result.get("version")
            if result.get("state") == "available" and isinstance(version, str):
                self.offer = version
                result["release_notes"] = result.get("release_notes") or _notes(version) or _published_notes(manager, version)
                result["official_channel"] = getattr(manager, "update_url", None) == _OFFICIAL_UPDATE_URL
            return result
        finally:
            self.lock.release()

    def _phase(self, phase, message=""):
        with self.state_lock:
            self.operation = {**self.operation, "phase": phase, "message": message}

    def start(self, request: SystemAction):
        request_id = str(request.request_id)
        if request.boot_id != self.boot_id:
            raise HTTPException(409, "本体が再起動しました。状態を読み直してください。")
        if not self.lock.acquire(blocking=False):
            with self.state_lock:
                if self.operation and self.operation["request_id"] == request_id:
                    return self.operation
            raise HTTPException(409, "本体の更新または再起動を処理中です。")
        handed_off = False
        try:
            with self.state_lock:
                if self.operation and self.operation["request_id"] == request_id:
                    return self.operation
            host = inspect_update_host_status()
            allowed = _UPDATE_ALLOWED if request.action == "update" else _RESTART_ALLOWED
            if host["state"] not in allowed:
                raise HTTPException(409, host["message"])
            if request.action == "update" and (not self.offer or request.target_version != self.offer):
                raise HTTPException(409, "更新先をもう一度確認してください。")
            with self.state_lock:
                self.operation = {
                    "request_id": request_id, "action": request.action,
                    "target_version": request.target_version if request.action == "update" else None,
                    "phase": "downloading" if request.action == "update" else "starting_restart",
                    "message": "",
                }
                initial = self.operation
            self.offer = None
            worker = threading.Thread(target=self._run, args=(request,), daemon=True)
            worker.start()
            handed_off = True
            return initial
        finally:
            if not handed_off:
                self.lock.release()

    def _run(self, request):
        restarting = False
        try:
            manager = UpdateManager(cleanup_old_archives=False)
            if request.action == "update":
                success, _message = manager.download_and_apply(
                    expected_version=request.target_version, applying_hook=lambda: self._phase("applying"),
                )
                if not success:
                    self._phase("failed", "アップデートを適用できませんでした。更新を確認してからやり直してください。")
                    return
            if request.action == "restart" or platform.system() != "Windows":
                manager.trigger_restart()
            restarting = True
            self._phase("waiting")
        except (Exception, SystemExit):
            logger.warning("Desktop system operation failed", exc_info=True)
            self._phase("failed", "本体の更新または再起動を開始できませんでした。")
        finally:
            # A successful launcher handoff terminates this process. Avoid starting
            # another operation in the short period before exit.
            if not restarting:
                self.lock.release()


def create_router(require_owner):
    system = DesktopSystem()
    router = APIRouter(prefix="/api/v1/desktop/system", dependencies=[Depends(require_owner)])

    @router.get("")
    def status():
        return JSONResponse(system.status(), headers={"Cache-Control": "no-store"})

    @router.post("/check")
    def check():
        return JSONResponse(system.check(), headers={"Cache-Control": "no-store"})

    @router.post("/operations")
    def start(request: SystemAction):
        return JSONResponse(system.start(request), status_code=202, headers={"Cache-Control": "no-store"})

    return router
