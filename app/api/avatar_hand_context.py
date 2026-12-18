"""手の差し出しを一つの正式な会話の受領に結び付ける。"""
from contextlib import closing
from datetime import datetime, timedelta
import sqlite3

from api import avatar_hand_offer, avatar_touch_journal as journal
from api.record_notes import RecordNotesError

_LIMIT = 8
_OUTCOMES = {
    "returned": "あなたはその手を握り返した。",
    "declined": "あなたはその場では見送った。",
    "undetermined": "握り返すかどうかの判断は未確定だった。",
    "off": "",
}
_TABLE = "avatar_hand_chat"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS avatar_hand_chat (
    operation_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    context TEXT NOT NULL,
    offered_at TEXT NOT NULL,
    outcome TEXT NOT NULL,
    response_saved INTEGER NOT NULL DEFAULT 0
)
"""


def _has_table(conn, name):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _read(conn, request_id, context, *, pending_only=False):
    return conn.execute(
        "SELECT operation_id, offered_at, outcome FROM avatar_hand_chat WHERE request_id=? AND context=? "
        "AND (?=0 OR response_saved=0) ORDER BY offered_at, operation_id",
        (request_id, context, int(pending_only)),
    ).fetchall()


def prepare(root, request_id, context, reference):
    """送信時点で使える手の記録を凍結する。同じ送信の再開は記録時刻で再選択しない。"""
    path = journal._path_for_root(root)
    if not path.is_file():
        return []
    lower = journal._utc(reference - timedelta(minutes=30))
    upper = journal._utc(reference)
    expired = journal._utc(reference - timedelta(seconds=avatar_hand_offer.PENDING_SECONDS))
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if not _has_table(conn, "avatar_hand_offer"):
                return []
            conn.execute(_SCHEMA)
            conn.execute("CREATE INDEX IF NOT EXISTS avatar_hand_chat_by_request ON avatar_hand_chat(context, request_id)")
            existing = _read(conn, request_id, context)
            if existing:
                return existing
            offers = conn.execute("""
                SELECT o.operation_id, o.offered_at, o.result
                FROM avatar_hand_offer AS o LEFT JOIN avatar_hand_chat AS bound USING(operation_id)
                WHERE bound.operation_id IS NULL AND o.offered_at >= ? AND o.offered_at <= ?
                  AND ((o.result != 'pending' AND o.resolved_at <= ?) OR (o.result = 'pending' AND o.offered_at <= ?))
                ORDER BY o.offered_at DESC, o.operation_id DESC LIMIT ?
            """, (lower, upper, upper, expired, _LIMIT)).fetchall()
            entries = [(key, at, "undetermined" if result == "pending" else result)
                       for key, at, result in reversed(offers)]
            conn.executemany(
                "INSERT INTO avatar_hand_chat(operation_id, request_id, context, offered_at, outcome) VALUES (?,?,?,?,?)",
                [(key, request_id, context, at, result) for key, at, result in entries],
            )
            return entries
    except sqlite3.Error as exc:
        raise RecordNotesError("hand_context_unavailable", "手を差し出した記録を会話に引き継げませんでした。") from exc


def _access(root, request_id, context, *, decision=None, pending_only=False):
    path = journal._path_for_root(root)
    if not path.is_file():
        return []
    mode = "ro" if decision is None else "rw"
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=" + mode, uri=True, timeout=3)) as conn, conn:
            if not _has_table(conn, _TABLE):
                return []
            if decision is None:
                return _read(conn, request_id, context, pending_only=pending_only)
            if decision == "saved":
                conn.execute("UPDATE avatar_hand_chat SET response_saved=1 WHERE request_id=? AND context=?",
                             (request_id, context))
            else:
                conn.execute("DELETE FROM avatar_hand_chat WHERE request_id=? AND context=? AND response_saved=0",
                             (request_id, context))
            return []
    except sqlite3.Error as exc:
        raise RecordNotesError("hand_context_unavailable", "会話に結び付いたタッチ記録を確認できませんでした。") from exc


def attached(root, receipt):
    ids = receipt.get("avatar_hand_offer_ids")
    if not ids:
        return []
    rows = _access(root, receipt["request_id"], receipt["recovery_context"])
    if [row[0] for row in rows] != ids:
        raise RecordNotesError("hand_context_unavailable", "元の手を差し出した記録を確認できません。")
    return rows


def saved(root, receipt):
    if attached(root, receipt):
        _access(root, receipt["request_id"], receipt["recovery_context"], decision="saved")


def cancel(root, request_id, context):
    _access(root, request_id, context, decision="cancelled")


def reconcile_delete(root, room, store, request_id, context):
    """正式返答または元発言の削除を、同じ発言変更のlock内で照合する。"""
    from api import chat_food_reservation

    receipt = store.get(request_id, context)
    if not receipt or not receipt.get("avatar_hand_offer_ids"):
        return
    if not _access(root, request_id, context, pending_only=True):
        return
    if chat_food_reservation._reply_saved(root, room, store, receipt):
        saved(root, receipt)
    elif (not receipt.get("agent_reference") and receipt["state"] != "completed"
          and chat_food_reservation._user_cancelled(root, receipt)):
        cancel(root, request_id, context)


def format_context(rows):
    if not rows:
        return ""
    lines = ["【この会話の直前に起きたこと】"]
    for _, offered_at, result in rows:
        time_label = datetime.fromisoformat(offered_at).astimezone().strftime("%H:%M")
        outcome = _OUTCOMES.get(result, _OUTCOMES["undetermined"])
        lines.append(f"- {time_label}ごろ、相手が手を差し出した。{outcome}")
    return "\n".join(lines)
