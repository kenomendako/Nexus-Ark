"""目標の選択、進捗判定、省察の入出力。"""

import datetime


def priority_key(goal):
    return goal.get("priority", 999)


def _parse_goal_time(value):
    try:
        return datetime.datetime.strptime(str(value), '%Y-%m-%d %H:%M:%S')
    except (ValueError, TypeError):
        return None


def last_progress_time(goal, parse_time):
    dates = [parse_time(goal.get("created_at"))]
    for note in goal.get("progress_notes", []):
        if isinstance(note, str) and note.startswith("[") and "]" in note:
            stamp, body = note[1:].split("]", 1)
            if body.strip():
                dates.append(parse_time(stamp))
    return max((d for d in dates if d is not None), default=None)


def prompt_snapshot(goals, max_short: int, max_long: int) -> dict:
    return {
        kind: [g for g in goals.get(kind, []) if g.get("status") == "active"][:limit]
        for kind, limit in (("short_term", max_short), ("long_term", max_long))
    }


def goals_for_prompt(snapshot) -> str:
    short_term = snapshot.get("short_term", [])
    long_term = snapshot.get("long_term", [])

    if not short_term and not long_term:
        return ""

    lines = ["【現在の目標】"]

    if short_term:
        lines.append("▼ 短期目標:")
        for g in short_term:
            lines.append(f"  - {g['goal']}")

    if long_term:
        lines.append("▼ 長期目標:")
        for g in long_term:
            lines.append(f"  - {g['goal']}")

    return "\n".join(lines)


def goals_for_reflection(snapshot) -> str:
    short_term = snapshot.get("short_term", [])
    long_term = snapshot.get("long_term", [])

    if not short_term and not long_term:
        return "現在設定されている目標はありません。"

    lines = ["【現在のアクティブな目標一覧】"]
    lines.append("※達成した目標や、もう追求しない目標があれば completed_goals / abandoned_goals で指定してください。")
    lines.append("")

    if short_term:
        lines.append("▼ 短期目標:")
        for g in short_term:
            goal_id = g.get("id", "")
            goal_text = g.get("goal", "")
            created = g.get("created_at", "").split(" ")[0]
            lines.append(f"  - [{goal_id}] {goal_text} (作成: {created})")

    if long_term:
        lines.append("")
        lines.append("▼ 長期目標:")
        for g in long_term:
            goal_id = g.get("id", "")
            goal_text = g.get("goal", "")
            created = g.get("created_at", "").split(" ")[0]
            lines.append(f"  - [{goal_id}] {goal_text} (作成: {created})")

    return "\n".join(lines)


def _validate_reflection_updates(updates):
    """不正な後続項目で部分保存しないよう、書き込み前に全入力を検証する。"""
    if updates == []:  # 旧睡眠プロンプトの「変更なし」との互換
        return {}
    if not isinstance(updates, dict):
        raise ValueError("goal_updatesはオブジェクトで指定してください。")

    def text_field(item, key, *, required=False):
        value = item.get(key)
        if value is None and not required:
            return
        if not isinstance(value, str) or (required and not value.strip()):
            raise ValueError(f"{key}は{'空でない' if required else ''}文字列で指定してください。")

    for section in ("progress_updates", "goal_reviews", "completed_goals", "abandoned_goals", "new_goals"):
        items = updates.get(section, [])
        if not isinstance(items, list):
            raise ValueError(f"{section}は配列で指定してください。")
        for item in items:
            if section == "completed_goals" and isinstance(item, str) and item.strip():
                continue  # 旧形式の達成ID配列
            if not isinstance(item, dict):
                raise ValueError(f"{section}の各項目はオブジェクトで指定してください。")
            text_field(item, "goal" if section == "new_goals" else "goal_id", required=True)
            if section == "progress_updates":
                text_field(item, "note", required=True)
            elif section == "goal_reviews":
                text_field(item, "decision", required=True)
                if item["decision"] not in {"continue", "pause", "resume"}:
                    raise ValueError("decisionはcontinue/pause/resumeで指定してください。")
                text_field(item, "reason", required=True)
                interval = item.get("review_interval_days", 30)
                if type(interval) is not int or not 1 <= interval <= 365:
                    raise ValueError("再確認間隔は1〜365日で指定してください。")
            elif section == "completed_goals":
                text_field(item, "reflection")
            elif section == "abandoned_goals":
                text_field(item, "reason")
            else:
                if item.get("type", "short_term") not in ("short_term", "long_term"):
                    raise ValueError("typeはshort_term/long_termで指定してください。")
                priority = item.get("priority", 1)
                if type(priority) is not int or priority < 1:
                    raise ValueError("priorityは1以上の整数で指定してください。")
                values = item.get("related_values")
                if values is not None and (not isinstance(values, list) or
                                           any(not isinstance(v, str) for v in values)):
                    raise ValueError("related_valuesは文字列の配列で指定してください。")
    return updates
