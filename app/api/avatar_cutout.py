"""ローカル推論またはGeminiのマスクを元画像のアルファに合成する。"""
from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import BoundedSemaphore

import numpy as np
from PIL import Image, ImageChops, ImageOps

from api.avatar_animation import MAX_IMAGE_BYTES
from api.avatar_models import CUTOUT_MODEL, resolve_model
from api.appearance_images import _ImageProblem, _inspect_image
from api.record_notes import RecordNotesError

_BUSY = BoundedSemaphore(1)


@lru_cache(maxsize=1)
def _session(path: Path, mtime_ns: int):
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    return onnxruntime.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


def _resolve_model_path() -> Path | None:
    return resolve_model("NEXUS_AVATAR_CUTOUT_MODEL", CUTOUT_MODEL)


def _mask(image: Image.Image) -> Image.Image:
    path = _resolve_model_path()
    try:
        if path is None:
            raise FileNotFoundError(CUTOUT_MODEL)
        model = _session(path.resolve(), path.stat().st_mtime_ns)
    except (ImportError, FileNotFoundError) as exc:
        raise RecordNotesError(
            "avatar_cutout_unavailable", "PCに背景透過モデルとONNX Runtimeを準備してください。", 503,
        ) from exc
    # IS-Net Animeの入力・出力契約はrembgのDisSessionに合わせる。
    pixels = np.asarray(image.convert("RGB").resize((1024, 1024), Image.Resampling.LANCZOS), dtype=np.float32)
    pixels /= max(float(pixels.max()), 1e-6)
    pixels -= np.array([.485, .456, .406], dtype=np.float32)
    tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None, ...])
    prediction = model.run(None, {model.get_inputs()[0].name: tensor})[0][0, 0]
    low, high = float(prediction.min()), float(prediction.max())
    if not np.isfinite([low, high]).all() or high - low <= 1e-6:
        raise RecordNotesError("avatar_cutout_no_mask", "人物の輪郭を判定できませんでした。", 422)
    mask = Image.fromarray(((prediction - low) / (high - low) * 255).astype(np.uint8))
    return mask.resize(image.size, Image.Resampling.LANCZOS)


def canvas(content: bytes) -> Image.Image:
    try:
        _inspect_image(content, Path("image"))
        with Image.open(BytesIO(content)) as source:
            return ImageOps.exif_transpose(source).convert("RGBA")
    except _ImageProblem as exc:
        raise RecordNotesError("avatar_cutout_input", "静止画を確認できません。", 422) from exc


_MATTE_PROMPT = (
    "Generate a strict pixel-aligned binary/soft foreground segmentation alpha matte for this character image. "
    "Preserve the exact silhouette, hair strands, pose, and pixel alignment of the input image "
    "with zero geometric shift or cropping. Render the complete foreground character (including hair, "
    "clothing, accessories, and held items) in pure white (#FFFFFF) and the entire background in pure "
    "black (#000000), with clean anti-aliased edges around fine hair. Output only the grayscale alpha "
    "mask on a black background: no colors, no textures, no background details, no text."
)


def _ai_mask(image: Image.Image, model_override: str | None) -> Image.Image:
    from api import avatar_blink, avatar_depth

    model, name, key = avatar_depth.gemini_image_settings(model_override)
    try:
        result = avatar_blink._provider_image(image.copy(), _MATTE_PROMPT, model, name, key)
    except Exception as exc:
        raise RecordNotesError("avatar_cutout_generation", "Geminiで透過マスクを生成できませんでした。", 502) from exc
    alpha = result.convert("RGBA").getchannel("A")
    mask = alpha if alpha.getextrema()[0] < 255 else result.convert("L")
    return mask.resize(image.size, Image.Resampling.LANCZOS)


def remove_background_with_ai(content: bytes, model_override: str | None = None) -> bytes:
    return _apply_mask(content, lambda image: _ai_mask(image, model_override))


def remove_background(content: bytes) -> bytes:
    return _apply_mask(content, _mask)


def _apply_mask(content: bytes, make_mask) -> bytes:
    if len(content) > MAX_IMAGE_BYTES:
        raise RecordNotesError("avatar_cutout_input", "透過する画像は4 MiBまでです。", 413)
    if not _BUSY.acquire(blocking=False):
        raise RecordNotesError("avatar_cutout_busy", "別の画像を処理中です。少し待って再試行してください。", 409)
    try:
        image = canvas(content)
        mask = make_mask(image)
        image.putalpha(ImageChops.multiply(image.getchannel("A"), mask))
        output = BytesIO()
        image.save(output, format="PNG", optimize=True)
        if output.tell() > MAX_IMAGE_BYTES:
            raise RecordNotesError("avatar_cutout_size", "透過結果が4 MiBを超えました。小さい画像で試してください。", 413)
        return output.getvalue()
    finally:
        _BUSY.release()
