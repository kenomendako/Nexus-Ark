"""正式受領・改訂ログを旧破壊的writerから保全する境界。新しい正本は持たない。"""
from __future__ import annotations

from pathlib import Path
import re
import constants
from file_lock_utils import get_file_lock

RESTORE_INDEX_MARKER = "chat_restore_pending"

# 通常本文で単に語句を言及したものは対象外。予約footer行は破損時も保全する。
_RECEIPT_LINE = re.compile(r'(?:^|[\r\n])<!-- nexus-ark-chat-receipt:v(?:1|2):', re.MULTILINE)
MESSAGE = (
    'この会話には正式な送信受領・変更記録があるため、この画面の一括編集・削除・巻き戻しでは'
    '記録を保てません。操作を実行せず保留しました。通常の会話・末尾への追記は利用できます。単発削除と最新通常返答の再生成は、'
    '正式記録に対応した独自UIの発言メニューを利用してください。バックアップ復元は独自UIの「設定 → データ・システム」を利用してください。RAW保存は'
    '対応する経路が整うまで保留してください。'
)


class LegacyChatWriteBlocked(ValueError):
    code = 'legacy_chat_write_blocked'
    status_code = 409


def assert_text_rewrite_allowed(content: str, replacement: str | None = None) -> None:
    """実書込みと同じfile lock内で、現在内容と置換元を確認する（I/Oなし）。"""
    if _RECEIPT_LINE.search(content) or replacement is not None and _RECEIPT_LINE.search(replacement):
        raise LegacyChatWriteBlocked(MESSAGE)


def assert_file_rewrite_allowed(path: str | Path) -> None:
    """早期preflight。破損/読取不能の対象を空とみなさず保留する。"""
    path = Path(path)
    if not path.exists():
        return
    try:
        with get_file_lock(path.as_posix()):
            with path.open('r', encoding='utf-8', newline='') as handle:
                for line in handle:
                    assert_text_rewrite_allowed(line)
    except LegacyChatWriteBlocked:
        raise
    except (OSError, UnicodeError) as exc:
        raise LegacyChatWriteBlocked('会話の記録を確認できないため、旧形式の書換えを保留しました。再読込して確認してください。') from exc


def assert_room_rewrite_allowed(room_dir: str | Path) -> None:
    """UI/旧APIの副作用前に使用。異なるfile lockは一つずつ解放する。"""
    root = Path(room_dir)
    # 月次と旧rootログを共に確認。通常追記はこのガードを呼ばない。
    paths = sorted((root / constants.LOGS_DIR_NAME).glob('*.txt'))
    paths += [root / name for name in ('log.txt', 'chat_log.txt') if (root / name).exists()]
    for path in paths:
        assert_file_rewrite_allowed(path)


def assert_messages_rewrite_allowed(messages) -> None:
    for message in messages:
        for key in ('content', '_receipt_content'):
            value = message.get(key)
            if isinstance(value, str):
                assert_text_rewrite_allowed(value)


def restore_legacy_log(backup_path, target_path, *, before_replace=None, only_if_empty=False) -> bool:
    """backupを先に読み、対象の同一lock内で再検査してから置換する。"""
    return replace_log_from_backup(
        backup_path, target_path, before_replace=lambda _current, _replacement: before_replace() if before_replace else None,
        validate=assert_text_rewrite_allowed, only_if_empty=only_if_empty,
    )


def replace_log_from_backup(backup_path, target_path, *, before_replace, validate, only_if_empty=False):
    """復元元を読み、同一のログロック内で確認・保全・原子的な置換を行う。"""
    from file_lock_utils import _atomic_text_write

    source, target = Path(backup_path), Path(target_path)
    replacement = source.read_bytes().decode("utf-8")
    if validate is not None:
        validate("", replacement)
    target.parent.mkdir(parents=True, exist_ok=True)
    with get_file_lock(target.as_posix()):
        current = target.read_bytes().decode("utf-8") if target.exists() else ""
        if validate is not None:
            validate(current, replacement)
        if only_if_empty and current:
            return False
        before_replace(current, replacement)
        _atomic_text_write(target, replacement, newline="", durable=True)
    return True
