"""LiteのCron設定とAPI応答の正規化。"""
from typing import Any, Mapping


class LiteCloudSetupError(RuntimeError):
    """初回セットアップの安全条件を満たせない場合の例外。"""

    def __init__(self, message: str, *, failure_code: str):
        super().__init__(message)
        self.failure_code = failure_code


def _schedule_values(
    value: Any, *, failure_code: str, allow_strings: bool = False
) -> list[str]:
    """Cloudflareのschedules応答を、重複を除いたCron文字列へ縮退する。"""

    if not isinstance(value, list):
        raise LiteCloudSetupError(
            "CloudflareのCron設定を確認できません。",
            failure_code=failure_code,
        )
    schedules: list[str] = []
    for item in value:
        if isinstance(item, Mapping):
            cron = str(item.get("cron") or "").strip()
        elif allow_strings and isinstance(item, str):
            # 設定ファイルはCron文字列を許可し、API応答ではobjectを要求する。
            cron = item.strip()
        else:
            cron = ""
        if not cron:
            raise LiteCloudSetupError(
                "CloudflareのCron設定に不正な項目があります。",
                failure_code=failure_code,
            )
        if cron not in schedules:
            schedules.append(cron)
    return schedules


def _unique_initial_schedule_config_object(
    pairs: list[tuple[str, Any]],
) -> dict[str, Any]:
    """初回公開の設定で重複キーを拒否し、解釈の揺れを防ぐ。"""

    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_config_key")
        result[key] = value
    return result
