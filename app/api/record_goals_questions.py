"""目標・問いの純読取と、独自UIの所有者向け記録編集。

GETは ``RecordReader`` で既存データを読み、初期化や移行を行わない。
更新は対応する正本マネージャーを経由する。
"""

from __future__ import annotations

from hashlib import sha256
import json
from typing import Annotated, Any, Iterable, Literal

import constants
from fastapi import APIRouter, Depends, HTTPException, Response
from filelock import Timeout
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from api.lite_features import _ensure_main_mutation_allowed
from api.record_actions_working import _check_slot_name, working_editor
from api.record_notes import RecordNotesError, room_root
from api.record_reading import RecordReader, date_text, entries, entry, number, string
from file_lock_utils import get_file_lock
from motivation_manager import MotivationManager
from purpose_profile_manager import PurposeProfileManager
from research_thread_manager import ResearchThreadManager
from tools.working_memory_tools import (
    WorkingMemoryConflictError, save_working_memory_content, save_working_memory_metadata,
)



_GOAL_BUCKETS = (
    ("short_term", "短期目標"),
    ("long_term", "長期目標"),
    ("completed", "達成済み目標"),
    ("abandoned", "放棄した目標"),
)

_PROGRESS_TEXT_KEYS = ("note", "summary")
_PROGRESS_DATE_KEYS = ("created_at", "date", "timestamp")


def _dict_or_empty(value: Any) -> dict:
    if not isinstance(value, dict):
        raise RecordNotesError(
            "record_shape_invalid",
            "記録の形式を確認できません。空として扱わず保留します。",
        )
    return value


def _selected_text(value: Any, keys: Iterable[str]) -> str:
    """既知の文字列項目だけを選び、未知の値を表示用に変換しない。"""
    for key in keys:
        if key not in value:
            continue
        candidate = value.get(key)
        if candidate is None:
            continue
        text = string(candidate)
        if text:
            return text
    return ""


def _date_field(value: dict, keys: Iterable[str]) -> str:
    for key in keys:
        if key not in value or value.get(key) is None:
            continue
        rendered = date_text(value.get(key))
        if rendered:
            return rendered
    return ""


def _progress_lines(value: Any) -> str:
    """進捗メモの許可項目だけを、本文表示用の複数行へ整形する。"""
    if value is None:
        return ""
    if not isinstance(value, list):
        raise RecordNotesError(
            "record_shape_invalid",
            "記録の形式を確認できません。空として扱わず保留します。",
        )

    lines: list[str] = []
    for note in value:
        if isinstance(note, str):
            # 旧形式の進捗メモは本文そのものだけを許可する。
            text = string(note)
            if text:
                lines.append(text)
            continue
        if not isinstance(note, dict):
            # 将来の未知形式を文字列化して内部情報を露出しない。
            continue
        text = _selected_text(note, _PROGRESS_TEXT_KEYS)
        stamp = _date_field(note, _PROGRESS_DATE_KEYS)
        if text and stamp:
            lines.append(f"{stamp}: {text}")
        elif text:
            lines.append(text)
        # 日付だけの未知メモは本文を作らず、保存形式を推測しない。
    return "\n".join(lines)


def _goal_entry(bucket_label: str, goal: dict) -> dict:
    goal_text = string(goal.get("goal"))
    if not goal_text:
        raise RecordNotesError(
            "record_shape_invalid",
            "目標本文の形式を確認できません。空として扱わず保留します。",
        )

    fields: list[tuple[str, str]] = [("保存先", bucket_label)]
    for label, value in (
        ("状態", goal.get("status") if goal.get("status") in ("active", "paused", "completed", "abandoned") else "未記録または不明"),
        ("優先度", number(goal.get("priority"))),
        ("作成日時", date_text(goal.get("created_at"))),
        ("最終確認日時", date_text(goal.get("last_reviewed_at"))),
        ("最終確認", goal.get("last_review_decision") if goal.get("last_review_decision") in ("pause", "continue", "resume") else ""),
        ("確認理由", string(goal.get("review_reason")) if goal.get("review_reason") is not None else ""),
        ("次回確認日時", date_text(goal.get("review_after"))),
        ("進捗", _progress_lines(goal.get("progress_notes"))),
        ("達成日時", date_text(goal.get("completed_at"))),
        ("達成メモ", string(goal.get("completion_note")) if goal.get("completion_note") is not None else ""),
        ("放棄日時", date_text(goal.get("abandoned_at"))),
        ("放棄理由", string(goal.get("abandon_reason")) if goal.get("abandon_reason") is not None else ""),
    ):
        if value:
            fields.append((label, value))
    return entry(goal_text, fields)


def goals(reader: RecordReader) -> list[dict]:
    """``goals.json``の4 bucketを保存状態のまま表示用entryへ変換する。"""
    raw = reader.json("goals.json")
    if raw is None:
        return []
    data = _dict_or_empty(raw)
    result: list[dict] = []
    for bucket, label in _GOAL_BUCKETS:
        for goal in entries(data, bucket):
            result.append(_goal_entry(label, goal))
    return result


def _question_entry(title: str, question: dict, *, purpose_profile: bool = False) -> dict:
    text = _selected_text(
        question,
        ("question", "topic") if purpose_profile else ("topic", "question"),
    )
    if not text:
        raise RecordNotesError(
            "record_shape_invalid",
            "問い本文の形式を確認できません。空として扱わず保留します。",
        )

    fields: list[tuple[str, str]] = []
    if purpose_profile:
        # sourceは保存元の分類としてのみ公開する。未知の項目は表示しない。
        source = question.get("source")
        if source is not None:
            source_text = string(source)
            if source_text not in {"motivation", "research_thread", "dreaming", "manual", "persona", "ui"}:
                source_text = "その他（名称非表示）"
            if source_text:
                fields.append(("保存元", source_text))
        date_label = "更新日時"
    else:
        date_label = "起点日"

    for label, value in (
        ("問い", text),
        ("背景", _selected_text(question, ("context",))),
        ("優先度", number(question.get("priority"))),
        (date_label, date_text(question.get("updated_at" if purpose_profile else "source_date"))),
        ("質問日時", date_text(question.get("asked_at"))),
        ("解決日時", date_text(question.get("resolved_at"))),
        # resolution_stateが無い問いへopen/unresolvedを補完しない。
        ("保存状態", question.get("resolution_state") if question.get("resolution_state") in ("resolved", "partial", "contradicted", "not_resolved", "open", "unresolved", "pending", "removed") else "未記録または不明"),
        ("回答要約", _selected_text(question, ("answer_summary",))),
        ("学び", _selected_text(question, ("learned_insight",))),
        ("進捗", _progress_lines(question.get("progress_notes"))),
    ):
        if value:
            fields.append((label, value))
    return entry(title, fields)


def _motivation_questions(reader: RecordReader) -> list[dict]:
    raw = reader.json("memory/internal_state.json")
    if raw is None:
        return []
    state = _dict_or_empty(raw)
    if "drives" not in state:
        return []
    drives = _dict_or_empty(state["drives"])
    if "curiosity" not in drives:
        return []
    curiosity = _dict_or_empty(drives["curiosity"])
    return [
        _question_entry("動機側の問い", question)
        for question in entries(curiosity, "open_questions")
    ]


def _purpose_profile_questions(reader: RecordReader) -> list[dict]:
    raw = reader.json("memory/purpose_profile.json")
    if raw is None:
        return []
    profile = _dict_or_empty(raw)
    return [
        _question_entry("Purpose Profile側の問い", question, purpose_profile=True)
        for question in entries(profile, "open_questions")
    ]


def questions(reader: RecordReader) -> list[dict]:
    """動機側とPurpose Profile側の問いを、出典を分けたまま返す。"""
    return _motivation_questions(reader) + _purpose_profile_questions(reader)


__all__ = ["goals", "questions"]


# 所有者向けの編集は、純読取コレクタとは別のルートで扱う。


_QUESTIONS_PATHS = {"motivation": "memory/internal_state.json", "purpose": "memory/purpose_profile.json"}
_THREADS_DIR = f"memory/{constants.RESEARCH_THREADS_DIR_NAME}"
_THREADS_INDEX = f"{_THREADS_DIR}/{constants.RESEARCH_THREADS_INDEX_FILENAME}"
_WM_DIR = "notes/working_memories"
_WM_META = f"{_WM_DIR}/_metadata.json"
_REVISION = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
_SHORT_TEXT = Annotated[str, StringConstraints(max_length=500)]


class EditBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResearchEdit(EditBody):
    thread_id: str = Field(min_length=1, max_length=80)
    revision: _REVISION
    title: str = Field(min_length=1, max_length=500)
    status: Literal["active", "paused", "archived"]
    priority: float = Field(ge=0, le=1)
    working_memory_slot: _SHORT_TEXT = ""
    related_entities: list[_SHORT_TEXT] = Field(default_factory=list, max_length=100)
    open_questions: list[_SHORT_TEXT] = Field(default_factory=list, max_length=10)
    next_action: str = Field(default="", max_length=5000)
    content: str = Field(max_length=150000)


class QuestionEdit(EditBody):
    source: Literal["motivation", "purpose"]
    revision: _REVISION
    action: Literal["resolve", "delete"]
    confirmed: Literal[True]
    reflection: str = Field(default="", max_length=5000)


class SlotEdit(EditBody):
    action: Literal["save", "clear"]
    name: str = Field(min_length=1, max_length=200)
    content_version: int = Field(ge=0)
    content: str = Field(default="", max_length=150000)
    confirmed: bool = False


class MetadataEdit(EditBody):
    action: Literal["metadata"]
    metadata: dict


def _version(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _safe_path(reader, relative):
    path = reader.path(relative)
    if path.resolve() != path or path.with_name(path.name + ".lock").is_symlink():
        raise RecordNotesError("record_path_invalid", "記録の保存先にリンクがあります。")
    return path


def _research_threads(reader, selected=None):
    index = reader.json(_THREADS_INDEX)
    threads = entries(index, "threads")
    items = [{"thread_id": string(thread.get("thread_id")), "title": string(thread.get("title")),
              "status": string(thread.get("status"))} for thread in threads]
    if selected is None:
        return {"threads": items}
    match = next((thread for thread in threads if thread.get("thread_id") == selected), None)
    if match is None:
        raise HTTPException(404, "研究スレッドが見つかりません。")
    if not selected or not all(ch.isalnum() or ch in "_-" for ch in selected):
        raise HTTPException(422, "研究スレッドの識別子を確認できません。")
    content = reader.text(f"{_THREADS_DIR}/{selected}.md")
    detail = {**match, "content": content or "", "revision": _version([match, content])}
    return {"threads": items, "thread": detail}


def _question_rows(reader, source):
    raw = reader.json(_QUESTIONS_PATHS[source])
    if raw is None:
        return []
    if source == "motivation":
        raw = _dict_or_empty(_dict_or_empty(_dict_or_empty(raw).get("drives", {})).get("curiosity", {}))
    return entries(raw, "open_questions")


def _question_text(row, source):
    keys = ("question", "topic") if source == "purpose" else ("topic", "question")
    return _selected_text(row, keys)


def _question_editor(reader):
    rows = []
    for source in _QUESTIONS_PATHS:
        for row in _question_rows(reader, source):
            display = _question_entry("", row, purpose_profile=source == "purpose")
            rows.append({"source": source, "revision": _version(row),
                         "topic": _question_text(row, source), "resolved": not MotivationManager._is_unresolved_question(row),
                         "fields": display["fields"]})
    return {"questions": rows}


def _edit_question(room, reader, body):
    path = _safe_path(reader, _QUESTIONS_PATHS[body.source])
    purpose = _safe_path(reader, _QUESTIONS_PATHS["purpose"])
    if not path.is_file():
        raise HTTPException(409, "問いの一覧を読み込み直してください。")
    with get_file_lock(str(path)):
        rows = _question_rows(reader, body.source)
        row = next((row for row in rows if _version(row) == body.revision), None)
        topic = _question_text(row, body.source) if row else ""
        if not topic or sum(_question_text(item, body.source) == topic for item in rows) != 1:
            raise HTTPException(409, "問いを特定できません。一覧を読み込み直してください。")
        if body.action == "resolve" and not MotivationManager._is_unresolved_question(row):
            raise HTTPException(409, "この問いは既に解決済みです。")
        if body.source == "motivation":
            manager = MotivationManager(room, initialize=False)
            reflection = body.reflection.strip()
            changed = (manager.mark_question_resolved(topic, answer_summary=reflection, learned_insight=reflection)
                       if body.action == "resolve" else manager.remove_open_question(topic))
            if not changed:
                raise HTTPException(409, "問いを更新できません。一覧を読み込み直してください。")
    if purpose.is_file():
        with get_file_lock(str(purpose)):
            # Purpose Profile 単独の問いは、選んだ本文だけ閉じる。
            if body.source == "purpose" and not any(_version(row) == body.revision for row in _question_rows(RecordReader(reader.root), "purpose")):
                raise HTTPException(409, "問いが更新されました。一覧を読み込み直してください。")
            PurposeProfileManager(room, create_directory=False).sync_from_question_closure(
                topic, action="resolved" if body.action == "resolve" else "removed",
                exact=body.source == "purpose",
            )
    return _question_editor(RecordReader(reader.root))


def _edit_working(room, reader, body):
    _safe_path(reader, _WM_META)
    snapshot = working_editor(reader)
    if isinstance(body, MetadataEdit):
        slots = body.metadata.get("slots")
        if not isinstance(slots, dict) or any(not isinstance(value, dict) for value in slots.values()):
            raise HTTPException(422, "メタデータのスロットはJSONオブジェクトで指定してください。")
        for name in slots:
            _check_slot_name(name)
        save_working_memory_metadata(room, body.metadata, protect_versions=True)
    else:
        _check_slot_name(body.name)
        relative = f"{_WM_DIR}/{body.name}.md"
        _safe_path(reader, relative)
        _safe_path(reader, f"{relative}.transaction")
        _safe_path(reader, "backups/working_memories")
        if not any(slot["name"] == body.name for slot in snapshot["slots"]):
            raise HTTPException(404, "対象のスロットが見つかりません。")
        if body.action == "clear" and not body.confirmed:
            raise HTTPException(422, "本文のクリアを確認してください。")
        if body.action == "save" and (not body.content.strip() or body.content.strip() == "None"):
            raise HTTPException(422, "本文を入力してください。空にする場合はクリアを使ってください。")
        save_working_memory_content(room, body.name, body.content if body.action == "save" else "",
                                    expected_content_version=body.content_version)
    return working_editor(RecordReader(reader.root))


def create_router(require_owner):
    router = APIRouter(prefix="/api/v1/rooms/{room_id}", dependencies=[Depends(require_owner)])

    def run(room, response, operation, *, mutate=False):
        response.headers["Cache-Control"] = "no-store"
        try:
            root = room_root(room)
            if mutate:
                _ensure_main_mutation_allowed(room)
            return operation(RecordReader(root))
        except RecordNotesError as exc:
            raise HTTPException(exc.status_code, str(exc)) from None
        except (WorkingMemoryConflictError, Timeout):
            raise HTTPException(409, "記録が更新されました。読み込み直してから保存してください。") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    @router.get("/desktop-research-threads")
    def threads(room_id: str, response: Response, thread_id: str | None = None):
        return run(room_id, response, lambda reader: _research_threads(reader, thread_id))

    @router.put("/desktop-research-threads")
    def update_thread(room_id: str, body: ResearchEdit, response: Response):
        def update(reader):
            index = _safe_path(reader, _THREADS_INDEX)
            if not index.is_file():
                raise HTTPException(404, "研究スレッドが見つかりません。")
            with get_file_lock(str(index)):
                detail = _research_threads(reader, body.thread_id)["thread"]
                if detail["revision"] != body.revision:
                    raise HTTPException(409, "研究スレッドが更新されました。読み込み直してください。")
                manager = ResearchThreadManager(room_id)
                if manager._safe_thread_id(body.thread_id) != body.thread_id:
                    raise HTTPException(422, "研究スレッドの識別子を確認できません。")
                _safe_path(reader, f"{_THREADS_DIR}/{body.thread_id}.md")
                _safe_path(reader, _QUESTIONS_PATHS["purpose"])
                fields = body.model_dump(exclude={"thread_id", "revision", "content"})
                fields["title"] = fields["title"].strip()
                if not fields["title"]:
                    raise HTTPException(422, "タイトルを入力してください。")
                manager.edit_thread(body.thread_id, fields, body.content)
                return _research_threads(RecordReader(reader.root), body.thread_id)
        return run(room_id, response, update, mutate=True)

    @router.get("/desktop-questions")
    def question_editor(room_id: str, response: Response):
        return run(room_id, response, _question_editor)

    @router.post("/desktop-questions")
    def update_question(room_id: str, body: QuestionEdit, response: Response):
        return run(room_id, response, lambda reader: _edit_question(room_id, reader, body), mutate=True)

    @router.get("/desktop-working-memory")
    def working_memory_editor(room_id: str, response: Response):
        return run(room_id, response, working_editor)

    @router.put("/desktop-working-memory")
    def update_working_memory(room_id: str, body: Annotated[SlotEdit | MetadataEdit, Field(discriminator="action")], response: Response):
        return run(room_id, response, lambda reader: _edit_working(room_id, reader, body), mutate=True)

    return router
