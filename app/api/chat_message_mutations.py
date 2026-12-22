"""限定した会話発言の編集・削除。

生成・ツール・記憶更新を行わず、履歴ページのtokenを月次ログの一ブロックへ
束縛して、ログファイルlock下でCASする。未解決receiptへの変更は、復旧投影や
未開始restartとの別transactionを作らないため保留する。
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Mapping

from file_lock_utils import _atomic_text_write, locked_file

from api import chat_food_reservation
from api.chat_execution_store import ChatExecutionError, ChatExecutionStore


_TOKEN_VERSION = 1
_ENTRY_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_ACTION_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,200}$")
# ページャは月次ファイル名だけを渡す一方、receiptのpathはroom相対の
# ``logs/YYYY-MM.txt`` を保持する。token内では後者へ正規化する。
_FILE_RE = re.compile(r"^(?:(?:logs/)?(?:\d{4}-\d{2}|log)\.txt)$")
_HEADER_RE = re.compile(r"^## (USER|AGENT|SYSTEM):[^\r\n]+\r?$", re.MULTILINE)
_MAX_CONTENT_LENGTH = 100_000
_MAX_TOKEN_LENGTH = 16 * 1024
_INTERNAL_RE = re.compile(r"(?:\[/?\s*(?:RAW_RESULT|THOUGHTS?)\b|<\/?\s*thinking\b)", re.I)
_ATTACHMENT_RE = re.compile(r"\[(?:Generated Image|ファイル添付|VIEW_IMAGE):\s*[^\]]+?\]", re.I)
_LEGACY_METADATA_RE = re.compile(
    r"\n\n(?P<meta>\d{4}-\d{2}-\d{2}[^\S\r\n]*\([^\r\n)]*\)[^\S\r\n]*\d{2}:\d{2}:\d{2}(?:[^\S\r\n]*\|[^\r\n]*)?)[\r\n\t ]*\Z"
)


def _canonical_file_name(value: Any) -> str | None:
    """ページャ／receipt双方のログ表記を安全なroom相対名へそろえる。"""

    if not isinstance(value, str):
        return None
    normalized = value.replace("\\", "/")
    if _FILE_RE.fullmatch(normalized) is None:
        return None
    if normalized.startswith("logs/") or normalized == "log.txt":
        return normalized
    # 月次ファイルは実体が常にlogs配下にある。basenameのまま扱うと
    # pagerのentry_idとreceiptのpath比較がずれるため、tokenでは昇格する。
    return f"logs/{normalized}"


def _fail(code: str, message: str, *, status_code: int = 409) -> ChatExecutionError:
    return ChatExecutionError(code, message, status_code=status_code)


def _entry_id(value: Any) -> str:
    if not isinstance(value, str) or _ENTRY_ID_RE.fullmatch(value) is None:
        raise _fail("invalid_message_entry_id", "entry_idの形式が不正です。", status_code=422)
    return value


def _action_id(value: Any) -> str:
    if not isinstance(value, str) or _ACTION_ID_RE.fullmatch(value) is None:
        raise _fail("invalid_message_mutation_action", "action_idの形式が不正です。", status_code=422)
    return value


def _content(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or "\x00" in value or len(value) > _MAX_CONTENT_LENGTH:
        raise _fail("invalid_message_mutation", "編集本文が不正です。", status_code=422)
    if _INTERNAL_RE.search(value) or _ATTACHMENT_RE.search(value):
        raise _fail("message_mutation_unsupported", "非表示・内部タグを含む発言は対象外です。")
    return value


def _encode(payload: Mapping[str, Any]) -> str:
    raw = json.dumps(dict(payload), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    if len(raw) > _MAX_TOKEN_LENGTH:
        raise _fail("message_edit_token_too_large", "編集対象の照合情報が大きすぎます。")
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(token: Any) -> dict[str, Any]:
    if not isinstance(token, str) or not token or len(token) > _MAX_TOKEN_LENGTH:
        raise _fail("invalid_message_edit_token", "編集対象の照合情報が不正です。")
    try:
        raw = token + "=" * (-len(token) % 4)
        payload = json.loads(base64.urlsafe_b64decode(raw.encode()).decode())
    except (ValueError, TypeError, UnicodeError, json.JSONDecodeError) as exc:
        raise _fail("invalid_message_edit_token", "編集対象の照合情報が不正です。") from exc
    required = {
        "v", "room", "file", "ordinal", "entry_id", "entry_digest", "prefix_digest",
        "identity_version", "entry_uid", "header", "request_id", "recovery_context",
        "role_key", "origin",
    }
    if not isinstance(payload, dict) or set(payload) != required or payload.get("v") != _TOKEN_VERSION:
        raise _fail("invalid_message_edit_token", "編集対象の照合情報が不正です。")
    canonical_file = _canonical_file_name(payload.get("file"))
    if not isinstance(payload["room"], str) or not payload["room"] or canonical_file is None:
        raise _fail("invalid_message_edit_token", "ログの境界情報が不正です。")
    payload["file"] = canonical_file
    if isinstance(payload["ordinal"], bool) or not isinstance(payload["ordinal"], int) or payload["ordinal"] < 0:
        raise _fail("invalid_message_edit_token", "ログ位置の照合情報が不正です。")
    _entry_id(payload["entry_id"])
    _entry_id(payload["entry_uid"])
    for field in ("entry_digest", "prefix_digest"):
        if not isinstance(payload[field], str) or re.fullmatch(r"[0-9a-f]{64}", payload[field]) is None:
            raise _fail("invalid_message_edit_token", "ログdigestの照合情報が不正です。")
    if isinstance(payload["identity_version"], bool) or not isinstance(payload["identity_version"], int) or payload["identity_version"] < 0:
        raise _fail("invalid_message_edit_token", "identity versionが不正です。")
    for field in ("header", "request_id", "recovery_context", "role_key", "origin"):
        if not isinstance(payload[field], str) or not payload[field]:
            raise _fail("invalid_message_edit_token", "発言identityが不正です。")
    if payload["origin"] not in {"receipt", "legacy"} or not re.fullmatch(r"^## (?:USER|AGENT):[^\r\n]+$", payload["header"]):
        raise _fail("message_mutation_unsupported", "USER/AGENT以外の発言は対象外です。")
    return payload


def _value(message: Any, name: str, default: Any = None) -> Any:
    return message.get(name, default) if isinstance(message, Mapping) else getattr(message, name, default)


def _role_key(message: Any, row: Mapping[str, Any]) -> str:
    role = str(_value(message, "role", row.get("role", "")) or "").lower()
    return role if role in {"user", "agent"} else ""


def _stable_entry_id(row: Mapping[str, Any]) -> str:
    existing = str(row.get("_entry_id", "") or "")
    if _ENTRY_ID_RE.fullmatch(existing):
        return existing
    from api.chat_history_pagination import _entry_id as pager_entry_id

    return str(pager_entry_id(dict(row)))


def _row_identity(row: Mapping[str, Any], message: Any) -> tuple[str, str, str, str, int]:
    from api.chat_execution_log import parse_content

    raw = str(row.get("_receipt_content", row.get("content", "")) or "")
    parsed = parse_content(raw)
    mutation = parsed.get("mutation", {}) if parsed else {}
    if not isinstance(mutation, Mapping):
        mutation = {}
    entry_id = str(mutation.get("entry_uid") or _stable_entry_id(row))
    if _ENTRY_ID_RE.fullmatch(entry_id) is None:
        return "", "", "", "", 0
    origin = str(mutation.get("origin") or ("receipt" if parsed else "legacy"))
    request_id = str(parsed.get("request_id", "") if parsed else "")
    context = str(parsed.get("context", "") if parsed else "")
    if not request_id:
        request_id = f"history-{entry_id}"
    if not context:
        context = f"history-{hashlib.sha256(str(row.get('_room_id', '')).encode()).hexdigest()[:24]}"
    version = mutation.get("version", 0)
    if isinstance(version, bool) or not isinstance(version, int) or version < 0:
        version = 0
    return entry_id, origin, request_id, context, version


def get_edit_token(room_id: str, row: Mapping[str, Any], message: Any, *, for_delete: bool = False) -> str | None:
    """履歴ページの可視USER/AGENT行へ、純粋読取のCAS tokenを発行する。"""
    role_key = _role_key(message, row)
    if role_key not in {"user", "agent"} or row.get("_deleted"):
        return None
    content = str(_value(message, "content", "") or "")
    raw_row = {"content": str(row.get("_receipt_content") or row.get("content", "") or "")}
    raw_parsed = _parsed(raw_row)
    if for_delete:
        if not _raw_body_is_deletable(raw_row, raw_parsed, role_key):
            return None
    elif (not content.strip() or _INTERNAL_RE.search(content)
            or _value(message, "attachments", []) or _value(message, "thoughts", "")
            or not _raw_body_is_eligible(raw_row, raw_parsed, role_key, displayed_content=content)):
        return None
    file_name = _canonical_file_name(row.get("_mutation_file", row.get("_source_file", "")))
    ordinal = row.get("_source_index")
    entry_digest = str(row.get("_entry_digest", "") or "")
    prefix_digest = str(row.get("_prefix_digest", "") or "")
    if file_name is None or not isinstance(ordinal, int) or ordinal < 0:
        return None
    if re.fullmatch(r"[0-9a-f]{64}", entry_digest) is None or re.fullmatch(r"[0-9a-f]{64}", prefix_digest) is None:
        return None
    entry_id = _stable_entry_id(row)
    if _ENTRY_ID_RE.fullmatch(entry_id) is None:
        return None
    entry_uid, origin, request_id, context, version = _row_identity(row, message)
    header = str(row.get("_header", "") or "")
    if not header:
        raw_role = str(row.get("role", "")).upper()
        header = f"## {raw_role}:{'user' if raw_role == 'USER' else row.get('responder', '')}"
    if not re.fullmatch(r"^## (?:USER|AGENT):[^\r\n]+$", header):
        return None
    return _encode({
        "v": _TOKEN_VERSION, "room": room_id, "file": file_name, "ordinal": ordinal,
        "entry_id": entry_id, "entry_digest": entry_digest, "prefix_digest": prefix_digest,
        "identity_version": version, "entry_uid": entry_uid or entry_id, "header": header,
        "request_id": request_id, "recovery_context": context, "role_key": role_key, "origin": origin,
    })


def _split_blocks(raw: str) -> list[dict[str, Any]]:
    matches = list(_HEADER_RE.finditer(raw))
    result: list[dict[str, Any]] = []
    for ordinal, match in enumerate(matches):
        end = matches[ordinal + 1].start() if ordinal + 1 < len(matches) else len(raw)
        start = match.end()
        if raw.startswith("\r\n", start):
            start += 2
        elif start < len(raw) and raw[start] in "\r\n":
            start += 1
        content = raw[start:end]
        while content.endswith("\n\n"):
            content = content[:-2]
        while content.endswith("\r\n\r\n"):
            content = content[:-4]
        result.append({
            "ordinal": ordinal, "start": match.start(), "end": end, "header": match.group(0).rstrip("\r"),
            "content": content.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n"),
        })
    return result


def _set_block_digests(raw: str, block: dict[str, Any]) -> None:
    """選択した発言だけを照合する。prefix は直前までの区切りも含む原文。"""
    end = block["end"]
    normalized = raw[block["start"]:end].replace("\r\n", "\n").rstrip("\n")
    block["entry_digest"] = hashlib.sha256(normalized.encode()).hexdigest()
    block["prefix_digest"] = hashlib.sha256(raw[:end].rstrip("\r\n").encode()).hexdigest()


def _blocks(raw: str) -> list[dict[str, Any]]:
    result = _split_blocks(raw)
    if not result:
        return result
    hasher = hashlib.sha256()
    pending = raw[:result[0]["start"]].encode()
    prefix_bytes = len(pending)
    for block in result:
        segment_text = raw[block["start"]:block["end"]]
        segment = segment_text.encode()
        normalized = segment_text.replace("\r\n", "\n").rstrip("\n")
        digest = hashlib.sha256(normalized.encode()).hexdigest()
        trimmed = segment.rstrip(b"\r\n")
        separator = segment[len(trimmed):]
        if block["ordinal"]:
            prefix_bytes += len(pending)
        hasher.update(pending)
        hasher.update(trimmed)
        block.update(entry_digest=digest, prefix_digest=hasher.hexdigest(), prefix_bytes=prefix_bytes)
        pending = separator
    return result


def _parsed(block: Mapping[str, Any]) -> dict[str, Any] | None:
    from api.chat_execution_log import parse_content

    return parse_content(str(block.get("content", "")))


def _legacy_body_metadata(content: str) -> tuple[str, str] | None:
    """旧形式本文を表示本文と末尾metadataへ分ける。

    旧ログでは日時・モデルが本文の末尾に保存されている。ここを単に
    ``strip``して正式receiptへ昇格すると、履歴表示の日時・モデルが失われる。
    Liteの前後コメントは所属発言が曖昧になりやすいため、移動せず保留する。
    """

    text = str(content or "")
    try:
        from utils import _extract_lite_metadata_prefix, _extract_lite_metadata_suffix

        text, suffix = _extract_lite_metadata_suffix(text)
        text, prefix = _extract_lite_metadata_prefix(text)
    except (ImportError, AttributeError):
        suffix = prefix = {}
    if suffix or prefix:
        return None
    match = _LEGACY_METADATA_RE.search(text)
    if match is None:
        return text.strip(), ""
    return text[: match.start()].strip(), str(match.group("meta")).strip()


_LEGACY_API_ID_RE = re.compile(
    r"\d{4}-\d{2}-\d{2} \([^\r\n)]+\) \d{2}:\d{2}:\d{2}"
    r" \| API:[^|\r\n]+ \| user_id=[^|\r\n]* \| client_message_id=(?P<id>[A-Za-z0-9_.:-]{1,200})"
)


def _legacy_api_metadata(metadata: str) -> re.Match[str] | None:
    return _LEGACY_API_ID_RE.fullmatch(metadata)


def _raw_body_is_deletable(block: Mapping[str, Any], parsed: Mapping[str, Any] | None, role_key: str) -> bool:
    from api.chat_execution_log import is_group_entry

    if role_key not in {"user", "agent"} or is_group_entry(parsed):
        return False
    if parsed is not None:
        return bool(parsed.get("body", "").strip() or parsed.get("attachments"))
    raw = str(block.get("content", "") or "")
    if "<!-- nexus-ark-chat-receipt:" in raw:
        return False
    legacy = _legacy_body_metadata(raw)
    if not legacy or not legacy[0].strip():
        return False
    if not re.search(r"\|\s*client_message_id=", raw):
        return True
    return (role_key == "user" and _legacy_api_metadata(legacy[1]) is not None
            and not re.search(r"\|\s*client_message_id=", legacy[0]))


def _raw_body_is_eligible(
    block: Mapping[str, Any],
    parsed: Mapping[str, Any] | None,
    role_key: str,
    *,
    displayed_content: str | None = None,
) -> bool:
    """raw log本文から、通常の可視テキストだけであることを確認する。"""

    from api.chat_execution_log import is_group_entry

    if role_key not in {"user", "agent"} or is_group_entry(parsed):
        return False
    raw_content = str(block.get("content", "") or "")
    if parsed is None and ("<!-- nexus-ark-chat-receipt:" in raw_content or re.search(r"\|\s*client_message_id=", raw_content)):
        return False
    if parsed is not None:
        body = str(parsed.get("body", "") or "")
    else:
        legacy = _legacy_body_metadata(raw_content)
        if legacy is None:
            return False
        body, _metadata = legacy
    if not body.strip() or _INTERNAL_RE.search(body) or _ATTACHMENT_RE.search(body):
        return False
    # strict receiptではbodyだけでなく、legacyではtimestampを含むraw全体を
    #確認する。表示用helperが思考・添付を落としている場合も対象外にする。
    if _INTERNAL_RE.search(raw_content) or _ATTACHMENT_RE.search(raw_content):
        return False
    try:
        from api import service

        source_for_display = raw_content if parsed is not None else body
        visible = service._message_content_for_client(source_for_display, role_key)
        if displayed_content is not None and visible.strip() != str(displayed_content).strip():
            return False
        if service._message_thoughts_for_client(source_for_display, role_key, include_thoughts=True).strip():
            return False
        if service._message_attachments_for_client(source_for_display):
            return False
    except (AttributeError, TypeError, ValueError):
        return False
    return True


def _current_identity(room_id: str, file_name: str, block: Mapping[str, Any]) -> tuple[str, str, str, str, str, dict[str, Any] | None]:
    parsed = _parsed(block)
    mutation = parsed.get("mutation", {}) if parsed else {}
    if not isinstance(mutation, Mapping):
        mutation = {}
    if mutation.get("entry_uid"):
        entry_id = str(mutation["entry_uid"])
    else:
        from api.chat_history_pagination import _entry_id as pager_entry_id

        entry_id = str(pager_entry_id({
            # pagerのlegacy IDはbasenameを入力にしている。tokenの実体pathは
            # logs/付きへ正規化されても、この値は変えてはいけない。
            "_room_id": room_id, "_source_file": Path(file_name).name, "_source_index": block["ordinal"],
            "_entry_digest": block["entry_digest"],
        }))
    if parsed:
        request_id = str(parsed["request_id"])
        context = str(parsed["context"])
        role_key = str(parsed["role_key"])
        origin = str(mutation.get("origin") or "receipt")
    else:
        request_id = f"history-{entry_id}"
        context = f"history-{hashlib.sha256(room_id.encode()).hexdigest()[:24]}"
        role_key = "user" if str(block["header"]).startswith("## USER:") else "agent"
        origin = "legacy"
    return entry_id, request_id, context, role_key, origin, parsed


def _fingerprint(kind: str, entry_id: str, content: str | None) -> str:
    value = {"v": 1, "kind": kind, "entry_id": entry_id, "content": content if kind == "edit" else None}
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _target_path(root: Path, file_name: str) -> Path:
    canonical = _canonical_file_name(file_name)
    if canonical is None:
        raise _fail("invalid_message_edit_token", "ログファイルの照合情報が不正です。")
    target = root.joinpath(*canonical.split("/"))
    try:
        target.resolve(strict=False).relative_to(root.resolve())
    except (OSError, RuntimeError, ValueError) as exc:
        raise _fail("invalid_message_edit_token", "ログファイルがルーム外を指しています。") from exc
    return target


def _receipt_eligible(root: Path, token: Mapping[str, Any], *, allow_retained_user: bool = False) -> None:
    if token["origin"] == "legacy":
        return
    record = ChatExecutionStore(root).get(str(token["request_id"]), str(token["recovery_context"]))
    if record is None:
        raise _fail("message_receipt_missing", "対象発言の送信台帳を確認できないため保留します。")
    # 台帳読込自体が、継続承認と停止済みownerへの対応を検証する。
    retained_user = (allow_retained_user and token["role_key"] == "user"
                     and record.get("continuation_acknowledged") is True and record.get("owner_released") is True)
    if record.get("state") != "completed" and not retained_user:
        raise _fail("message_recovery_unresolved", "処理中の発言は、停止を確認して会話を続けてから操作してください。")
    refs: list[Mapping[str, Any]] = []
    if token["role_key"] == "user" and isinstance(record.get("user_reference"), Mapping):
        refs.append(record["user_reference"])
    if token["role_key"] == "agent":
        if isinstance(record.get("agent_reference"), Mapping):
            refs.append(record["agent_reference"])
        refs.extend(x for x in record.get("response_references", []) if isinstance(x, Mapping))
    if not any(
        _canonical_file_name(ref.get("path")) == token["file"]
        and ref.get("header") == token["header"]
        and ref.get("request_id") == token["request_id"]
        and ref.get("recovery_context") == token["recovery_context"]
        and ref.get("role_key") == token["role_key"]
        for ref in refs
    ):
        raise _fail("message_receipt_mismatch", "対象発言と完了済み送信の対応を確認できないため保留します。")


def _fingerprint_result(room_id: str, entry_id: str, parsed: Mapping[str, Any] | None, replayed: bool) -> dict[str, Any]:
    mutation = parsed.get("mutation", {}) if isinstance(parsed, Mapping) else {}
    if not isinstance(mutation, Mapping):
        mutation = {}
    deleted = bool(mutation.get("deleted"))
    revision = mutation.get("version", 0)
    return {
        "room_id": room_id, "entry_id": entry_id, "deleted": deleted, "replayed": replayed,
        "revision": revision if isinstance(revision, int) and not isinstance(revision, bool) else 0,
        "content": None if deleted else (str(parsed.get("body", "")) if parsed else None),
    }


def _legacy_original(room_id: str, entry_id: str, block: Mapping[str, Any]) -> dict[str, str]:
    from api.chat_execution_log import make_entry

    header = str(block["header"])
    role_key = "user" if header.startswith("## USER:") else "agent"
    parts = _legacy_body_metadata(str(block["content"]))
    if parts is None:
        raise _fail("message_mutation_unsupported", "日時・補助記録の所属を確認できない発言は対象外です。")
    body, metadata = parts
    api_metadata = _legacy_api_metadata(metadata) if role_key == "user" else None
    return make_entry(
        api_metadata["id"] if api_metadata else f"history-{entry_id}",
        f"history-{hashlib.sha256(room_id.encode()).hexdigest()[:24]}",
        role_key,
        header,
        body,
        metadata,
    )


def _mutate(room_id: str, entry_id: str, request: Any, *, principal: str, deleted: bool,
            regeneration_file_digest: str | None = None) -> dict[str, Any]:
    entry_id = _entry_id(entry_id)
    if principal != "owner":
        raise _fail("owner_required", "発言の編集・削除は所有者だけが実行できます。", status_code=403)
    if getattr(request, "confirmed", False) is not True:
        raise _fail("explicit_confirmation_required", "発言変更の明示確認が必要です。", status_code=422)
    action_id = _action_id(getattr(request, "action_id", None))
    token = _decode(getattr(request, "edit_token", None))
    if token["room"] != room_id or token["entry_id"] != entry_id:
        raise _fail("message_edit_token_mismatch", "対象ルームまたは発言が一致しません。")
    supplied_content = getattr(request, "content", None)
    if deleted and supplied_content is not None:
        raise _fail("invalid_message_mutation", "削除要求に本文は指定できません。", status_code=422)
    body = None if deleted else _content(supplied_content)
    from api import service
    from api.chat_execution_service import _resources

    service._require_room(room_id)
    if service.lite_travel.is_presence_locked(room_id):
        raise _fail("presence_locked", "独立お出かけ中は発言を変更できません。")
    root, _store = _resources(room_id)
    target = _target_path(root, str(token["file"]))
    fingerprint = _fingerprint("delete" if deleted else "edit", entry_id, body)
    decision = chat_food_reservation.decision_lock(root) if deleted else nullcontext()
    with service._get_room_lock(room_id), decision:
        if regeneration_file_digest is None:
            from api.chat_message_regeneration import ensure_no_regeneration
            ensure_no_regeneration(_store)
        _receipt_eligible(root, token, allow_retained_user=True)
        if deleted:
            chat_food_reservation.reconcile_deleted_entry(root, room_id, _store, token)
        result = _write_log_mutation(room_id, target, token, action_id, fingerprint, body, deleted, regeneration_file_digest)
        if deleted and token["role_key"] == "user":
            chat_food_reservation.reconcile_deleted_entry(root, room_id, _store, token)
        if token["role_key"] == "user" and token["origin"] == "receipt":
            from api import chat_final_input

            chat_final_input.forget(root, token["request_id"])
        return result


def _write_log_mutation(room_id, target, token, action_id, fingerprint, body, deleted, regeneration_file_digest):
    from api import service

    entry_id = token["entry_id"]
    with locked_file(target):
        if not target.exists():
            raise _fail("message_missing", "対象発言が見つからないため保留します。")
        raw = target.read_bytes().decode("utf-8")
        block = next((x for x in _blocks(raw) if x["ordinal"] == int(token["ordinal"])), None)
        if block is None:
            raise _fail("message_edit_conflict", "表示済みの発言が更新されたため、再取得してください。")
        current_id, request_id, context, role_key, origin, parsed = _current_identity(room_id, str(token["file"]), block)
        mutation = parsed.get("mutation", {}) if parsed else {}
        if not isinstance(mutation, Mapping):
            mutation = {}
        actions = mutation.get("actions", {})
        if not isinstance(actions, Mapping):
            raise _fail("message_mutation_corrupt", "発言の変更記録が壊れているため保留します。")
        previous = actions.get(action_id)
        if previous is not None:
            if previous != fingerprint:
                raise _fail("message_mutation_action_conflict", "同じaction_idへ別の変更を指定できません。")
            return _fingerprint_result(room_id, current_id, parsed, True)
        if regeneration_file_digest is not None and (
            hashlib.sha256(raw.encode("utf-8")).hexdigest() != regeneration_file_digest
            or block["ordinal"] != len(_blocks(raw)) - 1
        ):
            raise _fail("regeneration_history_conflict", "生成中に会話が変わったため、元の返答を保持します。")
        if current_id != entry_id or block["entry_digest"] != token["entry_digest"] or block["prefix_digest"] != token["prefix_digest"]:
            raise _fail("message_edit_conflict", "表示済みの発言が更新されたため、再取得してください。")
        if block["header"] != token["header"] or request_id != token["request_id"] or context != token["recovery_context"] or role_key != token["role_key"] or origin != token["origin"]:
            raise _fail("message_edit_conflict", "発言の識別情報が一致しないため保留します。")
        if mutation.get("deleted") is True:
            raise _fail("message_already_deleted", "対象発言はすでに削除されています。")
        legacy_parts = _legacy_body_metadata(str(block["content"])) if parsed is None else None
        visible_body = str(parsed.get("body", "")) if parsed is not None else (legacy_parts[0] if legacy_parts else "")
        eligible = (_raw_body_is_deletable(block, parsed, role_key) if deleted
                    else _raw_body_is_eligible(block, parsed, role_key, displayed_content=visible_body))
        if not eligible:
            raise _fail("message_mutation_unsupported", "本文・添付・内部記録の境界を確認できない発言は対象外です。")
        from api.chat_execution_log import make_mutated_entry

        original: Mapping[str, Any]
        if parsed is not None:
            original = {
                "header": block["header"], "content": block["content"], "digest": parsed["digest"],
                "request_id": parsed["request_id"], "recovery_context": parsed["context"], "role_key": parsed["role_key"],
            }
        else:
            original = _legacy_original(room_id, entry_id, block)
            origin = "legacy"
        next_actions = dict(actions)
        next_actions[action_id] = fingerprint
        if len(next_actions) > 128:
            raise _fail("message_mutation_quota", "同一発言への変更履歴が上限に達したため保留します。")
        next_mutation = {
            "entry_uid": entry_id,
            "origin": origin,
            "version": len(next_actions),
            "previous_digest": str(original["digest"]),
            "deleted": deleted,
            "actions": next_actions,
        }
        rendered = make_mutated_entry(original, "" if deleted else body, next_mutation)
        replacement = f"{rendered['header']}\n{rendered['content']}\n\n"
        _atomic_text_write(
            str(target),
            raw[: block["start"]] + replacement + raw[block["end"] :],
            encoding="utf-8",
            durable=True,
            newline="",
        )
        service.utils.invalidate_chat_log_cache(str(target))
        reread = target.read_bytes().decode("utf-8")
        after = next((x for x in _blocks(reread) if x["ordinal"] == int(token["ordinal"])), None)
        after_parsed = _parsed(after) if after else None
        after_mutation = after_parsed.get("mutation", {}) if after_parsed else {}
        if after is None or after_parsed is None or not isinstance(after_mutation, Mapping) or after_mutation.get("actions", {}).get(action_id) != fingerprint:
            raise _fail("message_mutation_verify_failed", "変更後の発言を検証できません。", status_code=503)
        return _fingerprint_result(room_id, entry_id, after_parsed, False)


def edit_message(room_id: str, entry_id: str, request: Any, *, principal: str = "owner") -> dict[str, Any]:
    return _mutate(room_id, entry_id, request, principal=principal, deleted=False)


def delete_message(room_id: str, entry_id: str, request: Any, *, principal: str = "owner") -> dict[str, Any]:
    return _mutate(room_id, entry_id, request, principal=principal, deleted=True)


def read_mutation_result(
    room_id: str,
    entry_id: str,
    edit_token: str,
    action_id: str,
    *,
    principal: str = "owner",
) -> dict[str, Any]:
    """再接続後のaction結果をGETだけで照合する。

    発言の変更自体は再適用しない。削除済みなら取り置きだけを照合する。
    tokenが現行のままなら ``not_applied``、actionが見つかれば ``applied``、
    それ以外は ``unknown`` として保留する。
    """

    entry_id = _entry_id(entry_id)
    if principal != "owner":
        raise _fail("owner_required", "発言変更の照合は所有者だけが実行できます。", status_code=403)
    action_id = _action_id(action_id)
    token = _decode(edit_token)
    if token["room"] != room_id or token["entry_id"] != entry_id:
        raise _fail("message_edit_token_mismatch", "対象ルームまたは発言が一致しません。")
    from api import service
    from api.chat_execution_service import _resources

    service._require_room(room_id)
    root, _store = _resources(room_id)
    target = _target_path(root, str(token["file"]))
    verify_release = token["origin"] == "receipt" and token["role_key"] == "user"
    decision = chat_food_reservation.decision_lock(root) if verify_release else nullcontext()
    with decision:
        result = _read_mutation_result(room_id, target, token, action_id)
        if verify_release and result["state"] == "applied" and result.get("deleted"):
            chat_food_reservation.reconcile_deleted_entry(root, room_id, _store, token)
        return result


def _read_mutation_result(room_id, target, token, action_id):
    entry_id = token["entry_id"]
    if not target.exists():
        return {"room_id": room_id, "entry_id": entry_id, "state": "unknown"}
    with locked_file(target):
        try:
            raw = target.read_bytes().decode("utf-8")
        except (OSError, UnicodeError):
            return {"room_id": room_id, "entry_id": entry_id, "state": "unknown"}
        block = next((x for x in _blocks(raw) if x["ordinal"] == int(token["ordinal"])), None)
        if block is None:
            return {"room_id": room_id, "entry_id": entry_id, "state": "unknown"}
        current_id, current_request_id, current_context, current_role, current_origin, parsed = _current_identity(
            room_id, str(token["file"]), block
        )
        if (
            current_id != entry_id
            or block["header"] != token["header"]
            or current_request_id != token["request_id"]
            or current_context != token["recovery_context"]
            or current_role != token["role_key"]
            or current_origin != token["origin"]
        ):
            return {"room_id": room_id, "entry_id": entry_id, "state": "unknown"}
        # legacyは正式footerを持たないが、tokenとraw位置・identityが一致する
        #限り「まだ適用されていない」と安全に報告できる。GETは書き込まず、
        # conflict/unknownならUI側で再送せず保留する。
        if parsed is None:
            if block["entry_digest"] == token["entry_digest"] and block["prefix_digest"] == token["prefix_digest"]:
                return {"room_id": room_id, "entry_id": entry_id, "state": "not_applied"}
            return {"room_id": room_id, "entry_id": entry_id, "state": "unknown"}
        mutation = parsed.get("mutation", {})
        if not isinstance(mutation, Mapping):
            return {"room_id": room_id, "entry_id": entry_id, "state": "unknown"}
        actions = mutation.get("actions", {})
        if not isinstance(actions, Mapping):
            return {"room_id": room_id, "entry_id": entry_id, "state": "unknown"}
        if action_id in actions:
            result = _fingerprint_result(room_id, entry_id, parsed, False)
            result["state"] = "applied"
            result.pop("replayed", None)
            return result
        if block["entry_digest"] == token["entry_digest"] and block["prefix_digest"] == token["prefix_digest"]:
            return {"room_id": room_id, "entry_id": entry_id, "state": "not_applied"}
        return {"room_id": room_id, "entry_id": entry_id, "state": "conflict"}


__all__ = ["get_edit_token", "edit_message", "delete_message", "read_mutation_result"]
