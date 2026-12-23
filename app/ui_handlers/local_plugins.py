"""ローカルプラグインの一覧とツールの表示用メタデータ。"""

from typing import Any, Dict

import gradio as gr
import pandas as pd

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _custom_tool_metadata_key(source: str, source_name: str, tool_name: str) -> str:
    try:
        from custom_tool_manager import CustomToolManager
        return CustomToolManager.metadata_key(source, source_name, tool_name)
    except Exception:
        return f"{source}:{source_name}:{tool_name}"


def _get_custom_tool_metadata(source: str, source_name: str, tool_name: str, description: str = "") -> Dict[str, Any]:
    from . import CUSTOM_TOOL_RESULT_PROMPT_DEFAULT, _custom_tool_metadata_key, config_manager

    settings = config_manager.CONFIG_GLOBAL.get("custom_tools_settings", {})
    metadata_map = settings.get("tool_metadata", {})
    key = _custom_tool_metadata_key(source, source_name, tool_name)
    meta = dict(metadata_map.get(key, {})) if isinstance(metadata_map.get(key), dict) else {}
    summary = meta.get("summary") or " ".join(str(description or "").split())[:180]
    return {
        "summary": summary,
        "use_when": meta.get("use_when", ""),
        "result_prompt": meta.get("result_prompt") or CUSTOM_TOOL_RESULT_PROMPT_DEFAULT,
    }


def handle_refresh_custom_tools():
    """custom_tools/ 内の全ファイルをスキャンし、有効状態を含めて Dataframe 用のデータを返す"""
    from . import (
        CUSTOM_TOOL_RESULT_PROMPT_DEFAULT,
        _custom_tool_metadata_key,
        config_manager,
        os,
    )

    plugin_dir = "custom_tools"
    if not os.path.exists(plugin_dir):
        return [[]]

    # 最新の設定をファイルから直接ロード
    config = config_manager.load_config_file()
    settings = config.get("custom_tools_settings", {})
    disabled_plugins = settings.get("disabled_local_plugins", [])
    metadata_map = settings.get("tool_metadata", {})

    # システムツールを除外
    EXCLUDED_PLUGINS = ["__init__.py", "persona_developer.py"]
    files = [f for f in os.listdir(plugin_dir) if f.endswith(".py") and f not in EXCLUDED_PLUGINS]
    files.sort()

    data = []
    for filename in files:
        is_enabled = filename not in disabled_plugins

        found_tool = False
        try:
            import importlib.util
            module_name = filename[:-3]
            file_path = os.path.abspath(os.path.join(plugin_dir, filename))
            spec = importlib.util.spec_from_file_location(module_name, file_path)
            if spec:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                for attr_name in dir(module):
                    attr = getattr(module, attr_name)
                    if hasattr(attr, "name") and hasattr(attr, "description"):
                        found_tool = True
                        tool_name = attr.name
                        desc = attr.description or ""
                        key = _custom_tool_metadata_key("local_plugin", filename, tool_name)
                        meta = dict(metadata_map.get(key, {})) if isinstance(metadata_map.get(key), dict) else {}
                        module_meta = getattr(module, "NEXUS_TOOL_METADATA", {})
                        if isinstance(module_meta, dict):
                            if isinstance(module_meta.get(tool_name), dict):
                                base = dict(module_meta[tool_name])
                                base.update(meta)
                                meta = base
                            elif any(k in module_meta for k in ("summary", "use_when", "result_prompt")):
                                base = dict(module_meta)
                                base.update(meta)
                                meta = base
                        summary = meta.get("summary") or " ".join(str(desc).split())[:180]
                        use_when = meta.get("use_when", "")
                        result_prompt = meta.get("result_prompt") or CUSTOM_TOOL_RESULT_PROMPT_DEFAULT
                        data.append([is_enabled, filename, tool_name, desc, summary, use_when, result_prompt])
        except:
            data.append([is_enabled, filename, "", "(ロード失敗)", "", "", CUSTOM_TOOL_RESULT_PROMPT_DEFAULT])

        if not found_tool and not any(row[1] == filename for row in data):
            data.append([is_enabled, filename, "", "(ツール未検出)", "", "", CUSTOM_TOOL_RESULT_PROMPT_DEFAULT])

    return data


def handle_local_tool_select(evt: gr.SelectData, df: pd.DataFrame):
    """プラグイン一覧での行選択時にファイル名をドロップダウンに反映する"""
    from . import gr

    if evt.index is None:
        return gr.update()
    row_idx = evt.index[0]
    # 2列目（インデックス1）がファイル名
    filename = df.iloc[row_idx, 1]
    return gr.update(value=filename)


def handle_refresh_local_plugin_files():
    """custom_tools/ 内の .py ファイルリストを取得する"""
    from . import gr, os

    plugin_dir = "custom_tools"
    if not os.path.exists(plugin_dir):
        return gr.update(choices=[], value=None)

    # システムツールを除外
    EXCLUDED_PLUGINS = ["__init__.py", "persona_developer.py"]
    files = [f for f in os.listdir(plugin_dir) if f.endswith(".py") and f not in EXCLUDED_PLUGINS]
    files.sort()
    return gr.update(choices=files)
