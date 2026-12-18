"""ルーム背景専用素材と、既存room config内のCAS参照。添付uploadsは使わない。"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import tempfile

import room_manager
from file_lock_utils import get_file_lock, _fsync_parent_directory
from settings_snapshot import read_settings_json, value_revision, SettingsConflictError
from api.record_notes import RecordNotesError, room_root, within
from api.appearance_settings import KEY as APPEARANCE_KEY
from api.appearance_images import _read_verified, _inspect_image, _ImageProblem, MAX_IMAGE_BYTES
import warnings
from PIL import Image

KEY = 'desktop_ui_background'
ASSET = re.compile(r'[a-f0-9]{64}\.(?:png|jpg|webp)')
EXTENSIONS = {'image/png':'png','image/jpeg':'jpg','image/webp':'webp'}
MAX_ASSETS = 128
MAX_STORE_BYTES = 256 * 1024 * 1024


def _revision(value):
    if not isinstance(value,str) or re.fullmatch(r'[a-f0-9]{64}',value) is None:
        raise RecordNotesError('background_revision_required','取得済みの背景設定から操作してください。',422)


def _source(value):
    if value not in ('location','upload'):
        raise RecordNotesError('invalid_background_source','背景に使う画像を確認してください。',422)


def _config(root):
    path=within(root,root/'room_config.json')
    with get_file_lock(str(path)):
        config=read_settings_json(path)
    overrides=config.get('override_settings',{})
    if not isinstance(overrides,dict):
        raise RecordNotesError('background_read_failed','背景設定を確認できません。')
    raw=overrides.get(KEY)
    if raw is None:raw={}
    if not isinstance(raw,dict) or raw.get('source','location') not in ('location','upload'):
        raise RecordNotesError('background_read_failed','背景設定の形式を確認できません。')
    asset=raw.get('asset_id')
    if asset is not None and (not isinstance(asset,str) or ASSET.fullmatch(asset) is None):
        raise RecordNotesError('background_read_failed','保存済み背景の参照を確認できません。')
    return overrides,dict(raw)


def _directory(root,create=False):
    path=root
    for name in ('appearance','backgrounds'):
        path=within(root,path/name)
        if path.is_symlink():raise RecordNotesError('background_path_invalid','背景専用の保存先を確認できません。')
        if path.exists() and not path.is_dir():raise RecordNotesError('background_path_invalid','背景専用の保存先を確認できません。')
        if create:path.mkdir(exist_ok=True)
    return path


def _asset(root,identifier):
    if not isinstance(identifier,str) or ASSET.fullmatch(identifier) is None:
        raise RecordNotesError('background_path_invalid','背景素材の参照を確認できません。')
    path=within(root,_directory(root)/identifier)
    if path.is_symlink():raise RecordNotesError('background_path_invalid','背景素材の参照を確認できません。')
    return path


def _verified(root,identifier):
    path=_asset(root,identifier)
    try:verified=_read_verified(root,path)
    except _ImageProblem as exc:raise RecordNotesError('background_image_unavailable','保存済み背景を取得できません。現在の設定を保留します。') from exc
    if hashlib.sha256(verified.content).hexdigest()!=identifier.split('.')[0]:
        raise RecordNotesError('background_image_changed','保存済み背景の内容を確認できません。')
    return verified


def get_background(room):
    root=room_root(room);overrides,raw=_config(root)
    revision=value_revision(overrides,KEY);identifier=raw.get('asset_id')
    image={'status':'missing','sha256':None,'url':None}
    if identifier:
        try:
            verified=_verified(root,identifier)
            from urllib.parse import quote
            image={'status':'ready','sha256':identifier.split('.')[0], 'width':verified.width,'height':verified.height,'alpha':verified.alpha,
                   'media_type':verified.media_type,'url':f'/api/v1/rooms/{quote(room,safe="")}/appearance/background/image?revision={revision}'}
        except (RecordNotesError,OSError,ValueError):
            image={'status':'error','sha256':identifier.split('.')[0],'url':None}
    return {'room_id':room,'revision':revision,'appearance_revision':value_revision(overrides,APPEARANCE_KEY),
            'source':raw.get('source','location'),'image':image}


def preflight(room,base_revision,*,show=None,appearance_revision=None):
    _revision(base_revision)
    if show is not None:
        if type(show) is not bool:raise RecordNotesError('invalid_background_display','背景の表示指定を確認してください。',422)
        _revision(appearance_revision)
    root=room_root(room);overrides,raw=_config(root)
    if value_revision(overrides,KEY)!=base_revision or (show is not None and value_revision(overrides,APPEARANCE_KEY)!=appearance_revision):
        raise RecordNotesError('background_conflict','別の画面で背景または外観が更新されています。現在の背景と選択内容を保持します。',409)
    return root,raw


def _commit(room,raw,base_revision,*,show=None,appearance_revision=None):
    updates={KEY:raw};expected={KEY:base_revision}
    if show is not None:
        updates[APPEARANCE_KEY]={'page_background':show};expected[APPEARANCE_KEY]=appearance_revision
    try:room_manager.update_room_config(room,updates,expected_value_hashes=expected)
    except SettingsConflictError as exc:
        raise RecordNotesError('background_conflict','別の画面で背景または外観が更新されています。現在の背景と選択内容を保持します。',409) from exc
    return get_background(room)


def _store(root,content,media_type):
    identifier=hashlib.sha256(content).hexdigest()+'.'+EXTENSIONS[media_type]
    folder=_directory(root,create=True);path=_asset(root,identifier)
    if (folder/'.store.lock').is_symlink():
        raise RecordNotesError('background_path_invalid','背景保存の排他領域を確認できません。')
    with get_file_lock(str(folder/'.store')):
        if path.exists():
            path=_asset(root,identifier)
            with path.open('rb') as handle:existing=handle.read(MAX_IMAGE_BYTES+1)
            if existing!=content:
                raise RecordNotesError('background_image_changed','既存の背景素材を上書きせず保留します。')
            return identifier
        # 排他lockはこの専用領域だけ。設定lockを同時保持しない。
        files=[p for p in folder.iterdir() if not p.name.endswith('.lock')]
        if any(p.is_symlink() or not p.is_file() for p in files):
            raise RecordNotesError('background_path_invalid','背景専用領域の内容を確認できません。')
        if len(files)>=MAX_ASSETS or sum(p.stat().st_size for p in files)+len(content)>MAX_STORE_BYTES:
            raise RecordNotesError('background_capacity','背景素材の保全上限に達しました。既存素材を削除せず、新しい保存を保留します。',507)
        fd,temporary=tempfile.mkstemp(dir=folder,prefix='background-',suffix='.tmp')
        try:
            with os.fdopen(fd,'wb') as handle:
                handle.write(content);handle.flush();os.fsync(handle.fileno())
            # 置換対象は新しい内容hashの専用ファイルだけ。
            _asset(root,identifier)
            os.replace(temporary,path);_fsync_parent_directory(path)
        finally:
            if os.path.exists(temporary):os.unlink(temporary)
    return identifier


def save_upload(room,content,base_revision,source='upload',*,show=None,appearance_revision=None):
    _source(source);root,raw=preflight(room,base_revision,show=show,appearance_revision=appearance_revision)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            verified=_inspect_image(content,Path('background'))
    except _ImageProblem as exc:
        raise RecordNotesError('invalid_background_image',str(exc),413 if len(content)>MAX_IMAGE_BYTES else 415) from exc
    identifier=_store(root,verified.content,verified.media_type)
    return _commit(room,{**raw,'source':source,'asset_id':identifier},base_revision,show=show,appearance_revision=appearance_revision)


def select_source(room,base_revision,source,*,show=None,appearance_revision=None):
    _source(source);root,raw=preflight(room,base_revision,show=show,appearance_revision=appearance_revision)
    if source=='upload':
        if not raw.get('asset_id'):raise RecordNotesError('background_missing','保存済みのアップロード背景がありません。',422)
        _verified(root,raw['asset_id'])
    return _commit(room,{**raw,'source':source},base_revision,show=show,appearance_revision=appearance_revision)


def clear_background(room,base_revision,confirmed=False):
    if confirmed is not True:raise RecordNotesError('background_confirmation_required','解除する背景設定を確認してください。',422)
    _root,raw=preflight(room,base_revision)
    replacement={**raw,'source':'location','asset_id':None} if any(key not in ('source','asset_id') for key in raw) else None
    return _commit(room,replacement,base_revision)


def read_background(room,revision):
    _revision(revision);root=room_root(room);overrides,raw=_config(root)
    if value_revision(overrides,KEY)!=revision:raise RecordNotesError('background_stale','背景が変更されています。再取得してください。',409)
    if not raw.get('asset_id'):raise RecordNotesError('background_missing','保存済み背景がありません。',404)
    verified=_verified(root,raw['asset_id']);return verified.content,verified.media_type
