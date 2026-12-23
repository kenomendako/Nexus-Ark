"""ルームの手紙の取得・既読化・削除。"""
from api.schemas import LetterDetailResponse, LetterListResponse, LetterSummary


def list_letters(room_id: str, limit: int = 100, *, require_room, letterbox_manager) -> LetterListResponse:
    """手紙箱の一覧を返す（新しい順・既定100通）。"""
    require_room(room_id)
    letters = letterbox_manager.list_letters(room_id, limit=limit)
    return LetterListResponse(
        room_id=room_id,
        unread_count=letterbox_manager.unread_count(room_id),
        letters=[
            LetterSummary(
                id=letter.get("id", ""),
                title=letter.get("title", ""),
                created_at=letter.get("created_at", ""),
                read=bool(letter.get("read_at")),
            )
            for letter in letters
        ],
    )


def get_letter(room_id: str, letter_id: str, *, mark_read: bool = True, require_room, letterbox_manager) -> LetterDetailResponse:
    """手紙の本文を返す。既定では本体UIと同様に開いた時点で既読化する。"""
    require_room(room_id)
    if mark_read:
        letter = letterbox_manager.mark_read(room_id, letter_id)
    else:
        letter = letterbox_manager.get_letter(room_id, letter_id)
    if not letter:
        raise ValueError(f"Letter not found: {letter_id}")
    return LetterDetailResponse(
        room_id=room_id,
        id=letter.get("id", ""),
        title=letter.get("title", ""),
        body=letter.get("body", ""),
        created_at=letter.get("created_at", ""),
        read_at=letter.get("read_at"),
    )


def delete_letter(room_id: str, letter_id: str, *, require_room, letterbox_manager) -> None:
    require_room(room_id)
    if letterbox_manager.delete_letter(room_id, letter_id) is None:
        raise ValueError("手紙が見つかりません。")
