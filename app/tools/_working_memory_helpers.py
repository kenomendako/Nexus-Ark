"""作業記憶の検証・構造変換・表示。時刻と対象データは呼び出し側で決める。"""

import datetime
import json
import re


def _non_negative_int(value, default: int = 0) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _fresh_working_memory_body(slot_name: str) -> str:
    return (
        f"# Working Focus: {slot_name}\n\n"
        "## Current Intent\n\n"
        "## Known Context\n\n"
        "## Next Action\n\n"
        "## Stop Condition\n"
    )


def _stringify_wm_value(value) -> str:
    if isinstance(value, str):
        return value.strip()
    return json.dumps(value, ensure_ascii=False, indent=2).strip()


def _validate_slot_name(slot_name, extension):
    slot_name = str(slot_name or "").strip()
    if not slot_name or ".." in slot_name or "/" in slot_name or "\\" in slot_name:
        raise ValueError("不正なスロット名です。")
    if slot_name.endswith(extension):
        slot_name = slot_name[:-len(extension)]
    return slot_name


def normalize_slot_metadata(raw_meta, WM_ALLOWED_STATUSES, _non_negative_int) -> dict:
    meta = dict(raw_meta) if isinstance(raw_meta, dict) else {}
    raw_status = str(meta.get("status", "active") or "active").strip().lower()
    meta["status"] = raw_status if raw_status in WM_ALLOWED_STATUSES else "unknown"
    meta["state_version"] = _non_negative_int(meta.get("state_version"))
    meta["content_version"] = _non_negative_int(meta.get("content_version"))
    for key in (
        "last_read_at", "last_content_updated_at", "last_verified_at",
        "last_selected_at", "state_changed_at", "completed_at", "cancelled_at",
        "superseded_at", "archived_at",
    ):
        meta.setdefault(key, None)
    for key in (
        "state_change_reason", "completion_reason", "cancel_reason",
        "supersede_reason", "archive_reason", "related_action_ref",
    ):
        meta.setdefault(key, "")
    return meta


def normalize_wm_metadata(
    raw_data,
    WM_METADATA_SCHEMA_VERSION,
    _non_negative_int,
    _normalize_slot_metadata,
) -> dict:
    data = dict(raw_data) if isinstance(raw_data, dict) else {}
    raw_slots = data.get("slots")
    data["version"] = WM_METADATA_SCHEMA_VERSION
    data["revision"] = _non_negative_int(data.get("revision"))
    data["slots"] = {
        str(slot_name): _normalize_slot_metadata(slot_meta)
        for slot_name, slot_meta in (raw_slots.items() if isinstance(raw_slots, dict) else [])
    }
    return data


def is_working_memory_injectable(
    metadata_or_status,
    slot_name,
    _normalize_slot_metadata,
    WM_INJECTABLE_STATUSES,
) -> bool:
    """副作用なくWMの注入可否を判定する単一正本。"""
    if isinstance(metadata_or_status, dict):
        if slot_name is not None:
            slots = metadata_or_status.get("slots", {})
            if slot_name not in slots:
                return False
            raw = slots.get(slot_name, {})
            status = _normalize_slot_metadata(raw)["status"]
        else:
            status = _normalize_slot_metadata(metadata_or_status)["status"]
    else:
        status = str(metadata_or_status or "active").strip().lower()
    return status in WM_INJECTABLE_STATUSES


def section_from_key(key, _JSON_WM_KEY_TO_SECTION) -> str:
    clean_key = str(key or "").strip().strip("'\"")
    normalized = clean_key.replace("-", "_").replace(" ", "_").lower()
    if normalized in _JSON_WM_KEY_TO_SECTION:
        return _JSON_WM_KEY_TO_SECTION[normalized]
    return clean_key.replace("_", " ").strip().title() or "Notes"


def parse_wm_datetime(value, datetime) -> datetime.datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).replace(
            tzinfo=None
        )
    except (TypeError, ValueError):
        return None


def get_meaningful_working_memory_activity(meta, _parse_wm_datetime) -> datetime.datetime | None:
    """読取・自動選択を除外した最終活動日時を返す。旧値は補助値としてのみ使う。"""
    meta = meta if isinstance(meta, dict) else {}
    canonical = [
        _parse_wm_datetime(meta.get(key))
        for key in (
            "last_content_updated_at",
            "last_verified_at",
            "last_selected_at",
            "state_changed_at",
        )
    ]
    valid = [value for value in canonical if value is not None]
    if valid:
        return max(valid)
    return _parse_wm_datetime(meta.get("last_used_at"))


def markdown_from_json_working_memory(raw_text, _stringify_wm_value, _section_from_key) -> str:
    stripped = str(raw_text or "").strip()
    if not stripped.startswith("{"):
        return str(raw_text or "")
    decoder = json.JSONDecoder()
    try:
        parsed, end = decoder.raw_decode(stripped)
    except Exception:
        return str(raw_text or "")
    if not isinstance(parsed, dict):
        return str(raw_text or "")

    blocks = []
    for key, value in parsed.items():
        value_text = _stringify_wm_value(value)
        if not value_text:
            continue
        blocks.append(f"## {_section_from_key(key)}\n{value_text}")
    remainder = stripped[end:].strip()
    if remainder:
        blocks.append(remainder)
    return "\n\n".join(blocks)


def split_wm_markdown_sections(raw_text, _markdown_from_json_working_memory) -> tuple[str, list[tuple[str, str]]]:
    text = _markdown_from_json_working_memory(raw_text)
    matches = list(re.finditer(r"^##\s+(.+?)\s*$", text, re.MULTILINE))
    if not matches:
        return text.strip(), []

    preface = text[:matches[0].start()].strip()
    sections = []
    for idx, match in enumerate(matches):
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        sections.append((match.group(1).strip(), text[start:end].strip()))
    return preface, sections


def rebuild_wm_markdown(preface, sections, _section_from_key, _STANDARD_WM_SECTIONS) -> str:
    merged = {}
    order = []
    for heading, body in sections:
        heading = _section_from_key(heading)
        body = str(body or "").strip()
        if not heading:
            continue
        if heading not in order:
            order.append(heading)
        # Later duplicate sections are usually fresher patch results.
        merged[heading] = body

    ordered_headings = [heading for heading in _STANDARD_WM_SECTIONS if heading in merged]
    ordered_headings.extend(heading for heading in order if heading not in ordered_headings)

    blocks = []
    if preface and not preface.startswith("{"):
        blocks.append(preface)
    for heading in ordered_headings:
        body = merged.get(heading, "").strip()
        blocks.append(f"## {heading}\n{body}".rstrip())
    return "\n\n".join(blocks).strip()


def normalize_working_memory_text(raw_text, _split_wm_markdown_sections, _rebuild_wm_markdown) -> str:
    preface, sections = _split_wm_markdown_sections(raw_text)
    if not sections:
        return preface
    return _rebuild_wm_markdown(preface, sections)


def extract_wm_sections_from_content(content, _split_wm_markdown_sections) -> list[tuple[str, str]]:
    _preface, sections = _split_wm_markdown_sections(str(content or ""))
    return sections


def apply_working_memory_section_patch(
    existing,
    section,
    content,
    mode,
    _normalize_working_memory_text,
    _split_wm_markdown_sections,
    _section_from_key,
    _rebuild_wm_markdown,
) -> str:
    existing = _normalize_working_memory_text(existing)
    preface, sections = _split_wm_markdown_sections(existing)
    target_section = _section_from_key(section)
    new_content = str(content or "").strip()

    found = False
    updated_sections = []
    for heading, body in sections:
        if _section_from_key(heading) == target_section:
            found = True
            body = f"{str(body).strip()}\n{new_content}".strip() if mode == "append" else new_content
        updated_sections.append((_section_from_key(heading), body))
    if not found:
        updated_sections.append((target_section, new_content))
    return _rebuild_wm_markdown(preface, updated_sections)


def _rank_goals(query, goals):
    query_lower = str(query or "").lower()
    # 目標テキストとクエリの一致度で候補をスコアリング
    scored_goals = []
    for goal in goals:
        goal_text = str(goal.get("goal", "")).lower()
        goal_id = goal.get("id", "")
        # クエリとの簡易一致スコア
        score = 0
        if query_lower:
            for word in query_lower.split():
                if len(word) >= 2 and word in goal_text:
                    score += 1
        scored_goals.append((score, goal_id, goal_text))

    # スコア順にソート
    scored_goals.sort(key=lambda x: x[0], reverse=True)
    return scored_goals


def _format_overview(
    slots,
    metadata,
    active_slot,
    limit,
    _normalize_slot_metadata,
    is_working_memory_injectable,
):
    lines = ["\n### ワーキングメモリスロット一覧"]
    injectable_slots = []
    terminal_counts = {}
    for slot in slots:
        if slot in metadata.get("slots", {}):
            meta = metadata["slots"][slot]
            status = _normalize_slot_metadata(meta)["status"]
        elif slot == active_slot:
            meta = {}
            status = "active"
        else:
            continue
        if is_working_memory_injectable(status):
            injectable_slots.append(slot)
        else:
            terminal_counts[status] = terminal_counts.get(status, 0) + 1
    for slot in injectable_slots[:limit]:
        meta = metadata.get("slots", {}).get(slot, {})
        marker = "active" if slot == active_slot else "slot"
        status = _normalize_slot_metadata(meta)["status"]
        linked_thread = meta.get("linked_thread_id", "")
        linked_goal = meta.get("linked_goal_id", "")
        purpose = meta.get("purpose", "")
        parts = [f"- {slot} ({marker}, status={status})"]
        if linked_thread:
            parts.append(f"linked_thread={linked_thread}")
        if linked_goal:
            parts.append(f"linked_goal={linked_goal}")
        if purpose:
            parts.append(f"purpose={purpose}")
        lines.append(" / ".join(parts))
    for status, count in sorted(terminal_counts.items()):
        lines.append(f"- {status}_slots: {count}件（現在の実行文脈から除外）")
    return "\n".join(lines) + "\n"


def _diagnostic_headings(sections, _section_from_key):
    # 診断だけで日付付き見出しを同じ役割として数える。本文再構成には使わない。
    headings = []
    dated_operational_sections = False
    for heading, _body in sections:
        role = _section_from_key(heading)
        dated = re.fullmatch(
            r"(Current Intent|Next Action|Stop Condition)\s*[（(][^()（）]*\d{4}-\d{2}-\d{2}[^()（）]*[)）]",
            role, re.IGNORECASE,
        )
        if dated:
            role = _section_from_key(dated.group(1))
            dated_operational_sections = True
        headings.append(role)
    return headings, dated_operational_sections


def _is_stale(meaningful, now, stale_days):
    return meaningful < now - datetime.timedelta(days=stale_days)
