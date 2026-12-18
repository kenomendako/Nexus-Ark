"""独自UIのローカルプラグインと MCP サーバー設定。"""
from __future__ import annotations

import ast
import asyncio
from copy import deepcopy
from pathlib import Path
import re
import threading
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

import config_manager
import constants
from custom_tool_manager import CustomToolManager
from file_lock_utils import Timeout
from settings_snapshot import SettingsConflictError, read_settings_json, value_revision

_SETTINGS = "custom_tools_settings"
PLUGIN_ROOT = Path(__file__).resolve().parents[1] / "custom_tools"
_HIDDEN_PLUGINS = {"__init__.py", "persona_developer.py"}
_NAME = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128, pattern=r"^[^/\\\x00-\x1F\x7F]+$")]
_TEXT = Annotated[str, StringConstraints(max_length=10000)]
_SECRET = Annotated[SecretStr, Field(max_length=8192)]
_SERVER_TYPES = ("stdio", "streamable_http", "sse", "simple_http")
_LOCK = threading.RLock()
_CONNECTIONS: dict[str, tuple[str, str, list[tuple[str, str]]]] = {}


def _error(status, code, message):
    return HTTPException(status, {"code": code, "message": message}, headers={"Cache-Control": "no-store"})


class _PrivateRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request: Request):
            try:
                response = await original(request)
            except RequestValidationError:
                raise _error(422, "external_tools_invalid", "入力内容を確認してください。") from None
            except (SettingsConflictError, Timeout):
                raise _error(409, "external_tools_changed", "設定が変更されました。再読み込みしてから編集してください。") from None
            except (OSError, ValueError):
                raise _error(503, "external_tools_io", "拡張ツール設定を読み書きできませんでした。") from None
            response.headers["Cache-Control"] = "no-store"
            return response

        return handler


router = APIRouter(prefix="/api/v1/desktop/external-tools", route_class=_PrivateRoute)


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Enabled(_Input):
    enabled: bool


class _Metadata(_Input):
    summary: _TEXT | None = None
    use_when: _TEXT | None = None
    result_prompt: _TEXT | None = None


class _PluginUpdate(_Input):
    enabled: bool | None = None
    tools: dict[_NAME, _Metadata] | None = Field(default=None, max_length=200)


class _ServerUpdate(_Input):
    name: _NAME | None = None
    type: Literal["stdio", "streamable_http", "sse", "simple_http"] | None = None
    enabled: bool | None = None
    command: _SECRET | None = None
    url: _SECRET | None = None
    args: list[_SECRET] | None = Field(default=None, max_length=200)
    env: dict[_NAME, _SECRET | None] | None = Field(default=None, max_length=100)
    headers: dict[_NAME, _SECRET | None] | None = Field(default=None, max_length=100)
    tools: dict[_NAME, _Metadata] | None = Field(default=None, max_length=200)
    disabled_tools: list[_NAME] | None = Field(default=None, max_length=200)


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


def _read():
    config = read_settings_json(constants.CONFIG_FILE)
    return config, _mapping(config.get(_SETTINGS))


def _write(config, settings):
    config_manager.update_config_keys({_SETTINGS: settings}, expected_value_hashes={_SETTINGS: value_revision(config, _SETTINGS)})
    CustomToolManager.clear_mcp_cache()


def _plugins():
    try:
        root = PLUGIN_ROOT.resolve(strict=True)
    except FileNotFoundError:
        return []
    return sorted(
        path for path in root.glob("*.py")
        if path.name not in _HIDDEN_PLUGINS and not path.is_symlink() and path.is_file()
    )


def _decorator_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _local_declarations(path):
    try:
        if path.stat().st_size > 1024 * 1024:
            return [], {}
        tree = ast.parse(path.read_bytes(), filename=path.name)
    except (OSError, SyntaxError, ValueError):
        return [], {}
    decorator_names = {"tool"}
    for stmt in tree.body:
        if isinstance(stmt, ast.ImportFrom):
            decorator_names.update(alias.asname or alias.name for alias in stmt.names if alias.name == "tool")
    declared = {}
    metadata = {}
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in stmt.decorator_list:
                target = decorator.func if isinstance(decorator, ast.Call) else decorator
                if _decorator_name(target) in decorator_names:
                    name = stmt.name
                    if isinstance(decorator, ast.Call) and decorator.args:
                        explicit = decorator.args[0]
                        if isinstance(explicit, ast.Constant) and isinstance(explicit.value, str):
                            name = explicit.value
                    declared[name] = ast.get_docstring(stmt) or ""
                    break
        targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target] if isinstance(stmt, ast.AnnAssign) else []
        if any(isinstance(node, ast.Name) and node.id == "NEXUS_TOOL_METADATA" for node in targets):
            try:
                metadata = _mapping(ast.literal_eval(stmt.value))
            except (ValueError, TypeError, SyntaxError, RecursionError):
                metadata = {}
    return list(declared.items()), metadata


def _tool_view(source, owner, name, description, overrides, enabled=True):
    meta = CustomToolManager()._normalize_tool_metadata(
        source=source, source_name=owner, tool_name=name, description=description, metadata=overrides,
    )
    return {
        "name": name, "description": description, "enabled": enabled,
        **{key: str(meta[key] or "") for key in ("summary", "use_when", "result_prompt")},
    }


def _plugin_view(path, settings):
    tools, file_metadata = _local_declarations(path)
    stored = _mapping(settings.get("tool_metadata"))
    enabled = path.name not in _list(settings.get("disabled_local_plugins"))
    rows = []
    for name, description in tools:
        per_tool = _mapping(file_metadata.get(name)) or file_metadata
        key = CustomToolManager.metadata_key("local_plugin", path.name, name)
        rows.append(_tool_view("local_plugin", path.name, name, description, {**per_tool, **_mapping(stored.get(key))}, enabled))
    return {"filename": path.name, "path": "custom_tools/" + path.name, "type": "python", "enabled": enabled, "tools": rows}


def _server_records(settings):
    return _list(settings.get("mcp_servers"))


def _find_server(records, name):
    for index, server in enumerate(records):
        if isinstance(server, dict) and server.get("name") == name:
            return index, server
    raise _error(404, "mcp_not_found", "指定された MCP サーバーが見つかりません。")


def _signature(server):
    return value_revision(server, "type") + "." + ".".join(
        value_revision(server, key) for key in ("command", "url", "args", "env", "headers")
    )


def _flags(values):
    return {key: {"registered": isinstance(value, str) and bool(value)} for key, value in _mapping(values).items()}


def _secret_literals(server):
    values = [
        server.get("command"), server.get("url"), *_list(server.get("args")),
        *_mapping(server.get("headers")).values(), *_mapping(server.get("env")).values(),
    ]
    from urllib.parse import parse_qsl
    for value in tuple(values):
        if not isinstance(value, str):
            continue
        if value.startswith("Bearer ") or value.startswith("Basic "):
            values.append(value.split(" ", 1)[1])
        if value.startswith("-") and "=" in value:
            values.append(value.split("=", 1)[1])
    try:
        values.extend(value for _, value in parse_qsl(urlsplit(server.get("url") or "").query))
    except ValueError:
        pass
    return sorted({value for value in values if isinstance(value, str) and value}, key=len, reverse=True)


def _redactor(server):
    secrets = _secret_literals(server)

    def redact(text):
        return next((s for s in (text,) if isinstance(s, str)), "") if not secrets else _redact(text, secrets)

    return redact


def _redact(text, secrets):
    value = text if isinstance(text, str) else ""
    for secret in secrets:
        value = value.replace(secret, "［非表示］")
    return value


def _mcp_view(server, settings):
    name = server.get("name", "")
    server_type = server.get("type", "stdio")
    saved = _CONNECTIONS.get(name)
    status, discovered = saved[1:] if saved and saved[0] == _signature(server) else ("untested", [])
    redact = _redactor(server)
    local_meta = _mapping(server.get("tool_metadata"))
    stored = _mapping(settings.get("tool_metadata"))
    disabled = _list(server.get("disabled_tools"))
    by_name = dict(discovered)
    prefix = CustomToolManager.metadata_key("mcp", name, "")
    configured = [key[len(prefix):] for key in stored if key.startswith(prefix)]
    for tool_name in [*local_meta, *disabled, *configured]:
        by_name.setdefault(tool_name, "")
    tools = []
    for tool_name, description in by_name.items():
        key = CustomToolManager.metadata_key("mcp", name, tool_name)
        tool_view = _tool_view("mcp", name, tool_name, description, {
            **_mapping(local_meta.get(tool_name)), **_mapping(stored.get(key)),
        }, tool_name not in disabled)
        tools.append({key: redact(value) if isinstance(value, str) else value for key, value in tool_view.items()})
    return {
        "name": name, "type": server_type, "enabled": bool(server.get("enabled", True)), "connection_status": status,
        "command_registered": bool(server.get("command")), "url_registered": bool(server.get("url")),
        "args_registered": bool(server.get("args")), "env": _flags(server.get("env")),
        "headers": _flags(server.get("headers")), "tools": tools,
    }


def _snapshot(settings):
    return {
        "enabled": bool(settings.get("enabled", True)),
        "plugins": [_plugin_view(path, settings) for path in _plugins()],
        "mcp_servers": [_mcp_view(server, settings) for server in _server_records(settings) if isinstance(server, dict)],
    }


@router.get("")
def get_external_tools():
    with _LOCK:
        _, settings = _read()
        return _snapshot(settings)


@router.put("")
def save_external_tools(payload: _Enabled):
    with _LOCK:
        config, settings = _read()
        settings = {**settings, "enabled": payload.enabled}
        _write(config, settings)
        return _snapshot(settings)


@router.put("/plugins/{filename}")
def update_plugin(filename: str, payload: _PluginUpdate):
    path = next((path for path in _plugins() if path.name == filename), None)
    if path is None:
        raise _error(404, "plugin_not_found", "指定されたプラグインが見つかりません。")
    with _LOCK:
        config, before = _read()
        settings = deepcopy(before)
        if payload.enabled is not None:
            disabled = set(_list(settings.get("disabled_local_plugins")))
            (disabled.discard if payload.enabled else disabled.add)(filename)
            settings["disabled_local_plugins"] = sorted(disabled)
        if payload.tools:
            allowed = dict(_local_declarations(path)[0])
            stored = dict(_mapping(settings.get("tool_metadata")))
            for tool_name, change in payload.tools.items():
                if tool_name not in allowed:
                    raise _error(404, "tool_not_found", "指定されたツールが見つかりません。")
                key = CustomToolManager.metadata_key("local_plugin", filename, tool_name)
                stored[key] = {**_mapping(stored.get(key)), **change.model_dump(exclude_none=True)}
            settings["tool_metadata"] = stored
        if settings != before:
            _write(config, settings)
        return _snapshot(settings)


@router.post("/reload")
def reload_external_tools():
    CustomToolManager.clear_mcp_cache()
    return get_external_tools()


def _secret_updates(server, field, changes):
    if changes is None:
        return
    values = dict(_mapping(server.get(field)))
    for key, secret in changes.items():
        if field == "env":
            valid_key = re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) is not None
        else:
            valid_key = re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", key) is not None
        if not valid_key:
            raise _error(422, "invalid_mcp_secret_key", "環境変数またはヘッダーのキー名を確認してください。")
        if field == "headers":
            existing = next((name for name in values if name.lower() == key.lower()), key)
            values.pop(existing, None)
        if secret is None:
            values.pop(key, None)
            continue
        value = secret.get_secret_value()
        if "\x00" in value or (field == "headers" and (not value.isascii() or "\r" in value or "\n" in value)):
            raise _error(422, "invalid_mcp_secret_value", "環境変数またはヘッダーの値を確認してください。")
        values[key] = value
    server[field] = values


def _updated_server(current, change):
    server = dict(current)
    for key in ("name", "type", "enabled"):
        value = getattr(change, key)
        if value is not None:
            server[key] = value
    if change.command is not None:
        server["command"] = change.command.get_secret_value().strip()
    if change.url is not None:
        server["url"] = change.url.get_secret_value().strip()
    if change.args is not None:
        server["args"] = [arg.get_secret_value() for arg in change.args]
    for key in ("env", "headers"):
        _secret_updates(server, key, getattr(change, key))
    if change.disabled_tools is not None:
        server["disabled_tools"] = list(dict.fromkeys(change.disabled_tools))
    if not server.get("name"):
        raise _error(422, "mcp_missing_name", "サーバー名を入力してください。")
    if server.get("type") == "stdio":
        if not server.get("command") or "\x00" in server["command"] or any("\x00" in arg for arg in _list(server.get("args"))):
            raise _error(422, "mcp_missing_command", "起動コマンドと引数を確認してください。")
    elif server.get("type") in _SERVER_TYPES:
        try:
            url = urlsplit(server.get("url", ""))
            if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
                raise ValueError
            _ = url.port
        except (ValueError, TypeError):
            raise _error(422, "mcp_invalid_url", "ユーザー情報を含まない HTTP または HTTPS の URL を入力してください。") from None
    else:
        raise _error(422, "mcp_invalid_type", "接続方式を選択してください。")
    return server


def _save_server(change, name=None):
    with _LOCK:
        config, before = _read()
        settings = deepcopy(before)
        records = list(_server_records(settings))
        if name is None:
            index, previous = len(records), {"enabled": True, "type": "stdio"}
        else:
            index, previous = _find_server(records, name)
        target = _updated_server(previous, change)
        if any(i != index and _mapping(item).get("name") == target["name"] for i, item in enumerate(records)):
            raise _error(409, "mcp_name_in_use", "このサーバー名はすでに使われています。")
        records[index:index + 1] = [target]
        settings["mcp_servers"] = records
        if name is not None and name != target["name"]:
            metadata = _mapping(settings.get("tool_metadata"))
            old_prefix = CustomToolManager.metadata_key("mcp", name, "")
            new_prefix = CustomToolManager.metadata_key("mcp", target["name"], "")
            settings["tool_metadata"] = {
                (new_prefix + key[len(old_prefix):] if key.startswith(old_prefix) else key): value
                for key, value in metadata.items()
            }
        if change.tools:
            metadata = dict(_mapping(settings.get("tool_metadata")))
            for tool_name, edits in change.tools.items():
                key = CustomToolManager.metadata_key("mcp", target["name"], tool_name)
                metadata[key] = {**_mapping(metadata.get(key)), **edits.model_dump(exclude_none=True)}
            settings["tool_metadata"] = metadata
        if settings != before:
            _write(config, settings)
        if name is not None and name != target["name"]:
            _CONNECTIONS.pop(name, None)
        return _snapshot(settings)


@router.post("/mcp")
def create_mcp_server(payload: _ServerUpdate):
    return _save_server(payload)


@router.put("/mcp/{name}")
def update_mcp_server(name: str, payload: _ServerUpdate):
    return _save_server(payload, name)


@router.delete("/mcp/{name}")
def delete_mcp_server(name: str):
    with _LOCK:
        config, before = _read()
        settings = deepcopy(before)
        records = list(_server_records(settings))
        index, _ = _find_server(records, name)
        records.pop(index)
        settings["mcp_servers"] = records
        prefix = CustomToolManager.metadata_key("mcp", name, "")
        if "tool_metadata" in settings:
            settings["tool_metadata"] = {key: value for key, value in _mapping(settings["tool_metadata"]).items() if not key.startswith(prefix)}
        _write(config, settings)
        _CONNECTIONS.pop(name, None)
        return _snapshot(settings)


async def _discover_mcp(server):
    tools = await CustomToolManager()._fetch_tools_from_mcp_server(server)
    return [(tool.name, tool.description or "") for tool in tools]


@router.post("/mcp/{name}/test")
async def test_mcp_server(name: str):
    with _LOCK:
        _, settings = _read()
        _, server = _find_server(_server_records(settings), name)
    signature = _signature(server)
    try:
        tools = await asyncio.wait_for(_discover_mcp(server), timeout=20)
        status = "connected"
    except Exception:
        status, tools = "failed", []
    with _LOCK:
        _, settings = _read()
        _, current = _find_server(_server_records(settings), name)
        if _signature(current) != signature:
            raise _error(409, "external_tools_changed", "接続テスト中に設定が変更されました。")
        _CONNECTIONS[name] = (signature, status, tools)
        return _snapshot(settings)
