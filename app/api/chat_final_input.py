"""Owner Desktop chat's latest model input, bound to the original log receipt."""

from contextlib import contextmanager
from contextvars import ContextVar
import json
import logging
from pathlib import Path

from file_lock_utils import _atomic_text_write, locked_file
from langchain_core.messages import message_to_dict, messages_from_dict

logger = logging.getLogger(__name__)
_MAX_BYTES = 16 * 1024 * 1024
_CAPTURE = ContextVar("desktop_chat_final_input", default=None)
_MESSAGE_TYPES = {"system", "human", "ai", "tool"}


def _path(root):
    directory = root / "metadata"
    path = directory / "chat_final_input.json"
    if directory.is_symlink() or path.is_symlink():
        raise ValueError("invalid final input path")
    return path


@contextmanager
def capture(root, room, request_id, context, user_digest, *, enabled):
    if not enabled:
        yield
        return
    token = _CAPTURE.set((root, room, request_id, context, user_digest))
    try:
        yield
    finally:
        _CAPTURE.reset(token)


def is_active(room):
    scope = _CAPTURE.get()
    return scope is not None and scope[1] == room


def reset(room):
    capture_scope = _CAPTURE.get()
    if capture_scope and capture_scope[1] == room:
        try:
            path = _path(capture_scope[0])
            if path.exists():
                with locked_file(str(path)):
                    path.unlink(missing_ok=True)
        except Exception:
            # If invalidation fails, stop before a later tool/model can make this input stale.
            raise RuntimeError("Could not invalidate stored Desktop model input") from None


def remove(root, request_id):
    path = _path(root)
    if not path.exists():
        return
    with locked_file(str(path)):
        if path.exists():
            with path.open("rb") as handle:
                payload = json.loads(handle.read(_MAX_BYTES + 1))
            if payload["request_id"] == request_id:
                path.unlink()


def forget(root, request_id):
    """After a committed log change, cleanup must not mask its result."""
    try:
        remove(root, request_id)
    except (OSError, ValueError, RuntimeError, KeyError):
        logger.warning("不要になったモデル入力を削除できませんでした。")


def save(room, model, connection_id, messages):
    scope = _CAPTURE.get()
    if not scope or room != scope[1]:
        return
    root, _, request_id, context, user_digest = scope
    try:
        rows = [message_to_dict(message) for message in messages]
        if not rows or any(row["type"] not in _MESSAGE_TYPES for row in rows):
            return
        for row in rows:
            # Keep content blocks, tool messages and provider signatures. Usage
            # and transport metadata describe earlier calls, not model input.
            row["data"].pop("response_metadata", None)
            row["data"].pop("usage_metadata", None)
        payload = json.dumps({
            "version": 1, "request_id": request_id, "context": context,
            "user_digest": user_digest, "model": model, "connection_id": connection_id,
            "messages": rows,
        }, ensure_ascii=False, allow_nan=False)
        if len(payload.encode("utf-8")) <= _MAX_BYTES:
            with locked_file(str(_path(root))) as path:
                _atomic_text_write(str(path), payload, durable=True)
    except Exception:
        logger.warning("Desktopのモデル入力を保存できませんでした。")


def load(root: Path, source: dict | None):
    if not source or source.get("state") not in {"outcome_unknown", "failed", "interrupted"}:
        return None
    reference = source.get("user_reference") or {}
    if not reference.get("digest") or any(source.get(field) for field in (
        "response_entries", "response_references", "agent_reference", "projection_started",
    )):
        return None
    path = _path(root)
    if not path.exists():
        return None
    with locked_file(str(path)):
        if not path.exists():
            return None
        with path.open("rb") as handle:
            raw = handle.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise ValueError("stored model input exceeds limit")
        data = json.loads(raw)
    if (data.get("request_id"), data.get("context"), data.get("user_digest")) != (
        source["request_id"], source["recovery_context"], reference["digest"],
    ):
        return None
    if data.get("version") != 1 or not data["messages"] or any(
        row["type"] not in _MESSAGE_TYPES for row in data["messages"]
    ):
        raise ValueError("invalid stored model input")
    return data["model"], data["connection_id"], messages_from_dict(data["messages"])
