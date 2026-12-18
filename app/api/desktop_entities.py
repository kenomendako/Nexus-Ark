"""独自UIのエンティティ記憶の閲覧と所有者レビュー。"""

from hashlib import sha256
import json
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root, within
from entity_memory_manager import EntityMemoryManager

router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-entities")


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str
    content: str | None = Field(default=None, max_length=300_000)
    aliases: list[str] | None = Field(default=None, max_length=100)
    entity_type: str | None = Field(default=None, min_length=1, max_length=60)
    confidence: float | None = Field(default=None, ge=0, le=1)
    importance: float | None = Field(default=None, ge=0, le=1)
    status: Literal["active", "dormant"] | None = None


class Merge(BaseModel):
    source_id: str
    target_id: str
    revision: str
    target_revision: str
    reason: str = Field(default="", max_length=500)
    confirmed: Literal[True]


class Review(BaseModel):
    action: Literal["approve", "dismiss"]
    revision: str
    target_revision: str
    confirmed: Literal[True]


def _error(status, message):
    return HTTPException(status, detail={"message": message})


def _manager(room_id):
    try:
        root = room_root(room_id)
        within(root, root / "room_config.json")
        manager = EntityMemoryManager(room_id, create=False)
        directory = within(root, manager.entities_dir)
        for path in (manager.index_path, manager.embeddings_cache_path, manager.merge_history_path,
                     directory / "_merged", directory / ".store.lock"):
            within(directory, path)
        return manager
    except RecordNotesError as exc:
        raise _error(404, "記憶を読み込めるルームが見つかりません。") from exc


def _mutator(room_id):
    try:
        _ensure_main_mutation_allowed(room_id)
    except ValueError as exc:
        raise _error(409, str(exc)) from exc
    return _manager(room_id)


def _public(key, meta):
    aliases = meta.get("aliases")
    return {
        "id": key, "name": meta.get("canonical_name", key),
        "status": meta.get("status", "active"), "aliases": [value for value in aliases if isinstance(value, str)] if isinstance(aliases, list) else [],
        "entity_type": meta.get("entity_type", "unknown"),
        "confidence": meta.get("confidence", 0.5), "importance": meta.get("importance", 0.5),
        "related_ids": meta.get("related_ids") or [], "parent_id": meta.get("parent_id"),
    }


def _detail(manager, key):
    meta = manager.get_index(read_only=True)["entities"].get(key)
    if not meta:
        raise _error(404, "エンティティが見つかりません。")
    result = _public(key, meta)
    try:
        path = manager._get_entity_path_from_meta(meta)
        if result["status"] == "archived" and meta.get("archived_file"):
            path = manager.entities_dir / meta["archived_file"]
        path = within(manager.entities_dir, path)
        content = path.read_text(encoding="utf-8") if path.exists() else ""
    except (RecordNotesError, OSError, UnicodeError):
        raise _error(409, "記憶ファイルを読み込めませんでした。") from None
    revision = sha256(json.dumps([result, content], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    lines = content.splitlines(keepends=True)
    if len(lines) >= 3 and lines[0].startswith("# Entity Memory:") and lines[1].startswith("Created:") and not lines[2].strip():
        content = "".join(lines[3:])
    return {**result, "content": content, "revision": revision}


def _check(manager, key, revision):
    state = _detail(manager, key)
    if state["revision"] != revision or state["status"] == "archived":
        raise _error(409, "記憶が更新または統合されました。一覧を更新してください。")
    return state


@router.get("")
def list_entities(room_id: str):
    manager = _manager(room_id)
    rows = [_public(key, meta) for key, meta in manager.get_index(read_only=True)["entities"].items()]
    rows.sort(key=lambda item: item["name"].casefold())
    return {"entities": rows, "candidates": manager.list_merge_candidates_for_review(read_only=True)}


@router.get("/{entity_id}")
def get_entity(room_id: str, entity_id: str):
    return _detail(_manager(room_id), entity_id)


@router.put("/{entity_id}")
def edit_entity(room_id: str, entity_id: str, body: Edit):
    manager = _mutator(room_id)
    if not manager.entities_dir.is_dir():
        raise _error(404, "エンティティが見つかりません。")
    updates = body.model_dump(exclude_none=True, exclude={"content", "revision", "status"})
    if "aliases" in updates:
        if any(len(alias) > 120 for alias in updates["aliases"]):
            raise _error(422, "別名は1件につき120文字以内にしてください。")
        updates["aliases"] = list(dict.fromkeys(alias.strip() for alias in updates["aliases"] if alias.strip()))
    with manager._store_lock():
        state = _check(manager, entity_id, body.revision)
        if body.content is not None and body.content != state["content"]:
            result = manager.save_entry_by_id(entity_id, body.content)
            if result.startswith("Error:"):
                raise _error(409, "記憶を保存できませんでした。")
        if updates:
            manager.update_review_attributes(entity_id, updates)
        desired_status = body.status or state["status"]
        if _detail(manager, entity_id)["status"] != desired_status:
            manager.set_entity_status_by_id(entity_id, desired_status)
        return _detail(manager, entity_id)


@router.post("/merge")
def merge_entity(room_id: str, body: Merge):
    manager = _mutator(room_id)
    if not manager.entities_dir.is_dir():
        raise _error(404, "エンティティが見つかりません。")
    with manager._store_lock():
        _check(manager, body.source_id, body.revision)
        _check(manager, body.target_id, body.target_revision)
        result = manager.merge_entities(body.source_id, body.target_id, body.reason, api_key="")
        if result.startswith("Error:"):
            raise _error(409, "統合できませんでした。対象を確認してください。")
        return _detail(manager, body.target_id)


@router.post("/candidates/{candidate_id}")
def review_candidate(room_id: str, candidate_id: str, body: Review):
    manager = _mutator(room_id)
    if not manager.entities_dir.is_dir():
        raise _error(404, "統合候補が見つかりません。")
    with manager._store_lock():
        rows = manager.list_merge_candidates_for_review(limit=100000, read_only=True)["rows"]
        selected = next((row for row in rows if row["candidate_id"] == candidate_id), None)
        if not selected:
            raise _error(404, "統合候補が見つかりません。")
        _check(manager, selected["merge_source_id"], body.revision)
        _check(manager, selected["merge_target_id"], body.target_revision)
        if body.action == "dismiss":
            success = manager.dismiss_merge_pair(selected["source_entity_id"], selected["target_entity_id"])
        else:
            success = manager.merge_review_candidate(candidate_id, api_key="")["ok"]
        if not success:
            raise _error(409, "候補を処理できませんでした。一覧を更新してください。")
        return {"ok": True}
