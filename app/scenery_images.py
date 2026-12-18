"""旧本体と独自UIが共用する情景画像の生成・登録。"""
from dataclasses import dataclass
from io import BytesIO
import os
from pathlib import Path
import re
import tempfile
import time

from PIL import Image, ImageOps

import config_manager
import room_manager
import utils
from api.appearance_images import _read_current_location, _read_verified, _room_config, _time_context
from api.record_notes import room_root, within
from file_lock_utils import get_file_lock


STYLES = {
    "photo": ("写真風 (デフォルト)", "An ultra-detailed, photorealistic masterpiece with cinematic lighting."),
    "illustration": ("イラスト風", "A beautiful and detailed anime-style illustration, pixiv contest winner."),
    "anime": ("アニメ風", "A high-quality screenshot from a modern animated film."),
    "watercolor": ("水彩画風", "A gentle and emotional watercolor painting."),
}
SEASONS = {"spring": "春", "summer": "夏", "autumn": "秋", "winter": "冬"}
SPECIAL_SEASONS = {"early_spring": "早春", "early_summer": "初夏", "late_summer": "残暑", "late_autumn": "晩秋"}
TIMES = {"early_morning": "早朝", "morning": "朝", "late_morning": "昼前", "daytime": "昼",
         "afternoon": "昼下がり", "evening": "夕方", "night": "夜", "midnight": "深夜"}
SPECIAL_TIMES = {"noon": "正午"}
MAX_UPLOAD = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000


class SceneryImageError(ValueError):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Scene:
    location: str
    season: str
    time_of_day: str
    description: str


def locations(room):
    root = room_root(room)
    path = within(root, Path(room_manager.get_world_settings_path(room, ensure_files=False)).absolute())
    return {name: description for area in utils.parse_world_file(path).values()
            if isinstance(area, dict) for name, description in area.items()
            if isinstance(description, str) and not name.startswith("__") and _safe_location(name)}


def _safe_location(name):
    return isinstance(name, str) and bool(name.strip()) and name == name.strip() and all(
        value not in name for value in ('/', chr(92), '..', chr(0), ':', '*', '?', '"', '<', '>', '|')
    )


def current_scene(room, expected=None, *, cache_only=True):
    root = room_root(room)
    location = _read_current_location(root)
    if expected is not None and location != expected:
        raise SceneryImageError("現在地が変わりました。再取得してから実行してください。", 409)
    places = locations(room)
    if cache_only:
        season, time_of_day, _ = _time_context(_room_config(root))
    else:
        season, time_of_day = utils._get_current_time_context(room)
    return Scene(location, season, time_of_day, places.get(location, "")), places


def legacy_style(label):
    return next((key for key, (name, _) in STYLES.items() if name == label), "photo")


def prompt(room, location, style, *, cache_only=True):
    scene, _ = current_scene(room, location, cache_only=cache_only)
    if not scene.description:
        raise SceneryImageError("現在の場所の定義が見つかりません。")
    result = build_prompt(room, scene, style)
    current_scene(room, scene.location, cache_only=cache_only)
    return result


def build_prompt(room_name: str, context: Scene, style_choice: str) -> str:
    """
    画像生成のための最終的なプロンプト文字列を生成する責務を負うヘルパー関数。
    """
    from llm_factory import LLMFactory

    season_en, time_of_day_en = context.season, context.time_of_day
    space_text = context.description
    style_choice_text = STYLES[style_choice][1]

    director_prompt = f"""
You are a master scene director AI for a high-end image generation model.
Your sole purpose is to synthesize information from two distinct sources into a single, cohesive, and flawless English prompt.

**--- [Source 1: Architectural Blueprint] ---**
This is the undeniable truth for all physical structures, objects, furniture, and materials.
```
{space_text}
```
**--- [Current Scene Conditions] ---**
        - Time of Day: {time_of_day_en}
        - Season: {season_en}
        - **CRITICAL LIGHTING INSTRUCTION**: The scene lighting MUST match the time of day.
            - Daytime (morning, late_morning, afternoon): Bright natural sunlight, blue sky visible through windows, warm sun rays.
            - Evening: Golden hour, warm orange sunset colors.
            - Night/Midnight: Dark sky, moonlight or artificial lighting, stars visible.
        - **FIREPLACE & CLIMATE CONTROL RULES**:
            - If the Architectural Blueprint (Source 1) mentions a "fireplace", "stove", or "heater":
                - If the Current Season is warm/hot (e.g., `summer`, `early_summer`, `late_summer`): The fire in the fireplace/stove/heater **MUST BE COMPLETELY EXTINGUISHED** (completely cold, dark, no fire, no glowing embers, silent and empty). A blazing fire in summer is strictly prohibited.
                - If the Current Season is cold (e.g., `winter`, `late_autumn`, `early_spring`): The fireplace/stove/heater **SHOULD BE ACTIVE with a warm, glowing, cozy fire blazing inside**.
            - If the blueprint mentions "air conditioner", "cooler", or "fan", describe them as either active (cool air blowing in summer, warm air blowing in winter) or idle/off (in mild seasons) appropriate to the season.

**--- [Your Task: The Fusion] ---**
Your task is to **merge** these two sources into a single, coherent visual description, following the absolute rules below.

**--- [The Golden Rule for Windows & Exteriors] ---**
**If the Architectural Blueprint mentions a window, door, or any view to the outside, you MUST explicitly describe the exterior view *as it would appear* within the Temporal Context.**
-   **Example:** If the context is `night` and the blueprint mentions "a garden," you MUST describe a `dark garden under the moonlight` or `a rainy night landscape`, not just `a garden`.
-   **Example:** If the context is `afternoon` and the blueprint mentions "a garden," you MUST describe a `sunlit garden under bright blue sky` or `a garden bathed in warm afternoon sunlight`.
-   **This rule is absolute and overrides any ambiguity.**

**--- [Core Principles & Hierarchy] ---**
1.  **Architectural Fidelity:** Your prompt MUST be a faithful visual representation of the physical elements described in the "Architectural Blueprint" (Source 1).
2.  **Atmospheric & Lighting Fidelity:** The overall lighting, weather, and the view seen through windows MUST be a direct and faithful representation of the "Temporal Context" (Source 2), unless the blueprint describes an absolute, unchangeable environmental property (e.g., "a cave with no natural light," "a dimension of perpetual twilight").
3.  **Strictly Visual:** The output must be a purely visual paragraph in English. Exclude any narrative, metaphors, sounds, or non-visual elements.
4.  **Mandatory Inclusions:** Your prompt MUST incorporate the specified "Style Definition".
5.  **Absolute Prohibitions:** Strictly enforce all "Negative Prompts".
6.  **Output Format:** Output ONLY the final, single-paragraph prompt. Do not include any of your own thoughts or conversational text.

---
**[Supporting Information]**

**Style Definition (Incorporate this aesthetic):**
- {style_choice_text}

**Negative Prompts (Strictly enforce these exclusions):**
- Absolutely no text, letters, characters, signatures, or watermarks. Do not include people.
---

**Final Master Prompt:**
"""

    # --- [NEW] リトライループの実装 ---
    max_retries = 5
    last_error = None

    for attempt in range(max_retries):
        try:
            # 最新の設定と、その時点での「有効な」APIキー名を取得（ローテーション考慮）
            effective_settings = config_manager.get_effective_settings(room_name)
            target_model = effective_settings.get("model_name", "gemini-2.5-flash-lite")

            # config_manager から現在利用可能なキー名を取得（枯渇マークを反映させるため毎回呼ぶ）

            scene_director_llm = LLMFactory.create_chat_model(
                api_key=None, # None を渡すことで factory 内部の自動選択に任せる
                generation_config=effective_settings,
                internal_role="processing"
            )

            response = scene_director_llm.invoke(director_prompt)
            content = utils.get_content_as_string(response)
            if content:
                return content.strip()

        except Exception as e:
            last_error = e
            err_str = str(e)

            # 枯渇（429）の場合、当該キーをモデルごとに枯渇マークして次へ
            if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                failed_key_name = config_manager.get_active_gemini_api_key_name(room_name=room_name, model_name=target_model)
                print(f"--- [PromptGen Retry] 429 Error detected for model '{target_model}'. Marking key '{failed_key_name}' as exhausted and retrying... ({attempt+1}/{max_retries}) ---")

                config_manager.mark_key_as_exhausted(failed_key_name, model_name=target_model)
                time.sleep(1) # 少し待機
                continue

            # 429 以外（認証エラーやサーバーダウン等）は即座に失敗させるか、リトライするか？
            # ここでは 503 等も考慮して継続するが、致命的エラーなら break 可能
            print(f"--- [PromptGen Retry] Unexpected error: {err_str} (attempt {attempt+1}/{max_retries}) ---")
            time.sleep(1)

    raise SceneryImageError("プロンプトを生成できませんでした。", 502) from last_error

def generation_enabled():
    return config_manager.load_config_file().get("image_generation_provider", "gemini") != "disabled"


def _destination(room, scene):
    root = room_root(room)
    if not all(_safe_location(value) for value in (scene.location, scene.season, scene.time_of_day)):
        raise SceneryImageError("場所・季節・時間帯を確認してください。")
    directory = within(root, root / "spaces" / "images")
    return within(root, directory / f"{scene.location}_{scene.season}_{scene.time_of_day}.png")


def _validated_png(content, limit):
    from api.appearance_images import MAX_IMAGE_BYTES

    if not content or len(content) > limit:
        raise SceneryImageError("画像のファイルサイズを確認してください。", 413)
    try:
        with Image.open(BytesIO(content), formats=("PNG", "JPEG", "WEBP")) as image:
            if getattr(image, "is_animated", False) or image.width * image.height > MAX_PIXELS:
                raise SceneryImageError("表示できるサイズの静止画を選択してください。")
            image = ImageOps.exif_transpose(image)
            if image.mode not in ("RGB", "RGBA", "L", "LA", "P", "I;16"):
                image = image.convert("RGB")
            output = BytesIO()
            image.save(output, format="PNG")
    except (OSError, Image.DecompressionBombError) as exc:
        raise SceneryImageError("PNG・JPEG・WebPの静止画を確認してください。") from exc
    png = output.getvalue()
    if len(png) > MAX_IMAGE_BYTES:
        raise SceneryImageError("PNG変換後の画像サイズが保存上限を超えています。", 413)
    return png


def _revision(path):
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return info.st_ino, info.st_size, info.st_mtime_ns


def _publish(room, target, png, *, check=lambda: None):
    root = room_root(room)
    within(root, target.parent).mkdir(parents=True, exist_ok=True)
    with get_file_lock(target.as_posix()):
        if within(root, target).is_symlink():
            raise SceneryImageError("情景画像の保存先を確認できません。")
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".png", prefix=".scenery-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(png)
                stream.flush()
                os.fsync(stream.fileno())
            check()
            os.replace(temporary, target)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)


def register(room, location, season, time_of_day, content, *, check_write=lambda: None):
    if location not in locations(room) or season not in SEASONS | SPECIAL_SEASONS or time_of_day not in TIMES | SPECIAL_TIMES:
        raise SceneryImageError("登録先の場所・季節・時間帯を確認してください。")
    scene = Scene(location, season, time_of_day, "")
    target = _destination(room, scene)
    png = _validated_png(content, MAX_UPLOAD)
    _publish(room, target, png, check=check_write)
    return scene, target


def _run_image_tool(room, prompt_text, api_key_name, *, save_subdir):
    from tools.image_tools import _generate_image_impl

    key_name = api_key_name or config_manager.get_active_gemini_api_key_name(room_name=room)
    return _generate_image_impl(prompt=prompt_text, room_name=room,
                                api_key=config_manager.GEMINI_API_KEYS.get(key_name, ""), api_key_name=key_name,
                                save_subdir=save_subdir)


def generate(room, location, style, api_key_name=None, *, cache_only=False, check_write=lambda: None):
    from api.appearance_images import MAX_IMAGE_BYTES, _ImageProblem, _resolve_in_room

    if not generation_enabled():
        raise SceneryImageError("画像生成は共通設定で無効です。", 409)
    scene, _ = current_scene(room, location, cache_only=cache_only)
    if not scene.description:
        raise SceneryImageError("現在の場所の定義が見つかりません。")
    target = _destination(room, scene)
    previous = _revision(target)

    def check():
        check_write()
        active, _ = current_scene(room, scene.location, cache_only=cache_only)
        if active != scene or _revision(target) != previous:
            raise SceneryImageError("生成中に登録先が更新されました。最新の状態を確認してください。", 409)

    prompt_text = build_prompt(room, scene, style)
    check()
    root = room_root(room)
    generated_dir = within(root, root / "generated_images")
    generated_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=generated_dir, prefix=".scenery-") as scratch:
        result = _run_image_tool(room, prompt_text, api_key_name, save_subdir=scratch)
        match = re.search(r"\[Generated Image: (.*?)\]", result, re.DOTALL) if isinstance(result, str) else None
        if not match:
            raise SceneryImageError("情景画像を生成できませんでした。", 502)
        try:
            source = _resolve_in_room(root, match.group(1).strip())
            if not source.is_relative_to(generated_dir.resolve()):
                raise SceneryImageError("生成画像の保存先を確認できません。", 502)
            verified = _read_verified(root, source)
            png = _validated_png(verified.content, MAX_IMAGE_BYTES)
        except _ImageProblem as exc:
            raise SceneryImageError("生成された情景画像を確認できません。", 502) from exc
        _publish(room, target, png, check=check)
    return scene, target
