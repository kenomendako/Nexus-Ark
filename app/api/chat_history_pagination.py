"""会話履歴の追加読込用ページング。

既存の ``chat/history`` は最新履歴の互換APIとして残し、このモジュールでは
月次ログの出現位置をopaque cursorへ束縛する。現在月への追記は許可するが、
cursorより前のログが編集・削除された場合は安全側へ倒して再取得を要求する。
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import threading
from pathlib import Path
from typing import Any

import config_manager
import constants
import room_manager
import utils
from api.schemas import ChatHistoryPageMessage, ChatHistoryPageResponse
from file_lock_utils import _atomic_text_write, locked_file


_MONTH_RE = re.compile(r"^(?:\d{4}-\d{2}|log)\.txt$")
_HEADER_RE = re.compile(r"^## (USER|AGENT|SYSTEM):(.+?)$", re.MULTILINE)
_CURSOR_VERSION = 1
_MAX_CURSOR_BYTES = 16 * 1024
_SUMMARY_DISK_CACHE_DIR = Path(__file__).resolve().parent.parent / "cache" / "history_month_summary"
_CACHE_LOCK = threading.Lock()
_MONTH_CACHE: dict[tuple[str, str], tuple[tuple[int, int, int, int, int], dict[str, Any]]] = {}
_MONTH_SUMMARY_CACHE: dict[str, tuple[tuple[int, int, int, int, int], dict[str, Any] | None]] = {}


def invalidate_month_cache(path: str | None = None) -> None:
    """月次ログのインメモリキャッシュを破棄する。"""
    with _CACHE_LOCK:
        if path is None:
            _MONTH_CACHE.clear()
            _MONTH_SUMMARY_CACHE.clear()
            return
        try:
            target = str(Path(path).resolve())
        except OSError:
            target = str(path)
        for key in [k for k in _MONTH_CACHE if k[1] == target]:
            _MONTH_CACHE.pop(key, None)
        _MONTH_SUMMARY_CACHE.pop(target, None)


class HistoryCursorError(ValueError):
    """cursorを現在のroom履歴へ安全に適用できない。"""

    code = "history_cursor_stale"
    status_code = 409

    def __init__(self, message: str = "履歴が更新されたため、先頭から再取得してください。", *, code: str | None = None):
        super().__init__(message)
        if code:
            self.code = code


def _encode_cursor(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(raw) > _MAX_CURSOR_BYTES:
        raise HistoryCursorError("履歴cursorが大きすぎるため、先頭から再取得してください。", code="history_cursor_too_large")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(value: str) -> dict[str, Any]:
    if not isinstance(value, str) or not value or len(value) > _MAX_CURSOR_BYTES:
        raise HistoryCursorError("履歴cursorの形式が不正です。", code="history_cursor_invalid")
    try:
        padded = value + "=" * (-len(value) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HistoryCursorError("履歴cursorの形式が不正です。", code="history_cursor_invalid") from exc
    if not isinstance(payload, dict) or payload.get("v") != _CURSOR_VERSION:
        raise HistoryCursorError("履歴cursorの版が対応していません。", code="history_cursor_invalid")
    return payload


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _state_digest(states: list[dict[str, Any]]) -> str:
    """月次prefix stateの順序を含むaggregate digestを作る。"""

    canonical = json.dumps(states, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return _digest(canonical.encode("utf-8"))


def list_conversation_log_files(logs_dir: Path) -> list[Path]:
    """会話ログの名前だけを選び、補助ログを履歴操作から除外する。"""
    return sorted(path for path in logs_dir.glob("*.txt") if _MONTH_RE.fullmatch(path.name))


def _room_and_log_files(room_id: str) -> tuple[str, list[Path]]:
    paths = room_manager.get_room_files_paths(room_id)
    log_file = paths[0] if paths else None
    if not log_file:
        raise ValueError(f"Room log path is not available: {room_id}")
    room_dir = utils._get_room_dir_from_path(log_file)
    logs_dir = Path(room_dir) / constants.LOGS_DIR_NAME
    files = list_conversation_log_files(logs_dir)
    if not files and Path(log_file).is_file():
        # 旧形式のroomでも既存historyと同じログを読めるようにする。
        files = [Path(log_file)]
    return room_dir, files


def _stat_key(path: Path) -> tuple[int, int, int, int, int]:
    st = path.stat()
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _is_live_room_log(path: Path) -> bool:
    try:
        rooms_root = Path(constants.ROOMS_DIR).resolve()
        return path.resolve().is_relative_to(rooms_root)
    except OSError:
        return False


def _summary_cache_file(resolved_path: str) -> Path:
    return _SUMMARY_DISK_CACHE_DIR / f"{_digest(resolved_path.encode('utf-8'))}.json"


def _load_disk_summary(resolved_path: str, stat_key: tuple[int, int, int, int, int]) -> tuple[bool, dict[str, Any] | None]:
    cache_file = _summary_cache_file(resolved_path)
    try:
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, None
    if not isinstance(payload, dict) or payload.get("path") != resolved_path or payload.get("stat") != list(stat_key):
        return False, None
    summary = payload.get("summary")
    if summary is not None and not isinstance(summary, dict):
        return False, None
    return True, summary


def _save_disk_summary(resolved_path: str, stat_key: tuple[int, int, int, int, int], summary: dict[str, Any] | None) -> None:
    try:
        _SUMMARY_DISK_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache_file = _summary_cache_file(resolved_path)
        payload = {"path": resolved_path, "stat": list(stat_key), "summary": summary}
        _atomic_text_write(str(cache_file), json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    except OSError:
        pass


def _summary_from_month(month: dict[str, Any]) -> dict[str, Any] | None:
    entries = month.get("entries") or []
    if not entries:
        return None
    last = entries[-1]
    return {
        "name": month["name"],
        "ordinal": last["_source_index"],
        "prefix_bytes": last["_prefix_bytes"],
        "prefix_digest": last["_prefix_digest"],
        "entry_digest": last["_entry_digest"],
        "raw_size": last["_raw_size"],
    }


def _compute_month_summary(raw_bytes: bytes, name: str) -> dict[str, Any] | None:
    raw = raw_bytes.decode("utf-8")
    matches = list(_HEADER_RE.finditer(raw))
    if not matches:
        return None
    prefix_hasher = hashlib.sha256()
    pending_separator = raw[: matches[0].start()].encode("utf-8")
    prefix_bytes = len(pending_separator)
    last_ordinal = 0
    last_entry_digest = ""
    last_prefix_digest = ""
    for ordinal, match in enumerate(matches):
        end = matches[ordinal + 1].start() if ordinal + 1 < len(matches) else len(raw)
        segment_text = raw[match.start():end]
        segment = segment_text.encode("utf-8")
        normalized_segment = segment_text.replace("\r\n", "\n").rstrip("\n")
        last_entry_digest = _digest(normalized_segment.encode("utf-8"))
        trimmed = segment.rstrip(b"\r\n")
        separator = segment[len(trimmed):]
        if ordinal:
            prefix_bytes += len(pending_separator)
        prefix_hasher.update(pending_separator)
        prefix_hasher.update(trimmed)
        prefix_bytes += len(trimmed)
        last_ordinal = ordinal
        last_prefix_digest = prefix_hasher.hexdigest()
        pending_separator = separator
    return {
        "name": name,
        "ordinal": last_ordinal,
        "prefix_bytes": prefix_bytes,
        "prefix_digest": last_prefix_digest,
        "entry_digest": last_entry_digest,
        "raw_size": len(raw_bytes),
    }


def _read_month_summary(room_id: str, path: Path) -> dict[str, Any]:
    """過去月の末尾カーソル照合用サマリのみをキャッシュ付きで取得する。"""
    root = path.parent.parent if path.parent.name == constants.LOGS_DIR_NAME else path.parent
    try:
        resolved = path.resolve()
    except OSError as exc:
        raise HistoryCursorError("履歴ファイルを読み取れません。", code="history_log_unavailable") from exc
    if not resolved.is_relative_to(root.resolve()):
        raise HistoryCursorError("履歴ファイルがルーム外を指しているため保留します。", code="history_log_unavailable")
    resolved_str = str(resolved)
    try:
        stat_key = _stat_key(path)
    except OSError as exc:
        raise HistoryCursorError("履歴ファイルを読み取れません。", code="history_log_unavailable") from exc
    with _CACHE_LOCK:
        cached_month = _MONTH_CACHE.get((room_id, resolved_str))
        if cached_month and cached_month[0] == stat_key:
            summary = _summary_from_month(cached_month[1])
            return {"name": path.name, "raw_size": cached_month[1]["raw_size"], "entries": _summary_entries(path, summary)}
        cached_summary = _MONTH_SUMMARY_CACHE.get(resolved_str)
        if cached_summary and cached_summary[0] == stat_key:
            summary = cached_summary[1]
            raw_size = summary["raw_size"] if summary else stat_key[2]
            return {"name": path.name, "raw_size": raw_size, "entries": _summary_entries(path, summary)}
    live_room = _is_live_room_log(path)
    if live_room:
        hit, summary = _load_disk_summary(resolved_str, stat_key)
        if hit:
            with _CACHE_LOCK:
                _MONTH_SUMMARY_CACHE[resolved_str] = (stat_key, summary)
            raw_size = summary["raw_size"] if summary else stat_key[2]
            return {"name": path.name, "raw_size": raw_size, "entries": _summary_entries(path, summary)}
    with locked_file(str(path)):
        try:
            stat_key = _stat_key(path)
            raw_bytes = path.read_bytes()
        except OSError as exc:
            raise HistoryCursorError("履歴ファイルを読み取れません。", code="history_log_unavailable") from exc
    summary = _compute_month_summary(raw_bytes, path.name)
    with _CACHE_LOCK:
        _MONTH_SUMMARY_CACHE[resolved_str] = (stat_key, summary)
    if live_room:
        _save_disk_summary(resolved_str, stat_key, summary)
    return {"name": path.name, "raw_size": len(raw_bytes), "entries": _summary_entries(path, summary)}


def _summary_entries(path: Path, summary: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not summary:
        return []
    return [
        {
            "_source_file": path.name,
            "_source_index": summary["ordinal"],
            "_prefix_bytes": summary["prefix_bytes"],
            "_prefix_digest": summary["prefix_digest"],
            "_entry_digest": summary["entry_digest"],
            "_raw_size": summary["raw_size"],
            "_summary_only": True,
        }
    ]


def _read_month(room_id: str, path: Path) -> dict[str, Any]:
    """1月分を1ファイルlock内で読み、raw位置を既存parserへ対応付ける。"""

    root = path.parent.parent if path.parent.name == constants.LOGS_DIR_NAME else path.parent
    try:
        resolved = path.resolve()
    except OSError as exc:
        raise HistoryCursorError("履歴ファイルを読み取れません。", code="history_log_unavailable") from exc
    if not resolved.is_relative_to(root.resolve()):
        raise HistoryCursorError("履歴ファイルがルーム外を指しているため保留します。", code="history_log_unavailable")
    resolved_str = str(resolved)
    try:
        stat_key = _stat_key(path)
    except OSError as exc:
        raise HistoryCursorError("履歴ファイルを読み取れません。", code="history_log_unavailable") from exc
    with _CACHE_LOCK:
        cached = _MONTH_CACHE.get((room_id, resolved_str))
        if cached and cached[0] == stat_key:
            return cached[1]
    with locked_file(str(path)):
        try:
            stat_key = _stat_key(path)
            raw_bytes = path.read_bytes()
        except OSError as exc:
            raise HistoryCursorError("履歴ファイルを読み取れません。", code="history_log_unavailable") from exc
    # 既存load_chat_logはlegacy logのmigrationを起こすため、GETからは
    # migrationを起こさない純粋parserだけを利用する。大きな月のparseは
    # file lockを保持せず、追記を不必要に止めない。
    # 既存load_chat_logはuniversal-newlineでparserへ渡していたため、
    # 表示本文の契約は正規化し、cursor用digestだけraw bytesを使う。
    raw = raw_bytes.decode("utf-8")
    parsed = utils._parse_chat_log_content(raw.replace("\r\n", "\n").replace("\r", "\n"), str(path), include_deleted=True)

    matches = list(_HEADER_RE.finditer(raw))
    if len(matches) != len(parsed):
        raise HistoryCursorError("履歴ファイルの形式を確認できないため、再取得してください。", code="history_log_invalid")

    entries: list[dict[str, Any]] = []
    prefix_hasher = hashlib.sha256()
    pending_separator = raw[: matches[0].start()].encode("utf-8") if matches else raw_bytes
    prefix_bytes = len(pending_separator)
    for ordinal, (match, message) in enumerate(zip(matches, parsed)):
        end = matches[ordinal + 1].start() if ordinal + 1 < len(matches) else len(raw)
        segment_text = raw[match.start():end]
        segment = segment_text.encode("utf-8")
        normalized_segment = segment_text.replace("\r\n", "\n").rstrip("\n")
        entry_digest = _digest(normalized_segment.encode("utf-8"))
        trimmed = segment.rstrip(b"\r\n")
        separator = segment[len(trimmed):]
        if ordinal:
            prefix_bytes += len(pending_separator)
        prefix_hasher.update(pending_separator)
        prefix_hasher.update(trimmed)
        prefix_bytes += len(trimmed)
        entries.append(
            {
                **message,
                "_room_id": room_id,
                "_source_file": path.name,
                "_source_index": ordinal,
                "_header": match.group(0).rstrip("\r"),
                "_mutation_file": f"logs/{path.name}" if path.parent.name == constants.LOGS_DIR_NAME else path.name,
                "_entry_digest": entry_digest,
                "_prefix_digest": prefix_hasher.hexdigest(),
                "_prefix_bytes": prefix_bytes,
                "_raw_size": len(raw_bytes),
            }
        )
        pending_separator = separator
    result = {
        "name": path.name,
        "raw_size": len(raw_bytes),
        "entries": entries,
    }
    summary = _summary_from_month(result)
    with _CACHE_LOCK:
        _MONTH_CACHE[(room_id, resolved_str)] = (stat_key, result)
        _MONTH_SUMMARY_CACHE[resolved_str] = (stat_key, summary)
    if _is_live_room_log(path):
        _save_disk_summary(resolved_str, stat_key, summary)
    return result


def _load_snapshot(room_id: str) -> list[dict[str, Any]]:
    _room_dir, files = _room_and_log_files(room_id)
    snapshot: list[dict[str, Any]] = []
    for path in files:
        snapshot.append(_read_month(room_id, path))
    return snapshot


def _flatten(snapshot: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for file_index, month in enumerate(snapshot):
        for entry in month["entries"]:
            row = dict(entry)
            row["_file_index"] = file_index
            row["_global_index"] = len(rows)
            rows.append(row)
    return rows


def _effective_thoughts(room_id: str, requested: bool) -> tuple[bool, bool]:
    if requested is not True:
        return False, False
    try:
        settings = config_manager.get_effective_settings(room_id)
        enabled = settings.get("display_thoughts", True) is True
    except Exception:
        enabled = False
    return True, enabled


def _project(
    rows: list[dict[str, Any]], room_id: str, requested_thoughts: bool,
    *, start: int = 0, stop: int | None = None,
) -> list[tuple[int, ChatHistoryPageMessage]]:
    """指定範囲を既存historyと同じ形式にし、元の行位置を保持する。"""

    from api import service

    _requested, thoughts_enabled = _effective_thoughts(room_id, requested_thoughts)
    projected: list[tuple[int, ChatHistoryPageMessage]] = []
    pending_tool_attachments: list[str] = []
    pending_attachment_index: int | None = None
    end = len(rows) if stop is None else stop
    for index in range(start, end):
        row = rows[index]
        if row.get("_deleted"):
            if str(row.get("role", "")).upper() in {"USER", "AGENT"}:
                pending_tool_attachments = []
                pending_attachment_index = None
            continue
        raw_role = str(row.get("role", "")).upper()
        responder = str(row.get("responder", ""))
        role = service._message_role_for_client(raw_role, responder)
        raw_content = str(row.get("_receipt_content", row.get("content", "")))
        is_tool_result = role == "system" and (responder == "tool_result" or responder.startswith("tool_result:"))
        raw_marker = re.search(r"\[/?RAW_RESULT\b", raw_content)
        display_content = raw_content
        if role == "system" and raw_marker:
            if is_tool_result and not raw_marker.group().startswith("[/"):
                display_content = raw_content[:raw_marker.start()].strip()
            else:
                display_content = ""
        if is_tool_result:
            display_content = utils.clean_persona_text(display_content)
            if raw_marker and not re.match(
                r"^(?:🛠️|⚠️|#{1,6}\s*音楽推薦カード|新しい画像を生成しました。)(?:\s|$)",
                display_content,
            ):
                display_content = ""
        content = service._message_content_for_client(display_content, role)
        thoughts = service._message_thoughts_for_client(
            raw_content,
            role,
            include_thoughts=thoughts_enabled,
        )
        attachments = service._message_attachments_for_client(raw_content)
        if is_tool_result and attachments:
            pending_tool_attachments = service._merge_attachment_paths(pending_tool_attachments, attachments)
            pending_attachment_index = row["_global_index"]
            attachments = []
        if role == "system" and raw_marker and not display_content:
            continue
        if role == "user":
            pending_tool_attachments = []
            pending_attachment_index = None
        elif role == "agent" and pending_tool_attachments:
            attachments = service._merge_attachment_paths(pending_tool_attachments, attachments)
            pending_tool_attachments = []
            pending_attachment_index = None
        if not content and not attachments and not thoughts:
            continue
        timestamp, model = service._message_metadata_for_client(raw_content, role)
        message = ChatHistoryPageMessage(
            role=role,
            speaker=responder if role != "user" else "user",
            content=content,
            thoughts=thoughts,
            message_id=service._message_id_for_client(raw_role, responder, raw_content),
            entry_id=_entry_id(row),
            timestamp=timestamp,
            model=model,
            client_message_id=(
                service._client_message_id_for_client(raw_content)
                if role == "user" or service._parse_receipt_content(raw_content)
                else None
            ),
            attachments=attachments,
        )
        projected.append((row["_global_index"], message))

    if pending_tool_attachments:
        attachment_payload = "\n".join(pending_tool_attachments)
        raw_index = pending_attachment_index if pending_attachment_index is not None else (len(rows) - 1)
        # Keep one page entry per raw row whenever a visible tool guide already
        # exists. Otherwise a limit boundary could split two entries with the
        # same raw position and make the second one unreachable by cursor.
        target = next(
            (position for position, (index, message) in enumerate(projected)
             if index == raw_index and message.role == "system"),
            None,
        )
        if target is not None:
            index, message = projected[target]
            projected[target] = (
                index,
                message.model_copy(
                    update={"attachments": service._merge_attachment_paths(message.attachments, pending_tool_attachments)}
                ),
            )
        else:
            row = rows[raw_index] if rows else {"_entry_digest": attachment_payload}
            synthetic = (
                raw_index,
                ChatHistoryPageMessage(
                    role="system",
                    speaker="tool_result",
                    content="",
                    message_id=service._message_id_for_client("SYSTEM", "tool_result", attachment_payload),
                    # This is a second projection of the raw row only when no
                    # visible row exists; distinguish it from the raw entry.
                    entry_id=_entry_id(row, projection_kind="pending_tool_attachments"),
                    attachments=pending_tool_attachments,
                ),
            )
            insert_at = next(
                (i for i, (index, _message) in enumerate(projected) if index > raw_index),
                len(projected),
            )
            projected.insert(insert_at, synthetic)
    return projected


def _user_boundary(row: dict[str, Any]) -> bool:
    # 投影はユーザー行で保留中のツール添付を破棄する。
    return not row.get("_deleted") and row.get("role") == "USER"


def _project_page(
    rows: list[dict[str, Any]], room_id: str, requested_thoughts: bool,
    *, limit: int, before: int | None = None, after: int | None = None,
) -> list[tuple[int, ChatHistoryPageMessage]]:
    window = max(128, limit * 2)
    if after is not None:
        # 直前のユーザー行から照合し、cursorをまたぐ添付を応答へ結合する。
        start = max(0, after)
        while start > 0 and not _user_boundary(rows[start]):
            start -= 1
        stop = min(len(rows), after + 1 + window)
        while True:
            while stop < len(rows) and not _user_boundary(rows[stop]):
                stop += 1
            # 末尾の次のユーザー行は投影に含め、保留添付をここで破棄する。
            project_stop = min(len(rows), stop + 1)
            projected = _project(rows, room_id, requested_thoughts, start=start, stop=project_stop)
            candidates = [item for item in projected if after < item[0] < stop]
            if len(candidates) > limit or stop == len(rows):
                return candidates
            window *= 2
            stop = min(len(rows), stop + window)

    end = len(rows) if before is None else before
    stop = end
    if before is not None:
        # 先のユーザー行までは、前ページ末尾の添付の行き先が変わり得る。
        while stop < len(rows):
            stop += 1
            if _user_boundary(rows[stop - 1]):
                break
    while True:
        start = max(0, end - window)
        while start > 0 and not _user_boundary(rows[start]):
            start -= 1
        projected = _project(rows, room_id, requested_thoughts, start=start, stop=stop)
        candidates = [item for item in projected if item[0] < end]
        if len(candidates) > limit or start == 0:
            return candidates
        window = max(window * 2, end - start + 1)


def _entry_id(row: dict[str, Any], *, projection_kind: str | None = None) -> str:
    from api.chat_execution_log import parse_content
    receipt = parse_content(str(row.get("_receipt_content", "")))
    if receipt and receipt.get("mutation"):
        return receipt["mutation"]["entry_uid"]
    existing = row.get("_entry_id")
    if existing and not projection_kind:
        return str(existing)
    payload = {
        "room": row.get("_room_id", ""),
        "file": row.get("_source_file", ""),
        "ordinal": row.get("_source_index", -1),
        "entry": row.get("_entry_digest", ""),
    }
    if projection_kind:
        payload["projection_kind"] = projection_kind
    return _digest(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    )[:32]


def _cursor_file_states(rows: list[dict[str, Any]], anchor: dict[str, Any]) -> list[dict[str, Any]]:
    anchor_file = anchor["file"]
    anchor_index = int(anchor["ordinal"])
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row["_source_file"] <= anchor_file:
            grouped.setdefault(row["_source_file"], []).append(row)
    states = []
    for name in sorted(grouped):
        entries = grouped[name]
        is_anchor = name == anchor_file
        if is_anchor:
            chosen = next((row for row in entries if row["_source_index"] == anchor_index), None)
            if chosen is None:
                raise HistoryCursorError(code="history_cursor_stale")
            states.append(
                {
                    "name": name,
                    "ordinal": anchor_index,
                    "prefix_bytes": chosen["_prefix_bytes"],
                    "prefix_digest": chosen["_prefix_digest"],
                    "entry_digest": chosen["_entry_digest"],
                    "raw_size": chosen["_raw_size"],
                }
            )
        else:
            last = entries[-1]
            states.append(
                {
                    "name": name,
                    "ordinal": last["_source_index"],
                    "prefix_bytes": last["_prefix_bytes"],
                    "prefix_digest": last["_prefix_digest"],
                    "entry_digest": last["_entry_digest"],
                    "raw_size": last["_raw_size"],
                }
            )
    return states


def _make_cursor(room_id: str, requested_thoughts: bool, effective_thoughts: bool, rows: list[dict[str, Any]], anchor_row: dict[str, Any], kind: str) -> str:
    states = _cursor_file_states(rows, {"file": anchor_row["_source_file"], "ordinal": anchor_row["_source_index"]})
    anchor_state = states[-1]
    payload = {
        "v": _CURSOR_VERSION,
        "room": room_id,
        "requested_thoughts": requested_thoughts is True,
        "effective_thoughts": effective_thoughts is True,
        "kind": kind,
        "anchor": {
            "file": anchor_row["_source_file"],
            "ordinal": anchor_row["_source_index"],
            "entry_digest": anchor_row["_entry_digest"],
            "prefix_bytes": anchor_state["prefix_bytes"],
            "prefix_digest": anchor_state["prefix_digest"],
        },
        # Keep the cursor bounded as the number of old monthly files grows.
        # The aggregate covers every older file's name, ordinal, raw size and
        # prefix digest; the anchor file is represented separately above so it
        # may grow by append after the cursor is issued.
        "files_count": len(states) - 1,
        "files_digest": _state_digest(states[:-1]),
    }
    return _encode_cursor(payload)


def _make_empty_tail_cursor(room_id: str, requested_thoughts: bool, effective_thoughts: bool) -> str:
    return _encode_cursor(
        {
            "v": _CURSOR_VERSION,
            "room": room_id,
            "requested_thoughts": requested_thoughts is True,
            "effective_thoughts": effective_thoughts is True,
            "kind": "tail",
            "empty": True,
            "anchor": {"file": "", "ordinal": -1, "entry_digest": ""},
            "files": [],
        }
    )


def _validate_cursor(payload: dict[str, Any], room_id: str, requested_thoughts: bool, rows: list[dict[str, Any]], *, kind: str) -> int:
    if payload.get("room") != room_id or payload.get("requested_thoughts") is not (requested_thoughts is True):
        raise HistoryCursorError()
    if payload.get("effective_thoughts") is not (_effective_thoughts(room_id, requested_thoughts)[1] is True):
        raise HistoryCursorError("履歴の思考表示設定が変わったため、先頭から再取得してください。")
    if payload.get("kind") not in {kind, "tail"}:
        raise HistoryCursorError("履歴cursorの方向が一致しません。", code="history_cursor_invalid")
    anchor = payload.get("anchor")
    states = payload.get("files")
    if payload.get("empty") is True and kind == "tail" and not states and anchor == {"file": "", "ordinal": -1, "entry_digest": ""}:
        return -1
    if not isinstance(anchor, dict):
        raise HistoryCursorError("履歴cursorの形式が不正です。", code="history_cursor_invalid")
    aggregate_digest = payload.get("files_digest")
    files_count = payload.get("files_count")
    aggregate_format = states is None and isinstance(aggregate_digest, str) and isinstance(files_count, int) and files_count >= 0
    if states is None:
        if not aggregate_format:
            raise HistoryCursorError("履歴cursorの形式が不正です。", code="history_cursor_invalid")
    elif not isinstance(states, list) or not states:
        raise HistoryCursorError("履歴cursorの形式が不正です。", code="history_cursor_invalid")
    anchor_name = anchor.get("file")
    try:
        anchor_ordinal = int(anchor.get("ordinal"))
    except (TypeError, ValueError) as exc:
        raise HistoryCursorError("履歴cursorの形式が不正です。", code="history_cursor_invalid") from exc
    if not _MONTH_RE.fullmatch(str(anchor_name)) or anchor_ordinal < 0:
        raise HistoryCursorError("履歴cursorの形式が不正です。", code="history_cursor_invalid")
    anchor_row = next(
        (row for row in rows if row["_source_file"] == anchor_name and row["_source_index"] == anchor_ordinal),
        None,
    )
    if anchor_row is None or anchor_row["_entry_digest"] != anchor.get("entry_digest"):
        raise HistoryCursorError()
    current_names = sorted({row["_source_file"] for row in rows})
    if aggregate_format:
        current_names_through_anchor = [name for name in current_names if name <= str(anchor_name)]
        if len(current_names_through_anchor) != files_count + 1:
            raise HistoryCursorError()
        current_states = _cursor_file_states(
            rows,
            {"file": str(anchor_name), "ordinal": anchor_ordinal},
        )
        if _state_digest(current_states[:-1]) != aggregate_digest:
            raise HistoryCursorError()
        prefix_bytes = anchor.get("prefix_bytes")
        prefix_digest = anchor.get("prefix_digest")
        if not isinstance(prefix_bytes, int) or prefix_bytes < 0 or not isinstance(prefix_digest, str):
            raise HistoryCursorError("履歴cursorの形式が不正です。", code="history_cursor_invalid")
        current_anchor_state = current_states[-1]
        if current_anchor_state["prefix_bytes"] < prefix_bytes or current_anchor_state["prefix_digest"] != prefix_digest:
            raise HistoryCursorError()
        return anchor_row["_global_index"]

    names = [str(item.get("name", "")) for item in states if isinstance(item, dict)]
    if not names or current_names[: len(names)] != names:
        raise HistoryCursorError()
    for state in states:
        if not isinstance(state, dict):
            raise HistoryCursorError("履歴cursorの形式が不正です。", code="history_cursor_invalid")
        name = state.get("name")
        prefix_bytes = state.get("prefix_bytes")
        digest = state.get("prefix_digest")
        if not isinstance(name, str) or not _MONTH_RE.fullmatch(name) or not isinstance(prefix_bytes, int) or prefix_bytes < 0 or not isinstance(digest, str):
            raise HistoryCursorError("履歴cursorの形式が不正です。", code="history_cursor_invalid")
        matching = [row for row in rows if row["_source_file"] == name]
        if not matching:
            raise HistoryCursorError()
        # Only the anchor file may grow after the cursor was issued. Older files
        # changing at all would make an ordinal-based page silently skip entries.
        current_end = max(row["_prefix_bytes"] for row in matching)
        current_raw_size = matching[0]["_raw_size"]
        if name != anchor_name and current_raw_size != state.get("raw_size"):
            raise HistoryCursorError()
        if current_end < prefix_bytes:
            raise HistoryCursorError()
        check_row = next((row for row in matching if row["_source_index"] == state.get("ordinal")), None)
        if check_row is None or check_row["_entry_digest"] != state.get("entry_digest"):
            raise HistoryCursorError()
        if check_row["_prefix_digest"] != digest:
            raise HistoryCursorError()
    return anchor_row["_global_index"]


def get_history_page(
    room_id: str,
    *,
    limit: int = 50,
    before_cursor: str | None = None,
    after_cursor: str | None = None,
    include_thoughts: bool = False,
) -> ChatHistoryPageResponse:
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50")
    if before_cursor and after_cursor:
        raise ValueError("before_cursor and after_cursor are mutually exclusive")
    # Room validation stays in the existing service boundary.
    from api import service

    service._require_room(room_id)
    requested_thoughts, effective_thoughts = _effective_thoughts(room_id, include_thoughts)
    _room_dir, files = _room_and_log_files(room_id)
    direction = "initial"
    anchor_index: int | None = None
    cursor_payload: dict[str, Any] | None = None
    if before_cursor:
        direction = "before"
        cursor_payload = _decode_cursor(before_cursor)
    elif after_cursor:
        direction = "after"
        cursor_payload = _decode_cursor(after_cursor)

    cached_candidates: list[tuple[int, ChatHistoryPageMessage]] | None = None
    if not files:
        rows: list[dict[str, Any]] = []
    elif direction == "initial":
        months: list[dict[str, Any] | None] = [None] * len(files)
        for idx in range(len(files) - 1, -1, -1):
            months[idx] = _read_month(room_id, files[idx])
            partial_rows = _flatten([m for m in months[idx:] if m is not None])
            if not partial_rows:
                continue
            candidates = _project_page(partial_rows, room_id, requested_thoughts, limit=limit)
            if len(candidates) > limit or idx == 0:
                for old_idx in range(idx):
                    months[old_idx] = _read_month_summary(room_id, files[old_idx])
                old_offset = sum(len(months[old_idx]["entries"]) for old_idx in range(idx) if months[old_idx] is not None)
                cached_candidates = [(pos + old_offset, msg) for pos, msg in candidates]
                break
        rows = _flatten([m for m in months if m is not None])
    elif direction == "after":
        anchor_file = str((cursor_payload or {}).get("anchor", {}).get("file") or "")
        anchor_pos = next((i for i, path in enumerate(files) if path.name == anchor_file), None)
        if anchor_pos is None:
            # 空cursorや削除済みファイル時は検証へ渡すため全件（軽量サマリ含む）を用意する。
            months = [_read_month(room_id, path) for path in files]
            rows = _flatten(months)
        else:
            months = [None] * len(files)
            for idx in range(anchor_pos, len(files)):
                months[idx] = _read_month(room_id, files[idx])
            for old_idx in range(anchor_pos):
                months[old_idx] = _read_month_summary(room_id, files[old_idx])
            rows = _flatten([m for m in months if m is not None])
    else:
        anchor_file = str((cursor_payload or {}).get("anchor", {}).get("file") or "")
        anchor_pos = next((i for i, path in enumerate(files) if path.name == anchor_file), None)
        if anchor_pos is None:
            months = [_read_month(room_id, path) for path in files]
            rows = _flatten(months)
        else:
            months = [None] * len(files)
            for idx in range(anchor_pos, -1, -1):
                months[idx] = _read_month(room_id, files[idx])
                partial_rows = _flatten([m for m in months[idx : anchor_pos + 1] if m is not None])
                anchor_in_partial = next(
                    (
                        r["_global_index"]
                        for r in partial_rows
                        if r["_source_file"] == anchor_file
                        and r["_source_index"] == cursor_payload.get("anchor", {}).get("ordinal")
                    ),
                    None,
                )
                if anchor_in_partial is not None:
                    candidates = _project_page(partial_rows, room_id, requested_thoughts, limit=limit, before=anchor_in_partial)
                    if len(candidates) > limit or idx == 0:
                        for old_idx in range(idx):
                            months[old_idx] = _read_month_summary(room_id, files[old_idx])
                        break
            for tail_idx in range(anchor_pos + 1, len(files)):
                months[tail_idx] = _read_month_summary(room_id, files[tail_idx])
            rows = _flatten([m for m in months if m is not None])

    # Validate a supplied cursor before any empty/filtered-only early return.
    # A deleted or emptied log must produce stale, never an apparently valid
    # empty page that would make the UI silently lose older messages.
    if before_cursor:
        anchor_index = _validate_cursor(cursor_payload, room_id, requested_thoughts, rows, kind="older")
    elif after_cursor:
        anchor_index = _validate_cursor(cursor_payload, room_id, requested_thoughts, rows, kind="tail")
        # 過去月がサマリのみの場合、has_older 判定に必要な最小限の過去月だけフルパースで補う。
        if files and any(r.get("_summary_only") for r in rows):
            non_summary_start = next((i for i, r in enumerate(rows) if not r.get("_summary_only")), 0)
            if non_summary_start > 0:
                candidates_check = _project_page(rows, room_id, requested_thoughts, limit=limit, after=anchor_index)
                page_check = candidates_check[:limit]
                first_check = page_check[0][0] if page_check else None
                if first_check is not None:
                    # 非サマリ行内に可視な先行行があるか確認し、無ければサマリ月を逆順に1つずつ展開する。
                    has_local_older = any(
                        idx >= non_summary_start
                        for idx, _ in _project_page(rows, room_id, requested_thoughts, limit=1, before=first_check)
                    )
                    if not has_local_older:
                        anchor_file = str((cursor_payload or {}).get("anchor", {}).get("file") or "")
                        anchor_pos = next((i for i, path in enumerate(files) if path.name == anchor_file), 0)
                        for idx in range(anchor_pos - 1, -1, -1):
                            months[idx] = _read_month(room_id, files[idx])
                            rows = _flatten([m for m in months if m is not None])
                            anchor_index = _validate_cursor(cursor_payload, room_id, requested_thoughts, rows, kind="tail")
                            candidates_retry = _project_page(rows, room_id, requested_thoughts, limit=limit, after=anchor_index)
                            first_retry = candidates_retry[0][0] if candidates_retry[:limit] else None
                            if first_retry is not None:
                                non_sum_now = next((i for i, r in enumerate(rows) if not r.get("_summary_only")), 0)
                                if any(i >= non_sum_now for i, _ in _project_page(rows, room_id, requested_thoughts, limit=1, before=first_retry)):
                                    break
    if not rows:
        tail = None
        if not before_cursor and not after_cursor:
            tail = _make_empty_tail_cursor(room_id, requested_thoughts, effective_thoughts)
        elif direction == "after" and anchor_index == -1:
            tail = after_cursor
        return ChatHistoryPageResponse(room_id=room_id, messages=[], tail_cursor=tail, has_older=False, has_newer=False)
    candidates = cached_candidates if cached_candidates is not None else _project_page(
        rows, room_id, requested_thoughts, limit=limit,
        before=anchor_index if direction == "before" else None,
        after=anchor_index if direction == "after" else None,
    )
    page = candidates[:limit] if direction == "after" else candidates[-limit:]

    # 編集用tokenは返す行だけに発行する。添付の結合などの表示投影が
    # 確定してから、その時点の可視内容で編集可否を判定する。
    from api.chat_message_mutations import get_edit_token

    messages = []
    for index, message in page:
        message.edit_token = get_edit_token(room_id, rows[index], message)
        if not message.edit_token:
            message.delete_token = get_edit_token(room_id, rows[index], message, for_delete=True)
        messages.append(message)
    first_idx = page[0][0] if page else None
    last_idx = page[-1][0] if page else None
    older_cursor = None
    tail_cursor = None
    has_older = False
    has_newer = False
    if first_idx is not None:
        if direction == "after":
            # 応答の既存契約どおり、新着行より古い可視行の有無も返す。
            has_older = bool(_project_page(rows, room_id, requested_thoughts, limit=1, before=first_idx))
        else:
            has_older = len(candidates) > len(page)
        if has_older:
            older_row = rows[first_idx]
            # If the first displayed row is separated from its raw predecessor
            # by filtered entries, its raw position remains the safe boundary.
            older_cursor = _make_cursor(room_id, requested_thoughts, effective_thoughts, rows, older_row, "older")
    if direction == "initial":
        # Initial tail is explicitly the end of the full raw snapshot, even if
        # the tail consists only of filtered system/RAW entries.
        tail_cursor = _make_cursor(room_id, requested_thoughts, effective_thoughts, rows, rows[-1], "tail")
    elif direction == "after":
        if last_idx is not None:
            tail_cursor = _make_cursor(room_id, requested_thoughts, effective_thoughts, rows, rows[last_idx], "tail")
            has_newer = len(candidates) > len(page)
        else:
            tail_cursor = after_cursor
            has_newer = False
    # A before-page is intentionally not a tail window. The caller retains the
    # tail cursor from its original latest page while prepending older rows.
    if direction == "before":
        tail_cursor = None
        has_newer = False
    return ChatHistoryPageResponse(
        room_id=room_id,
        messages=messages,
        older_cursor=older_cursor,
        tail_cursor=tail_cursor,
        has_older=has_older,
        has_newer=has_newer,
    )
