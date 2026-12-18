"""CAS-aware editor for the shared ``world_settings.txt`` format.

The legacy world builder rewrites a parsed dictionary.  That is convenient for
the first screen, but it also discards comments, ordering, and sections the
screen does not know about.  This module keeps the legacy path resolver and
parser for reads while applying structured changes to the original text under
the existing file lock.

The public functions deliberately return plain dictionaries so both the legacy
Gradio UI and the desktop UI can use them without importing Gradio.
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Any, Mapping

import constants
import room_manager
import utils
from file_lock_utils import _atomic_text_write, get_file_lock


class WorldSettingsError(RuntimeError):
    """Base error for world settings reads and writes."""


class WorldSettingsPathError(WorldSettingsError):
    """The existing room path resolver could not resolve a settings file."""

    code = "world_settings_path"


class WorldSettingsConflictError(WorldSettingsError):
    """The file changed, or resolved to another path, after the UI loaded it."""

    code = "world_settings_conflict"

    def __init__(self, expected_version: str, current: Mapping[str, Any]):
        self.expected_version = expected_version
        self.current = dict(current)
        super().__init__(
            "world_settings.txt が別の画面で更新されました。編集中の内容は保持したまま再読込してください。"
        )


class WorldSettingsValidationError(WorldSettingsError):
    """A structured operation contains an invalid name or operation."""

    code = "world_settings_invalid"


class WorldSettingsNotFoundError(WorldSettingsValidationError):
    """A structured operation targeted an area/place that does not exist."""

    code = "world_settings_not_found"


_AREA_RE = re.compile(
    r"(?m)^(?P<indent>[^\S\r\n]*)##(?!#) +(?P<name>[^\r\n]+)(?P<eol>\r?\n|$)"
)
_PLACE_RE = re.compile(
    r"(?m)^(?P<indent>[^\S\r\n]*)###(?!#) +(?P<name>[^\r\n]+)(?P<eol>\r?\n|$)"
)
_NAME_RE = re.compile(r"[^\r\n]+")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _resolve_path(room_name: str) -> Path:
    if not room_name:
        raise WorldSettingsPathError("ルームが選択されていません。")
    # The read-only resolver avoids the legacy ensure_room_files repair side
    # effect during GET.  Missing files are represented by an empty snapshot.
    path = room_manager.get_world_settings_path(room_name, ensure_files=False)
    if not path:
        raise WorldSettingsPathError(f"ルーム '{room_name}' の世界設定ファイルを解決できません。")
    resolved = Path(path)
    # A symlink here would let a room-scoped edit write outside the resolved
    # world-settings file.  Existing deployments use a regular file; reject a
    # symlink instead of following it silently.
    if resolved.is_symlink():
        raise OSError(f"世界設定ファイルがシンボリックリンクのため保存できません: {resolved}")
    # Keep the resolver's result inside the configured room store.  This also
    # catches a symlinked ``spaces``/room directory whose target escaped the
    # room store, while allowing the configured store itself to be a symlink.
    store_root_path = Path(constants.ROOMS_DIR)
    lexical_room = store_root_path / room_name
    if lexical_room.is_symlink():
        raise OSError(f"対象ルームがシンボリックリンクのため保存できません: {lexical_room}")
    if _has_symlink_component(resolved, store_root_path):
        raise OSError(f"世界設定ファイルの親ディレクトリがシンボリックリンクのため保存できません: {resolved}")
    store_root = store_root_path.resolve(strict=False)
    target_room = lexical_room.resolve(strict=False)
    resolved_target = resolved.resolve(strict=False)
    try:
        target_room.relative_to(store_root)
        resolved_target.relative_to(target_room)
    except ValueError as exc:
        raise OSError(f"世界設定ファイルが対象ルームの保存領域外です: {resolved}") from exc
    return resolved


def _has_symlink_component(path: Path, root: Path) -> bool:
    """Detect symlinked room/spaces components without following them."""
    root_abs = root.absolute()
    path_abs = path.absolute()
    try:
        relative = path_abs.relative_to(root_abs)
    except ValueError:
        return False
    current = root_abs
    for component in relative.parts:
        current = current / component
        if current.is_symlink():
            return True
    return False


def _version(path: Path, raw: str, exists: bool) -> str:
    # Include the resolved path.  A room override appearing/disappearing must
    # not make an old screen silently overwrite a newly resolved shared file.
    digest = hashlib.sha256()
    digest.update(os.path.normcase(str(path)).encode("utf-8"))
    digest.update(b"\0")
    digest.update(b"1" if exists else b"0")
    digest.update(b"\0")
    digest.update(raw.encode("utf-8"))
    return digest.hexdigest()


def _empty_snapshot(
    room_name: str,
    path: Path,
    raw: str,
    data: Mapping[str, Any],
    *,
    exists: bool | None = None,
) -> dict[str, Any]:
    data_copy = {str(area): dict(places) for area, places in data.items()}
    if exists is None:
        exists = _path_exists(path)
    return {
        "room_id": room_name,
        "exists": exists,
        "raw": raw,
        "areas": data_copy,
        "version": _version(path, raw, exists),
    }


def _path_exists(path: Path) -> bool:
    """Return false only for a genuinely missing path.

    ``Path.exists()`` can turn permission/IO errors into a false result on
    some Python/OS combinations.  Treat those errors as failures so a broken
    read can never be mistaken for an empty document and overwritten.
    """
    try:
        path.stat()
    except FileNotFoundError:
        return False
    return True


def _parse_current(path: Path) -> dict[str, Any]:
    """Use the canonical legacy parser for the current resolved file."""
    if not _path_exists(path):
        return {}
    parsed = utils.parse_world_file(str(path))
    if not isinstance(parsed, dict):
        return {}
    return parsed


def _read_text_preserving_newlines(path: Path) -> str:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return handle.read()


def get_world_settings(room_name: str) -> dict[str, Any]:
    """Return a snapshot suitable for a UI ``gr.State`` value.

    The raw text is read under the canonical per-file lock.  The parser is the
    existing ``utils.parse_world_file`` implementation, preserving its legacy
    interpretation of headings and multiline place descriptions.
    """
    path = _resolve_path(room_name)
    # Keep raw and parsed areas under one lock.  Otherwise a second tab could
    # replace the file between the two reads and the returned version would be
    # attached to the wrong structure.
    if not _path_exists(path.parent):
        return _empty_snapshot(room_name, path, "", {}, exists=False)
    lock = get_file_lock(path.as_posix())
    with lock:
        exists = _path_exists(path)
        raw = _read_text_preserving_newlines(path) if exists else ""
        data = _parse_current(path) if exists else {}
        return _empty_snapshot(room_name, path, raw, data, exists=exists)


def _line_ending(raw: str) -> str:
    return "\r\n" if "\r\n" in raw else "\n"


def _validate_name(value: str, label: str) -> str:
    name = str(value or "").strip()
    if (
        not name
        or not _NAME_RE.fullmatch(name)
        or _CONTROL_RE.search(name)
        or name.startswith("__")
    ):
        raise WorldSettingsValidationError(
            f"{label}名が空、制御文字/改行を含む、または予約済みの __ で始まっています。"
        )
    return name


def _headings(raw: str) -> list[tuple[str, re.Match[str]]]:
    found: list[tuple[str, re.Match[str]]] = []
    for match in _AREA_RE.finditer(raw):
        found.append(("area", match))
    for match in _PLACE_RE.finditer(raw):
        found.append(("place", match))
    return sorted(found, key=lambda entry: entry[1].start())


def _area_block(raw: str, area: str) -> tuple[re.Match[str], int, int] | None:
    headings = _headings(raw)
    areas = [(kind, match) for kind, match in headings if kind == "area"]
    for index, (_kind, match) in enumerate(areas):
        if match.group("name").strip() != area:
            continue
        end = areas[index + 1][1].start() if index + 1 < len(areas) else len(raw)
        return match, match.end(), end
    return None


def _place_block(raw: str, area: str, place: str) -> tuple[re.Match[str], int, int] | None:
    block = _area_block(raw, area)
    if block is None:
        return None
    _area_heading, body_start, area_end = block
    candidates = [m for kind, m in _headings(raw) if kind == "place" and body_start <= m.start() < area_end]
    for index, match in enumerate(candidates):
        if match.group("name").strip() != place:
            continue
        end = candidates[index + 1].start() if index + 1 < len(candidates) else area_end
        return match, match.end(), end
    return None


def _assert_unambiguous(raw: str) -> None:
    """Reject duplicate headings before a structured edit can pick one."""
    seen_areas: set[str] = set()
    places_by_area: dict[str, set[str]] = {}
    current_area: str | None = None
    for kind, match in _headings(raw):
        name = match.group("name").strip()
        if kind == "area":
            if name in seen_areas:
                raise WorldSettingsValidationError(f"エリア '{name}' が重複しているため構造化保存できません。")
            seen_areas.add(name)
            places_by_area[name] = set()
            current_area = name
        elif current_area is not None:
            if name in places_by_area[current_area]:
                raise WorldSettingsValidationError(
                    f"エリア '{current_area}' 内の場所 '{name}' が重複しているため構造化保存できません。"
                )
            places_by_area[current_area].add(name)


def _assert_content_has_no_headings(content: str) -> None:
    for line in str(content or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("## ") or stripped.startswith("### "):
            raise WorldSettingsValidationError(
                "場所の本文にエリア/場所見出しを含める場合はRAW編集を使用してください。"
            )


def _render_place_body(content: str, eol: str, existing_body: str = "") -> str:
    # Keep the editor's exact text except for the line-ending convention and a
    # final delimiter needed before the next Markdown heading.
    value = str(content or "").replace("\r\n", "\n").replace("\r", "\n")
    value = value.rstrip("\n")
    # Preserve the untouched section's separator before the next heading.  A
    # hand-written file commonly uses one blank line (two line endings), and
    # replacing it with a single delimiter makes unrelated formatting drift.
    normalized_existing = existing_body.replace("\r\n", "\n").replace("\r", "\n")
    trailing = len(normalized_existing) - len(normalized_existing.rstrip("\n"))
    return value.replace("\n", eol) + eol * max(1, trailing)


def _append_block(raw: str, block: str, eol: str) -> str:
    if not raw:
        return block
    separator = "" if raw.endswith(("\n", "\r")) else eol
    return raw + separator + block


def _structured_edit(raw: str, operation: str, area: str, place: str, content: str) -> str:
    eol = _line_ending(raw)
    operation = str(operation or "").strip().lower()
    _assert_unambiguous(raw)

    if operation in {"upsert_place", "delete_place"}:
        area = _validate_name(area, "エリア")
        place = _validate_name(place, "場所")
        existing = _place_block(raw, area, place)
        if operation != "delete_place":
            _assert_content_has_no_headings(content)
        if operation == "delete_place":
            if existing is None:
                raise WorldSettingsNotFoundError(f"場所 '{place}' がエリア '{area}' にありません。")
            heading, body_start, body_end = existing
            return raw[: heading.start()] + raw[body_end:]
        if existing is not None:
            heading, body_start, body_end = existing
            return raw[:body_start] + _render_place_body(content, eol, raw[body_start:body_end]) + raw[body_end:]
        area_block = _area_block(raw, area)
        block = f"### {place}{eol}" + _render_place_body(content, eol)
        if area_block is None:
            # Upsert is useful for a fresh file and creates the requested area.
            area_block_text = f"## {area}{eol}{eol}" + block
            return _append_block(raw, area_block_text, eol)
        _heading, _body_start, area_end = area_block
        prefix = raw[:area_end]
        separator = "" if prefix.endswith(("\n", "\r")) else eol
        return prefix + separator + block + raw[area_end:]

    if operation == "add_area":
        area = _validate_name(area, "エリア")
        if _area_block(raw, area) is not None:
            raise WorldSettingsValidationError(f"エリア '{area}' は既に存在します。")
        return _append_block(raw, f"## {area}{eol}{eol}", eol)

    raise WorldSettingsValidationError(f"未対応の世界設定操作です: {operation}")


def save_world_settings(
    room_name: str,
    expected_version: str | None,
    operation: str,
    *,
    area: str = "",
    place: str = "",
    content: str = "",
    raw: str | None = None,
    backup_before_write: bool = False,
) -> dict[str, Any]:
    """Apply one structured/RAW edit with an atomic compare-and-swap.

    ``expected_version`` is mandatory, including for an initially absent file:
    callers must first load a snapshot.  A conflict raises
    :class:`WorldSettingsConflictError` and never changes the file or caller's
    draft.  On success a fresh snapshot is returned.
    """
    if not isinstance(expected_version, str) or not expected_version:
        raise WorldSettingsConflictError("", get_world_settings(room_name))
    path = _resolve_path(room_name)
    if not _path_exists(path.parent):
        path.parent.mkdir(parents=True, exist_ok=True)
    lock = get_file_lock(path.as_posix())
    with lock:
        current_exists = _path_exists(path)
        current_raw = _read_text_preserving_newlines(path) if current_exists else ""
        current_data = _parse_current(path) if current_exists else {}
        current = _empty_snapshot(room_name, path, current_raw, current_data, exists=current_exists)
        if expected_version != current["version"]:
            raise WorldSettingsConflictError(expected_version, current)
        if str(operation or "").strip().lower() == "raw":
            updated_raw = "" if raw is None else str(raw)
        else:
            updated_raw = _structured_edit(current_raw, operation, area, place, content)
        # An explicit empty RAW save still creates a missing file, allowing a
        # room with no world file to establish an empty shared document.
        if updated_raw != current_raw or not current_exists:
            if backup_before_write and current_exists:
                room_manager.create_backup(room_name, "world_setting")
            _atomic_text_write(path.as_posix(), updated_raw, encoding="utf-8", newline="")
        saved_exists = True
        saved_data = _parse_current(path) if saved_exists else {}
        return _empty_snapshot(room_name, path, updated_raw, saved_data, exists=saved_exists)


__all__ = [
    "WorldSettingsConflictError",
    "WorldSettingsError",
    "WorldSettingsNotFoundError",
    "WorldSettingsPathError",
    "WorldSettingsValidationError",
    "get_world_settings",
    "save_world_settings",
]
