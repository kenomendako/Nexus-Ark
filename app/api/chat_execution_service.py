"""明示context付きテキスト送信の厳密保存。生成・toolの途中再実行は提供しない。"""
from __future__ import annotations

import datetime
import hashlib
import json
import logging
from pathlib import Path
import re
from typing import Any

import chat_latency
from api import service
from api import appearance_images, avatar_cheek_context, avatar_hand_context, avatar_hand_offer, avatar_touch_journal, chat_food_reservation
from api.chat_attachment_limits import MAX_TURN_ATTACHMENT_BYTES, MAX_USER_ATTACHMENT_BYTES, MAX_USER_ATTACHMENTS
from api.chat_execution_log import (
    GROUP_METADATA, MAX_REPLY_ATTACHMENTS, MAX_REPLY_ATTACHMENT_SIZE, ChatLogError,
    append_once, has_request_evidence, make_entry, parse_content,
    validate_prepared_entries, verify_entries, verify_entry,
)
from api.chat_execution_store import ChatExecutionError, ChatExecutionStore, current_owner, owner_alive
from api.schemas import ChatRequest, ChatResponse, describe_avatar_touch
from file_lock_utils import safe_text_read

logger = logging.getLogger(__name__)

_PRESTART_PROTOCOL = "opaque-agent-v2-prestart"

_ID = re.compile(r"[A-Za-z0-9_.:-]{1,200}\Z")
_TOUCH_WORD = re.compile(r"撫で|なで|つつ|つんつん|触れ|触っ|タッチ|長押し|握っ|握ら|ぎゅっと|握り返|手を差し出|手をつな|手を繋")
_RECALL_WORD = re.compile(r"覚え|おぼえ|思い出|振り返|何回|何時|いつ|どこ|どんな")
_ATTACHMENT_LIMIT = MAX_USER_ATTACHMENT_BYTES

# 旧本体のMultimodalTextboxで受け付ける拡張子。アップロード時は拡張子だけを
# 信頼せず、画像/PDFは実体を検査してから受領記録へ入れる。
_ATTACHMENT_MEDIA_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp",
    ".apng": "image/png", ".tif": "image/tiff", ".tiff": "image/tiff", ".avif": "image/avif",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg",
    ".oga": "audio/ogg", ".opus": "audio/ogg", ".webm": "video/webm", ".m4a": "audio/mp4",
    ".aac": "audio/aac", ".flac": "audio/flac", ".aiff": "audio/aiff",
    ".mp4": "video/mp4", ".mov": "video/quicktime", ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo", ".mpeg": "video/mpeg", ".mpg": "video/mpeg",
    ".pdf": "application/pdf",
    ".txt": "text/plain", ".md": "text/markdown", ".markdown": "text/markdown",
    ".py": "text/x-python", ".js": "text/javascript", ".ts": "text/typescript",
    ".json": "application/json", ".html": "text/html", ".htm": "text/html",
    ".css": "text/css", ".csv": "text/csv", ".xml": "application/xml",
    ".yaml": "text/yaml", ".yml": "text/yaml", ".toml": "text/plain",
    ".c": "text/x-c", ".h": "text/x-c", ".cpp": "text/x-c",
    ".java": "text/x-java-source", ".rs": "text/x-rust",
}

def attachment_media_type(filename: str | Path) -> str:
    """Use the stored suffix, so upload and receipt checks agree after reload."""
    suffix = Path(filename or "upload").suffix.lower()
    media_type = _ATTACHMENT_MEDIA_TYPES.get(suffix)
    if media_type is None:
        raise ValueError("対応していない添付形式です。画像・音声・動画・PDF・テキスト・Markdown・コードを選んでください。")
    return media_type


def _verify_attachment_bytes(path: Path, media_type: str) -> bytes:
    data = path.read_bytes()
    if not data:
        raise ValueError("空の添付ファイルは送信できません。")
    if media_type.startswith("image/"):
        try:
            from PIL import Image
            with Image.open(path) as image:
                image.verify()
        except Exception as exc:
            raise ValueError("画像の内容を確認できません。") from exc
    elif media_type.startswith(("audio/", "video/")):
        import filetype

        kind = filetype.guess(data)
        if kind is None or not kind.mime.startswith(("audio/", "video/")):
            raise ValueError("音声・動画ファイルの内容を確認できません。")
    elif media_type == "application/pdf":
        if not data.startswith(b"%PDF-"):
            raise ValueError("PDFの内容を確認できません。")
    elif b"\x00" in data:
        raise ValueError("テキストとして読み取れませんでした。")
    return data


def attachment_metadata(path: Path, *, size_limit: int = _ATTACHMENT_LIMIT) -> dict[str, Any]:
    resolved = path.resolve(strict=True)
    try:
        if resolved.stat().st_size > size_limit:
            raise ValueError(f"添付ファイルは{size_limit // (1024 * 1024)}MiB以下にしてください。")
    except OSError as exc:
        raise ValueError("添付ファイルを確認できません。") from exc
    media_type = attachment_media_type(resolved)
    data = _verify_attachment_bytes(resolved, media_type)
    if len(data) > size_limit:
        raise ValueError(f"添付ファイルは{size_limit // (1024 * 1024)}MiB以下にしてください。")
    return {"path": resolved, "digest": hashlib.sha256(data).hexdigest(),
            "media_type": media_type, "size": len(data)}


def _avatar_touch_recall(room: str, request: ChatRequest, record: dict, *,
                         attached_hand_ids: tuple[str, ...] = ()) -> str | None:
    if (request.source != "desktop_ui" or record["manifest"].get("principal") != "owner"
            or not (_TOUCH_WORD.search(request.message) and _RECALL_WORD.search(request.message))):
        return None
    reference_time = datetime.datetime.fromisoformat(record["accepted_at"])
    try:
        events = avatar_touch_journal.older_today(room, reference_time)
        hands = [event for event in avatar_hand_offer.today_before(room, reference_time)
                 if event["operation_id"] not in attached_hand_ids]
    except (OSError, ValueError, RuntimeError):
        # 記録が取得できなくても通常会話を進める。未取得を空の記録とは扱わない。
        return "【ユーザーからのタッチ記録】今日は以前の記録を確認できませんでした。"
    if not events and not hands:
        return None
    lines = (["【今日のユーザーからのタッチ記録】この会話と同じルームの、送信より30分を超えて前の記録です。"]
             if events else [])
    for event in events:
        start = event.started_at.astimezone().strftime("%H:%M")
        end = event.ended_at.astimezone().strftime("%H:%M")
        time_label = start if start == end else f"{start}〜{end}"
        duration = f"、合計約{event.duration_ms / 1000:.1f}秒" if event.duration_ms >= 100 else ""
        lines.append(f"- {time_label}ごろ、{describe_avatar_touch(event)}（{event.count}回{duration}）。")
    if hands:
        lines.append("【今日の手を差し出した記録】")
        for event in hands:
            at = datetime.datetime.fromisoformat(event["offered_at"]).astimezone().strftime("%H:%M")
            outcome = {"returned": "ペルソナは握り返した。", "declined": "ペルソナは見送った。",
                       "off": "", "pending": "判断は未確定。", "undetermined": "判断は未確定。"}
            lines.append(f"- {at}ごろ、ユーザーが手を差し出した。" + outcome[event["result"]])
    return "\n".join(lines)


def _validate_attachments(root: Path, attachments: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Verify uploaded files before claiming the receipt, preserving selection order."""
    if attachments in (None, []):
        return [], []
    if not isinstance(attachments, list) or len(attachments) > MAX_USER_ATTACHMENTS:
        raise ChatExecutionError("invalid_attachment", f"添付は最大{MAX_USER_ATTACHMENTS}件です。", status_code=422)
    metadata, paths = [], []
    total = 0
    for raw in attachments:
        item, path = _validate_attachment(root, raw)
        if path in paths:
            raise ChatExecutionError("invalid_attachment", "同じ添付参照が重複しています。", status_code=422)
        total += item["size"]
        if total > MAX_TURN_ATTACHMENT_BYTES:
            raise ChatExecutionError("invalid_attachment", "添付は1回の送信につき合計50MiBまでです。", status_code=422)
        paths.append(path)
        metadata.append(item)
    return metadata, paths


def _ensure_attachment_model_support(room: str, metadata: list[dict[str, Any]], *, allow_anthropic_pdf: bool = False) -> dict[str, str]:
    """Check the effective connection before creating a durable chat receipt."""
    settings = service.config_manager.get_effective_settings(room)
    provider = str(service.config_manager.get_active_provider(room) or "").strip()
    model = str(settings.get("model_name") or service.config_manager.get_current_global_model() or "").strip()
    normalized_provider = provider.lower()
    normalized_model = model.lower()
    names = [Path(str(item.get("path", ""))).name for item in metadata]
    unsupported_names: list[str] = []
    reason = ""
    binary_parts = [
        item for item in metadata
        if str(item["media_type"]).startswith(("audio/", "video/")) or item["media_type"] == "application/pdf"
    ]
    if any(token in normalized_model for token in ("embedding", "imagen", "veo")):
        unsupported_names = names
        reason = "このモデルは会話用の添付を受け付けません"
    elif "text-only" in normalized_model or "text_only" in normalized_model:
        unsupported_names = [Path(str(item["path"])).name for item in metadata
                             if item in binary_parts or str(item["media_type"]).startswith("image/")]
        reason = "このモデルは画像・音声・動画・PDFを扱えません"
    elif not ("google" in normalized_provider or "gemini" in normalized_provider):
        pdf_supported = allow_anthropic_pdf and normalized_provider == "anthropic"
        unsupported_names = [Path(str(item["path"])).name for item in binary_parts
                             if not pdf_supported or item["media_type"] != "application/pdf"]
        reason = "この接続先では該当する添付形式を扱えません"
    if unsupported_names:
        raise ChatExecutionError(
            "attachment_model_unsupported",
            f"添付を送信できません（{', '.join(unsupported_names)}）。{reason}。モデル・API接続を確認してください。",
            status_code=422,
        )
    return {"provider": provider, "model": model}


def check_attachment_support(room: str, attachments: Any) -> dict[str, Any]:
    """Validate uploaded attachment paths without creating a send receipt."""
    root, _ = _resources(room)
    metadata, _ = _validate_attachments(root, attachments)
    selected = _ensure_attachment_model_support(room, metadata)
    return {"ready": True, **selected, "attachments": metadata}


def _validate_attachment(root: Path, raw: Any) -> tuple[dict[str, Any], str]:
    raw = raw.strip() if isinstance(raw, str) else ""
    if not raw:
        raise ChatExecutionError("invalid_attachment", "添付ファイルを確認できません。", status_code=422)
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute() and not candidate.resolve().is_relative_to(root):
        candidate = root / candidate
    upload_root = (root / "attachments" / "api_uploads").resolve(strict=False)
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(upload_root)
        relative = resolved.relative_to(root).as_posix()
    except (OSError, RuntimeError, ValueError) as exc:
        raise ChatExecutionError("invalid_attachment", "添付ファイルのルーム境界を確認できません。", status_code=422) from exc
    if not resolved.is_file():
        raise ChatExecutionError("invalid_attachment", "添付ファイルが見つかりません。", status_code=422)
    try:
        item = attachment_metadata(resolved)
    except ValueError as exc:
        raise ChatExecutionError("invalid_attachment", str(exc), status_code=422) from exc
    item["path"] = relative
    return item, str(resolved)


def _reply_attachment(root: Path, path: str) -> dict:
    resolved = appearance_images._resolve_in_room(root, path)
    verified = appearance_images._read_verified(root, resolved)
    if len(verified.content) > MAX_REPLY_ATTACHMENT_SIZE:
        raise ValueError("reply image exceeds receipt size limit")
    return {"path": resolved.relative_to(root).as_posix(),
            "digest": hashlib.sha256(verified.content).hexdigest(),
            "media_type": verified.media_type, "size": len(verified.content)}


def _reply_attachments(root: Path, paths: list[str]) -> list[dict]:
    metadata = {}
    for path in paths[:MAX_REPLY_ATTACHMENTS]:
        try:
            item = _reply_attachment(root, path)
        except (appearance_images._ImageProblem, OSError, ValueError, RuntimeError):
            # 不正・削除済みの参照があっても、保存できる本文や他の画像を届ける。
            logger.warning("会話の返答に含まれる画像を検証できないため、その画像を除いて保存します。")
            continue
        metadata.setdefault(item["path"], item)
    return list(metadata.values())


def _response_from_entry(record: dict, entry: dict) -> ChatResponse:
    parsed = parse_content(entry["content"])
    if not parsed:
        raise ChatLogError("log_receipt_invalid", "保存済み応答の識別情報を確認できません。")
    metadata = dict(record["response_metadata"])
    paths = [item["path"] for item in parsed.get("attachments", [])]
    if metadata.get("attachments", []) != paths:
        raise ChatLogError("log_receipt_invalid", "保存済み応答と添付画像が一致しません。")
    reply = service._message_content_for_client(entry["content"], "agent")
    metadata.update(reply=reply, attachments=paths)
    return ChatResponse(**metadata)


def _attachments_from_payload(root: Path, payload: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Re-open the exact receipt attachment bytes before a limited restart."""

    metadata = payload.get("attachments", [])
    if not isinstance(metadata, list):
        raise ChatExecutionError("prestart_proof_unavailable", "添付の保存証拠を確認できません。")
    paths = [item.get("path") for item in metadata if isinstance(item, dict)]
    if len(paths) != len(metadata):
        raise ChatExecutionError("prestart_proof_unavailable", "添付の保存証拠を確認できません。")
    normalized, absolute = _validate_attachments(root, paths)
    if normalized != metadata:
        raise ChatExecutionError("prestart_proof_unavailable", "添付画像が保存時から変更されています。")
    return normalized, absolute


def _validate_id(value: str) -> None:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ChatExecutionError("invalid_request_id", "送信IDの形式が不正です。", status_code=422)


def _resources(room: str):
    service._require_room(room)
    log_file, *_ = service.room_manager.get_room_files_paths(room)
    if not log_file:
        raise ChatExecutionError("log_path_unavailable", "保存先を確認できません。", status_code=503)
    # file自体のsymlinkを先にresolveすると、転送先を別roomのrootと誤認してしまう。
    path = Path(log_file).absolute()
    root = (path.parent.parent if path.parent.name == service.constants.LOGS_DIR_NAME else path.parent).resolve()
    if not path.resolve().is_relative_to(root):
        raise ChatExecutionError("log_path_invalid", "保存先がルーム外を指しています。", status_code=503)
    return root, ChatExecutionStore(root)


def recovery_context(room: str) -> dict:
    _, store = _resources(room)
    return {"room_id": room, "recovery_context": store.context(), "protocol_version": 2,
            "features": ["text_receipts", "request_state", "completed_replay", "response_projection", "prestart_restart", "retained_continuation"]}


def _legacy_seen(root: Path, request_id: str) -> bool:
    # utils.load_chat_logはlegacy移行を書き込むことがある。状態GETでは直接読取だけにする。
    from api.chat_history_pagination import list_conversation_log_files

    paths = list_conversation_log_files(root / "logs")
    if (root / "log.txt").exists():
        paths.append(root / "log.txt")
    for path in paths:
        if not path.resolve().is_relative_to(root):
            raise ChatExecutionError("log_path_invalid", "保存先の境界を確認できません。", status_code=503)
        if has_request_evidence(safe_text_read(str(path)), request_id):
            return True
    return False


def _base_state(room: str, request_id: str, context: str) -> dict:
    return {"room_id": room, "client_message_id": request_id, "recovery_context": context,
            "revision": 0, "state": "not_received", "reason_code": "receipt_not_found", "response_saved": False,
            "response_message_id": None, "resume_kind": "none", "outcome_unknown_count": 0,
            "postprocessing": False, "next_poll_after_ms": 1500, "response": None}


def _saved_response(root: Path, record: dict) -> ChatResponse:
    references = [record["user_reference"], *record.get("response_references", []), record["agent_reference"]]
    agent = verify_entries(root, references)[-1]
    return _response_from_entry(record, agent)


def _prepared_references(record: dict) -> list[dict]:
    references = []
    for entry in record.get("response_entries", []):
        role, speaker = entry["header"][3:].split(":", 1)
        references.append({"path": record["log_path"], "header": entry["header"], "digest": entry["digest"],
                           "request_id": entry["request_id"], "recovery_context": entry["recovery_context"],
                           "role_key": entry["role_key"],
                           "message_id": service._message_id_for_client(role, speaker, entry["content"])})
    return references


def _validate_outbox(root: Path, room: str, record: dict) -> None:
    """投影の案内・claim・開始より前に保存済み入力と準備済み応答を束縛する。"""
    try:
        user = verify_entry(root, record["user_reference"])
        if (user["request_id"] != record["request_id"] or user["recovery_context"] != record["recovery_context"]
                or user["role_key"] != "user" or user["header"] != "## USER:user"
                or user["digest"] != record["manifest"]["user_digest"]
                or record["user_reference"]["path"] != record["log_path"]):
            raise ValueError("saved input does not match receipt")
        entries = validate_prepared_entries(root, record["log_path"], record["response_entries"])
        keys = set()
        group = record["manifest"]["input"].get("group")
        allowed = {room, *group["participants"]} if group else set()
        for index, entry in enumerate(entries):
            key = entry["role_key"]
            if (entry["request_id"] != record["request_id"] or entry["recovery_context"] != record["recovery_context"]
                    or key in keys):
                raise ValueError("prepared entry does not match receipt")
            keys.add(key)
            if group:
                if key != f"group-agent:{index}" or entry["header"].removeprefix("## AGENT:") not in allowed:
                    raise ValueError("invalid prepared group speaker")
            elif index == len(entries) - 1:
                if key != "agent" or entry["header"] != f"## AGENT:{room}":
                    raise ValueError("prepared response has no matching agent")
            elif not re.fullmatch(r"tool:\d+", key) or not entry["header"].startswith("## SYSTEM:tool_result"):
                raise ValueError("invalid prepared tool result")
        response = _response_from_entry(record, entries[-1])
        if response.room_id != room or response.client_message_id != record["request_id"]:
            raise ValueError("prepared response metadata does not match receipt")
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise ChatExecutionError("prepared_response_invalid", "準備済み応答の保存内容を確認できません。", status_code=409) from exc


def _fingerprint(payload):
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _owner_stopped(record):
    return record.get("owner_released") is True or owner_alive(record.get("owner")) is False


def _user_reference(record):
    user = record["manifest"]["user_entry"]
    return {"path": record["manifest"]["log_path"], "header": user["header"], "digest": user["digest"],
            "request_id": user["request_id"], "recovery_context": user["recovery_context"], "role_key": "user",
            "message_id": service._message_id_for_client("USER", "user", user["content"])}


def _validate_prestart(root, room, record):
    try:
        manifest = record["manifest"]
        if (manifest["instrumentation_version"] != _PRESTART_PROTOCOL or not isinstance(manifest["principal"], str) or not manifest["principal"]
                or record["state"] not in {"accepted", "user_saved", "failed"}
                or record.get("generation_started", False) is not False
                or record.get("continuation_acknowledged", False) is not False):
            raise ValueError("not an eligible prestart receipt")
        payload = manifest["input"]
        required = {"version", "principal", "message", "user_id", "source", "attachments"}
        if payload["version"] == 4:
            required.add("group")
        if payload["version"] == 3:
            required.add("avatar_touches")
        if (set(payload) != required or payload["version"] not in {1, 2, 3, 4}
                or payload["principal"] != manifest["principal"]
                or (payload["version"] == 3 and (payload["principal"] != "owner" or not payload["avatar_touches"]))
                or (payload["version"] == 4 and (payload["principal"] != "owner" or not payload["group"]))
                or (payload["version"] in {1, 4} and payload["attachments"] != [])
                or _fingerprint(payload) != record["fingerprint"]
                or not isinstance(manifest["skip_tool_execution"], bool)):
            raise ValueError("saved input mismatch")
        if payload["version"] in {1, 4}:
            attachment_metadata, attachment_paths = [], []
        else:
            attachment_metadata, attachment_paths = _attachments_from_payload(root, payload)
        request = ChatRequest(message=payload["message"], user_id=payload["user_id"], source=payload["source"],
                              attachments=attachment_paths, client_message_id=record["request_id"],
                              recovery_context=record["recovery_context"], avatar_touches=payload.get("avatar_touches", []),
                              group=payload.get("group"))
        request._owner_project_read = manifest["principal"] == "owner"
        if not request.message.strip() and not request.attachments:
            raise ValueError("empty input")
        relative = manifest["log_path"]
        user = validate_prepared_entries(root, relative, [manifest["user_entry"]])[0]
        parsed = parse_content(user["content"])
        if (user["request_id"] != record["request_id"] or user["recovery_context"] != record["recovery_context"]
                or user["header"] != "## USER:user" or user["role_key"] != "user"
                or user["digest"] != manifest["user_digest"] or parsed["body"] != request.message
                or parsed.get("attachments", []) != attachment_metadata):
            raise ValueError("saved user entry mismatch")
        reference = _user_reference(record)
        if record.get("user_reference"):
            if record["user_reference"] != reference:
                raise ValueError("user reference mismatch")
            verify_entry(root, reference)
        elif record.get("user_write_started") or record["state"] == "user_saved":
            # 追記前の中断と、削除済みUSERを区別できない場合は再作成しない。
            verify_entry(root, reference)
        return request, user, relative
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise ChatExecutionError("prestart_proof_unavailable", "元入力・保存先・未開始を確認できないため、保留を維持します。") from exc


def _describe_recovery(root, room, record, view):
    continued = record.get("continuation_acknowledged") is True
    view.update(continuation_acknowledged=continued, can_continue=False,
                request_preview="", recovery_message="")
    if continued:
        manifest = record.get("manifest")
        if (isinstance(manifest, dict) and manifest.get("instrumentation_version") == _PRESTART_PROTOCOL
                and manifest.get("principal") == "owner"
                and record["state"] in {"accepted", "user_saved", "failed"}
                and record.get("generation_started", False) is False
                and isinstance(manifest.get("input"), dict)
                and manifest["input"].get("avatar_touches")):
            view["avatar_touches_retryable"] = True
        view["recovery_message"] = "前の要求は未解決の記録として保持しています。新しい入力だけを送信できます。"
        view["resume_kind"] = "none"
        return
    stopped = _owner_stopped(record)
    manifest = record.get("manifest")
    known = isinstance(manifest, dict) and manifest.get("instrumentation_version") in {_PRESTART_PROTOCOL, "opaque-agent-v1"}
    if known:
        saved = manifest.get("input", {})
        if isinstance(saved, dict) and isinstance(saved.get("message"), str):
            view["request_preview"] = saved["message"][:1000]
    if not stopped:
        view["recovery_message"] = "応答を処理中です。しばらくお待ちください。"
        return
    if known and record["state"] == "response_ready" and view["state"] == "response_unavailable":
        view["can_continue"] = True
        view["recovery_message"] = (
            "前の応答を復元できません。「会話を続ける」を選ぶと、前の送信は未解決のまま残り、"
            "再送や再生成をせずに新しい発言を送れます。"
        )
        return
    if known and record["state"] in {"accepted", "user_saved", "failed", "running", "postprocessing", "outcome_unknown"}:
        view["can_continue"] = True
        view["recovery_message"] = "前回の送信結果を確認できませんでした。新しい発言から会話を続けられます。"
    if known and record["state"] in {"accepted", "user_saved", "failed"} and manifest.get("principal") == "owner":
        try:
            _validate_prestart(root, room, record)
            view["resume_kind"] = "restart_generation"
            view["recovery_message"] = "未開始の送信があります。必要ならここから再開できます。"
        except ChatExecutionError:
            view["recovery_message"] = "前回の送信を再開できないため、新しい発言から会話を続けられます。"


def _public_state(root: Path, room: str, context: str, record: dict) -> dict:
    from api.chat_message_regeneration import _is_regeneration, public_receipt
    if _is_regeneration(record):
        return public_receipt(room, context, record)
    view = _base_state(room, record["request_id"], context)
    stored = record["state"]
    state = stored
    released = record.get("owner_released", False)
    owner = record["owner"]
    local = current_owner()
    # 同じプロセス内では、OSが返す作成時刻の変動に依存せず実行中scopeを照合できる。
    same_process = owner["pid"] == local["pid"] and owner["instance"] == local["instance"]
    if released:
        alive = False
    elif same_process:
        alive = True
    else:
        alive = owner_alive(owner)
    inactive_here = False
    if same_process and not record.get("resume_action_id"):
        from api.lite_runtime_controls import get_active_lite_requests
        inactive_here = not any(item.request_id == record["request_id"] for item in get_active_lite_requests(room))
        if inactive_here and stored in {"accepted", "user_saved", "running", "postprocessing"}:
            # 台帳読取後にexecutorが完了・scope終了した場合は、古いsnapshotで
            # outcome_unknownを確定させず、終了前に保存された最新revisionを読む。
            latest = ChatExecutionStore(root).get(record["request_id"], context)
            if latest and latest["revision"] != record["revision"]:
                return _public_state(root, room, context, latest)
    if stored in {"accepted", "user_saved"} and (released or alive is False or inactive_here):
        state = "interrupted"
    elif stored in {"running", "postprocessing"} and (released or alive is False or inactive_here):
        state = "outcome_unknown"
    view.update(state=state, revision=record["revision"], reason_code=record.get("reason_code", state),
                outcome_unknown_count=1 if state == "outcome_unknown" else 0,
                postprocessing=stored == "postprocessing" or record.get("local_effects_pending", False))
    candidate = record
    if stored == "response_ready":
        try:
            _validate_outbox(root, room, record)
        except ChatExecutionError:
            view.update(state="response_unavailable", reason_code="prepared_response_invalid")
        if view["state"] != "response_unavailable" and record.get("projection_started"):
            # AGENT保存後・台帳commit前に止まった窓も、実ログのdigestを読取照合する。
            references = _prepared_references(record)
            if references:
                candidate = {**record, "response_references": references, "agent_reference": references[-1]}
                view.update(state="postprocessing", postprocessing=True, reason_code="local_effects_not_started")
    if candidate.get("agent_reference"):
        try:
            response = _saved_response(root, candidate)
            view.update(response_saved=True, response_message_id=candidate["agent_reference"]["message_id"],
                        response=response.model_dump(mode="json"))
        except (ChatLogError, OSError, KeyError):
            view.update(state="response_unavailable", reason_code="saved_log_unavailable")
    if stored == "response_ready" and view["state"] != "response_unavailable" and (released or alive is False) and not record.get("projection_started"):
        view["resume_kind"] = "project_response"
    # 本文保存直後もexecutorが状態更新中なら照合を続ける。停止後の
    # postprocessingを同じ待機状態と扱うと、結果不明の定期確認が終わらない。
    view["next_poll_after_ms"] = 1500 if (
        view["state"] in {"accepted", "user_saved", "running", "response_ready", "postprocessing"}
        and not released and alive is not False and not inactive_here
    ) else 0
    _describe_recovery(root, room, record, view)
    return view


def request_state(room: str, request_id: str, context: str) -> dict:
    _validate_id(request_id)
    root, store = _resources(room)
    record = store.get(request_id, context)
    if record is not None:
        return _public_state(root, room, context, record)
    view = _base_state(room, request_id, context)
    if _legacy_seen(root, request_id):
        view.update(state="legacy_unknown", reason_code="legacy_receipt_missing", outcome_unknown_count=1)
    return view


def _metadata() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d (%a) %H:%M:%S")


def _append(root: Path, relative: str, entry: dict) -> dict:
    reference = append_once(root, relative, entry)
    service.utils.invalidate_chat_log_cache(str(root / relative))
    return reference


@chat_latency.timed("save_reply")
def _project(root: Path, room: str, store, record: dict) -> dict:
    with chat_food_reservation.decision_lock(root):
        attempt = record["attempt_id"]
        _validate_outbox(root, room, record)
        # 追記開始の記録後、欠落を再作成すると削除済み応答を復活させ得る。再投影は未開始だけ。
        record = store.transition(record["request_id"], attempt, "response_ready", projection_started=True)
        references = [_append(root, record["log_path"], entry) for entry in record["response_entries"]]
        group = record["manifest"]["input"].get("group")
        if group:
            for guest_root in _group_roots(room, group["participants"]).values():
                for entry in [record["manifest"]["user_entry"], *record["response_entries"]]:
                    _append(guest_root, record["log_path"], entry)
        record = store.transition(record["request_id"], attempt, "postprocessing",
                                  response_references=references, agent_reference=references[-1],
                                  local_effects_pending=True)
        avatar_hand_context.saved(root, record)
        avatar_cheek_context.saved(root, record)
        if record["manifest"].get("input", {}).get("source") == "desktop_ui":
            chat_food_reservation.reconcile(root, room, store, record["request_id"], record["recovery_context"])
        return record


def _replay(root: Path, room: str, store, record: dict) -> ChatResponse:
    if record["state"] == "completed":
        return _saved_response(root, record)
    view = _public_state(root, room, store.context(), record)
    raise ChatExecutionError(view["reason_code"] or "request_unresolved", "前回の送信状態を確認してください。", status_code=409)


def _group_roots(host, participants):
    from api.record_notes import room_root

    roots = {}
    for guest in participants:
        if guest == host or guest in roots or any(char in guest for char in "\r\n\x00"):
            raise ChatExecutionError("group_participants_invalid", "招待するルームを確認してください。", status_code=422)
        try:
            roots[guest] = room_root(guest)
            service._require_room(guest)
        except (ValueError, OSError) as exc:
            raise ChatExecutionError("group_participants_invalid", "招待するルームを確認してください。", status_code=422) from exc
        if service.lite_travel.is_presence_locked(guest):
            raise ChatExecutionError("group_participant_away", "お出かけ中のルームを外してください。", status_code=409)
    return roots


def _execute_group(room, root, store, record, request, relative):
    from ui_handlers import _format_group_turn_context, _select_group_speaker_with_director

    group = request.group
    roster = [room, *group.participants]
    _group_roots(room, group.participants)
    attempt = record["attempt_id"]
    context = request.recovery_context
    request_id = request.client_message_id
    record = store.transition(request_id, attempt, "running", generation_started=True)
    counts = dict.fromkeys(roster, 0)
    prior = []
    entries = []
    last_speaker = None
    results = {}
    turn_limit = len(roster) * (group.rounds if group.director else 1)
    for i in range(turn_limit):
        speaker = roster[i] if not group.director else _select_group_speaker_with_director(
            room, roster, counts, last_speaker, group.rounds, i, pending_responses=prior,
        )
        if speaker not in counts or counts[speaker] >= (group.rounds if group.director else 1):
            break
        turns = [{"speaker": "USER", "text": request.message},
                 *({"speaker": row["responder"], "text": row["content"]} for row in prior)]
        generated = service._generate_chat_result(
            speaker, request, str(root / relative), skip_tool_execution=True,
            group_context=(room, group.participants, _format_group_turn_context(turns)),
        )
        if any(mode == "values" and isinstance(payload, dict) and payload.get("_agent_response_failure")
               for mode, payload in generated["results"]):
            raise ChatExecutionError("generation_result_unknown", "グループ会話の返答を確認できませんでした。", status_code=409)
        reply = service._message_content_for_client(generated["cleaned"], "agent")
        if not reply or reply.startswith(("[エラー:", "[ERROR")):
            raise ChatExecutionError("generation_result_unknown", "グループ会話の返答を確認できませんでした。", status_code=409)
        body = reply
        if not group.hide_thoughts:
            thoughts = service._message_thoughts_for_client(generated["full"], "agent", include_thoughts=True)
            if thoughts:
                safe_thoughts = service.utils.strip_orphan_thought_tags(thoughts)[:8000]
                body = f"[THOUGHT]\n{safe_thoughts}\n[/THOUGHT]\n\n{reply}"
        entries.append(make_entry(request_id, context, f"group-agent:{i}", f"## AGENT:{speaker}", body,
                                  _metadata() + " | " + service.utils.sanitize_model_name(generated["model"]) + GROUP_METADATA))
        prior.append({"role": "AGENT", "responder": speaker, "content": reply})
        results[speaker] = generated
        counts[speaker] += 1
        last_speaker = speaker
    if not entries:
        raise ChatExecutionError("generation_result_unknown", "グループ会話の返答がありません。", status_code=409)
    response = ChatResponse(room_id=room, reply=reply, arousal=0.5, expression="neutral",
                            timestamp=datetime.datetime.now(datetime.timezone.utc), model=generated["model"],
                            client_message_id=request_id)
    record = store.transition(request_id, attempt, "response_ready", response_entries=entries,
                              response_metadata=response.model_dump(mode="json", exclude={"reply"}), projection_started=False)
    _project(root, room, store, record)
    for speaker, result in results.items():
        service._apply_chat_response_metadata(speaker, result)
        service._update_chat_motivation(speaker, result)
    store.transition(request_id, attempt, "completed", local_effects_pending=False, owner_released=True, response_entries=[])
    return response


def run_chat(room: str, request, *, principal: str, skip_tool_execution: bool = False) -> ChatResponse:
    _validate_id(request.client_message_id)
    if request.group and principal != "owner":
        raise ChatExecutionError("owner_required", "グループ会話は所有者だけが開始できます。", status_code=403)
    if request.avatar_touches and (principal != "owner" or request.source != "desktop_ui"):
        raise ChatExecutionError("avatar_touches_owner_required", "所有者の独自UIからの送信が必要です。", status_code=403)
    if not request.message.strip() and not request.attachments:
        raise ValueError("message or attachment is required")
    if service.lite_travel.is_presence_locked(room):
        raise ValueError("Lite独立お出かけ中は送信できません。")
    root, store = _resources(room)
    attachment_metadata, verified_attachment_paths = _validate_attachments(root, request.attachments)
    # Use the verified path spelling for the model and persist only the
    # room-relative immutable identity in the request payload.
    request.attachments = verified_attachment_paths
    context = request.recovery_context
    existing = store.get(request.client_message_id, context)
    if existing is None and _legacy_seen(root, request.client_message_id):
        raise ChatExecutionError("legacy_receipt_missing", "旧送信の結果を確認できないため再実行しません。", status_code=409)
    if existing is None and attachment_metadata:
        # 受領記録を作る前に現在の接続先で形式を扱えるか確認する。
        # 既存IDの厳密な再送は、当時のpayloadと保存証拠だけを信頼する。
        _ensure_attachment_model_support(room, attachment_metadata)
    payload = {"version": 2 if attachment_metadata else 1, "principal": principal, "message": request.message,
               "user_id": request.user_id, "source": request.source,
               "attachments": attachment_metadata}
    if request.group:
        payload["version"] = 4
        payload["group"] = request.group.model_dump(mode="json")
        if existing is None:
            _group_roots(room, request.group.participants)
    if request.avatar_touches:
        payload["version"] = 3
        payload["avatar_touches"] = [touch.model_dump(mode="json", exclude_none=True) for touch in request.avatar_touches]
    fingerprint = _fingerprint(payload)
    relative = f"logs/{datetime.datetime.now():%Y-%m}.txt"
    user = make_entry(request.client_message_id, context, "user", "## USER:user", request.message,
                      _metadata() + " | API:" + request.source.replace("\n", " ").replace("\r", " ") + " | user_id=" + request.user_id.replace("\n", " ").replace("\r", " ")
                      + (GROUP_METADATA if request.group else ""), attachment_metadata)
    manifest = {"principal": principal, "instrumentation_version": _PRESTART_PROTOCOL,
                "log_path": relative, "user_digest": user["digest"], "input": payload,
                "user_entry": user, "skip_tool_execution": bool(skip_tool_execution)}
    if request.source == "desktop_ui" and principal == "owner":
        manifest["item_use_reservations"] = True
    record, created = store.claim(request.client_message_id, context, fingerprint, manifest, current_owner())
    if not created:
        return _replay(root, room, store, record)
    return _execute_record(room, root, store, record, request, skip_tool_execution=skip_tool_execution)


def _execute_record(room, root, store, record, request, *, skip_tool_execution=False):
    context = request.recovery_context
    attempt = record["attempt_id"]
    try:
        request, user, relative = _validate_prestart(root, room, record)
        if record.get("user_reference"):
            user_ref = record["user_reference"]
        elif record.get("user_write_started"):
            user_ref = _user_reference(record)
            verify_entry(root, user_ref)
        else:
            record = store.transition(request.client_message_id, attempt, "accepted", user_write_started=True)
            with chat_latency.span("save_user"):
                user_ref = _append(root, relative, user)
        record = store.transition(request.client_message_id, attempt, "user_saved", user_reference=user_ref, log_path=relative)
        if request.group:
            return _execute_group(room, root, store, record, request, relative)
        # 送信時刻で会話に結び付ける。モデル開始より前なら同じ送信から再取得できる。
        hand_rows, cheek_rows = [], []
        if request.source == "desktop_ui" and record["manifest"].get("principal") == "owner":
            accepted_at = datetime.datetime.fromisoformat(record["accepted_at"])
            try:
                hand_rows = avatar_hand_context.prepare(root, request.client_message_id, context, accepted_at)
            except (OSError, ValueError, RuntimeError):
                logger.warning("手のタッチ記録を取得できないため、会話への自動添付を保留します。")
            try:
                cheek_rows = avatar_cheek_context.prepare(root, request.client_message_id, context, accepted_at)
            except (OSError, ValueError, RuntimeError):
                logger.warning("頬のタッチ記録を取得できないため、会話への自動添付を保留します。")
        hand_ids = tuple(row[0] for row in hand_rows)
        touch_receipt = {}
        if hand_ids:
            touch_receipt["avatar_hand_offer_ids"] = list(hand_ids)
        if cheek_rows:
            touch_receipt["avatar_cheek_stroke_ids"] = [row[0] for row in cheek_rows]
        # この段階は不透明なagent全体を1つの開始境界として扱い、途中再実行しない。
        record = store.transition(request.client_message_id, attempt, "running", generation_started=True, **touch_receipt)
        from api.lite_runtime_controls import get_current_lite_request_scope
        scope = get_current_lite_request_scope()
        if (scope and scope.room_id == room and scope.request_id == request.client_message_id
                and request.source == "desktop_ui" and record["manifest"].get("principal") == "owner"):
            scope.food_recovery_context = context
        generation_options = {"skip_tool_execution": skip_tool_execution}
        touch_recall = _avatar_touch_recall(room, request, record, attached_hand_ids=hand_ids)
        hand_context = avatar_hand_context.format_context(hand_rows)
        cheek_context = avatar_cheek_context.format_context(cheek_rows)
        supplements = [value for value in (hand_context, cheek_context, touch_recall) if value]
        if supplements:
            generation_options["avatar_recall_context"] = "\n\n".join(supplements)
        from api import chat_final_input

        with chat_final_input.capture(
            root, room, request.client_message_id, context, user_ref["digest"],
            enabled=request.source == "desktop_ui" and record["manifest"].get("principal") == "owner",
        ):
            generated = service._generate_chat_result(room, request, str(root / relative), **generation_options)
        if request.source == "desktop_ui" and any(
            mode == "values" and isinstance(payload, dict) and payload.get("_agent_response_failure")
            for mode, payload in generated.get("results", ())
        ):
            raise ChatExecutionError("generation_result_unknown", "モデルの返答が届きませんでした。", status_code=409)
        attachments = _reply_attachments(root, generated["attachments"])
        reply = service._message_content_for_client(generated["cleaned"] or generated["full"] or "", "agent")
        if not reply and not attachments:
            raise ChatExecutionError("generation_result_unknown", "保存できる応答本文を確認できません。", status_code=409)
        response = ChatResponse(room_id=room, reply=reply, arousal=0.5, expression="neutral",
                                timestamp=datetime.datetime.now(datetime.timezone.utc), model=generated["model"],
                                client_message_id=request.client_message_id, attachments=[item["path"] for item in attachments])
        entries = []
        for index, (header, body) in enumerate(generated["tools"]):
            public = service.utils.clean_persona_text(body.split("[RAW_RESULT", 1)[0])
            if public:
                entries.append(make_entry(request.client_message_id, context, f"tool:{index}", header, public, _metadata()))
        entries.append(make_entry(request.client_message_id, context, "agent", f"## AGENT:{room}", reply,
                                  _metadata() + " | " + service.utils.sanitize_model_name(generated["model"]), attachments))
        response_metadata = response.model_dump(mode="json", exclude={"reply"})
        record = store.transition(request.client_message_id, attempt, "response_ready", response_entries=entries,
                                  response_metadata=response_metadata, projection_started=False)
        if request.source == "desktop_ui" and record["manifest"].get("principal") == "owner":
            chat_final_input.forget(root, request.client_message_id)
        record = _project(root, room, store, record)
        # local操作の個別再開はまだ提供しない。中断や失敗時は本文と不明状態を分ける。
        service._apply_chat_response_metadata(room, generated, strict=True)
        arousal = service._update_chat_motivation(room, generated, strict=True)
        status = service.get_room_status(room)
        response.arousal, response.expression = arousal, status.current_expression
        try:
            from api.avatar_expressions import resolve_response_expression
            response.expression = resolve_response_expression(room, generated["full"], status.current_expression)
        except (OSError, ValueError):
            pass
        record = store.transition(request.client_message_id, attempt, "completed",
                                  response_metadata=response.model_dump(mode="json", exclude={"reply"}),
                                  local_effects_pending=False, owner_released=True, response_entries=[])
    except Exception as exc:
        # 失敗の境界を永続化できない場合でも、再claimで実行を始めない状態は残る。
        latest = store.get(request.client_message_id, context)
        if latest and latest["attempt_id"] == attempt and latest["state"] != "completed":
            failed_state = latest["state"]
            if failed_state in {"accepted", "user_saved"}:
                failed_state = "failed"
            elif failed_state in {"running", "postprocessing"}:
                failed_state = "outcome_unknown"
            store.transition(request.client_message_id, attempt, failed_state,
                             owner_released=True, reason_code=getattr(exc, "code", "execution_interrupted"))
        raise
    # Pushは本文・必須local状態の完了と独立。replayでこのブロックに入らない。
    if request.source == "mobile_lite":
        store.transition(request.client_message_id, attempt, "completed", notification_state="started")
        try:
            result = service.send_push_to_room(room, "Nexus Ark Lite", service._response_push_body(room, response.reply))
            notification = result.status
        except Exception:
            notification = "outcome_unknown"
        store.transition(request.client_message_id, attempt, "completed", notification_state=notification)
    return response


def resume_projection(room: str, request_id: str, request, *, principal: str) -> dict:
    if principal != "owner":
        raise ChatExecutionError("owner_required", "保存復旧は所有者だけが実行できます。", status_code=403)
    _validate_id(request_id)
    root, store = _resources(room)
    existing = store.get(request_id, request.recovery_context)
    if existing and existing["state"] == "response_ready":
        _validate_outbox(root, room, existing)
    record, created = store.claim_projection(request_id, request.recovery_context, request.expected_revision,
                                             request.resume_action_id, current_owner())
    if not created:
        return _public_state(root, room, request.recovery_context, record)
    try:
        record = _project(root, room, store, record)
        record = store.transition(request_id, record["attempt_id"], "postprocessing", owner_released=True,
                                  reason_code="local_effects_not_replayed")
    except Exception as exc:
        latest = store.get(request_id, request.recovery_context)
        if latest and latest["attempt_id"] == record["attempt_id"]:
            store.transition(request_id, record["attempt_id"], latest["state"], owner_released=True,
                             reason_code=getattr(exc, "code", "projection_interrupted"))
        raise
    return _public_state(root, room, request.recovery_context, record)


def _reconcile_food_turns(root, room, store, context):
    from src.features.item_manager import pending_food_turns

    try:
        pending = pending_food_turns(root, context)
        for request_id in pending:
            try:
                with chat_food_reservation.decision_lock(root):
                    receipt = store.get(request_id, context)
                    if receipt and (receipt["state"] == "completed" or _owner_stopped(receipt)):
                        chat_food_reservation.reconcile(root, room, store, request_id, context)
            except (ValueError, OSError):
                logger.warning("アイテム取り置きの保存状態を確認できません room=%s request=%s", room, request_id)
    except (ValueError, OSError):
        logger.warning("アイテム取り置きの記録を読めません room=%s", room)


def recovery_summary(room, context, *, include_reply_card=False):
    root, store = _resources(room)
    records = store.list_records(context)
    if include_reply_card:
        _reconcile_food_turns(root, room, store, context)
    retained = [row for row in records if row.get("continuation_acknowledged") is True]
    blocking = [row for row in records if (row["state"] in {"accepted", "user_saved", "running", "response_ready", "postprocessing", "outcome_unknown"}
                or (row["state"] == "failed" and isinstance(row.get("manifest"), dict) and row["manifest"].get("instrumentation_version") == _PRESTART_PROTOCOL))
                and row.get("continuation_acknowledged") is not True]
    from api.chat_message_regeneration import _is_regeneration, has_no_saved_reply
    recovered = {row["request_id"]: row["manifest"]["reply_to"] for row in records
                 if row["state"] == "completed" and _is_regeneration(row) and row["manifest"].get("reply_to")}
    recovered_sources = set(recovered.values())
    reply_candidates = [row["request_id"] for row in retained
                        if row["request_id"] not in recovered_sources and has_no_saved_reply(row)]
    blocking_views = [_public_state(root, room, context, row) for row in blocking]
    stopped_ids = {view["client_message_id"] for view in blocking_views
                   if view.get("can_continue") and not view["response_saved"]}
    card_ids = set(reply_candidates) | stopped_ids
    card_record = next((row for row in reversed(records)
                        if row["request_id"] in card_ids and has_no_saved_reply(row, continued=False)), None)
    reply_card = None
    if include_reply_card and card_record is not None:
        from src.features.item_manager import read_food_uses
        request_id = card_record["request_id"]
        reply_card = {"client_message_id": request_id, "food_uses": [], "food_unavailable": False}
        try:
            counts = {}
            for item in read_food_uses(root, request_id, context):
                key = (str(item.get("name") or "アイテム"), item["state"])
                counts[key] = counts.get(key, 0) + item.get("count", 1)
            reply_card["food_uses"] = [
                {"name": name, "state": state, "count": count} for (name, state), count in counts.items()
            ]
            if not counts and not card_record["manifest"].get("item_use_reservations"):
                reply_card["food_unavailable"] = True
        except (OSError, ValueError):
            reply_card["food_unavailable"] = True
    return {"room_id": room, "recovery_context": context, "retained_count": len(retained),
            "retained_unknown_count": sum(row["state"] == "outcome_unknown" for row in retained),
            "reply_recovery_candidates": reply_candidates[-100:],
            "recovered_reply_sources": dict(list(recovered.items())[-100:]),
            "reply_card": reply_card, "blocking_requests": blocking_views,
            "send_block_reason": "lite_travel" if include_reply_card and service.lite_travel.is_presence_locked(room) else None}


def restart_generation(room, request_id, action, *, principal):
    if principal != "owner":
        raise ChatExecutionError("owner_required", "生成の再開は所有者だけが実行できます。", status_code=403)
    if getattr(action, "confirmed", False) is not True:
        raise ChatExecutionError("explicit_confirmation_required", "生成を開始する明示確認が必要です。", status_code=422)
    _validate_id(request_id)
    service._require_room(room)
    from api.lite_runtime_controls import lite_request_scope
    with service._get_room_lock(room):
        root, store = _resources(room)
        existing = store.get(request_id, action.recovery_context)
        if existing is None:
            raise ChatExecutionError("chat_execution_request_not_found", status_code=404)
        # 同じ操作の再送は本文検証・再claimを行わず、既存結果の照合だけ。
        previous = store.get_recovery_action(action.action_id, action.recovery_context)
        if previous is not None:
            record, _ = store.claim_restart(request_id, action.recovery_context, action.expected_revision,
                                             action.action_id, current_owner(), principal)
            return _public_state(root, room, action.recovery_context, record)
        if not isinstance(existing["manifest"], dict) or existing["manifest"].get("principal") != principal:
            raise ChatExecutionError("request_principal_mismatch", "元の送信主体を確認できないため保留します。")
        _validate_prestart(root, room, existing)
        if service.lite_travel.is_presence_locked(room):
            raise ChatExecutionError("presence_locked", "Lite独立お出かけ中は生成を開始できません。")
        record, created = store.claim_restart(request_id, action.recovery_context, action.expected_revision,
                                             action.action_id, current_owner(), principal)
        if created:
            with lite_request_scope(room, request_id):
                request, _, _ = _validate_prestart(root, room, record)
                _execute_record(room, root, store, record, request,
                                skip_tool_execution=record["manifest"]["skip_tool_execution"])
        return _public_state(root, room, action.recovery_context, store.get(request_id, action.recovery_context))


def continue_after_request(room, request_id, action, *, principal):
    if principal != "owner":
        raise ChatExecutionError("owner_required", "会話継続の確認は所有者だけが実行できます。", status_code=403)
    if getattr(action, "confirmed", False) is not True:
        raise ChatExecutionError("explicit_confirmation_required", "結果不明を保持する明示確認が必要です。", status_code=422)
    _validate_id(request_id)
    root, store = _resources(room)
    record, _ = store.acknowledge_continue(request_id, action.recovery_context, action.expected_revision, action.action_id, principal)
    return _public_state(root, room, action.recovery_context, record)
