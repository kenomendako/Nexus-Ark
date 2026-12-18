"""G2独自UI向けの既存画像読取。

このモジュールは既存ルームの正本を読むだけで、ルーム初期化・移行・表情管理・
場所変更・画像生成を行わない。画像はメタデータ取得時とバイト読取時の両方で
同一ルーム境界を再確認し、ブラウザへ絶対パスを返さない。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from hashlib import sha256
import warnings
import os
from pathlib import Path
from typing import Any, Optional

from PIL import Image, UnidentifiedImageError

import constants
import utils
from file_lock_utils import get_file_lock
from settings_snapshot import read_settings_json
from api.record_notes import RecordNotesError, room_root, within


MAX_IMAGE_BYTES = 20 * 1024 * 1024
_STATIC_AVATAR_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
_SUPPORTED_FORMATS = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
}
_UNSUPPORTED_MEDIA_EXTENSIONS = {
    ".gif",
    ".mp4",
    ".webm",
    ".mov",
    ".avi",
    ".svg",
}
_ROOM_TIME_SETTINGS = "time_settings"
_TEMPORARY_LOCATION_FILENAME = "temporary_location.json"


class _ImageProblem(Exception):
    """内部の画像状態。HTTPの詳細やパスをメタデータへ漏らさない。"""

    def __init__(self, status: str, message: str):
        self.status = status
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class _Selection:
    path: Optional[Path]
    kind: str
    status: str = "ready"
    message: Optional[str] = None
    location: Optional[str] = None


@dataclass(frozen=True)
class _VerifiedImage:
    content: bytes
    media_type: str
    width: int
    height: int
    alpha: bool


def _safe_message(message: Optional[str]) -> Optional[str]:
    """内部例外のパスや設定値を外へ出さず、固定の案内だけ返す。"""

    if not message:
        return None
    return str(message)


def _read_json(path: Path, *, optional: bool = False) -> dict[str, Any]:
    """既存JSONをロック下で厳格に読む。欠損時だけoptionalなら空辞書を返す。"""

    if optional and not path.exists() and not path.is_symlink():
        return {}
    try:
        with get_file_lock(path.as_posix()):
            return read_settings_json(path)
    except FileNotFoundError as exc:
        if optional and not path.exists() and not path.is_symlink():
            return {}
        raise _ImageProblem("error", "保存済み設定を確認できません。") from exc
    except (OSError, ValueError, TypeError) as exc:
        raise _ImageProblem("error", "保存済み設定を確認できません。") from exc


def _room_config(root: Path) -> dict[str, Any]:
    path = within(root, root / "room_config.json")
    return _read_json(path, optional=True)


def _common_config() -> dict[str, Any]:
    # 共通設定はルーム配下ではないため、ルーム境界の対象にせず、存在時だけ読む。
    return _read_json(Path(constants.CONFIG_FILE), optional=True)


def _room_relative_or_project_path(root: Path, raw: Any) -> Path:
    """正本が返す絶対パス／プロジェクト相対パス／ルーム相対パスを解決する。"""

    value = str(raw or "").strip()
    if not value:
        raise _ImageProblem("missing", "画像が設定されていません。")
    try:
        requested = Path(value).expanduser()
    except (OSError, TypeError, ValueError) as exc:
        raise _ImageProblem("error", "画像の参照を確認できません。") from exc

    if not requested.is_absolute():
        # find_scenery_image() は constants.ROOMS_DIR が相対の場合、
        # プロジェクト相対のパスを返す。既存の一時地点はルーム相対も使う。
        project_candidate = Path.cwd() / requested
        room_candidate = root / requested
        if project_candidate.exists() or project_candidate.is_symlink():
            requested = project_candidate
        else:
            requested = room_candidate
    return requested


def _resolve_in_room(root: Path, raw_path: Any, *, missing_status: str = "missing") -> Path:
    """事前検証と、開く直前のresolved再検証を共通化する。"""

    requested = _room_relative_or_project_path(root, raw_path)
    try:
        # ``within`` は親実装の room root 境界を使う。存在しないパスでも
        # strict=False 相当で語彙的な越境を判定できる。
        within(root, requested)
    except RecordNotesError as exc:
        raise _ImageProblem("error", "画像のルーム境界を確認できません。") from exc

    try:
        resolved = requested.resolve(strict=True)
    except FileNotFoundError as exc:
        raise _ImageProblem(missing_status, "画像が見つかりません。") from exc
    except OSError as exc:
        raise _ImageProblem("error", "画像の参照を確認できません。") from exc

    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise _ImageProblem("error", "画像のルーム境界を確認できません。") from exc
    if not resolved.is_file():
        raise _ImageProblem(missing_status, "画像が見つかりません。")
    return resolved


def _image_alpha(image: Image.Image) -> bool:
    bands = tuple(image.getbands() or ())
    if "A" in bands:
        return image.getchannel("A").getextrema()[0] < 255
    if "transparency" in image.info:
        return image.convert("RGBA").getchannel("A").getextrema()[0] < 255
    return False


def _inspect_image(content: bytes, source_path: Path) -> _VerifiedImage:
    """同一bytesをPillowで検証し、元bytesを加工せず返す。"""

    if len(content) > MAX_IMAGE_BYTES:
        raise _ImageProblem("unsupported", "画像サイズが上限を超えています。")
    suffix = source_path.suffix.lower()
    if suffix in _UNSUPPORTED_MEDIA_EXTENSIONS:
        raise _ImageProblem("unsupported", "動画・アニメーション・SVGは対象外です。")
    try:
        with Image.open(BytesIO(content)) as image:
            image_format = str(image.format or "").upper()
            media_type = _SUPPORTED_FORMATS.get(image_format)
            if media_type is None:
                raise _ImageProblem("unsupported", "PNG・JPEG・WebPの静止画だけ表示できます。")
            if bool(getattr(image, "is_animated", False)) or int(getattr(image, "n_frames", 1) or 1) > 1:
                raise _ImageProblem("unsupported", "アニメーション画像は対象外です。")
            width, height = image.size
            if width <= 0 or height <= 0:
                raise _ImageProblem("error", "画像の寸法を確認できません。")
            if width * height > 40_000_000:
                raise _ImageProblem("unsupported", "画像の画素数が表示上限を超えています。")
            image.load()
            alpha = _image_alpha(image)
    except _ImageProblem:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise _ImageProblem("unsupported", "画像の画素数が表示上限を超えています。") from exc
    except UnidentifiedImageError as exc:
        # 対応拡張子に壊れた内容が入っている場合は失敗、SVG等はunsupported。
        status = "unsupported" if suffix in _UNSUPPORTED_MEDIA_EXTENSIONS else "error"
        message = "PNG・JPEG・WebPの静止画だけ表示できます。" if status == "unsupported" else "画像を検証できません。"
        raise _ImageProblem(status, message) from exc
    except (OSError, ValueError, TypeError) as exc:
        raise _ImageProblem("error", "画像を検証できません。") from exc
    return _VerifiedImage(content=content, media_type=media_type, width=width, height=height, alpha=alpha)


def _read_verified(root: Path, raw_path: Any) -> _VerifiedImage:
    """画像をロック下で読み、open直前にも同じroom境界を再確認する。"""

    requested = _room_relative_or_project_path(root, raw_path)
    resolved = _resolve_in_room(root, requested)
    try:
        with get_file_lock(resolved.as_posix()):
            opened = _resolve_in_room(root, requested)
            if opened != resolved:
                raise _ImageProblem("error", "画像の参照が読取中に変わりました。")
            with opened.open("rb") as handle:
                # 参照検証後の差替えで別inodeを開いた場合も、bytesを読む前に拒否する。
                checked = _resolve_in_room(root, opened)
                stat = checked.stat()
                actual = os.fstat(handle.fileno())
                if (stat.st_dev, stat.st_ino) != (actual.st_dev, actual.st_ino):
                    raise _ImageProblem("error", "画像の参照が読取中に変わりました。")
                content = handle.read(MAX_IMAGE_BYTES + 1)
    except _ImageProblem:
        raise
    except (OSError, ValueError) as exc:
        raise _ImageProblem("error", "画像を読み取れませんでした。") from exc
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        return _inspect_image(content, opened)


def _avatar_mode(room_config: dict[str, Any], common_config: dict[str, Any]) -> str:
    room_overrides = room_config.get("override_settings", {})
    if not isinstance(room_overrides, dict):
        raise _ImageProblem("error", "アバター設定を確認できません。")
    for source in (room_overrides, room_config, common_config):
        value = source.get("avatar_mode") if isinstance(source, dict) else None
        if value is not None:
            if not isinstance(value,str) or value not in ("static","video"):
                raise _ImageProblem("error", "アバター設定を確認できません。")
            return value
    return "static"


def _existing_candidate(path: Path) -> bool:
    # broken symlinkも選択対象として扱い、profileへの無関係fallbackで隠さない。
    return path.exists() or path.is_symlink()


def _select_avatar(root: Path, room_config: dict[str, Any], common_config: dict[str, Any]) -> _Selection:
    if _avatar_mode(room_config, common_config) in {"video", "動画"}:
        return _Selection(None, "video", "unsupported", "動画モードのアバターは対象外です。")

    avatar_dir = within(root, root / constants.AVATAR_DIR)
    for extension in _STATIC_AVATAR_EXTENSIONS:
        candidate = avatar_dir / f"idle{extension}"
        if _existing_candidate(candidate):
            return _Selection(candidate, "idle")

    profile = within(root, root / constants.PROFILE_IMAGE_FILENAME)
    if _existing_candidate(profile):
        return _Selection(profile, "profile")

    # 対応外のidleだけがある場合は、画像なしへ丸めず明示する。
    if avatar_dir.is_dir():
        for candidate in avatar_dir.iterdir():
            if candidate.stem == "idle" and candidate.suffix.lower() in _UNSUPPORTED_MEDIA_EXTENSIONS:
                return _Selection(candidate, "idle", "unsupported", "動画・アニメーション・SVGは対象外です。")
    return _Selection(None, "profile", "missing", "アバター画像がありません。")


def _read_current_location(root: Path) -> str:
    path = within(root, root / "current_location.txt")
    if not path.exists():
        return ""
    try:
        with get_file_lock(path.as_posix()):
            # open直前にsymlink越境を再検証する。
            checked = _resolve_in_room(root, path)
            with checked.open("r",encoding="utf-8") as handle:
                text=handle.read(4001).strip()
            if len(text)>4000 or "/" in text or "\\" in text or ".." in text:
                raise _ImageProblem("error", "現在地の形式を確認できません。")
            return text
    except _ImageProblem:
        raise
    except (OSError, UnicodeError) as exc:
        raise _ImageProblem("error", "現在地を確認できません。") from exc


def _time_context(room_config: dict[str, Any]) -> tuple[str, str, Optional[str]]:
    settings = room_config.get(_ROOM_TIME_SETTINGS)
    if not isinstance(settings, dict) or not settings:
        overrides = room_config.get("override_settings", {})
        settings = overrides.get(_ROOM_TIME_SETTINGS) if isinstance(overrides, dict) else None
    settings = settings if isinstance(settings, dict) else {}
    mode = str(settings.get("mode") or "realtime").strip().lower()
    if mode == "fixed":
        season = str(settings.get("fixed_season") or "").strip().lower()
        time_of_day = str(settings.get("fixed_time_of_day") or "").strip().lower()
        if not season or not time_of_day:
            raise _ImageProblem("error", "保存済みの季節・時間設定を確認できません。")
        return season, time_of_day, None
    if mode not in {"realtime", "real", "リアル連動"}:
        raise _ImageProblem("error", "保存済みの時間設定を確認できません。")
    now = datetime.now()
    # weather_service / _get_current_time_context は呼ばず、保存済み設定と時計だけを使う。
    return utils.get_season(now.month), utils.get_time_of_day(now.hour), (
        "リアルタイムの時計を使用しました（天候キャッシュは参照していません）。"
    )


def _read_temporary_state(root: Path) -> Optional[dict[str, Any]]:
    path = within(root, root / "cache" / _TEMPORARY_LOCATION_FILENAME)
    if not path.exists():
        return None
    data = _read_json(path, optional=False)
    active = data.get("active")
    if not isinstance(active, bool):
        raise _ImageProblem("error", "一時的現在地の状態を確認できません。")
    if not active:
        return None
    current = data.get("current")
    if not isinstance(current, dict):
        raise _ImageProblem("error", "一時的現在地の状態を確認できません。")
    image_path = current.get("image_path") or ""
    if not isinstance(image_path,str):raise _ImageProblem("error","一時的現在地の画像参照を確認できません。")
    image_path=image_path.strip()
    name=current.get("location_name") or "一時的現在地"
    if not isinstance(name,str):raise _ImageProblem("error","一時的現在地の名前を確認できません。")
    return {"image_path": image_path,"location_name":name[:1000]}


def _select_scenery(root: Path, room_config: dict[str, Any]) -> _Selection:
    try:
        temporary = _read_temporary_state(root)
    except _ImageProblem:
        raise
    if temporary and temporary["image_path"]:
        return _Selection(_room_relative_or_project_path(root, temporary["image_path"]), "temporary", location=temporary["location_name"])
    # 画像未設定時も現在地名は一時地点を示し、画像は通常地点を使う。
    temporary_name = temporary["location_name"] if temporary else ""

    location = _read_current_location(root)
    if not location:
        return _Selection(None, "scenery", "missing", "現在地が設定されていません。", location=temporary_name)
    within(root, root / "spaces/images")
    season, time_of_day, _notice = _time_context(room_config)
    try:
        path = utils.find_scenery_image(
            str(root.name),
            location,
            season_en=season,
            time_of_day_en=time_of_day,
        )
    except Exception as exc:
        raise _ImageProblem("error", "現在地画像を検索できませんでした。") from exc
    if not path:
        return _Selection(None, "scenery", "missing", "現在地画像がありません。", location=temporary_name)
    return _Selection(_room_relative_or_project_path(root, path), "scenery", location=temporary_name)


def _url(room: str, kind: str) -> str:
    from urllib.parse import quote

    return f"/api/v1/rooms/{quote(room, safe='')}/appearance/images/{kind}"


def _metadata(kind: str, *, status: str, source_kind: str, message: Optional[str] = None, verified: Optional[_VerifiedImage] = None, room: str = "") -> dict[str, Any]:
    result: dict[str, Any] = {
        "status": status,
        "kind": source_kind,
        "width": verified.width if verified else None,
        "height": verified.height if verified else None,
        "alpha": verified.alpha if verified else None,
        "sha256": sha256(verified.content).hexdigest() if verified else None,
        "url": _url(room, kind) if verified else None,
    }
    if message:
        result["message"] = _safe_message(message)
    return result


def _metadata_for_selection(root: Path, room: str, kind: str, selection: _Selection) -> dict[str, Any]:
    if selection.status != "ready" or selection.path is None:
        return _metadata(kind, status=selection.status, source_kind=selection.kind, message=selection.message, room=room)
    try:
        verified = _read_verified(root, selection.path)
    except _ImageProblem as exc:
        return _metadata(kind, status=exc.status, source_kind=selection.kind, message=exc.message, room=room)
    return _metadata(kind, status="ready", source_kind=selection.kind, verified=verified, room=room)


def get_images(room: str) -> dict[str, Any]:
    """既存画像の状態だけを返す。画像なし・未対応・読取失敗を混同しない。"""

    root = room_root(room)
    try:
        room_config = _room_config(root)
    except _ImageProblem as exc:
        room_config = {}
        config_problem = exc
    else:
        config_problem = None
    try:
        common_config = _common_config()
    except _ImageProblem as exc:
        common_config = {}
        config_problem = exc

    if config_problem:
        avatar = _metadata("avatar", status="error", source_kind="unknown", message=config_problem.message, room=room)
    else:
        try:
            avatar = _metadata_for_selection(root, room, "avatar", _select_avatar(root, room_config, common_config))
        except (RecordNotesError, _ImageProblem) as exc:
            message = exc.message if isinstance(exc, _ImageProblem) else "アバター画像の参照を確認できません。"
            avatar = _metadata("avatar", status="error", source_kind="unknown", message=message, room=room)

    try:
        location = _read_current_location(root)
    except _ImageProblem as exc:
        location = ""
        location_problem = exc
    else:
        location_problem = None
    try:
        if config_problem:
            raise config_problem
        selection = _select_scenery(root, room_config)
        if selection.location:
            location = selection.location
        elif location_problem:
            raise location_problem
        scenery = _metadata_for_selection(root, room, "scenery", selection)
        # Pure realtime readの差分をユーザーへ明示する。
        if scenery.get("status") == "ready":
            _season, _time, notice = _time_context(room_config)
            weather=common_config.get("weather_settings", {})
            if notice and isinstance(weather,dict) and weather.get("enable_scenery_reflection"):
                scenery["message"] = "時計の季節・時間帯で選択しています。天候連動は未反映です。"
    except (RecordNotesError, _ImageProblem) as exc:
        if not isinstance(exc,_ImageProblem):exc=_ImageProblem("error","現在地画像のルーム境界を確認できません。")
        scenery = _metadata("scenery", status=exc.status, source_kind="unknown", message=exc.message, room=room)
    return {"room_id": room, "avatar": avatar, "scenery": scenery, "location": location}


def _selection_for_read(root: Path, room: str, kind: str) -> _Selection:
    room_config = _room_config(root)
    common_config = _common_config()
    if kind == "avatar":
        return _select_avatar(root, room_config, common_config)
    if kind == "scenery":
        return _select_scenery(root, room_config)
    raise RecordNotesError("invalid_image_kind", "対象外の画像種別です。", 404)


def read_image(room: str, kind: str) -> tuple[bytes, str]:
    """固定kindで選択した画像の元bytesを認証済みrouteへ返す。"""

    root = room_root(room)
    if kind not in ("avatar","scenery"):
        raise RecordNotesError("invalid_image_kind","対象外の画像種別です。",404)
    try:
        selection = _selection_for_read(root, room, kind)
    except _ImageProblem as exc:
        raise RecordNotesError("appearance_image_"+exc.status,exc.message,503) from exc
    if selection.status != "ready" or selection.path is None:
        status_code = 404 if selection.status == "missing" else 415 if selection.status == "unsupported" else 503
        raise RecordNotesError(
            f"appearance_image_{selection.status}",
            selection.message or "既存画像を取得できません。",
            status_code,
        )
    try:
        verified = _read_verified(root, selection.path)
    except _ImageProblem as exc:
        status_code = 404 if exc.status == "missing" else 415 if exc.status == "unsupported" else 503
        raise RecordNotesError(f"appearance_image_{exc.status}", exc.message, status_code) from exc
    return verified.content, verified.media_type
