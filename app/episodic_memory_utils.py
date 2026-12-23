"""日次記憶の分類、受領マーカーと持ち出し用テキストの変換。"""

import re
from typing import Dict, List, Optional


def is_daily_episodic_memory(episode: object, target_date: Optional[str] = None, *, special_types, addendum_type) -> bool:
    """通常の日次要約かを判定する。特殊記憶や週次・月次の範囲要約は含めない。"""
    if not isinstance(episode, dict):
        return False

    date_str = str(episode.get("date", "") or "").strip()
    if not date_str or "~" in date_str or "～" in date_str:
        return False
    if target_date is not None and date_str != target_date:
        return False
    if episode.get("type") in special_types or episode.get("type") == addendum_type:
        return False
    if "エラーにより要約できませんでした" in str(episode.get("summary", "") or ""):
        return False
    return True


def _normalise_lite_marker(value: object, *, pattern) -> Optional[str]:
    """Liteログのコメントまたはhex markerを、保存用のhexへ正規化する。"""
    if not isinstance(value, str):
        return None
    raw_value = value.strip()
    if raw_value.startswith("<!--") and raw_value.endswith("-->"):
        raw_value = raw_value[4:-3].strip()
    match = pattern.fullmatch(raw_value)
    if not match:
        return None
    return match.group(1).lower()


def _episode_lite_markers(episode: object, *, keys, normalize) -> set[str]:
    """エピソードが受領済みとして保持するLite markerの集合を返す。"""
    if not isinstance(episode, dict):
        return set()
    markers: set[str] = set()
    for key in keys:
        raw = episode.get(key)
        if isinstance(raw, str):
            raw = [raw]
        if not isinstance(raw, (list, tuple, set)):
            continue
        for item in raw:
            marker = normalize(item)
            if marker:
                markers.add(marker)
    return markers


def _message_date_from_content(message: dict, content: str, date_pattern: re.Pattern) -> Optional[str]:
    """発言の元日付を決める。Lite metadata、通常footerとも最後の日時を採用する。"""
    explicit_date = message.get("_message_date")
    if isinstance(explicit_date, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", explicit_date.strip()):
        return explicit_date.strip()
    if "_lite_created_at" in message:
        # Lite元日時が不正な場合は本文中の引用・帰宅時刻へfallbackしない。
        return None
    matches = date_pattern.findall(content)
    if matches:
        return matches[-1]
    return None


def deduplicate_episodes(all_episodes):
    seen_ids = set()
    unique_episodes = []
    for ep in all_episodes:
        ep_id = ep.get("id")
        if ep_id:
            if ep_id not in seen_ids:
                seen_ids.add(ep_id)
                unique_episodes.append(ep)
        else:
            # IDがない場合は日付と内容で簡易判定
            key = (ep.get("date"), ep.get("summary", "")[:50])
            if key not in seen_ids:
                seen_ids.add(key)
                unique_episodes.append(ep)

    return unique_episodes


def _latest_memory_date_from_data(data: List[Dict], daily_only: bool = False, *, is_daily) -> str:
    """既に読み込んだスナップショットから最新日付を求める。"""
    if not data:
        return "なし"
    if daily_only:
        data = [item for item in data if is_daily(item)]

    valid_items = [
        item
        for item in data
        if isinstance(item, dict) and isinstance(item.get("date"), str) and item.get("date", "").strip()
    ]
    if not valid_items:
        return "なし"

    def get_sort_key(item: Dict) -> str:
        date_value = item["date"].strip()
        if "~" in date_value:
            return date_value.split("~")[-1].strip()
        if "～" in date_value:
            return date_value.split("～")[-1].strip()
        return date_value

    return sorted(valid_items, key=get_sort_key)[-1]["date"]


def format_recent_memories(entries, cutoff_str, today_str, clean_text):
    filtered_entries = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        date_key = str(entry.get("date") or "").strip()
        if not date_key:
            continue
        date_start = date_key.split("~", 1)[0].split("～", 1)[0].strip()
        # 日次記憶は通常「昨日まで」生成される。万一今日の記憶があっても、
        # 直近会話との重複を避けるためLite/外部持ち出しには含めない。
        if cutoff_str <= date_start < today_str:
            filtered_entries.append((date_start, date_key, entry.get("summary", "")))

    filtered_entries.sort(key=lambda item: item[0])
    result_lines = []
    for _, date_key, summary in filtered_entries:
        result_lines.append(f"### {date_key}")
        result_lines.append(clean_text(str(summary or "")))
        result_lines.append("")
    return "\n".join(result_lines)


def _next_episode_id(current_data: List[Dict], date_str: str) -> str:
    date_prefix = f"episode_{date_str.split('~')[0].split('～')[0].strip()}_"
    max_seq = 0
    for item in current_data:
        if not isinstance(item, dict):
            continue
        episode_id = str(item.get("id", ""))
        if not episode_id.startswith(date_prefix):
            continue
        try:
            max_seq = max(max_seq, int(episode_id.rsplit("_", 1)[-1]))
        except (TypeError, ValueError):
            continue
    return f"{date_prefix}{max_seq + 1:03d}"
