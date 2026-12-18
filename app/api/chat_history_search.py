"""会話検索と文脈読取で、改訂前の会話コピーを参照しない。"""
import re
from pathlib import Path

import constants
import utils
from api.chat_execution_log import has_history_mutations

_MONTHLY_LOG = re.compile(r"\d{4}-\d{2}\.txt")


def conversation_search_paths(root: Path, *, check_file=None) -> tuple[list[Path], list[Path]]:
    """現行ログ、利用できる旧アーカイブ・取込元の順に返す。"""
    logs = root / constants.LOGS_DIR_NAME
    current = sorted(path for path in logs.glob("*.txt") if _MONTHLY_LOG.fullmatch(path.name))
    if not current and (logs / "log.txt").is_file():
        current = [logs / "log.txt"]
    legacy = root / "log.txt"
    if not current and legacy.is_file():
        current = [legacy]
    # 改訂前の複製と現行発言を対応付けられないため、会話の正本だけを使う。
    mutated = has_history_mutations(root) if check_file is None else has_history_mutations(root, check_file=check_file)
    if mutated:
        return current, []
    copies = [legacy] if legacy.is_file() and legacy not in current else []
    for directory in ("log_archives", "log_import_source"):
        copies.extend(sorted((root / directory).glob("*.txt")))
    return current, copies


def read_conversation_search_log(root: Path, path: Path) -> str:
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("検索対象がルーム外を指しています。")
    content = path.read_text(encoding="utf-8")
    if "<!-- nexus-ark-chat-receipt:" not in content:
        return content
    rows = utils._parse_chat_log_content(content, str(path))
    return "\n\n".join(f"## {row['role']}:{row['responder']}\n{row['content']}" for row in rows)
