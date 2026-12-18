"""Action Memory と Working Memory の副作用なし読取。

このモジュールは、UI/manager の読取経路を再利用しない。Action Memory の
引数・結果本文・内部参照を公開せず、Working Memory の metadata も表示用の
状態だけへ投影するための小さな collector である。
"""
from __future__ import annotations

import json
from pathlib import Path
import re

from api.record_notes import RecordNotesError
from api.record_reading import RecordReader, date_text, entry, string


__all__ = ["actions", "working"]


# Action Memory の tool_name は自由に増え得るため、公開名は静的な allowlist
# とする。未登録名をそのまま返すと、内部ツール名・外部連携名・個人情報を
# UI へ漏らす可能性がある。
_OPERATION_LABELS = {
    # web/search
    "web_search_tool": "Web検索",
    "read_url_tool": "Web閲覧",
    "search_past_conversations": "過去会話検索",
    "recall_memories": "記憶検索",
    # notes/memory read
    "read_identity_memory": "記憶・ノート参照",
    "read_diary_memory": "記憶・ノート参照",
    "read_secret_diary": "記憶・ノート参照",
    "read_full_notepad": "記憶・ノート参照",
    "read_creative_notes": "記憶・ノート参照",
    "read_research_notes": "記憶・ノート参照",
    "read_world_settings": "記憶・ノート参照",
    "read_entity_memory": "記憶・ノート参照",
    "list_entity_memories": "記憶・ノート参照",
    "search_entity_memory": "記憶検索",
    # note/memory planning and writes are shown only as a known category.
    "plan_identity_memory_edit": "記憶・ノート更新計画",
    "plan_diary_append": "記憶・ノート更新計画",
    "plan_secret_diary_edit": "記憶・ノート更新計画",
    "plan_notepad_edit": "記憶・ノート更新計画",
    "plan_creative_notes_edit": "記憶・ノート更新計画",
    "plan_research_notes_edit": "記憶・ノート更新計画",
    "plan_world_edit": "記憶・ノート更新計画",
    "write_entity_memory": "エンティティ記憶更新",
    # working memory
    "read_working_memory": "ワーキングメモリ参照",
    "list_working_memories": "ワーキングメモリ参照",
    "update_working_memory": "ワーキングメモリ更新",
    "patch_working_memory": "ワーキングメモリ更新",
    "switch_working_memory": "ワーキングメモリ切替",
    "link_working_memory_to_research_thread": "ワーキングメモリ整理",
    "link_working_memory_to_goal": "ワーキングメモリ整理",
    "reactivate_working_memory_slot": "ワーキングメモリ再開",
    "set_working_memory_state": "ワーキングメモリ状態変更",
    # timers
    "set_personal_alarm": "タイマー・アラーム",
    "set_timer": "タイマー・アラーム",
    "schedule_next_action": "次回行動の予約",
    "cancel_action_plan": "次回行動の予約取消",
}

_TRIGGERS = {"chat", "autonomous", "scheduled", "system_proxy"}
_STATUSES = {"ok", "error"}
_WM_STATUSES = {
    "active",
    "blocked",
    "completed",
    "cancelled",
    "superseded",
    "archived",
}
_LEGACY_WM_FIELDS = (
    ("current_intent", "Current Intent"),
    ("known_context", "Known Context"),
    ("next_action", "Next Action"),
    ("stop_condition", "Stop Condition"),
)


def _invalid(message: str = "記録の形式を確認できません。空として扱わず保留します。"):
    raise RecordNotesError("record_shape_invalid", message)


def _action_entry(record: dict):
    """Raw action recordを公開allowlistへ投影する。"""
    tool_name = record.get("tool_name")
    timestamp = record.get("timestamp")
    if not isinstance(tool_name, str) or not tool_name.strip():
        _invalid("アクション記録の操作名を確認できません。")
    if not isinstance(timestamp, str) or not timestamp.strip():
        _invalid("アクション記録の日時を確認できません。")
    occurred_at = date_text(timestamp)
    if not occurred_at:
        _invalid("アクション記録の日時を確認できません。")

    trigger = record.get("trigger")
    trigger_value = trigger if isinstance(trigger, str) and trigger in _TRIGGERS else "unknown"
    status = record.get("status")
    status_value = status if isinstance(status, str) and status in _STATUSES else "unknown"
    operation = _OPERATION_LABELS.get(tool_name.strip(), "記録済み操作")
    return entry(
        occurred_at,
        [
            ("操作", operation),
            ("起点", trigger_value),
            ("保存状態", status_value),
            # `ok` is only the tool logger's report, not a business postcondition.
            ("実際の結果", "未確認"),
        ],
    )


def actions(reader: RecordReader) -> list[dict]:
    """日次Action Memoryを厳格に読み、公開用の項目だけを返す。

    ファイルが存在しない場合は空配列を返すが、1行でも壊れていれば
    `RecordNotesError`にして部分データを成功扱いしない。
    """
    records = []
    memory_dir = reader.path("memory")
    if memory_dir.exists() and not memory_dir.is_dir():
        _invalid("アクション記録の保存先を確認できません。")
    run_logs_dir = reader.path("memory/run_logs")
    if run_logs_dir.exists() and not run_logs_dir.is_dir():
        _invalid("アクション記録の保存先を確認できません。")
    paths = [relative for relative in reader.paths("memory/run_logs", "action_log_*.jsonl")
             if re.fullmatch(r"memory/run_logs/action_log_\d{4}-\d{2}-\d{2}\.jsonl", relative)]
    limit = getattr(reader, "limit", 200)
    for index, relative in enumerate(reversed(paths)):
        # RecordReader.json_lines already rejects non-object lines and malformed
        # JSONL. Do not use action_logger's mkdir-on-read helpers here.
        day_records = reader.json_lines(relative)
        for record in reversed(day_records):
            if not isinstance(record, dict):
                _invalid("アクション記録の行を確認できません。")
            records.append(_action_entry(record))
        if len(records) >= limit:
            if len(records) > limit or index + 1 < len(paths):
                reader.has_more = True
                reader.notices.append(f"直近{limit}件を表示します。以前の記録は今回の表示範囲外です。")
            return records
    return records


def _metadata_slots(raw_metadata):
    if raw_metadata is None:
        return {}
    if not isinstance(raw_metadata, dict):
        _invalid("ワーキングメモリのmetadataを確認できません。")
    raw_slots = raw_metadata.get("slots", {})
    if not isinstance(raw_slots, dict):
        _invalid("ワーキングメモリのslot一覧を確認できません。")
    for slot_name in raw_slots:
        if not isinstance(slot_name, str) or not slot_name or "/" in slot_name or "\\" in slot_name or ".." in slot_name:
            _invalid("ワーキングメモリslot名を確認できません。")
    return raw_slots


def _slot_status(raw_slots: dict, slot_name: str) -> str:
    if slot_name not in raw_slots:
        return "unregistered"
    raw = raw_slots[slot_name]
    if not isinstance(raw, dict):
        _invalid("ワーキングメモリslotのmetadataを確認できません。")
    status = raw.get("status")
    if not isinstance(status, str) or not status.strip():
        return "unregistered"
    status = status.strip().lower()
    return status if status in _WM_STATUSES else "unknown"


def _active_slot(reader: RecordReader):
    """room_config.jsonを直接読む。既定値補完・修復・保存はしない。"""
    config = reader.json("room_config.json")
    if config is None:
        return None
    if not isinstance(config, dict):
        _invalid("ルーム設定の形式を確認できません。")
    overrides = config.get("override_settings", {})
    if overrides is None:
        return None
    if not isinstance(overrides, dict):
        _invalid("ルーム設定の個別設定を確認できません。")
    value = overrides.get("active_working_memory_slot")
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or "/" in value or "\\" in value or ".." in value:
        _invalid("アクティブなワーキングメモリslotを確認できません。")
    normalized = value.strip().removesuffix(".md")
    if not normalized:
        _invalid("アクティブなワーキングメモリslotを確認できません。")
    return normalized


def _legacy_body(raw_text: str):
    """旧JSON形式の本文から4節だけを取り出す。"""
    stripped = raw_text.strip()
    if not stripped.startswith("{"):
        return raw_text
    try:
        parsed = json.loads(stripped)
    except (ValueError, TypeError) as exc:
        # Markdownの自由記述が単に波括弧で始まる場合と、既知の旧JSONの
        # 途中切断を分ける。未知のJSON風本文へ修復や変換は行わない。
        if not re.search(r'"(?:current_intent|known_context|next_action|stop_condition|linked_goal|linked_thread)"\s*:', stripped):
            return raw_text
        raise RecordNotesError(
            "record_json_invalid",
            "ワーキングメモリの旧JSON本文を確認できません。修復せず保留します。",
        ) from exc
    if not isinstance(parsed, dict):
        _invalid("ワーキングメモリの旧JSON本文を確認できません。")
    if parsed and not any(key in parsed for key, _heading in _LEGACY_WM_FIELDS):
        _invalid("ワーキングメモリの旧JSONに表示可能な本文を確認できません。")
    blocks = []
    for key, heading in _LEGACY_WM_FIELDS:
        if key not in parsed or parsed[key] in (None, ""):
            continue
        value = parsed[key]
        if not isinstance(value, str):
            _invalid("ワーキングメモリの本文形式を確認できません。")
        blocks.append(f"## {heading}\n{value.strip()}")
    return "\n\n".join(blocks)


def _working_entry(slot_name, status, active, body=None):
    fields = [("状態", status), ("選択", "現在の保存設定" if active is True else "別slotが選択済み" if active is False else "選択の保存設定なし")]
    if body:
        fields.append(("本文", body))
    else:
        fields.append(("本文状態", "未保存または空です"))
    return entry(slot_name, fields)


def working(reader: RecordReader) -> list[dict]:
    """Working Memory本文と保存済みstatus/activeだけを純粋に読む。"""
    metadata = reader.json("notes/working_memories/_metadata.json")
    raw_slots = _metadata_slots(metadata)
    active_slot = _active_slot(reader)

    notes_dir = reader.path("notes")
    if notes_dir.exists() and not notes_dir.is_dir():
        _invalid("ワーキングメモリの保存先を確認できません。")
    wm_dir = reader.path("notes/working_memories")
    if wm_dir.exists() and not wm_dir.is_dir():
        _invalid("ワーキングメモリの保存先を確認できません。")
    slot_paths = reader.paths("notes/working_memories", "*.md")
    slots = {Path(relative).stem for relative in slot_paths}
    # metadata-only slots remain visible as state-only entries; reading does not
    # create or migrate their missing body.
    slots.update(str(name) for name in raw_slots if isinstance(name, str) and name.strip())

    legacy_raw = None
    if not slot_paths:
        legacy_raw = reader.text("notes/working_memory.md")
        if legacy_raw is not None:
            slots.add("main")
            reader.notices.append("従来形式のワーキングメモリを移行せず閲覧しています。")

    result = []
    for slot_name in sorted(slots):
        if not isinstance(slot_name, str) or not slot_name or slot_name in {".", ".."}:
            _invalid("ワーキングメモリslot名を確認できません。")
        relative = f"notes/working_memories/{slot_name}.md"
        body = reader.text(relative) if relative in slot_paths else None
        if body is None and not slot_paths and slot_name == "main":
            body = legacy_raw
        if body is not None:
            body = _legacy_body(body)
        result.append(_working_entry(
            slot_name,
            _slot_status(raw_slots, slot_name),
            None if active_slot is None else active_slot == slot_name,
            body,
        ))
    return result


def working_editor(reader: RecordReader) -> dict:
    """所有者の編集画面用に、正本の本文・メタデータを移行なしで読む。"""
    from tools.working_memory_tools import _normalize_wm_metadata

    metadata = reader.json("notes/working_memories/_metadata.json")
    raw_slots = _metadata_slots(metadata)
    for name in raw_slots:
        _check_slot_name(name)
        if not isinstance(raw_slots[name], dict):
            _invalid("ワーキングメモリslotのmetadataを確認できません。")
    normalized = _normalize_wm_metadata(metadata)
    paths = reader.paths("notes/working_memories", "*.md")
    bodies = {}
    for relative in paths:
        name = Path(relative).stem
        _check_slot_name(name)
        bodies[name] = reader.text(relative)
    if not paths:
        legacy = reader.text("notes/working_memory.md")
        if legacy is not None:
            bodies["main"] = _legacy_body(legacy)
    active = _active_slot(reader)
    slots = []
    for name in sorted(bodies.keys() | raw_slots.keys()):
        meta = normalized["slots"].get(name, {})
        slots.append({"name": name, "content": bodies.get(name, ""), "active": name == active,
                      "content_version": meta.get("content_version", 0), "status": meta.get("status", "unregistered")})
    return {"slots": slots, "metadata": normalized}


def _check_slot_name(name):
    if (not isinstance(name, str) or not name or name != name.strip() or name in {".", "_metadata"}
            or "/" in name or "\\" in name or ".." in name or name.endswith(".md")):
        _invalid("不正なワーキングメモリのスロット名です。")
