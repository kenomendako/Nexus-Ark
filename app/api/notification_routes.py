"""イベント記録・通知設定・Web Pushのルート登録。"""
from fastapi import Depends, HTTPException, Request

from api.schemas import (
    EventNotificationSettingsRequest,
    EventNotificationSettingsResponse,
    EventRequest,
    EventResponse,
    PushPublicKeyResponse,
    PushSendResponse,
    PushStatusResponse,
    PushSubscriptionRequest,
    PushSubscriptionResponse,
    PushTestRequest,
)


def register_notification_routes(app, require_api_auth, get_service, audit_success):
    @app.post("/api/v1/rooms/{room_id}/events", response_model=EventResponse, dependencies=[Depends(require_api_auth)])
    def room_events(room_id: str, request: EventRequest) -> EventResponse:
        try:
            return get_service().record_event(room_id, request)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e


    @app.get(
        "/api/v1/notifications/events/settings",
        response_model=EventNotificationSettingsResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def event_notification_settings() -> EventNotificationSettingsResponse:
        return get_service().get_event_notification_settings()


    @app.put(
        "/api/v1/notifications/events/settings",
        response_model=EventNotificationSettingsResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def update_event_notification_settings(
        request: Request,
        settings_request: EventNotificationSettingsRequest,
    ) -> EventNotificationSettingsResponse:
        try:
            response = get_service().update_event_notification_settings(settings_request)
            audit_success(request, "event_notification_settings")
            return response
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e


    @app.get("/api/v1/push/vapid-public-key", response_model=PushPublicKeyResponse, dependencies=[Depends(require_api_auth)])
    def push_vapid_public_key() -> PushPublicKeyResponse:
        return get_service().get_push_public_key()


    @app.post(
        "/api/v1/rooms/{room_id}/push/subscriptions",
        response_model=PushSubscriptionResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def room_push_subscribe(room_id: str, request: PushSubscriptionRequest) -> PushSubscriptionResponse:
        try:
            return get_service().subscribe_push(room_id, request)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e


    @app.get(
        "/api/v1/rooms/{room_id}/push/vapid-public-key",
        response_model=PushPublicKeyResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def room_push_vapid_public_key(room_id: str) -> PushPublicKeyResponse:
        try:
            return get_service().get_room_push_public_key(room_id)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e


    @app.delete(
        "/api/v1/rooms/{room_id}/push/subscriptions/{subscription_id}",
        response_model=PushSubscriptionResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def room_push_unsubscribe(request: Request, room_id: str, subscription_id: str) -> PushSubscriptionResponse:
        try:
            response = get_service().unsubscribe_push(room_id, subscription_id)
            audit_success(request, "push_unsubscribe", f"room={room_id} status={response.status}")
            return response
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e


    @app.get(
        "/api/v1/rooms/{room_id}/push/status",
        response_model=PushStatusResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def room_push_status(room_id: str) -> PushStatusResponse:
        try:
            return get_service().get_push_status(room_id)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e


    @app.post(
        "/api/v1/rooms/{room_id}/push/test",
        response_model=PushSendResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def room_push_test(room_id: str, request: PushTestRequest) -> PushSendResponse:
        try:
            return get_service().send_push_test(room_id, request)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    return (
        room_events,
        event_notification_settings,
        update_event_notification_settings,
        push_vapid_public_key,
        room_push_subscribe,
        room_push_vapid_public_key,
        room_push_unsubscribe,
        room_push_status,
        room_push_test,
    )
