"""最新のテキスト一往復、または返答が残らなかった最新発言の明示的な再生成。"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from types import SimpleNamespace

from api import chat_message_mutations as mutations
from api.chat_execution_log import ChatLogError, append_once, make_entry, make_mutated_entry, verify_entry
from api.chat_execution_store import ChatExecutionError, current_owner, text_regeneration_owner_stopped
from api.schemas import AvatarTouch, format_avatar_touch_context
from file_lock_utils import get_file_lock, locked_file

logger = logging.getLogger(__name__)

_FAILURE_MESSAGES = {
    "regeneration_final_input_invalid": "保存済みのモデル入力を確認できませんでした。",
    "regeneration_model_setup_failed": "再生成用のモデルを準備できませんでした。モデル・接続先の設定を確認してください。",
    "regeneration_rate_limited": "モデルの利用上限に達しました。",
    "regeneration_provider_auth_failed": "モデルの接続先で認証が拒否されました。",
    "regeneration_provider_timeout": "モデルの応答が制限時間内に届きませんでした。",
    "regeneration_provider_unavailable": "モデルの接続先で一時的なエラーが発生しました。",
    "regeneration_provider_request_failed": "モデルの接続先へのリクエストに失敗しました。",
    "regeneration_empty_output": "モデルから返答本文が届きませんでした。",
    "regeneration_output_unsupported": "画像・内部情報などを含む返答は、テキスト再生成で保存できません。",
    "regeneration_generation_failed": "返答を再生成できませんでした。",
    "regeneration_original_attachment": "元の添付または変更後のモデルでの対応を確認できませんでした。",
    "regeneration_image_unsupported": "現在のモデルは再生成に必要な画像を扱えません。画像対応モデルに変更してください。",
    "regeneration_storage_failed": "生成した返答を安全に保存できませんでした。",
}

PROTOCOL = "text-regeneration-v1"
ACTIVE = {"accepted", "running", "response_ready", "postprocessing", "outcome_unknown"}
_READ_ONLY_ITEM_TOOL = re.compile(r"^## SYSTEM:tool_result:(?:examine_item|list_my_items|list_location_items|view_past_image):[^\r\n]+$")


def _is_read_only_item_block(block):
    return bool(_READ_ONLY_ITEM_TOOL.fullmatch(block["header"]))


def _fail(code, message):
    return ChatExecutionError(code, message, status_code=409)


def _is_regeneration(record):
    return isinstance(record.get("manifest"), dict) and record["manifest"].get("instrumentation_version") == PROTOCOL


def ensure_no_regeneration(store):
    if any(_is_regeneration(r) and r["state"] in ACTIVE for r in store.list_records(store.context())):
        raise _fail("regeneration_unresolved", "再生成の結果を確認するまで、発言の変更を保留します。")


def _selector(room, entry_id, edit_token, action_id):
    entry_id = mutations._entry_id(entry_id)
    action_id = mutations._action_id(action_id)
    token = mutations._decode(edit_token)
    if token["room"] != room or token["entry_id"] != entry_id:
        raise _fail("message_edit_token_mismatch", "対象ルームまたは発言が一致しません。")
    request_id = "regeneration-" + hashlib.sha256(action_id.encode()).hexdigest()
    fingerprint = hashlib.sha256(json.dumps([room, entry_id, edit_token, action_id], ensure_ascii=False).encode()).hexdigest()
    return token, request_id, fingerprint


def _record(store, context, request_id, fingerprint):
    record = store.get(request_id, context)
    if record is not None and (not _is_regeneration(record) or record["fingerprint"] != fingerprint):
        raise _fail("regeneration_action_conflict", "同じ操作IDを別の発言へ使うことはできません。")
    return record


def has_no_saved_reply(record, *, continued=True):
    return (
        (not continued or (record.get("continuation_acknowledged") is True and record.get("owner_released") is True))
        and record.get("user_reference")
        and record["state"] in {"outcome_unknown", "accepted", "user_saved", "failed"}
        and not any(record.get(field) for field in
                    ("agent_reference", "response_references", "response_entries", "projection_started"))
    )


def _original_touch_context(receipt: dict, user_digest: str) -> str | None:
    manifest = receipt.get("manifest", {})
    payload = manifest.get("input", {}) if isinstance(manifest, dict) else {}
    touches = payload.get("avatar_touches") if isinstance(payload, dict) else None
    if touches is None:
        return None
    from api.chat_execution_service import _fingerprint

    try:
        if (not isinstance(touches, list) or not 1 <= len(touches) <= 8
                or payload.get("version") != 3 or payload.get("source") != "desktop_ui"
                or payload.get("principal") != "owner" or manifest.get("principal") != "owner"
                or (receipt.get("user_reference") or {}).get("digest") != user_digest
                or _fingerprint(payload) != receipt.get("fingerprint")):
            raise ValueError("original touch receipt mismatch")
        observations = [AvatarTouch.model_validate(touch) for touch in touches]
    except (ValueError, TypeError) as exc:
        raise _fail("regeneration_touch_evidence_unavailable", "元のタッチ情報を確認できないため保留します。") from exc
    return format_avatar_touch_context(observations)


def preview_history(room, entry_id, edit_token):
    from api import chat_history_regeneration, service
    from api.chat_execution_service import _resources

    if service.lite_travel.is_presence_locked(room):
        raise _fail("presence_locked", "独立お出かけ中は再生成できません。")
    token, _, _ = _selector(room, entry_id, edit_token, "preview")
    root, store = _resources(room)
    snapshot = chat_history_regeneration.snapshot(root, room, token, store, preview_only=True)
    return {field: snapshot.get(field) for field in (
        "revision", "user_preview", "attachment_count", "replaced_count", "first_replaced", "last_replaced"
    )}


def _history_run_snapshot(root, room, token, store, preview_revision, *, own_request=None):
    from api import chat_history_regeneration

    snapshot = chat_history_regeneration.snapshot(root, room, token, store, own_request=own_request)
    if snapshot["revision"] != preview_revision:
        raise _fail("regeneration_history_conflict", "会話や添付が変更されました。範囲を確認し直してください。")
    snapshot["file_digest"] = snapshot["revision"]
    return snapshot


def _food_context(results):
    return (
        "この発言で取得済みのアイテム使用時データです。reserved は取り置き中、"
        "confirmed は消費済みです。記録された味や食感を使い、アイテム操作は再実行しないでください。\n"
        + json.dumps(results, ensure_ascii=False)
    )


def _touch_decision_context(root, receipt, user_digest):
    from api import avatar_cheek_context, avatar_hand_context

    if not receipt or not (receipt.get("avatar_hand_offer_ids") or receipt.get("avatar_cheek_stroke_ids")):
        return ""
    if (receipt.get("user_reference") or {}).get("digest") != user_digest:
        raise _fail("regeneration_touch_evidence_unavailable", "元の発言とタッチ記録が一致しません。")
    try:
        return "\n\n".join(
            text for kind in (avatar_hand_context, avatar_cheek_context)
            if (text := kind.format_context(kind.attached(root, receipt)))
        )
    except (OSError, ValueError, RuntimeError) as exc:
        raise _fail("regeneration_touch_evidence_unavailable", "元のタッチ記録を確認できません。") from exc


def _history_model_input(root, store, context, snapshot):
    from chat_attachment_parts import build_attachment_part
    from src.features.item_manager import read_food_uses

    messages = [dict(message) for message in snapshot["messages"]]
    supplement = ["保存済みのユーザー発言に対する返答だけを作成してください。確認できない操作結果を断定しないでください。"]
    source_id = snapshot.get("source_request_id")
    if source_id:
        receipt = store.get(source_id, context)
        if receipt:
            touch = _original_touch_context(receipt, snapshot.get("user_digest"))
            if touch:
                supplement.append(touch)
            touch_decisions = _touch_decision_context(root, receipt, snapshot.get("user_digest"))
            if touch_decisions:
                supplement.append(touch_decisions)
        try:
            results = read_food_uses(root, source_id, context)
        except (ValueError, OSError) as exc:
            raise _fail("regeneration_food_evidence_unavailable", "元の発言の飲食結果を確認できません。") from exc
        if results:
            supplement.append(_food_context(results))
    messages[-1]["content"] += "\n\n【再生成の補足】" + "\n".join(supplement)
    attachment_parts = []
    for item in snapshot.get("attachment_metadata", []):
        try:
            raw_path = Path(str(item["path"]))
            if raw_path.is_absolute() or any(part in {"", ".", ".."} for part in raw_path.parts):
                raise ValueError("attachment path escaped room")
            requested = (root / raw_path).resolve(strict=True)
            room_root = root.resolve()
            if not requested.is_relative_to(room_root) or not requested.is_file():
                raise ValueError("attachment is outside room")
            with get_file_lock(str(requested)):
                opened = (root / raw_path).resolve(strict=True)
                if opened != requested or not opened.is_relative_to(room_root):
                    raise ValueError("attachment changed while reading")
                with opened.open("rb") as handle:
                    data = handle.read(int(item["size"]) + 1)
            media_type = str(item["media_type"])
            if (len(data) != int(item["size"]) or hashlib.sha256(data).hexdigest() != item["digest"]):
                raise ValueError("attachment identity changed")
            attachment_parts.append(build_attachment_part(
                data, raw_path.name, media_type,
            ))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise _fail("regeneration_original_attachment", "元の添付が変更されたか、確認できません。") from exc
    return messages, tuple(attachment_parts)


def _snapshot(root: Path, room: str, token: dict, store, *, own_request=None):
    from api import service

    if any(record["request_id"] != own_request for record in store.list_blocking_records(store.context())):
        raise _fail("regeneration_unresolved", "進行中の送信または未確認の操作を先に確認してください。")
    if token["origin"] != "receipt" or token["role_key"] not in {"user", "agent"}:
        raise _fail("regeneration_not_proven", "正式に記録された最新のテキスト発言が対象です。")
    reply_only = token["role_key"] == "user"
    if reply_only:
        mutations._receipt_eligible(root, token, allow_retained_user=True)
    else:
        mutations._receipt_eligible(root, token)
    original_receipt = store.get(token["request_id"], token["recovery_context"])
    if reply_only and not has_no_saved_reply(original_receipt):
        raise _fail("regeneration_not_proven", "返答が残っていない停止済みの送信だけを作り直せます。")
    from api.chat_history_pagination import list_conversation_log_files

    def _visible_message(block_row):
        value = mutations._parsed(block_row)
        if value and value.get("mutation", {}).get("deleted"):
            return None
        role_name = "user" if block_row["header"].startswith("## USER:") else "agent" if block_row["header"].startswith("## AGENT:") else None
        if not role_name or not mutations._raw_body_is_eligible(block_row, value, role_name):
            return None
        parts = mutations._legacy_body_metadata(block_row["content"]) if value is None else None
        body = value["body"] if value else parts[0]
        if role_name == "agent":
            # 旧応答などに残った感情・記憶タグは、表示用と同じ規則で除く。
            body = service.utils.clean_persona_text(body)
        if not body.strip():
            return None
        return {"role": role_name, "content": body}

    paths = list_conversation_log_files(root / "logs")
    if (root / "log.txt").exists():
        paths.insert(0, root / "log.txt")
    target_raw = ""
    needed = 50 if reply_only else 51
    chunks = []
    eligible_count = 0
    saw_latest_nonempty = False
    for path in reversed(paths):
        name = path.relative_to(root).as_posix()
        path = mutations._target_path(root, name)
        with locked_file(path):
            raw = path.read_bytes().decode("utf-8")
        if name == token["file"]:
            target_raw = raw
        file_blocks = [(name, item) for item in mutations._blocks(raw)]
        if not file_blocks:
            continue
        if not saw_latest_nonempty:
            saw_latest_nonempty = True
            if name != token["file"]:
                chunks.append(file_blocks)
                break
        chunks.append(file_blocks)
        for _, item in file_blocks:
            if _visible_message(item) is not None:
                eligible_count += 1
        if eligible_count >= needed and (target_raw or name != token["file"]):
            break
    records = [row for chunk in reversed(chunks) for row in chunk]
    if not records or (not reply_only and len(records) < 2):
        raise _fail("regeneration_not_proven", "対象の発言を確認できません。")
    name, block = records[-1]
    identity = mutations._current_identity(room, name, block)
    parsed = identity[-1]
    expected_identity = (token["request_id"], token["recovery_context"], token["role_key"], "receipt")
    if (name != token["file"] or block["ordinal"] != token["ordinal"]
            or identity[0] != token["entry_id"] or block["entry_digest"] != token["entry_digest"]
            or block["prefix_digest"] != token["prefix_digest"] or block["header"] != token["header"]
            or identity[1:5] != expected_identity or not parsed or parsed.get("mutation", {}).get("deleted")
            or not mutations._raw_body_is_eligible(block, parsed, token["role_key"])):
        raise _fail("regeneration_target_changed", "対象が最新の発言であることを確認できません。履歴を更新してください。")
    if reply_only:
        if parsed.get("mutation"):
            food_request_id = token["request_id"]
            touch_receipt, user_digest = None, parsed["digest"]
        else:
            user = verify_entry(root, original_receipt["user_reference"])
            if user["digest"] != parsed["digest"]:
                raise _fail("regeneration_target_changed", "元の発言の保存内容を確認できません。")
            food_request_id = token["request_id"]
            touch_receipt, user_digest = original_receipt, user["digest"]
    else:
        turn = len(records) - 2
        while turn >= 0 and _is_read_only_item_block(records[turn][1]):
            turn -= 1
        if turn < 0:
            raise _fail("regeneration_target_changed", "元のユーザー発言を確認できません。")
        user_name, user = records[turn]
        tool_blocks = records[turn + 1:-1]
        user_parsed = mutations._parsed(user)
        manifest = original_receipt.get("manifest")
        reply_to = manifest.get("reply_to") if _is_regeneration(original_receipt) else None
        food_request_id = reply_to or parsed["request_id"]
        if (not user_parsed or user_name != name or user_parsed["role_key"] != "user"
                or not user["header"].startswith("## USER:")
                or user_parsed["request_id"] != (reply_to or parsed["request_id"])
                or user_parsed["context"] != parsed["context"] or user_parsed.get("mutation", {}).get("deleted")
                or not mutations._raw_body_is_eligible(user, user_parsed, "user")):
            raise _fail("regeneration_target_changed", "最新の通常テキスト一往復であることを確認できません。")
        touch_receipt = store.get(reply_to, token["recovery_context"]) if reply_to else original_receipt
        user_digest = user_parsed["digest"]
        if len(parsed.get("mutation", {}).get("actions", {})) >= 128:
            raise _fail("message_mutation_quota", "同一発言への変更履歴が上限に達したため、生成を開始しません。")
        refs = original_receipt.get("response_references", [])
        if len(refs) != len(tool_blocks) + 1 or refs[-1].get("role_key") != "agent":
            raise _fail("regeneration_compound_response", "複合応答は再生成の対象外です。")
        for ref, (tool_file, tool) in zip(refs[:-1], tool_blocks):
            part = mutations._parsed(tool)
            if (not part or not str(ref.get("role_key", "")).startswith("tool:")
                    or tool_file != ref.get("path") or tool["header"] != ref.get("header")
                    or part["digest"] != ref.get("digest") or part["role_key"] != ref["role_key"]
                    or part["request_id"] != parsed["request_id"] or part["context"] != parsed["context"]):
                raise _fail("regeneration_compound_response", "アイテム閲覧の記録を照合できません。")
    # 追加取得やgraph処理をせず、保存済みの可視テキストだけを最大50発言渡す。
    messages = []
    for _, previous in reversed(records if reply_only else records[:-1]):
        item = _visible_message(previous)
        if item is not None:
            messages.append(item)
            if len(messages) >= 50:
                break
    messages.reverse()
    if sum(len(m["content"]) for m in messages) > 500_000:
        raise _fail("regeneration_context_limit", "今回の限定再生成で扱える会話量を超えています。")
    touch_context = _original_touch_context(touch_receipt, user_digest) if touch_receipt else None
    if touch_context:
        messages[-1]["content"] += "\n\n" + touch_context
    touch_decisions = _touch_decision_context(root, touch_receipt, user_digest)
    if touch_decisions:
        messages[-1]["content"] += "\n\n" + touch_decisions
    if food_request_id:
        from src.features.item_manager import read_food_uses

        try:
            results = read_food_uses(root, food_request_id, token["recovery_context"])
        except (ValueError, OSError) as exc:
            raise _fail("regeneration_food_evidence_unavailable", "飲食結果を確認できないため保留します。") from exc
        if results:
            messages[-1]["content"] += "\n\n【システム補足】" + _food_context(results)
        elif reply_only or _is_regeneration(original_receipt):
            messages[-1]["content"] += "\n\n【システム補足】確認できないアイテムの使用結果を断定しないでください。"
    return {"messages": messages, "original": {"header": block["header"], "content": block["content"]},
            "file_digest": hashlib.sha256(target_raw.encode()).hexdigest(),
            "user_mutated": bool(reply_only and parsed.get("mutation"))}


def _mutation_operation(record):
    manifest = record["manifest"]
    return SimpleNamespace(edit_token=manifest["edit_token"], action_id=record["request_id"],
                           content=record.get("generated", {}).get("text"), confirmed=True)


def _view(room, entry_id, action_id, root, record):
    view = {"room_id": room, "entry_id": entry_id, "action_id": action_id,
            "state": "not_started", "can_apply": False, "can_discard": False}
    if record is None:
        return view
    stopped = text_regeneration_owner_stopped(record)
    stored = record["state"]
    view["reason"] = record.get("reason_code", "")
    if stored == "completed":
        # 以後の編集・削除を旧結果で上書きしない。表示本文は履歴の正本だけ。
        view["state"] = "applied"
    elif stored in {"failed", "cancelled"}:
        view["state"] = "conflict" if record.get("reason_code") == "regeneration_history_conflict" else stored
        if stored == "failed":
            view["failure_message"] = _FAILURE_MESSAGES.get(view["reason"], "返答を再生成できませんでした。")
    elif stored in {"response_ready", "postprocessing"}:
        manifest = record["manifest"]
        if manifest.get("history_revision"):
            from api import chat_history_regeneration
            result_saved = bool(chat_history_regeneration.saved(root, record, _reply_entry(room, record)))
        elif manifest.get("reply_to"):
            result_saved = bool(_saved_reply(root, room, record))
        else:
            result_saved = mutations.read_mutation_result(room, entry_id, manifest["edit_token"], record["request_id"])["state"] == "applied"
        view["state"] = "prepared"
        view["can_apply"] = stopped
        # appliedでも台帳完了を明示操作で確定する。GETからログ・台帳を書かない。
        view["result_saved"] = result_saved
    elif stored in {"accepted", "running"}:
        view["state"] = "unknown" if stopped else "running"
        view["can_discard"] = stopped
    else:
        view["state"] = "unknown"
    return view


def read_result(room, entry_id, edit_token, action_id, *, principal="owner"):
    if principal != "owner":
        raise ChatExecutionError("owner_required", 403)
    from api.chat_execution_service import _resources
    _, request_id, fingerprint = _selector(room, entry_id, edit_token, action_id)
    root, store = _resources(room)
    record = _record(store, store.context(), request_id, fingerprint)
    return _view(room, entry_id, action_id, root, record)


def public_receipt(room, context, record):
    from api.chat_execution_service import _base_state, _resources
    root, _ = _resources(room)
    manifest = record["manifest"]
    result = _view(room, manifest["entry_id"], manifest["action_id"], root, record)
    view = _base_state(room, record["request_id"], context)
    state = {"completed": "completed", "failed": "failed", "cancelled": "interrupted"}.get(record["state"], "outcome_unknown")
    view.update(state=state, next_poll_after_ms=0, reason_code="text_regeneration_pending",
                revision=record["revision"], regeneration={"entry_id": manifest["entry_id"],
                "action_id": manifest["action_id"], "edit_token": manifest["edit_token"]},
                regeneration_state=result)
    return view


def _reply_entry(room, record):
    generated = record["generated"]
    entry = make_entry(record["request_id"], record["recovery_context"], "agent", f"## AGENT:{room}",
                       generated["text"], generated["metadata"])
    if record["manifest"].get("history_revision"):
        entry = make_mutated_entry(entry, generated["text"], {
            "entry_uid": hashlib.sha256(record["request_id"].encode()).hexdigest()[:32],
            "origin": "receipt", "version": 1, "previous_digest": entry["digest"],
            "deleted": False, "actions": {record["request_id"]: record["fingerprint"]},
        })
    return entry


def _saved_reply(root, room, record):
    from api import service

    entry = _reply_entry(room, record)
    reference = {"path": mutations._decode(record["manifest"]["edit_token"])["file"],
                 "request_id": entry["request_id"], "recovery_context": entry["recovery_context"],
                 "role_key": entry["role_key"], "header": entry["header"], "digest": entry["digest"],
                 "message_id": service._message_id_for_client("AGENT", room, entry["content"])}
    try:
        verify_entry(root, reference)
    except ChatLogError as exc:
        if exc.code == "receipt_missing":
            return None
        raise
    return reference


def _append_recovered_reply(room, root, store, record):
    from api import service
    from api import chat_food_reservation

    with service._get_room_lock(room), chat_food_reservation.decision_lock(root):
        saved = _saved_reply(root, room, record)
        if saved:
            _confirm_turn_effects(root, store, record, saved)
            return saved
        manifest = record["manifest"]
        token = mutations._decode(manifest["edit_token"])
        snapshot = _snapshot(root, room, token, store, own_request=record["request_id"])
        if snapshot["file_digest"] != manifest["file_digest"]:
            raise _fail("regeneration_history_conflict", "生成中に会話が変わったため、返答を追記しません。")
        result = append_once(root, token["file"], _reply_entry(room, record), expected_file_digest=manifest["file_digest"])
        service.utils.invalidate_chat_log_cache(str(root / token["file"]))
        _confirm_turn_effects(root, store, record, result)
        return result


def _confirm_turn_effects(root, store, record, reference):
    from api import avatar_cheek_context, avatar_hand_context, chat_final_input
    from src.features.item_manager import settle_food_uses

    source_id = record["manifest"].get("reply_to")
    if source_id:
        verify_entry(root, reference)
        source = store.get(source_id, record["recovery_context"])
        if source:
            avatar_hand_context.saved(root, source)
            avatar_cheek_context.saved(root, source)
        settle_food_uses(root, source_id, record["recovery_context"], confirmed=True)
        chat_final_input.forget(root, source_id)


def _apply(room, root, store, record):
    manifest, attempt = record["manifest"], record["attempt_id"]
    try:
        record = store.transition(record["request_id"], attempt, "postprocessing")
        if manifest.get("history_revision"):
            from api import chat_food_reservation, chat_history_regeneration, service

            with service._get_room_lock(room), chat_food_reservation.decision_lock(root):
                reference = chat_history_regeneration.apply(
                    root, room, mutations._decode(manifest["edit_token"]), store, record, _reply_entry(room, record)
                )
                _confirm_turn_effects(root, store, record, reference)
            return store.transition(record["request_id"], attempt, "completed", owner_released=True,
                                    agent_reference=reference, response_references=[reference])
        if manifest.get("reply_to"):
            reference = _append_recovered_reply(room, root, store, record)
            return store.transition(record["request_id"], attempt, "completed", owner_released=True,
                                    agent_reference=reference, response_references=[reference])
        # 既にatomic replaceが終わった中断窓では、再照合だけで完了する。
        result = mutations.read_mutation_result(room, manifest["entry_id"], manifest["edit_token"], record["request_id"])
        if result["state"] != "applied":
            snapshot = _snapshot(root, room, mutations._decode(manifest["edit_token"]), store, own_request=record["request_id"])
            if snapshot["file_digest"] != manifest["file_digest"]:
                raise _fail("regeneration_history_conflict", "生成中に会話が変わったため、元の返答を保持します。")
            mutations._mutate(room, manifest["entry_id"], _mutation_operation(record), principal="owner", deleted=False,
                              regeneration_file_digest=manifest["file_digest"])
        return store.transition(record["request_id"], attempt, "completed", owner_released=True)
    except Exception as exc:
        # 書込み結果不明ならpreparedのまま保持し、次の明示反映で照合する。
        known_conflict = isinstance(exc, (ChatExecutionError, ChatLogError)) and exc.status_code == 409
        store.transition(record["request_id"], attempt, "failed" if known_conflict else "postprocessing",
                         owner_released=True, reason_code="regeneration_history_conflict" if known_conflict else "regeneration_apply_unknown")
        raise


def regenerate(room, entry_id, request, *, principal="owner"):
    if principal != "owner":
        raise ChatExecutionError("owner_required", 403)
    if getattr(request, "confirmed", False) is not True:
        raise ChatExecutionError("explicit_confirmation_required", 422)
    if getattr(request, "operation", None) not in {"generate", "apply", "discard"}:
        raise ChatExecutionError("invalid_regeneration_operation", 422)
    from api import service
    from api.chat_execution_service import _resources
    if service.lite_travel.is_presence_locked(room):
        raise _fail("presence_locked", "独立お出かけ中は再生成できません。")
    token, request_id, fingerprint = _selector(room, entry_id, request.edit_token, request.action_id)
    root, store = _resources(room)
    context = store.context()
    existing = _record(store, context, request_id, fingerprint)
    operation = request.operation
    preview_revision = getattr(request, "preview_revision", None)

    def snapshot_for(record_id=None):
        if preview_revision:
            return _history_run_snapshot(root, room, token, store, preview_revision, own_request=record_id)
        return _snapshot(root, room, token, store, own_request=record_id)

    if operation == "generate" and existing and existing["manifest"].get("history_revision") != preview_revision:
        raise _fail("regeneration_action_conflict", "同じ操作IDで別の再生成範囲を指定できません。")
    if operation == "discard":
        record = store.discard_text_regeneration(request_id, context)
    elif operation == "apply":
        if existing is None:
            raise _fail("regeneration_not_received", "保存済みの生成結果を確認できません。")
        if existing["state"] == "completed":
            record = existing
        else:
            record = store.claim_text_regeneration_projection(request_id, context)
            record = _apply(room, root, store, record)
    elif existing is not None:
        # 連打・別画面・再送は現在の結果を返すだけ。生成へ戻らない。
        record = existing
    else:
        from api import chat_food_reservation
        with service._get_room_lock(room), chat_food_reservation.decision_lock(root):
            existing = _record(store, context, request_id, fingerprint)
            if existing is not None:
                record, created = existing, False
            else:
                try:
                    snapshot = snapshot_for()
                except ChatExecutionError:
                    # 別processが先に同actionを受理した窓も、状態の照合へ戻す。
                    existing = _record(store, context, request_id, fingerprint)
                    if existing is not None:
                        return _view(room, entry_id, request.action_id, root, existing)
                    raise
                manifest = {"principal": "owner", "instrumentation_version": PROTOCOL, "entry_id": entry_id,
                            "action_id": request.action_id, "edit_token": request.edit_token,
                            "original": snapshot["original"], "file_digest": snapshot["file_digest"]}
                if preview_revision:
                    manifest.update(history_revision=preview_revision, history_file=snapshot["file"],
                                    history_user_entry_digest=snapshot["user_entry_digest"], history_user_file=snapshot["user_file"])
                    if snapshot.get("source_request_id"):
                        manifest["reply_to"] = snapshot["source_request_id"]
                elif token["role_key"] == "user":
                    manifest["reply_to"] = token["request_id"]
                record, created = store.claim(request_id, context, fingerprint, manifest, current_owner())
        if created:
            attempt = record["attempt_id"]
            stage = "verify"
            try:
                # 別プロセスがsnapshot取得後・claim前に完了した場合も、モデル呼出しの前に止める。
                snapshot = snapshot_for(request_id)
                if snapshot["file_digest"] != record["manifest"]["file_digest"]:
                    raise _fail("regeneration_history_conflict", "会話が更新されたため、生成を開始しません。")
                from api import chat_final_input
                from api.chat_text_regeneration import generate_from_final_input, generate_text

                source_id = record["manifest"].get("reply_to")
                checkpoint = None
                if token["role_key"] == "user" and source_id and not snapshot.get("replaced_count") and not snapshot.get("user_mutated"):
                    source = store.get(source_id, context)
                    if source and has_no_saved_reply(source):
                        try:
                            original = verify_entry(root, source["user_reference"])
                            if original["digest"] == source["user_reference"]["digest"]:
                                checkpoint = chat_final_input.load(root, source)
                        except ChatLogError as exc:
                            if exc.code == "receipt_corrupt":
                                checkpoint = None
                            else:
                                raise _fail("regeneration_final_input_invalid", _FAILURE_MESSAGES["regeneration_final_input_invalid"]) from exc
                        except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
                            raise _fail("regeneration_final_input_invalid", _FAILURE_MESSAGES["regeneration_final_input_invalid"]) from exc
                if preview_revision:
                    from api.chat_execution_service import _ensure_attachment_model_support

                    metadata = snapshot.get("attachment_metadata", [])
                    if metadata:
                        try:
                            _ensure_attachment_model_support(room, metadata, allow_anthropic_pdf=True)
                        except ChatExecutionError as exc:
                            raise _fail("regeneration_original_attachment", str(exc)) from exc
                if checkpoint is not None:
                    messages, attachment_parts = (), ()
                elif preview_revision:
                    messages, attachment_parts = _history_model_input(root, store, context, snapshot)
                else:
                    messages, attachment_parts = snapshot["messages"], ()
                record = store.transition(request_id, attempt, "running", generation_started=True)
                stage = "model"
                if checkpoint is not None:
                    generated = generate_from_final_input(room, checkpoint)
                elif attachment_parts:
                    generated = generate_text(room, messages, attachment_parts=attachment_parts)
                else:
                    generated = generate_text(room, messages)
                stage = "save"
                # provider実装・合成agentのどちらも同じ保存時検証を通す。
                text = mutations._content(generated["text"])
                if not mutations._raw_body_is_eligible({"content": text}, None, "agent", displayed_content=text):
                    raise _fail("regeneration_output_unsupported", "通常テキスト以外の生成結果は反映しません。")
                from api.chat_execution_service import _metadata
                model = service.utils.sanitize_model_name(generated.get("model", ""))
                record = store.transition(request_id, attempt, "response_ready",
                                          generated={"text": text, "model": model, "metadata": _metadata() + " | " + model})
            except Exception as exc:
                # このexecutorからは以後反映しない。元返答を保持し、同actionの生成は終了。
                from api.chat_text_regeneration import TextRegenerationError

                if isinstance(exc, (ChatExecutionError, TextRegenerationError)):
                    reason = exc.code
                else:
                    reason = "regeneration_storage_failed" if stage == "save" else "regeneration_generation_failed"
                store.transition(request_id, attempt, "failed", owner_released=True, reason_code=reason)
                logger.warning("Desktop再生成が停止 request=%s stage=%s reason=%s", request_id, stage, reason)
                if isinstance(exc, ChatExecutionError):
                    raise
                raise _fail(reason, _FAILURE_MESSAGES.get(reason, "返答を再生成できませんでした。")) from None
            record = _apply(room, root, store, record)
    return _view(room, entry_id, request.action_id, root, record)
