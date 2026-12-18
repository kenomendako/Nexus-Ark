"""配布版オリヴェ専用。瞬きの共通画素を配布時だけ省き、通常の保存形式へ戻す。"""
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path

from PIL import Image, ImageChops

SAMPLE = Path("assets/sample_persona/Olivie")
EXPRESSIONS = "desktop_avatar_expressions.json"
DEPTH = Path("cache/avatar_depth")
SLOTS = ("idle", "thinking", "joy", "anxious", "sadness", "anger")


def blink_name(slot):
    return "desktop_avatar_blink_" + hashlib.sha256(slot.encode()).hexdigest() + ".json"


def _rgba(encoded):
    with Image.open(BytesIO(base64.b64decode(encoded, validate=True))) as image:
        return image.convert("RGBA")


def _png(image):
    data = BytesIO()
    image.save(data, "PNG")
    return base64.b64encode(data.getvalue()).decode("ascii")


def pack_blink(saved, asset):
    """通常の閉じ目・半目を、変更矩形の可逆PNGにする。"""
    original = _rgba(asset["data"])
    packed = saved.copy()
    for key in ("image", "half_image"):
        if key not in saved:
            continue
        frame = _rgba(saved[key])
        if frame.size != original.size or ImageChops.difference(frame.getchannel("A"), original.getchannel("A")).getbbox():
            raise ValueError("invalid blink canvas")
        box = ImageChops.difference(original, frame).convert("RGB").getbbox() or (0, 0, 1, 1)
        packed.pop(key)
        packed[key + "_patch"] = [box, _png(frame.crop(box)), hashlib.sha256(frame.tobytes()).hexdigest()]
    return packed


def unpack_blink(saved, asset):
    if saved["source_sha256"] != asset["sha256"]:
        raise ValueError("stale sample blink")
    if "image_patch" not in saved:
        return saved
    result = saved.copy()
    original = _rgba(asset["data"])
    for key in ("image", "half_image"):
        if key + "_patch" in result:
            box, image, digest = result.pop(key + "_patch")
            frame = original.copy()
            frame.paste(_rgba(image), tuple(box))
            if hashlib.sha256(frame.tobytes()).hexdigest() != digest:
                raise ValueError("sample blink pixel mismatch")
            result[key] = _png(frame)
    result.pop("revision", None)
    result["revision"] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result


def expand_installed_blinks(root):
    """初回展開先だけを書き換える。開発用の非圧縮素材も受け付ける。"""
    root = Path(root)
    if not (root / EXPRESSIONS).is_file():
        return
    images = json.loads((root / EXPRESSIONS).read_bytes())["images"]
    for slot, asset in images.items():
        path = root / blink_name(slot)
        if path.is_file():
            saved = json.loads(path.read_bytes())
            if "image_patch" in saved:
                path.write_text(json.dumps(unpack_blink(saved, asset)), encoding="utf-8")
