"""頬の反応を割り当てた部位の撫でを記録し、同じIDの判断を一度だけ開始する。"""
from __future__ import annotations

import asyncio
from contextlib import closing
from datetime import datetime, timedelta
import sqlite3

import httpx

import config_manager
from api import avatar_touch_feedback as feedback
from api import avatar_hand_offer as decisions, avatar_touch_journal as journal
from api.record_notes import RecordNotesError
from api.schemas import avatar_contact_name

PENDING_SECONDS = decisions.PENDING_SECONDS
_SCHEMA = """
CREATE TABLE IF NOT EXISTS avatar_cheek_stroke (
    event_id TEXT PRIMARY KEY, payload TEXT NOT NULL, ended_at TEXT NOT NULL,
    claimed_at TEXT NOT NULL, result TEXT NOT NULL, resolved_at TEXT
)
"""
_CRITERIA = {"gentle": "今は頬を撫でられたことに穏やかに反応したい。",
             "pass": "今は反応を控えたい。"}
_OUTCOMES = {"gentle": "reacted", "pass": "declined"}


def _unavailable():
    return RecordNotesError("cheek_stroke_unavailable", "頬のタッチ記録を確認できません。")


def _claim(room, touch, enabled):
    key = str(touch.event_id)
    now = journal._now()
    try:
        with closing(sqlite3.connect(journal._path(room), timeout=3)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            payload, _ = journal._store_event(conn, touch, now)
            conn.execute(_SCHEMA)
            active = enabled and now - touch.ended_at <= timedelta(minutes=30)
            result = "pending" if active else "off"
            timestamp = journal._utc(now)
            created = conn.execute(
                "INSERT OR IGNORE INTO avatar_cheek_stroke VALUES (?,?,?,?,?,?)",
                (key, payload, journal._utc(touch.ended_at), timestamp, result, None if active else timestamp),
            ).rowcount == 1
            row = conn.execute("SELECT * FROM avatar_cheek_stroke WHERE event_id=?", (key,)).fetchone()
    except sqlite3.Error as exc:
        raise _unavailable() from exc
    return _event(room, row), bool(created and active)


def _event(room, row):
    key, payload, ended, claimed, result, resolved = row
    touch = journal.AvatarTouchEvent.model_validate_json(payload)
    if result == "pending":
        deadline = datetime.fromisoformat(claimed) + timedelta(seconds=PENDING_SECONDS)
        if journal._now() >= deadline:
            result, resolved = "undetermined", journal._utc(deadline)
    return {"version": 1, "type": "avatar.cheek_stroke", "room_id": room, "event_id": key,
            "result": result, "started_at": journal._utc(touch.started_at), "ended_at": ended, "resolved_at": resolved}


def status(room, event_id):
    path = journal._path(room)
    row = None
    if path.is_file():
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
                if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='avatar_cheek_stroke'").fetchone():
                    row = conn.execute("SELECT * FROM avatar_cheek_stroke WHERE event_id=?", (str(event_id),)).fetchone()
        except sqlite3.Error as exc:
            raise _unavailable() from exc
    if not row:
        raise RecordNotesError("cheek_stroke_not_found", "頬のタッチ記録が見つかりません。", 404)
    return _event(room, row)


def _finish(room, key, result, change=None):
    now = journal._now()
    try:
        with closing(sqlite3.connect(journal._path(room), timeout=3)) as conn, conn:
            updated = conn.execute(
                "UPDATE avatar_cheek_stroke SET result=?, resolved_at=? WHERE event_id=? "
                "AND result='pending' AND claimed_at>?",
                (result, journal._utc(now), key, journal._utc(now - timedelta(seconds=PENDING_SECONDS))),
            )
            if updated.rowcount == 1:
                feedback.store(conn, "cheek", key, now, change)
            row = conn.execute("SELECT * FROM avatar_cheek_stroke WHERE event_id=?", (key,)).fetchone()
    except sqlite3.Error as exc:
        raise _unavailable() from exc
    return _event(room, row)


def _context(room, touch):
    context = decisions._decision_input(room)
    context["touch"] = {
        "part": touch.region_name or "頬",
        "gesture": "撫でる",
        "contact": avatar_contact_name(touch),
        "speed": {"slow": "ゆっくり", "normal": "通常", "fast": "素早く"}.get(touch.speed),
        "count": touch.count,
        "duration_ms": touch.duration_ms,
    }
    return context


async def _request_decision(key, context, model, question=None):
    choice = await decisions._request_choice(key, context, "cheek_stroke", _CRITERIA, model, question)
    return _OUTCOMES.get(choice, "undetermined")


async def stroke(room, touch):
    from api.lite_features import _ensure_main_mutation_allowed

    if touch.gesture != "stroke" or not (touch.reaction == "cheek" or touch.reaction is None and touch.part == "cheek"):
        raise RecordNotesError("invalid_cheek_stroke", "頬の反応を割り当てた部位の撫でを指定してください。", 422)
    try:
        await asyncio.to_thread(_ensure_main_mutation_allowed, room)
    except ValueError as exc:
        raise RecordNotesError("cheek_stroke_presence_locked", "独立モードの状態を確認してからお試しください。", 409) from exc
    model = config_manager.get_decision_model()
    enabled = bool(model)
    accepted, created = await asyncio.to_thread(_claim, room, touch, enabled)
    if not created:
        return accepted
    result = "undetermined"
    question = None
    if key := decisions._api_key():
        try:
            async with asyncio.timeout(decisions.CALL_TIMEOUT):
                context = await asyncio.to_thread(_context, room, touch)
                question = await feedback.optional_read(feedback.prepare, room, model)
                result = (await _request_decision(key, context, model, question) if question
                          else await _request_decision(key, context, model))
        except (TimeoutError, httpx.HTTPError, OSError, ValueError, RuntimeError, AttributeError, TypeError):
            pass
    change = await feedback.optional_read(feedback.confirm, room, model, question, result) if question else None
    return await asyncio.to_thread(_finish, room, accepted["event_id"], result, change)
