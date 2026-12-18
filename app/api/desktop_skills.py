"""所有者向けの手順記憶。旧UIとペルソナと同じファイルを使う。"""
import re
from pathlib import PureWindowsPath
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from filelock import Timeout
from pydantic import BaseModel, Field

from api.lite_features import _ensure_main_mutation_allowed, _require_room
from procedure_memory_manager import ProcedureConflict, ProcedureMemoryManager, procedure_template

Scope = Literal["private", "shared"]


class SkillBody(BaseModel):
    loaded_room_id: str
    body: str = Field(max_length=100000)


class SkillUpdate(SkillBody):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")


def _perform(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ProcedureConflict as exc:
        raise HTTPException(409, {"code":"skill_conflict", "message":str(exc)}) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, "手順が見つかりません。") from exc
    except (OSError, Timeout) as exc:
        raise HTTPException(503, "手順記憶を読み書きできませんでした。") from exc
    except ValueError as exc:
        raise HTTPException(422, "手順のIDと本文を確認してください。") from exc


def _manager(room_id, *, write=False):
    try:
        room = _require_room(room_id)
    except ValueError as exc:
        raise HTTPException(404, "ルームが見つかりません。") from exc
    if room != room_id:
        raise HTTPException(404, "ルームが見つかりません。")
    if write:
        try:
            _ensure_main_mutation_allowed(room)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
    return _perform(ProcedureMemoryManager, room)


def _ref(scope, procedure_id):
    if (not procedure_id or ProcedureMemoryManager._safe_id(procedure_id) != procedure_id
            or PureWindowsPath(procedure_id).is_reserved()):
        raise HTTPException(422, "IDには小文字・数字・アンダースコアなどを使ってください。")
    return f"{scope}:{procedure_id}"


def _metadata_body(body, scope, procedure_id):
    """テンプレートのMetadataを保存先に合わせ、ほかの章は保持する。"""
    parts = re.split(r"(^##\s+[^\r\n]+$)", body.replace("\r\n", "\n"), flags=re.MULTILINE)
    for i in range(1, len(parts), 2):
        if parts[i].strip() == "## Metadata":
            parts[i+1] = re.sub(r"^- procedure_id:[^\n]*", f"- procedure_id: {procedure_id}", parts[i+1], flags=re.MULTILINE)
            parts[i+1] = re.sub(r"^- scope:[^\n]*", f"- scope: {scope}", parts[i+1], flags=re.MULTILINE)
            break
    return "".join(parts)


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-skills", dependencies=[Depends(require_owner)])

    def reply(data, status=200):
        return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})

    @router.get("")
    def list_skills(room_id: str):
        rows = _perform(_manager(room_id).list_procedures)
        return reply({"room_id":room_id, "skills":[
            {key:item[key] for key in ("scope","procedure_id","title")} for item in rows
        ], "template":procedure_template()})

    @router.get("/{scope}/{procedure_id}")
    def read(room_id: str, scope: Scope, procedure_id: str):
        return reply(_perform(_manager(room_id).read_procedure_snapshot, _ref(scope, procedure_id)))

    def save(room_id, scope, procedure_id, request, *, create=False):
        if request.loaded_room_id != room_id:
            raise HTTPException(409, "読込元と保存先のルームが一致しません。")
        _ref(scope, procedure_id)
        manager = _manager(room_id, write=True)
        saved = _perform(manager.save_raw_procedure, procedure_id, _metadata_body(request.body, scope, procedure_id), scope,
                         revision=None if create else request.revision, create_only=create)
        saved.pop("path")
        return reply(saved, 201 if create else 200)

    @router.post("/{scope}/{procedure_id}", status_code=201)
    def create(room_id: str, scope: Scope, procedure_id: str, request: SkillBody):
        return save(room_id, scope, procedure_id, request, create=True)

    @router.put("/{scope}/{procedure_id}")
    def update(room_id: str, scope: Scope, procedure_id: str, request: SkillUpdate):
        return save(room_id, scope, procedure_id, request)

    @router.delete("/{scope}/{procedure_id}")
    def delete(room_id: str, scope: Scope, procedure_id: str, loaded_room_id: str, revision: str):
        if loaded_room_id != room_id:
            raise HTTPException(409, "読込元と削除先のルームが一致しません。")
        ref = _ref(scope, procedure_id)
        _perform(_manager(room_id, write=True).delete_procedure, ref, revision=revision)
        return reply({"room_id":room_id, "scope":scope, "procedure_id":procedure_id})

    return router
