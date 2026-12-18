"""独自UI外観の既存設定正本・継承・対象namespaceだけの楽観的保存。"""
from __future__ import annotations

from pathlib import Path
import re

import config_manager
import constants
import room_manager
from file_lock_utils import get_file_lock
from settings_snapshot import read_settings_json, value_revision, SettingsConflictError
from api.record_notes import RecordNotesError, room_root, within

KEY = 'desktop_ui_appearance'
PALETTES = {
    # nav_active is the selected navigation item background. The dark
    # default matches the existing UI; the light value stays in the same
    # muted green family while preserving a clear selected state.
    'light': {'bg':'#f5f3ec', 'sidebar':'#eeeee3', 'panel':'#fffefa', 'ink':'#333b32', 'olive':'#62724c', 'accent_bg':'#e2e2d7', 'user':'#efede4', 'persona':'#deedf4', 'nav_active':'#dbe6d1'},
    'dark': {'bg':'#242820', 'sidebar':'#292d24', 'panel':'#2d3228', 'ink':'#eee9db', 'olive':'#a4b78c', 'accent_bg':'#353b2e', 'user':'#3b3e31', 'persona':'#283f4b', 'nav_active':'#3b4630'},
}
DEFAULTS = {f'{mode}_{name}': value for mode, colors in PALETTES.items() for name, value in colors.items()}
DEFAULTS.update(theme='light', scenery_mode='separate', page_background=False,
                background_strength=30, background_fit="contain", background_x=50, background_y=50,
                background_blur=0, chat_transparency=0, sidebar_transparency=0, panel_transparency=0,
                user_transparency=0, persona_transparency=0,
                avatar_background_use_panel=True, avatar_background_transparency=0,
                light_avatar_background=PALETTES['light']['panel'], dark_avatar_background=PALETTES['dark']['panel'])


def _validate(name, value, *, inherit=False):
    if name not in DEFAULTS:
        raise RecordNotesError('invalid_appearance_field', '対象外の外観項目です。', 422)
    if value is None and inherit:
        return None
    if name == 'background_blur':
        valid = type(value) is int and 0 <= value <= 20
    elif name.endswith('_transparency') or name in ('background_strength', 'background_x', 'background_y'):
        valid = type(value) is int and 0 <= value <= 100
    elif name in ('page_background', 'avatar_background_use_panel'):
        valid = type(value) is bool
    elif name == 'theme':
        valid = isinstance(value, str) and value in ('light','dark')
    elif name == 'background_fit':
        valid = isinstance(value, str) and value in ('contain', 'cover')
    elif name == 'scenery_mode':
        valid = isinstance(value, str) and value in ('separate','avatar','none')
    else:
        valid = isinstance(value, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', value) is not None
        if valid: value = value.lower()
    if not valid:
        raise RecordNotesError('invalid_appearance_value', '外観の値を確認してください。', 422)
    return value


def _section(config, *, override=False):
    if override:
        config = config.get('override_settings', {})
        if not isinstance(config, dict):
            raise RecordNotesError('appearance_read_failed', 'ルームの外観設定を取得できません。')
    raw = config.get(KEY)
    if raw is not None and not isinstance(raw, dict):
        raise RecordNotesError('appearance_read_failed', '保存済み外観の形式を確認できません。')
    try:
        visible = {name: _validate(name, value, inherit=override) for name, value in (raw or {}).items() if name in DEFAULTS}
    except RecordNotesError as exc:
        raise RecordNotesError('appearance_read_failed', '保存済み外観の値を確認できません。初期値で上書きせず保留します。') from exc
    return config, dict(raw or {}), {name:value for name,value in visible.items() if value is not None}


def _read(path):
    with get_file_lock(str(path)):
        return read_settings_json(path)


def get_appearance(room):
    root = room_root(room)
    common_config = _read(Path(constants.CONFIG_FILE))
    room_config = _read(within(root, root / 'room_config.json'))
    common_map, _, common = _section(common_config)
    room_map, _, overrides = _section(room_config, override=True)
    effective = {**DEFAULTS, **common, **overrides}
    return {'room_id':room, 'common':{**DEFAULTS, **common}, 'overrides':overrides,
            'effective':effective, 'defaults':dict(DEFAULTS),
            'common_revision':value_revision(common_map, KEY), 'room_revision':value_revision(room_map, KEY),
            'sources':{name:'room' if name in overrides else 'common' if name in common else 'default' for name in DEFAULTS}}


def save_appearance(room, scope, base_revision, changes, *, inherit_all=False):
    root = room_root(room)
    if scope not in ('common','room') or not isinstance(changes, dict) or len(changes) > len(DEFAULTS):
        raise RecordNotesError('invalid_appearance_payload', '外観の保存対象を確認してください。', 422)
    if not isinstance(base_revision, str) or re.fullmatch(r'[a-f0-9]{64}', base_revision) is None:
        raise RecordNotesError('appearance_revision_required', '取得済みの設定から保存してください。', 422)
    if inherit_all and (scope != 'room' or changes):
        raise RecordNotesError('invalid_appearance_inheritance', '共通へ戻す操作と個別調整は同時に保存できません。', 422)
    patch = {name:_validate(name,value,inherit=scope=='room') for name,value in changes.items()}
    try:
        if scope == 'common':
            config = _read(Path(constants.CONFIG_FILE))
            mapping, raw, _ = _section(config)
            if value_revision(mapping, KEY) != base_revision:
                raise SettingsConflictError('外観が別の画面で更新されています。')
            if patch:
                config_manager.update_config_keys({KEY:{**raw, **patch}}, expected_value_hashes={KEY:base_revision})
        else:
            config = _read(within(root, root / 'room_config.json'))
            mapping, raw, _ = _section(config, override=True)
            if value_revision(mapping, KEY) != base_revision:
                raise SettingsConflictError('外観が別の画面で更新されています。')
            if inherit_all:
                if any(name not in DEFAULTS for name in raw):
                    # 新旧UIの共存でも、表示対象外の将来項目を削除しない。
                    inherit_patch={name:None for name in raw if name in DEFAULTS}
                    if inherit_patch:
                        room_manager.update_room_override_nested(room, KEY, inherit_patch, expected_value_hashes={KEY:base_revision})
                else:
                    room_manager.update_room_override_key(room, KEY, None, expected_value_hashes={KEY:base_revision})
            elif patch:
                room_manager.update_room_override_nested(room, KEY, patch, expected_value_hashes={KEY:base_revision})
        return get_appearance(room)
    except SettingsConflictError as exc:
        raise RecordNotesError('appearance_conflict', '別の画面で外観が更新されています。調整内容を保持し、最新の設定を確認してください。', 409) from exc
