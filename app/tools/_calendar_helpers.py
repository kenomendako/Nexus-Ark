"""カレンダーの日時解釈、照合、表示整形。"""

import datetime
from typing import Any, Dict, Optional, Tuple


def _day_bounds(day: datetime.date, tz: datetime.tzinfo) -> Tuple[datetime.datetime, datetime.datetime]:
    """指定日の [00:00, 翌00:00) を tz 付きで返す。"""
    start = datetime.datetime.combine(day, datetime.time.min, tzinfo=tz)
    return start, start + datetime.timedelta(days=1)


def _fmt_time(dt: Optional[datetime.datetime]) -> str:
    return dt.strftime("%H:%M") if dt else "--:--"


def _event_start_matches(event: Dict[str, Any], start_dt: datetime.datetime, *, all_day: bool) -> bool:
    event_start = str(event.get("start") or "")
    if all_day:
        return event_start == start_dt.date().isoformat()
    try:
        parsed = datetime.datetime.fromisoformat(event_start.replace("Z", "+00:00"))
    except ValueError:
        return False
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=start_dt.tzinfo)
    return parsed.astimezone(start_dt.tzinfo) == start_dt


def _parse_datetime(value: str, base: datetime.datetime) -> Optional[datetime.datetime]:
    """
    'YYYY-MM-DD HH:MM' / 'YYYY-MM-DDTHH:MM' / ISO8601 をローカルtz付き datetime に解決する。
    タイムゾーン情報が無ければベース（ローカル）の tzinfo を付与する。
    """
    if not value:
        return None
    text = value.strip().replace("/", "-")
    candidates = [text, text.replace(" ", "T")]
    for cand in candidates:
        try:
            dt = datetime.datetime.fromisoformat(cand)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=base.tzinfo)
            return dt
        except ValueError:
            continue
    return None


def _format_match_line(ev: dict) -> str:
    when = ev.get("start") or "?"
    kind = "終日" if ev.get("is_all_day") else "時刻付き"
    return f"- 「{ev.get('summary','(無題)')}」({when} / {kind}) [id: {ev.get('id')}]"


def _date_from_base(date: str, base: datetime.datetime) -> Optional[datetime.date]:
    token = (date or "today").strip().lower()
    if token in ("today", "本日", "今日", ""):
        return base.date()
    if token in ("tomorrow", "明日"):
        return (base + datetime.timedelta(days=1)).date()
    if token in ("yesterday", "昨日"):
        return (base - datetime.timedelta(days=1)).date()
    try:
        return datetime.date.fromisoformat(token)
    except ValueError:
        return None


def _format_timed_event(summary, start, end, _fmt_time):
    if start and end:
        return f"- {_fmt_time(start)}-{_fmt_time(end)} {summary}"
    if start:
        return f"- {_fmt_time(start)}- {summary}"
    return f"- {summary}"


def _best_duplicate(
    events, summary, start_dt, all_day, start_matches, similarity_score, threshold,
):
    best_match: Optional[Dict[str, Any]] = None
    best_similarity = 0.0
    for event in events:
        if not start_matches(event, start_dt, all_day=all_day):
            continue
        similarity = similarity_score(summary, str(event.get("summary") or ""))
        if similarity >= threshold and similarity > best_similarity:
            best_match = event
            best_similarity = similarity
    return best_match


def _time_range(day, tz, start_time, end_time):
    sh, sm = [int(x) for x in start_time.strip().split(":")]
    eh, em = [int(x) for x in end_time.strip().split(":")]
    range_start = datetime.datetime.combine(day, datetime.time(sh, sm), tzinfo=tz)
    if (eh, em) == (23, 59):
        range_end = datetime.datetime.combine(day, datetime.time.min, tzinfo=tz) + datetime.timedelta(days=1)
    else:
        range_end = datetime.datetime.combine(day, datetime.time(eh, em), tzinfo=tz)
    return range_start, range_end


def _event_range(start, end, all_day, base, _resolve_date, _parse_datetime):
    if all_day:
        start_day = _resolve_date(start, base)
        if start_day is None:
            return f"開始日『{start}』を解釈できませんでした。'YYYY-MM-DD'・'today'・'tomorrow' を使ってください。"
        end_day = _resolve_date(end, base) if end else start_day
        if end_day is None:
            end_day = start_day
        if end_day < start_day:
            return "終了日は開始日以降にしてください。"
        # Google の終日 end.date は排他的なので、最終日の翌日を渡す
        start_dt = datetime.datetime.combine(start_day, datetime.time.min, tzinfo=base.tzinfo)
        end_dt = datetime.datetime.combine(end_day + datetime.timedelta(days=1), datetime.time.min, tzinfo=base.tzinfo)
    else:
        start_dt = _parse_datetime(start, base)
        if start_dt is None:
            return f"開始日時『{start}』を解釈できませんでした。'YYYY-MM-DD HH:MM' 形式で指定してください。"
        end_dt = _parse_datetime(end, base) if end else None
        if end_dt is None:
            end_dt = start_dt + datetime.timedelta(hours=1)
        if end_dt <= start_dt:
            return "終了日時は開始日時より後にしてください。"
    return start_dt, end_dt
