"""旧本体と独自UIで共用する、ルームの表情動画ファイル。"""
from __future__ import annotations

from contextlib import contextmanager
import io
import os
from pathlib import Path
import re
import tempfile

import filetype
from PIL import Image

import constants
from file_lock_utils import get_file_lock

FORMATS = {".mp4": "video/mp4", ".webm": "video/webm", ".gif": "image/gif"}
MAX_UPLOAD_BYTES = 32 * 1024 * 1024
MODE_KEY = "avatar_mode"


class VideoConflict(ValueError):
    """取得後に別の画面で素材が変わった。"""


def mode_from_config(room_config: dict, common_config: dict) -> str:
    for source in (room_config.get("override_settings"), room_config, common_config):
        value = source.get(MODE_KEY) if isinstance(source, dict) else None
        if value is not None:
            return value if value in ("static", "video") else "static"
    return "static"


def directory(root: Path) -> Path:
    folder = root / constants.AVATAR_DIR
    if folder.is_symlink() or folder.resolve().parent != root.resolve():
        raise ValueError("invalid avatar directory")
    return folder


def paths(folder: Path, slot: str) -> list[Path]:
    if not re.fullmatch(r"[\w-]{1,64}", slot):
        return []
    return [folder / (slot + suffix) for suffix in FORMATS]


def candidates(folder: Path, slot: str):
    for path in paths(folder, slot):
        if not path.is_symlink() and path.is_file():
            yield path


def identity(stat: os.stat_result) -> str:
    return f"{stat.st_mtime_ns}-{stat.st_size}-{stat.st_ino}"


def asset_info(folder: Path, slot: str) -> dict:
    path = next(candidates(folder, slot), None)
    if path is None:
        return {"version": None, "media_type": None}
    return {"version": identity(path.stat()), "media_type": FORMATS[path.suffix]}


def open_asset(folder: Path, slot: str, version: str | None = None):
    for path in candidates(folder, slot):
        try:
            expected = path.stat()
            if version is not None and identity(expected) != version:
                break
            handle = path.open("rb")
        except OSError:
            continue
        actual = os.fstat(handle.fileno())
        if not folder.is_symlink() and not path.is_symlink() and identity(actual) == identity(expected):
            return handle, FORMATS[path.suffix], actual.st_size
        handle.close()
    raise FileNotFoundError("avatar video not found")


def validate(data: bytes, suffix: str) -> None:
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("32 MiBまでの動画を選んでください。")
    kind = filetype.guess(data[:8192])
    if kind is None or FORMATS.get(suffix) != kind.mime:
        raise ValueError("MP4・WebM・アニメーションGIFの形式を確認してください。")
    if suffix == ".gif":
        try:
            with Image.open(io.BytesIO(data)) as image:
                if image.format != "GIF" or image.width * image.height > 16_000_000 or not image.is_animated:
                    raise ValueError("GIF must be animated")
                image.seek(1)
                image.load()
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise ValueError("アニメーションGIFを読み込めません。") from exc


@contextmanager
def _write_lock(folder: Path, slot: str):
    lock_target = folder / (slot + ".video")
    if lock_target.with_suffix(".video.lock").is_symlink():
        raise ValueError("invalid avatar lock")
    with get_file_lock(str(lock_target)):
        yield


def save(root: Path, slot: str, suffix: str, data: bytes, *, expected: dict | None = None) -> None:
    validate(data, suffix)
    folder = directory(root)
    options = paths(folder, slot)
    if not options:
        raise ValueError("表情名を確認してください。")
    folder.mkdir(exist_ok=True)
    target = folder / (slot + suffix)
    with _write_lock(folder, slot):
        if expected is not None and asset_info(folder, slot) != expected:
            raise VideoConflict("別の画面で動画が更新されました。")
        if any(path.is_symlink() or (path.exists() and not path.is_file()) for path in options):
            raise ValueError("動画の保存先を確認できません。")
        # 保存が確定するまで従来のファイルを残す。形式の変更時は同じ表情の動画だけを差し替える。
        fd, temporary = tempfile.mkstemp(dir=folder, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, target)
            for path in options:
                if path != target:
                    path.unlink(missing_ok=True)
        finally:
            Path(temporary).unlink(missing_ok=True)


def save_file(root: Path, slot: str, path: str) -> None:
    source = Path(path)
    with source.open("rb") as handle:
        data = handle.read(MAX_UPLOAD_BYTES + 1)
    save(root, slot, source.suffix.lower(), data)
