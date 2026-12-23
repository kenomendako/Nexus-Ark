"""画像生成のモデル・プロファイル選択表示。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def update_user_gen_model_choices(provider, profile_name):
    """プロバイダ変更時にモデルリストを更新する"""
    from . import (
        config_manager,
        gr,
        handle_user_gen_profile_change,
        user_gen_reference_status_message,
    )

    is_openai = (provider == "openai")

    if is_openai:
        profile_choices = config_manager.get_image_openai_profile_names()
        selected_profile = profile_name if profile_name in profile_choices else (profile_choices[0] if profile_choices else None)
        model_update, visibility_update, profile_state, reference_status = handle_user_gen_profile_change(selected_profile, None)
        return model_update, gr.update(choices=profile_choices, value=selected_profile, visible=True), visibility_update, profile_state, reference_status

    models = config_manager.CONFIG_GLOBAL.get("available_image_models", {}).get(provider, [])
    selected_model = models[0] if models else None

    # モデルの選択肢を更新し、可視性を制御
    return (
        gr.update(choices=models, value=selected_model),
        gr.update(visible=False),
        gr.update(visible=False),
        None,
        user_gen_reference_status_message(provider, selected_model, None),
    )


def handle_user_gen_profile_change(profile_name, current_profile_state=None):
    """OpenAI互換プロファイル変更時にモデルリストを更新する"""
    from . import config_manager, gr, user_gen_reference_status_message

    if profile_name == current_profile_state:
        return gr.update(), gr.update(), current_profile_state, gr.update()

    is_openrouter = False
    if profile_name:
        settings_list = config_manager.get_openai_settings_list()
        target = next((s for s in settings_list if s["name"] == profile_name), None)
        if target and config_manager.is_pollinations_openai_profile(target):
            profile_name = None
            target = None
        if target and "openrouter.ai" in target.get("base_url", "").lower():
            is_openrouter = True

    if not profile_name:
        models = config_manager.CONFIG_GLOBAL.get("available_image_models", {}).get("openai", [])
        selected_model = models[0] if models else None
        return (
            gr.update(choices=models, value=selected_model),
            gr.update(visible=is_openrouter),
            None,
            user_gen_reference_status_message("openai", selected_model, None),
        )

    # プロファイル専用のモデルリストがあるか確認
    models = config_manager.get_image_models_for_openai_profile(profile_name)
    if models:
        selected_model = models[0]
        return (
            gr.update(choices=models, value=selected_model),
            gr.update(visible=is_openrouter),
            profile_name,
            user_gen_reference_status_message("openai", selected_model, profile_name),
        )

    # デフォルトの OpenAI 画像モデル
    models = config_manager.CONFIG_GLOBAL.get("available_image_models", {}).get("openai", [])
    selected_model = models[0] if models else None

    return (
        gr.update(choices=models, value=selected_model),
        gr.update(visible=is_openrouter),
        profile_name,
        user_gen_reference_status_message("openai", selected_model, profile_name),
    )
