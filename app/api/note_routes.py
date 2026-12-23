"""ノートと共有メモ帳のルートを登録する。"""
from fastapi import Depends, HTTPException, Query

from api.record_notes import RecordNotesError
from api.schemas import NoteResponse, NoteUpdateRequest, SharedNotepadUpdateRequest


def register_note_routes(
    app, require_api_auth, require_desktop_owner, *, get_service, get_lite_features, save_shared_notepad,
):
    @app.get("/api/v1/rooms/{room_id}/notes/{note_type}", response_model=NoteResponse, dependencies=[Depends(require_api_auth)])
    def room_note(
        room_id: str,
        note_type: str,
        headings_only: bool = Query(False, description="見出しリストだけを返す"),
        heading: str = Query("", description="特定の見出しセクションだけを返す"),
        latest: bool = Query(False, description="見出し取得なしで最新の一件を返す"),
        strict_read: bool = Query(False, description="読取失敗を空扱いせず、移行・修復なしで読む（G2）"),
    ) -> NoteResponse:
        try:
            options = {"headings_only": headings_only, "heading": heading, "latest": latest}
            if strict_read:
                options["strict_read"] = True
            return get_lite_features().get_memory_note(room_id, note_type, **options)
        except RecordNotesError as e:
            raise HTTPException(status_code=e.status_code, detail={"code": e.code, "message": str(e)}) from e
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e


    # 固定パスを先に登録し、可変パスへの誤配送と所有者認証の迂回を防ぐ。
    @app.put("/api/v1/rooms/{room_id}/notes/notepad", response_model=NoteResponse, dependencies=[Depends(require_desktop_owner)])
    def room_shared_notepad_update(room_id: str, request: SharedNotepadUpdateRequest) -> NoteResponse:
        try:
            get_service()._require_room(room_id)
            if get_service().lite_travel.is_presence_locked(room_id):
                raise RecordNotesError("presence_locked", "独立お出かけ中はメモ帳を保存できません。", 409)
            return save_shared_notepad(room_id, request.content, request.base_hash)
        except RecordNotesError as e:
            raise HTTPException(status_code=e.status_code, detail={"code": e.code, "message": str(e)}) from e
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        except OSError as e:
            raise HTTPException(status_code=503, detail={"code":"notepad_save_unconfirmed","message":"保存結果を確認できません。編集内容を保持して照合してください。"}) from e


    @app.put("/api/v1/rooms/{room_id}/notes/{note_type}", response_model=NoteResponse, dependencies=[Depends(require_api_auth)])
    def room_note_update(
        room_id: str,
        note_type: str,
        request: NoteUpdateRequest,
    ) -> NoteResponse:
        try:
            return get_service().update_note(room_id, note_type, request)
        except get_service().NoteConflictError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    return room_note, room_shared_notepad_update, room_note_update
