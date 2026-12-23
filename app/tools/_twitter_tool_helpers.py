"""投稿の重複判定、下書きの検証と表示。"""

import re
from typing import Any, Dict, List


def _tweet_entry_content(entry: Dict[str, Any]) -> str:
    for key in ("final_content", "filtered_content", "original_content", "content", "text"):
        value = entry.get(key)
        if value:
            return str(value).strip()
    return ""


def _normalize_tweet(text, unicode_data, regex):
    text = unicode_data.normalize("NFKC", str(text or "")).lower()
    text = regex.sub(r"https?://\S+", " ", text)
    text = regex.sub(r"#\w+", " ", text)
    chars = []
    for char in text:
        category = unicode_data.category(char)
        if category in {"So", "Sk"}:
            continue
        if char.isspace():
            continue
        chars.append(char)
    return "".join(chars)


def _vector_similarity(left, right, sqrt):
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = sqrt(sum(a * a for a in left))
    right_norm = sqrt(sum(b * b for b in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


def _tweet_warning(match, datetime_type):
    timestamp = match.get("timestamp")
    when = timestamp.strftime("%Y-%m-%d %H:%M") if isinstance(timestamp, datetime_type) else "日時不明"
    similarity = float(match.get("similarity", 0.0))
    kind = "テキスト類似" if match.get("similarity_kind") == "text" else "意味的類似"
    return (
        "⚠️ 直近に似た内容の投稿/草稿があります。\n\n"
        f"- 状態: {match.get('status', '不明')}\n"
        f"- 日時: {when}\n"
        f"- 類似度: {similarity:.3f}（{kind}）\n"
        f"- 内容: {match.get('content', '')}\n\n"
        "似た話題でも切り口が違えば問題ありません。"
        "それでも投稿したい場合は `allow_similar=True` を付けて再実行してください。"
    )


def _format_recent_tweets(posted, drafts, preview_chars):
    def _lines(items: List[str]) -> str:
        if not items:
            return "- （なし）"
        lines = []
        for item in items:
            preview = item[:preview_chars]
            if len(item) > preview_chars:
                preview += "..."
            lines.append(f"- {preview}")
        return "\n".join(lines)

    return (
        "\n\n【最近の発信メモ】\n"
        "直近の投稿済みツイート:\n"
        f"{_lines(posted)}\n"
        "未処理の草稿:\n"
        f"{_lines(drafts)}"
    )


def _strip_reply_mention(content):
    return re.sub(r'^@[a-zA-Z0-9_]+\s*', '', content).strip()


def _draft_validation_error(res, limit, media_paths):
    if res.get("twitter_length", 0) > limit:
        return f"❌ エラー: 文字数制限超過 (Twitter換算 {res['twitter_length']}/{limit}文字)。\n短く要約するか、不要な情報を削ってから再実行してください。"

    # 枚数制限チェック
    if media_paths and len(media_paths) > 4:
        return "❌ エラー: 画像は最大4枚までしか添付できません。"
    return None


def _format_pending_draft(draft_id, media_paths, reply_to_url, res):
    message = f"Twitter下書き (ID: {draft_id}) を作成し、承認キューに追加しました。"
    if media_paths:
        message += f"（画像 {len(media_paths)} 枚添付）"

    if reply_to_url:
        message += f"\n🔗 返信先: {reply_to_url}"

    if res["is_modified"]:
        message += f"\n\n🚨 プライバシー保護のため、一部の文言を自動置換しました：\n「{res['filtered']}」"

    if res["warnings"]:
        message += "\n\n⚠️ 警告：\n" + "\n".join([f"・{w}" for w in res["warnings"]])
    return message
