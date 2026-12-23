"""画像生成の参照可否と画像パスの解決。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def user_gen_reference_status_message(provider, model, profile_name=None):
    """ユーザー画像生成UI向けに、参照画像の反映方法を短く表示する。"""
    from . import config_manager

    from tools.image_tools import REFERENCE_IMAGE_LIMIT, image_model_supports_reference

    provider = str(provider or "").strip()
    model = str(model or "").strip()

    if provider == "openai" and profile_name:
        settings_list = config_manager.get_openai_settings_list()
        target = next((s for s in settings_list if s.get("name") == profile_name), None)
        if target and "openrouter.ai" in target.get("base_url", "").lower():
            return (
                f"参照画像は最大{REFERENCE_IMAGE_LIMIT}枚まで指定できます。"
                "OpenRouterモデルでは対応時は実画像で、非対応時はキャプションとして反映されます。"
            )

    if image_model_supports_reference(provider, model):
        return f"✅ このモデルは参照画像に対応しています。最大{REFERENCE_IMAGE_LIMIT}枚まで実画像として反映されます。"

    return f"ℹ️ 参照画像は最大{REFERENCE_IMAGE_LIMIT}枚まで指定できます。このモデルではキャプションとしてプロンプトに反映されます。"


def handle_user_gen_reference_status_change(provider, model, profile_name=None):
    """プロバイダ・モデル変更時に参照画像の反映方法表示を更新する。"""
    from . import user_gen_reference_status_message

    return user_gen_reference_status_message(provider, model, profile_name)


def _dedupe_existing_paths(paths):
    result = []
    seen = set()
    for path in paths or []:
        path = str(path or "").strip()
        if not path or path in seen:
            continue
        seen.add(path)
        result.append(path)
    return result


def _resolve_scene_reference_image_path(room_name, scene_image_path=None):
    """ユーザー画像生成の情景参照用に、存在する情景画像パスを解決する。"""
    from . import logger, os, room_manager

    candidates = []
    if scene_image_path:
        candidates.append(scene_image_path)

    if room_name:
        try:
            room_config = room_manager.get_room_config(room_name) or {}
            config_path = room_config.get("last_sent_scenery_image")
            if config_path:
                candidates.append(config_path)
        except Exception:
            logger.exception("Failed to load last_sent_scenery_image for room '%s'", room_name)

    for path in candidates:
        path = str(path or "").strip()
        if path and os.path.exists(path):
            return path
    return None


def _extract_generated_image_path(result):
    from . import os, re

    match = re.search(r"\[Generated Image: (.*?)\]", str(result or ""), re.DOTALL)
    generated_path = match.group(1).strip() if match else None
    if generated_path and os.path.exists(generated_path):
        return generated_path
    return None
