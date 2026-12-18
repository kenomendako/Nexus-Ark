"""所有者が選んだルームに同梱の外見だけを適用する。"""
from contextlib import ExitStack
import json
from pathlib import Path

import constants
import sample_avatar as sample
from api import appearance_settings, avatar_blink, avatar_expressions as face
from api import avatar_touch_settings as touch, avatar_transfer as transfer
from api.record_notes import RecordNotesError, room_root, within
from file_lock_utils import get_file_lock
from settings_snapshot import read_settings_json

APPEARANCE = (
    "page_background", "background_fit", "background_blur", "panel_transparency",
    "user_transparency", "persona_transparency", "chat_transparency",
    "sidebar_transparency", "scenery_mode", "background_strength",
)


def _safe(root, relative):
    path = root / relative
    if path.resolve() != root.resolve() / relative or path.is_symlink() or Path(str(path) + ".lock").is_symlink():
        raise RecordNotesError("avatar_path_invalid", "リンクされた外見設定は使用できません。")
    return within(root, path)


def _materials(src, dst):
    state = face._state(src)
    images = {}
    changes = {}
    for slot in sample.SLOTS:
        asset = images[slot] = transfer._asset(state["images"][slot])
        name = sample.blink_name(slot)
        saved = sample.unpack_blink(json.loads(_safe(src, name).read_bytes()), asset)
        changes[avatar_blink._path(dst, slot=slot)] = transfer._copy_frame(saved, asset["data"], False)
        for prefix in ("v3", "raw_local"):
            relative = sample.DEPTH / f"{prefix}_{asset['sha256']}.png"
            source = _safe(src, relative)
            if source.is_file():
                changes[_safe(dst, relative)] = source.read_bytes()
    appearance = read_settings_json(_safe(src, "room_config.json"))["override_settings"][appearance_settings.KEY]
    patch = {key: appearance_settings._validate(key, appearance[key]) for key in APPEARANCE}
    idle = images["idle"]["sha256"]
    settings = touch._read(_safe(src, touch.SETTINGS_FILE))[idle]
    layout = {
        "breathing": face.AvatarBreathing.model_validate(state["breathing"]).model_dump(),
        "framing": face.avatar_animation.AnimationFraming.model_validate(state["framing"]).model_dump(),
    }
    return images, changes, patch, {idle: settings}, layout


def apply(room):
    dst = room_root(room)
    src = Path(constants.SAMPLE_PERSONA_DIR).absolute() / "Olivie"
    if src.is_symlink() or src.samefile(dst):
        raise ValueError("invalid sample directory")
    try:
        images, changes, patch, settings, layout = _materials(src, dst)
    except (KeyError, TypeError) as exc:
        raise ValueError("invalid sample avatar") from exc

    expressions = _safe(dst, sample.EXPRESSIONS)
    names = transfer._names_path(dst)
    config = _safe(dst, "room_config.json")
    contacts = _safe(dst, touch.SETTINGS_FILE)
    with ExitStack() as locks:
        # 通常編集と同じ順序。全ファイルを検証してから表情本体を最後に公開する。
        for path in (expressions, names, contacts, config, *changes):
            if path.suffix == ".json":
                locks.enter_context(get_file_lock(str(path)))
        state = face._state(dst)
        state.update(layout)
        state.setdefault("images", {}).update(images)
        if len(json.dumps(state, indent=2).encode()) > face.MAX_STORE:
            raise ValueError("avatar capacity exceeded")
        legacy = face._legacy_config(dst)
        visible = face.names_from_config(legacy)
        if missing := [slot for slot in images if slot not in visible]:
            changes[names] = transfer._update_names(legacy, visible + missing)
        changes[contacts] = {**touch._read(contacts), **settings}
        # 通常の設定保存で行う既存キーの整理・更新日時変更を避け、外見だけを置換する。
        current = read_settings_json(config)
        appearance_settings._section(current, override=True)
        overrides = current.setdefault("override_settings", {})
        overrides["avatar_mode"] = "static"
        overrides[appearance_settings.KEY] = {**(overrides.get(appearance_settings.KEY) or {}), **patch}
        changes[config] = current
        changes[expressions] = state
        transfer.apply_changes(changes)
    return {"room_id": room, "applied": True}
