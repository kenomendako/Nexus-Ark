"""所有者のアップロードを一時領域で扱い、旧インポーターへ渡す。"""
import json
import shutil
import tempfile
import zipfile
from contextlib import contextmanager
from itertools import islice
from pathlib import Path, PurePosixPath

import ijson
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

import chatgpt_importer
import claude_importer
import generic_importer
import room_manager


MAX_UPLOAD_BYTES = 256 * 1024 * 1024
MAX_EXPANDED_BYTES = 256 * 1024 * 1024
MAX_FILES = 16
GENERIC_SUFFIXES = {".json", ".md", ".txt"}


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, detail={"code": code, "message": message})


def _too_large() -> HTTPException:
    return _error(413, "room_import_size", "ファイルが大きすぎます。合計256 MiB以下のファイルを選んでください。")


def _limited_request(request: Request) -> Request:
    received = 0

    async def receive():
        nonlocal received
        message = await request.receive()
        received += len(message.get("body", b""))
        if received > MAX_UPLOAD_BYTES:
            # Starletteのmultipart parserに片途中の一時ファイルを解放させる。
            from starlette.formparsers import MultiPartException
            raise MultiPartException("room_import_size")
        return message

    try:
        size = int(request.headers.get("content-length", "0"))
    except ValueError as exc:
        raise _error(400, "room_import_invalid", "送信されたファイルを確認できません。") from exc
    if size > MAX_UPLOAD_BYTES:
        raise _too_large()
    return Request(request.scope, receive)


def _extract_conversations(path: Path) -> Path:
    """選択したJSONだけ読み、ZIP内のパスを出力先として使わない。"""
    with zipfile.ZipFile(path) as archive:
        choices = [entry for entry in archive.infolist()
                   if not entry.is_dir() and entry.filename.lower().endswith(".json")]
        if not choices:
            raise ValueError("missing conversations")
        entry = next((item for item in choices if item.filename == "conversations.json"), None)
        if entry is None:
            entry = next((item for item in choices if PurePosixPath(item.filename).name == "conversations.json"), choices[0])
        if entry.file_size > MAX_EXPANDED_BYTES:
            raise _too_large()
        result = path.with_name("conversations.json")
        with archive.open(entry) as source, result.open("xb") as output:
            size = 0
            while chunk := source.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_EXPANDED_BYTES:
                    raise _too_large()
                output.write(chunk)
        return result


@contextmanager
def _uploads(form, format_name: str):
    files = form.getlist("files")
    generic = format_name == "generic"
    suffixes = GENERIC_SUFFIXES if generic else {".json", ".zip"}
    if not (1 <= len(files) <= (MAX_FILES if generic else 1)) or any(not isinstance(file, UploadFile) for file in files):
        raise ValueError("file count")

    with tempfile.TemporaryDirectory(prefix="nexus-desktop-import-") as directory:
        paths = []
        for index, file in enumerate(files):
            # ファイル名は表示に使うbasenameのみ。格納するディレクトリはこちらで作る。
            name = PurePosixPath((file.filename or "").replace(chr(92), "/")).name
            suffix = Path(name).suffix.lower()
            if suffix not in suffixes:
                raise ValueError("file type")
            if file.size == 0:
                raise ValueError("empty file")
            parent = Path(directory) / str(index)
            parent.mkdir()
            safe_stem = "".join(char if char.isalnum() or char in "-_ ." else "_" for char in Path(name).stem)
            path = parent / ((safe_stem.strip(" .")[:48] or "upload") + suffix)
            with path.open("xb") as output:
                shutil.copyfileobj(file.file, output, length=1024 * 1024)
            paths.append(str(_extract_conversations(path) if suffix == ".zip" else path))
        yield paths


def _official_threads(format_name: str, path: str) -> list[tuple[str, str]]:
    loader = (chatgpt_importer.get_chatgpt_thread_list if format_name == "chatgpt"
              else claude_importer.get_claude_thread_list)
    threads = loader(path)
    if not threads:
        raise _error(422, "room_import_threads", "ファイルから取り込める会話を確認できません。")
    return threads


def _text(form, key: str, limit: int, default: str = "") -> str:
    value = form.get(key, default)
    if not isinstance(value, str) or len(value) > limit or "\x00" in value:
        raise ValueError("invalid form field")
    return value


def _headers(form, paths: list[str], *, preview: bool) -> tuple[str, str]:
    user, agent = (_text(form, field, 200) for field in ("user_header", "agent_header"))
    if preview and not user and not agent:
        return generic_importer.default_speaker_headers(paths[0])
    if not user.strip() or not agent.strip() or user == agent or any(c in user + agent for c in "\r\n"):
        raise _error(422, "room_import_headers", "利用者とペルソナで異なる話者ヘッダーを入力してください。")
    return user, agent


def _preview(form, format_name: str, paths: list[str]) -> dict:
    threads, entries = [], []
    room_name, user_name, user_header, agent_header = "", "ユーザー", "", ""
    if format_name == "generic":
        metadata = generic_importer.parse_metadata_from_file(paths[0])
        room_name = str(metadata.get("title") or Path(paths[0]).stem)
        user_name = str(metadata.get("user") or user_name)
        user_header, agent_header = _headers(form, paths, preview=True)
        for role, text in islice(generic_importer.iter_generic_messages(paths[0], user_header, agent_header), 4):
            entries.append({"title": "あなた" if role == "user" else "ペルソナ", "text": text[:240]})
    else:
        threads = [{"id": thread_id, "title": title} for title, thread_id in _official_threads(format_name, paths[0])]
    return {"threads": threads, "entries": entries, "room_name": room_name[:80], "user_display_name": user_name[:80],
            "user_header": user_header, "agent_header": agent_header}


def _commit(form, format_name: str, paths: list[str]) -> dict:
    name = _text(form, "room_name", 80).strip()
    user = _text(form, "user_display_name", 80).strip() or "ユーザー"
    if format_name == "generic":
        headers = _headers(form, paths, preview=False)
        room_id = generic_importer.import_from_generic_text(paths, name, user, *headers, desktop=True)
    else:
        ids = json.loads(_text(form, "thread_ids", 1024 * 1024, "[]"))
        if not isinstance(ids, list) or not ids or not all(isinstance(thread_id, str) for thread_id in ids):
            raise _error(422, "room_import_threads", "取り込む会話を選択してください。")
        available = {thread_id for _, thread_id in _official_threads(format_name, paths[0])}
        if len(set(ids)) != len(ids) or not set(ids) <= available:
            raise _error(422, "room_import_threads", "選んだ会話をファイルから確認できません。")
        importer = (chatgpt_importer.import_from_chatgpt_export if format_name == "chatgpt"
                    else claude_importer.import_from_claude_export)
        room_id = importer(paths[0], ids, name, user, desktop=True)
    if not room_id or room_id.startswith("ERROR:"):
        raise _error(422, "room_import_no_messages", "取り込める発言がありません。ファイルや話者ヘッダーを確認してください。")
    return {"room_id": room_id, "room_name": name}


def _process(form, preview: bool) -> dict:
    format_name = _text(form, "format", 16)
    if format_name not in {"chatgpt", "claude", "generic"}:
        raise ValueError("unknown format")
    with _uploads(form, format_name) as paths:
        return _preview(form, format_name, paths) if preview else _commit(form, format_name, paths)


async def _import(request: Request, *, preview: bool):
    try:
        # 依存関係で所有者認証を済ませたあとにだけmultipartを受け取る。
        async with _limited_request(request).form(max_files=MAX_FILES, max_fields=8) as form:
            result = await run_in_threadpool(_process, form, preview)
        return JSONResponse(result, status_code=200 if preview else 201, headers={"Cache-Control": "no-store"})
    except HTTPException as exc:
        if exc.detail == "room_import_size":
            raise _too_large() from exc
        raise
    except room_manager.RoomNameConflict as exc:
        raise _error(409, "room_name_conflict", str(exc)) from exc
    except (ValueError, TypeError, AttributeError, zipfile.BadZipFile, ijson.JSONError) as exc:
        raise _error(422, "room_import_invalid", "ルーム名・ファイル形式・発言を確認してください。") from exc
    except (OSError, RuntimeError) as exc:
        raise _error(503, "room_import_unconfirmed", "会話ログの取り込みを確認できません。") from exc


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/desktop/rooms/import", dependencies=[Depends(require_owner)])

    @router.post("/preview")
    async def preview(request: Request):
        return await _import(request, preview=True)

    @router.post("")
    async def commit(request: Request):
        return await _import(request, preview=False)

    return router
