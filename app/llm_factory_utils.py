"""SDKに依存しないモデル判定と生成パラメータ変換。"""

from typing import Any
from urllib.parse import urlsplit


def _anthropic_model_deprecates_temperature(model_name: str) -> bool:
    """Claude 4系以降はtemperature指定が400になるモデルがあるため送信しない。"""
    normalized = (model_name or "").lower()
    if not normalized.startswith("claude"):
        return False
    return "claude-3" not in normalized


def build_anthropic_client_kwargs(
    model_name: str,
    api_key: str,
    temperature: float,
    max_retries: int = 0,
    max_tokens: int = 4096,
    streaming: bool = True,
    model_kwargs: dict[str, Any] | None = None,
    effort: str | None = None,
    thinking: dict[str, Any] | None = None,
    *, omit_sampling: bool,
) -> dict[str, Any]:
    kwargs = {
        "model_name": model_name,
        "anthropic_api_key": api_key,
        "max_tokens": max_tokens,
        "max_retries": max_retries,
        "streaming": streaming,
        "model_kwargs": model_kwargs or {},
    }
    if not omit_sampling:
        kwargs["temperature"] = temperature
    if effort:
        kwargs["effort"] = effort
    if thinking:
        kwargs["thinking"] = thinking
    return kwargs


def _is_openai_official_base_url(base_url: str | None) -> bool:
    try:
        value = (base_url or "").strip()
        parsed = urlsplit(value if "://" in value else f"//{value}")
        return (parsed.hostname or "").lower() == "api.openai.com"
    except ValueError:
        return False


def uses_default_sampling(model_name: str, official: bool) -> bool:
    normalized = (model_name or "").lower()
    if not official:
        return False
    if normalized.startswith("gpt-5"):
        return True
    return normalized in {"o3", "o3-mini", "o4-mini"} or normalized.startswith(("o3-", "o4-mini-"))


def build_chat_openai_kwargs(
    base_url: str,
    api_key: str,
    model_name: str,
    temperature: float,
    top_p: float,
    max_tokens: Any = None,
    max_retries: int = 0,
    streaming: bool = True,
    model_kwargs: dict[str, Any] | None = None,
    reasoning_effort: str | None = None,
    extra_body: dict[str, Any] | None = None,
    *, omit_sampling: bool,
) -> dict[str, Any]:
    kwargs = {
        "base_url": base_url,
        "api_key": api_key,
        "model": model_name,
        "max_tokens": max_tokens,
        "max_retries": max_retries,
        "streaming": streaming,
    }
    if model_kwargs is not None:
        kwargs["model_kwargs"] = model_kwargs
    if reasoning_effort:
        kwargs["reasoning_effort"] = reasoning_effort
    if extra_body:
        kwargs["extra_body"] = extra_body

    if not omit_sampling:
        kwargs["temperature"] = temperature
        kwargs["top_p"] = top_p
    return kwargs


def _apply_gemini_response_reasoning(
    generation_config: dict[str, Any] | None,
    preference: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Gemini既存thinking_levelへ主応答設定を橋渡しする。

    Noneは未登録を表し、既存UIのthinking_levelを保つ。defaultは明示的な
    provider既定値なので、gemini_api側でthinkingConfigを省略するsentinelへ
    変換する。
    """

    if preference is None:
        return generation_config
    result = dict(generation_config or {})
    effort = preference.get("effort", "default")
    result["_response_reasoning_effort"] = effort
    if effort != "default":
        result["thinking_level"] = effort
    return result
