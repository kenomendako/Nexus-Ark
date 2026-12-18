"""ルームごとの、ユーザーからアバターへのタッチ記録。"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
import sqlite3
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, UUID4, model_validator

from api.record_notes import RecordNotesError, room_root, within
from api.schemas import (AvatarContactId, AvatarTouchPart, AvatarTouchParticle,
                         validate_avatar_contact_snapshot, validate_avatar_touch_region, validate_avatar_touch_wording)


class AvatarTouchEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID4
    part: AvatarTouchPart
    region_id: UUID4 | None = None
    region_name: str | None = None
    gesture: Literal["poke", "hold", "stroke"]
    wording: str | None = None
    particle: AvatarTouchParticle | None = None
    reaction: Literal["cheek", "none"] | None = None
    contact: AvatarContactId | None = None
    contact_name: str | None = None
    speed: Literal["slow", "normal", "fast"] | None = None
    count: Annotated[int, Field(strict=True, ge=1, le=99)]
    duration_ms: Annotated[int, Field(strict=True, ge=0, le=120000)]
    started_at: AwareDatetime
    ended_at: AwareDatetime

    @model_validator(mode="after")
    def validate_event(self):
        validate_avatar_touch_region(self.part, self.region_id, self.region_name)
        validate_avatar_touch_wording(self.wording)
        validate_avatar_contact_snapshot(self.contact, self.contact_name)
        if not timedelta(0) <= self.ended_at - self.started_at <= timedelta(minutes=2):
            raise ValueError("タッチの開始・終了時刻が正しくありません。")
        if self.speed is not None and self.gesture != "stroke":
            raise ValueError("撫でる速さは撫でる操作にだけ指定できます。")
        return self


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _path(room_id):
    return _path_for_root(room_root(room_id))


def _path_for_root(root):
    path = within(root, root / "avatar_touch_events.sqlite3")
    for candidate in (path, path.with_name(path.name + "-journal")):
        if candidate.is_symlink():
            raise RecordNotesError("record_path_invalid", "タッチの保存先を確認できません。")
    return path


def _utc(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _store_event(conn, event, now):
    """呼出側のトランザクション内でタッチイベントを確定する。"""
    event_id = str(event.event_id)
    payload = event.model_copy(update={
        "started_at": event.started_at.astimezone(timezone.utc),
        "ended_at": event.ended_at.astimezone(timezone.utc),
    }).model_dump_json(exclude_none=True)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS user_avatar_touch (
            event_id TEXT PRIMARY KEY, ended_at TEXT NOT NULL, payload TEXT NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS touch_by_end ON user_avatar_touch(ended_at)")
    row = conn.execute("SELECT payload FROM user_avatar_touch WHERE event_id = ?", (event_id,)).fetchone()
    if row:
        if row[0] != payload:
            raise RecordNotesError("touch_event_conflict", "同じタッチIDで記録内容が異なります。", 409)
        return payload, False
    if event.ended_at > now + timedelta(minutes=5):
        raise RecordNotesError("touch_event_future", "端末の時刻を確認してください。", 422)
    conn.execute("INSERT INTO user_avatar_touch VALUES (?, ?, ?)", (event_id, _utc(event.ended_at), payload))
    return payload, True


def save(room_id: str, event: AvatarTouchEvent) -> dict[str, str]:
    path = _path(room_id)
    try:
        with closing(sqlite3.connect(path, timeout=3)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            _, created = _store_event(conn, event, _now())
    except sqlite3.Error as exc:
        raise RecordNotesError("touch_record_unavailable", "タッチの記録を保存できませんでした。") from exc
    return {"event_id": str(event.event_id), "status": "saved" if created else "already_saved"}


def older_today(room_id: str, reference_time: datetime) -> list[AvatarTouchEvent]:
    path = _path(room_id)
    if not path.is_file():
        return []
    local_day = reference_time.astimezone().date()
    midnight = datetime.combine(local_day, datetime.min.time()).astimezone()
    cutoff = reference_time - timedelta(minutes=30)
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_avatar_touch'").fetchone():
                return []
            rows = conn.execute("""
                SELECT payload FROM user_avatar_touch
                WHERE ended_at >= ? AND ended_at < ?
                ORDER BY ended_at DESC, event_id DESC LIMIT 16
            """, (_utc(midnight), _utc(cutoff))).fetchall()
    except sqlite3.Error as exc:
        raise RecordNotesError("touch_record_unavailable", "タッチの記録を取得できませんでした。") from exc
    return [AvatarTouchEvent.model_validate_json(row[0]) for row in reversed(rows)]
