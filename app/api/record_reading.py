"""保存済み記録の純読取と表示用の文字列制限。managerを初期化しない。"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re

from api.record_notes import RecordNotesError, within
from file_lock_utils import get_file_lock

MAX_READ_BYTES = 8 * 1024 * 1024
MAX_TEXT_CHARS = 100_000


def _reject_constant(value):
    raise ValueError(value)


def string(value):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise RecordNotesError("record_shape_invalid", "記録の形式を確認できません。空として扱わず保留します。")
    return value


def number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return str(value)
    return ""


def date_text(value):
    if not isinstance(value, str) or len(value) > 40:
        return ""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.date().isoformat() if len(value) == 10 else parsed.isoformat(sep=" ")
    except ValueError:
        return ""


def entries(value, key=None):
    if key is not None:
        if value is None:
            return []
        if not isinstance(value, dict):
            raise RecordNotesError("record_shape_invalid", "記録の形式を確認できません。")
        value = value.get(key, [])
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise RecordNotesError("record_shape_invalid", "記録の一覧を確認できません。")
    return value


def entry(title, fields):
    return {"title": string(title), "fields": [(label, value) for label, value in fields if value is not None and value != ""]}


class RecordReader:
    def __init__(self, root):
        self.root = Path(root)
        self.size = 0
        self.updated_at = None
        self.notices = []
        self.has_more = False

    def path(self, relative):
        return within(self.root, self.root / relative)

    def paths(self, relative, pattern):
        folder = self.path(relative)
        if not folder.exists():
            return []
        if not folder.is_dir():
            raise RecordNotesError("record_shape_invalid", "記録の保存先を確認できません。")
        return [within(self.root, path).relative_to(self.root).as_posix() for path in sorted(folder.glob(pattern))]

    def text(self, relative):
        path = self.path(relative)
        if not path.exists():
            return None
        try:
            with get_file_lock(path.as_posix()):
                with path.open("rb") as handle:
                    raw = handle.read(MAX_READ_BYTES - self.size + 1)
                stat = path.stat()
            self.size += len(raw)
            if self.size > MAX_READ_BYTES:
                raise RecordNotesError("record_read_limit", "記録が読取上限を超えました。空として扱わず保留します。")
            stamp = datetime.fromtimestamp(stat.st_mtime, timezone.utc)
            self.updated_at = max(self.updated_at, stamp) if self.updated_at else stamp
            return raw.decode("utf-8")
        except RecordNotesError:
            raise
        except (OSError, UnicodeError) as exc:
            raise RecordNotesError("record_read_failed", "記録を取得できません。空として扱わず保留します。") from exc

    def json(self, relative):
        raw = self.text(relative)
        if raw is None:
            return None
        try:
            value = json.loads(raw, parse_constant=_reject_constant)
            if value is None:
                raise ValueError("null record")
            return value
        except (ValueError, TypeError) as exc:
            raise RecordNotesError("record_json_invalid", "記録のJSONを確認できません。修復せず保留します。") from exc

    def json_lines(self, relative):
        raw = self.text(relative)
        if raw is None:
            return []
        try:
            values = [json.loads(line, parse_constant=_reject_constant) for line in raw.splitlines() if line.strip()]
            return entries(values)
        except (ValueError, TypeError) as exc:
            raise RecordNotesError("record_jsonl_invalid", "未完了または破損したアクション記録があります。結果を確認できないため保留します。") from exc


def display_text(value):
    """許可された本文にも、典型的な認証情報やdebug輸送を残さない。"""
    text = string(value)
    text = re.sub(r"-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|\Z)", "[秘密鍵非表示]", text, flags=re.S)
    text = re.sub(r"<!--.*?(?:-->|\Z)", "", text, flags=re.S)
    text = re.sub(r"(?:\[RAW_RESULT\b|Traceback \(most recent call last\):).*", "[内部情報非表示]", text, flags=re.S | re.I)
    text = re.sub(r"(?im)^.*\b[A-Z0-9_]*(?:api[_ -]?key|access[_ -]?token|auth[_ -]?token|password|passwd|secret|authorization|token|パスワード|秘密鍵)[A-Z0-9_]*\b[\"']?\s*[:=：].*$", "[認証情報非表示]", text)
    text = re.sub(r"(?im)^.*\b(?:debug|exception|stacktrace|stderr|stdout|headers|cookies|environment|raw_result)\b[\"']?\s*[:=：].*$", "[内部情報非表示]", text)
    text = re.sub(r"<thinking\b[^>]*>.*?(?:</thinking>|\Z)|\[THOUGHTS?\].*?(?:\[/THOUGHTS?\]|\Z)", "[内部情報非表示]", text, flags=re.S | re.I)
    text = re.sub(r"(?ims)^#{1,6}\s*(?:debug|internal|raw_result)\b.*", "[内部情報非表示]", text)
    text = re.sub(r"(?i)(?:Bearer\s+\S+|https?://[^\s<>]+|[A-Z]:[\\/][^\s<>]+|/(?:home|mnt|Users|tmp|var|etc)/[^\s<>]+)", "[接続情報非表示]", text)
    text = re.sub(r"(?:sk-[A-Za-z0-9_-]{12,}|AIza[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9_]{16,}|xox[baprs]-[A-Za-z0-9-]+|AKIA[A-Z0-9]{16}|[A-Za-z0-9_+/=-]{40,})", "[識別情報非表示]", text)
    if len(text) > MAX_TEXT_CHARS:
        return text[:MAX_TEXT_CHARS] + "\n[長文のため残りを省略]"
    return text
