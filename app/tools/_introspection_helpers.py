"""内省の問い・解決記録・目標の解析と整形。"""


def _render_unresolved_list(unresolved) -> str:
    """未解決の問い一覧を1始まりの番号付きで整形して返す。

    'list' アクションの表示と、番号ミス時のエラーメッセージの両方で使い、
    AI が正しい番号をその場で確認して即リトライできるようにする。
    """
    if not unresolved:
        return "📭 未解決の問いはありません。"
    lines = ["📋 **未解決の問い一覧**\n"]
    for ui_idx, (_, q) in enumerate(unresolved, 1):
        topic = q.get("topic", "")
        priority = q.get("priority", 0.5)
        context = q.get("context", "")
        asked = "質問済" if q.get("asked_at") else "未質問"

        priority_bar = "●" * int(priority * 5) + "○" * (5 - int(priority * 5))
        lines.append(f"{ui_idx}. 【{priority_bar}】{topic}")
        if context:
            lines.append(f"   └ {context[:50]}...")
        lines.append(f"   ({asked})")

    lines.append(f"\n合計: {len(unresolved)}件")
    return "\n".join(lines)


def _match_question_topic(unresolved, topic, render_list):
    # 2) topic 指定（番号を推測せず確実に対象を選べる代替手段）
    if topic and topic.strip():
        needle = topic.strip()
        matches = [pair for pair in unresolved if pair[1].get("topic", "") == needle]
        if not matches:
            low = needle.lower()
            matches = [pair for pair in unresolved if low in pair[1].get("topic", "").lower()]
        if len(matches) == 1:
            return matches[0], None
        if not matches:
            return None, (
                f"【エラー】topic「{needle}」に一致する未解決の問いが見つかりません。"
                "下の一覧から番号か正確な topic を指定してください。\n\n"
                + render_list(unresolved)
            )
        return None, (
            f"【エラー】topic「{needle}」が複数の問いに一致しました。question_index で指定してください。\n\n"
            + render_list(unresolved)
        )

    # 3) どちらも無い
    return None, (
        "【エラー】question_index（番号）または topic を指定してください。\n\n"
        + render_list(unresolved)
    )


def _resolution_episode(topic, context, reflection, today, now_str):
    # 意味のある記憶を構築
    summary = f"問い「{topic}」を解決した。"
    if reflection:
        summary += f"\n\n【経験と教訓】\n{reflection}"
    elif context:
        summary += f"\n（背景: {context[:100]}）"

    return {
        "date": today,
        "summary": summary,
        "arousal": 0.8,        # 高Arousal
        "arousal_max": 0.8,
        "type": "curiosity_resolved",
        "topic": topic,
        "created_at": now_str
    }


def _normalize_goal_action(action):
    action_aliases = {
        "record_progress": "progress",
        "update_progress": "progress",
        "add_progress": "progress",
    }
    action = action_aliases.get(action, action)
    return action


def _goal_lines(short_term, long_term, paused):
    lines = ["🎯 **アクティブな目標一覧**\n"]

    if short_term:
        lines.append("▼ 短期目標:")
        for i, g in enumerate(short_term, 1):
            priority = g.get("priority", 1)
            goal_text = g.get("goal", "")
            created = g.get("created_at", "").split(" ")[0]
            lines.append(f"  {i}. [{g['id']}] [優先度{priority}] {goal_text} (作成: {created})")

    if long_term:
        lines.append("\n▼ 長期目標:")
        for i, g in enumerate(long_term, 1):
            priority = g.get("priority", 1)
            goal_text = g.get("goal", "")
            lines.append(f"  {i}. [{g['id']}] [優先度{priority}] {goal_text}")

    if paused:
        lines.append("\n▼ 保留中（操作はgoal_idで指定。期限で自動再開しません）:")
        for g in paused:
            lines.append(f"  [{g['id']}] {g.get('goal', '')} / 理由: {g.get('review_reason', '')} / 再確認: {g.get('review_after', '未指定')}")
    return lines
