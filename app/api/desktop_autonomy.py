"""所有者向けの自律行動設定とウォッチリスト操作。"""
from pathlib import Path
import logging
import re
from threading import Lock
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import config_manager
import constants
import project_read_policy as project_read
from settings_snapshot import SettingsConflictError, value_revision
import room_manager
from tools import path_policy
import watchlist_checks
from api.lite_features import _ensure_main_mutation_allowed, _require_room
from file_lock_utils import locked_file
from watchlist_manager import WatchlistManager


logger = logging.getLogger(__name__)
_manual_check = Lock()


class Guideline(BaseModel):
    body: str = Field(max_length=20000)


class ProjectRead(BaseModel):
    autonomous: bool
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")


class ProjectExplorerUpdate(BaseModel):
    root_path: str = Field(default="", max_length=2000)
    exclude_dirs: list[str] = Field(default_factory=list, max_length=100)
    exclude_files: list[str] = Field(default_factory=list, max_length=100)
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")


def _project_read_snapshot(room):
    try:
        explorer, permissions = project_read.settings(room)
        record = project_read.room_record(room)
        revision = value_revision(record, project_read.KEY)
        explorer_revision = value_revision(record, "project_explorer")
        return {
            "room_id": room,
            "root": explorer.get("root_path") or "",
            "exclude_dirs": list(explorer.get("exclude_dirs") or []),
            "exclude_files": list(explorer.get("exclude_files") or []),
            "revision": revision,
            "explorer_revision": explorer_revision,
            **permissions,
        }
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "プロジェクトの読み取り設定を確認できませんでした。") from exc


class Schedule(BaseModel):
    interval: Literal["manual", "daily", "hourly_1", "hourly_3", "hourly_6", "hourly_12"]
    daily_time: str = Field(default="09:00", pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")


    def stored_interval(self):
        return f"daily_{self.daily_time}" if self.interval == "daily" else self.interval


class Entry(Schedule):
    url: str = Field(max_length=4096)
    name: str = Field(default="", max_length=250)


class Group(Schedule):
    name: str = Field(min_length=1, max_length=250)
    description: str = Field(default="", max_length=4000)


class Membership(BaseModel):
    group_id: str | None


class WatchlistSettingsUpdate(BaseModel):
    notify_on_change: bool
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")


class EntryEnabled(BaseModel):
    enabled: bool


class WatchlistAiRequest(BaseModel):
    genre: str = Field(min_length=1, max_length=120)


class WatchlistBulkItem(BaseModel):
    url: str = Field(max_length=4096)
    name: str = Field(default="", max_length=250)


class WatchlistBulkAdd(Schedule):
    items: list[WatchlistBulkItem] = Field(min_length=1, max_length=20)
    group_id: str | None = None


def _room(room_id, *, write=False):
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


def _guideline(room):
    settings = config_manager.get_effective_settings(room).get("autonomous_settings") or {}
    return {"room_id": room, "body": settings.get("autonomous_guidelines") or ""}


def _entries(room, manager):
    with locked_file(manager.watchlist_path):
        entries = manager.get_entries()
        groups = manager.get_groups()
    effective_watch = (config_manager.get_effective_settings(room).get("watchlist_settings") or {})
    try:
        notify_revision = value_revision(project_read.room_record(room), "watchlist_settings")
    except (OSError, ValueError):
        notify_revision = value_revision({}, "watchlist_settings")
    return {
        "room_id": room,
        "notify_on_change": bool(effective_watch.get("notify_on_change", True)),
        "notify_revision": notify_revision,
        "entries": [
            {key: item.get(key) for key in ("id", "url", "name", "check_interval", "last_checked", "enabled", "group_id")}
            for item in entries
        ],
        "groups": [
            {key: group.get(key) for key in ("id", "name", "description", "check_interval")}
            for group in groups
        ],
    }


def _parse_ai_search_candidates(results_text: str) -> list[dict[str, str]]:
    parsed: list[dict[str, str]] = []
    seen: set[str] = set()
    for match in re.finditer(r"\[([^\]]+)\]\((https?://[^\)]+)\)", results_text or ""):
        title, url = match.group(1).strip(), match.group(2).strip()
        parsed_url = urlsplit(url)
        if parsed_url.scheme in {"http", "https"} and parsed_url.hostname and url not in seen:
            seen.add(url)
            parsed.append({"title": title or parsed_url.netloc, "url": url})
    if not parsed:
        for url in re.findall(r"https?://[^\s\)\]<>\"]+", results_text or ""):
            url = url.rstrip(".,;:!?")
            parsed_url = urlsplit(url)
            if parsed_url.scheme in {"http", "https"} and parsed_url.hostname and url not in seen:
                seen.add(url)
                parsed.append({"title": parsed_url.netloc, "url": url})
    return parsed[:10]


def _require_group(manager, group_id):
    if not any(group["id"] == group_id for group in manager.get_groups()):
        raise HTTPException(404, "グループが見つかりません。")


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-autonomy", dependencies=[Depends(require_owner)])

    @router.get("/guidelines")
    def guidelines(room_id: str):
        return _guideline(_room(room_id))

    @router.put("/guidelines")
    def save_guidelines(room_id: str, request: Guideline):
        room = _room(room_id, write=True)
        if not room_manager.update_room_override_nested(
            room, "autonomous_settings", {"autonomous_guidelines": request.body.strip()}
        ):
            raise HTTPException(409, "指針を保存できませんでした。")
        return _guideline(room)

    @router.get("/project-read")
    def get_project_read(room_id: str):
        return _project_read_snapshot(_room(room_id))

    @router.put("/project-read")
    def save_project_read(room_id: str, request: ProjectRead):
        room = _room(room_id, write=True)
        if request.autonomous and not _project_read_snapshot(room)["root"].strip():
            raise HTTPException(422, "探索先フォルダーを設定してください。")
        try:
            if not room_manager.update_room_override_nested(
                room, project_read.KEY, request.model_dump(exclude={"revision"}),
                expected_value_hashes={project_read.KEY: request.revision},
            ):
                raise HTTPException(503, "読み取り設定を保存できませんでした。")
        except SettingsConflictError as exc:
            raise HTTPException(409, "別の画面で設定が変更されました。") from exc
        return _project_read_snapshot(room)

    @router.put("/project-explorer")
    def save_project_explorer(room_id: str, request: ProjectExplorerUpdate):
        room = _room(room_id, write=True)
        raw_root = request.root_path.strip()
        normalized_root = ""
        if raw_root:
            try:
                resolved = path_policy.resolve_project_path(raw_root)
            except Exception as exc:
                raise HTTPException(422, "探索先フォルダーのパスを確認してください。") from exc
            if not resolved.exists() or not resolved.is_dir():
                raise HTTPException(422, "指定された探索先フォルダーが見つかりません。")
            rooms_root = Path(constants.ROOMS_DIR).resolve()
            if path_policy.is_within_root(resolved, rooms_root):
                own_dir = (rooms_root / room).resolve()
                if resolved != own_dir and not path_policy.is_within_root(resolved, own_dir):
                    raise HTTPException(422, "他ルームのディレクトリは探索先に指定できません。")
            normalized_root = str(resolved)
        payload = {
            "root_path": normalized_root,
            "exclude_dirs": path_policy.normalize_exclude_list(request.exclude_dirs),
            "exclude_files": path_policy.normalize_exclude_list(request.exclude_files),
        }
        try:
            if not room_manager.update_room_override_nested(
                room, "project_explorer", payload,
                expected_value_hashes={"project_explorer": request.revision},
            ):
                raise HTTPException(503, "探索先設定を保存できませんでした。")
        except SettingsConflictError as exc:
            raise HTTPException(409, "別の画面で探索先設定が変更されました。") from exc
        return _project_read_snapshot(room)

    @router.get("/watchlist")
    def list_entries(room_id: str):
        room = _room(room_id)
        return _entries(room, WatchlistManager(room))

    def save_entry(room, manager, request, entry_id=None):
        url = request.url.strip()
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError
        except ValueError as exc:
            raise HTTPException(422, "HTTPまたはHTTPSのURLを入力してください。") from exc
        interval = request.stored_interval()
        name = request.name.strip() or parsed.netloc + parsed.path[:30]
        with locked_file(manager.watchlist_path):
            entries = manager.get_entries()
            if any(row["url"] == url and row["id"] != entry_id for row in entries):
                raise HTTPException(409, "このURLは登録済みです。")
            if entry_id is None:
                manager.add_entry(url, name, interval)
            else:
                entry = next((row for row in entries if row["id"] == entry_id), None)
                if entry is None:
                    raise HTTPException(404, "登録が見つかりません。")
                updates = {"url": url, "name": name, "check_interval": interval}
                if url != entry["url"]:
                    updates["last_checked"] = None
                manager.update_entry(entry_id, **updates)
        return _entries(room, manager)

    @router.post("/watchlist")
    def add_entry(room_id: str, request: Entry):
        room = _room(room_id, write=True)
        return save_entry(room, WatchlistManager(room), request)

    @router.put("/watchlist/{entry_id}")
    def update_entry(room_id: str, entry_id: str, request: Entry):
        room = _room(room_id, write=True)
        return save_entry(room, WatchlistManager(room), request, entry_id)

    @router.delete("/watchlist/{entry_id}")
    def delete_entry(room_id: str, entry_id: str):
        room = _room(room_id, write=True)
        manager = WatchlistManager(room)
        with locked_file(manager.watchlist_path):
            if not any(row["id"] == entry_id for row in manager.get_entries()) or not manager.remove_entry(entry_id):
                raise HTTPException(404, "登録が見つかりません。")
        return _entries(room, manager)

    @router.post("/watchlist-groups", status_code=201)
    def create_group(room_id: str, request: Group):
        room = _room(room_id, write=True)
        manager = WatchlistManager(room)
        name = request.name.strip()
        if not name:
            raise HTTPException(422, "グループ名を入力してください。")
        with locked_file(manager.watchlist_path):
            if manager.get_group_by_name(name):
                raise HTTPException(409, "同じ名前のグループが登録済みです。")
            manager.add_group(name, request.description.strip(), request.stored_interval())
            return _entries(room, manager)

    @router.put("/watchlist-groups/{group_id}/schedule")
    def update_group_schedule(room_id: str, group_id: str, request: Schedule):
        room = _room(room_id, write=True)
        manager = WatchlistManager(room)
        with locked_file(manager.watchlist_path):
            _require_group(manager, group_id)
            _, count = manager.update_group_interval(group_id, request.stored_interval())
            return {**_entries(room, manager), "updated_count": count}

    @router.delete("/watchlist-groups/{group_id}")
    def delete_group(room_id: str, group_id: str, expected_count: int):
        room = _room(room_id, write=True)
        manager = WatchlistManager(room)
        with locked_file(manager.watchlist_path):
            _require_group(manager, group_id)
            if len(manager.get_entries_by_group(group_id)) != expected_count:
                raise HTTPException(409, "所属URLの件数が変わりました。一覧を更新して確認し直してください。")
            manager.remove_group(group_id)
            return _entries(room, manager)

    @router.put("/watchlist/{entry_id}/group")
    def move_entry(room_id: str, entry_id: str, request: Membership):
        room = _room(room_id, write=True)
        manager = WatchlistManager(room)
        with locked_file(manager.watchlist_path):
            if request.group_id is not None:
                _require_group(manager, request.group_id)
            if not any(row["id"] == entry_id for row in manager.get_entries()):
                raise HTTPException(404, "登録が見つかりません。")
            manager.move_entry_to_group(entry_id, request.group_id)
            return _entries(room, manager)

    @router.post("/watchlist-check")
    def check_watchlist(room_id: str):
        room = _room(room_id, write=True)
        if not _manual_check.acquire(blocking=False):
            raise HTTPException(409, "手動チェックを実行中です。")
        try:
            result = watchlist_checks.check_all(room)
            return {**_entries(room, WatchlistManager(room)), **result, "message": watchlist_checks.result_message(result)}
        except Exception as exc:
            logger.warning("Manual watchlist check failed", exc_info=True)
            raise HTTPException(502, "手動チェックに失敗しました。") from exc
        finally:
            _manual_check.release()

    @router.put("/watchlist-settings")
    def update_watchlist_settings(room_id: str, request: WatchlistSettingsUpdate):
        room = _room(room_id, write=True)
        try:
            if not room_manager.update_room_override_nested(
                room,
                "watchlist_settings",
                {"notify_on_change": request.notify_on_change},
                expected_value_hashes={"watchlist_settings": request.revision},
            ):
                raise HTTPException(503, "通知設定を保存できませんでした。")
        except SettingsConflictError as exc:
            raise HTTPException(409, "別の画面で通知設定が変更されました。一覧を更新してください。") from exc
        return _entries(room, WatchlistManager(room))

    @router.put("/watchlist/{entry_id}/enabled")
    def toggle_entry_enabled(room_id: str, entry_id: str, request: EntryEnabled):
        room = _room(room_id, write=True)
        manager = WatchlistManager(room)
        with locked_file(manager.watchlist_path):
            if not any(row["id"] == entry_id for row in manager.get_entries()):
                raise HTTPException(404, "登録が見つかりません。")
            manager.update_entry(entry_id, enabled=request.enabled)
            return _entries(room, manager)

    @router.post("/watchlist-ai-candidates")
    def generate_ai_candidates(room_id: str, request: WatchlistAiRequest):
        room = _room(room_id)
        genre = request.genre.strip()
        if not genre:
            raise HTTPException(422, "ジャンルを入力してください。")
        from tools.web_tools import _search_with_ddg, _search_with_google, _search_with_tavily

        query = f"{genre} おすすめサイト ブログ ニュース"
        candidates: list[dict[str, str]] = []
        if getattr(config_manager, "TAVILY_API_KEY", None):
            try:
                res = _search_with_tavily(query)
                if res and not str(res).startswith("["):
                    candidates = _parse_ai_search_candidates(str(res))
            except Exception:
                logger.warning("Tavily candidate search failed", exc_info=True)
        if not candidates:
            try:
                res = _search_with_ddg(query)
                if res:
                    candidates = _parse_ai_search_candidates(str(res))
            except Exception:
                logger.warning("DuckDuckGo candidate search failed", exc_info=True)
        if not candidates and config_manager.get_latest_api_key_name_from_config():
            try:
                res = _search_with_google(query)
                if res:
                    candidates = _parse_ai_search_candidates(str(res))
            except Exception:
                logger.warning("Google candidate search failed", exc_info=True)
        existing_urls = {row.get("url") for row in WatchlistManager(room).get_entries()}
        return {
            "room_id": room,
            "genre": genre,
            "candidates": [
                {**item, "already_registered": item["url"] in existing_urls}
                for item in candidates
            ],
        }

    @router.post("/watchlist-ai-bulk")
    def add_ai_candidates_bulk(room_id: str, request: WatchlistBulkAdd):
        room = _room(room_id, write=True)
        manager = WatchlistManager(room)
        interval = request.stored_interval()
        added = 0
        skipped = 0
        with locked_file(manager.watchlist_path):
            if request.group_id is not None:
                _require_group(manager, request.group_id)
            existing_urls = {row.get("url") for row in manager.get_entries()}
            for item in request.items:
                url = item.url.strip()
                parsed = urlsplit(url)
                if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
                    skipped += 1
                    continue
                if url in existing_urls:
                    skipped += 1
                    continue
                name = item.name.strip() or parsed.netloc + parsed.path[:30]
                created = manager.add_entry(url, name, interval)
                if created and request.group_id:
                    manager.move_entry_to_group(created["id"], request.group_id)
                existing_urls.add(url)
                added += 1
        return {**_entries(room, manager), "added_count": added, "skipped_count": skipped}

    return router
