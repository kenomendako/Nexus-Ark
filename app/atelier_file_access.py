"""ルームのアトリエで取り出せるパスを判定する。"""
import os
import stat
from pathlib import Path
from typing import BinaryIO

import constants
import curation_manager


def _ordinary(info):
    return not stat.S_ISLNK(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


class AtelierFiles:
    def __init__(self, room: str, root: Path):
        rooms = Path(constants.ROOMS_DIR).resolve(strict=True)
        expected = rooms / room / "workspace"
        if root != expected or not all(_ordinary(path.lstat()) for path in (expected.parent, expected)):
            raise FileNotFoundError
        self.root = root
        self.room = room
        self.public, self.private = self._visibility()

    def _visibility(self):
        public, private = set(), set()
        for work in curation_manager.list_atelier_works(self.room, strict=True):
            target = public if work.get("state") == "unlocked" else private
            files = work.get("paths", [])
            if not isinstance(files, list) or any(not isinstance(name, str) or not name.strip() for name in files):
                raise ValueError("作品のファイルを確認できません。")
            for name in files:
                target.add(curation_manager._resolve_stored_path(name).resolve())
        return public, private

    def inspect(self, relative: str) -> tuple[Path, os.stat_result]:
        parts = relative.split("/") if relative else []
        if any(not part or part in {".", ".."} or any(c in part for c in "\\:\0") for part in parts):
            raise FileNotFoundError
        current = self.root
        if not _ordinary(current.parent.lstat()):
            raise FileNotFoundError
        info = current.lstat()
        if not _ordinary(info) or not stat.S_ISDIR(info.st_mode):
            raise FileNotFoundError
        for part in parts:
            current = current / part
            info = current.lstat()
            if not _ordinary(info):
                raise FileNotFoundError
        if current.resolve(strict=True) != current or current in self.private:
            raise FileNotFoundError
        is_dir = stat.S_ISDIR(info.st_mode)
        if not is_dir and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
            raise FileNotFoundError
        # 生成中の編纂と作業用の記録コピーも公開済み一覧を経由する。
        if parts and parts[0].casefold() == "_source":
            raise FileNotFoundError
        if parts and parts[0].casefold() == "anthologies":
            if not (current in self.public or is_dir and any(
                file not in self.private and file.is_relative_to(current) for file in self.public
            )):
                raise FileNotFoundError
        return current, info

    def entries(self, relative: str):
        folder, info = self.inspect(relative)
        if not stat.S_ISDIR(info.st_mode):
            raise FileNotFoundError
        entries = []
        for child in folder.iterdir():
            child_path = child.relative_to(self.root).as_posix()
            try:
                _, info = self.inspect(child_path)
            except (FileNotFoundError, PermissionError):
                continue
            entries.append({"name": child.name, "path": child_path, "directory": stat.S_ISDIR(info.st_mode)})
        return sorted(entries, key=lambda item: (not item["directory"], item["name"].casefold(), item["name"]))

    def open_file(self, relative: str) -> tuple[BinaryIO, str]:
        path, before = self.inspect(relative)
        if not stat.S_ISREG(before.st_mode):
            raise FileNotFoundError
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        handle = os.fdopen(os.open(path, flags), "rb")
        try:
            self.public, self.private = self._visibility()
            _, after = self.inspect(relative)
            actual = os.fstat(handle.fileno())
            if not stat.S_ISREG(actual.st_mode) or not os.path.samestat(after, actual) or not os.path.samestat(before, actual):
                raise FileNotFoundError
        except BaseException:
            handle.close()
            raise
        return handle, path.name
