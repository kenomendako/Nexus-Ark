"""独自UIの所有者向け委任タスク表示と操作・調査結果の取り込み。"""
import math

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from agent_delegation import manager
from api.desktop_autonomy import _room
from tools.agent_delegation_tools import _locate_task_report, share_research_result
from ui_handlers.delegation import (
    _agent_delegation_progress_label,
    _agent_delegation_status_reason,
    _load_agent_delegation_tasks,
    _task_summary_excerpt,
    load_agent_delegation_task_log,
)


class SteerRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)


def _summary(task):
    return {
        "id": task["id"],
        "description": _task_summary_excerpt({**task, "summary": task.get("task_description")}),
        "status": task.get("status"),
        "status_label": _agent_delegation_status_reason(task),
        "created_at": task.get("created_at"),
    }


def _find_task(room, task_id):
    for task in _load_agent_delegation_tasks():
        if task.get("room_name") == room and task.get("id") == task_id:
            return task
    raise HTTPException(404, "このルームの委任タスクが見つかりません。")


def _completed_research(task):
    return task.get("status") == "done" and (
        task.get("task_kind") == "deep_research" or task.get("triggered_by") == "research_subscription"
    )


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-delegation", dependencies=[Depends(require_owner)])

    @router.get("")
    def list_tasks(room_id: str):
        room = _room(room_id)
        return {"room_id": room, "tasks": [
            _summary(task) for task in _load_agent_delegation_tasks()
            if task.get("room_name") == room and task.get("id")
        ]}

    @router.delete("/finished")
    def clear_finished(room_id: str):
        room = _room(room_id, write=True)
        deleted = 0
        for task in _load_agent_delegation_tasks():
            if task.get("room_name") != room or not task.get("id"):
                continue
            if task.get("status") in {"pending", "queued", "running"}:
                continue
            try:
                manager.delete_task(task["id"])
                deleted += 1
            except RuntimeError:
                continue
            except Exception:
                continue
        return {
            "room_id": room,
            "deleted_count": deleted,
            "tasks": [
                _summary(task) for task in _load_agent_delegation_tasks()
                if task.get("room_name") == room and task.get("id")
            ],
        }

    @router.get("/{task_id}")
    def detail(room_id: str, task_id: str):
        room = _room(room_id)
        task = _find_task(room, task_id)
        metadata = task.get("metadata") or {}
        cost = metadata.get("total_cost_usd")
        if type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0:
            cost = None
        report = _locate_task_report(task)[1] if _completed_research(task) else ""
        status = str(task.get("status") or "")
        is_active = status in {"pending", "queued", "running"}
        return {
            "room_id": room,
            **_summary(task),
            "permission_tier": task.get("permission_tier") or "",
            "workspace_kind": task.get("workspace_kind") or "project",
            "role": task.get("role") or "",
            "task_kind": task.get("task_kind") or "",
            "can_steer": status == "running",
            "can_cancel": is_active,
            "can_resume": status in manager.RESUMABLE_TASK_STATUSES,
            "can_delete": not is_active,
            "progress": _agent_delegation_progress_label(task),
            "log": load_agent_delegation_task_log(task_id, task=task),
            "result": task.get("summary") or "",
            "report": report,
            "approximate_cost_usd": cost,
            "can_import": bool(report),
            "imported": bool((metadata.get("shared_results") or {}).get("research_notes")),
        }

    @router.post("/{task_id}/steer")
    def steer(room_id: str, task_id: str, body: SteerRequest):
        room = _room(room_id, write=True)
        _find_task(room, task_id)
        try:
            result = manager.steer_task(task_id, body.instruction)
            return {"room_id": room, "task_id": task_id, **result}
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/{task_id}/cancel")
    def cancel(room_id: str, task_id: str):
        room = _room(room_id, write=True)
        _find_task(room, task_id)
        try:
            task = manager.cancel_task(task_id, reason="cancelled by user")
            return {"room_id": room, "task": _summary(task)}
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/{task_id}/resume", status_code=201)
    def resume(room_id: str, task_id: str):
        room = _room(room_id, write=True)
        _find_task(room, task_id)
        try:
            new_task = manager.resume_task(task_id)
            return {
                "room_id": room,
                "new_task_id": new_task["id"],
                "tasks": [
                    _summary(task) for task in _load_agent_delegation_tasks()
                    if task.get("room_name") == room and task.get("id")
                ],
            }
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.delete("/{task_id}")
    def delete(room_id: str, task_id: str):
        room = _room(room_id, write=True)
        _find_task(room, task_id)
        try:
            manager.delete_task(task_id)
            return {
                "room_id": room,
                "tasks": [
                    _summary(task) for task in _load_agent_delegation_tasks()
                    if task.get("room_name") == room and task.get("id")
                ],
            }
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/{task_id}/research-notes")
    def import_research_notes(room_id: str, task_id: str):
        room = _room(room_id, write=True)
        task = _find_task(room, task_id)
        if not _completed_research(task):
            raise HTTPException(409, "調査が完了してから取り込めます。")
        result = share_research_result.invoke({"room_name": room, "task_id": task_id})
        if result.startswith("【リサーチ結果を研究ノートへ取り込みました】"):
            return {"room_id": room, "task_id": task_id, "message": "研究ノートへ取り込みました。"}
        if result.startswith("【すでに共有済みです】"):
            return {"room_id": room, "task_id": task_id, "message": "研究ノートへ取り込み済みです。"}
        if result.startswith("【共有できません】"):
            raise HTTPException(409, "取り込める調査レポートが見つかりません。")
        raise HTTPException(503, "研究ノートへの取り込みを確認できませんでした。")

    return router
