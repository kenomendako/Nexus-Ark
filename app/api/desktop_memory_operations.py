"""所有者向けのRAG索引・エピソード圧縮・内部状態メンテナンス。"""
from datetime import datetime, timezone
from threading import Lock
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

import config_manager
import constants
from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root, within


_PREFIX = "/api/v1/rooms/{room_id}/desktop-memory-operations"
_INDEX_DIRECTORIES = {
    "memory": ("faiss_index_static", "faiss_index"),
    "current_log": ("current_log_index",),
    "dynamic": ("faiss_index_dynamic",),
}
_operation_lock = Lock()


class MemoryOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["rebuild", "compression_preview", "compress", "reset"]
    confirmed: bool = False
    key_name: str | None = Field(default=None, max_length=200)
    pending_count: int | None = Field(default=None, ge=0)


def _error(status, code, message):
    return HTTPException(status, {"code": code, "message": message}, headers={"Cache-Control": "no-store"})


def _root(room_id):
    try:
        return room_root(room_id)
    except RecordNotesError as exc:
        raise _error(exc.status_code, exc.code, str(exc)) from None


def _keys():
    return {
        name: value for name, value in config_manager.GEMINI_API_KEYS.items()
        if isinstance(value, str) and value.strip() and not value.startswith("YOUR_API_KEY")
    }


def _index_status(root, directory_names):
    for name in directory_names:
        path = within(root, root / "rag_data" / name)
        if path.is_dir():
            return {"exists": True, "updated_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()}
    return {"exists": False, "updated_at": None}


def _status(room_id, root):
    try:
        indices = {name: _index_status(root, paths) for name, paths in _INDEX_DIRECTORIES.items()}
    except (OSError, RecordNotesError):
        raise _error(503, "memory_index_status_failed", "索引の状態を読み取れませんでした。") from None
    return {"room_id": room_id, "indices": indices, "key_names": sorted(_keys()),
            "threshold_days": constants.EPISODIC_WEEKLY_COMPRESSION_DAYS}


def _guard_paths(root, action):
    if action == "rebuild":
        path = within(root, root / "rag_data")
        if path.is_symlink() or any(candidate.is_symlink() for candidate in path.rglob("*")):
            raise _error(409, "memory_index_path_invalid", "索引の保存先にリンクがあります。")
        return

    paths = [root / "memory"]
    if action == "reset":
        paths.append(root / "memory" / "internal_state.json")
    else:
        paths.extend(root / "memory" / name for name in ("episodic", "archives", "episodic_memory.json", "episodic_memory.json.migrated"))
        paths.extend((root / "memory" / "episodic").glob("*.json"))
    for path in paths:
        within(root, path)
        if path.is_symlink():
            raise _error(409, "memory_path_invalid", "記憶の保存先にリンクがあります。")


def _run(room_id, root, body, key):
    _guard_paths(root, body.action)
    if body.action == "rebuild":
        from rag_manager import RAGManager
        result = RAGManager(room_id, key).rebuild_all_indices()
        return {**_status(room_id, root), "message": result}
    if body.action == "reset":
        from motivation_manager import MotivationManager
        state_path = root / "memory" / "internal_state.json"
        previous = state_path.stat().st_mtime_ns if state_path.exists() else None
        MotivationManager(room_id, initialize=False).clear_internal_state()
        if not state_path.exists() or state_path.stat().st_mtime_ns == previous:
            raise _error(503, "memory_reset_failed", "内部状態の保存を確認できませんでした。")
        return {"message": "内部状態をリセットしました。"}

    from episodic_memory_manager import EpisodicMemoryManager
    manager = EpisodicMemoryManager(room_id)
    stats = manager.get_compression_stats()
    if body.action == "compression_preview":
        return {**stats, "message": f"圧縮候補は {stats['pending_count']} 件です。"}
    if stats["pending_count"] != body.pending_count:
        raise _error(409, "memory_compression_changed", "圧縮候補が変わりました。対象を確認し直してください。")
    if not stats["pending_count"]:
        return {**stats, "message": "圧縮対象はありません。"}
    message = manager.compress_old_episodes(key)
    return {**manager.get_compression_stats(), "message": message}


def _execute(room_id, body):
    root = _root(room_id)
    try:
        _ensure_main_mutation_allowed(room_id)
    except ValueError:
        raise _error(409, "memory_operation_unavailable", "本体で書き込める状態にしてから実行してください。") from None
    if body.action != "compression_preview" and not body.confirmed:
        raise _error(422, "memory_confirmation_required", "操作内容を確認してから実行してください。")
    if body.action == "compress" and body.pending_count is None:
        raise _error(422, "memory_compression_preview_required", "実行前に圧縮候補を確認してください。")
    key = _keys().get(body.key_name)
    if body.action in {"rebuild", "compress"} and not key:
        raise _error(422, "memory_key_required", "登録済みのGemini APIキーを選択してください。")
    if not _operation_lock.acquire(blocking=False):
        raise _error(409, "memory_operation_busy", "記憶のメンテナンスを実行中です。結果を確認してから再試行してください。")
    try:
        return _run(room_id, root, body, key)
    except HTTPException:
        raise
    except Exception:
        raise _error(503, "memory_operation_failed", "メンテナンスが失敗しました。本体のログを確認してください。") from None
    finally:
        _operation_lock.release()


def create_router(require_owner):
    router = APIRouter(prefix=_PREFIX, dependencies=[Depends(require_owner)])

    @router.get("")
    def get_state(room_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return _status(room_id, _root(room_id))

    @router.post("")
    def execute(room_id: str, body: MemoryOperation, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return _execute(room_id, body)

    return router
