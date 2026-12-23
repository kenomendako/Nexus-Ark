"""ルーム名、プロフィールと設定辞書の変換。"""

import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
import unicodedata


def validate_room_name(name: str, is_system_room_dir) -> str:
    name = name.strip()
    folder = re.sub(r'[\\/:*?"<>|]', '', name.replace(" ", "_"))
    if (not folder or folder.endswith(".") or ".." in folder or is_system_room_dir(folder)
            or PureWindowsPath(folder).is_reserved() or len(folder.encode("utf-8")) > 240
            or any(ord(char) < 32 or ord(char) == 127 for char in name)):
        raise ValueError("ルーム名を確認してください。")
    return name


def _room_name_key(name: str) -> str:
    return unicodedata.normalize("NFC", name.strip()).casefold()


def validate_profile_id(room_id: str, is_system_room_dir) -> None:
    if (not room_id or room_id != Path(room_id).name or "\\" in room_id
            or ".." in room_id or is_system_room_dir(room_id)):
        raise FileNotFoundError("対象のルームを確認できません。")


def build_room_profile(room_id: str, config: dict, profile_fields) -> dict:
    fields = {key: config.get(key, "") for key in profile_fields}
    fields = {key: value if isinstance(value, str) else "" for key, value in fields.items()}
    data = json.dumps(fields, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return {"room_id": room_id, **fields, "revision": hashlib.sha256(data).hexdigest()}


def normalize_folder(folder_name: str, aliases) -> str:
    """旧環境からの移行時に、既知の標準ペルソナ表記ゆれを現在のフォルダ名へ寄せる。"""
    if not isinstance(folder_name, str):
        return folder_name

    normalized_name = unicodedata.normalize("NFC", folder_name)
    if normalized_name in aliases:
        return "Olivie"
    return folder_name


def deep_merge(target, source):
    for k, v in source.items():
        if isinstance(v, dict) and k in target and isinstance(target[k], dict):
            deep_merge(target[k], v)
        else:
            target[k] = v
