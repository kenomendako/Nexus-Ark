"""握手・頬撫での一時変化。申告、記憶、通常のタッチ記録とは分離する。"""
import asyncio
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
import math
import sqlite3

import config_manager
from api import avatar_touch_journal as journal
from api.record_notes import room_root, within
from emotion_body_response import valid_response
from emotion_definition_manager import EmotionDefinitionManager

# https://aistudio.google.com/docs/decisions-api#limits
MODELS = {"gemini-decision-1", "gemini-decision-2"}
MAX_OPTIONS = 255
DIRECTIONS = (("up", "強まる", 1), ("down", "和らぐ", -1))


@dataclass(frozen=True)
class Change:
    category: str
    delta: float
    definition: str
    report: str
    settings: str


@dataclass
class Question:
    items: dict
    criteria: dict
    choices: dict
    selected: Change | None = None

    def accept(self, answer):
        self.selected = None
        if not isinstance(answer, dict) or answer.get("type") != "choice":
            return
        key = answer.get("choice")
        if not isinstance(key, str) or key not in self.choices:
            return
        if "probabilities" in answer or "confidence" in answer:
            probs = answer.get("probabilities")
            confidence = answer.get("confidence")
            if (not isinstance(probs, dict) or probs.keys() != self.criteria.keys()
                    or any(type(p) not in (int, float) or not 0 <= p <= 1 for p in probs.values())
                    or not math.isclose(sum(probs.values()), 1, abs_tol=.002)
                    or type(confidence) not in (int, float) or not 0 <= confidence <= 1
                    or probs[key] != max(probs.values())
                    or not math.isclose(probs[key], confidence, abs_tol=1e-5)):
                return
        self.selected = self.choices[key]


def eligible(row):
    weights = row.get("body_response")
    return (row.get("enabled") is True and row.get("definition_valid") is True
            and row.get("configured_decay_policy_valid") is True and valid_response(weights)
            and (weights["excitation"] or weights["calming"])
            and (row["status"] == "unreported" or row["status"] == "active" and row["presented"]))


def build_question(rows, revision, model):
    if model not in MODELS:
        return None, "対応する判断モデルを設定してください。"
    question = Question({}, {"none": "変化なし、または不明"}, {})
    for row in rows:
        if not eligible(row):
            continue
        ref = f"e{len(question.items)}"
        active = row["status"] == "active"
        value = row.get("current_intensity")
        level = "未申告" if not active else "弱" if value < .33 else "中" if value < .67 else "強"
        question.items[ref] = {"name": row["name"], "level": level}
        for direction, verb, sign in DIRECTIONS:
            if sign < 0 and not active:
                continue
            for size, label, amount in (("s", "少し", .15), ("l", "大きく", .30)):
                key = f"{ref}_{direction}_{size}"
                question.criteria[key] = f"{ref} が{label}{verb}"
                question.choices[key] = Change(row["category"], sign * amount, row["definition_revision"],
                                               row.get("revision", "absent"), revision)
        if len(question.criteria) > MAX_OPTIONS:
            return None, "感情変化の選択肢が255件を超えるため、通常のタッチ判断だけを行います。"
    if not question.items:
        return None, "現在、身体反応に使える感情がありません。"
    return question, ""


def reason(settings, rows):
    if not settings.get("touch_enabled"):
        return ""
    if not (settings["heartbeat_enabled"] or settings["context_enabled"]):
        return "鼓動と会話の反映先が両方オフです。"
    model = config_manager.get_decision_model()
    if model not in MODELS:
        return "対応する判断モデルを設定してください。"
    if not config_manager.get_registered_decision_key():
        return "判断モデルの共通キーを確認してください。"
    return build_question(rows, settings["revision"], model)[1]


def _snapshot(room, model):
    from motivation_manager import MotivationManager

    root = room_root(room)
    within(root, root / "room_config.json")
    manager = EmotionDefinitionManager(room)
    settings = manager.get_body_settings()
    if (not settings["touch_enabled"] or not (settings["heartbeat_enabled"] or settings["context_enabled"])
            or model not in MODELS or config_manager.get_decision_model() != model):
        return None
    reader = MotivationManager(room, initialize=False)
    within(root, reader.state_file)
    rows = reader.get_emotion_catalog()
    if manager.get_body_settings() != settings:
        return None
    return build_question(rows, settings["revision"], model)[0]


def _read(room):
    path = journal._path(room)
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.05)) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='touch_emotion'").fetchone():
            return []
        return conn.execute("SELECT category,delta,at,definition,report,settings FROM touch_emotion").fetchall()


async def optional_read(func, *args):
    """設定ロックの待ち時間で本来のタッチ判断を失わないようにする。"""
    try:
        async with asyncio.timeout(.5):
            return await asyncio.to_thread(func, *args)
    except TimeoutError:
        return None


def prepare(room, model):
    """既存の判断に追加できないとき、入力にも感情一覧を足さない。"""
    try:
        question = _snapshot(room, model)
        if not question:
            return None
        now = journal._now()
        revision = next(iter(question.choices.values())).settings
        if any(row[5] == revision and 0 <= (now - datetime.fromisoformat(row[2])).total_seconds() < 30
               for row in _read(room)):
            return None
        return question
    except Exception:
        return None


def confirm(room, model, question, result):
    # SQLite の書込ロックを取る前に設定・本人の申告を再照合する。
    if not question or not question.selected or result not in ("returned", "reacted", "declined"):
        return None
    try:
        current = _snapshot(room, model)
        if current and question.selected in current.choices.values():
            return question.selected
    except Exception:
        pass
    return None


def store(conn, kind, event_id, now, change):
    """pending の確定に成功したトランザクションからだけ呼ぶ。"""
    try:
        if change is None:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='touch_emotion'").fetchone():
                conn.execute("DELETE FROM touch_emotion WHERE at<=?", (journal._utc(now - timedelta(seconds=900)),))
            return
        conn.execute("SAVEPOINT feedback")
        conn.execute("""CREATE TABLE IF NOT EXISTS touch_emotion (
            kind TEXT NOT NULL, event_id TEXT NOT NULL, category TEXT UNIQUE NOT NULL,
            delta REAL NOT NULL, at TEXT NOT NULL, definition TEXT NOT NULL, report TEXT NOT NULL,
            settings TEXT NOT NULL, PRIMARY KEY(kind,event_id))""")
        conn.execute("DELETE FROM touch_emotion WHERE at<=? OR at>?", (
            journal._utc(now - timedelta(seconds=900)), journal._utc(now)))
        if not conn.execute("SELECT 1 FROM touch_emotion WHERE at>? AND settings=?", (
                journal._utc(now - timedelta(seconds=30)), change.settings)).fetchone():
            conn.execute("DELETE FROM touch_emotion WHERE category=?", (change.category,))
            conn.execute("INSERT INTO touch_emotion VALUES (?,?,?,?,?,?,?,?)", (
                kind, event_id, change.category, change.delta, journal._utc(now),
                change.definition, change.report, change.settings))
        conn.execute("RELEASE feedback")
    except sqlite3.Error:
        if change is not None and conn.in_transaction:
            conn.execute("ROLLBACK TO feedback")
            conn.execute("RELEASE feedback")


def clear(room):
    try:
        path = journal._path(room)
        if path.is_file():
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=.5)) as conn, conn:
                if conn.execute("SELECT 1 FROM sqlite_master WHERE name='touch_emotion'").fetchone():
                    conn.execute("DELETE FROM touch_emotion")
    except Exception:
        # 設定版の不一致でも利用時に失効する。
        pass


def effective_rows(room, rows, settings, output):
    """合成用のコピーだけを返す。未申告を申告一覧や会話の上位2件に加えない。"""
    if not settings.get("touch_enabled") or not settings.get(output):
        return rows
    try:
        if config_manager.get_decision_model() not in MODELS or not config_manager.get_registered_decision_key():
            return rows
        now = journal._now()
        current = {row["category"]: row for row in rows if eligible(row)}
        changes = {}
        for category, delta, at, definition, report, revision in _read(room):
            row = current.get(category)
            if (not row or revision != settings["revision"] or definition != row["definition_revision"]
                    or report != row.get("revision", "absent") or delta not in (-.3, -.15, .15, .3)):
                continue
            age = (now - datetime.fromisoformat(at)).total_seconds()
            if 0 <= age < 900:
                base = row["current_intensity"] if row["status"] == "active" else 0.
                changes[category] = max(-base, min(1 - base, delta * 2 ** (-age / 300)))
        scale = .4 / max(.4, sum(map(abs, changes.values())))
        result = []
        for row in rows:
            change = changes.get(row["category"])
            if change:
                value = (row.get("current_intensity") or 0.) + change * scale
                row = dict(row, current_intensity=value, status="active", presentation_status="active")
            result.append(row)
        return result
    except Exception:
        return rows
