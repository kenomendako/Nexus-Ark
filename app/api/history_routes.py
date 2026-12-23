"""会話履歴の取得・ページング・所有者検索。"""
import secrets
from typing import Optional

from fastapi import Depends, HTTPException, Query, Request, Response

from api.record_notes import RecordNotesError
from api.schemas import ChatHistoryPageResponse, ChatHistoryResponse


def register_history_routes(
    app, require_api_auth, require_desktop_owner, *, get_service, settings_for_request,
    is_public_bind_host, expected_token, search_history,
):
    def require_thought_access(request):
        """思考本文の取得には所有者トークンまたは認証不要のローカル環境を要求する。"""
        settings = settings_for_request()
        local_without_auth = not settings.get("require_auth", True) and not is_public_bind_host(
            str(settings.get("host") or "127.0.0.1")
        )
        authorization = request.headers.get("authorization", "") if request is not None else ""
        token = expected_token()
        supplied = authorization[len("Bearer "):].strip() if authorization.startswith("Bearer ") else ""
        if not local_without_auth and not (token and secrets.compare_digest(supplied, token)):
            raise HTTPException(status_code=403, detail="Thought logs require the owner token")

    @app.get("/api/v1/rooms/{room_id}/chat/history", response_model=ChatHistoryResponse, dependencies=[Depends(require_api_auth)])
    def room_chat_history(
        room_id: str,
        limit: int = Query(12, ge=1, le=50),
        include_thoughts: bool = False,
        request: Request = None,
    ) -> ChatHistoryResponse:
        if include_thoughts:
            require_thought_access(request)
        try:
            if include_thoughts:
                return get_service().get_recent_chat_history(room_id, limit, include_thoughts=True)
            return get_service().get_recent_chat_history(room_id, limit)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e


    @app.get(
        "/api/v1/rooms/{room_id}/chat/history/page",
        response_model=ChatHistoryPageResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def room_chat_history_page(
        room_id: str,
        limit: int = Query(50, ge=1, le=50),
        before_cursor: Optional[str] = Query(default=None, max_length=16 * 1024),
        after_cursor: Optional[str] = Query(default=None, max_length=16 * 1024),
        include_thoughts: bool = False,
        request: Request = None,
    ) -> ChatHistoryPageResponse:
        if include_thoughts:
            require_thought_access(request)
        try:
            return get_service().get_chat_history_page(
                room_id,
                limit=limit,
                before_cursor=before_cursor,
                after_cursor=after_cursor,
                include_thoughts=include_thoughts,
            )
        except ValueError as exc:
            from api.chat_history_pagination import HistoryCursorError

            if isinstance(exc, HistoryCursorError):
                raise HTTPException(
                    status_code=exc.status_code,
                    detail={"code": exc.code, "message": str(exc)},
                ) from exc
            raise HTTPException(status_code=400, detail=str(exc)) from exc


    @app.get("/api/v1/rooms/{room_id}/chat/history/search", dependencies=[Depends(require_desktop_owner)])
    def room_chat_history_search(
        room_id: str,
        response: Response,
        q: str = Query(..., min_length=1, max_length=200),
        limit: int = Query(30, ge=1, le=100),
    ) -> dict:
        response.headers["Cache-Control"] = "no-store"
        try:
            return search_history(room_id, q, limit)
        except RecordNotesError as exc:
            raise HTTPException(exc.status_code, detail={"code": exc.code, "message": str(exc)}) from None
        except (OSError, ValueError):
            raise HTTPException(503, detail={"message": "会話履歴を検索できませんでした。"}) from None

    return room_chat_history, room_chat_history_page, room_chat_history_search
