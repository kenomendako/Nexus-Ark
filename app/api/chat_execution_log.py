"""厳密な送信受領記録を既存の月次チャットログへ投影する補助。

このモジュールは実行台帳を持たず、会話本文を保存するログだけを扱う。各本文の
末尾に、機械的に検証できる一行の受領フッターを付けることで、同じ送信IDの
二重追記と、保存後の手編集・削除を区別する。

古いログは ``utils.load_chat_log`` が読む形式のまま残す。厳密な本文中の予約
ヘッダーは可逆エスケープし、フッターは本文中の文字列を信用せず、必ず正式な
終端フッターだけを検証する。
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import threading
from collections import OrderedDict
from pathlib import Path, PurePosixPath
from typing import Any, Iterator, Mapping, Optional

from api.chat_attachment_limits import MAX_TURN_ATTACHMENT_BYTES, MAX_USER_ATTACHMENT_BYTES, MAX_USER_ATTACHMENTS
from file_lock_utils import _atomic_text_write, locked_file


_RECEIPT_PREFIX = "<!-- nexus-ark-chat-receipt:v1:"
_MUTATION_RECEIPT_PREFIX = "<!-- nexus-ark-chat-receipt:v2:"
_RECEIPT_SUFFIX = " -->"
_RECEIPT_RE = re.compile(
    r"<!-- nexus-ark-chat-receipt:v(?P<format>[12]):(?P<data>[A-Za-z0-9_-]+)" + re.escape(_RECEIPT_SUFFIX) + r"$"
)
_HEADER_RE = re.compile(r"^## (?P<role>USER|AGENT|SYSTEM):(?P<speaker>.+)$")
_RESERVED_BODY_LINE_RE = re.compile(r"^## (?:USER|AGENT|SYSTEM):")
_CLIENT_MARKER = "| client_message_id="
_CLIENT_MARKER_ESCAPED = r"|\u0020client_message_id="
_MAX_FIELD_LENGTH = 4096
_ATTACHMENT_DIGEST_RE = re.compile(r"[0-9a-f]{64}\Z")
# 添付は旧本体のチャット入力で扱う形式に合わせる。画像だけを特別扱いせず、
# 受領記録には当時のMIMEとdigestをそのまま保持する。
_ATTACHMENT_MIME_TYPES = frozenset({
    "image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp", "image/tiff", "image/avif",
    "audio/mpeg", "audio/wav", "audio/x-wav", "audio/ogg", "audio/webm",
    "audio/mp4", "audio/x-m4a", "audio/aac", "audio/flac", "audio/aiff", "video/mp4", "video/webm", "video/quicktime",
    "video/mpeg", "video/x-matroska", "video/x-msvideo",
    "application/pdf", "text/plain", "text/markdown", "text/x-python",
    "text/x-c", "text/css", "text/javascript", "text/typescript",
    "application/json", "text/html", "text/csv", "application/xml",
    "text/yaml", "text/x-java-source", "text/x-rust",
})
MAX_REPLY_ATTACHMENTS = 8
MAX_REPLY_ATTACHMENT_SIZE = 20 * 1024 * 1024


def _validate_attachment_metadata(value: Any, *, agent_reply: bool = False) -> list[dict[str, Any]]:
    """Validate the immutable attachment identity carried by a receipt.

    Receipt metadata contains a room-relative path only.  The server reopens the
    path and verifies its digest before generation; the footer is therefore an
    identity record, never a browser-accessible arbitrary path.
    """

    if value is None:
        return []
    count_limit = MAX_REPLY_ATTACHMENTS if agent_reply else MAX_USER_ATTACHMENTS
    size_limit = MAX_REPLY_ATTACHMENT_SIZE if agent_reply else MAX_USER_ATTACHMENT_BYTES
    if not isinstance(value, list) or len(value) > count_limit:
        raise ChatLogError("invalid_attachment", "image attachment count is invalid", status_code=422)
    normalized: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, Mapping):
            raise ChatLogError("invalid_attachment", "attachment metadata must be an object", status_code=422)
        if set(item) != {"path", "digest", "media_type", "size"}:
            raise ChatLogError("invalid_attachment", "attachment metadata fields are invalid", status_code=422)
        path = item.get("path")
        digest = item.get("digest")
        media_type = item.get("media_type")
        size = item.get("size")
        if not isinstance(path, str) or not path or len(path) > 1024 or "\x00" in path:
            raise ChatLogError("invalid_attachment", "attachment path is invalid", status_code=422)
        normalized_path = path.replace("\\", "/")
        parts = PurePosixPath(normalized_path).parts
        if PurePosixPath(normalized_path).is_absolute() or any(part in {"", ".", ".."} for part in parts):
            raise ChatLogError("invalid_attachment", "attachment path must stay inside the room", status_code=422)
        if not isinstance(digest, str) or _ATTACHMENT_DIGEST_RE.fullmatch(digest) is None:
            raise ChatLogError("invalid_attachment", "attachment digest is invalid", status_code=422)
        if not isinstance(media_type, str) or media_type not in _ATTACHMENT_MIME_TYPES:
            raise ChatLogError("invalid_attachment", "attachment type is unsupported", status_code=422)
        if isinstance(size, bool) or not isinstance(size, int) or size < 1 or size > size_limit:
            raise ChatLogError("invalid_attachment", "attachment size is invalid", status_code=422)
        normalized.append({"path": PurePosixPath(normalized_path).as_posix(), "digest": digest,
                           "media_type": media_type, "size": size})
    if not agent_reply and sum(item["size"] for item in normalized) > MAX_TURN_ATTACHMENT_BYTES:
        raise ChatLogError("invalid_attachment", "attachment total size is invalid", status_code=422)
    return normalized


class ChatLogError(ValueError):
    """厳密ログの入力・保存・検証に失敗したことを表す。

    ``code`` はAPI層が安定して分岐するための機械可読値であり、HTTP層をこの
    モジュールへ持ち込まない。既定の ``status_code`` は競合・破損を同じ安全側
    の409として扱えるようにする。
    """

    def __init__(self, code: str, message: str, *, status_code: int = 409) -> None:
        super().__init__(message)
        self.code = str(code)
        self.status_code = int(status_code)


def _require_text(
    value: Any,
    name: str,
    *,
    allow_empty: bool = False,
    allow_newlines: bool = False,
    max_length: Optional[int] = _MAX_FIELD_LENGTH,
) -> str:
    if not isinstance(value, str):
        raise ChatLogError("invalid_entry", f"{name} must be a string", status_code=422)
    if not allow_empty and not value:
        raise ChatLogError("invalid_entry", f"{name} must not be empty", status_code=422)
    if "\x00" in value or (not allow_newlines and ("\r" in value or "\n" in value)):
        raise ChatLogError("invalid_entry", f"{name} must not contain line breaks or NUL", status_code=422)
    if max_length is not None and len(value) > max_length:
        raise ChatLogError("invalid_entry", f"{name} is too long", status_code=422)
    return value


def _validate_header(header: Any) -> str:
    header_text = _require_text(header, "header")
    if _HEADER_RE.fullmatch(header_text) is None:
        raise ChatLogError("invalid_header", "header must use the ## ROLE:speaker format", status_code=422)
    return header_text


GROUP_METADATA = " | group_chat=1"


def is_group_entry(parsed: Mapping[str, Any] | None) -> bool:
    return bool(parsed and str(parsed.get("metadata", "")).endswith(GROUP_METADATA))


def _validate_role_key(role_key: Any) -> str:
    return _require_text(role_key, "role_key")


def _validate_id(value: Any, name: str) -> str:
    return _require_text(value, name)


def _escape_body(body: str) -> str:
    """予約ヘッダーと既存APIのIDマーカーを可逆的に隠す。

    バックスラッシュを先に倍化するため、入力が既にエスケープ風の文字列でも
    往復で変化しない。IDマーカーは ``|`` を残しつつ直後を非空白にするので、
    既存サービスの ``| client_message_id=...`` 正規表現からも隠れる。
    """

    if not body:
        return ""
    escaped_lines = []
    for line in body.splitlines(keepends=True):
        # 行末はそのまま残し、本文の完全な往復を可能にする。
        ending = ""
        line_body = line
        if line.endswith("\r\n"):
            line_body, ending = line[:-2], "\r\n"
        elif line.endswith("\n") or line.endswith("\r"):
            line_body, ending = line[:-1], line[-1]

        line_body = line_body.replace("\\", "\\\\")
        if _RESERVED_BODY_LINE_RE.match(line):
            line_body = "\\" + line_body
        escaped_lines.append(line_body + ending.replace("\r", r"\receipt_cr"))
    # 空白・TAB・改行を含むvariantも可逆に隠し、legacy readerの\s*と一致させる。
    escaped = "".join(escaped_lines)
    return re.sub(r"\|(\s*)client_message_id=", lambda match: r"|\receipt_ws=" +
                  base64.urlsafe_b64encode(match.group(1).encode()).decode().rstrip("=") + ":client_message_id=", escaped)


def _unescape_body(body: str) -> str:
    if not body:
        return ""
    body = re.sub(r"\|\\receipt_ws=([A-Za-z0-9_-]*):client_message_id=", lambda match:
                  "|" + base64.urlsafe_b64decode(match.group(1) + "=" * (-len(match.group(1)) % 4)).decode() + "client_message_id=", body)
    # CRはuniversal-newline読込で消えない表記へ保存する。元のbackslash対は先に飛ばす。
    restored = []
    index = 0
    while index < len(body):
        if body[index:index + 2] == "\\\\":
            restored.append("\\\\"); index += 2
        elif body.startswith(r"\receipt_cr", index):
            restored.append("\r"); index += len(r"\receipt_cr")
        else:
            restored.append(body[index]); index += 1
    body = "".join(restored)
    unescaped_lines = []
    for line in body.splitlines(keepends=True):
        ending = ""
        line_body = line
        if line.endswith("\r\n"):
            line_body, ending = line[:-2], "\r\n"
        elif line.endswith("\n") or line.endswith("\r"):
            line_body, ending = line[:-1], line[-1]

        # A reserved line escaped by _escape_body has exactly one extra slash.
        # An original ``\\## USER:`` starts with two after escaping, so it does not
        # enter this branch and is safely reduced below to the original one slash.
        if line_body.startswith("\\## ") and _RESERVED_BODY_LINE_RE.match(line_body[1:]):
            line_body = line_body[1:]
        line_body = line_body.replace(_CLIENT_MARKER_ESCAPED, _CLIENT_MARKER)
        line_body = line_body.replace("\\\\", "\\")
        unescaped_lines.append(line_body + ending)
    return "".join(unescaped_lines)


def _canonical_digest(
    *,
    header: str,
    body: str,
    metadata: str,
    request_id: str,
    recovery_context: str,
    role_key: str,
    attachments: Optional[list[dict[str, Any]]] = None,
) -> str:
    payload = {
        "body": body,
        "context": recovery_context,
        "header": header,
        "metadata": metadata,
        "request_id": request_id,
        "role_key": role_key,
        "v": 1,
    }
    if attachments:
        payload["attachments"] = attachments
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _encode_footer(payload: Mapping[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    token = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    prefix = _MUTATION_RECEIPT_PREFIX if payload.get("v") == 2 else _RECEIPT_PREFIX
    return f"{prefix}{token}{_RECEIPT_SUFFIX}"


def _decode_footer(token: str) -> Optional[dict[str, Any]]:
    match = _RECEIPT_RE.search(token)
    if match is None:
        return None
    encoded = match.group("data")
    try:
        padded = encoded + "=" * (-len(encoded) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
        payload = json.loads(decoded.decode("utf-8"))
    except (ValueError, UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("v") != int(match.group("format")):
        return None
    return payload


def _terminal_footer(content: str) -> tuple[Optional[dict[str, Any]], Optional[int]]:
    """正式フッターとその開始位置を返す。末尾以外の偽フッターは無視する。"""

    if not isinstance(content, str):
        return None, None
    if content.endswith(("\n", "\r")):
        return None, None
    match = _RECEIPT_RE.search(content)
    if match is None or match.start() == 0 or content[match.start() - 1] != "\n":
        return None, None
    payload = _decode_footer(match.group(0))
    if payload is None:
        return None, None
    return payload, match.start()


def _decode_content(content: str) -> Optional[dict[str, Any]]:
    payload, footer_start = _terminal_footer(content)
    if payload is None or footer_start is None:
        return None

    if not isinstance(payload.get("v"), int) or isinstance(payload.get("v"), bool) or payload["v"] not in {1, 2}:
        return None
    mutation = payload.get("mutation") if payload.get("v") == 2 else None
    if payload.get("v") == 2 and not _valid_mutation(mutation):
        return None
    try:
        header = _validate_header(payload.get("header"))
        request_id = _validate_id(payload.get("request_id"), "request_id")
        recovery_context = _validate_id(payload.get("context"), "context")
        role_key = _validate_role_key(payload.get("role_key"))
        metadata = _require_text(payload.get("metadata"), "metadata", allow_empty=True)
        digest = _require_text(payload.get("digest"), "digest")
        body_len = payload.get("body_len")
        metadata_len = payload.get("metadata_len")
        attachments = _validate_attachment_metadata(
            payload.get("attachments", []), agent_reply=role_key == "agent" and header.startswith("## AGENT:"),
        )
        if not isinstance(body_len, int) or isinstance(body_len, bool) or body_len < 0:
            return None
        if not isinstance(metadata_len, int) or isinstance(metadata_len, bool) or metadata_len != len(metadata):
            return None
    except ChatLogError:
        return None

    # contentは「エスケープ済み本文 + 空行2つ + legacy metadata + ID」の順で
    # 組み立てられる。長さをフッターに持つことで本文中の偽markerを境界にしない。
    prefix_without_separator = content[: footer_start - 1]
    metadata_line = f"{metadata} {_CLIENT_MARKER}{request_id}" if metadata else f"{_CLIENT_MARKER}{request_id}"
    expected_suffix = f"\n\n{metadata_line}"
    if len(prefix_without_separator) < body_len or not prefix_without_separator.endswith(expected_suffix):
        return None
    body_end = len(prefix_without_separator) - len(expected_suffix)
    if body_end != body_len:
        return None
    escaped_body = prefix_without_separator[:body_len]
    try:
        body = _unescape_body(escaped_body)
    except (ValueError, UnicodeError):
        return None
    if mutation is not None and mutation["deleted"] and body != "":
        return None
    expected_digest = _canonical_digest(
        header=header,
        body=body,
        metadata=metadata,
        request_id=request_id,
        recovery_context=recovery_context,
        role_key=role_key,
        attachments=attachments,
    )
    if mutation is not None:
        expected_digest = _mutation_digest(expected_digest, mutation)
    if digest != expected_digest:
        return None
    return {
        "body": body,
        "metadata": metadata,
        "request_id": request_id,
        "context": recovery_context,
        "role_key": role_key,
        "digest": digest,
        "header": header,
        "_escaped_body": escaped_body,
        **({"attachments": attachments} if attachments else {}),
        **({"mutation": mutation} if mutation is not None else {}),
    }


def _valid_mutation(value: Any) -> bool:
    if not isinstance(value, dict) or set(value) != {"entry_uid", "origin", "version", "previous_digest", "deleted", "actions"}:
        return False
    if not isinstance(value["entry_uid"], str) or re.fullmatch(r"[0-9a-f]{32}", value["entry_uid"]) is None:
        return False
    if not isinstance(value["origin"], str) or value["origin"] not in {"receipt", "legacy"} or not isinstance(value["deleted"], bool):
        return False
    actions = value["actions"]
    if not isinstance(actions, dict) or not 1 <= len(actions) <= 128:
        return False
    if not isinstance(value["version"], int) or isinstance(value["version"], bool) or value["version"] != len(actions):
        return False
    if not isinstance(value["previous_digest"], str) or re.fullmatch(r"[0-9a-f]{64}", value["previous_digest"]) is None:
        return False
    return all(isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,200}", key)
               and isinstance(fingerprint, str) and re.fullmatch(r"[0-9a-f]{64}", fingerprint)
               for key, fingerprint in actions.items())


def _mutation_digest(base_digest: str, mutation: Mapping[str, Any]) -> str:
    canonical = json.dumps({"v": 2, "base_digest": base_digest, "mutation": mutation}, ensure_ascii=False,
                           sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def make_mutated_entry(original_entry: Mapping[str, Any], body: str, mutation: Mapping[str, Any]) -> dict[str, str]:
    """元本文を保持せず、識別・操作履歴と新本文を同じ正式footerへ束縛する。"""
    original = _validate_entry(original_entry)
    parsed = parse_content(original["content"])
    if not _valid_mutation(mutation) or (mutation["deleted"] and body != ""):
        raise ChatLogError("invalid_message_mutation", "発言の変更記録が不正です。", status_code=422)
    entry = make_entry(original["request_id"], original["recovery_context"], original["role_key"],
                       original["header"], body, parsed["metadata"], parsed.get("attachments", []))
    payload, start = _terminal_footer(entry["content"])
    payload.update(v=2, mutation=dict(mutation), digest=_mutation_digest(entry["digest"], mutation))
    entry.update(content=entry["content"][:start]+_encode_footer(payload), digest=payload["digest"])
    _validate_entry(entry)
    return entry


def text_has_history_mutations(text: str) -> bool:
    """単一ログの改訂済み・検証不能な受領記録を共通の規則で検出する。"""
    for _header, block in _iter_blocks(text):
        if _MUTATION_RECEIPT_PREFIX not in block:
            continue
        receipt, _annotations = split_receipt_annotations(block)
        parsed = parse_content(receipt)
        if parsed is None or "mutation" in parsed:
            return True
    return False


_MUTATION_CACHE_LIMIT = 1024
_MutationKey = tuple[Path, int, int, int]
_mutation_cache: OrderedDict[_MutationKey, tuple[str, ...]] = OrderedDict()
_mutation_cache_lock = threading.Lock()


def clear_history_mutation_cache() -> None:
    """全ルームのファイル別改訂スキャン結果を破棄する。"""
    with _mutation_cache_lock:
        _mutation_cache.clear()


def _mutation_key(resolved: Path) -> _MutationKey:
    stat = resolved.stat()
    return resolved, stat.st_mtime_ns, stat.st_size, stat.st_ino


def _file_mutation_digests(resolved: Path, *, use_cache: bool) -> tuple[str, ...]:
    """空タプルは改訂なし。読取・検証失敗は保存せず呼出元へ伝える。"""
    key = _mutation_key(resolved)
    with _mutation_cache_lock:
        cached = _mutation_cache.pop(key, None)
        if use_cache and cached is not None:
            _mutation_cache[key] = cached
            return cached

    # 他ルームの検索を待たせないよう、I/Oと受領記録の検証はロックの外で行う。
    text = resolved.read_text(encoding="utf-8")
    digests = []
    if _MUTATION_RECEIPT_PREFIX in text:
        for header, block in _iter_blocks(text):
            if _MUTATION_RECEIPT_PREFIX not in block:
                continue
            receipt, _ = split_receipt_annotations(block)
            entry = _entry_from_block(header, receipt)
            if entry is None:
                raise ChatLogError("message_mutation_corrupt", "発言の変更記録を確認できません。")
            # v1本文に引用されたv2文字列は改訂として扱わない。
            if receipt.rpartition("\n")[2].startswith(_MUTATION_RECEIPT_PREFIX):
                digests.append(entry["digest"])

    if _mutation_key(resolved) != key:
        raise ChatLogError("message_log_changed", "改訂確認中に会話ログが変更されました。")
    result = tuple(digests)
    with _mutation_cache_lock:
        _mutation_cache[key] = result
        _mutation_cache.move_to_end(key)
        if len(_mutation_cache) > _MUTATION_CACHE_LIMIT:
            _mutation_cache.popitem(last=False)
    return result


def _history_files(root: Path) -> list[Path]:
    from api.chat_history_pagination import list_conversation_log_files

    files = list_conversation_log_files(root / "logs")
    if (root / "log.txt").exists():
        files.append(root / "log.txt")
    return files


def has_history_mutations(room_dir: str | Path, *, check_file=None, use_cache: bool = True) -> bool:
    """改訂または検証不能な記録があれば旧コピーを使わない。"""
    root = Path(room_dir)
    resolved_root = root.resolve()
    for path in _history_files(root):
        resolved = path.resolve()
        if not resolved.is_relative_to(resolved_root):
            return True
        if check_file is not None:
            if check_file(path):
                return True
            continue
        try:
            if _file_mutation_digests(resolved, use_cache=use_cache):
                return True
        except (ChatLogError, OSError, UnicodeError):
            return True
    return False


def history_mutation_revision(room_dir: str | Path, *, use_cache: bool = True) -> str | None:
    """通常追記では変わらない、全会話ファイルの検証済み改訂の指紋。"""
    root = Path(room_dir)
    resolved_root = root.resolve()
    digest = hashlib.sha256()
    found = False
    for path in _history_files(root):
        resolved = path.resolve()
        if not resolved.is_relative_to(resolved_root):
            raise ValueError("会話ログの参照先がルーム外です。")
        for entry_digest in _file_mutation_digests(resolved, use_cache=use_cache):
            digest.update(f"{path.name}:{entry_digest}\n".encode())
            found = True
    return digest.hexdigest() if found else None


def make_entry(
    request_id: str,
    recovery_context: str,
    role_key: str,
    header: str,
    body: str,
    metadata: str,
    attachments: Optional[list[Mapping[str, Any]]] = None,
) -> dict[str, str]:
    """正式フッター付きの一ログエントリを作る。"""

    request_id = _validate_id(request_id, "request_id")
    recovery_context = _validate_id(recovery_context, "recovery_context")
    role_key = _validate_role_key(role_key)
    header = _validate_header(header)
    body = _require_text(body, "body", allow_empty=True, allow_newlines=True, max_length=None)
    metadata = _require_text(metadata, "metadata", allow_empty=True)
    normalized_attachments = _validate_attachment_metadata(
        attachments, agent_reply=role_key == "agent" and header.startswith("## AGENT:"),
    )

    escaped_body = _escape_body(body)
    digest = _canonical_digest(
        header=header,
        body=body,
        metadata=metadata,
        request_id=request_id,
        recovery_context=recovery_context,
        role_key=role_key,
        attachments=normalized_attachments,
    )
    footer = _encode_footer(
        {
            "body_len": len(escaped_body),
            "context": recovery_context,
            "digest": digest,
            "header": header,
            "metadata": metadata,
            "metadata_len": len(metadata),
            "request_id": request_id,
            "role_key": role_key,
            **({"attachments": normalized_attachments} if normalized_attachments else {}),
            "v": 1,
        }
    )
    metadata_line = f"{metadata} {_CLIENT_MARKER}{request_id}" if metadata else f"{_CLIENT_MARKER}{request_id}"
    content = f"{escaped_body}\n\n{metadata_line}\n{footer}"
    result = {
        "header": header,
        "content": content,
        "digest": digest,
        "request_id": request_id,
        "recovery_context": recovery_context,
        "role_key": role_key,
    }
    if normalized_attachments:
        result["attachments"] = normalized_attachments
    return result


def parse_content(content: str) -> Optional[dict[str, Any]]:
    """正式な終端フッターを検証し、本文とmetadataを復元する。

    旧形式ログ、途中にある偽フッター、改変された正式フッターは ``None``。
    """

    parsed = _decode_content(content)
    if parsed is None:
        return None
    return {
        "body": parsed["body"],
        "metadata": parsed["metadata"],
        "request_id": parsed["request_id"],
        "context": parsed["context"],
        "role_key": parsed["role_key"],
        **({"attachments": parsed["attachments"]} if parsed.get("attachments") else {}),
        "digest": parsed["digest"],
        **({"mutation": parsed["mutation"]} if "mutation" in parsed else {}),
    }


def _room_relative_path(room_dir: str | Path, log_relative_path: str | Path) -> tuple[Path, str]:
    try:
        root = Path(room_dir).resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise ChatLogError("invalid_path", f"invalid room path: {room_dir}", status_code=422) from exc

    raw = str(log_relative_path)
    normalized = raw.replace("\\", "/")
    if not normalized or "\x00" in normalized or re.match(r"^[A-Za-z]:/", normalized):
        raise ChatLogError("invalid_path", "log path must be relative to the room", status_code=422)
    relative = PurePosixPath(normalized)
    if relative.is_absolute() or any(part in {"", ".", ".."} for part in relative.parts):
        raise ChatLogError("invalid_path", "log path must stay inside the room", status_code=422)
    relative_name = relative.as_posix()
    target = root.joinpath(*relative.parts)
    try:
        resolved = target.resolve(strict=False)
        resolved.relative_to(root)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ChatLogError("invalid_path", "log path resolves outside the room", status_code=422) from exc

    # resolve() catches an existing external final symlink. Check every existing
    # component explicitly too, so a symlinked parent cannot escape before write.
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            try:
                current.resolve(strict=False).relative_to(root)
            except (OSError, RuntimeError, ValueError) as exc:
                raise ChatLogError("invalid_path", "log path contains an external symlink", status_code=422) from exc
    return target, relative_name


def _entry_from_block(header: str, content: str) -> Optional[dict[str, str]]:
    parsed = _decode_content(content)
    if parsed is None:
        return None
    # The header lives outside content, so verify the digest again with the actual
    # header from disk. This catches edits that leave the opaque footer untouched.
    expected_digest = _canonical_digest(
        header=header,
        body=parsed["body"],
        metadata=parsed["metadata"],
        request_id=parsed["request_id"],
        recovery_context=parsed["context"],
        role_key=parsed["role_key"],
        attachments=parsed.get("attachments", []),
    )
    if "mutation" in parsed:
        expected_digest = _mutation_digest(expected_digest, parsed["mutation"])
    if parsed["header"] != header or expected_digest != parsed["digest"]:
        return None
    return {
        "header": header,
        "content": content,
        "digest": parsed["digest"],
        "request_id": parsed["request_id"],
        "recovery_context": parsed["context"],
        "role_key": parsed["role_key"],
    }


def split_receipt_annotations(content: str) -> tuple[str, str]:
    """正式receipt後の既知のLite取込注記だけを分離する。任意の本文追加は許容しない。"""
    annotation = re.compile(
        r"<!-- Lite Travel (?:(?:Import|Event): [0-9a-fA-F]{64}|Created At: [^\r\n]*?) -->"
    )
    lines = content.splitlines(keepends=True)
    index = len(lines)
    found = False
    while index:
        line = lines[index - 1].strip()
        if not line:
            index -= 1
        elif annotation.fullmatch(line):
            found = True
            index -= 1
        else:
            break
    if found:
        candidate = "".join(lines[:index]).rstrip("\r\n")
        if _decode_content(candidate) is not None:
            return candidate, content[len(candidate):]
    return content, ""


def _iter_blocks(text: str) -> Iterator[tuple[str, str]]:
    matches = list(re.finditer(r"^## (?:USER|AGENT|SYSTEM):[^\r\n]+", text, flags=re.MULTILINE))
    for index, match in enumerate(matches):
        header = match.group(0)
        start = match.end()
        if start < len(text) and text[start] in "\r\n":
            if text.startswith("\r\n", start):
                start += 2
            else:
                start += 1
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        block = text[start:end]
        # save_message_to_log and append_once separate entries with two newlines.
        # Only strip the separator after the footer; never strip content itself.
        while block.endswith("\n\n"):
            block = block[:-2]
        if block.endswith("\r\n\r\n"):
            block = block[:-4]
        yield header, split_receipt_annotations(block)[0]


def _message_id(header: str, content: str) -> str:
    match = _HEADER_RE.fullmatch(header)
    if match is None:
        raise ChatLogError("invalid_header", "invalid header", status_code=422)
    raw_role = match.group("role")
    responder = "user" if raw_role == "USER" else match.group("speaker").strip()
    payload = f"{raw_role}\n{responder}\n{content}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:24]


def _reference(room_path: Path, relative_name: str, entry: Mapping[str, str]) -> dict[str, str]:
    return {
        "path": relative_name,
        "header": entry["header"],
        "digest": entry["digest"],
        "request_id": entry["request_id"],
        "recovery_context": entry["recovery_context"],
        "role_key": entry["role_key"],
        "message_id": _message_id(entry["header"], entry["content"]),
    }


def _validate_entry(entry: Mapping[str, Any]) -> dict[str, str]:
    if not isinstance(entry, Mapping):
        raise ChatLogError("invalid_entry", "entry must be a mapping", status_code=422)
    header = _validate_header(entry.get("header"))
    content = _require_text(entry.get("content"), "content", allow_newlines=True, max_length=None)
    digest = _require_text(entry.get("digest"), "digest")
    request_id = _validate_id(entry.get("request_id"), "request_id")
    recovery_context = _validate_id(entry.get("recovery_context"), "recovery_context")
    role_key = _validate_role_key(entry.get("role_key"))
    parsed = _decode_content(content)
    if parsed is None:
        raise ChatLogError("invalid_entry", "entry content has no valid terminal receipt", status_code=422)
    expected = {
        "digest": digest,
        "request_id": request_id,
        "recovery_context": recovery_context,
        "role_key": role_key,
    }
    actual = {
        "digest": parsed["digest"],
        "request_id": parsed["request_id"],
        "recovery_context": parsed["context"],
        "role_key": parsed["role_key"],
    }
    if parsed["header"] != header or expected != actual:
        raise ChatLogError("invalid_entry", "entry fields do not match its receipt", status_code=422)
    return {
        "header": header,
        "content": content,
        "digest": digest,
        "request_id": request_id,
        "recovery_context": recovery_context,
        "role_key": role_key,
    }


def validate_prepared_entries(room_dir: str | Path, log_relative_path: str, entries: Any) -> list[dict[str, str]]:
    """副作用なしでoutboxの保存先・正式footer・digestを追記と同じ契約で検証する。"""
    _room_relative_path(room_dir, log_relative_path)
    if not isinstance(entries, list) or not entries:
        raise ChatLogError("invalid_entry", "prepared entries must be a nonempty list")
    return [_validate_entry(entry) for entry in entries]


def _same_key(entry: Mapping[str, str], candidate: Mapping[str, str]) -> bool:
    return (
        entry["request_id"] == candidate["request_id"]
        and entry["recovery_context"] == candidate["recovery_context"]
        and entry["role_key"] == candidate["role_key"]
    )


def _footer_key(content: str) -> Optional[tuple[str, str, str]]:
    payload, _ = _terminal_footer(content)
    if payload is None:
        return None
    values = payload.get("request_id"), payload.get("context"), payload.get("role_key")
    if not all(isinstance(value, str) for value in values):
        return None
    return values  # type: ignore[return-value]


def _contains_client_marker(content: str, request_id: str) -> bool:
    """本文の正式ID行を手編集で消さずにフッターだけ壊した場合も拾う。"""

    return f"{_CLIENT_MARKER}{request_id}" in content


def append_once(room_dir: str | Path, log_relative_path: str | Path, entry: Mapping[str, Any],
                *, expected_file_digest: str | None = None) -> dict[str, str]:
    """同一ID・役割・contextを一度だけ指定月次ログへ追記する。"""

    candidate = _validate_entry(entry)
    target, relative_name = _room_relative_path(room_dir, log_relative_path)
    room_path = Path(room_dir).resolve(strict=False)
    with locked_file(target):
        original = target.read_bytes() if target.exists() else b""
        existing = original.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        for header, block in _iter_blocks(existing):
            parsed_entry = _entry_from_block(header, block)
            if parsed_entry is not None:
                if not _same_key(parsed_entry, candidate):
                    continue
                if parsed_entry["digest"] == candidate["digest"]:
                    return _reference(room_path, relative_name, parsed_entry)
                raise ChatLogError("receipt_conflict", "same request key has a different digest")

            # A strict footer whose payload is no longer valid is evidence of an
            # edited/corrupt receipt. Never append another copy over that evidence.
            key = _footer_key(block)
            candidate_key = (candidate["request_id"], candidate["recovery_context"], candidate["role_key"])
            if key == candidate_key or (
                header == candidate["header"] and _contains_client_marker(block, candidate["request_id"])
            ):
                raise ChatLogError("receipt_corrupt", "existing receipt is corrupt or edited")

        if expected_file_digest is not None and hashlib.sha256(original).hexdigest() != expected_file_digest:
            raise ChatLogError("regeneration_history_conflict", "history changed before append")

        separator = "" if not existing else ("" if existing.endswith("\n\n") else "\n\n")
        rendered = f"{candidate['header']}\n{candidate['content']}\n\n"
        # The shared file primitive performs the durable flush and replace.
        if expected_file_digest is None:
            _atomic_text_write(target, existing + separator + rendered, encoding="utf-8", durable=True)
        else:
            _atomic_text_write(target, original.decode("utf-8") + separator + rendered,
                               encoding="utf-8", durable=True, newline="")

        reread = target.read_text(encoding="utf-8")
        for header, block in _iter_blocks(reread):
            parsed_entry = _entry_from_block(header, block)
            if parsed_entry is not None and _same_key(parsed_entry, candidate):
                if parsed_entry["digest"] != candidate["digest"]:
                    raise ChatLogError("receipt_corrupt", "saved receipt digest differs")
                return _reference(room_path, relative_name, parsed_entry)
        raise ChatLogError("receipt_verify_failed", "saved receipt could not be verified")


def verify_entry(room_dir: str | Path, reference: Mapping[str, Any]) -> dict[str, str]:
    """referenceが指すログ本文を再読込し、編集・削除を検出する。"""
    return verify_entries(room_dir, [reference])[0]


def verify_entries(room_dir: str | Path, references: list[Mapping[str, Any]]) -> list[dict[str, str]]:
    """月次ログごとに一度だけ読み、全参照を入力順に返す。照合結果は次の要求に持ち越さない。"""
    groups: dict[Path, dict[tuple[str, str, str], list[int]]] = {}
    for index, reference in enumerate(references):
        if not isinstance(reference, Mapping):
            raise ChatLogError("invalid_reference", "reference must be a mapping", status_code=422)
        target, _ = _room_relative_path(room_dir, reference.get("path", ""))
        _require_text(reference.get("digest"), "digest")
        key = (
            _validate_id(reference.get("request_id"), "request_id"),
            _validate_id(reference.get("recovery_context"), "recovery_context"),
            _validate_role_key(reference.get("role_key")),
        )
        _validate_header(reference.get("header"))
        groups.setdefault(target, {}).setdefault(key, []).append(index)

    verified: dict[int, dict[str, str]] = {}
    for target, pending in groups.items():
        # ロックは同じ版の本文を確保する間だけ。重い解析中も追記や履歴取得を妨げない。
        with locked_file(target):
            if not target.exists():
                raise ChatLogError("receipt_missing", "receipt log is missing")
            text = target.read_text(encoding="utf-8")
        for header, block in _iter_blocks(text):
            parsed_entry = _entry_from_block(header, block)
            if parsed_entry is None:
                if _footer_key(block) in pending or (
                    _RECEIPT_PREFIX in block and any(_contains_client_marker(block, k[0]) for k in pending)
                ):
                    raise ChatLogError("receipt_corrupt", "receipt log was edited")
                continue
            key = (parsed_entry["request_id"], parsed_entry["recovery_context"], parsed_entry["role_key"])
            indices = pending.pop(key, None)
            if not indices:
                continue
            # 最終応答は応答一覧と個別参照の両方にある。片方の改変も見逃さない。
            message_id = _message_id(header, parsed_entry["content"])
            for index in indices:
                reference = references[index]
                if (parsed_entry["digest"] != reference["digest"] or header != reference["header"]
                        or message_id != reference.get("message_id")):
                    raise ChatLogError("receipt_corrupt", "receipt log was edited")
                verified[index] = parsed_entry
            if not pending:
                break
        if pending:
            raise ChatLogError("receipt_missing", "receipt entry is missing")
    return [verified[i] for i in range(len(references))]


__all__ = [
    "ChatLogError",
    "append_once",
    "make_entry",
    "parse_content",
    "verify_entries",
    "verify_entry",
    "validate_prepared_entries",
    "split_receipt_annotations",
]


def has_request_evidence(text: str, request_id: str) -> bool:
    """受領台帳が失われても、本文側に同IDの痕跡があれば新規実行を止める。

    これは成功の証明ではない。digestの壊れた末尾footerでもIDが読める場合は
    未受理とみなさず、legacy_unknownとして所有者の確認へ送る。
    """
    marker = re.compile(r"\|\s*client_message_id=" + re.escape(request_id) + r"(?![A-Za-z0-9_.:-])")
    found_block = False
    for _header, block in _iter_blocks(text):
        found_block = True
        parsed = _decode_content(block)
        if parsed is not None:
            if parsed["request_id"] == request_id:
                return True
            # 正式footerがある本文・user_id/source内のmarkerは別IDの証拠にしない。
            continue
        footer, _ = _terminal_footer(block)
        if footer and footer.get("request_id") == request_id:
            return True
        if marker.search(block):
            return True
    return not found_block and bool(marker.search(text))
