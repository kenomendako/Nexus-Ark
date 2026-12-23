"""MCPサーバー設定、接続テストとツール一覧の表示・編集。"""

from typing import Any, Dict, List

import gradio as gr
import pandas as pd

# 設定と共通ヘルパーは旧公開名での差し替えを維持するため、実行時に取得する。


def handle_mcp_type_change(server_type):
    """MCPサーバ種別変更時にUIフィールドの表示を切り替える"""
    if server_type == "stdio":
        return (
            gr.update(label="コマンド", placeholder="python"),
            gr.update(visible=True),  # 引数欄を表示
        )
    else:  # sse, streamable_http
        return (
            gr.update(label="URL", placeholder="http://localhost:8000/mcp"),
            gr.update(visible=False),  # 引数欄を隠す
        )


def handle_refresh_mcp_servers_lite():
    """軽量UI向けにMCPサーバ一覧をDataframeへ読み込む。"""
    from . import config_manager

    config = config_manager.load_config_file()
    settings = config.get("custom_tools_settings", {})
    mcp_servers = settings.get("mcp_servers", [])
    rows = [
        [
            server.get("enabled", True),
            server.get("name", ""),
            server.get("type", "stdio"),
            server.get("command") or server.get("url", ""),
            " ".join(server.get("args", [])),
            "未接続",
        ]
        for server in mcp_servers
    ]
    return gr.update(value=rows)


def handle_add_mcp_server(name, server_type, cmd_url, args_str, enabled):
    """MCPサーバを新規登録する"""
    from . import _ensure_output_count, config_manager

    if not name or not cmd_url:
        return gr.update(), "⚠️ 名前とコマンド/URLは必須です。"

    settings = config_manager.CONFIG_GLOBAL.get("custom_tools_settings", {})
    mcp_servers = settings.get("mcp_servers", [])

    existing_server = next((s for s in mcp_servers if s.get("name") == name), {})
    new_server = {
        "enabled": enabled,
        "name": name,
        "type": server_type,
        "args": args_str.split() if args_str else [],
        "disabled_tools": existing_server.get("disabled_tools", []),
        "tool_metadata": existing_server.get("tool_metadata", {}),
    }
    if server_type == "stdio":
        new_server["command"] = cmd_url
    else:  # sse, streamable_http
        new_server["url"] = cmd_url

    # 既存の同名サーバがあれば削除（上書き）
    mcp_servers = [s for s in mcp_servers if s.get("name") != name]
    mcp_servers.append(new_server)
    settings["mcp_servers"] = mcp_servers
    config_manager.save_config_if_changed("custom_tools_settings", settings)

    from custom_tool_manager import CustomToolManager
    CustomToolManager.clear_mcp_cache()

    # Dataframe表示用に整形
    df_data = [[s.get("enabled", True), s.get("name"), s.get("type"), s.get("command") or s.get("url"), " ".join(s.get("args", [])), "未接続"] for s in mcp_servers]

    return _ensure_output_count((df_data, f"✅ サーバ '{name}' を追加/更新しました。"), 2)


def handle_mcp_servers_df_change(df_data: List[List[Any]]):
    """MCPサーバ一覧（Dataframe）での変更（特に「有効」チェックボックス）を保存する"""
    from . import _df_to_rows, config_manager

    rows = _df_to_rows(df_data)
    if not rows:
        return

    settings = config_manager.CONFIG_GLOBAL.get("custom_tools_settings", {})
    mcp_servers = settings.get("mcp_servers", [])

    # Dataframeの各行をループ
    for row in rows:
        enabled, name, *_ = row
        # 該当するサーバ設定を探して「enabled」を更新
        for server in mcp_servers:
            if server.get("name") == name:
                server["enabled"] = bool(enabled)
                break

    settings["mcp_servers"] = mcp_servers
    config_manager.save_config_if_changed("custom_tools_settings", settings)

    from custom_tool_manager import CustomToolManager
    CustomToolManager.clear_mcp_cache()


def handle_mcp_server_select(evt: gr.SelectData, df: pd.DataFrame):
    """Dataframe の行選択時にその行のデータを取得する"""
    if evt.index is None:
        return None
    row_idx = evt.index[0]
    # 行全体を辞書として返す
    return df.iloc[row_idx].to_dict()


def handle_edit_mcp_server(selected_info: Dict[str, Any]):
    """選択されたサーバの情報を入力欄に反映する"""
    if selected_info is None:
        gr.Warning("編集するサーバを一覧から選択してください。")
        return gr.update(), gr.update(), gr.update(), gr.update(), gr.update()

    return (
        selected_info.get("名前", ""),
        selected_info.get("種別", "stdio"),
        selected_info.get("コマンド/URL", ""),
        selected_info.get("引数", ""),
        selected_info.get("有効", True)
    )


def handle_remove_mcp_server(selected_info: Dict[str, Any]):
    """選択されたMCPサーバを削除する"""
    from . import _ensure_output_count, config_manager

    if selected_info is None:
        gr.Warning("削除するサーバを一覧から選択してください。")
        return gr.update()

    target_name = selected_info.get("名前")

    settings = config_manager.CONFIG_GLOBAL.get("custom_tools_settings", {})
    mcp_servers = settings.get("mcp_servers", [])

    new_mcp_servers = [s for s in mcp_servers if s.get("name") != target_name]

    if len(mcp_servers) == len(new_mcp_servers):
        return gr.update()

    settings["mcp_servers"] = new_mcp_servers
    config_manager.save_config_if_changed("custom_tools_settings", settings)

    from custom_tool_manager import CustomToolManager
    CustomToolManager.clear_mcp_cache()

    df_data = [[s.get("enabled", True), s.get("name"), s.get("type"), s.get("command") or s.get("url"), " ".join(s.get("args", [])), "未接続"] for s in new_mcp_servers]
    gr.Info(f"サーバ '{target_name}' を削除しました。")
    return _ensure_output_count((df_data,), 1)[0]


def _mcp_tool_metadata_for_row(server_name: str, tool_name: str, description: str) -> Dict[str, Any]:
    from . import CUSTOM_TOOL_RESULT_PROMPT_DEFAULT, _get_custom_tool_metadata, config_manager

    settings = config_manager.CONFIG_GLOBAL.get("custom_tools_settings", {})
    mcp_servers = settings.get("mcp_servers", [])
    server_conf = next((s for s in mcp_servers if s.get("name") == server_name), {})
    server_meta = server_conf.get("tool_metadata", {})
    key_meta = _get_custom_tool_metadata("mcp", server_name, tool_name, description)
    if isinstance(server_meta.get(tool_name), dict):
        merged = dict(key_meta)
        merged.update(server_meta[tool_name])
        return {
            "summary": merged.get("summary") or key_meta["summary"],
            "use_when": merged.get("use_when", ""),
            "result_prompt": merged.get("result_prompt") or CUSTOM_TOOL_RESULT_PROMPT_DEFAULT,
        }
    return key_meta


def handle_toggle_mcp_tool(server_name, tool_name, enabled):
    """特定のMCPサーバ内のツールの有効/無効を切り替える"""
    from . import config_manager

    settings = config_manager.CONFIG_GLOBAL.get("custom_tools_settings", {})
    mcp_servers = settings.get("mcp_servers", [])

    found = False
    for server in mcp_servers:
        if server.get("name") == server_name:
            disabled_tools = server.get("disabled_tools", [])
            if enabled:
                if tool_name in disabled_tools:
                    disabled_tools.remove(tool_name)
            else:
                if tool_name not in disabled_tools:
                    disabled_tools.append(tool_name)
            server["disabled_tools"] = disabled_tools
            found = True
            break

    if found:
        config_manager.save_config_if_changed("custom_tools_settings", settings)
        from custom_tool_manager import CustomToolManager
        CustomToolManager.clear_mcp_cache()
        status = "有効" if enabled else "無効"
        return f"✅ ツール '{tool_name}' を{status}に設定しました。"
    return "⚠️ 設定の保存に失敗しました。"


async def handle_test_mcp_connection(selected_info: Dict[str, Any]):
    """MCPサーバへの接続テストを行う (非同期)"""
    from . import (
        _UI_HANDLERS_PROJECT_ROOT,
        _ensure_output_count,
        _mcp_tool_metadata_for_row,
        asyncio,
        config_manager,
        gr,
        os,
        sys,
        traceback,
    )

    if selected_info is None:
        return "⚠️ テストするサーバを一覧から選択してください。", gr.update()

    name = selected_info.get("名前", "")

    settings = config_manager.CONFIG_GLOBAL.get("custom_tools_settings", {})
    mcp_servers = settings.get("mcp_servers", [])
    server_conf = next((s for s in mcp_servers if s.get("name") == name), None)

    if not server_conf:
        return f"⚠️ サーバ '{name}' の設定が見つかりません。", gr.update()

    try:
        from mcp import ClientSession

        server_type = server_conf.get("type", "stdio")

        if server_type == "stdio":
            from mcp import StdioServerParameters
            from mcp.client.stdio import stdio_client

            # Nexus Ark のルートディレクトリを基準にする
            base_dir = _UI_HANDLERS_PROJECT_ROOT

            # コマンドが python 系なら、Nexus Ark と同じ Python を使用する
            command = server_conf["command"]
            if os.path.basename(command).rstrip("0123456789.") in ("python", ""):
                # symlink を解決すると venv 環境が壊れる場合があるためそのまま使用
                command = sys.executable

            # 引数内の相対パスを絶対パスに変換
            resolved_args = []
            for arg in server_conf.get("args", []):
                candidate = os.path.join(base_dir, arg)
                if os.path.exists(candidate):
                    resolved_args.append(os.path.abspath(candidate))
                else:
                    resolved_args.append(arg)

            # venv の site-packages を子プロセスで認識できるよう環境変数を設定
            env = os.environ.copy()
            venv_dir = os.path.join(base_dir, ".venv")
            if os.path.isdir(venv_dir):
                env["VIRTUAL_ENV"] = venv_dir
                env["PATH"] = os.path.join(venv_dir, "bin") + os.pathsep + env.get("PATH", "")

            params = StdioServerParameters(
                command=command,
                args=resolved_args,
                env=env,
                cwd=base_dir
            )

            # デバッグ: 実際に実行するコマンドをログ出力
            print(f"  - [MCP接続テスト] command={command}, args={resolved_args}, cwd={base_dir}")

            # タイムアウト付きで接続試行
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await asyncio.wait_for(session.initialize(), timeout=10.0)
                    tools_resp = await session.list_tools()

                    disabled_tools = server_conf.get("disabled_tools", [])
                    df_data = []
                    for t in tools_resp.tools:
                        is_enabled = t.name not in disabled_tools
                        meta = _mcp_tool_metadata_for_row(name, t.name, t.description or "")
                        df_data.append([is_enabled, t.name, t.description or "", meta["summary"], meta["use_when"], meta["result_prompt"]])

                    status = f"✅ 接続成功！ {len(tools_resp.tools)} 個のツールを検出しました。"
                    return _ensure_output_count((status, df_data), 2)

        elif server_type == "streamable_http":
            from mcp.client.streamable_http import streamable_http_client

            url = server_conf.get("url", "")
            if not url:
                return "⚠️ URL が指定されていません。", gr.update()

            print(f"  - [MCP接続テスト] Streamable HTTP: url={url}")

            async with streamable_http_client(url) as (read, write, _get_session_id):
                async with ClientSession(read, write) as session:
                    await asyncio.wait_for(session.initialize(), timeout=15.0)
                    tools_resp = await session.list_tools()

                    disabled_tools = server_conf.get("disabled_tools", [])
                    df_data = []
                    for t in tools_resp.tools:
                        is_enabled = t.name not in disabled_tools
                        meta = _mcp_tool_metadata_for_row(name, t.name, t.description or "")
                        df_data.append([is_enabled, t.name, t.description or "", meta["summary"], meta["use_when"], meta["result_prompt"]])

                    status = f"✅ Streamable HTTP 接続成功！ {len(tools_resp.tools)} 個のツールを検出しました。"
                    return _ensure_output_count((status, df_data), 2)

        elif server_type == "sse":
            from mcp.client.sse import sse_client

            url = server_conf.get("url", "")
            if not url:
                return "⚠️ URL が指定されていません。", gr.update()

            print(f"  - [MCP接続テスト] SSE: url={url}")

            async with sse_client(url) as (read, write):
                async with ClientSession(read, write) as session:
                    await asyncio.wait_for(session.initialize(), timeout=15.0)
                    tools_resp = await session.list_tools()

                    disabled_tools = server_conf.get("disabled_tools", [])
                    df_data = []
                    for t in tools_resp.tools:
                        is_enabled = t.name not in disabled_tools
                        meta = _mcp_tool_metadata_for_row(name, t.name, t.description or "")
                        df_data.append([is_enabled, t.name, t.description or "", meta["summary"], meta["use_when"], meta["result_prompt"]])

                    status = f"✅ SSE 接続成功！ {len(tools_resp.tools)} 個のツールを検出しました。"
                    return _ensure_output_count((status, df_data), 2)

        elif server_type == "simple_http":
            import httpx
            url = server_conf.get("url", "")
            if not url:
                return "⚠️ URL が指定されていません。", gr.update()

            print(f"  - [MCP接続テスト] Simple HTTP (JSON-RPC): url={url}")

            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/list",
                "params": {}
            }
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, json=payload, headers={"Content-Type": "application/json"})
                resp.raise_for_status()
                data = resp.json()

                if "result" in data and "tools" in data["result"]:
                    tools = data["result"]["tools"]
                    disabled_tools = server_conf.get("disabled_tools", [])
                    df_data = []
                    for t in tools:
                        t_name = t.get("name", "")
                        t_desc = t.get("description", "")
                        is_enabled = t_name not in disabled_tools
                        meta = _mcp_tool_metadata_for_row(name, t_name, t_desc)
                        df_data.append([is_enabled, t_name, t_desc, meta["summary"], meta["use_when"], meta["result_prompt"]])

                    status = f"✅ Simple HTTP 接続成功！ {len(tools)} 個のツールを検出しました。"
                    return _ensure_output_count((status, df_data), 2)
                else:
                    return f"❌ 接続成功しましたが、無効なレスポンス形式です: {data}", gr.update()

        else:
            return f"⚠️ 未対応のトランスポート種別: {server_type}", gr.update()

    except Exception as e:
        traceback.print_exc()
        hint = ""
        err_str = str(e)
        if "null bytes" in err_str or "ELF" in err_str:
            hint = "\n💡 ヒント: 「コマンド」欄にはバイナリのフルパスではなく、`python3` や `uv run python3` のようなコマンド名を入力してください。"
        elif "No such file" in err_str:
            hint = "\n💡 ヒント: コマンドまたは引数のパスが見つかりません。パスが正しいか確認してください。"
        return f"❌ 接続失敗: {err_str}{hint}", gr.update()


def handle_mcp_tools_config_change(df_data, selected_info):
    """MCPツールの個別有効/無効設定を保存する"""
    from . import (
        CUSTOM_TOOL_RESULT_PROMPT_DEFAULT,
        _df_to_rows,
        _save_custom_tool_metadata,
        config_manager,
    )

    rows = _df_to_rows(df_data)
    if not selected_info or not rows:
        return

    server_name = selected_info.get("名前")
    if not server_name:
        return

    settings = config_manager.CONFIG_GLOBAL.get("custom_tools_settings", {})
    mcp_servers = settings.get("mcp_servers", [])

    for server in mcp_servers:
        if server.get("name") == server_name:
            disabled_tools = []
            tool_metadata = dict(server.get("tool_metadata", {}))
            for row in rows:
                if len(row) < 3:
                    continue
                enabled = row[0]
                tool_name = row[1]
                if not enabled:
                    disabled_tools.append(tool_name)
                summary = row[3] if len(row) > 3 else ""
                use_when = row[4] if len(row) > 4 else ""
                result_prompt = row[5] if len(row) > 5 else ""
                if tool_name:
                    tool_metadata[tool_name] = {
                        "summary": (summary or "").strip(),
                        "use_when": (use_when or "").strip(),
                        "result_prompt": (result_prompt or "").strip() or CUSTOM_TOOL_RESULT_PROMPT_DEFAULT,
                    }
                    _save_custom_tool_metadata("mcp", server_name, tool_name, summary, use_when, result_prompt)
            server["disabled_tools"] = disabled_tools
            server["tool_metadata"] = tool_metadata
            break

    config_manager.save_config_if_changed("custom_tools_settings", settings)
    from custom_tool_manager import CustomToolManager
    CustomToolManager.clear_mcp_cache()
