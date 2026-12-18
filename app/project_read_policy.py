"""ペルソナ本人の一覧・本文読み取りに共通の認可。"""
import json
import os
import stat
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

import config_manager
import constants
from tools.path_policy import resolve_project_path, should_exclude_path

KEY = "persona_project_read"
TOOLS = {"list_project_files", "read_project_file"}
_context = ContextVar("persona_project_read_context", default=None)


@contextmanager
def execution(room, *, autonomous=False, owner_conversation=False):
    mode = "autonomous" if autonomous else "conversation" if owner_conversation else None
    token = _context.set((room, mode))
    try:
        yield
    finally:
        _context.reset(token)


def settings(room):
    if not isinstance(room,str) or not room or room in {".",".."} or any(c in room for c in "/\\:\0"):
        raise ValueError("ルームを確認できません。")
    directory = Path(constants.ROOMS_DIR) / room
    if not directory.is_dir():
        raise ValueError("ルームを確認できません。")
    effective = config_manager.get_effective_settings(room)
    explorer = effective.get("project_explorer") or {}
    configured = (room_record(room).get(KEY) or {})
    legacy = "deny"
    if "autonomous" not in configured:
        try:
            policy = json.loads((directory / "memory" / "capability_policy.json").read_text(encoding="utf-8"))
            legacy = (policy.get("categories", {}).get("developer") or {}).get("mode", "deny")
        except (FileNotFoundError, ValueError, AttributeError):
            pass
    return explorer, {
        "conversation": bool(str(explorer.get("root_path") or "").strip()),
        "autonomous": configured.get("autonomous", legacy == "allow") is True,
    }


def room_record(room):
    from settings_snapshot import read_settings_json
    try:
        return read_settings_json(Path(constants.ROOMS_DIR) / room / "room_config.json").get("override_settings") or {}
    except FileNotFoundError:
        return {}


def _target(root, explorer, relative):
    candidate = root / relative if relative else root
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("探索先の外は読み取れません。")
    if relative and candidate != resolved:
        raise ValueError("探索先からの相対パスを指定してください。リンクは読み取れません。")
    if should_exclude_path(resolved, root, explorer.get("exclude_dirs"), explorer.get("exclude_files")):
        raise ValueError("このパスは除外設定の対象です。")
    return resolved


def authorize(room, tool, relative=None):
    if tool not in TOOLS:
        raise ValueError("許可の対象はプロジェクトの一覧と本文の読み取りです。")
    context = _context.get()
    if not context or context[0] != room or not context[1]:
        raise ValueError("読み取りを許可できる実行元とルームを確認できません。")
    explorer, allowed = settings(room)
    if not allowed[context[1]]:
        raise ValueError("この場面のプロジェクト読み取りは許可されていません。")
    raw_root = str(explorer.get("root_path") or "").strip()
    if not raw_root:
        raise ValueError("探索先フォルダーが設定されていません。")
    root = resolve_project_path(raw_root)
    if not root.is_dir():
        raise ValueError("探索先フォルダーを確認できません。")
    if tool == "read_project_file" and not relative:
        raise ValueError("対象ファイルの相対パスを指定してください。")
    if relative and (Path(relative).is_absolute() or any(c in relative for c in "\0:") or ".." in Path(relative).parts):
        raise ValueError("探索先からの相対パスを指定してください。")
    target = _target(root, explorer, relative)
    if tool == "read_project_file" and (not target.is_file() or target.stat().st_nlink != 1):
        raise ValueError("対象ファイルを確認できません。")
    return root, explorer, target


def visible_path(root, explorer, candidate):
    try:
        info = _target(root, explorer, candidate.relative_to(root)).stat()
        return stat.S_ISDIR(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    except (ValueError, OSError, RuntimeError):
        return False


@contextmanager
def open_verified(root, explorer, target):
    before = target.stat()
    flags = os.O_RDONLY | getattr(os,"O_NOFOLLOW",0) | getattr(os,"O_NONBLOCK",0)
    with os.fdopen(os.open(target, flags), "r", encoding="utf-8", errors="replace") as handle:
        opened = os.fstat(handle.fileno())
        if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1 or not visible_path(root,explorer,target)
                or not os.path.samestat(before,opened) or not os.path.samestat(target.stat(),opened)):
            raise ValueError("対象ファイルを確認できません。")
        yield handle
