"""頬を撫でた記録と判断結果を、同じ通常送信に一度だけ結び付ける。"""
from contextlib import closing
from datetime import datetime, timedelta
import sqlite3

from api import avatar_cheek_stroke as cheek, avatar_touch_journal as journal
from api.avatar_hand_context import _has_table
from api.record_notes import RecordNotesError
from api.schemas import describe_avatar_touch

_TABLE = "avatar_cheek_chat"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS avatar_cheek_chat (
    event_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    context TEXT NOT NULL,
    event_at TEXT NOT NULL,
    payload TEXT NOT NULL,
    outcome TEXT NOT NULL,
    response_saved INTEGER NOT NULL DEFAULT 0
)
"""
_OUTCOMES = {
    "reacted": "あなたは穏やかに応じた。",
    "declined": "あなたはその場では反応を控えた。",
    "undetermined": "どう応じるかの判断は未確定だった。",
    "off": "",
}


def _read(conn, request_id, context, *, pending_only=False):
    return conn.execute(
        "SELECT event_id, event_at, payload, outcome FROM avatar_cheek_chat "
        "WHERE request_id=? AND context=? AND (?=0 OR response_saved=0) ORDER BY event_at, event_id",
        (request_id, context, int(pending_only)),
    ).fetchall()


def _error():
    return RecordNotesError("cheek_context_unavailable", "会話に使う頬のタッチ記録を確認できません。")


def prepare(root, request_id, context, reference):
    path = journal._path_for_root(root)
    if not path.is_file():
        return []
    lower, upper = journal._utc(reference - timedelta(minutes=30)), journal._utc(reference)
    expired = journal._utc(reference - timedelta(seconds=cheek.PENDING_SECONDS))
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=3)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if not _has_table(conn, "avatar_cheek_stroke"):
                return []
            conn.execute(_SCHEMA)
            conn.execute("CREATE INDEX IF NOT EXISTS avatar_cheek_chat_by_request ON avatar_cheek_chat(context, request_id)")
            if entries := _read(conn, request_id, context):
                return entries
            rows = conn.execute("""
                SELECT stroke.event_id, MIN(stroke.ended_at, stroke.claimed_at), stroke.payload, stroke.result
                FROM avatar_cheek_stroke AS stroke LEFT JOIN avatar_cheek_chat AS bound USING(event_id)
                WHERE bound.event_id IS NULL AND stroke.ended_at >= ? AND stroke.claimed_at <= ?
                  AND ((stroke.result != 'pending' AND stroke.resolved_at <= ?)
                    OR (stroke.result = 'pending' AND stroke.claimed_at <= ?))
                ORDER BY 2 DESC, stroke.event_id DESC LIMIT 8
            """, (lower, upper, upper, expired)).fetchall()
            entries = [(key, at, payload, "undetermined" if outcome == "pending" else outcome)
                       for key, at, payload, outcome in reversed(rows)]
            conn.executemany(
                "INSERT INTO avatar_cheek_chat(event_id, request_id, context, event_at, payload, outcome) "
                "VALUES (?,?,?,?,?,?)",
                [(key, request_id, context, at, payload, outcome) for key, at, payload, outcome in entries],
            )
            return entries
    except sqlite3.Error as exc:
        raise _error() from exc


def _access(root, request_id, context, *, action=None, pending_only=False):
    path = journal._path_for_root(root)
    if not path.is_file():
        return []
    mode = "ro" if action is None else "rw"
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=" + mode, uri=True, timeout=3)) as conn, conn:
            if not _has_table(conn, _TABLE):
                return []
            if action is None:
                return _read(conn, request_id, context, pending_only=pending_only)
            if action == "saved":
                conn.execute("UPDATE avatar_cheek_chat SET response_saved=1 WHERE request_id=? AND context=?",
                             (request_id, context))
            else:
                conn.execute("DELETE FROM avatar_cheek_chat WHERE request_id=? AND context=? AND response_saved=0",
                             (request_id, context))
            return []
    except sqlite3.Error as exc:
        raise _error() from exc


def attached(root, receipt):
    ids = receipt.get("avatar_cheek_stroke_ids")
    if not ids:
        return []
    rows = _access(root, receipt["request_id"], receipt["recovery_context"])
    if [row[0] for row in rows] != ids:
        raise _error()
    return rows


def saved(root, receipt):
    if attached(root, receipt):
        _access(root, receipt["request_id"], receipt["recovery_context"], action="saved")


def reconcile_delete(root, room, store, request_id, context):
    from api import chat_food_reservation

    receipt = store.get(request_id, context)
    if not receipt or not receipt.get("avatar_cheek_stroke_ids") or not _access(root, request_id, context, pending_only=True):
        return
    if chat_food_reservation._reply_saved(root, room, store, receipt):
        saved(root, receipt)
    elif (not receipt.get("agent_reference") and receipt["state"] != "completed"
          and chat_food_reservation._user_cancelled(root, receipt)):
        _access(root, request_id, context, action="cancelled")


def format_context(rows):
    if not rows:
        return ""
    lines = ["【この会話の前に起きた頬へのタッチ】"]
    for _, at, payload, outcome in rows:
        event = journal.AvatarTouchEvent.model_validate_json(payload)
        time = datetime.fromisoformat(at).astimezone().strftime("%H:%M")
        duration = f"（{event.count}回、合計約{event.duration_ms / 1000:.1f}秒）"
        lines.append(f"- {time}ごろ、{describe_avatar_touch(event)}{duration}。"
                     + _OUTCOMES.get(outcome, _OUTCOMES["undetermined"]))
    return "\n".join(lines)
