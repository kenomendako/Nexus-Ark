"""TTSの音声一覧と委任モデルのプロファイル設定を解釈する。"""
from typing import Any, Dict, Tuple


def _parse_tts_voice_response(data: Any) -> Dict[str, str]:
    if isinstance(data, dict):
        raw_voices = data.get("voices") or data.get("data") or data.get("items") or []
    elif isinstance(data, list):
        raw_voices = data
    else:
        raw_voices = []

    voices = {}
    for item in raw_voices:
        if isinstance(item, str):
            voices[item] = item
            continue
        if not isinstance(item, dict):
            continue
        voice_id = item.get("voice_id") or item.get("id") or item.get("name")
        if not voice_id:
            continue
        label = item.get("name") or item.get("display_name") or item.get("label") or voice_id
        voices[str(voice_id)] = str(label)
    return voices


def _normalize_delegation_model_settings(settings: dict, *, defaults, provider_cats, room_scope: bool = False) -> Tuple[str, str, str] | None:
    if not isinstance(settings, dict):
        return None
    provider_cat = str(settings.get("deleg_exec_provider_cat") or "").strip()
    if room_scope and provider_cat in {"", "default"}:
        return None
    if not room_scope and provider_cat in {"", "default"}:
        return None
    if provider_cat == "claude_subscription":
        # [SEALED] Claude SDK経路は封印中。直接指定は委任モデル解決から除外する。ADR: docs/decisions/010_claude_sdk_path_sealed_not_deleted.md
        return None
    if provider_cat not in provider_cats:
        return None
    model_name = str(settings.get("deleg_exec_model") or "").strip()
    if not model_name:
        return None
    profile_name = str(settings.get("deleg_exec_openai_profile") or defaults.get("active_openai_profile", "OpenRouter") or "").strip()
    return (provider_cat, model_name, profile_name)


def _normalize_delegation_model_tier(value: Any, *, tier_names) -> str:
    model_tier = str(value or "").strip().lower()
    return model_tier if model_tier in tier_names else ""


def _normalize_delegation_model_tier_settings(settings: dict, tier_name: str, *, defaults, provider_cats) -> Tuple[str, str, str] | None:
    if not isinstance(settings, dict):
        return None
    tiers = settings.get("model_tiers") or {}
    if not isinstance(tiers, dict):
        return None
    model_tier_config = tiers.get(tier_name) or {}
    if not isinstance(model_tier_config, dict):
        return None
    provider_cat = str(model_tier_config.get("provider_cat") or "").strip()
    if provider_cat == "claude_subscription":
        # [SEALED] Claude SDK経路は封印中。model tier 設定でも委任モデル解決から除外する。ADR: docs/decisions/010_claude_sdk_path_sealed_not_deleted.md
        return None
    if provider_cat not in provider_cats:
        return None
    model_name = str(model_tier_config.get("model") or "").strip()
    if not model_name:
        return None
    profile_name = str(
        model_tier_config.get("openai_profile")
        or model_tier_config.get("profile")
        or defaults.get("active_openai_profile", "OpenRouter")
        or ""
    ).strip()
    return (provider_cat, model_name, profile_name)


def _resolve_delegation_model_tier_from_settings(
    settings: dict,
    *,
    normalize_tier, tier_settings,
    model_hint: str = "",
    task_kind: str = "",
) -> Tuple[str, str, str] | None:
    if not isinstance(settings, dict):
        return None
    hinted_tier = normalize_tier(model_hint)
    if hinted_tier:
        return tier_settings(settings, hinted_tier)

    normalized_task_kind = str(task_kind or "").strip().lower()
    task_model_tiers = settings.get("task_model_tiers") or {}
    if normalized_task_kind and isinstance(task_model_tiers, dict):
        task_tier = normalize_tier(task_model_tiers.get(normalized_task_kind))
        if task_tier:
            return tier_settings(settings, task_tier)
    return None
