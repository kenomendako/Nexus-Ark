"""独自UIの所有者向けプレイブック・改善提案・ロール管理API（全ルーム共通）。"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from agent_delegation import roles, skill_pack


class PlaybookSave(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=160)
    summary: str = Field(default="", max_length=500)
    apply_kind: Literal["atelier", "research", "keyword", "general"] = "general"
    keywords: list[str] = Field(default_factory=list, max_length=40)
    priority: int = Field(default=50, ge=0, le=999)
    body: str = Field(min_length=1, max_length=20000)


class RoleSave(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=160)
    summary: str = Field(default="", max_length=500)
    workspace_kind: Literal["", "project", "persona", "persona_project_read"] = ""
    permission_tier: Literal["", "read", "write", "full"] = ""
    allow_web_tools: bool = False
    task_kind: str = Field(default="", max_length=80)
    model_hint: Literal["", "fast", "balanced", "deep"] = ""
    expected_output: str = Field(default="", max_length=4000)
    priority: int = Field(default=50, ge=0, le=999)
    body: str = Field(min_length=1, max_length=20000)


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/desktop/delegation-catalog", dependencies=[Depends(require_owner)])

    @router.get("/playbooks")
    def list_playbooks(response: Response):
        response.headers["Cache-Control"] = "no-store"
        return {
            "playbooks": skill_pack.list_playbooks_detailed(),
            "proposals": skill_pack.list_proposals(),
        }

    @router.get("/playbooks/{layer}/{skill_id}")
    def get_playbook(layer: Literal["operator", "user"], skill_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            raw = skill_pack.read_playbook_source(skill_id, layer)
            parsed = skill_pack.parse_playbook(raw)
        except FileNotFoundError as exc:
            raise HTTPException(404, "プレイブックが見つかりません。") from exc
        except Exception as exc:
            raise HTTPException(422, f"プレイブックを読み込めませんでした: {exc}") from exc
        return {"layer": layer, "raw": raw, **parsed}

    @router.put("/playbooks/{skill_id}")
    def save_playbook(skill_id: str, body: PlaybookSave, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            content = skill_pack.compose_playbook(
                skill_id=skill_id,
                title=body.title,
                summary=body.summary,
                apply_kind=body.apply_kind,
                keywords=body.keywords,
                priority=body.priority,
                body=body.body,
            )
            ok, msg = skill_pack.validate_playbook_content(content)
            if not ok:
                raise HTTPException(422, msg or "プレイブックの形式が正しくありません。")
            result = skill_pack.save_user_playbook(skill_id, content)
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(503, f"プレイブックを保存できませんでした: {exc}") from exc
        return {
            **result,
            "playbooks": skill_pack.list_playbooks_detailed(),
            "proposals": skill_pack.list_proposals(),
        }

    @router.delete("/playbooks/{skill_id}")
    def delete_playbook(skill_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            result = skill_pack.delete_user_playbook(skill_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, "ユーザー層のプレイブックが見つかりません。") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {
            **result,
            "playbooks": skill_pack.list_playbooks_detailed(),
            "proposals": skill_pack.list_proposals(),
        }

    @router.get("/playbook-proposals/{proposal_id}")
    def get_proposal(proposal_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            raw = skill_pack.read_proposal(proposal_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, "改善提案が見つかりません。") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"id": proposal_id, "raw": raw}

    @router.post("/playbook-proposals/{proposal_id}/adopt")
    def adopt_proposal(proposal_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            result = skill_pack.adopt_proposal(proposal_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, "改善提案が見つかりません。") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {
            **result,
            "playbooks": skill_pack.list_playbooks_detailed(),
            "proposals": skill_pack.list_proposals(),
        }

    @router.post("/playbook-proposals/{proposal_id}/discard")
    def discard_proposal(proposal_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            result = skill_pack.discard_proposal(proposal_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, "改善提案が見つかりません。") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {
            **result,
            "playbooks": skill_pack.list_playbooks_detailed(),
            "proposals": skill_pack.list_proposals(),
        }

    @router.get("/roles")
    def list_roles(response: Response):
        response.headers["Cache-Control"] = "no-store"
        return {"roles": roles.list_roles_detailed()}

    @router.get("/roles/{layer}/{role_id}")
    def get_role(layer: Literal["operator", "user"], role_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            raw = roles.read_role_source(role_id, layer)
            parsed = roles.parse_role(raw)
        except FileNotFoundError as exc:
            raise HTTPException(404, "ロールが見つかりません。") from exc
        except Exception as exc:
            raise HTTPException(422, f"ロールを読み込めませんでした: {exc}") from exc
        return {"layer": layer, "raw": raw, **parsed}

    @router.put("/roles/{role_id}")
    def save_role(role_id: str, body: RoleSave, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            content = roles.compose_role(
                role_id=role_id,
                title=body.title,
                summary=body.summary,
                workspace_kind=body.workspace_kind,
                permission_tier=body.permission_tier,
                allow_web_tools=body.allow_web_tools,
                task_kind=body.task_kind,
                expected_output=body.expected_output,
                priority=body.priority,
                body=body.body,
                model_hint=body.model_hint,
            )
            ok, msg = roles.validate_role_content(content)
            if not ok:
                raise HTTPException(422, msg or "ロールの形式が正しくありません。")
            result = roles.save_user_role(role_id, content)
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(503, f"ロールを保存できませんでした: {exc}") from exc
        return {**result, "roles": roles.list_roles_detailed()}

    @router.delete("/roles/{role_id}")
    def delete_role(role_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            result = roles.delete_user_role(role_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, "ユーザー層のロールが見つかりません。") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {**result, "roles": roles.list_roles_detailed()}

    return router
