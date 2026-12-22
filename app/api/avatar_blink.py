"""表情画像に結び付く瞬き差分。生成モデルへ渡すのは目元周辺だけ。"""
from __future__ import annotations

import base64
import hashlib
import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from filelock import Timeout
from PIL import Image, ImageChops, ImageDraw, ImageFilter
from pydantic import BaseModel, Field, model_validator

import config_manager
from api import avatar_cutout, avatar_expressions
from api.record_notes import RecordNotesError, room_root, within
from file_lock_utils import _atomic_json_write, get_file_lock

ENDPOINT = "https://generativelanguage.googleapis.com"
MAX_PNG = 8 * 1024 * 1024
MAX_ENCODED = (MAX_PNG + 2) // 3 * 4
HASH = r"^[a-f0-9]{64}$"
Frame = Literal["closed", "half"]
Aperture = Literal["more_open", "more_closed"]


class Eye(BaseModel):
    x: float = Field(ge=0, le=1, allow_inf_nan=False)
    y: float = Field(ge=0, le=1, allow_inf_nan=False)
    width: float = Field(gt=0, le=.30, allow_inf_nan=False)
    height: float = Field(gt=0, le=.24, allow_inf_nan=False)

    @model_validator(mode="after")
    def bounds(self):
        if self.x + self.width > 1 or self.y + self.height > 1:
            raise ValueError("eye outside canvas")
        return self


class DetectEyes(BaseModel):
    source_sha256: str = Field(pattern=HASH)


class Selection(DetectEyes):
    eyes: tuple[Eye, Eye]
    frame: Frame = "closed"


class GenerateBlink(Selection):
    model: str = Field(min_length=1, max_length=160)
    revision: str | None = Field(default=None, pattern=HASH)
    aperture: Aperture = "more_closed"
    closed_image: str | None = Field(default=None, max_length=MAX_ENCODED)

    @model_validator(mode="after")
    def check_candidate(self):
        if self.closed_image is not None and (self.frame != "half" or self.revision is None):
            raise ValueError("a closed candidate requires a half preview and a revision")
        return self


class Iris(BaseModel, extra="forbid"):
    """目元の矩形を100とする中心と直径。画像の解像度には依存しない。"""

    x: int = Field(ge=0, le=100, strict=True)
    y: int = Field(ge=0, le=100, strict=True)
    width: int = Field(ge=10, le=90, strict=True)
    height: int = Field(ge=10, le=96, strict=True)

    @model_validator(mode="after")
    def check_bounds(self):
        if self.width > 2 * min(self.x, 100-self.x) or self.height > 2 * min(self.y, 100-self.y):
            raise ValueError("iris outside eye")
        return self


class GazeSettings(BaseModel, extra="forbid"):
    amount: int = Field(ge=1, le=10, strict=True)
    softness: int = Field(ge=0, le=100, strict=True)
    frequency: int = Field(ge=5, le=100, strict=True)
    irises: tuple[Iris, Iris]


class SaveBlink(Selection):
    revision: str = Field(pattern=HASH)
    image: str | None = Field(default=None, max_length=MAX_ENCODED)
    half_image: str | None = Field(default=None, max_length=MAX_ENCODED)
    gaze: bool | None = Field(default=None, strict=True)
    gaze_settings: GazeSettings | None = None
    aperture: Aperture | None = None

    @model_validator(mode="after")
    def check_frames(self):
        if self.image is None and (self.gaze is None or self.frame != "closed" or self.half_image is not None):
            raise ValueError("only a gaze change may omit the image")
        if self.frame == "half" and self.half_image is not None:
            raise ValueError("duplicate half frame")
        return self


def _error(code, message, status=409):
    return RecordNotesError(code, message, status)


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _settings():
    config = config_manager.load_config_file()
    provider = config.get("image_generation_provider", "gemini")
    model = config.get("image_generation_model", "gemini-2.5-flash-image")
    from tools.image_tools import image_model_supports_reference

    supported = provider == "gemini" and isinstance(model, str) and image_model_supports_reference(provider, model)
    name = config.get("image_generation_api_key_name") or config.get("last_api_key_name")
    name = name or getattr(config_manager, "initial_api_key_name_global", "")
    key = config_manager.GEMINI_API_KEYS.get(name) if name else None
    return {"provider": provider, "model": model, "destination": ENDPOINT if supported else None,
            "available": bool(supported and key and not key.startswith("YOUR_API_KEY"))}, name, key


Target = Literal["desktop", "stopwatch"]


def _path(root, target="desktop", slot=None):
    if target == "stopwatch":
        path = root / ("stopwatch_avatar_blink_grip.json" if slot == "grip" else "stopwatch_avatar_blink.json")
    elif slot is not None:
        # 表情名をファイル名へ直接使わない。大文字小文字を区別しない環境でも別々に保存する。
        path = root / f"desktop_avatar_blink_{_digest(slot.encode())}.json"
    else:
        path = root / "desktop_avatar_blink.json"
    if path.is_symlink() or Path(str(path) + ".lock").is_symlink():
        raise _error("blink_path_invalid", "瞬きの保存先を確認できません。")
    return within(root, path)


def _saved(root, target="desktop", slot=None):
    try:
        with _path(root, target, slot).open("rb") as file:
            raw = file.read(2 * MAX_ENCODED + 4097)
    except FileNotFoundError:
        # 旧版の待機画像は idle または profile。新規保存まで旧ファイルをそのまま読む。
        if target == "desktop" and slot in ("idle", "profile"):
            return _saved(root)
        return {}
    if len(raw) > 2 * MAX_ENCODED + 4096:
        raise ValueError("blink file too large")
    return json.loads(raw)


def _source(room, images, slot=None):
    if slot is None:
        slot = next((name for name in ("idle", "profile") if images.get(name, {}).get("version")), None)
    elif slot not in images:
        raise _error("blink_slot_invalid", "表情の指定を確認してください。", 422)
    if slot is None or not images[slot].get("version"):
        return None
    version = images[slot]["version"]
    data, _ = avatar_expressions.read_image(room, slot, version)
    return {"slot": slot, "version": version, "sha256": _digest(data)}, data


def _target_source(room, target, slot=None, assignment=None):
    from api import avatar_animation

    if target == "stopwatch":
        if slot not in (None, "idle", "grip"):
            raise _error("blink_slot_invalid", "StopWatch は待機画像か握り返し画像を指定してください。", 422)
        assignment = assignment if assignment is not None else avatar_animation.get(room)
        if slot == "grip" or assignment["idle_source"] == "custom":
            slot = slot or "idle"
            if not assignment[slot]:
                return None
            data, _ = avatar_animation.read_image(room, slot, assignment["revision"])
            return {"slot": slot, "kind": "custom", "version": assignment[slot], "sha256": _digest(data)}, data
        slot = None  # 本体の待機絵がない場合はプロフィール画像を使う。
    return _source(room, avatar_expressions.get(room)["images"], slot)


def _source_for_request(room, request, target="desktop", slot=None):
    source = _target_source(room, target, slot)
    if not source or source[0]["sha256"] != request.source_sha256:
        raise _error("blink_source_changed", "元画像が変わりました。読み直してから目元を指定してください。")
    return source[0], avatar_cutout.canvas(source[1])


def _boxes(image, eyes):
    width, height = image.size
    boxes = sorted([
        (round(eye.x * width), round(eye.y * height),
         round((eye.x + eye.width) * width), round((eye.y + eye.height) * height))
        for eye in eyes
    ])
    if any(x1-x0 < 4 or y1-y0 < 4 for x0, y0, x1, y1 in boxes) or boxes[0][2] > boxes[1][0]:
        raise _error("blink_eyes_invalid", "左右の目元を重ならないように囲んでください。", 422)
    return boxes


def detect(room, request, target="desktop", slot=None):
    from api.avatar_eye_detection import detect_eyes

    _, image = _source_for_request(room, request, target, slot)
    eyes = detect_eyes(image)
    return {"eyes": eyes}


def get(room, target="desktop", slot=None):
    root = room_root(room)
    from api import avatar_animation

    assignment = avatar_animation.get(room) if target == "stopwatch" else None
    source = _target_source(room, target, slot, assignment)
    metadata = source[0] if source else None
    saved = _saved(root, target, metadata["slot"]) if metadata else {}
    current = bool(metadata and saved.get("source_sha256") == metadata["sha256"])
    return {
        "room_id": room, "source": metadata,
        **({"assignment_revision": assignment["revision"], "framing": assignment["framing"]} if assignment is not None else {}),
        "revision": saved.get("revision", "0" * 64),
        "saved": current, "eyes": saved.get("eyes") if current else None,
        "half_saved": bool(current and saved.get("half_image")),
        "gaze": bool(current and saved.get("gaze")),
        "gaze_settings": saved.get("gaze_settings") if current else None,
        "aperture": saved.get("aperture") if current and saved.get("half_image") else None,
        "route": _settings()[0],
    }


def _provider_image(reference, prompt, model, key_name, key, *, closed_reference=None):
    from google.genai import types
    from tools.image_tools import _generate_with_gemini
    import usage_ledger

    with TemporaryDirectory(prefix="nexus-blink-") as directory:
        path = Path(directory) / "reference.png"
        reference.save(path, "PNG")
        references = [str(path)]
        if closed_reference is not None:
            closed_path = Path(directory) / "closed.png"
            closed_reference.save(closed_path, "PNG")
            references.append(str(closed_path))
        _generate_with_gemini(
            prompt, model, key, directory, "blink", api_key_name=key_name,
            reference_image_paths=references,
            http_options=types.HttpOptions(base_url=ENDPOINT, timeout=120000, retry_options=types.HttpRetryOptions(attempts=1)),
        )
        result = next(Path(directory).glob("blink_*.png"), None)
        if result is None:
            raise _error("blink_generation_failed", "閉じ目の画像を取得できませんでした。", 502)
        usage_ledger.record_image_generation("gemini", model, image_count=1, api_key_name=key_name or "")
        return avatar_cutout.canvas(result.read_bytes())


def _composite(image, boxes, model, key_name, key, *, closed=None, aperture="more_closed"):
    left = min(box[0] for box in boxes)
    top = min(box[1] for box in boxes)
    right = max(box[2] for box in boxes)
    bottom = max(box[3] for box in boxes)
    side = round(max(right-left, bottom-top) * 1.4)
    x, y = (left+right-side)//2, (top+bottom-side)//2
    def crop_reference(frame):
        reference = Image.new("RGB", (side, side), "#7c7c7c")
        region = frame.crop((x, y, x+side, y+side))
        reference.paste(region, mask=region.getchannel("A"))
        return reference

    areas = [tuple(round((v-origin)*100/side, 1) for v, origin in zip(box, (x,y,x,y))) for box in boxes]
    direction = "Close both eyes naturally with relaxed eyelids."
    references = {}
    if closed is not None:
        amount = 35 if aperture == "more_open" else 65
        direction = (
            "The first image shows open eyes and the second shows fully closed eyes. "
            f"Draw one intermediate pose, with both upper lids {amount}% of the way toward closure. "
            "Keep one clear iris and pupil per eye, naturally occluded by the upper eyelid. "
            "Do not superimpose or crossfade the reference images."
        )
        references["closed_reference"] = crop_reference(closed)
    prompt = (
        f"Edit the first square image in place. {direction} "
        "Keep pixel alignment, framing, pose, facial geometry, lighting and art style. "
        f"Change only the eyes within these rectangles as percentages from the top left: {areas}. "
        "Return one square edited image without annotation or reframing."
    )
    edited = _provider_image(crop_reference(image), prompt, model, key_name, key, **references)
    if abs(edited.width / edited.height - 1) > .03:
        raise _error("blink_alignment", "生成画像の構図を元画像に合わせられませんでした。", 422)
    edited = edited.resize((side, side), Image.Resampling.LANCZOS)
    result = image.copy()
    for box in boxes:
        l,t,r,b = box
        patch = edited.crop((l-x,t-y,r-x,b-y))
        mask = Image.new("L", patch.size)
        padding = max(1, min(patch.size)//12)
        ImageDraw.Draw(mask).rectangle((padding,padding,patch.width-padding-1,patch.height-padding-1), fill=255)
        result.paste(patch, box, mask.filter(ImageFilter.GaussianBlur(padding / 2)))
    result.putalpha(image.getchannel("A"))
    return result


def _require_closed(state, source, request):
    if (not state.get("image") or state.get("source_sha256") != source["sha256"]
            or state.get("revision") != request.revision
            or state.get("eyes") != [eye.model_dump() for eye in request.eyes]):
        raise _error("blink_closed_changed", "保存済みの閉じ目が変わりました。画面を開き直してください。")


def _validated_frame(encoded, image, boxes):
    try:
        data = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise _error("blink_invalid_png", "瞬きのPNGを確認できません。", 422) from exc
    if len(data) > MAX_PNG or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise _error("blink_invalid_png", "瞬きのPNGを確認できません。", 422)
    edited = avatar_cutout.canvas(data)
    if edited.size != image.size or ImageChops.difference(edited.getchannel("A"), image.getchannel("A")).getbbox():
        raise _error("blink_canvas", "元の画像と寸法・透明度が一致しません。", 422)
    diff = ImageChops.difference(edited.convert("RGB"), image.convert("RGB"))
    for left, top, right, bottom in boxes:
        ImageDraw.Draw(diff).rectangle((left, top, right - 1, bottom - 1), fill=(0, 0, 0))
    if diff.getbbox():
        raise _error("blink_outside", "指定した目元以外が変更されています。", 422)
    return edited


def _check_revision(state, request):
    if request.revision != state.get("revision", "0" * 64):
        raise _error("blink_conflict", "別の画面で瞬きが更新されました。")


def generate(room, request, target="desktop", slot=None):
    root = room_root(room)
    source, image = _source_for_request(room, request, target, slot)
    boxes = _boxes(image, request.eyes)
    settings, name, key = _settings()
    if not settings["available"] or settings["model"] != request.model:
        raise _error("blink_route_changed", "画像生成設定を確認し、送信先を読み直してください。")
    try:
        with get_file_lock(str(_path(root, target).with_suffix(".generation"))).acquire(timeout=0):
            if request.revision is not None or request.frame == "half":
                state = _saved(root, target, source["slot"])
                _check_revision(state, request)
            closed = None
            if request.frame == "half":
                if request.closed_image is None:
                    _require_closed(state, source, request)
                candidate = request.closed_image if request.closed_image is not None else state["image"]
                closed = _validated_frame(candidate, image, boxes)
            result = _composite(image, boxes, request.model, name, key, closed=closed, aperture=request.aperture)
    except Timeout as exc:
        raise _error("blink_busy", "このルームで閉じ目を作成中です。") from exc
    buffer = BytesIO()
    result.save(buffer, "PNG", optimize=True)
    if buffer.tell() > MAX_PNG:
        raise _error("blink_size", "閉じ目PNGが8 MiBの保存上限を超えました。", 413)
    return buffer.getvalue()


def save(room, request, target="desktop", slot=None):
    from contextlib import ExitStack
    from api import avatar_animation

    root = room_root(room)
    # 既存の待機画像の保存と同じロック順序で、版違いの確定を防ぐ。
    with ExitStack() as locks:
        if target == "stopwatch":
            locks.enter_context(get_file_lock(str(avatar_animation._path(room))))
        locks.enter_context(get_file_lock(str(avatar_expressions._path(root))))
        source, image = _source_for_request(room, request, target, slot)
        boxes = _boxes(image, request.eyes)
        path = _path(root, target, source["slot"])
        locks.enter_context(get_file_lock(str(path)))
        state = _saved(root, target, source["slot"])
        _check_revision(state, request)
        if request.frame == "half" or request.image is None:
            _require_closed(state, source, request)
            updated = state.copy()
        else:
            _validated_frame(request.image, image, boxes)
            updated = {
                "source_sha256": source["sha256"],
                "eyes": [eye.model_dump() for eye in request.eyes], "image": request.image,
            }
        half = request.image if request.frame == "half" else request.half_image
        if half is not None:
            _validated_frame(half, image, boxes)
            updated.update(half_image=half, aperture=request.aperture)
        previous_gaze = bool(state.get("source_sha256") == source["sha256"] and state.get("gaze"))
        updated["gaze"] = previous_gaze if request.gaze is None else request.gaze
        if target == "stopwatch" and slot == "grip":
            updated["gaze"] = False
        elif request.gaze_settings is not None:
            updated["gaze_settings"] = request.gaze_settings.model_dump(mode="json")
        elif state.get("source_sha256") == source["sha256"] and state.get("eyes") == updated["eyes"]:
            # 旧クライアントが同じ範囲で差分を作り直しても調整を保持。
            if state.get("gaze_settings"):
                updated["gaze_settings"] = state["gaze_settings"]
        updated.pop("revision", None)
        updated["revision"] = _digest(json.dumps(updated, sort_keys=True).encode())
        _atomic_json_write(str(path), updated, durable=True)
        return {"room_id": room, "revision": updated["revision"]}


def read(room, revision, frame: Frame = "closed", target="desktop", slot=None):
    root = room_root(room)
    source = _target_source(room, target, slot)
    state = _saved(root, target, source[0]["slot"]) if source else {}
    if not source or state.get("revision") != revision or state.get("source_sha256") != source[0]["sha256"]:
        raise _error("blink_not_found", "この画像の閉じ目差分はありません。", 404)
    encoded = state.get("half_image" if frame == "half" else "image")
    if not encoded:
        raise _error("blink_frame_not_found", "この画像のコマは保存されていません。", 404)
    return base64.b64decode(encoded, validate=True)
