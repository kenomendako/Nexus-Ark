"""内部処理用モデルのカテゴリとプロファイル選択。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def handle_internal_category_change(category: str, profile_name: str = None, current_model: str = None):
    """
    内部処理モデル（思考・要約・翻訳）のカテゴリが変更された時の処理。
    """
    from . import config_manager, gr

    is_openai = (category == "openai")

    # カテゴリに応じた初期モデルリストを取得
    choices = []
    if category == "google":
        choices = config_manager.AVAILABLE_MODELS_GLOBAL
    elif category == "anthropic":
        # Anthropicの最新リスト（constants.ANTHROPIC_MODELSのようなものがあれば良いが、現状はハードコードを拡充）
        choices = ["claude-3-7-sonnet-20250219", "claude-3-5-sonnet-20241022", "claude-3-5-haiku-20241022", "claude-3-opus-20240229"]
    elif category == "local":
        choices = ["Local GGUF"]
    elif category == "openai":
        # 指定されたプロファイルから取得
        target_profile_name = profile_name or config_manager.get_active_openai_profile_name()
        active_profile = config_manager.get_openai_setting_by_name(target_profile_name) or {}
        choices = active_profile.get("available_models", [])
    elif category == "openai_official":
        choices = ["gpt-4o", "gpt-4o-mini", "gpt-4-turbo", "gpt-4", "gpt-3.5-turbo", "o1-preview", "o1-mini", "o3-mini"]
        active_profile = config_manager.get_openai_setting_by_name("OpenAI") or config_manager.get_openai_setting_by_name("OpenAI Official") or {}
        prof_choices = active_profile.get("available_models", [])
        for c in prof_choices:
            if c not in choices:
                choices.append(c)

    # [2026-04-23 FIX] 現在のモデルが選択肢に含まれていれば、それを維持する
    selected_value = current_model
    if not selected_value or selected_value not in choices:
        selected_value = choices[0] if choices else ""

    return gr.update(visible=is_openai), gr.update(choices=choices, value=selected_value)


def handle_internal_profile_change(profile_name: str, current_model: str = None):
    """
    内部処理モデルでOpenAIプロファイルが変更された時のモデルリスト更新。
    """
    from . import config_manager, gr

    settings_list = config_manager.get_openai_settings_list()
    target_setting = next((s for s in settings_list if s["name"] == profile_name), {})
    choices = target_setting.get("available_models", [])

    # [2026-04-23 FIX] 現在のモデルが選択肢に含まれていれば、それを維持する
    selected_value = current_model
    if not selected_value or selected_value not in choices:
        selected_value = choices[0] if choices else ""

    return gr.update(choices=choices, value=selected_value)
