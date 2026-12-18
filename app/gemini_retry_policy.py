"""Gemini Developer APIの通常会話と再生成で共有する再試行方針。"""

from collections.abc import Mapping
from typing import Any

MAX_RETRIES = 10
UNAVAILABLE_RETRIES = 3
PAID_QUOTA_RETRIES = 3


def unavailable_delay(retries_used: int, limit: int = UNAVAILABLE_RETRIES) -> int | None:
    if retries_used < limit:
        return (retries_used + 1) * 2
    return None


def paid_quota_delay(retries_used: int) -> int | None:
    if retries_used < PAID_QUOTA_RETRIES:
        return (retries_used + 1) * 5
    return None


def rotation_enabled(settings: Mapping[str, Any], common: Mapping[str, Any]) -> bool:
    override = settings.get("enable_api_key_rotation")
    if override is None:
        return bool(common.get("enable_api_key_rotation", True))
    return bool(override)


def rotation_delay(retries_used: int) -> float:
    return 1.0 + retries_used * 0.5


def classify_quota_limit(err_str: str) -> str:
    """Gemini 429の制限種別を、可能な範囲でRPD/RPM/TPMへ分類する。"""
    text = (err_str or "").upper()
    if (
        "PERDAY" in text
        or "DAILY" in text
        or "GENERATEREQUESTSPERDAY" in text
        or "REQUESTS_PER_DAY" in text
    ):
        return "RPD"
    if (
        "TOKEN" in text
        or "INPUT_TOKEN_COUNT" in text
        or "TOKENS_PER" in text
        or "GENERATECONTENTINPUTTOKENS" in text
    ):
        return "TPM"
    if (
        "PERMINUTE" in text
        or "PER_MINUTE" in text
        or "REQUESTSPERMINUTE" in text
        or "GENERATEREQUESTSPERMINUTE" in text
    ):
        return "RPM"
    return "RPM"
