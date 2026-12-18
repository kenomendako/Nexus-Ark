"""所有者向けの単一ルームのLite出発・帰宅と外部AIのデータ交換。"""
from collections import OrderedDict
from datetime import datetime
import hashlib
import json
import re
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, UUID4

import constants
import lite_travel
import room_manager
import utils
from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root, within
from file_lock_utils import _atomic_text_write, locked_file

_PREVIEWS = OrderedDict()
_LOCK = Lock()


def status(room):
    state = lite_travel.presence_status(room) or {}
    session = state.get("travel_session_id")
    imported = None
    if session and state.get("status") == "closed":
        journal = lite_travel._read_json(lite_travel._return_operation_path(session), {})
        if isinstance(journal, dict) and journal.get("status") == "completed":
            result = journal.get("personas", {}).get(room, {}).get("result", {})
            imported = result.get("imported_event_count", 0)
    return {
        "room_id": room,
        "state": state.get("status") if state.get("status") in lite_travel.LOCKING_STATES else "home",
        "can_return": bool(session and state.get("status") in lite_travel.LOCKING_STATES),
        "imported_events": imported,
    }


def action(room, kind, preview_id):
    lite_travel._validate_room_name(room)
    if kind == "prepare":
        if status(room)["state"] != "home":
            raise lite_travel.LiteTravelError("出発前に帰宅を完了してください。")
        snapshot = lite_travel.build_multi_snapshot(
            [room], include_core_memory=False, include_episodic_memory=False, recent_message_limit=0,
        )
        serialized = json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
        if (lite_travel._SECRET_VALUE_PATTERN.search(serialized)
                or lite_travel._ABSOLUTE_PATH_PATTERN.search(serialized)):
            raise lite_travel.LiteTravelError("ペルソナ設定に秘密情報やPC内のパスがないか確認してください。")
        token = str(uuid4())
        with _LOCK:
            _PREVIEWS[token] = (room, monotonic() + 300, snapshot)
            if len(_PREVIEWS) > 16:
                _PREVIEWS.popitem(last=False)
        return {**status(room), "preview_id": token}
    if kind == "depart":
        with _LOCK:
            preview = _PREVIEWS.get(preview_id)
            if not preview or preview[0] != room or preview[1] <= monotonic():
                raise lite_travel.LiteTravelError("出発内容を確認し直してください。")
            del _PREVIEWS[preview_id]
        lite_travel._require_worker_compatibility("出発")
        lite_travel.start_multi_departure(preview[2])
        return status(room)

    state = lite_travel.presence_status(room) or {}
    session = state.get("travel_session_id")
    if not session or state.get("status") not in lite_travel.LOCKING_STATES:
        raise lite_travel.LiteTravelError("帰宅できる出発記録がありません。状態を更新してください。")
    manifest = lite_travel.preview_online_return(session)
    if [row["persona_id"] for row in manifest.get("personas", [])] != [room]:
        raise lite_travel.LiteTravelError("複数ルームの帰宅は既存のLiteから行ってください。")
    result = lite_travel.online_return(session)
    events = sum(row.get("imported_event_count", 0) for row in result.get("personas", [])
                 if row.get("persona_id") == room)
    return {**status(room), "imported_events": events}


class ExternalTravelResponse(JSONResponse):
    def __init__(self, content, status_code: int = 200, **kwargs):
        headers = kwargs.pop("headers", None) or {}
        super().__init__(content, status_code=status_code, headers={**headers, "Cache-Control": "no-store"}, **kwargs)


router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-travel", default_response_class=ExternalTravelResponse)
_EXTERNAL_PREVIEWS = OrderedDict()


class ExternalExport(BaseModel):
    system_prompt: bool = True
    core_memory: bool = False
    episodic_days: int = Field(default=0, ge=0, le=30)
    recent_messages: int = Field(default=0, ge=0, le=40)


class ReturnPreview(BaseModel):
    text: str = Field(default="", max_length=300_000)
    gemini_url: str = Field(default="", max_length=2048)
    user_header: str = Field(default="## USER", min_length=1, max_length=100)
    agent_header: str = Field(default="## AGENT", min_length=1, max_length=100)


class ReturnImport(BaseModel):
    preview_id: UUID4


def _error(code, message):
    return HTTPException(code, detail={"message": message})


def _room(room_id):
    if any(char in room_id for char in ("\r", "\n", "\x00")):
        raise _error(404, "対象ルームが見つかりません。")
    try:
        return room_root(room_id)
    except RecordNotesError:
        raise _error(404, "対象ルームが見つかりません。") from None


def _read_export(root, path, field):
    target = within(root, path)
    try:
        with target.open(encoding="utf-8") as file:
            return lite_travel._assert_portable_text(field, file.read(20_001)).strip()
    except FileNotFoundError:
        return ""


def _log_path(root):
    return within(root, root / constants.LOGS_DIR_NAME / (datetime.now().strftime("%Y-%m") + ".txt"))


@router.post("/external-export")
def external_export(room_id: str, body: ExternalExport):
    root = _room(room_id)
    sections = []
    try:
        if body.system_prompt:
            value = _read_export(root, root / "SystemPrompt.txt", "system_prompt")
            if value:
                sections.append("## システムプロンプト\n\n" + value)
        if body.core_memory:
            for filename, label in ((constants.IDENTITY_FILENAME, "永続記憶"), (constants.DIARY_FILENAME, "日記要約")):
                value = _read_export(root, root / "memory" / filename, "core_memory")
                if value:
                    sections.append(f"## コアメモリ（{label}）\n\n{value}")
        if body.episodic_days:
            from episodic_memory_manager import EpisodicMemoryManager

            episodic_dir = within(root, root / "memory" / "episodic")
            for path in episodic_dir.glob("*.json"):
                within(root, path)
            within(root, root / "memory" / "episodic_memory.json")
            summary = EpisodicMemoryManager(room_id).export_recent_memories(body.episodic_days)
            value = lite_travel._assert_portable_text("episodic_summary", summary).strip()
            if value:
                sections.append("## エピソード記憶\n\n" + value)
        if body.recent_messages:
            _log_path(root)
            messages = lite_travel._recent_messages(room_id, body.recent_messages)
            if messages:
                logs = "\n\n".join(f"[{row['role']}]\n{row['content']}" for row in messages)
                sections.append(f"## 直近の会話ログ\n\n<nexus_ark_past_logs>\n{logs}\n</nexus_ark_past_logs>")
    except lite_travel.LiteTravelError as exc:
        raise _error(422, str(exc)) from None
    except (RecordNotesError, OSError, UnicodeError):
        raise _error(409, "持ち出し用の記録を読み込めませんでした。") from None
    if not sections:
        raise _error(422, "持ち出し対象に内容がありません。項目を変更してください。")
    sections.append("## 帰宅用の書式\n\n発言ごとに ## USER または ## AGENT の見出しと改行に続けて本文を記録してください。")
    return {"room_id": room_id, "markdown": "\n\n---\n\n".join(sections)}


_PAST = re.compile(r"(?:^#+[ \t]*直近の会話ログ\s*)?<nexus_ark_past_logs>.*?</nexus_ark_past_logs>", re.M | re.S)
_INTERNAL_HEADER = re.compile(r"^## (?:USER|AGENT|SYSTEM)(?::|$)", re.M)


def _safe_entry(text):
    text = _PAST.sub("", text.replace("\r\n", "\n").replace("\r", "\n")).strip()
    return _INTERNAL_HEADER.sub(lambda match: "\\" + match[0], text).replace(
        "<!-- Return Home Import", "&lt;!-- Return Home Import",
    )


def _from_text(body):
    user, agent = body.user_header.strip(), body.agent_header.strip()
    if not user or not agent or user == agent or any("\n" in value or "\r" in value for value in (user, agent)):
        raise _error(422, "ユーザーとAIの見出しを別々の1行にしてください。")
    text = _PAST.sub("", body.text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n"))
    entries = _split_external_messages(text, user, agent)
    if not entries and (user, agent) == ("## USER", "## AGENT"):
        # 旧Gradioの標準見出しでも、追加設定なしで取り込める。
        return _split_external_messages(text, "[user]", "[AI]")
    return entries


def _split_external_messages(text, user, agent):
    names = sorted((user, agent), key=len, reverse=True)
    alternatives = [
        "(?P<" + ("user" if name == user else "agent") + ">" + re.escape(name) + ")"
        + (r"(?=[:： \t]|$)[^\n]*(?:\n|$)" if name.startswith("#") else "")
        for name in names
    ]
    pattern = re.compile(r"^(?:" + "|".join(alternatives) + ")", re.M)
    hits = list(pattern.finditer(text))
    return [
        ("user" if hit["user"] is not None else "assistant", text[hit.end():hits[i+1].start() if i+1 < len(hits) else len(text)])
        for i, hit in enumerate(hits)
    ]


def _from_gemini(url, room_id):
    try:
        parsed = urlsplit(url)
        valid = parsed.scheme == "https" and not parsed.query and not parsed.fragment and (
            (parsed.netloc == "gemini.google.com" and re.fullmatch(r"/share/[A-Za-z0-9_-]+/?", parsed.path)) or
            (parsed.netloc == "g.co" and re.fullmatch(r"/gemini/share/[A-Za-z0-9_-]+/?", parsed.path))
        )
    except ValueError:
        valid = False
    if not valid:
        raise _error(422, "Gemini の公式共有 URL を入力してください。")
    from tools.gemini_importer import import_gemini_log_from_url
    try:
        ok, _, messages = import_gemini_log_from_url(url, room_id)
    except Exception:
        raise _error(502, "Gemini の共有ログを取得できませんでした。") from None
    if not ok:
        raise _error(502, "Gemini の共有ログを取得できませんでした。公開設定と URL を確認してください。")
    return [(row["role"], str(row.get("content") or "")) for row in messages if row.get("role") in {"user", "model", "assistant", "agent"}]


@router.post("/external-return/preview")
def external_return_preview(room_id: str, body: ReturnPreview):
    _room(room_id)
    if bool(body.text.strip()) == bool(body.gemini_url.strip()):
        raise _error(422, "帰宅ログまたは Gemini 共有 URL のどちらか一方を入力してください。")
    rows = _from_gemini(body.gemini_url.strip(), room_id) if body.gemini_url.strip() else _from_text(body)
    entries = [(role, _safe_entry(text)) for role, text in rows]
    entries = [(role, text) for role, text in entries if text]
    if not entries or len(entries) > 2000 or sum(len(text) for _, text in entries) > 300_000:
        raise _error(422, "会話を確認できません。見出し、またはログのサイズを確認してください。")
    token = str(uuid4())
    with _LOCK:
        _EXTERNAL_PREVIEWS[token] = (room_id, monotonic() + 300, entries)
        if len(_EXTERNAL_PREVIEWS) > 16:
            _EXTERNAL_PREVIEWS.popitem(last=False)
    return {"room_id": room_id, "preview_id": token, "count": len(entries), "messages": [
        {"role": "user" if role == "user" else "assistant", "content": content} for role, content in entries
    ]}


@router.post("/external-return/import")
def external_return_import(room_id: str, body: ReturnImport):
    root = _room(room_id)
    with _LOCK:
        preview = _EXTERNAL_PREVIEWS.get(str(body.preview_id))
        if not preview or preview[0] != room_id or preview[1] <= monotonic():
            raise _error(409, "帰宅ログの内容を確認し直してください。")
        entries = preview[2]
    content = "\n\n".join(
        ("## USER:user" if role == "user" else f"## AGENT:{room_id}") + "\n" + value
        for role, value in entries
    )
    marker = "<!-- Return Home Import Digest: " + hashlib.sha256(content.encode()).hexdigest() + " -->"
    try:
        path = _log_path(root)
        _ensure_main_mutation_allowed(room_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with locked_file(str(path)):
            _ensure_main_mutation_allowed(room_id)
            old = path.read_text(encoding="utf-8") if path.exists() else ""
            duplicate = marker in old
            if not duplicate:
                within(root, root / "backups" / "logs")
                room_manager.create_backup(room_id, "log")
                _atomic_text_write(str(path), old.rstrip("\n") + "\n\n" + marker + "\n\n" + content + "\n\n", durable=True)
        utils.invalidate_chat_log_cache(str(path))
    except ValueError as exc:
        raise _error(409, str(exc)) from None
    except (OSError, UnicodeError, TimeoutError):
        raise _error(409, "帰宅ログを保存できませんでした。") from None
    return {"room_id": room_id, "count": 0 if duplicate else len(entries), "duplicate": duplicate}
