"""認証モジュールを先読みせずに Gemini の接続先を判定する。"""

from collections.abc import Callable
from typing import Any


def is_vertex_connection(connection: Any, load_module: Callable[[], Any]) -> bool:
    if not connection:
        return False
    # 認証モジュール自体の読込失敗は呼び出し元へ伝える。
    module = load_module()
    if module is not None:
        try:
            return bool(module.is_vertex(connection=connection))
        except (AttributeError, TypeError, ValueError):
            pass
    return (
        isinstance(connection, dict)
        and str(connection.get("backend", "")).strip().lower() == "vertex"
    )
