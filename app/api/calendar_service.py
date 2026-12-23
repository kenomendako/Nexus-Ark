"""ルームのカレンダー予定の参照と作成。"""
import datetime

from api.schemas import (
    CalendarEventCreateRequest, CalendarEventCreateResponse, CalendarEventsResponse, CalendarEventSummary,
)


def get_calendar_events(room_id: str, days: int = 7, *, require_room, logger) -> CalendarEventsResponse:
    require_room(room_id)
    try:
        import google_calendar_service
        import pytz
    except Exception:
        return CalendarEventsResponse(room_id=room_id, events=[])

    settings = google_calendar_service._get_settings()
    if not settings.get("enabled") or not settings.get("refresh_token"):
        return CalendarEventsResponse(room_id=room_id, events=[])

    room_cfg = google_calendar_service.get_room_calendar_override(room_id)
    if not room_cfg.get("inject_context", True):
        return CalendarEventsResponse(room_id=room_id, events=[])

    try:
        tz = pytz.timezone("Asia/Tokyo")
    except Exception:
        tz = datetime.timezone(datetime.timedelta(hours=9))

    now = datetime.datetime.now(datetime.timezone.utc)
    horizon = now + datetime.timedelta(days=max(1, min(int(days or 7), 31)))
    visible = room_cfg.get("visible_calendars")
    if visible is None:
        visible = settings.get("selected_calendars") or None
    privacy_filter = room_cfg.get("privacy_filter") or settings.get("privacy_filter_default")
    try:
        cache = google_calendar_service.load_cache()
        raw_events = google_calendar_service.get_events_in_range(cache, now, horizon, visible, tz)
        raw_events = google_calendar_service.apply_privacy_filter(raw_events, privacy_filter)
    except Exception as e:
        logger.warning("Calendar event read failed for %s: %s", room_id, e)
        return CalendarEventsResponse(room_id=room_id, events=[])

    events: list[CalendarEventSummary] = []
    for event in raw_events[:100]:
        title = str(event.get("summary") or "(無題)")
        events.append(
            CalendarEventSummary(
                id=str(event.get("id") or ""),
                calendar_id=str(event.get("calendar_id") or ""),
                title=title,
                start=str(event.get("start") or event.get("start_date") or ""),
                end=str(event.get("end") or event.get("end_date") or ""),
                is_all_day=bool(event.get("is_all_day")),
                location=str(event.get("location") or ""),
            )
        )
    return CalendarEventsResponse(room_id=room_id, events=events)


def _parse_calendar_event_datetime(value: str, *, all_day: bool) -> datetime.datetime:
    raw = str(value or "").strip()
    if not raw:
        raise ValueError("calendar event start/end is required")
    try:
        if all_day and len(raw) == 10:
            parsed_date = datetime.date.fromisoformat(raw)
            return datetime.datetime.combine(parsed_date, datetime.time.min, tzinfo=datetime.timezone.utc)
        parsed = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as e:
        raise ValueError("calendar event start/end must be ISO8601") from e
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed.astimezone(datetime.timezone.utc)


def create_calendar_event(
    room_id: str, request: CalendarEventCreateRequest, *, require_room, logger, parse_datetime,
) -> CalendarEventCreateResponse:
    require_room(room_id)
    try:
        import google_calendar_service
    except Exception as e:
        raise ValueError("calendar service is not available") from e

    room_cfg = google_calendar_service.get_room_calendar_override(room_id)
    calendar_id = str(room_cfg.get("persona_write_calendar_id") or "").strip()
    if not calendar_id:
        raise PermissionError("calendar write not configured")

    title = str(request.title or "").strip()
    if not title:
        raise ValueError("calendar event title is required")
    start_dt = parse_datetime(request.start, all_day=bool(request.all_day))
    end_dt = parse_datetime(request.end, all_day=bool(request.all_day))
    if end_dt <= start_dt:
        raise ValueError("calendar event end must be after start")

    try:
        raw_event = google_calendar_service.GoogleCalendarService().insert_event(
            calendar_id=calendar_id,
            summary=title,
            start_dt=start_dt,
            end_dt=end_dt,
            description=str(request.description or ""),
            all_day=bool(request.all_day),
        )
    except Exception as e:
        logger.warning("Calendar event create failed for %s: %s", room_id, e)
        raise ValueError(f"calendar event create failed: {e}") from e
    return CalendarEventCreateResponse(
        room_id=room_id,
        calendar_id=calendar_id,
        event_id=str(raw_event.get("id") or ""),
        event=raw_event if isinstance(raw_event, dict) else {},
    )
