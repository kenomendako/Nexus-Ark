"""夢の指針とエンティティ候補のプロンプト・表示整形。"""

from typing import Any


def _fallback_content_text(content: Any) -> str:
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                parts.append(str(item.get("text", item.get("content", ""))))
            else:
                parts.append(str(getattr(item, "text", item)))
        return "\n".join([p for p in parts if p])
    return str(content) if content is not None else ""


def _format_recent_insights(insights: list, limit: int) -> str:
    if not insights:
        return ""

    real_dream_strategy = None
    resolved_question_strategy = None

    # 最新数件からスキャン
    for item in insights[:limit]:
        trigger = item.get("trigger_topic", "")
        strategy = item.get("strategy", "")
        if not strategy:
            continue

        # 「解決された問い」系か、本物の夢か
        if "解決された問い:" in trigger:
            if not resolved_question_strategy:
                resolved_question_strategy = strategy
        else:
            if not real_dream_strategy:
                real_dream_strategy = strategy

        # 両方見つかったら早期終了
        if real_dream_strategy and resolved_question_strategy:
            break

    text_parts = []
    if real_dream_strategy:
        text_parts.append(f"- 深層意識の指針: {real_dream_strategy}")
    if resolved_question_strategy:
        text_parts.append(f"- 最近の気づき(問いの解決): {resolved_question_strategy}")

    return "\n".join(text_parts)


def _format_entity_names(displayed_names: list) -> str:
    names_text = "\n".join(f"- {name}" for name in displayed_names)
    return f"""
        【既存エンティティ名一覧（新規作成前に必ず照合）】
        {names_text}

        【エンティティ名の統合ルール（最優先）】
        - 新しいエンティティ名を作る前に、上の既存名に同一・近縁・表記ゆれがないか必ず確認してください。
        - 該当する既存名があれば、表記ゆれや言い換えを作らず、既存名をそのまま `entity_name` に使ってください。
        - 同一人物・同一テーマの側面違い（例: 「○○の目標」「○○の恥じらい」）は新規エンティティにせず、その人物・テーマの既存エントリへの追記にしてください。
        """


def _entity_candidate_prompt(log_text: str, existing_entities: list) -> str:
    existing_str = ", ".join(existing_entities) if existing_entities else "（なし）"
    return (
        "あなたは情報抽出の専門家です。以下の会話からエンティティを抽出してください。\n\n"
        "【重要】出力する各候補について、既存候補に統合すべきかを必ず明示してください。\n"
        "既存候補と同一・近似・別名・親子関係なら、is_new を false にし、"
        "merge_hint に既存候補名や統合理由を入れてください。\n\n"
        f"【会話ログ】\n{log_text[:3000]}\n\n"
        f"【既存】\n{existing_str}\n\n"
        "出力形式: JSON配列 "
        "[{'name': '...', 'is_new': true, 'facts': [...], 'merge_hint': '...'}]"
    )


def _candidate_text(candidate: Any) -> tuple[dict, str, str] | None:
    if not isinstance(candidate, dict):
        if isinstance(candidate, str):
            candidate = {"name": candidate, "facts": []}
        else:
            return None
    name = str(candidate.get("name", "")).strip()
    if not name:
        return None
    facts = candidate.get("facts", [])
    if not isinstance(facts, list):
        facts = [str(facts)]
    content = "\n".join([str(f) for f in facts if f]) or str(candidate.get("content", ""))
    return candidate, name, content


def _format_entity_proposal(candidates: list) -> str:
    """提案メッセージのフォーマット"""
    if not candidates: return ""
    p = ["【影の僕より：記録すべきエンティティの提案】\n"]
    for c in candidates:
        if not isinstance(c, dict):
            if isinstance(c, str):
                c = {"name": c, "facts": []}
            else:
                continue
        name, facts = c.get("name", "不明"), c.get("facts", [])
        p.append(f"\n### {name}\n" + "\n".join([f"- {f}" for f in facts]))
        merge_hint = c.get("merge_hint") or ""
        if c.get("is_new") is False and merge_hint:
            p.append(f"- 既存候補への統合候補: {merge_hint}")
        elif merge_hint:
            p.append(f"- 統合ヒント: {merge_hint}")
    p.append("\n\n`write_entity_memory` ツールを使用して記録してください。")
    return "\n".join(p)
