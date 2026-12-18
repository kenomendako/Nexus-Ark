"""所有者向けの知識ファイルと索引更新状態。"""
import logging
from threading import Lock
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from filelock import Timeout

import config_manager
import knowledge_files
from api.lite_features import _ensure_main_mutation_allowed, _require_room
from rag_status import classify_index_message
from rag_manager import RAGManager

logger = logging.getLogger(__name__)
MAX_FILES = 16


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-knowledge", dependencies=[Depends(require_owner)])
    lock = Lock()
    jobs = {}
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="knowledge-index")

    def room_or_error(room_id, write=False):
        try:
            room = _require_room(room_id)
        except ValueError as exc:
            raise HTTPException(404, "ルームが見つかりません。") from exc
        if write:
            try:
                _ensure_main_mutation_allowed(room)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
        return room

    def snapshot(room):
        try:
            files = knowledge_files.list_files(room)
        except OSError as exc:
            raise HTTPException(503, "知識ファイルを取得できませんでした。") from exc
        with lock:
            job = jobs.get(room, {"status": "idle", "message": ""}).copy()
        return JSONResponse({"room_id": room, "files": files, "index": job}, headers={"Cache-Control": "no-store"})

    def mutate(fn, room, *args):
        try:
            fn(room, *args)
        except Timeout as exc:
            raise HTTPException(409, "このルームの知識ファイルを処理中です。") from exc
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except OSError as exc:
            logger.warning("Knowledge file mutation failed", exc_info=True)
            raise HTTPException(503, "保存結果を確認できません。一覧を更新してください。") from exc
        with lock:
            if jobs.get(room, {}).get("status") != "running":
                jobs.pop(room, None)
        return snapshot(room)

    def index_room(room):
        def set_status(status, message):
            with lock:
                jobs[room] = {"status": status, "message": message}

        try:
            _ensure_main_mutation_allowed(room)
            settings = config_manager.get_effective_settings(room)
            key_name = settings.get("api_key_name") or config_manager.initial_api_key_name_global
            key = config_manager.GEMINI_API_KEYS.get(key_name, "")
            if not key or key.startswith("YOUR_API_KEY"):
                key = ""
            manager = RAGManager(room, key)
            message = manager.update_knowledge_index(status_callback=lambda text: set_status("running", text))
            set_status(classify_index_message(message), message)
        except Timeout:
            set_status("failure", "このルームの知識ファイルを処理中です。完了後に再試行してください。")
        except Exception:
            logger.warning("Knowledge indexing failed", exc_info=True)
            set_status("failure", "索引を更新できませんでした。Embeddingの設定と接続を確認してください。")

    @router.get("")
    def list_files(room_id: str):
        return snapshot(room_or_error(room_id))

    @router.post("/files")
    def upload(room_id: str, files: list[UploadFile] = File(...)):
        room = room_or_error(room_id, write=True)
        if not 1 <= len(files) <= MAX_FILES:
            raise HTTPException(422, f"一度に選択できるのは{MAX_FILES}件までです。")
        uploads = []
        total = 0
        for item in files:
            data = item.file.read(knowledge_files.MAX_FILE_BYTES + 1)
            total += len(data)
            if total > 32 * 1024 * 1024:
                raise HTTPException(413, "一度に送信できるのは合計32 MiBまでです。")
            uploads.append((item.filename or "", data))
        return mutate(knowledge_files.save_files, room, uploads)

    @router.delete("/files")
    def delete(room_id: str, name: str):
        return mutate(knowledge_files.delete_file, room_or_error(room_id, write=True), name)

    @router.post("/index", status_code=202)
    def rebuild(room_id: str):
        room = room_or_error(room_id, write=True)
        with lock:
            if jobs.get(room, {}).get("status") != "running":
                jobs[room] = {"status": "running", "message": "索引更新を受け付けました。"}
                executor.submit(index_room, room)
        response = snapshot(room)
        response.status_code = 202
        return response

    return router
