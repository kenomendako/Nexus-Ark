"""独自UIの正式ログを正本として取り置きを確定・解除する。"""
from file_lock_utils import locked_file

from api.chat_execution_log import ChatLogError, verify_entry
from src.features.item_manager import read_food_uses, settle_food_uses


def decision_lock(root):
    # 取得順はプロセス内room lock、これ、ログ、アイテムの順。モデル呼出しは含めない。
    return locked_file(root / "metadata" / "desktop_reply_decision")


def _verified(root, reference):
    if not reference:
        return False
    try:
        verify_entry(root, reference)
    except ChatLogError as exc:
        if exc.code == "receipt_missing":
            return False
        raise
    return True


def _reply_saved(root, room, store, receipt):
    from api import chat_execution_service, chat_history_regeneration, chat_message_regeneration

    reference = receipt.get("agent_reference")
    if not reference and receipt.get("projection_started"):
        references = chat_execution_service._prepared_references(receipt)
        reference = references[-1] if references else None
    if _verified(root, reference):
        return True
    # 再生成で書き込んだ直後にプロセスが止まると、元台帳にAGENTの参照はない。
    for row in store.list_records(receipt["recovery_context"]):
        if not chat_message_regeneration._is_regeneration(row) or row["manifest"].get("reply_to") != receipt["request_id"]:
            continue
        if row["state"] not in {"postprocessing", "completed"} or not row.get("generated"):
            continue
        if row["manifest"].get("history_revision"):
            saved = chat_history_regeneration.saved(root, row, chat_message_regeneration._reply_entry(room, row))
        else:
            saved = chat_message_regeneration._saved_reply(root, room, row)
        if saved:
            return True
    return False


def _user_cancelled(root, receipt):
    from api import chat_message_mutations as mutations

    reference = receipt.get("user_reference")
    if not reference:
        return False
    target = mutations._target_path(root, reference["path"])
    with locked_file(target):
        if not target.exists():
            return False
        for block in mutations._blocks(target.read_bytes().decode("utf-8")):
            if block["header"] != reference["header"]:
                continue
            parsed = mutations._parsed(block)
            if not parsed:
                continue
            mutation = parsed.get("mutation", {})
            if (parsed["request_id"] == receipt["request_id"] and parsed["context"] == receipt["recovery_context"]
                    and parsed["role_key"] == "user" and mutation.get("origin") == "receipt"
                    and mutation.get("deleted") is True and mutation.get("previous_digest") == reference["digest"]):
                return True
    return False


def reconcile(root, room, store, request_id, context):
    """照合可能な結果のみsettleする。呼出し側はdecision_lockを保持する。"""
    if not any(item["state"] == "reserved" for item in read_food_uses(root, request_id, context)):
        return
    receipt = store.get(request_id, context)
    if not receipt:
        return
    if _reply_saved(root, room, store, receipt):
        settle_food_uses(root, request_id, context, confirmed=True)
    elif _user_cancelled(root, receipt):
        # 逆方向の情報が読めない時にはログの削除だけで消費を巻き戻さない。
        if not receipt.get("agent_reference") and receipt["state"] != "completed":
            settle_food_uses(root, request_id, context, confirmed=False)


def reconcile_deleted_entry(root, room, store, token):
    """削除前に保存証拠を消費へ反映し、削除後はtombstoneと照合する。"""
    if token["origin"] == "legacy":
        return
    context, request_id = token["recovery_context"], token["request_id"]
    if token["role_key"] == "agent":
        from api.chat_message_regeneration import _is_regeneration

        receipt = store.get(request_id, context)
        if receipt and _is_regeneration(receipt):
            request_id = receipt["manifest"].get("reply_to")
            if not request_id:
                return
    from api import avatar_cheek_context, avatar_hand_context

    avatar_hand_context.reconcile_delete(root, room, store, request_id, context)
    avatar_cheek_context.reconcile_delete(root, room, store, request_id, context)
    reconcile(root, room, store, request_id, context)
