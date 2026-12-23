"""予定参照・作成のルート登録。"""
from fastapi import Depends, HTTPException, Query

from api.schemas import (
    CalendarEventCreateRequest,
    CalendarEventCreateResponse,
    CalendarEventsResponse,
)


def register_calendar_routes(app, require_api_auth, get_service):
    @app.get("/api/v1/rooms/{room_id}/calendar/events", response_model=CalendarEventsResponse, dependencies=[Depends(require_api_auth)])
    def room_calendar_events(
        room_id: str,
        days: int = Query(7, ge=1, le=31),
    ) -> CalendarEventsResponse:
        try:
            return get_service().get_calendar_events(room_id, days)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e


    @app.post("/api/v1/rooms/{room_id}/calendar/events", response_model=CalendarEventCreateResponse, dependencies=[Depends(require_api_auth)])
    def room_calendar_event_create(
        room_id: str,
        request: CalendarEventCreateRequest,
    ) -> CalendarEventCreateResponse:
        try:
            return get_service().create_calendar_event(room_id, request)
        except PermissionError as e:
            raise HTTPException(status_code=403, detail=str(e)) from e
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    return room_calendar_events, room_calendar_event_create
