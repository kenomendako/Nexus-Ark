"""Twitter下書きの一覧・承認・却下。"""
from fastapi import Depends, HTTPException, Request

from api.schemas import TwitterDraftActionRequest, TwitterDraftActionResponse, TwitterDraftListResponse


def register_twitter_routes(app, require_api_auth, *, get_service, audit_success):
    @app.get("/api/v1/rooms/{room_id}/twitter/drafts", response_model=TwitterDraftListResponse, dependencies=[Depends(require_api_auth)])
    def twitter_drafts(room_id: str) -> TwitterDraftListResponse:
        try:
            return get_service().list_twitter_drafts(room_id)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e


    @app.post(
        "/api/v1/rooms/{room_id}/twitter/drafts/{draft_id}/approve",
        response_model=TwitterDraftActionResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def twitter_draft_approve(
        http_request: Request,
        room_id: str,
        draft_id: str,
        request: TwitterDraftActionRequest,
    ) -> TwitterDraftActionResponse:
        try:
            response = get_service().approve_twitter_draft(room_id, draft_id, request)
            audit_success(http_request, "twitter_draft_approve", f"room={room_id} posted={response.posted}")
            return response
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e


    @app.post(
        "/api/v1/rooms/{room_id}/twitter/drafts/{draft_id}/reject",
        response_model=TwitterDraftActionResponse,
        dependencies=[Depends(require_api_auth)],
    )
    def twitter_draft_reject(http_request: Request, room_id: str, draft_id: str) -> TwitterDraftActionResponse:
        try:
            response = get_service().reject_twitter_draft(room_id, draft_id)
            audit_success(http_request, "twitter_draft_reject", f"room={room_id} status={response.status}")
            return response
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    return twitter_drafts, twitter_draft_approve, twitter_draft_reject
