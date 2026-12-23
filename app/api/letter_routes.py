"""手紙APIのルート登録。"""
from fastapi import Depends, HTTPException, Query

from api.schemas import LetterDetailResponse, LetterListResponse


def register_letter_routes(app, require_api_auth, require_desktop_owner, get_service):
    """従来の順序で登録し、旧モジュールで公開するハンドラーを返す。"""
    @app.get("/api/v1/rooms/{room_id}/letters", response_model=LetterListResponse, dependencies=[Depends(require_api_auth)])
    def room_letters(
        room_id: str,
        limit: int = Query(100, ge=1, le=200, description="取得する最大件数（新しい順）"),
    ) -> LetterListResponse:
        try:
            return get_service().list_letters(room_id, limit=limit)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e


    @app.get("/api/v1/rooms/{room_id}/letters/{letter_id}", response_model=LetterDetailResponse, dependencies=[Depends(require_api_auth)])
    def room_letter(
        room_id: str,
        letter_id: str,
    ) -> LetterDetailResponse:
        try:
            return get_service().get_letter(room_id, letter_id, mark_read=False)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e


    @app.post("/api/v1/rooms/{room_id}/letters/{letter_id}/read", response_model=LetterDetailResponse,
              dependencies=[Depends(require_desktop_owner)])
    def room_mark_letter_read(room_id: str, letter_id: str) -> LetterDetailResponse:
        try:
            return get_service().get_letter(room_id, letter_id, mark_read=True)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc


    @app.delete("/api/v1/rooms/{room_id}/letters/{letter_id}", dependencies=[Depends(require_desktop_owner)])
    def room_delete_letter(room_id: str, letter_id: str, confirmed: bool = Query(False)) -> dict:
        if not confirmed:
            raise HTTPException(400, "手紙の削除には確認が必要です。")
        try:
            get_service().delete_letter(room_id, letter_id)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"room_id": room_id, "id": letter_id, "deleted": True}

    return room_letters, room_letter, room_mark_letter_read, room_delete_letter
