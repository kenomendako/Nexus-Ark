"""Liteの登録先候補と確認フォームの表示。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def build_lite_provider_registration_choices(provider: str) -> list[tuple[str, str]]:
    """旅行用Secretの登録先を、表示名と安全なbinding IDの組で返す。

    登録枠の正本は ``lite_travel`` に置き、古い作業ツリーでも既存の
    ``get_secret_binding_choices`` だけで画面を構築できるよう互換フォールバックを残す。
    Secret値やCloudflareへの照会結果はここへ渡さない。
    """
    from . import lite_travel

    normalized_provider = str(provider or "").strip().lower()
    getter = getattr(lite_travel, "get_provider_registration_choices", None)
    raw_choices = getter(normalized_provider) if callable(getter) else []
    if not raw_choices:
        raw_choices = [
            (binding, binding)
            for binding in lite_travel.get_secret_binding_choices(normalized_provider)
        ]
    choices: list[tuple[str, str]] = []
    for item in raw_choices:
        if not isinstance(item, (tuple, list)) or len(item) < 2:
            continue
        label = str(item[0] or "").strip()
        binding = str(item[1] or "").strip()
        if label and binding and (label, binding) not in choices:
            choices.append((label, binding))
    return choices


def _lite_provider_registration_defaults(provider: str, binding_id: str) -> dict[str, str]:
    """選択した登録先の表示用profile既定値を安全に正規化する。"""
    from . import lite_travel

    normalized_provider = str(provider or "").strip().lower()
    normalized_binding = str(binding_id or "").strip()
    getter = getattr(lite_travel, "get_provider_registration_defaults", None)
    raw_defaults = getter(normalized_provider, normalized_binding) if callable(getter) else {}
    metadata = lite_travel.PROVIDER_SECRET_METADATA.get(normalized_provider, {})
    defaults = raw_defaults if isinstance(raw_defaults, dict) else {}
    return {
        "credential_profile_id": str(
            defaults.get("credential_profile_id") or metadata.get("default_profile_id") or ""
        ).strip(),
        "display_name": str(
            defaults.get("display_name") or metadata.get("display_name") or normalized_binding
        ).strip(),
    }


def handle_lite_travel_secret_registration_provider_change(provider):
    """provider変更時に登録先候補と詳細値を同一セッション内で初期化する。

    既存のprovider変更handlerは6出力のまま維持し、登録先だけを追加の
    ``then`` 配線で更新する。これにより古い画面の戻り値契約を壊さない。
    """
    from . import (
        _lite_provider_registration_defaults,
        build_lite_provider_registration_choices,
        gr,
    )

    choices = build_lite_provider_registration_choices(provider)
    binding_id = choices[0][1] if choices else ""
    defaults = _lite_provider_registration_defaults(provider, binding_id)
    return (
        gr.update(choices=choices, value=binding_id or None),
        gr.update(value=binding_id or None),
        gr.update(value=defaults["credential_profile_id"]),
        gr.update(value=defaults["display_name"]),
        gr.update(value=False),
    )


def handle_lite_travel_secret_registration_target_change(provider, binding_id):
    """通常欄の登録先変更を詳細欄へ反映し、確認を取り直す。"""
    from . import (
        _lite_provider_registration_defaults,
        build_lite_provider_registration_choices,
        gr,
    )

    selected_binding = str(binding_id or "").strip()
    valid_bindings = {
        value for _label, value in build_lite_provider_registration_choices(provider)
    }
    if selected_binding not in valid_bindings:
        # 古いブラウザ値や保存済みcustom profileを、無効な選択のために
        # 新しい既定値へ自動上書きしない。確認だけは取り直す。
        return gr.update(), gr.update(), gr.update(), gr.update(value=False)
    defaults = _lite_provider_registration_defaults(provider, selected_binding)
    return (
        gr.update(value=selected_binding or None),
        gr.update(value=defaults["credential_profile_id"]),
        gr.update(value=defaults["display_name"]),
        gr.update(value=False),
    )
