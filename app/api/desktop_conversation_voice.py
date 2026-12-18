"""独自UIのルーム別「会話・音声」設定（CAS版照合）および全期間会話履歴キーワード検索。"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

import config_manager
import room_manager
import utils
from api.chat_history_search import conversation_search_paths, read_conversation_search_log
from api.lite_features import _ensure_main_mutation_allowed
from api.record_notes import RecordNotesError, room_root, within
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision

_THOUGHT_TAG_RE = re.compile(r"\[THOUGHT\].*?\[/THOUGHT\]", re.DOTALL | re.IGNORECASE)
_TIMESTAMP_LINE_RE = re.compile(r"^\s*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}(?::\d{2})?)\s*$")
_LOCAL_TTS_PROVIDERS = frozenset({"aivisspeech", "voicevox", "coeiroink"})

CONVERSATION_VOICE_DEFAULTS: dict[str, Any] = {
    "display_thoughts": True,
    "send_thoughts": False,
    "tts_provider": "gemini",
    "tts_profile_name": "",
    "tts_model": "gemini-3.1-flash-tts-preview",
    "tts_voice": "iapetus",
    "voice_style_prompt": "",
    "tts_voice_speed": 1.0,
    "tts_voice_pitch": 0.0,
    "tts_voice_intonation": 1.0,
    "tts_voice_volume": 1.0,
}

_FLOAT_BOUNDS: dict[str, tuple[float, float]] = {
    "tts_voice_speed": (0.5, 2.0),
    "tts_voice_pitch": (-0.15, 0.15),
    "tts_voice_intonation": (0.0, 2.0),
    "tts_voice_volume": (0.5, 2.0),
}


class ConversationVoiceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    changes: dict[str, Any]


def _choices() -> dict[str, Any]:
    providers = dict(config_manager.TTS_PROVIDERS)
    models_by_provider = {
        key: list(config_manager.get_tts_model_choices(key) or [])
        for key in providers
    }
    voices_by_provider = {
        key: dict(config_manager.get_tts_voice_map(key) or {})
        for key in providers
    }
    profiles = []
    for entry in config_manager.CONFIG_GLOBAL.get("openai_provider_settings", []) or []:
        if isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"].strip():
            profiles.append(entry["name"].strip())
    return {
        "providers": providers,
        "models_by_provider": models_by_provider,
        "voices_by_provider": voices_by_provider,
        "openai_profiles": profiles,
        "local_providers": sorted(_LOCAL_TTS_PROVIDERS),
    }


def _effective_value(overrides: dict[str, Any], effective: dict[str, Any], key: str) -> Any:
    if key == "tts_provider":
        raw = overrides.get("tts_provider") or effective.get("tts_provider") or CONVERSATION_VOICE_DEFAULTS["tts_provider"]
        return config_manager.tts_provider_key_from_display(raw)
    if key == "voice_style_prompt":
        val = overrides.get("voice_style_prompt")
        if val is None:
            val = overrides.get("tts_style_prompt")
        if val is None:
            val = effective.get("voice_style_prompt")
        if val is None:
            val = effective.get("tts_style_prompt")
        return str(val or "")
    if key == "tts_voice":
        val = overrides.get("tts_voice") or overrides.get("voice_id") or effective.get("tts_voice") or effective.get("voice_id")
        return str(val or CONVERSATION_VOICE_DEFAULTS["tts_voice"])
    if key in _FLOAT_BOUNDS:
        raw = overrides.get(key)
        if raw is None:
            raw = effective.get(key)
        try:
            return float(raw) if raw is not None else float(CONVERSATION_VOICE_DEFAULTS[key])
        except (TypeError, ValueError):
            return float(CONVERSATION_VOICE_DEFAULTS[key])
    if key in ("display_thoughts", "send_thoughts"):
        raw = overrides.get(key)
        if raw is None:
            raw = effective.get(key)
        if raw is None:
            return CONVERSATION_VOICE_DEFAULTS[key]
        return bool(raw)
    raw = overrides.get(key)
    if raw is None:
        raw = effective.get(key)
    return str(raw if raw is not None else CONVERSATION_VOICE_DEFAULTS[key])


def _read(room: str) -> tuple[dict[str, Any], dict[str, str]]:
    if room_manager.is_system_room_dir(room):
        raise RecordNotesError("invalid_room", "ルームを確認できません。", 404)
    path = room_root(room)
    config = read_settings_json(within(path, path / "room_config.json"))
    overrides = config.get("override_settings", {})
    if not isinstance(overrides, dict):
        raise ValueError("invalid room settings")
    effective = config_manager.get_effective_settings(room)
    tracked_keys = list(CONVERSATION_VOICE_DEFAULTS.keys()) + ["tts_style_prompt"]
    hashes = {key: value_revision(overrides, key) for key in tracked_keys}
    values = {key: _effective_value(overrides, effective, key) for key in CONVERSATION_VOICE_DEFAULTS}
    revision = hashlib.sha256(json.dumps([room, hashes], sort_keys=True).encode()).hexdigest()
    return {
        "room_id": room,
        "room_name": config.get("room_name") or room,
        "revision": revision,
        "values": values,
        "choices": _choices(),
    }, hashes


def get(room: str) -> dict[str, Any]:
    return _read(room)[0]


def _resolve_gemini_api_key(room: str) -> str:
    effective = config_manager.get_effective_settings(room)
    keys = config_manager.CONFIG_GLOBAL.get("gemini_api_keys")
    if not isinstance(keys, dict) or not keys:
        fallback_keys = getattr(config_manager, "GEMINI_API_KEYS", {})
        keys = fallback_keys if isinstance(fallback_keys, dict) else {}
    preferred_names = [
        effective.get("api_key_name"),
        config_manager.CONFIG_GLOBAL.get("default_gemini_api_key_name"),
        getattr(config_manager, "initial_api_key_name_global", ""),
    ]
    for name in preferred_names:
        if isinstance(name, str) and name.strip():
            candidate = keys.get(name.strip())
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    for value in keys.values():
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def refresh_gemini_tts_models(room: str) -> dict[str, Any]:
    """登録済みGemini APIキーで最新のGemini TTSモデル一覧を明示取得し、キャッシュを保存する。"""
    _read(room)
    api_key = _resolve_gemini_api_key(room)
    if not api_key:
        raise RecordNotesError(
            "gemini_api_key_missing",
            "Gemini APIキーが登録されていません。「設定 → APIキー」で登録してください。",
            422,
        )
    fetched = config_manager.fetch_gemini_tts_models(api_key, catalog_only=True)
    fetched = [m for m in fetched if isinstance(m, str) and m and m != api_key]
    if not fetched:
        raise RecordNotesError(
            "tts_model_catalog_unavailable",
            "Gemini TTSモデル一覧を取得できませんでした。以前の候補を保持しました。",
            503,
        )
    config_manager.save_gemini_tts_models_cache(fetched)
    return {
        "models": list(config_manager.get_tts_model_choices("gemini") or []),
        "fetched_count": len(fetched),
    }


def put(room: str, request: ConversationVoiceUpdate) -> dict[str, Any]:
    try:
        _ensure_main_mutation_allowed(room)
    except ValueError as exc:
        raise RecordNotesError("presence_locked", str(exc), 409) from exc

    changes = request.changes
    if not changes or changes.keys() - CONVERSATION_VOICE_DEFAULTS.keys():
        raise RecordNotesError("conversation_voice_invalid", "変更項目を確認してください。", 422)

    normalized: dict[str, Any] = {}
    for key, value in changes.items():
        if key in ("display_thoughts", "send_thoughts"):
            if type(value) is not bool:
                raise RecordNotesError("conversation_voice_invalid", "真偽値の設定を確認してください。", 422)
            normalized[key] = value
        elif key == "tts_provider":
            if not isinstance(value, str) or value not in config_manager.TTS_PROVIDERS:
                raise RecordNotesError("conversation_voice_invalid", "音声プロバイダーを確認してください。", 422)
            normalized[key] = value
        elif key in _FLOAT_BOUNDS:
            if type(value) not in (int, float) or isinstance(value, bool):
                raise RecordNotesError("conversation_voice_invalid", "音響パラメータの数値を確認してください。", 422)
            low, high = _FLOAT_BOUNDS[key]
            fval = float(value)
            if not (low <= fval <= high):
                raise RecordNotesError("conversation_voice_invalid", "音響パラメータの範囲を確認してください。", 422)
            normalized[key] = round(fval, 4)
        elif key == "voice_style_prompt":
            if not isinstance(value, str) or len(value) > 2000:
                raise RecordNotesError("conversation_voice_invalid", "音声スタイル指示は2000文字以内で入力してください。", 422)
            normalized[key] = value
            normalized["tts_style_prompt"] = value
        else:
            if not isinstance(value, str) or len(value) > 500:
                raise RecordNotesError("conversation_voice_invalid", "設定値を確認してください。", 422)
            normalized[key] = value.strip()

    if normalized.get("display_thoughts") is False and "send_thoughts" not in normalized:
        normalized["send_thoughts"] = False

    snapshot, hashes = _read(room)
    if request.revision != snapshot["revision"]:
        raise SettingsConflictError("conversation voice settings changed")

    # プロバイダ別キャッシュも旧本体と整合するように同期する
    path = room_root(room)
    config = read_settings_json(within(path, path / "room_config.json"))
    overrides = config.get("override_settings", {})
    provider_cache = dict(overrides.get("tts_provider_settings") or {}) if isinstance(overrides.get("tts_provider_settings"), dict) else {}
    target_provider = normalized.get("tts_provider") or snapshot["values"]["tts_provider"]
    tts_keys = {
        "tts_provider", "tts_profile_name", "tts_model", "tts_voice",
        "voice_style_prompt", "tts_style_prompt",
        "tts_voice_speed", "tts_voice_pitch", "tts_voice_intonation", "tts_voice_volume",
    }
    if normalized.keys() & tts_keys:
        merged = {**snapshot["values"], **normalized}
        entry = dict(provider_cache.get(target_provider) or {}) if isinstance(provider_cache.get(target_provider), dict) else {}
        for field in (
            "tts_profile_name", "tts_model", "tts_voice", "voice_style_prompt",
            "tts_voice_speed", "tts_voice_pitch", "tts_voice_intonation", "tts_voice_volume",
        ):
            entry[field] = merged[field]
        entry["tts_style_prompt"] = merged["voice_style_prompt"]
        provider_cache[target_provider] = entry
        normalized["tts_provider_settings"] = provider_cache

    if room_manager.update_room_config(room, {"override_settings": normalized}, expected_value_hashes=hashes) is False:
        raise ValueError("room settings were not saved")
    return get(room)


def _strip_thoughts(text: str) -> str:
    return _THOUGHT_TAG_RE.sub("", text or "").strip()


def _extract_timestamp(content: str) -> tuple[str, str]:
    lines = (content or "").splitlines()
    for idx in range(len(lines) - 1, -1, -1):
        match = _TIMESTAMP_LINE_RE.match(lines[idx])
        if match:
            body = "\n".join(lines[:idx] + lines[idx + 1:]).strip()
            return match.group(1), body
    return "", (content or "").strip()


def _build_excerpt(text: str, needle: str, radius: int = 70) -> str:
    single = re.sub(r"\s+", " ", text).strip()
    pos = single.lower().find(needle.lower())
    if pos < 0:
        return single[: radius * 2]
    start = max(0, pos - radius)
    end = min(len(single), pos + len(needle) + radius)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(single) else ""
    return f"{prefix}{single[start:end]}{suffix}"


def search_history(room: str, query: str, limit: int = 30) -> dict[str, Any]:
    if room_manager.is_system_room_dir(room):
        raise RecordNotesError("invalid_room", "ルームを確認できません。", 404)
    q = (query or "").strip()
    if not q or len(q) > 200:
        raise RecordNotesError("invalid_query", "検索キーワードは1〜200文字で入力してください。", 422)
    capped_limit = max(1, min(int(limit or 30), 100))
    root = room_root(room)
    current_paths, _ = conversation_search_paths(root)
    q_lower = q.lower()
    matches: list[dict[str, Any]] = []
    total_matches = 0

    for path in reversed(current_paths):
        month = path.stem
        try:
            raw = read_conversation_search_log(root, path)
        except OSError:
            continue
        rows = utils._parse_chat_log_content(raw, str(path))
        for row in reversed(rows):
            role = str(row.get("role") or "").lower()
            if role not in ("user", "agent"):
                continue
            cleaned = _strip_thoughts(str(row.get("content") or ""))
            timestamp, body = _extract_timestamp(cleaned)
            if not body or q_lower not in body.lower():
                continue
            total_matches += 1
            if len(matches) < capped_limit:
                matches.append({
                    "month": month,
                    "role": role,
                    "speaker": str(row.get("responder") or role),
                    "timestamp": timestamp,
                    "excerpt": _build_excerpt(body, q),
                })

    return {
        "room_id": room,
        "query": q,
        "total_matches": total_matches,
        "truncated": total_matches > len(matches),
        "matches": matches,
    }
