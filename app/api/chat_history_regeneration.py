"""過去発言からの再生成。確認済みの同一ログの末尾だけを原子的に更新する。"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import hashlib
import json

from api import chat_message_mutations as mutations, service
from api.chat_history_pagination import list_conversation_log_files
from api.chat_execution_log import ChatLogError, verify_entry
from api.chat_execution_store import ChatExecutionError, text_regeneration_owner_stopped
from file_lock_utils import _atomic_text_write, locked_file


def _fail(code, message):
    return ChatExecutionError(code, message, status_code=409)


def _paths(root):
    legacy = root / "log.txt"
    files = ([legacy] if legacy.is_file() else []) + list_conversation_log_files(root / "logs")
    return [path.relative_to(root).as_posix() for path in files]


class _LockedHistory:
    """末尾から過去へ同じ順序でロックし、参照したログを反映まで保持する。"""

    def __init__(self, root, stack):
        self.root = root
        self.stack = stack
        self.names = _paths(root)
        # 本文を参照しない過去月でもリンクによる差し替えは従来どおり拒否する。
        for name in self.names:
            if (root / name).is_symlink():
                mutations._target_path(root, name)
                raise _fail("regeneration_history_conflict", "ログの保存先を確認できません。")
        self.text = {}
        self.digests = {}

    def read_blocks(self, name):
        path = mutations._target_path(self.root, name)
        if path.is_symlink():
            raise _fail("regeneration_history_conflict", "ログの保存先を確認できません。")
        locked = self.stack.enter_context(locked_file(path))
        try:
            data = locked.read_bytes()
        except FileNotFoundError as exc:
            raise _fail("regeneration_history_conflict", "履歴ファイルが更新されました。") from exc
        self.digests[name] = hashlib.sha256(data).hexdigest()
        self.text[name] = data.decode("utf-8")
        return mutations._split_blocks(self.text[name])

    def check_names(self):
        if self.names != _paths(self.root):
            raise _fail("regeneration_history_conflict", "履歴ファイルが更新されました。")

    def preceding(self, file_index, blocks, ordinal):
        # 対応ユーザーと文脈で同じイテレータを消費し、必要な月だけ遡る。
        for i in range(ordinal - 1, -1, -1):
            yield self.names[file_index], blocks[i]
        for name in reversed(self.names[:file_index]):
            for block in reversed(self.read_blocks(name)):
                yield name, block


@contextmanager
def _locked_history(root):
    with ExitStack() as stack:
        yield _LockedHistory(root, stack)


def _role(block):
    header = block["header"]
    if header.startswith("## USER:"):
        return "user"
    if header.startswith("## AGENT:"):
        return "agent"
    return "system"


def _project(block):
    parsed = mutations._parsed(block)
    if parsed and parsed.get("mutation", {}).get("deleted"):
        return None
    return (parsed, _role(block))


def _safe_text(block, role):
    return service._message_content_for_client(block["content"], role).strip()


def _read_attachments(root, store, parsed, block):
    from api import appearance_images
    from api.chat_attachment_limits import MAX_TURN_ATTACHMENT_BYTES, MAX_USER_ATTACHMENTS
    from api.chat_execution_service import _attachments_from_payload, attachment_metadata

    if parsed:
        metadata = parsed.get("attachments", [])
        if metadata:
            receipt = store.get(parsed["request_id"], parsed["context"])
            reference = (receipt or {}).get("user_reference") or {}
            if parsed.get("mutation"):
                payload_attachments = ((receipt or {}).get("manifest") or {}).get("input", {}).get("attachments")
                if reference.get("role_key") != "user" or payload_attachments != metadata:
                    raise _fail("regeneration_original_attachment", "元の添付を受領記録と照合できません。")
            elif reference.get("digest") != parsed["digest"] or reference.get("role_key") != "user":
                raise _fail("regeneration_original_attachment", "元の添付を受領記録と照合できません。")
            normalized, _ = _attachments_from_payload(root, {"attachments": metadata})
            return normalized
    legacy = service._message_attachments_for_client(block["content"]) if not parsed else []
    if len(legacy) > MAX_USER_ATTACHMENTS:
        raise _fail("regeneration_original_attachment", f"旧履歴の添付は{MAX_USER_ATTACHMENTS}件まで再生成できます。")
    result = []
    total = 0
    for path in legacy:
        try:
            converted = appearance_images._room_relative_or_project_path(root, path)
            resolved = appearance_images._resolve_in_room(root, converted)
            if resolved.is_relative_to(root.resolve() / "attachments"):
                item = attachment_metadata(resolved)
                item["path"] = resolved.relative_to(root).as_posix()
            else:
                image = appearance_images._read_verified(root, path)
                item = {"path": resolved.relative_to(root).as_posix(),
                        "digest": hashlib.sha256(image.content).hexdigest(),
                        "media_type": image.media_type, "size": len(image.content)}
        except (OSError, ValueError, appearance_images._ImageProblem) as exc:
            raise _fail("regeneration_original_attachment", "元の添付が読めないか、形式に対応していません。") from exc
        total += item["size"]
        if total > MAX_TURN_ATTACHMENT_BYTES:
            raise _fail("regeneration_original_attachment", "元の添付が再生成のサイズ上限を超えています。")
        result.append(item)
    return result


def _summary(block):
    roles = {"user": "あなた", "agent": "ペルソナ", "system": "システム"}
    role = _role(block)
    text = _safe_text(block, role) if role != "system" else ""
    if not text:
        return f"{roles[role]}（画像・処理記録など）"
    return f"{roles[role]}「{text[:100]}{'…' if len(text) > 100 else ''}」"


def _snapshot_from_files(root, room, token, store, files, own_request, *, preview_only=False):
    context = store.context()
    allowed_preview = None
    if preview_only and token["role_key"] == "user" and token["origin"] == "receipt":
        from api.chat_message_regeneration import has_no_saved_reply

        pending = store.get(token["request_id"], token["recovery_context"])
        if pending and has_no_saved_reply(pending, continued=False) and text_regeneration_owner_stopped(pending):
            allowed_preview = pending
    exempt_ids = {own_request, allowed_preview["request_id"] if allowed_preview else None}
    if any(item["request_id"] not in exempt_ids for item in store.list_blocking_records(context)):
        raise _fail("regeneration_unresolved", "先に処理中の送信や再生成の結果を確認してください。")
    name, index = token["file"], token["ordinal"]
    if name not in files.names:
        raise _fail("regeneration_target_changed", "表示した発言が見つかりません。履歴を更新してください。")
    file_index = files.names.index(name)
    later = []
    for later_name in reversed(files.names[file_index + 1:]):
        later.append((later_name, files.read_blocks(later_name)))
    blocks = files.read_blocks(name)
    if not 0 <= index < len(blocks):
        raise _fail("regeneration_target_changed", "表示した発言が見つかりません。履歴を更新してください。")
    selected = blocks[index]
    mutations._set_block_digests(files.text[name], selected)
    identity = mutations._current_identity(room, name, selected)
    parsed = identity[-1]
    if (selected["entry_digest"] != token["entry_digest"] or selected["prefix_digest"] != token["prefix_digest"]
            or selected["header"] != token["header"] or identity[:5] != (
                token["entry_id"], token["request_id"], token["recovery_context"], token["role_key"], token["origin"]
            ) or token["role_key"] not in {"user", "agent"} or _project(selected) is None):
        raise _fail("regeneration_target_changed", "表示した発言が更新されました。履歴を確認してください。")
    preceding = files.preceding(file_index, blocks, index)
    source_file, user = name, selected
    suffix = []
    if token["role_key"] == "agent":
        suffix.append((name, selected))
        for previous_file, previous in preceding:
            if _role(previous) == "user":
                source_file, user = previous_file, previous
                mutations._set_block_digests(files.text[source_file], user)
                break
            if _role(previous) == "agent" and _project(previous) is not None:
                raise _fail("regeneration_missing_user", "この返答に対応する直前のユーザー発言を確認できません。")
            suffix.append((previous_file, previous))
        else:
            raise _fail("regeneration_missing_user", "この返答に対応する直前のユーザー発言を確認できません。")
        suffix.reverse()
    suffix.extend((name, block) for block in blocks[index + 1:])
    for later_name, later_blocks in reversed(later):
        suffix.extend((later_name, block) for block in later_blocks)
    user_record = _project(user)
    if user_record is None:
        raise _fail("regeneration_missing_user", "元のユーザー発言は削除済みです。")
    user_parsed, _ = user_record
    if allowed_preview:
        if not parsed or verify_entry(root, allowed_preview["user_reference"])["digest"] != parsed["digest"]:
            raise _fail("regeneration_target_changed", "保存されたユーザー発言を確認できません。")
    else:
        mutations._receipt_eligible(root, token, allow_retained_user=True)
    if parsed and token["role_key"] == "agent":
        receipt = store.get(parsed["request_id"], parsed["context"])
        manifest = (receipt or {}).get("manifest") or {}
        expected_user = manifest.get("reply_to") or parsed["request_id"]
        if not user_parsed or user_parsed["context"] != context or user_parsed["request_id"] != expected_user:
            # 旧履歴からすでに作り直した返答は、保存時に記録した元発言と照合する。
            if (user_parsed or manifest.get("history_user_entry_digest") != user["entry_digest"]
                    or manifest.get("history_user_file") != source_file):
                raise _fail("regeneration_missing_user", "返答と元の発言の対応を確認できません。")
    body = _safe_text(user, "user")
    metadata = _read_attachments(root, store, user_parsed, user)
    if not body and not metadata:
        raise _fail("regeneration_missing_user", "元のユーザー発言の本文・添付を確認できません。")
    prompt = []
    for _, block in preceding:
        current = _project(block)
        if current is None or current[1] == "system":
            continue
        text = _safe_text(block, current[1])
        if text:
            prompt.append({"role": current[1], "content": text})
            if len(prompt) == 49:
                break
    messages = list(reversed(prompt))
    messages.append({"role": "user", "content": body or "（添付のみの発言）"})
    if sum(len(item["content"]) for item in messages) > 500_000:
        raise _fail("regeneration_context_limit", "今回の再生成で扱える会話量を超えています。")

    from api.chat_execution_log import is_group_entry

    if is_group_entry(user_parsed) or any(is_group_entry(mutations._parsed(block)) for _, block in suffix):
        raise _fail("regeneration_group_history", "共有したグループ会話を含む範囲は、一対一の再生成で置き換えられません。")
    for _, trailing in suffix:
        if _role(trailing) != "user":
            continue
        parsed_trailing = mutations._parsed(trailing)
        raw = trailing["content"]
        if parsed_trailing:
            legacy = parsed_trailing.get("mutation", {}).get("origin") == "legacy"
            has_api_id = legacy and mutations._legacy_api_metadata(parsed_trailing["metadata"])
        else:
            has_api_id = service._client_message_id_for_client(raw)
        if has_api_id:
            raise _fail("regeneration_later_external_send",
                        "置き換える範囲に外部アプリの送信記録があります。その発言以降を選んでください。")
    from src.features.item_manager import pending_food_turns

    try:
        pending_item_turns = pending_food_turns(root, context)
    except (OSError, ValueError) as exc:
        raise _fail("regeneration_food_evidence_unavailable", "取り置き状態を確認できないため保留します。") from exc
    if pending_item_turns:
        for _, trailing in suffix:
            if _role(trailing) != "user":
                continue
            trailing_user = mutations._parsed(trailing)
            if trailing_user and trailing_user["context"] == context and trailing_user["request_id"] in pending_item_turns:
                raise _fail("regeneration_pending_item_uses",
                            "置き換える範囲に取り置き中の発言があります。その発言に返答を保存するか、削除して取り置きを解除してください。")
    suffix_files = {file for file, _ in suffix}
    if len(suffix_files) > 1:
        raise _fail("regeneration_cross_file", "置き換える発言が複数のログファイルにまたがるため、今回は再生成できません。")
    target_file = suffix[0][0] if suffix else source_file
    offset = suffix[0][1]["start"] if suffix else len(files.text[source_file])
    visible_tail = [block for _, block in suffix if _project(block) is not None]
    files.check_names()
    revision_payload = [room, context, token["entry_id"], token["entry_digest"], metadata,
                        files.names, files.digests]
    revision = hashlib.sha256(json.dumps(revision_payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return {
        "revision": revision, "file": target_file, "offset": offset, "messages": messages,
        "attachment_metadata": metadata, "attachment_count": len(metadata),
        "user_preview": (body or "（添付のみの発言）")[:500],
        "replaced_count": len(visible_tail),
        "first_replaced": _summary(visible_tail[0]) if visible_tail else None,
        "last_replaced": _summary(visible_tail[-1]) if visible_tail else None,
        "original": {"header": selected["header"], "content": selected["content"]},
        "source_request_id": user_parsed["request_id"] if user_parsed else None,
        "user_digest": user_parsed["digest"] if user_parsed else None,
        "user_entry_digest": user["entry_digest"], "user_file": source_file,
    }


def snapshot(root, room, token, store, *, own_request=None, preview_only=False):
    with _locked_history(root) as files:
        return _snapshot_from_files(root, room, token, store, files, own_request, preview_only=preview_only)


def _reference(record, entry):
    return {
        "path": record["manifest"]["history_file"], "request_id": entry["request_id"],
        "recovery_context": entry["recovery_context"], "header": entry["header"], "digest": entry["digest"],
        "role_key": entry["role_key"],
        "message_id": service._message_id_for_client("AGENT", entry["header"].split(":", 1)[1], entry["content"]),
    }


def saved(root, record, entry):
    reference = _reference(record, entry)
    try:
        verify_entry(root, reference)
    except ChatLogError as exc:
        if exc.code == "receipt_missing":
            return None
        raise
    return reference


def _archive(root, record, raw):
    directory = root / "metadata" / "chat_regeneration_archives"
    if any(x.is_symlink() for x in (directory, directory.parent)) or not directory.resolve().is_relative_to(root.resolve()):
        raise _fail("regeneration_archive_unavailable", "元の会話の保全先を確認できません。")
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    path = directory / (record["request_id"] + ".txt")
    if path.is_symlink():
        raise _fail("regeneration_archive_unavailable", "元の会話の保全先を確認できません。")
    if path.exists():
        if path.read_bytes() != raw.encode():
            raise _fail("regeneration_archive_unavailable", "保全した会話が元の内容と一致しません。")
        return
    _atomic_text_write(str(path), raw, encoding="utf-8", durable=True, newline="")


def apply(root, room, token, store, record, entry):
    existing = saved(root, record, entry)
    if existing:
        return existing
    with _locked_history(root) as files:
        current = _snapshot_from_files(root, room, token, store, files, record["request_id"])
        manifest = record["manifest"]
        if current["revision"] != manifest["history_revision"] or current["file"] != manifest["history_file"]:
            raise _fail("regeneration_history_conflict", "生成中に履歴や添付が変わったため、元の会話を残しました。")
        raw = files.text[current["file"]]
        target = mutations._target_path(root, current["file"])
        prefix = raw[:current["offset"]]
        sep = "" if not prefix or prefix.endswith(("\n\n", "\r\n\r\n")) else "\n" if prefix.endswith("\n") else "\n\n"
        replacement = f"{prefix}{sep}{entry['header']}\n{entry['content']}\n\n"
        _archive(root, record, raw)
        files.check_names()
        _atomic_text_write(str(target), replacement, encoding="utf-8", durable=True, newline="")
        service.utils.invalidate_chat_log_cache(str(target))
    result = saved(root, record, entry)
    if not result:
        raise ChatExecutionError("regeneration_apply_unknown", "置き換え結果を確認できません。", status_code=503)
    return result
