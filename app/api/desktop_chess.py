"""部屋ごとのチェス対局を既存エンジンで扱う。"""
import hashlib
import json
from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from filelock import Timeout
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root, within
from file_lock_utils import get_file_lock
from game.chess_engine import ChessGame

router = APIRouter(prefix="/api/v1/rooms/{room_id}/desktop-chess")
_replies: set[str] = set()
_replies_lock = Lock()


class ChessAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["move", "reply", "reset"]
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    move: str | None = Field(default=None, min_length=1, max_length=16)
    confirmed: StrictBool = False


def _path(room_id):
    try:
        root = room_root(room_id)
        path = within(root, root / "chess_state.json")
        lock_path = within(root, path.with_suffix(".json.lock"))
        if path.is_symlink() or lock_path.is_symlink():
            raise HTTPException(409, "チェスの保存先にリンクがあります。")
        return path
    except RecordNotesError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None


def _game(room_id, path):
    game = ChessGame()
    game.room_name = room_id
    if path.exists() and not game.load_state():
        raise HTTPException(503, "チェスの保存状態を読み込めませんでした。")
    return game


def _save(game):
    if not game.save_state():
        raise HTTPException(503, "チェスの状態を保存できませんでした。")


def _state(game):
    board = game.board
    replay = board.root()
    history = []
    for move in board.move_stack:
        history.append(replay.san(move))
        replay.push(move)
    fen = game.get_fen()
    revision = hashlib.sha256(json.dumps([game.revision, fen, history]).encode()).hexdigest()
    outcome = board.outcome()
    return {
        "room_id": game.room_name,
        "fen": fen,
        "turn": "white" if board.turn else "black",
        "history": history,
        "legal_moves": [move.uci() for move in board.legal_moves] if not outcome else [],
        "result": outcome.result() if outcome else None,
        "revision": revision,
    }


def _persona_move(room_id, state):
    """ルームの応答モデルに合法手の選択だけを依頼する。"""
    import config_manager
    from llm_factory import LLMFactory
    from langchain_core.messages import HumanMessage

    settings = config_manager.get_effective_settings(room_id)
    key_name = settings.get("api_key_name") or config_manager.initial_api_key_name_global
    model = LLMFactory.create_chat_model(
        model_name=settings.get("model_name") or config_manager.get_current_global_model(),
        room_name=room_id,
        api_key=config_manager.GEMINI_API_KEYS.get(key_name),
        generation_config=settings,
        response_model=True,
        gemini_request_timeout=60,
    )
    legal = " ".join(state["legal_moves"])
    prompt = (
        "あなたはチェス対局の黒側です。盤面から最適な合法手を選んでください。"
        "回答は候補のUCI表記1語だけにしてください。\n"
        f"FEN: {state['fen']}\n候補: {legal}"
    )
    message = model.invoke([HumanMessage(content=prompt)])
    return message.text.strip()


@router.get("")
def get_chess(room_id: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return _state(_game(room_id, _path(room_id)))


def _reply(room_id, path, state):
    with _replies_lock:
        if room_id in _replies:
            raise HTTPException(409, "ペルソナの応手を処理中です。")
        _replies.add(room_id)
    try:
        try:
            move = _persona_move(room_id, state)
            if move not in state["legal_moves"]:
                raise ValueError("Invalid persona move")
        except Exception:
            return {**state, "persona_error": "ペルソナの応手を取得できませんでした。応手だけ再試行できます。"}

        with get_file_lock(str(path)):
            game = _game(room_id, path)
            if _state(game)["revision"] != state["revision"]:
                raise HTTPException(409, "盤面が更新されました。再読み込みしてください。")
            game.make_move(move, save=False)
            _save(game)
            return _state(game)
    finally:
        with _replies_lock:
            _replies.remove(room_id)


@router.post("")
def update_chess(room_id: str, body: ChessAction, response: Response):
    response.headers["Cache-Control"] = "no-store"
    path = _path(room_id)
    try:
        _ensure_main_mutation_allowed(room_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    try:
        with get_file_lock(str(path)):
            game = _game(room_id, path)
            state = _state(game)
            if body.revision != state["revision"]:
                raise HTTPException(409, "盤面が更新されました。再読み込みしてください。")
            if body.action == "reset":
                if not body.confirmed:
                    raise HTTPException(422, "新規対局には確認が必要です。")
                game.reset_board(save=False)
                _save(game)
                return _state(game)
            if state["result"]:
                raise HTTPException(409, "対局は終了しました。")
            if body.action == "move":
                if state["turn"] != "white":
                    raise HTTPException(409, "ペルソナの応手を待っています。")
                try:
                    game.make_move((body.move or "").strip(), save=False)
                except ValueError:
                    raise HTTPException(422, "現在の盤面ではその手を指せません。") from None
                _save(game)
                state = _state(game)
            elif state["turn"] != "black":
                raise HTTPException(409, "現在はあなたの手番です。")
        return state if state["result"] else _reply(room_id, path, state)
    except Timeout:
        raise HTTPException(409, "盤面を更新中です。再度お試しください。") from None
