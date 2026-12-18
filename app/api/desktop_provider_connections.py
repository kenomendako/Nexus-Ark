"""所有者向けの会話接続設定。取得・保存は外部通信を行わない。"""
from urllib.parse import urlsplit
import re

import config_manager
import constants
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision


_BUILTINS = {
    "openai": ("OpenAI Official", "https://api.openai.com/v1", ("OpenAI Official", "OpenAI")),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1", ("OpenRouter",)),
}
_PROFILE_FIELD = "openai_provider_settings"


class ConnectionInputError(ValueError):
    """入力本文を含まない、画面向けの入力エラー。"""


class ConnectionNotFoundError(ValueError):
    """指定されたカスタム接続先が見つからない。"""


def _profiles(config):
    return {row["name"]: row for row in config.get(_PROFILE_FIELD, [])
            if isinstance(row, dict) and isinstance(row.get("name"), str) and row["name"]}


def _url(value):
    if not isinstance(value, str) or not value or len(value) > 2048 or re.search(r"[\s\\]", value):
        return None
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return None
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment or port == 0):
        return None
    return value.rstrip("/")


def _key_registered(value):
    return bool(isinstance(value, str) and value.strip() and not value.startswith("YOUR_API_KEY"))


def _builtin(profiles, kind):
    name, base_url, aliases = _BUILTINS[kind]
    return next((profiles[alias] for alias in aliases if alias in profiles
                 and (not profiles[alias].get("base_url") or _url(profiles[alias]["base_url"]) == base_url)),
                {"name": name, "base_url": base_url})


def snapshot():
    config = read_settings_json(constants.CONFIG_FILE)
    profiles = _profiles(config)
    output = {}
    official = set()
    for kind, (_, url, _) in _BUILTINS.items():
        profile = _builtin(profiles, kind)
        if profiles.get(profile["name"]) is profile:
            official.add(profile["name"])
        output[kind] = {"name": profile["name"], "url": url, "registered": _key_registered(profile.get("api_key"))}
    output["anthropic"] = {"name": "Anthropic", "url": "https://api.anthropic.com",
                           "registered": _key_registered(config.get("anthropic_api_key"))}
    output["custom"] = [
        {"id": name, "name": profile.get("display_name") or name,
         "url": _url(profile.get("base_url")), "registered": _key_registered(profile.get("api_key"))}
        for name, profile in profiles.items() if name not in official
    ]
    return output


def save(payload):
    config = read_settings_json(constants.CONFIG_FILE)
    kind, key = payload.get("provider"), payload.get("value")
    if not isinstance(kind, str) or kind not in {*_BUILTINS, "anthropic", "custom"}:
        raise ConnectionInputError("接続先の種類を確認してください。")
    if key is not None and (not isinstance(key, str) or (key and not re.fullmatch(r"[!-~]{1,4096}", key))
                            or key.startswith("YOUR_API_KEY")):
        raise ConnectionInputError("APIキーの入力を確認してください。")
    if kind != "custom" and not key:
        raise ConnectionInputError("APIキーを入力してください。")
    if kind == "anthropic":
        config_manager.save_anthropic_api_key(key, expected_value_hashes={
            "anthropic_api_key": value_revision(config, "anthropic_api_key"),
        })
        return snapshot()

    profiles = _profiles(config)
    if kind != "custom":
        profile = _builtin(profiles, kind)
        name = profile["name"]
        url = _BUILTINS[kind][1]
        if name in profiles and profiles[name].get("base_url") and _url(profiles[name]["base_url"]) != url:
            raise SettingsConflictError("同名の別の接続先が保存されています。")
        patch = {"name": name, "base_url": url, "api_key": key}
    else:
        label, target = payload.get("name"), payload.get("id")
        url = _url(payload.get("url"))
        if (not isinstance(label, str) or not label.strip() or len(label) > 120
                or any(ord(char) < 32 for char in label) or not url
                or (target is not None and not isinstance(target, str))):
            raise ConnectionInputError("接続先の名前とBase URLを確認してください。")
        label = label.strip()
        reserved = {name for _, _, aliases in _BUILTINS.values() for name in aliases} | {"Anthropic"}
        if target is not None and target not in profiles:
            raise SettingsConflictError("接続先が更新されました。")
        if target is not None and any(profiles[target] is _builtin(profiles, provider) for provider in _BUILTINS):
            raise ConnectionInputError("公式接続先は専用の欄から編集してください。")
        if label != target and (label in reserved or label in profiles or any(
                row.get("display_name") == label for name, row in profiles.items() if name != target)):
            raise SettingsConflictError("この接続先名は既に使われています。")
        name = target or label
        profile = profiles.get(name, {})
        if key is None and _key_registered(profile.get("api_key")) and _url(profile.get("base_url")) != url:
            raise ConnectionInputError("URLを変える場合は、送信先に対応するキーを入力するか「キーを使わない」を選んでください。")
        patch = {"name": name, "display_name": label, "base_url": url}
        if key is not None or not profile:
            patch["api_key"] = key or ""
    config_manager.add_or_update_openai_profile(patch, expected_value_hashes={
        _PROFILE_FIELD: value_revision(config, _PROFILE_FIELD),
    })
    return snapshot()


def delete_custom(profile_id):
    config = read_settings_json(constants.CONFIG_FILE)
    raw_list = config.get(_PROFILE_FIELD, [])
    if not isinstance(raw_list, list):
        raise ValueError("invalid provider catalog")
    profiles = _profiles(config)
    if not isinstance(profile_id, str) or not profile_id.strip() or profile_id not in profiles:
        raise ConnectionNotFoundError("指定されたカスタム接続先が見つかりません。")
    reserved = {alias for _, _, aliases in _BUILTINS.values() for alias in aliases}
    if profile_id in reserved or any(profiles[profile_id] is _builtin(profiles, kind) for kind in _BUILTINS):
        raise ConnectionInputError("公式接続先は削除できません。")

    updated = [
        row for row in raw_list
        if not (isinstance(row, dict) and row.get("name") == profile_id)
    ]
    updates = {_PROFILE_FIELD: updated}
    if config.get("active_openai_profile") == profile_id:
        remaining_names = [row["name"] for row in updated if isinstance(row, dict) and isinstance(row.get("name"), str)]
        updates["active_openai_profile"] = "OpenRouter" if "OpenRouter" in remaining_names else (remaining_names[0] if remaining_names else "OpenRouter")

    res = config_manager.update_config_keys(updates, expected_value_hashes={
        _PROFILE_FIELD: value_revision(config, _PROFILE_FIELD),
    })
    if res is False:
        raise OSError("接続先を削除できませんでした。")
    return snapshot()
