"""明示されたモデル名と上書き設定から委任上限を判定する。"""
import logging
import re


# 委任実行モデルを「規模/速度」で3分類し、ReActループの上限を寄せるための limit profile。
# RSS上限は本体プロセスのメモリ（モデル非依存）なのでここでは扱わない。
DELEGATION_LIMIT_PROFILES = {
    "local": {"max_turns": 14, "timeout_seconds": 900},        # ローカルサーバは1呼び出しが遅め・能力依存。ターンは控えめ、待ち時間は長め。
    "cloud_light": {"max_turns": 20, "timeout_seconds": 600},  # flash/mini/haiku 等。高速・安価なので反復は多めに許容、待ちは標準。
    "cloud_heavy": {"max_turns": 16, "timeout_seconds": 1200}, # pro/opus/gpt-4級。少ない反復で済むが1呼び出しが遅いので待ちは長め。
}
# 「軽量クラウドモデル」と判定するモデル名トークン（区切りで分割した完全一致）。
# 部分一致にすると "gemini" 内の "mini" 等を誤検出するため、トークン単位で判定する。
# Gemma系はクラウド提供の26B/31B級が低速なため、"gemma" トークンだけでは軽量判定しない。
# 小型Gemma（4b/9b等）はサイズトークン正規表現で拾う。
_DELEGATION_LIGHT_MODEL_TOKENS = {
    "flash", "mini", "haiku", "lite", "nano", "small", "tiny", "air",
}
# 小規模パラメータ（概ね9B以下）を示す "8b" 等のサイズトークン。
_DELEGATION_LIGHT_SIZE_RE = re.compile(r"^[1-9]b$")


def _delegation_limit_profile_override(
    model_name: str | None, overrides: dict | None, *,
    profiles=DELEGATION_LIMIT_PROFILES, logger=logging.getLogger(__name__),
) -> str:
    name = str(model_name or "").strip().lower()
    if not name:
        return ""
    if not isinstance(overrides, dict):
        return ""
    normalized_overrides = {str(key or "").strip().lower(): value for key, value in overrides.items()}
    raw_profile = normalized_overrides.get(name)
    if raw_profile is None:
        return ""
    limit_profile = str(raw_profile or "").strip().lower()
    if limit_profile in profiles:
        return limit_profile
    logger.warning(
        "invalid delegation limit_profile override for model %s: %r",
        name,
        raw_profile,
    )
    return ""


def _classify_delegation_limit_profile(
    provider_cat: str | None,
    model_name: str | None,
    overrides: dict | None = None,
    *, resolve_override=_delegation_limit_profile_override,
    light_tokens=_DELEGATION_LIGHT_MODEL_TOKENS, light_size_re=_DELEGATION_LIGHT_SIZE_RE,
) -> str:
    """委任実行モデルを local / cloud_light / cloud_heavy に分類する。"""
    override = resolve_override(model_name, overrides)
    if override:
        return override
    cat = str(provider_cat or "").strip().lower()
    if cat == "local":
        return "local"
    name = str(model_name or "").strip().lower()
    tokens = [tok for tok in re.split(r"[^a-z0-9]+", name) if tok]
    for tok in tokens:
        if tok in light_tokens or light_size_re.match(tok):
            return "cloud_light"
    return "cloud_heavy"


def derive_delegation_limits(
    provider_cat: str | None, model_name: str | None, overrides: dict | None = None,
    *, classify=_classify_delegation_limit_profile, profiles=DELEGATION_LIMIT_PROFILES,
) -> dict:
    """委任実行モデルから推奨上限（max_turns / timeout_seconds）と limit profile を返す。"""
    limit_profile = classify(provider_cat, model_name, overrides)
    profile = profiles.get(limit_profile, profiles["cloud_light"])
    return {
        "limit_profile": limit_profile,
        "max_turns": int(profile["max_turns"]),
        "timeout_seconds": int(profile["timeout_seconds"]),
    }
