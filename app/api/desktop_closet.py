"""独自UI向けの所有者用クローゼットAPI。

旧本体の ``closet_manager`` を正本として使い、独自UIには画面に必要な
項目だけを返す。ユーザー側は共通カタログとルーム個別カタログを分けて
保持し、ルーム設定の ``user_closet_use_common`` をそのまま尊重する。
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
from pathlib import Path
from typing import Any, Literal

import closet_manager
from api.lite_features import _ensure_main_mutation_allowed
from api.lite_item_generation import _resolve_room_image, _validate_profile
from file_lock_utils import locked_file
from src.features.item_manager import ItemManager
import constants
from filelock import FileLock, Timeout
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field


Target = Literal["persona", "user"]
UserScope = Literal["common", "room"]


class ClosetOutfitUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: Target
    note: str = Field(default="", max_length=4000)
    worn_ids: list[str] = Field(default_factory=list, max_length=100)
    revision: str = Field(min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$")
    scope: UserScope | None = None


class ClosetScopeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    use_common: bool
    revision: str = Field(min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$")



class ItemUpdate(BaseModel):
    owner: Literal["user", "persona"]
    revision: str
    operation: Literal["edit", "duplicate", "delete", "transfer", "closet"]
    item_id: str
    name: str = Field(default="", max_length=120)
    category: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=4000)
    taste_profile: dict = Field(default_factory=dict, max_length=64)
    image_path: str | None = None
    remove_image: bool = False
    part: str = "その他"


class ClosetAssetUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: Target
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    operation: Literal["add", "delete", "reference_add", "reference_delete", "mirror"]
    item_id: str = ""
    name: str = Field(default="", max_length=120)
    part: str = "その他"
    description: str = Field(default="", max_length=4000)
    path: str | None = None


def _require_mutation(room_id: str) -> None:
    try:
        _ensure_main_mutation_allowed(room_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


def _inventory(manager):
    rows = {owner: manager.get_inventory(is_user=(owner == "user")) for owner in ("user", "persona")}
    return {"items": rows, "revision": _json_revision(rows)}


def _register_clothing(room_id, user, scope, **fields):
    if user:
        return closet_manager.add_user_closet_item(scope, room_id, **fields)
    return closet_manager.add_closet_item(room_id, **fields)


def _safe_room(room_id: str) -> str:
    try:
        name = closet_manager._safe_room_name(room_id)
        directory = Path(constants.ROOMS_DIR) / name
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError("room missing")
        return name
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail={"code": "room_not_found", "message": "ルームを確認できません。"}) from exc


def _json_revision(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _item_view(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(item.get("id") or ""),
        "name": str(item.get("name") or "名称未設定"),
        "part": str(item.get("part") or "その他"),
        "description": str(item.get("description") or ""),
        "reference_image": str(item.get("reference_image") or ""),
        "tags": list(item.get("tags") or []),
        "source": str(item.get("source") or "generated"),
    }


def _profile_view(profile: dict[str, Any], items: list[dict[str, Any]], scope: str) -> dict[str, Any]:
    current = profile.get("current") if isinstance(profile.get("current"), dict) else {}
    base = profile.get("base") if isinstance(profile.get("base"), dict) else {}
    return {
        "enabled": bool(profile.get("enabled")),
        "scope": scope,
        "base": {
            "description": str(base.get("description") or ""),
            "reference_images": [str(value) for value in base.get("reference_images") or []],
        },
        "current": {
            "note": str(current.get("note") or ""),
            "worn": [str(value) for value in current.get("worn") or []],
            "appearance_image": str(current.get("appearance_image") or ""),
            "appearance_generated_at": str(current.get("appearance_generated_at") or ""),
        },
        "items": [_item_view(item) for item in items],
    }


def _snapshot(room_id: str) -> dict[str, Any]:
    room_id = _safe_room(room_id)
    persona_profile = closet_manager.load_persona_profile(room_id)
    persona_items = closet_manager.list_closet_items(room_id)
    common_profile = closet_manager.load_user_profile_for_scope("common", room_id)
    common_items = closet_manager.list_user_closet_items_for_scope("common", room_id)
    room_profile = closet_manager.load_user_profile_for_scope("room", room_id)
    room_items = closet_manager.list_user_closet_items_for_scope("room", room_id)
    use_common = closet_manager.is_user_closet_common(room_id)
    effective_scope = "common" if use_common else "room"
    effective_profile = common_profile if use_common else room_profile
    effective_items = common_items if use_common else room_items

    persona = _profile_view(persona_profile, persona_items, "room")
    user_common = _profile_view(common_profile, common_items, "common")
    user_room = _profile_view(room_profile, room_items, "room")
    user = _profile_view(effective_profile, effective_items, effective_scope)
    revision = _json_revision({"persona": persona, "user_common": user_common, "user_room": user_room, "use_common": use_common})
    return {
        "room_id": room_id,
        "persona": persona,
        "user": user,
        "user_common": user_common,
        "user_room": user_room,
        "user_scope": effective_scope,
        "user_use_common": use_common,
        "revision": revision,
    }


def _closet_lock() -> FileLock:
    # 共通既定は別ルームの画面からも同じ正本を更新する。
    return FileLock(str(Path(constants.ROOMS_DIR) / ".desktop_closet.lock"), timeout=10)


def _conflict(room_id: str, revision: str) -> None:
    current = _snapshot(room_id)["revision"]
    if current != revision:
        raise HTTPException(status_code=409, detail={
            "code": "closet_conflict",
            "message": "別の画面でクローゼットが更新されています。最新の内容を確認してください。",
            "revision": current,
        })


def _resolve_image(room_id: str, path: str) -> Path:
    """Resolve only room-local or common-user-clothing images."""
    room_id = _safe_room(room_id)
    snapshot = _snapshot(room_id)
    profiles = (snapshot["persona"], snapshot["user_common"], snapshot["user_room"])
    allowed_paths = {profile["current"]["appearance_image"] for profile in profiles}
    for profile in profiles:
        allowed_paths.update(profile["base"]["reference_images"])
        allowed_paths.update(item["reference_image"] for item in profile["items"])
    if path not in allowed_paths:
        raise HTTPException(status_code=404, detail={"code": "closet_image_missing", "message": "クローゼット画像が見つかりません。"})
    raw = Path(path)
    candidates = [raw] if raw.is_absolute() else [Path.cwd() / raw, Path(constants.ROOMS_DIR) / room_id / raw]
    allowed_roots = [
        (Path(constants.ROOMS_DIR) / room_id).resolve(),
        Path(closet_manager.USER_COMMON_DIR).resolve(),
    ]
    rooms_root = Path(constants.ROOMS_DIR).resolve()
    common_mirror = path == snapshot["user_common"]["current"]["appearance_image"]
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        within_allowed_root = any(resolved.is_relative_to(root) for root in allowed_roots)
        if common_mirror and resolved.is_relative_to(rooms_root):
            # 旧本体は共通の姿見も生成を行ったルームの appearance_preview に保存する。
            parts = resolved.relative_to(rooms_root).parts
            within_allowed_root |= len(parts) >= 3 and parts[1] == "appearance_preview"
        if not resolved.is_file() or not within_allowed_root:
            continue
        content_type = mimetypes.guess_type(str(resolved))[0] or ""
        if content_type in {"image/png", "image/jpeg", "image/webp", "image/gif", "image/avif", "image/bmp"}:
            return resolved
    raise HTTPException(status_code=404, detail={"code": "closet_image_missing", "message": "クローゼット画像が見つかりません。"})


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/rooms/{room_id}/closet", dependencies=[Depends(require_owner)])

    @router.get("")
    def read(room_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return _snapshot(room_id)

    @router.put("/outfit")
    def update_outfit(room_id: str, request: ClosetOutfitUpdate, response: Response):
        room_id = _safe_room(room_id)
        try:
            with _closet_lock():
                _conflict(room_id, request.revision)
                worn = [str(value).strip() for value in request.worn_ids if str(value).strip()]
                if request.target == "persona":
                    if not closet_manager.load_persona_profile(room_id).get("enabled"):
                        raise ValueError("このルームのペルソナクローゼットは未設定です。")
                    closet_manager.set_current_outfit(room_id, request.note, worn)
                else:
                    scope = request.scope or ("common" if closet_manager.is_user_closet_common(room_id) else "room")
                    closet_manager.set_user_current_outfit(scope, room_id, request.note, worn)
        except Timeout as exc:
            raise HTTPException(status_code=503, detail={"code": "closet_busy", "message": "クローゼットが別の画面で更新中です。"}) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail={"code": "closet_update_error", "message": str(exc)}) from exc
        response.headers["Cache-Control"] = "no-store"
        return _snapshot(room_id)

    @router.put("/user-scope")
    def update_user_scope(room_id: str, request: ClosetScopeUpdate, response: Response):
        room_id = _safe_room(room_id)
        try:
            with _closet_lock():
                _conflict(room_id, request.revision)
                closet_manager.set_user_closet_common(room_id, request.use_common)
        except Timeout as exc:
            raise HTTPException(status_code=503, detail={"code": "closet_busy", "message": "クローゼットが別の画面で更新中です。"}) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail={"code": "closet_scope_error", "message": str(exc)}) from exc
        response.headers["Cache-Control"] = "no-store"
        return _snapshot(room_id)

    @router.get("/inventory")
    def inventory(room_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        manager = ItemManager(_safe_room(room_id))
        with locked_file(Path(manager.items_dir).resolve() / "inventory"):
            return _inventory(manager)

    @router.post("/inventory")
    def update_inventory(room_id: str, request: ItemUpdate, response: Response):
        room_id = _safe_room(room_id)
        _require_mutation(room_id)
        manager = ItemManager(room_id)
        user = request.owner == "user"
        response.headers["Cache-Control"] = "no-store"
        with locked_file(Path(manager.items_dir).resolve() / "inventory"):
            if _inventory(manager)["revision"] != request.revision:
                raise HTTPException(409, "所持品が更新されました。最新の一覧を確認してください。")
            item = manager.get_item(request.item_id, user)
            if item is None:
                raise HTTPException(404, "アイテムが見つかりません。")
            found = True
            if request.operation in {"edit", "delete", "transfer"} and manager.has_reserved_item(request.item_id):
                raise HTTPException(409, "このアイテムの取り置き結果を確認してから変更してください。")
            if request.operation == "edit":
                if not request.name.strip() or not request.category.strip():
                    raise HTTPException(422, "名前と分類を入力してください。")
                try:
                    photo = _resolve_room_image(room_id, request.image_path)
                except ValueError as exc:
                    raise HTTPException(422, "選択した写真を確認できません。") from exc
                item.update(name=request.name.strip(), category=request.category.strip(), description=request.description)
                if item.get("item_type") == "food" or "taste_profile" in item:
                    try:
                        item["taste_profile"] = _validate_profile(request.taste_profile)
                    except ValueError as exc:
                        raise HTTPException(422, "味覚データを確認できません。") from exc
                try:
                    manager.create_item(item, user, photo, remove_image=request.remove_image, strict_image=True)
                except (ValueError, OSError) as exc:
                    raise HTTPException(422, "写真または所持品を保存できませんでした。") from exc
            elif request.operation == "duplicate":
                found = manager.copy_item(request.item_id, user)
            elif request.operation == "delete":
                found = manager.delete_item(request.item_id, user)
            elif request.operation == "transfer":
                found = manager.transfer_item(request.item_id, user)
            else:
                try:
                    photo = _resolve_room_image(room_id, item.get("image_path"))
                except ValueError:
                    photo = None
                with _closet_lock():
                    _register_clothing(room_id, user, closet_manager._effective_user_scope(room_id),
                                       name=item["name"], part=request.part, description=item.get("description", ""),
                                       reference_image=photo or "", linked_item_id=request.item_id)
            if not found:
                raise HTTPException(409, "操作を完了できませんでした。")
            return _inventory(manager)

    @router.post("/assets")
    def update_assets(room_id: str, request: ClosetAssetUpdate, response: Response):
        room_id = _safe_room(room_id)
        _require_mutation(room_id)
        user = request.target == "user"
        with _closet_lock():
            _conflict(room_id, request.revision)
            scope = closet_manager._effective_user_scope(room_id)
            if request.operation in {"reference_add", "add"}:
                try:
                    photo = _resolve_room_image(room_id, request.path)
                except ValueError as exc:
                    raise HTTPException(422, "画像を確認できません。") from exc
                if request.operation == "add":
                    if not request.name.strip():
                        raise HTTPException(422, "服の名前を入力してください。")
                    _register_clothing(room_id, user, scope, name=request.name, part=request.part,
                                       description=request.description, reference_image=photo or "", source="real")
                elif not photo:
                    raise HTTPException(422, "参照画像を選択してください。")
                elif user:
                    profile = closet_manager.load_user_profile_for_scope(scope, room_id)
                    saved = closet_manager.add_user_reference_image(scope, room_id, photo)
                    base = profile["base"]
                    closet_manager.save_user_profile(scope, room_id, profile["enabled"], base["description"],
                                                     [*base["reference_images"], saved])
                else:
                    profile = closet_manager.load_persona_profile(room_id)
                    saved = closet_manager.add_reference_image(room_id, photo)
                    base = profile["base"]
                    closet_manager.save_persona_profile(room_id, profile["enabled"], base["description"],
                                                       [*base["reference_images"], saved])
            elif request.operation == "delete":
                if user:
                    closet_manager.remove_user_closet_item(scope, room_id, request.item_id)
                else:
                    closet_manager.remove_closet_item(room_id, request.item_id)
            elif request.operation == "reference_delete":
                profile = _snapshot(room_id)[request.target]
                if not request.path or request.path not in profile["base"]["reference_images"]:
                    raise HTTPException(404, "参照画像が見つかりません。")
                if user:
                    closet_manager.remove_user_reference_image(scope, room_id, request.path)
                else:
                    closet_manager.remove_reference_image(room_id, request.path)
            else:
                from ui_handlers import handle_generate_appearance_image
                if not any(isinstance(path, str) for path, _ in
                           handle_generate_appearance_image(request.target, room_id, None, request.description)):
                    raise HTTPException(422, "姿見を生成できませんでした。外見設定と画像生成設定を確認してください。")
        response.headers["Cache-Control"] = "no-store"
        return _snapshot(room_id)

    @router.get("/image")
    def image(room_id: str, path: str = Query(..., min_length=1)):
        return FileResponse(_resolve_image(room_id, path), headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        })

    return router
