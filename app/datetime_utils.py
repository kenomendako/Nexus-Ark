"""保存済みの日時を読むための共通処理。"""

import datetime


def parse_iso_datetime(value: object) -> datetime.datetime | None:
    """保存時のタイムゾーンを維持し、空値や変換不能な値には None を返す。"""
    if not value:
        return None
    try:
        return datetime.datetime.fromisoformat(str(value))
    except Exception:
        return None
