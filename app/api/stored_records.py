"""既存正本4種の所有者向けread-only projection。書込・生成を提供しない。"""
from api.record_notes import RecordNotesError, room_root
from api.record_reading import RecordReader, display_text
from api.schemas import StoredRecordsResponse
from note_storage import content_hash

TITLES = {"goals": "目標", "questions": "問い", "actions": "アクションメモリー", "working": "ワーキングメモリ"}


def read_records(room: str, kind: str, *, limit: int = 200) -> StoredRecordsResponse:
    if kind not in TITLES:
        raise RecordNotesError("unsupported_record_type", "対象外の記録です。", 404)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 200:
        raise RecordNotesError("invalid_record_limit", "表示件数を確認してください。", 422)
    root = room_root(room)
    reader = RecordReader(root)
    reader.limit = limit
    from api.record_goals_questions import goals, questions
    from api.record_actions_working import actions, working
    values = {"goals": goals, "questions": questions, "actions": actions, "working": working}[kind](reader)
    visible = values[:limit]
    has_more = len(values) > limit or reader.has_more
    chunks = []
    for value in visible:
        heading = display_text(value["title"]).strip() or "保存済みの記録"
        lines = []
        for label, body in value["fields"]:
            text = display_text(body).strip()
            if text:
                lines.append(f"{label}: {text}")
        chunks.append(f"【{heading}】\n" + ("\n\n".join(lines) or "可視本文は未記録です。"))
    notices = ["保存された内容の閲覧です。生成・移行・状態更新は行いません。", "認証情報らしい文字列・URL・パス・内部情報は伏せ、未知の管理項目は表示しません。"]
    if kind == "actions":
        notices.append("引数・返却本文・例外は非表示です。okの保存値も、実際の成果や副作用の完了を保証しません。")
    if len(values) > limit:
        notices.append(f"表示上限{limit}件です。残りは今回の表示範囲外です。")
    notices.extend(reader.notices)
    content = "\n\n".join(chunks)
    return StoredRecordsResponse(
        room_id=room,
        record_type=kind,
        title=TITLES[kind],
        content=content,
        content_hash=content_hash(content),
        updated_at=reader.updated_at,
        size=len(content.encode("utf-8")),
        count=len(visible),
        has_more=has_more,
        notices=notices,
    )
