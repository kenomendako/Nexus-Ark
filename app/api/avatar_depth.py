"""表情画像ごとのローカル深度推定と、明示操作で生成したAI深度のキャッシュ。"""
from __future__ import annotations

from functools import lru_cache
import hashlib
from io import BytesIO
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Literal
import re
import uuid

import config_manager

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from api.appearance_images import _ImageProblem, _inspect_image
from api.avatar_animation import MAX_IMAGE_BYTES
from api.avatar_models import DEPTH_MODEL, resolve_model
from api.record_notes import RecordNotesError, room_root, within

_BUSY = BoundedSemaphore(1)
_MODEL_CANDIDATES = (
    DEPTH_MODEL,
    "depth_anything_v2_vits.onnx",
    "depth-anything-v2-small-fp16.onnx",
    "depth-anything-v2-small-q4.onnx",
)
_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def _resolve_model_path() -> Path | None:
    return resolve_model("NEXUS_AVATAR_DEPTH_MODEL", *_MODEL_CANDIDATES)


@lru_cache(maxsize=1)
def _session(path: Path, mtime_ns: int):
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    return onnxruntime.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


def _input_size(model) -> tuple[int, int]:
    shape = model.get_inputs()[0].shape
    if len(shape) == 4 and isinstance(shape[2], int) and isinstance(shape[3], int) and shape[2] > 0 and shape[3] > 0:
        return int(shape[3]), int(shape[2])
    return 518, 518


def _open_rgb_and_alpha(content: bytes) -> tuple[Image.Image, np.ndarray | None]:
    try:
        _inspect_image(content, Path("image"))
        with Image.open(BytesIO(content)) as source:
            transposed = ImageOps.exif_transpose(source)
            if transposed.mode in ("RGBA", "LA") or "transparency" in transposed.info:
                rgba = transposed.convert("RGBA")
                alpha = np.asarray(rgba.getchannel("A")) > 128
                bg = Image.new("RGBA", rgba.size, (128, 128, 128, 255))
                return Image.alpha_composite(bg, rgba).convert("RGB"), alpha
            return transposed.convert("RGB"), None
    except _ImageProblem as exc:
        raise RecordNotesError("avatar_depth_input", "静止画を確認できません。", 422) from exc


def _extend_edges(depth: np.ndarray, opaque: np.ndarray) -> np.ndarray:
    """視差で輪郭の外を参照しても、最寄りの人物の深度が続くようにする。"""
    if opaque.all():
        return depth
    try:
        from scipy.ndimage import distance_transform_edt
    except (ImportError, OSError):
        # SciPyが使えない環境でも透明背景の黒をそのままぼかさない。
        return np.where(opaque, depth, np.median(depth[opaque]))

    indices = distance_transform_edt(~opaque, return_distances=False, return_indices=True)
    return depth[tuple(indices)]


def _normalize_depth(
    depth: np.ndarray, size: tuple[int, int], alpha_mask: np.ndarray | None, *, blur_ratio: float = 0.004,
    blur_radius: int = -1, edge_extend: bool = True,
) -> Image.Image:
    raw_img = Image.fromarray(np.asarray(depth, dtype=np.float32)).resize(size, Image.Resampling.BILINEAR)
    full = np.asarray(raw_img, dtype=np.float32)

    if alpha_mask is not None and alpha_mask.shape == full.shape and float(alpha_mask.mean()) >= 0.01:
        if edge_extend:
            full = _extend_edges(full, alpha_mask)
        low, high = np.percentile(full[alpha_mask], (5, 95))
    else:
        low, high = float(full.min()), float(full.max())

    if not np.isfinite([low, high]).all() or high - low <= 1e-6:
        low, high = float(full.min()), float(full.max())
    if not np.isfinite([low, high]).all() or high - low <= 1e-6:
        raise RecordNotesError("avatar_depth_failed", "深度マップを生成できませんでした。", 422)

    normalized = np.clip((full - low) / (high - low) * 255.0, 0, 255).astype(np.uint8)
    return _blur(Image.fromarray(normalized), blur_ratio, blur_radius)


def _blur(image: Image.Image, ratio: float, radius: int) -> Image.Image:
    if radius == 0:
        return image
    pixels = max(2.0, min(6.0, min(image.size) * ratio)) if radius == -1 else float(radius)
    return image.filter(ImageFilter.GaussianBlur(radius=pixels))


def _png(image: Image.Image) -> bytes:
    buf = BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def _write_png(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_bytes(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _cache_path(room: str, content: bytes, prefix: str) -> Path:
    root = room_root(room)
    path = root / "cache" / "avatar_depth" / f"{prefix}_{hashlib.sha256(content).hexdigest()}.png"
    if path.is_symlink():
        raise RecordNotesError("avatar_depth_path", "深度マップの保存先を確認してください。", 422)
    return within(root, path)


@lru_cache(maxsize=2)
def _unblurred(raw: bytes, content: bytes, edge_extend: bool, legacy: bool) -> Image.Image:
    # ブラーを動かす間は正規化と距離変換を繰り返さない。元絵や生深度の更新でキーも変わる。
    with Image.open(BytesIO(raw)) as source:
        image = source.convert("L")
    alpha = None
    if edge_extend or not legacy:
        _, alpha = _open_rgb_and_alpha(content)
    if legacy:
        # 旧AI画像は正規化済み。失われた細部は復元できないが追加の補正はできる。
        if alpha is not None and alpha.shape == (image.height, image.width) and alpha.mean() >= 0.01:
            return Image.fromarray(_extend_edges(np.asarray(image), alpha))
        return image
    return _normalize_depth(np.asarray(image), image.size, alpha, blur_radius=0, edge_extend=edge_extend)


def _adjust_depth(
    raw: Path, processed: Path, content: bytes, *, blur_ratio: float, blur_radius: int, edge_extend: bool,
) -> bytes:
    legacy = not raw.is_file()
    data = (processed if legacy else raw).read_bytes()
    base = _unblurred(data, content, edge_extend, legacy)
    return _png(_blur(base, blur_ratio, blur_radius))


def _infer_depth_png(content: bytes) -> bytes:
    if len(content) > MAX_IMAGE_BYTES:
        raise RecordNotesError("avatar_depth_input", "処理する画像は4 MiBまでです。", 413)
    path = _resolve_model_path()
    if path is None:
        raise RecordNotesError("avatar_depth_unavailable", "PCに深度推定モデルとONNX Runtimeを準備してください。", 503)
    try:
        model = _session(path.resolve(), path.stat().st_mtime_ns)
    except (ImportError, FileNotFoundError) as exc:
        raise RecordNotesError(
            "avatar_depth_unavailable", "PCに深度推定モデルとONNX Runtimeを準備してください。", 503,
        ) from exc

    image, _ = _open_rgb_and_alpha(content)
    in_w, in_h = _input_size(model)
    resized = image.resize((in_w, in_h), Image.Resampling.LANCZOS)
    pixels = np.asarray(resized, dtype=np.float32) / 255.0
    pixels = (pixels - _MEAN) / _STD
    tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None, ...])

    output = model.run(None, {model.get_inputs()[0].name: tensor})[0]
    depth = np.asarray(output, dtype=np.float32)
    while depth.ndim > 2:
        depth = depth[0]

    # ONNXの浮動小数値を元画像サイズの濃淡に変換し、輪郭補正とぼかしは後段で行う。
    return _png(_normalize_depth(depth, image.size, None, blur_radius=0))


def depth_map_for_image(
    room: str, content: bytes, *, blur_radius: int = -1, edge_extend: bool = True,
) -> bytes | None:
    default = blur_radius == -1 and edge_extend
    path = _cache_path(room, content, "v3")
    if default and path.is_file():
        return path.read_bytes()
    raw = _cache_path(room, content, "raw_local")
    if not raw.is_file():
        if not _BUSY.acquire(blocking=False):
            raise RecordNotesError("avatar_depth_busy", "別の深度マップを処理中です。少し待って再試行してください。", 409)
        try:
            if not raw.is_file():
                try:
                    _write_png(raw, _infer_depth_png(content))
                except RecordNotesError as exc:
                    if exc.code != "avatar_depth_unavailable":
                        raise
                    if not path.is_file():
                        return None
        finally:
            _BUSY.release()
    png = _adjust_depth(raw, path, content, blur_ratio=0.004, blur_radius=blur_radius, edge_extend=edge_extend)
    if default:
        _write_png(path, png)
    return png


_AI_BUSY = Lock()
_DEPTH_PROMPT = (
    "Generate a strict pixel-aligned monocular depth map (heightmap) for 2.5D parallax warping "
    "of this character image. Preserve the exact silhouette, framing, and pose of the input image "
    "with zero geometric shift or cropping. "
    "Represent realistic 3D depth with smooth grayscale gradients: preserve clear facial relief "
    "(nose bridge, brow, cheekbones, lips, chin, and front hair) as well as clear front-to-back "
    "separation across hands, torso, shoulders, and chair/background (closer = brighter white, "
    "farther = darker gray). "
    "Keep transitions continuous without noisy speckles, razor-thin gaps between fingers, "
    "line art, textures, lighting/shading, colors, or text."
)


def depth_map_with_source(
    room: str, content: bytes, *, blur_radius: int = -1, edge_extend: bool = True,
) -> tuple[bytes, Literal["ai", "local"]] | None:
    path = _cache_path(room, content, "ai")
    raw = _cache_path(room, content, "raw_ai")
    if blur_radius == -1 and edge_extend and path.is_file():
        return path.read_bytes(), "ai"
    if raw.is_file() or path.is_file():
        png = _adjust_depth(raw, path, content, blur_ratio=0.005, blur_radius=blur_radius, edge_extend=edge_extend)
        return png, "ai"
    local = depth_map_for_image(room, content, blur_radius=blur_radius, edge_extend=edge_extend)
    return (local, "local") if local is not None else None


def ai_model(override: str | None) -> str:
    model = override or config_manager.load_config_file().get("image_generation_model", "gemini-2.5-flash-image")
    if not isinstance(model, str) or not re.fullmatch(r"(?:models/)?[a-zA-Z0-9._-]{1,160}", model) or not config_manager.is_image_generation_model(model):
        raise RecordNotesError("avatar_depth_model", "参照画像に対応するGemini画像モデルを指定してください。", 422)
    return model


def gemini_image_settings(model_override: str | None) -> tuple[str, str, str]:
    model = ai_model(model_override)
    config = config_manager.load_config_file()
    name = (config.get("image_generation_api_key_name") or config.get("last_api_key_name")
            or getattr(config_manager, "initial_api_key_name_global", ""))
    key = config_manager.GEMINI_API_KEYS.get(name)
    if config.get("image_generation_provider", "gemini") != "gemini" or not key or key.startswith("YOUR_API_KEY"):
        raise RecordNotesError("avatar_depth_settings", "画像生成設定でGeminiとAPIキーを設定してください。", 422)
    return model, name, key


def generate_ai_depth_map(room: str, content: bytes, model_override: str | None = None) -> bytes:
    # 瞬き生成と同じ固定送信先・試行1回・利用記録つきの画像生成経路を使う。
    from api import avatar_blink

    path = _cache_path(room, content, "ai")
    raw = _cache_path(room, content, "raw_ai")
    model, name, key = gemini_image_settings(model_override)
    if not _AI_BUSY.acquire(blocking=False):
        raise RecordNotesError("avatar_depth_busy", "AI深度マップの処理中です。", 409)
    try:
        image, alpha = _open_rgb_and_alpha(content)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            generated = avatar_blink._provider_image(image, _DEPTH_PROMPT, model, name, key)
        except Exception as exc:
            raise RecordNotesError("avatar_depth_generation", "Geminiで深度マップを生成できませんでした。", 502) from exc
        depth = generated.convert("L").resize(image.size, Image.Resampling.BILINEAR)
        normalized = _normalize_depth(np.asarray(depth), image.size, alpha, blur_ratio=0.005)
        png = _png(normalized)
        _write_png(raw, _png(depth))
        _write_png(path, png)
        return png
    finally:
        _AI_BUSY.release()


def delete_ai_depth_map(room: str, content: bytes) -> bool:
    if not _AI_BUSY.acquire(blocking=False):
        raise RecordNotesError("avatar_depth_busy", "AI深度マップの処理中です。", 409)
    try:
        paths = [_cache_path(room, content, prefix) for prefix in ("raw_ai", "ai")]
        deleted = False
        for path in paths:
            if path.is_file():
                path.unlink()
                deleted = True
        if deleted:
            _unblurred.cache_clear()
        return deleted
    finally:
        _AI_BUSY.release()
