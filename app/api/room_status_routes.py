"""読み取り専用のルーム状態ルート。"""
from fastapi import Depends, HTTPException

from api.schemas import RoomStatus


def register_room_status_route(app, require_api_auth, *, get_service):
    @app.get("/api/v1/rooms/{room_id}/status", response_model=RoomStatus, dependencies=[Depends(require_api_auth)])
    def room_status(room_id: str) -> RoomStatus:
        try:
            return get_service().get_room_status(room_id)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e

    return room_status
