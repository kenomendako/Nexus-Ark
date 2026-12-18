"""所有者向けの記憶検索。検索時の索引準備は既存検索の契約を使う。"""
import math

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from api import service

router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-memory-search")


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)


@router.post("")
def search(room_id: str, payload: SearchRequest):
    query = payload.query.strip()
    if not query:
        raise HTTPException(422, "検索語を入力してください。")
    try:
        result = service.search_memory(room_id, query, 20, include_scores=True)
    except ValueError:
        raise HTTPException(404, "対象ルームが見つかりません。") from None
    rows = []
    for item in result.results:
        meta = item.get("metadata") or {}
        score = item.get("score", meta.get("score"))
        rows.append({
            "type": str(item.get("type") or "rag"),
            "content": str(item.get("content") or "")[:1800],
            "score": score if isinstance(score, (int, float)) and not isinstance(score, bool) and math.isfinite(score) else None,
        })
    return {"results": rows}
