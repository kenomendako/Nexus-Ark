"""所有者向けの独自UIから共有の Twitter 下書き・設定を操作する。"""
from __future__ import annotations

import hashlib
from io import BytesIO
import json
import logging
import os
from pathlib import Path
from threading import Lock
import re
import tempfile
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

import filetype
from fastapi import APIRouter, File, HTTPException, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from filelock import Timeout
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, SecretStr

import room_manager
import twitter_activity_logger
from api import service
from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root, within
from api.schemas import TwitterDraftActionRequest
from file_lock_utils import _atomic_json_write
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision


logger = logging.getLogger(__name__)
_connection_lock = Lock()
_SETTINGS_DEFAULTS = {
    "enabled": False,
    "posting_summary": "",
    "posting_guidelines": "",
    "auto_post": False,
    "notify_on_approval_request": False,
    "is_premium": False,
    "enable_privacy_filter": True,
    "fetch_thread_enabled": False,
    "thread_fetch_count": 3,
}
_MAX_IMAGE_BYTES = 5 * 1024 * 1024
_IMAGE_EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}
_X_HOSTS = {"x.com", "www.x.com", "mobile.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"}


class _PrivateRoute(APIRoute):
    """入力値を検証エラーに含めず、所有者向けレスポンスをキャッシュさせない。"""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def private(request):
            try:
                response = await handle(request)
            except RequestValidationError:
                raise HTTPException(422, "入力内容を確認してください。") from None
            except RecordNotesError as exc:
                raise HTTPException(exc.status_code, str(exc)) from None
            except (SettingsConflictError, Timeout):
                raise HTTPException(409, "設定または下書きが変更されました。読み直してください。") from None
            except OSError:
                logger.warning("Twitter 独自UIのファイル操作に失敗しました。")
                raise HTTPException(503, "Twitter のデータを読み込み、または保存できませんでした。") from None
            response.headers["Cache-Control"] = "no-store"
            return response

        return private


router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-twitter", route_class=_PrivateRoute)


class CredentialsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: SecretStr | None = Field(default=None, max_length=2048)
    api_secret: SecretStr | None = Field(default=None, max_length=2048)
    access_token: SecretStr | None = Field(default=None, max_length=2048)
    access_token_secret: SecretStr | None = Field(default=None, max_length=2048)


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    auth_mode: Literal["api", "browser"] | None = None
    posting_summary: str | None = Field(default=None, max_length=20000)
    posting_guidelines: str | None = Field(default=None, max_length=20000)
    auto_post: bool | None = None
    notify_on_approval_request: bool | None = None
    is_premium: bool | None = None
    enable_privacy_filter: bool | None = None
    fetch_thread_enabled: bool | None = None
    thread_fetch_count: int | None = Field(default=None, ge=1, le=100)
    credentials: CredentialsUpdate | None = None


class ConnectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["check", "login", "import_cookies", "clear_cookies"]
    cookies_json: SecretStr | None = Field(default=None, max_length=100_000)


class DraftCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=25000)
    reply_to_url: str | None = Field(default=None, max_length=2048)


class DraftRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_revision: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class DraftUpdate(DraftRevision):
    content: str | None = Field(default=None, min_length=1, max_length=25000)
    reply_to_url: str | None = Field(default=None, max_length=2048)


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _read_room(room_id):
    root = room_root(room_id)
    path = within(root, root / "room_config.json")
    try:
        data = read_settings_json(path)
    except FileNotFoundError:
        raise HTTPException(404, "指定されたルームの設定が見つかりません。") from None
    except ValueError:
        raise HTTPException(503, "指定されたルームの設定を読み込めませんでした。") from None
    overrides = _mapping(data.get("override_settings"))
    return root, data, overrides


def _settings(data, overrides):
    return _mapping(overrides.get("twitter_settings", data.get("twitter_settings")))


def _mode(settings):
    if settings.get("auth_mode") in ("api", "browser"):
        return settings["auth_mode"]
    return "api" if settings.get("use_api") else "browser"


def _edit_allowed(room_id):
    try:
        _ensure_main_mutation_allowed(room_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


def _cookie_paths(room_id):
    import twitter_manager as backend

    root = Path(backend.TWITTER_DATA_DIR)
    path = within(root, root / room_id / "cookies.json")
    return path, Path(backend.COOKIES_FILE)


def _read_cookies(path):
    try:
        with path.open(encoding="utf-8") as f:
            cookies = json.load(f)
        return cookies if isinstance(cookies, list) else []
    except (OSError, ValueError):
        return []


def _session_registered(room_id):
    path, legacy = _cookie_paths(room_id)
    return any(
        isinstance(cookie, dict) and cookie.get("name") == "auth_token" and bool(cookie.get("value"))
        for cookie in _read_cookies(path if path.exists() else legacy)
    )


def _credential_values(settings):
    stored = _mapping(settings.get("api_config"))
    return {key: stored.get(key) if isinstance(stored.get(key), str) else ""
            for key in CredentialsUpdate.model_fields}


def _settings_response(room_id, settings):
    public_settings = {}
    for key, default in _SETTINGS_DEFAULTS.items():
        value = settings.get(key)
        public_settings[key] = value if type(value) is type(default) else default
    return {
        **public_settings,
        "auth_mode": _mode(settings),
        "credentials": {key: {"registered": bool(value.strip())}
                        for key, value in _credential_values(settings).items()},
        "session_registered": _session_registered(room_id),
    }


@router.get("/settings")
def get_settings(room_id: str):
    _, data, overrides = _read_room(room_id)
    return _settings_response(room_id, _settings(data, overrides))


@router.put("/settings")
def save_settings(room_id: str, payload: SettingsUpdate):
    _, data, overrides = _read_room(room_id)
    _edit_allowed(room_id)
    settings = _settings(data, overrides)
    updates = payload.model_dump(exclude_unset=True, exclude_none=True, exclude={"credentials"})
    if "auth_mode" in updates:
        updates["use_api"] = updates["auth_mode"] == "api"
    if payload.credentials and payload.credentials.model_fields_set:
        credential_updates = {}
        for key, value in payload.credentials.model_dump(exclude_unset=True).items():
            raw = value.get_secret_value().strip() if value is not None else ""
            if value is not None and not raw:
                raise HTTPException(422, "空の認証情報は保存できません。削除を選んでください。")
            credential_updates[key] = raw
        updates["api_config"] = {**_mapping(settings.get("api_config")), **credential_updates}
    if updates:
        merged = {**settings, **updates}
        ok = room_manager.update_room_override_key(
            room_id, "twitter_settings", merged,
            expected_value_hashes={"twitter_settings": value_revision(overrides, "twitter_settings")},
        )
        if not ok:
            raise HTTPException(503, "Twitter 設定を保存できませんでした。")
    return get_settings(room_id)


def _import_browser_cookies(payload, path):
    try:
        cookies = json.loads(payload.cookies_json.get_secret_value()) if payload.cookies_json else None
    except ValueError:
        cookies = None
    if not isinstance(cookies, list):
        raise HTTPException(422, "Cookie を JSON の配列で入力してください。")
    cookies = [
        item for item in cookies if isinstance(item, dict)
        and isinstance(item.get("domain"), str)
        and item["domain"].lower().lstrip(".") in _X_HOSTS
        and isinstance(item.get("name"), str) and isinstance(item.get("value"), str)
    ]
    if not any(item["name"] == "auth_token" and item["value"] for item in cookies):
        raise HTTPException(422, "X のログイン Cookie が含まれていません。")
    _atomic_json_write(str(path), cookies)


@router.post("/connection")
def connection(room_id: str, payload: ConnectionRequest):
    _, data, overrides = _read_room(room_id)
    _edit_allowed(room_id)
    if not _connection_lock.acquire(blocking=False):
        raise HTTPException(409, "別の接続操作が進行中です。完了後にやり直してください。")
    try:
        return _change_connection(room_id, payload, _settings(data, overrides))
    finally:
        _connection_lock.release()


def _change_connection(room_id, payload, settings):
    action = payload.action
    authenticated = None
    if action == "check" and _mode(settings) == "api":
        from twitter_api import TwitterAPI

        values = _credential_values(settings)
        authenticated = all(values.values()) and _check_call(lambda: TwitterAPI(
            consumer_key=values["api_key"], consumer_secret=values["api_secret"],
            access_token=values["access_token"], access_token_secret=values["access_token_secret"],
        ).test_connection())
    else:
        from twitter_manager import twitter_manager

        path, _ = _cookie_paths(room_id)
        if action == "import_cookies":
            _import_browser_cookies(payload, path)
        elif action == "clear_cookies":
            # 空配列を置いて旧共通 Cookie からの再コピーを防ぐ。
            _atomic_json_write(str(path), [])
            authenticated = False
        elif action == "login":
            if _mode(settings) != "browser":
                raise HTTPException(409, "Browser 認証を保存してからログインを開始してください。")
            authenticated = _check_call(lambda: twitter_manager.start_login(room_id))
            if authenticated:
                authenticated = _check_call(lambda: twitter_manager.is_logged_in(room_id))
        else:
            authenticated = _session_registered(room_id) and _check_call(
                lambda: twitter_manager.is_logged_in(room_id)
            )
    return {"authenticated": authenticated, "session_registered": _session_registered(room_id)}


def _check_call(callback):
    try:
        return bool(callback())
    except Exception:
        logger.warning("Twitter の接続確認に失敗しました。")
        return False


def _reply_target(value):
    raw = str(value or "").strip()
    if not raw:
        return None, None
    try:
        url = urlsplit(raw)
        match = re.fullmatch(r"/(?:[A-Za-z0-9_]+(?:/web)?)/status(?:es)?/(\d{1,30})/?", url.path)
        if url.scheme == "https" and url.netloc.lower() in _X_HOSTS and match:
            tweet_id = match[1]
            return f"https://x.com/i/status/{tweet_id}", tweet_id
    except ValueError:
        pass
    raise HTTPException(422, "返信先には X の投稿 URL を入力してください。")


def _public_url(value):
    try:
        url = urlsplit(str(value or ""))
        if url.scheme == "https" and url.netloc.lower() in _X_HOSTS:
            return url._replace(query="", fragment="").geturl()
    except ValueError:
        pass
    return None


def _draft_by_id(manager, room_id, draft_id):
    try:
        return service._find_room_twitter_draft(manager, room_id, draft_id)
    except ValueError:
        raise HTTPException(404, "下書きが見つかりません。") from None


def _attachments(draft):
    for stored in draft.get("media_paths") or []:
        if isinstance(stored, str) and stored:
            yield hashlib.sha256(stored.encode()).hexdigest(), stored


def _owned_attachments(room):
    return within(room, room / "twitter_attachments")


def _attachment_path(room, stored):
    resolved = Path(stored).resolve()
    gradio_temp = Path(os.environ.get("GRADIO_TEMP_DIR") or Path(tempfile.gettempdir()) / "gradio").resolve()
    if not any(resolved.is_relative_to(base) for base in (room.resolve(), gradio_temp)):
        return None
    if not resolved.is_file():
        return None
    return resolved


def _draft_revision(draft):
    return value_revision({"draft": draft}, "draft")


def _require_draft_revision(draft, base_revision):
    if base_revision is not None and _draft_revision(draft) != base_revision:
        raise HTTPException(409, "下書きが変更されています。読み直して内容を確認してください。")


def _draft_view(room, settings, draft, manager):
    content = draft.get("filtered_content")
    if content is None:
        content = draft.get("final_content") or draft.get("original_content") or ""
    content = str(content)
    warnings = []
    for warning in draft.get("warnings") or []:
        if isinstance(warning, str):
            warnings.append("前回の投稿に失敗しました。" if warning.startswith("前回投稿失敗:") else warning)
    return {
        "id": draft["id"],
        "revision": _draft_revision(draft),
        "timestamp": draft.get("timestamp", ""),
        "content": content,
        "warnings": warnings,
        "reply_to_url": _public_url(draft.get("reply_to_url")),
        "reply_to_id": draft.get("reply_to_id"),
        "twitter_length": manager.calculate_twitter_length(content),
        "limit": 25000 if settings.get("is_premium") else 280,
        "attachments": [
            {"id": key, "name": Path(stored).name, "available": _attachment_path(room, stored) is not None}
            for key, stored in _attachments(draft)
        ],
    }


def _valid_draft_content(content):
    body = (content or "").strip()
    if not body:
        raise HTTPException(422, "本文を入力してください。")
    return body


@router.get("/drafts")
def list_drafts(room_id: str):
    room, data, overrides = _read_room(room_id)
    with service.twitter_draft_transaction():
        manager = service._twitter_manager()
        settings = _settings(data, overrides)
        return {"drafts": [
            _draft_view(room, settings, draft, manager)
            for draft in sorted(manager.get_pending_list(), key=lambda item: item.get("timestamp", ""), reverse=True)
            if draft.get("room_name") == room_id
        ]}


@router.get("/drafts/{draft_id}")
def get_draft(room_id: str, draft_id: str):
    room, data, overrides = _read_room(room_id)
    with service.twitter_draft_transaction():
        manager = service._twitter_manager()
        return _draft_view(room, _settings(data, overrides), _draft_by_id(manager, room_id, draft_id), manager)


@router.post("/drafts")
def create_draft(room_id: str, payload: DraftCreate):
    room, data, overrides = _read_room(room_id)
    _edit_allowed(room_id)
    content = _valid_draft_content(payload.content)
    url, tweet_id = _reply_target(payload.reply_to_url)
    with service.twitter_draft_transaction():
        manager = service._twitter_manager()
        draft_id = manager.add_draft(content, room_id, author_type="user", reply_to_url=url, reply_to_id=tweet_id)
        return _draft_view(room, _settings(data, overrides), _draft_by_id(manager, room_id, draft_id), manager)


@router.put("/drafts/{draft_id}")
def save_draft(room_id: str, draft_id: str, payload: DraftUpdate):
    room, data, overrides = _read_room(room_id)
    _edit_allowed(room_id)
    updates = {}
    with service.twitter_draft_transaction():
        manager = service._twitter_manager()
        draft = _draft_by_id(manager, room_id, draft_id)
        _require_draft_revision(draft, payload.base_revision)
        if "content" in payload.model_fields_set:
            body = _valid_draft_content(payload.content)
            filtered = manager.apply_privacy_filter(body, room_id)
            updates.update(original_content=body, filtered_content=filtered["filtered"], warnings=filtered["warnings"])
        if "reply_to_url" in payload.model_fields_set:
            url, tweet_id = _reply_target(payload.reply_to_url)
            updates.update(reply_to_url=url, reply_to_id=tweet_id)
        if updates:
            draft = manager.update_pending_draft(room_id, draft_id, updates)
        return _draft_view(room, _settings(data, overrides), draft, manager)


def _image_bytes(file):
    content = file.file.read(_MAX_IMAGE_BYTES + 1)
    if len(content) > _MAX_IMAGE_BYTES:
        raise HTTPException(413, "添付画像は 5 MB 以下にしてください。")
    kind = filetype.guess(content)
    if not kind or kind.mime not in _IMAGE_EXTENSIONS:
        raise HTTPException(415, "PNG、JPEG、GIF、WebP の画像を選んでください。")
    try:
        with Image.open(BytesIO(content)) as image:
            if image.width * image.height > 40_000_000:
                raise ValueError
            image.verify()
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(415, "画像ファイルを確認できませんでした。") from None
    return content, _IMAGE_EXTENSIONS[kind.mime]


def _attachment_selection(draft, attachment_id):
    for key, stored in _attachments(draft):
        if key == attachment_id:
            return stored
    raise HTTPException(404, "添付画像が見つかりません。")


@router.post("/drafts/{draft_id}/attachments")
def add_attachment(room_id: str, draft_id: str, file: UploadFile = File(...)):
    room, data, overrides = _read_room(room_id)
    _edit_allowed(room_id)
    content, extension = _image_bytes(file)
    filename = Path((file.filename or "画像").replace("\\", "/")).stem
    filename = re.sub(r"[^\w.-]", "_", filename).strip("._")[:80] or "画像"
    with service.twitter_draft_transaction():
        manager = service._twitter_manager()
        draft = _draft_by_id(manager, room_id, draft_id)
        media = list(draft.get("media_paths") or [])
        if len(media) >= 4:
            raise HTTPException(422, "画像は 4 枚まで添付できます。")
        destination = _owned_attachments(room) / uuid4().hex / f"{filename}.{extension}"
        destination.parent.mkdir(parents=True, exist_ok=False)
        try:
            with destination.open("xb") as f:
                f.write(content)
            draft = manager.update_pending_draft(room_id, draft_id, {"media_paths": [*media, str(destination)]})
        except Exception:
            destination.unlink(missing_ok=True)
            destination.parent.rmdir()
            raise
        return _draft_view(room, _settings(data, overrides), draft, manager)


@router.get("/drafts/{draft_id}/attachments/{attachment_id}")
def get_attachment(room_id: str, draft_id: str, attachment_id: str):
    room, _, _ = _read_room(room_id)
    with service.twitter_draft_transaction():
        manager = service._twitter_manager()
        draft = _draft_by_id(manager, room_id, draft_id)
        stored = _attachment_selection(draft, attachment_id)
        path = _attachment_path(room, stored)
        if path is None:
            raise HTTPException(404, "添付画像を開けませんでした。")
        with path.open("rb") as f:
            content = f.read(20 * 1024 * 1024 + 1)
        kind = filetype.guess(content)
        if len(content) > 20 * 1024 * 1024 or not kind or kind.mime not in _IMAGE_EXTENSIONS:
            raise HTTPException(415, "この画像形式またはサイズはプレビューできません。")
        return Response(content=content, media_type=kind.mime, headers={"X-Content-Type-Options": "nosniff"})


def _remove_unreferenced_attachment(room, manager, stored):
    path = Path(stored).resolve()
    owned = _owned_attachments(room).resolve()
    if path.parent.parent != owned:
        return
    if any(stored in (entry.get("media_paths") or []) for entry in
           (*manager.get_pending_list(), *manager.get_history_list())):
        return
    try:
        path.unlink(missing_ok=True)
        path.parent.rmdir()
    except OSError:
        logger.warning("参照が外れた Twitter 添付画像の削除に失敗しました。")


@router.delete("/drafts/{draft_id}/attachments/{attachment_id}")
def remove_attachment(room_id: str, draft_id: str, attachment_id: str):
    room, data, overrides = _read_room(room_id)
    _edit_allowed(room_id)
    with service.twitter_draft_transaction():
        manager = service._twitter_manager()
        draft = _draft_by_id(manager, room_id, draft_id)
        stored = _attachment_selection(draft, attachment_id)
        media = list(draft.get("media_paths") or [])
        media.remove(stored)
        draft = manager.update_pending_draft(room_id, draft_id, {"media_paths": media})
        _remove_unreferenced_attachment(room, manager, stored)
        return _draft_view(room, _settings(data, overrides), draft, manager)


@router.post("/drafts/{draft_id}/approve")
def approve_draft(room_id: str, draft_id: str, payload: DraftRevision | None = None):
    room, data, overrides = _read_room(room_id)
    _edit_allowed(room_id)
    with service.twitter_draft_transaction():
        manager = service._twitter_manager()
        draft = _draft_by_id(manager, room_id, draft_id)
        _require_draft_revision(draft, payload.base_revision if payload else None)
        view = _draft_view(room, _settings(data, overrides), draft, manager)
        if view["twitter_length"] > view["limit"]:
            raise HTTPException(422, "文字数制限を超えています。本文を短くしてください。")
        content = _valid_draft_content(view["content"])
        url, reply_id = _reply_target(draft.get("reply_to_url"))
        media = []
        for _, stored in _attachments(draft):
            path = _attachment_path(room, stored)
            if path is None or not _is_image(path):
                raise HTTPException(422, "開けない添付画像があります。取り除いてから承認してください。")
            media.append(str(path))
        if url and draft.get("reply_to_id") != reply_id:
            manager.update_pending_draft(room_id, draft_id, {"reply_to_url": url, "reply_to_id": reply_id})
        try:
            result = service.approve_twitter_draft(
                room_id, draft_id, TwitterDraftActionRequest(content=content, reply_to_url=url, media_paths=media)
            )
        except ValueError:
            raise HTTPException(409, "下書きの状態が変わりました。読み直してください。") from None
        if result.posted:
            twitter_activity_logger.update_post_status(room_id, draft_id, "posted", _public_url(result.post_url) or "")
        else:
            twitter_activity_logger.update_post_status(room_id, draft_id, "failed")
        return result.model_copy(update={
            "post_url": _public_url(result.post_url),
            "error": None if result.posted else "投稿に失敗しました。認証設定や X の状態を確認してください。",
        })


def _is_image(path):
    with path.open("rb") as f:
        kind = filetype.guess(f.read(8192))
    return kind is not None and kind.mime in _IMAGE_EXTENSIONS


@router.post("/drafts/{draft_id}/reject")
def reject_draft(room_id: str, draft_id: str):
    room, _, _ = _read_room(room_id)
    _edit_allowed(room_id)
    with service.twitter_draft_transaction():
        manager = service._twitter_manager()
        draft = _draft_by_id(manager, room_id, draft_id)
        result = service.reject_twitter_draft(room_id, draft_id)
        for _, stored in _attachments(draft):
            _remove_unreferenced_attachment(room, manager, stored)
        twitter_activity_logger.update_post_status(room_id, draft_id, "rejected")
        return result


def _history_item(manager, room_id, draft_id):
    for entry in manager.get_history_list():
        if entry.get("id") == draft_id and entry.get("room_name") == room_id:
            return entry
    raise HTTPException(404, "投稿履歴が見つかりません。")


def _activity_item(entry):
    return {
        "id": entry.get("id"),
        "timestamp": entry.get("timestamp"),
        "event_type": entry.get("event_type"),
        "content": entry.get("content"),
        "status": entry.get("status"),
        "url": _public_url(entry.get("url")),
        "check_type": entry.get("check_type"),
        "items_found": entry.get("items_found"),
        "notable_interactions": [
            {"author": item.get("author"), "text": item.get("text"), "url": _public_url(item.get("url"))}
            for item in entry.get("notable_interactions") or [] if isinstance(item, dict)
        ],
    }


@router.get("/history")
def get_history(room_id: str):
    room, _, _ = _read_room(room_id)
    activity_directory = within(room, room / "memory" / "twitter_activity")
    activity = twitter_activity_logger.read_activity_log(activity_directory)
    with service.twitter_draft_transaction():
        manager = service._twitter_manager()
        history = [
            {
                "id": entry["id"], "timestamp": entry.get("timestamp"),
                "content": entry.get("final_content") or entry.get("filtered_content") or entry.get("original_content"),
                "status": entry.get("status"), "post_url": _public_url(entry.get("post_url")),
                "posted_at": entry.get("posted_at"),
            }
            for entry in manager.get_history_list() if entry.get("room_name") == room_id
        ]
    return {"history": history, "activity": [_activity_item(entry) for entry in activity]}


@router.post("/history/{draft_id}/retry")
def retry_history(room_id: str, draft_id: str):
    _read_room(room_id)
    _edit_allowed(room_id)
    with service.twitter_draft_transaction():
        manager = service._twitter_manager()
        _history_item(manager, room_id, draft_id)
        if not manager.move_back_to_drafts(draft_id):
            raise HTTPException(409, "投稿履歴が変更されました。")
    return {"status": "pending"}


@router.delete("/history/{draft_id}")
def delete_history(room_id: str, draft_id: str):
    room, _, _ = _read_room(room_id)
    _edit_allowed(room_id)
    with service.twitter_draft_transaction():
        manager = service._twitter_manager()
        entry = _history_item(manager, room_id, draft_id)
        manager.delete_history_item(draft_id)
        for _, stored in _attachments(entry):
            _remove_unreferenced_attachment(room, manager, stored)
    return {"status": "deleted"}


@router.post("/feed/{feed_type}")
def get_feed(room_id: str, feed_type: Literal["timeline", "mentions", "notifications"]):
    _read_room(room_id)
    _edit_allowed(room_id)
    from twitter_manager import twitter_manager

    fetch = {
        "timeline": twitter_manager.fetch_timeline,
        "mentions": twitter_manager.fetch_mentions,
        "notifications": twitter_manager.fetch_notifications,
    }[feed_type]
    try:
        items = fetch(room_id, count=20, cache=False)
    except Exception:
        raise HTTPException(502, "X のフィードを取得できませんでした。認証状態を確認してください。") from None
    if feed_type != "timeline":
        twitter_manager.set_pending_feed({"mentions": "メンション", "notifications": "通知"}[feed_type],
                                         items, room_name=room_id)
    twitter_activity_logger.log_notification_check(room_id, items, check_type=feed_type)
    return {"items": [
        {
            "id": item.get("id"), "created_at": item.get("created_at"), "author": item.get("author"),
            "text": item.get("text"), "url": _public_url(item.get("url")),
        }
        for item in items
    ]}
