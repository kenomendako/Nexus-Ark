"""参照画像と生成モデルに応じたプロンプト・引数の整形。"""

from typing import List, Optional


def _normalize_reference_image_paths(reference_image_paths: Optional[List[str]]) -> List[str]:
    result = []
    for path in reference_image_paths or []:
        path = str(path or "").strip()
        if path and path not in result:
            result.append(path)
    return result


def _is_failed_caption(text: str) -> bool:
    text = str(text or "").strip()
    return not text or ("キャプション生成エラー" in text) or ("生成できませんでした" in text)


def _extract_openrouter_image_url(image_item) -> str:
    if isinstance(image_item, dict):
        image_url = image_item.get("image_url")
        if isinstance(image_url, dict):
            return image_url.get("url")
        return image_url

    image_url = getattr(image_item, "image_url", None)
    if isinstance(image_url, dict):
        return image_url.get("url")
    if image_url is not None:
        return getattr(image_url, "url", image_url)
    return None


def _openrouter_model_supports_reference(model_name: str) -> bool:
    model = str(model_name or "").strip().lower()
    return "gemini" in model and "image" in model


def _supports_reference(provider, model, is_image_model):
    provider = str(provider or "").strip().lower()
    model = str(model or "").strip().lower()
    if provider == "gemini":
        return is_image_model(model)
    if provider == "openai":
        return "gpt-image" in model
    return False


def _with_reference_note(result, reference_image_paths, normalize_paths, note):
    if not normalize_paths(reference_image_paths):
        return result
    if str(result or "").startswith("【エラー】"):
        return result
    return f"{result}{note}"


def _with_caption_note(result, captioned, note):
    if not captioned:
        return result
    if str(result or "").startswith("【エラー】"):
        return result
    return f"{result}{note}"


def _compact_text(text, limit):
    text = " ".join(str(text or "").split())
    if len(text) > limit:
        return text[:limit].rstrip() + "..."
    return text


def _reference_prompt(prompt: str, reference_texts: List[str]) -> str:
    return (
        f"{prompt}\n\n[参考画像の外見]\n"
        + "\n".join(f"- {text}" for text in reference_texts)
    )


def _openai_model_options(model_name: str) -> tuple[str, bool, bool]:
    # モデルによってサイズを調整
    size = "1024x1024"
    if "dall-e-3" in model_name:
        size = "1024x1024"  # DALL-E 3は1024x1024, 1792x1024, 1024x1792

    # gpt-image-1系モデルはresponse_formatをサポートしない（URLベースのみ）
    is_gpt_image = "gpt-image" in model_name.lower() or "gptimage" in model_name.lower()
    is_grok = "grok" in model_name.lower()
    return size, is_gpt_image, is_grok


def _openai_image_params(model_name, prompt, size, is_gpt_image, is_grok):
    params = {"model": model_name, "prompt": prompt, "n": 1}
    if not is_gpt_image:
        params["response_format"] = "b64_json"
    if is_grok:
        params["extra_body"] = {"aspect_ratio": "1:1", "resolution": "1k"}
    else:
        params["size"] = size
    return params
