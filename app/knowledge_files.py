"""旧画面と独自UIで共有する、ルームの知識ファイル。"""
from datetime import datetime
from pathlib import Path, PureWindowsPath
import hashlib

import constants
from file_lock_utils import locked_file, _atomic_text_write

SUFFIXES = {".txt", ".md"}
MAX_FILE_BYTES = 8 * 1024 * 1024


def directory(room: str) -> Path:
    if not room or room.startswith(".") or room in {"_shared"} or "/" in room or "\\" in room:
        raise FileNotFoundError("ルームを確認できません。")
    parent = Path(constants.ROOMS_DIR).resolve() / room
    path = parent / "knowledge"
    if not parent.is_dir() or parent.is_symlink() or path.is_symlink():
        raise FileNotFoundError("知識ファイルの保存先を確認できません。")
    if path.exists() and not path.is_dir():
        raise OSError("知識ファイルの保存先を読み取れません。")
    return path


def write_guard(room: str):
    return locked_file(str(directory(room).parent / ".knowledge-update"), timeout=0.25)


def list_files(room: str) -> list[dict]:
    root = directory(room)
    if not root.exists():
        return []
    rows = []
    for path in sorted(root.iterdir()):
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in SUFFIXES:
            continue
        stat = path.stat()
        rows.append({
            "name": path.name, "size": stat.st_size,
            "updated_at": datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(),
        })
    return rows


def _filename(name: str) -> str:
    if (not name or name.startswith(".") or name != name.strip() or len(name.encode()) > 240
            or any(ord(char) < 32 or char in '\\/:*?"<>|' for char in name)
            or PureWindowsPath(name).is_reserved() or Path(name).suffix.lower() not in SUFFIXES):
        raise ValueError("ファイル名と拡張子（.txt または .md）を確認してください。")
    return name


def save_files(room: str, uploads: list[tuple[str, bytes]]) -> None:
    pending = {}
    for name, raw in uploads:
        name = _filename(name)
        key = name.casefold()
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError(f"「{name}」は8 MiBを超えています。")
        if key in pending:
            raise ValueError("同じ名前のファイルが選択されています。")
        try:
            pending[key] = (name, raw.decode("utf-8"))
        except UnicodeDecodeError as exc:
            raise ValueError(f"「{name}」をUTF-8で保存してから選んでください。") from exc
    with write_guard(room):
        root = directory(room)
        root.mkdir(exist_ok=True)
        existing = {path.name.casefold(): path for path in root.iterdir()}
        for key, (name, _) in pending.items():
            if prior := existing.get(key):
                if prior.name != name or prior.is_symlink() or not prior.is_file():
                    raise ValueError(f"「{name}」と同名の保存先があります。")
        for name, text in pending.values():
            _atomic_text_write(str(root / name), text, durable=True, newline="")


def delete_file(room: str, name: str) -> None:
    # 旧版で保存した名前も、一覧に現れる実ファイルなら削除できる。
    with write_guard(room):
        if name not in {row["name"] for row in list_files(room)}:
            raise FileNotFoundError("対象のファイルが見つかりません。")
        (directory(room) / name).unlink()


def source_digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()
