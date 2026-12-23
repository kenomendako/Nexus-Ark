"""Liteの保存済み接続先とモデルの選択表示。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def build_lite_ai_connection_choices(current_profile_id: str = "") -> list[tuple[str, str]]:
    """Secret値や外部照会なしで、Liteへ登録済みのAI接続候補を返す。"""
    from . import _LITE_PROVIDER_LABELS, lite_travel

    settings = lite_travel.get_settings()
    current = str(current_profile_id or settings.get("credential_profile_id") or "").strip()
    choices: list[tuple[str, str]] = []
    for item in settings.get("registered_provider_profiles") or []:
        if not isinstance(item, dict):
            continue
        profile_id = str(item.get("credential_profile_id") or "").strip()
        provider = str(item.get("provider") or "").strip().lower()
        if not profile_id or provider not in _LITE_PROVIDER_LABELS:
            continue
        display = str(item.get("display_name") or profile_id).strip()
        choices.append((f"{display}（{_LITE_PROVIDER_LABELS[provider]}）", profile_id))
    if current and all(value != current for _label, value in choices):
        provider = lite_travel.infer_provider_from_profile_id(current)
        provider_label = _LITE_PROVIDER_LABELS.get(provider, "接続先不明")
        choices.insert(0, (f"現在の設定（要確認）: {provider_label} / {current}", current))
    return choices


def _lite_models_for_provider(provider: str) -> list[str]:
    """本体の保存済み一覧だけから、provider別モデル候補を返す。"""
    from . import config_manager, urlsplit

    models: list[str] = []

    def append_model(value) -> None:
        model = str(value or "").strip().removeprefix("⭐ ").strip()
        if model and model not in models:
            models.append(model)

    if provider == "gemini":
        for model in config_manager.AVAILABLE_MODELS_GLOBAL or []:
            append_model(model)
    elif provider in {"openai", "openrouter"}:
        expected_host = "api.openai.com" if provider == "openai" else "openrouter.ai"
        for profile in config_manager.get_openai_settings_list():
            if not isinstance(profile, dict):
                continue
            try:
                host = urlsplit(str(profile.get("base_url") or "")).hostname
            except ValueError:
                host = None
            if host != expected_host:
                continue
            append_model(profile.get("default_model"))
            for model in profile.get("available_models") or []:
                append_model(model)
    elif provider == "anthropic":
        append_model(config_manager.CONFIG_GLOBAL.get("anthropic_default_model"))
    elif provider == "xai":
        append_model(config_manager.CONFIG_GLOBAL.get("xai_default_model"))
    return models


def build_lite_travel_model_choices(
    credential_profile_id: str,
    current_model: str = "",
) -> list[tuple[str, str]]:
    """選択中のAI接続に対応するモデルだけを、現在値を失わず返す。"""
    from . import _lite_models_for_provider, lite_travel

    provider = lite_travel.infer_provider_from_profile_id(credential_profile_id)
    models = _lite_models_for_provider(provider)
    choices = [(model, model) for model in models]
    current = str(current_model or "").strip().removeprefix("⭐ ").strip()
    is_initial_candidate = not current
    # Liteの初回利用時だけは本体全体の既定モデルを流用せず、Lite専用の
    # 候補を表示する。保存済みの明示値は上書きしない。
    if not current:
        current = lite_travel.get_lite_initial_model_candidate(provider)
    if current and current not in models:
        choices.insert(0, (f"現在の設定（要確認）: {current}", current))
    elif is_initial_candidate and current:
        # 接続先を変えた時の初期選択はchoices[0]を使う。取得済み一覧に
        # 候補が含まれる場合も、古いモデルの並び順へ引き戻されないようにする。
        choices = [(current, current), *[item for item in choices if item[1] != current]]
    return choices


def handle_lite_ai_connection_change(credential_profile_id, current_model):
    from . import _LITE_PROVIDER_LABELS, build_lite_travel_model_choices, gr, lite_travel

    settings = lite_travel.get_settings()
    saved_profile = str(settings.get("credential_profile_id") or "")
    preserved_model = str(current_model or "") if credential_profile_id == saved_profile else ""
    choices = build_lite_travel_model_choices(credential_profile_id, preserved_model)
    value = preserved_model or (choices[0][1] if choices else None)
    provider = lite_travel.infer_provider_from_profile_id(credential_profile_id)
    status = (
        f"{_LITE_PROVIDER_LABELS.get(provider, 'AIサービス')}の候補から選ぶか、モデル名を直接入力できます。"
        "初回や接続先を選び直した直後は、下の「最新のモデル一覧を取得」を押すと"
        "このキーで利用できる最新候補を確認できます。"
        if provider
        else "この接続の種類を確認できません。AIサービス／接続を選び直してください。"
    )
    return gr.update(choices=choices, value=value), status


def handle_lite_ai_connection_change_with_fetch_state(credential_profile_id, current_model):
    """接続先変更時の候補更新に、古いモデル取得を捨てるための状態を添える。"""
    from . import gr, handle_lite_ai_connection_change

    model_update, status = handle_lite_ai_connection_change(credential_profile_id, current_model)
    return (
        model_update,
        f"⏳ このキーのモデル一覧を取得中…  \n{status}",
        gr.update(value=str(credential_profile_id or "").strip()),
    )


def handle_lite_model_fetch_profile_state(credential_profile_id):
    """登録完了後のモデル取得対象を、登録された接続先へ同期する。"""
    from . import gr

    return gr.update(value=str(credential_profile_id or "").strip())


def handle_lite_custom_model_toggle(enabled, current_model):
    from . import gr

    return gr.update(visible=bool(enabled), value=str(current_model or "") if enabled else "")
