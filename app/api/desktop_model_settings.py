"""独自UIのモデル選択。既存設定の限定差分と版照合を使い、接続試験は行わない。"""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
from threading import Lock
from typing import Any, Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field

import config_manager
import constants
import gemini_connection as gemini
import room_manager
from file_lock_utils import locked_file
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision

from agent.decision_client import MODEL_IDS as DECISION_MODELS
from api.lite_features import _ensure_main_mutation_allowed
from api.lite_response_settings import _is_google_response_model
from api.record_notes import RecordNotesError, room_root, within

PROVIDERS = ('google', 'vertex', 'openai', 'anthropic', 'local')
INTERNAL_PROVIDERS = ('google', 'openai', 'openai_official', 'anthropic', 'local')
EMBEDDING_MODELS = {
    'google': [constants.EMBEDDING_MODEL, 'gemini-embedding-001'],
    'openai': ['text-embedding-3-small', 'text-embedding-3-large', 'text-embedding-ada-002'],
    'local': ['intfloat/multilingual-e5-large', 'intfloat/multilingual-e5-base', 'intfloat/multilingual-e5-small'],
}
ROLES = ('processing', 'summarization', 'translation', 'embedding')
DECISION_ROLE = 'decision'
CATALOG_PROVIDERS = ('google', 'openai', 'anthropic')
_MODEL_CATALOGS = OrderedDict()
_MODEL_CATALOG_LOCK = Lock()

CONNECTION_KEY = gemini.CONNECTION_KEY
COMMON_KEYS = (
    'active_provider', CONNECTION_KEY, 'last_model', 'default_model', 'available_models',
    'last_api_key_name', 'gemini_api_keys', 'openai_provider_settings', 'active_openai_profile',
    'anthropic_default_model', 'anthropic_api_key', 'local_model_path', 'internal_model_settings',
)
ROTATION_KEY = 'enable_api_key_rotation'
COMMON_KEYS += (ROTATION_KEY,)
ROOM_KEYS = (ROTATION_KEY, 'provider', 'model_name', CONNECTION_KEY, 'api_key_name', 'openai_settings', 'anthropic_settings', 'zhipu_model')
_MODEL = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:/@+=-]{0,239}\Z')


class ModelSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: str = Field(pattern=r'^[a-f0-9]{64}$')
    scope: Literal['common', 'room', 'internal']
    changes: dict[str, Any]


class ConversationCatalogRefresh(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: str = Field(pattern=r'^[a-f0-9]{64}$')
    scope: Literal['common', 'room', 'internal', 'embedding']
    provider: Literal['google', 'openai', 'openai_official', 'anthropic']
    connection: str | None = Field(default=None, max_length=240)


def _invalid(message):
    return RecordNotesError('invalid_model_settings', message, 422)


def _record(data, key):
    value = data.get(key, {})
    if not isinstance(value, dict):
        raise ValueError('invalid model settings record')
    return value


def _text(value):
    if (isinstance(value, str) and 0 < len(value.strip()) <= 240
            and not any(ord(c) < 32 or ord(c) == 127 for c in value)):
        return value.strip()
    return None


def _model(value):
    text = _text(value)
    return text if text and '://' not in text and _MODEL.fullmatch(text) else None


def _profiles(cfg):
    data = cfg.get('openai_provider_settings', [])
    if not isinstance(data, list):
        raise ValueError('invalid provider catalog')
    return {name: row for row in data if isinstance(row, dict) and (name := _text(row.get('name')))}


def _keys(cfg):
    return [name for name, value in _record(cfg, 'gemini_api_keys').items()
            if _text(name) == name and isinstance(value, str) and value.strip()
            and not value.startswith('YOUR_API_KEY')]


def _local_model(cfg):
    path = cfg.get('local_model_path')
    return _model(path.replace('\\', '/').rsplit('/', 1)[-1]) if isinstance(path, str) else None


def _option_models(values):
    if not isinstance(values, list):
        return []
    return list(dict.fromkeys(name for value in values if (name := _model(value))))


def _choice(provider, model, connection):
    return {'provider': provider, 'model': model, 'connection': connection}


def _google_model(cfg):
    model = cfg.get('last_model')
    if model not in _option_models(cfg.get('available_models')):
        model = cfg.get('default_model') or config_manager.DEFAULT_MODEL_GLOBAL
    return _model(model)


def _gemini_provider(raw, fallback='google'):
    return gemini._provider_choice_for_connection(raw, fallback=fallback)


def _vertex_ref(raw, registry, room_id=None):
    resolved = gemini._state_resolved_connection(raw, registry)
    if resolved.get('auth_mode') != 'api_key':
        return None
    return gemini._selected_key_reference(raw, room_id, registry)


def _conversation(cfg, overrides, room_id=None):
    room = room_id is not None
    profiles = _profiles(cfg)
    active_profile = _text(cfg.get('active_openai_profile', 'OpenRouter'))
    common_provider = cfg.get('active_provider')
    if not isinstance(common_provider, str) or common_provider not in config_manager.VALID_ROOM_PROVIDERS:
        common_provider = 'google'
    raw_provider = overrides.get('provider')
    override_provider = config_manager.normalize_room_provider_override(raw_provider) if isinstance(raw_provider, str) else None
    provider = override_provider if room else common_provider
    if provider is None:
        return _choice('inherit', None, None)
    if provider == 'google':
        raw_global = cfg.get(CONNECTION_KEY)
        raw_room = overrides.get(CONNECTION_KEY)
        raw = raw_room if room and isinstance(raw_room, dict) and raw_room.get('inherit') is not True else raw_global
        route = _gemini_provider(raw, _gemini_provider(raw_global))
        if route == 'vertex':
            connection = _vertex_ref(raw, raw_global, room_id if raw is raw_room else None)
        else:
            keys = _keys(cfg)
            scoped = _text(overrides.get('api_key_name')) if room else None
            common = _text(cfg.get('last_api_key_name'))
            connection = next((name for name in (scoped, common) if name in keys), None)
        model = _model(overrides.get('model_name')) if room else None
        return _choice(route, model or _google_model(cfg), connection)
    if provider == 'openai':
        room_connection, setting = _room_openai(overrides, profiles) if room else (None, None)
        setting = setting or {}
        profile = profiles.get(room_connection or active_profile)
        model = _model(setting.get('model')) or (
            _model(profile.get('default_model', 'gpt-3.5-turbo')) if profile else None
        )
        # 旧個別URLの生値は公開しないが、個別接続であることを示す。
        connection = room_connection or active_profile
        return _choice(provider, model, connection)
    if provider == 'local':
        return _choice(provider, _local_model(cfg), None)
    if provider == 'anthropic':
        setting = _record(overrides, 'anthropic_settings') if room else {}
        common_model = _model(cfg.get('anthropic_default_model', 'claude-3-7-sonnet-20250219'))
        return _choice(provider, _model(setting.get('model')) or common_model, None)
    saved = _model(overrides.get('zhipu_model')) if room else None
    models = _option_models(list(config_manager.AVAILABLE_ZHIPU_MODELS or []))
    return _choice(provider, saved or (models[0] if models else 'glm-4.7-flash'), None)


def _internals(cfg):
    internal, effective = {}, {}
    profiles = _profiles(cfg)
    settings = config_manager.get_internal_model_settings(config=cfg)
    for role in ROLES[:-1]:
        provider, model, profile = config_manager.get_effective_internal_model(role, config=cfg)
        connection = _text(profile) if provider in {'openai', 'openai_official'} else None
        internal[role] = _choice(provider, _model(model), connection)
        if provider in {'openai', 'openai_official'}:
            if connection not in profiles:
                connection = _text(cfg.get('active_openai_profile', 'OpenRouter'))
        elif provider == 'google':
            raw = cfg.get(CONNECTION_KEY)
            provider = _gemini_provider(raw)
            if provider == 'vertex':
                connection = _vertex_ref(raw, raw)
            else:
                keys = _keys(cfg)
                key = _text(cfg.get('last_api_key_name'))
                connection = key if key in keys else None
        if provider == 'local':
            model = _local_model(cfg)
        effective[role] = _choice(provider, _model(model), connection)
    provider = settings.get('embedding_provider')
    if not isinstance(provider, str) or provider not in EMBEDDING_MODELS:
        provider = 'google'
    embedding = _choice(provider, _model(settings.get('embedding_model')), None)
    internal['embedding'] = effective['embedding'] = embedding
    decision_model = _model(settings.get('decision_model'))
    if decision_model not in DECISION_MODELS:
        decision_model = None
    decision = _choice('google', decision_model, None)
    internal[DECISION_ROLE] = effective[DECISION_ROLE] = decision
    return internal, effective


def _room_openai(overrides, profiles):
    saved = _record(overrides, 'openai_settings')
    try:
        saved = config_manager.resolve_room_openai_profile(saved, list(profiles.values()))
    except ValueError:
        return config_manager.room_openai_profile_name(saved), None
    if not saved.get('base_url'):
        return None, None
    return _text(saved.get('name') or saved.get('profile')) or 'ルーム個別', saved


def _profile_credentials(profile):
    if not isinstance(profile, dict):
        return None
    base_url = profile.get('base_url')
    if not isinstance(base_url, str):
        return None
    try:
        parsed = urlsplit(base_url.strip())
        port = parsed.port
    except ValueError:
        return None
    if (parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment or port == 0):
        return None
    key = profile.get('api_key')
    endpoint = urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip('/'), '', ''))
    return endpoint, key.strip() if isinstance(key, str) else ''


def _catalog_source(cfg, overrides, scope, provider, connection):
    """リクエストの識別名を、保存済みの接続先にだけ解決する。"""
    if scope == 'embedding' and (provider not in ('google', 'openai') or connection is not None):
        return None
    if provider == 'openai_official' and scope == 'internal':
        provider = 'openai'
    if provider == 'google':
        keys = _keys(cfg)
        selected = connection if connection is not None else cfg.get('last_api_key_name')
        if not selected and len(keys) == 1:
            selected = keys[0]
        if selected in keys:
            return '', cfg['gemini_api_keys'][selected].strip()
    elif provider == 'anthropic' and connection is None:
        scoped = _record(overrides, 'anthropic_settings').get('api_key') if scope == 'room' else None
        key = scoped or cfg.get('anthropic_api_key')
        if isinstance(key, str) and key.strip() and not key.startswith('YOUR_API_KEY'):
            return '', key.strip()
    elif provider == 'openai':
        name, saved = _room_openai(overrides, _profiles(cfg)) if scope == 'room' else (None, None)
        if name and connection == name:
            return _profile_credentials(saved)
        profile = connection if connection is not None else _text(cfg.get('active_openai_profile', 'OpenRouter'))
        return _profile_credentials(_profiles(cfg).get(profile))
    return None


def _catalog_key(provider, credentials, scope):
    # プロバイダーや接続先の資格情報が異なる場合は、同じ表示名でも結果を共有しない。
    return provider, scope == 'embedding', hashlib.sha256(json.dumps(credentials).encode()).digest()


def _refreshed_options(cfg, overrides, profiles):
    with _MODEL_CATALOG_LOCK:
        cached = dict(_MODEL_CATALOGS)
    output = {'common': [], 'room': [], 'internal': [], 'embedding': []}
    if not cached:
        return output
    name, _ = _room_openai(overrides, profiles)
    for scope, records in output.items():
        connections = {
            'google': [None, *_keys(cfg)],
            'openai': [None, *dict.fromkeys([*profiles, *([name] if scope == 'room' and name else [])])],
            'anthropic': [None],
        }
        if scope == 'internal':
            connections['google'] = [None]
            connections['openai_official'] = connections['openai']
        elif scope == 'embedding':
            connections = {'google': [None], 'openai': [None]}
        for provider, choices in connections.items():
            for connection in choices:
                credentials = _catalog_source(cfg, overrides, scope, provider, connection)
                if credentials and (models := cached.get(_catalog_key(provider, credentials, scope))):
                    records.append({'provider': provider, 'connection': connection, 'models': list(models)})
    return output


def _room_openai_options(overrides, profiles):
    name, saved = _room_openai(overrides, profiles)
    if not saved:
        return None
    models = _option_models(saved.get('available_models'))
    profile = profiles.get(name)
    if not models and profile and _profile_credentials(profile) == _profile_credentials(saved):
        models = _option_models(profile.get('available_models'))
    return models


def _snapshot(room_id, cfg, overrides):
    common = _conversation(cfg, overrides)
    room = _conversation(cfg, overrides, room_id)
    inherited = room['provider'] == 'inherit'
    common_rotation = bool(cfg.get(ROTATION_KEY, True))
    room_rotation = overrides.get(ROTATION_KEY)
    room_uses_rotation = not inherited and room_rotation is not None
    effective = {**(common if inherited else room), 'scope': 'common' if inherited else 'room'}
    rotation = {
        'common': 'on' if common_rotation else 'off',
        'room': 'inherit' if room_rotation is None else 'on' if room_rotation else 'off',
        'effective': ('on' if (room_rotation if room_uses_rotation else common_rotation) else 'off')
        if effective['provider'] == 'google' else None,
        'scope': 'room' if room_uses_rotation else 'common',
    }
    internal, internal_effective = _internals(cfg)
    profiles = _profiles(cfg)
    gemini_models = [name for name in _option_models(cfg.get('available_models')) if _is_google_response_model(name)]
    models = {
        'google': gemini_models, 'vertex': gemini_models,
        'openai': list(dict.fromkeys(name for profile in profiles.values()
            for name in _option_models(profile.get('available_models')))),
        'anthropic': _option_models(cfg.get('available_anthropic_models')),
        'local': [_local_model(cfg)] if _local_model(cfg) else [],
    }
    models['openai_official'] = models['openai']
    vertex = {ref: value for ref, value in gemini._vertex_key_registry(cfg.get(CONNECTION_KEY)).items()
              if value['api_key']}
    revision_parts = [
        room_id,
        *(value_revision(cfg, key) for key in COMMON_KEYS),
        *(value_revision(overrides, key) for key in ROOM_KEYS),
    ]
    revision = hashlib.sha256(json.dumps(revision_parts).encode()).hexdigest()
    return {
        'room_id': room_id, 'revision': revision, 'common': common, 'room': room,
        'effective': effective, 'rotation': rotation,
        'internal': internal, 'internal_effective': internal_effective,
        'options': {
            'providers': list(PROVIDERS), 'internal_providers': list(INTERNAL_PROVIDERS),
            'embedding_providers': list(EMBEDDING_MODELS), 'embedding_models': EMBEDDING_MODELS,
            'models': models, 'connections': {
                'google': _keys(cfg), 'vertex': list(vertex), 'openai': list(profiles),
                'openai_official': list(profiles),
            },
            'connection_labels': {
                'vertex': {ref: _text(value.get('label')) or ref for ref, value in vertex.items()},
                **{provider: {name: _text(profile.get('display_name')) or name for name, profile in profiles.items()}
                   for provider in ('openai', 'openai_official')},
            },
            'openai_profile_models': {name: _option_models(profile.get('available_models')) for name, profile in profiles.items()},
            'active_openai_profile': _text(cfg.get('active_openai_profile', 'OpenRouter')),
            'room_openai_models': _room_openai_options(overrides, profiles),
            'refreshed_conversation_models': _refreshed_options(cfg, overrides, profiles),
        },
    }


def _read(room_config):
    return read_settings_json(constants.CONFIG_FILE), _record(read_settings_json(room_config), 'override_settings')


def _room_config_path(room_id):
    if room_id in room_manager.SYSTEM_ROOM_DIR_NAMES:
        raise RecordNotesError('invalid_room', 'ルームを確認できません。', 404)
    root = room_root(room_id)
    return within(root, root / 'room_config.json')


def get_settings(room_id):
    path = _room_config_path(room_id)
    cfg, overrides = _read(path)
    return _snapshot(room_id, cfg, overrides)


def refresh_conversation_catalog(room_id, request):
    path = _room_config_path(room_id)
    cfg, overrides = _read(path)
    if _snapshot(room_id, cfg, overrides)['revision'] != request.revision:
        raise SettingsConflictError('設定が更新されています')
    credentials = _catalog_source(cfg, overrides, request.scope, request.provider, request.connection)
    if not credentials:
        raise RecordNotesError('model_catalog_connection_unavailable', '一覧を取得する接続先を確認してください。', 422)
    endpoint, secret = credentials
    embedding = request.scope == 'embedding'
    if request.provider == 'google':
        if embedding:
            models = _option_models(config_manager.fetch_gemini_models(secret, catalog_only=True, embedding_only=True))
        else:
            found = config_manager.fetch_gemini_models(secret, exclude_special=True, catalog_only=True)
            models = [name for name in _option_models(found) if _is_google_response_model(name)]
    elif request.provider in ('openai', 'openai_official'):
        found = _option_models(config_manager.fetch_models_from_api(endpoint, secret, catalog_only=True))
        # 互換APIでは用途情報がないため、識別可能な埋め込みモデルを分離する。
        models = [name for name in found if ('embed' in name.lower()) == embedding]
    else:
        models = _option_models(config_manager.fetch_anthropic_models(secret, catalog_only=True))
    models = [name for name in models if name != secret]
    # 一覧更新では共有されている旧キャッシュや選択中のモデルを変更しない。
    latest_cfg, latest_overrides = _read(path)
    if _snapshot(room_id, latest_cfg, latest_overrides)['revision'] != request.revision:
        raise SettingsConflictError('設定が更新されています')
    if not models:
        raise RecordNotesError('model_catalog_unavailable', 'モデル一覧を取得できませんでした。以前の候補を保持しました。', 503)
    with _MODEL_CATALOG_LOCK:
        key = _catalog_key(request.provider, credentials, request.scope)
        _MODEL_CATALOGS[key] = tuple(models)
        _MODEL_CATALOGS.move_to_end(key)
        if len(_MODEL_CATALOGS) > 64:
            _MODEL_CATALOGS.popitem(last=False)
    return {'models': models}


def _validate_route(changes, current, providers):
    if not isinstance(changes, dict) or not changes or set(changes) - {'provider', 'model', 'connection'}:
        raise _invalid('変更するプロバイダ、モデルまたは接続先を指定してください。')
    provider = changes.get('provider', current['provider'])
    if not isinstance(provider, str) or provider not in providers:
        raise _invalid('使用できるプロバイダを選んでください。')
    if provider != current['provider'] and provider not in {'inherit', 'local'} and 'model' not in changes:
        raise _invalid('切り替え先のモデルを指定してください。')
    model = _model(changes['model']) if 'model' in changes else None
    if 'model' in changes and not model and not (provider == 'local' and not changes['model']):
        raise _invalid('モデルIDを確認してください。')
    connection = _text(changes.get('connection'))
    if changes.get('connection') is not None and not connection:
        raise _invalid('登録済み接続先を選んでください。')
    return provider, model, connection


def _gemini_patch(cfg, overrides, room_id, provider, connection, *, switch):
    raw_global = cfg.get(CONNECTION_KEY)
    existing = overrides.get(CONNECTION_KEY) if room_id else raw_global
    if not switch and not (provider == 'vertex' and connection):
        return {}
    value = gemini._selection_value(provider, room_name=room_id,
                                    room_raw=existing if room_id else None, raw_global=raw_global)
    if provider == 'vertex' and connection:
        if not gemini._vertex_key_registry(raw_global).get(connection, {}).get('api_key'):
            raise _invalid('登録済みVertex接続先を選んでください。')
        value['key_ref'] = connection
        value['auth_mode'] = 'api_key'
    try:
        selected, amended = gemini._connection_for_save(value, existing, room_name=room_id, raw_global=raw_global)
    except gemini.GeminiConnectionError as exc:
        raise _invalid('旧本体で有効なVertex接続先を設定してから選択してください。') from exc
    if room_id and amended != raw_global:
        # 旧inline秘密の共通台帳への移管は、接続管理の専用手順に委ねる。
        raise _invalid('旧形式の個別Vertexキーを接続管理で登録してから選択してください。')
    return {CONNECTION_KEY: selected}


def _require_local_model(cfg, model):
    local = _local_model(cfg)
    if not local or (model and model != local) or not Path(cfg['local_model_path'].replace('\\', '/')).is_file():
        raise _invalid('旧本体で読み取れる共通のGGUFモデルを設定してください。')


def _conversation_patch(cfg, overrides, room_id, snapshot, changes):
    room_scope = room_id is not None
    current = snapshot['room' if room_scope else 'common']
    allowed = (*PROVIDERS, 'inherit') if room_scope else PROVIDERS
    if current['provider'] == 'zhipu' and room_scope:
        allowed = (*allowed, 'zhipu')
    changes = dict(changes)
    rotation = {}
    if 'rotation' in changes:
        value = changes.pop('rotation')
        if value not in ('on', 'off') and not (room_scope and value == 'inherit'):
            raise _invalid('APIキーローテーションの設定を確認してください。')
        rotation[ROTATION_KEY] = None if value == 'inherit' else value == 'on'
        if not changes:
            return rotation
    provider, model, connection = _validate_route(changes, current, allowed)
    if provider == 'inherit':
        if set(changes) != {'provider'}:
            raise _invalid('共通の設定を使うときは個別項目を同時に保存できません。')
        return {'provider': 'default', **rotation}
    switched = provider != current['provider']
    patch = rotation
    if 'provider' in changes:
        patch['provider' if room_scope else 'active_provider'] = gemini._storage_provider_for_choice(provider)
    if connection and provider not in {'google', 'vertex', 'openai'}:
        raise _invalid('このプロバイダでは接続先を選べません。')
    if provider in {'google', 'vertex'}:
        if model and not _is_google_response_model(model):
            raise _invalid('Geminiの会話モデルを指定してください。')
        patch.update(_gemini_patch(cfg, overrides, room_id, provider, connection, switch=switched))
        if model:
            if room_scope:
                patch['model_name'] = model
            else:
                # get_current_global_modelはキャッシュにないlast_modelを使わない。
                patch.update(last_model=model, default_model=model)
        if provider == 'google' and 'connection' in changes:
            keys = _keys(cfg)
            if connection is not None and connection not in keys:
                raise _invalid('登録済みAI Studioキーを選んでください。')
            if not room_scope and connection is None and keys:
                raise _invalid('共通設定で使うAI Studioキーを選んでください。')
            patch['api_key_name' if room_scope else 'last_api_key_name'] = connection
    elif provider == 'openai':
        profiles = _profiles(cfg)
        selected = connection or _text(cfg.get('active_openai_profile', 'OpenRouter'))
        if room_scope:
            saved_connection, _ = _room_openai(overrides, profiles)
            if connection is not None:
                profile = profiles.get(connection)
                if not profile or not profile.get('base_url'):
                    raise _invalid('登録済みのOpenAI互換プロファイルを選んでください。')
                # Gradioの個別設定と同じく、登録プロファイルから接続を引き継ぐ。
                patch['openai_settings'] = config_manager.room_openai_profile_patch(connection)
                if connection != saved_connection:
                    patch['openai_settings']['model'] = ''
            elif 'connection' in changes:
                patch['openai_settings'] = config_manager.room_openai_profile_patch('')
            using_room_connection = connection is not None or ('connection' not in changes and saved_connection)
            if not using_room_connection and selected not in profiles:
                raise _invalid('アプリ共通で使用できるOpenAI互換プロファイルを選んでください。')
            if model:
                patch.setdefault('openai_settings', {})['model'] = model
        else:
            if selected not in profiles:
                raise _invalid('登録済みのOpenAI互換プロファイルを選んでください。')
            patch['active_openai_profile'] = selected
            if model:
                patch['openai_provider_settings'] = [
                    {**row, 'default_model': model} if isinstance(row, dict) and row.get('name') == selected else row
                    for row in cfg.get('openai_provider_settings', [])
                ]
    elif provider == 'anthropic' and model:
        patch.update({'anthropic_settings': {'model': model}} if room_scope else {'anthropic_default_model': model})
    elif provider == 'zhipu' and model:
        patch['zhipu_model'] = model
    elif provider == 'local':
        _require_local_model(cfg, model)
    return patch


def _internal_patch(cfg, snapshot, changes):
    allowed_roles = (*ROLES, DECISION_ROLE)
    if not changes or set(changes) - set(allowed_roles):
        raise _invalid('変更する内部処理を指定してください。')
    output = deepcopy(_record(cfg, 'internal_model_settings'))
    profiles = _profiles(cfg)
    for role, patch in changes.items():
        if role == DECISION_ROLE:
            if not isinstance(patch, dict) or set(patch) != {'model'}:
                raise _invalid('判断モデルはモデルだけ指定できます。')
            model = patch.get('model')
            if model is None or model == '':
                output.pop('decision_model', None)
            elif model in DECISION_MODELS:
                output['decision_model'] = model
            else:
                raise _invalid('判断モデルはGemini Decision 2 または 1 を選んでください。')
            continue
        embedding = role == 'embedding'
        current = snapshot['internal'][role]
        provider, model, connection = _validate_route(
            patch, current, EMBEDDING_MODELS if embedding else INTERNAL_PROVIDERS,
        )
        if embedding:
            if connection:
                raise _invalid('Embeddingでは接続先を直接指定できません。')
            if 'provider' in patch:
                output['embedding_provider'] = provider
            if model:
                output['embedding_model'] = model
        else:
            if provider == 'local':
                _require_local_model(cfg, model)
            if provider not in {'openai', 'openai_official'} and connection:
                raise _invalid('この内部処理プロバイダでは接続先を直接指定できません。')
            if provider in {'openai', 'openai_official'} and connection is not None and connection not in profiles:
                raise _invalid('登録済みのOpenAIプロファイルを選んでください。')
            if 'provider' in patch:
                output[f'{role}_provider_cat'] = provider
            if 'connection' in patch:
                output[f'{role}_openai_profile'] = connection or ''
            if model:
                output[f'{role}_model'] = model
    return {'internal_model_settings': output}


def put_settings(room_id, request):
    path = _room_config_path(room_id)
    if request.scope == 'room':
        try:
            _ensure_main_mutation_allowed(room_id)
        except ValueError as exc:
            raise RecordNotesError('presence_locked', str(exc), 409) from exc
    # Gemini接続・推論設定と同じ順序で、比較から保存完了まで両方を排他する。
    with locked_file(constants.CONFIG_FILE, timeout=config_manager.CONFIG_LOCK_TIMEOUT), (
        room_manager.room_config_write_guard(room_id)
    ):
        cfg, overrides = _read(path)
        current = _snapshot(room_id, cfg, overrides)
        if request.revision != current['revision']:
            raise SettingsConflictError('設定が更新されています')
        if request.scope == 'room':
            updated = _conversation_patch(cfg, overrides, room_id, current, request.changes)
            result = room_manager.update_room_config(
                room_id, {'override_settings': updated},
                expected_value_hashes={key: value_revision(overrides, key) for key in updated},
            )
        else:
            updated = (_internal_patch(cfg, current, request.changes) if request.scope == 'internal'
                       else _conversation_patch(cfg, overrides, None, current, request.changes))
            result = config_manager.update_config_keys(
                updated, expected_value_hashes={key: value_revision(cfg, key) for key in updated},
            )
        if result is False:
            raise RuntimeError('model settings write failed')
        cfg, overrides = _read(path)
        response = _snapshot(room_id, cfg, overrides)
        response['embedding_changed'] = current['internal']['embedding'] != response['internal']['embedding']
        return response


def gemini_key_usage(config, name):
    """接続先の保存済み参照と、共通キーを使う内部処理を返す。"""
    usage = []
    keys = _keys(config)
    selected = config.get('last_api_key_name')
    if name == selected or (selected not in keys and keys and name == keys[0]):
        usage.append({'scope': 'common', 'label': 'アプリ共通の接続先'})
        _, effective = _internals(config)
        labels = {'processing': '軽量タスク', 'summarization': '要約',
                  'translation': '思考ログ翻訳', 'embedding': 'Embedding', 'decision': '判断モデル'}
        usage.extend({'scope': 'internal', 'label': '内部処理 · ' + label}
                     for role, label in labels.items()
                     if effective[role]['provider'] == 'google' and effective[role]['model'])
    rooms = Path(constants.ROOMS_DIR)
    if rooms.is_dir():
        for folder in sorted(rooms.iterdir()):
            if (not (folder / 'room_config.json').is_file()
                    or folder.is_symlink() or room_manager.is_system_room_dir(folder.name)):
                continue
            try:
                room = read_settings_json(_room_config_path(folder.name))
            except FileNotFoundError:
                continue
            if _record(room, 'override_settings').get('api_key_name') == name:
                label = _text(room.get('room_name')) or folder.name
                usage.append({'scope': 'room', 'room_id': folder.name, 'label': 'ルーム個別 · ' + label})
    return usage
