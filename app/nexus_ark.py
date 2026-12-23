# === [CRITICAL FIX FOR EMBEDDED PYTHON] ===
# This block MUST be at the absolute top of the file.
import sys
sys.dont_write_bytecode = True

import os
import base64
import psutil


# Get the absolute path of the directory where this script is located.
# This ensures that even in an embedded environment, Python knows where to find other modules.
script_dir = os.path.dirname(os.path.abspath(__file__))

# Add the script's directory to Python's module search path.
if script_dir not in sys.path:
    sys.path.insert(0, script_dir)
# === [END CRITICAL FIX] ===

import closet_manager

# --- [ロギング設定の強制上書き] ---
import logging
import logging.config
from pathlib import Path
from sys import stdout

LOGS_DIR = Path(os.getenv("MEMOS_BASE_PATH", Path.cwd())) / ".memos" / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE_PATH = LOGS_DIR / "nexus_ark.log"

LOGGING_CONFIG = {
    "version": 1, "disable_existing_loggers": False,
    "formatters": { "standard": { "format": "%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(funcName)s - %(message)s" } },
    "handlers": {
        "console": { "level": "INFO", "class": "logging.StreamHandler", "stream": stdout, "formatter": "standard" },
        "file": {
            "level": "INFO", "class": "concurrent_log_handler.ConcurrentRotatingFileHandler",
            "filename": LOG_FILE_PATH, "maxBytes": 1024 * 1024 * 10, "backupCount": 5,
            "formatter": "standard", "use_gzip": True,
        },
    },
    "root": { "level": "INFO", "handlers": ["console", "file"] },
    "loggers": {
        "nexus_ark": { "level": "INFO", "propagate": True },
        "memos": { "level": "WARNING", "propagate": True },
        "gradio": { "level": "WARNING", "propagate": True },
        "httpx": { "level": "WARNING", "propagate": True },
        "neo4j": { "level": "WARNING", "propagate": True },
        "PIL": { "level": "WARNING", "propagate": False },
        "urllib3": { "level": "WARNING", "propagate": True },
    },
}
logging.config.dictConfig(LOGGING_CONFIG)
# この一行が、他のライブラリによる設定の上書きを完全に禁止する
logging.config.dictConfig = lambda *args, **kwargs: None
print("--- [Nexus Ark] アプリケーション固有のロギング設定を適用しました ---")
print("--- [Nexus Ark] ライブラリを読み込み中... (初回は2〜3分かかる場合があります) ---")
# --- [ここまでが新しいブロック] ---



def wire_response_reasoning_events(demo, global_panel, room_panel, global_inputs, room_inputs):
    """応答推論パネルの読込と明示保存を、既存のモデル選択へ接続する。"""
    from ui_handlers import response_reasoning as reasoning_handlers

    gr.on(
        triggers=[component.change for component in global_inputs],
        fn=reasoning_handlers.load_global,
        inputs=global_inputs, outputs=global_panel["outputs"],
        show_progress="hidden", api_visibility="private",
        trigger_mode="always_last",
    )
    gr.on(
        triggers=[component.change for component in room_inputs],
        fn=reasoning_handlers.load_room,
        inputs=room_inputs, outputs=room_panel["outputs"],
        show_progress="hidden", api_visibility="private",
        trigger_mode="always_last",
    )
    global_panel["refresh"].click(
        fn=reasoning_handlers.load_global,
        inputs=global_inputs, outputs=global_panel["outputs"],
        show_progress="hidden", api_visibility="private",
    )
    room_panel["refresh"].click(
        fn=reasoning_handlers.load_room,
        inputs=room_inputs, outputs=room_panel["outputs"],
        show_progress="hidden", api_visibility="private",
    )
    global_panel["effort"].change(
        fn=reasoning_handlers.update_budget,
        inputs=[global_panel["effort"], global_panel["state"]],
        outputs=[global_panel["budget"]],
        show_progress="hidden", api_visibility="private",
    )
    room_panel["effort"].change(
        fn=reasoning_handlers.update_budget,
        inputs=[room_panel["effort"], room_panel["state"]],
        outputs=[room_panel["budget"]],
        show_progress="hidden", api_visibility="private",
    )
    global_panel["save"].click(
        fn=reasoning_handlers.save_global,
        inputs=global_inputs + [global_panel["effort"], global_panel["budget"], global_panel["state"]],
        outputs=global_panel["outputs"],
        show_progress="hidden", api_visibility="private",
    )
    room_panel["save"].click(
        fn=reasoning_handlers.save_room,
        inputs=room_inputs + [room_panel["effort"], room_panel["budget"], room_panel["state"]],
        outputs=room_panel["outputs"],
        show_progress="hidden", api_visibility="private",
    )


def _env_flag(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _outing_mode_visibility_js(mode: str) -> str:
    """お出かけ本文の初回DOM生成中も、クリック直後から進行状況を表示する。"""
    panel_ids = {
        "setup": "outing_lite_setup",
        "independent": "outing_lite_independent",
        "export": "outing_export_panel",
        "import": "outing_import_panel",
    }
    mode_labels = {
        "setup": "Nexus Ark Lite",
        "independent": "Lite独立モード",
        "export": "外部AIへ持ち出す",
        "import": "外部AIから帰宅",
    }
    target_id = panel_ids[mode]
    serialized_ids = json.dumps(list(panel_ids.values()), ensure_ascii=False)
    serialized_target = json.dumps(target_id, ensure_ascii=False)
    serialized_label = json.dumps(mode_labels[mode], ensure_ascii=False)
    return f"""() => {{
        const panelIds = {serialized_ids};
        const targetId = {serialized_target};
        const modeLabel = {serialized_label};
        const feedback = document.querySelector(
            "#outing_mode_loading_feedback .outing-mode-loading-message"
        );
        if (feedback) {{
            feedback.textContent = `「${{modeLabel}}」を開いています… 初回は数秒かかる場合があります。`;
            feedback.hidden = false;
        }}
        window.__nexusOutingModeRequest = targetId;
        if (window.__nexusOutingModeTimer) {{
            window.clearInterval(window.__nexusOutingModeTimer);
        }}
        for (const panelId of panelIds) {{
            const panel = document.getElementById(panelId);
            if (!panel) continue;
            const shouldShow = panelId === targetId;
            panel.classList.toggle("hide", !shouldShow);
            panel.classList.toggle("hidden", !shouldShow);
            if (shouldShow) {{
                panel.style.removeProperty("display");
            }} else {{
                panel.style.setProperty("display", "none", "important");
            }}
        }}
        let attempts = 0;
        const waitForPanel = window.setInterval(() => {{
            attempts += 1;
            if (window.__nexusOutingModeRequest !== targetId) {{
                window.clearInterval(waitForPanel);
                return;
            }}
            const target = document.getElementById(targetId);
            if (target) {{
                target.classList.remove("hide", "hidden");
                target.style.removeProperty("display");
                if (feedback) feedback.hidden = true;
                window.clearInterval(waitForPanel);
            }} else if (attempts >= 100) {{
                if (feedback) {{
                    feedback.textContent = "表示に時間がかかっています。もう一度ボタンを押してください。";
                }}
                window.clearInterval(waitForPanel);
            }}
        }}, 100);
        window.__nexusOutingModeTimer = waitForPanel;
    }}"""


from launch_runtime import _ensure_localhost_no_proxy, _resolve_gradio_port


def _consume_restart_marker() -> bool:
    """更新再起動マーカーがあれば削除し、鮮度10分以内ならTrueを返す。

    マーカーは UpdateManager.trigger_restart() が書き込む。クラッシュ等で
    ランチャー再起動に至らず残留した古いマーカーは、削除だけして無効扱いにする。
    """
    marker = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "cache", "restart_pending.marker"
    )
    try:
        if os.path.exists(marker):
            import time
            fresh = (time.time() - os.path.getmtime(marker)) < 600
            os.remove(marker)
            return fresh
    except Exception:
        pass
    return False


def _should_open_local_browser() -> bool:
    """Gradioのポート再試行前に一度だけ再起動マーカーを消費する。"""
    if os.environ.get("NEXUS_ARK_NO_BROWSER") == "1":
        print("--- [Open] NEXUS_ARK_NO_BROWSER=1 のためブラウザ自動起動をスキップします ---")
        return False
    if _consume_restart_marker():
        print("--- [Open] 更新後の再起動のため新規タブは開きません（更新前のタブが自動リロードされます） ---")
        return False
    return True


def _open_local_browser_later(port: int, desktop_port: int | None, cancelled) -> None:
    def _open() -> None:
        try:
            import time
            import webbrowser
            time.sleep(6.0)
            if cancelled.is_set():
                return
            url = f"http://127.0.0.1:{port}"
            if desktop_port is not None:
                from api import server
                if server.desktop_gateway_ready(desktop_port):
                    code = server.issue_desktop_launch_code()
                    url = f"http://127.0.0.1:{desktop_port}/desktop/#launch={code}"
                else:
                    print("--- [Open] 独自UIを起動できないため旧画面を開きます ---")
            webbrowser.open(url, new=2)
        except Exception:
            print("--- [Browser Warning] ブラウザの自動起動に失敗しました ---")

    try:
        import threading
        threading.Thread(target=_open, daemon=True).start()
    except Exception as e:
        print(f"--- [Browser Warning] ブラウザ起動スレッドを開始できませんでした: {e} ---")


def _start_update_trial_ready_monitor(port: int) -> None:
    """原子更新trial時だけ、HTTP ready後の成功marker監視を開始する。"""
    if os.environ.get("NEXUS_ARK_UPDATE_TRIAL") != "1":
        return
    try:
        from update_host.trial import start_trial_ready_monitor

        start_trial_ready_monitor(Path(script_dir), port)
        print("--- [Update Trial] 起動成功markerの監視を開始しました ---")
    except Exception as exc:
        print(f"--- [Update Trial Error] marker監視を開始できません: {exc} ---")
        raise


def _style_tag_to_css(style_text: str) -> str:
    """gr.HTML用の<style>...</style>文字列をlaunch(css=...)用のCSSへ変換する。"""
    if not isinstance(style_text, str):
        return ""
    return style_text.replace("<style>", "", 1).replace("</style>", "", 1)

# --- [Gradio警告の抑制] ---
# Gradioの`special_args`関数がlambdaシグネチャを正しく解析できず、
# 起動時に大量の「Unexpected argument. Filling with None.」警告を出力する問題を抑制
import warnings
warnings.filterwarnings("ignore", message="Unexpected argument. Filling with None.")
# --- [ここまで] ---

# nexus_ark.py (v18: グループ会話FIX・最終版)

import shutil
import utils
import json
import gradio as gr
import traceback
import pandas as pd
import config_manager, room_manager, alarm_manager, ui_handlers, constants, onboarding_manager, timers, lite_travel
from ui_sections.debug_console_tab import build_debug_console_tab
from ui_sections.chat_management_tabs import build_chat_management_tabs
from ui_sections.chat_conversation_tab import build_chat_conversation_tab
from ui_sections.atelier_delegation_tab import build_atelier_delegation_tab
from ui_sections.world_builder_tab import build_world_builder_tab
from ui_sections.items_closet_tab import build_items_closet_tab
from ui_sections.settings_common_tab import build_settings_common_tab
from ui_sections.settings_individual_tab import build_settings_individual_tab
from ui_sections.settings_tools_tabs import (
    build_design_tab,
    build_time_tabs,
    build_room_management_tabs,
    build_chat_tools_tabs,
    build_location_tabs,
)
from ui_sections.autonomy_tab import build_room_autonomy_tab
from ui_sections.memory_notes_tab import build_memory_notes_tab
from ui_sections.external_connections_tab import build_external_connections_tab
from ui_sections.knowledge_tab import build_knowledge_tab
ui_handlers.log_memory_diagnostics("app_imports:after_core_imports")
try:
    import discord_manager
except ImportError:
    print("--- [WARNING] Discord dependencies not found. Discord features will be disabled. ---")
    discord_manager = None

try:
    import line_manager
except ImportError:
    print("--- [WARNING] LINE dependencies not found. LINE features will be disabled. ---")
    line_manager = None

from game.chess_engine import game_instance

def handle_user_chess_move(move_json):
    """
    Handle move from frontend (JS).
    move_json: '{"from": "e2", "to": "e4"}'

    Returns (fen, status_message).
    - Legal move: updates game state, returns new FEN and success message.
    - Illegal move: logs the attempt to chat (so persona can teach), returns current FEN and error.
    """
    if not move_json:
        return game_instance.get_fen(), "No move data"

    try:
        move_data = json.loads(move_json)
        start_sq = move_data.get("from")
        end_sq = move_data.get("to")
        move_str = f"{start_sq}{end_sq}"

        # Attempt the move
        move_successful = False
        error_msg = None
        try:
            game_instance.make_move(move_str)
            move_successful = True
        except ValueError as e:
            # Retry with promotion to queen (for pawn reaching last rank)
            try:
                game_instance.make_move(move_str + "q")
                move_successful = True
            except ValueError as e2:
                error_msg = str(e2) if "illegal" in str(e2).lower() else str(e)

        if move_successful:
            return game_instance.get_fen(), f"Moved: {move_str}"
        else:
            # --- Record illegal move attempt for persona visibility ---
            # The persona can see this via read_board_state tool
            game_instance.record_illegal_attempt(start_sq, end_sq, error_msg or "不正な手")
            print(f"  - [Chess] ユーザーが不正な手を試みました: {start_sq} → {end_sq} (理由: {error_msg})")

            return game_instance.get_fen(), f"Illegal move: {move_str}"
    except Exception as e:
        print(f"Chess move error: {e}")
        return game_instance.get_fen(), f"Error: {e}"


if not utils.acquire_lock():
    print("ロックが取得できなかったため、アプリケーションを終了します。")
    if os.name == "nt": os.system("pause")
    else: input("続行するにはEnterキーを押してください...")
    sys.exit(1)
os.environ["MEM0_TELEMETRY_ENABLED"] = "false"

# --- [依存関係定義の自動同期] ---
# 配布版（app/ ディレクトリ内で実行）の場合、自動更新で app/pyproject.toml は
# 最新になるが、ルートの pyproject.toml が古いままになる「鶏と卵」問題がある。
# ここで差異を検出して自動コピーし、ランチャーの uv sync で新ライブラリが
# インストールされるよう再起動シグナル (exit 123) を発行する。
try:
    _app_dir = Path(script_dir)
    _parent_dir = _app_dir.parent
    _app_pyproject = _app_dir / "pyproject.toml"
    _root_pyproject = _parent_dir / "pyproject.toml"
    _root_start_bat = _parent_dir / "Start.bat"  # 配布版の判定に使用

    if (
        _app_dir.name == "app"
        and _root_start_bat.exists()
        and _app_pyproject.exists()
    ):
        _needs_sync = False
        if not _root_pyproject.exists():
            _needs_sync = True
        else:
            _needs_sync = _app_pyproject.read_bytes() != _root_pyproject.read_bytes()

        if _needs_sync:
            import shutil as _shutil
            _shutil.copy2(str(_app_pyproject), str(_root_pyproject))
            print("--- [AutoSync] ルートの pyproject.toml を app/ から同期しました。依存関係を更新するため再起動します... ---")
            utils.release_lock()
            os._exit(123)  # ランチャーの uv sync → 再起動ループに入る
except Exception as _sync_err:
    print(f"--- [AutoSync Warning] pyproject.toml 同期チェックでエラー（無視して続行）: {_sync_err} ---")

try:
    config_manager.load_config()

    launch_mode = config_manager.desktop_launch_mode(
        config_manager.CONFIG_GLOBAL, os.getenv("NEXUS_ARK_DEFAULT_UI", "")
    )
    if launch_mode == "desktop":
        try:
            config_manager.prepare_desktop_gateway()
        except Exception:
            print("--- [Open] 所有者認証を準備できないため旧画面を開きます ---")
            launch_mode = "gradio"

    api_gateway_settings = config_manager.CONFIG_GLOBAL.get("api_gateway_settings", {}) or {}
    api_host = config_manager.gateway_launch_host(api_gateway_settings, launch_mode == "desktop")
    api_gateway_port = int(os.getenv("NEXUS_ARK_API_PORT") or api_gateway_settings.get("port") or 8000)

    # --- [初回起動シーケンス] ---
    # characters/_shared のような管理用データだけがある新規配布環境でも、
    # 実ルームがなければサンプルペルソナを展開する。
    if room_manager.should_install_sample_persona_on_startup("Olivie"):
        print("--- [初回起動] 有効なルームがないため、サンプルペルソナを展開します ---")
        sample_persona_path = os.path.join(constants.SAMPLE_PERSONA_DIR, "Olivie")
        target_path = os.path.join(constants.ROOMS_DIR, "Olivie")
        if os.path.isdir(sample_persona_path):
            try:
                os.makedirs(constants.ROOMS_DIR, exist_ok=True)
                from sample_avatar import expand_installed_blinks
                shutil.copytree(sample_persona_path, target_path)
                expand_installed_blinks(target_path)
                print(f"--- サンプルペルソナ「オリヴェ」を {target_path} にコピーしました ---")
                # 初回起動時、configのデフォルトルームをオリヴェに設定
                config_manager.save_config_if_changed("last_room", "Olivie")
                config_manager.load_config() # 設定を再読み込み
            except Exception as e:
                print(f"!!! [致命的エラー] サンプルペルソナのコピーに失敗しました: {e}")
        else:
            print(f"!!! [警告] サンプルペルソナのディレクトリが見つかりません: {sample_persona_path}")
    try:
        _olivie_sync = room_manager.sync_installed_olivie_official_knowledge()
        if _olivie_sync.get("status") == "updated":
            print(f"--- [Olivie Knowledge Sync] {_olivie_sync} ---")
            if _olivie_sync.get("needs_rebuild"):
                utils.add_system_notice(
                    "オリヴェの公式ガイドを更新しました。個人ナレッジもあるため、知識タブから知識索引を再構築してください。",
                    level="warning",
                    room_name="Olivie",
                )
    except Exception as e:
        print(f"--- [Olivie Knowledge Sync Warning] {e} ---")
    # --- [初回起動シーケンス ここまで] ---

    # ▼▼▼【ここから追加：テーマ適用ロジック】▼▼▼
    def get_active_theme() -> gr.themes.Base:
        """config.jsonから現在アクティブなテーマを読み込み、Gradioのテーマオブジェクトを生成する。"""
        theme_settings = config_manager.CONFIG_GLOBAL.get("theme_settings", {})
        active_theme_name = theme_settings.get("active_theme", "Soft")

        print(f"--- [テーマ] アクティブなテーマ '{active_theme_name}' を読み込んでいます ---")
        theme_obj = config_manager.get_theme_object(active_theme_name)
        print(f"--- [テーマ] テーマオブジェクトの読み込みに成功しました ---")
        return theme_obj

    active_theme_object = get_active_theme()
    # ▲▲▲【追加ここまで】▲▲▲

    alarm_manager.load_alarms()
    timers.load_active_timers() # タイマーの状態を復元
    timers.restore_scheduled_action_plans() # action_plan.json に残った自己予約を復元
    alarm_manager.start_alarm_scheduler_thread()
    room_manager.start_periodic_backup()
    try:
        from agent_delegation.memory_watchdog import start_memory_watchdog

        start_memory_watchdog()
    except Exception as e:
        print(f"--- [MEM Watchdog] 起動に失敗（監視なしで継続）: {e} ---")
    try:
        import agent_delegation

        _reconciled = agent_delegation.reconcile_orphaned_tasks()
        if _reconciled:
            print(f"--- [AgentDelegation] 前回中断された委任タスク {len(_reconciled)} 件を「中断」に整合しました ---")
            try:
                agent_delegation.inject_restart_interruption_notices(_reconciled)
            except Exception as notice_error:
                print(f"--- [AgentDelegation] 中断タスク通知に失敗（起動は継続）: {notice_error} ---")
    except Exception as e:
        print(f"--- [AgentDelegation] 委任タスクの起動時整合に失敗（継続）: {e} ---")
    try:
        import google_calendar_service
        google_calendar_service.start_calendar_sync_thread()
    except Exception as e:
        print(f"--- [Calendar] 同期スレッドの起動に失敗（カレンダー連携は無効のまま継続）: {e} ---")

    # UI用カスタムCSSは assets/styles/nexus_ark.css へ分離（保守性のため・挙動は不変）。
    _custom_css_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "styles", "nexus_ark.css")
    try:
        with open(_custom_css_path, encoding="utf-8") as _css_f:
            custom_css = _css_f.read()
    except OSError as _css_e:
        print(f"--- [UI] カスタムCSSの読み込みに失敗（CSSなしで継続）: {_css_e} ---")
        custom_css = ""
    # launch(js=...) に追加する場合は、アロー関数 `() => {...}` または名前付き関数を使う。
    custom_js = ""
    tab_probe_disable_custom_css = _env_flag("NEXUS_ARK_TAB_PROBE_DISABLE_CUSTOM_CSS", False)
    tab_probe_disable_custom_js = _env_flag("NEXUS_ARK_TAB_PROBE_DISABLE_CUSTOM_JS", False)
    effective_custom_css = "" if tab_probe_disable_custom_css else custom_css
    effective_custom_js = "" if tab_probe_disable_custom_js else custom_js
    if tab_probe_disable_custom_css:
        print("--- [Tab Probe] custom_cssを一時無効化しています ---")
    if tab_probe_disable_custom_js:
        print("--- [Tab Probe] custom_jsを一時無効化しています ---")

    # --- [テーマ適用ロジック] ---
    # 新しいconfig_managerの関数を呼び出すように変更
    active_theme_object = config_manager.get_theme_object(
        config_manager.CONFIG_GLOBAL.get("theme_settings", {}).get("active_theme", "nexus_ark_theme")
    )

    with gr.Blocks(title=f"Nexus Ark v{constants.APP_VERSION}") as demo:
        # --- [Onboarding Wizard] ---
        initial_status = onboarding_manager.check_status()
        is_onboarding = (initial_status != onboarding_manager.STATUS_ACTIVE_USER)

        # オンボーディングモーダル: 初期状態は非表示、demo.loadで必要に応じて表示
        # これにより、リロード時に一瞬オンボーディングが見えることを防止
        with gr.Group(visible=False, elem_id="onboarding_overlay") as onboarding_group:
            with gr.Column(elem_id="onboarding_content"):
                gr.Markdown("# Welcome to Nexus Ark")
                gr.Markdown("Nexus Arkへようこそ！<br>Nexus Arkはあなただけのペルソナ（AI人格）と暮らし、育むための場です。")

                # --- Step 1: 選択画面 ---
                with gr.Group(visible=True) as onboarding_step1:
                    gr.Markdown("<br>")
                    gr.Markdown("### セットアップ方法を選択してください")

                    with gr.Row():
                        onboarding_new_btn = gr.Button("🆕 新規インストール", variant="primary", size="lg", scale=1)
                        onboarding_migrate_btn = gr.Button("📦 旧版からデータを引き継ぐ", variant="secondary", size="lg", scale=1)

                    gr.Markdown("💡 旧バージョンのNexus Arkをお使いの方は「旧版からデータを引き継ぐ」を選択すると、設定やキャラクターデータを自動で移行できます。")

                # --- Step 2a: 新規インストール（APIキー設定） ---
                with gr.Group(visible=False) as onboarding_step2_new:
                    gr.Markdown("<br>")
                    gr.Markdown("### 🔑 APIキー設定")
                    gr.Markdown("Nexus Arkを動作させるには、[Google Gemini API](https://aistudio.google.com/apikey)のAPIキーが必要です。（無料プランあり）")

                    onboarding_key_name = gr.Textbox(
                        label="キーの名前（任意）",
                        placeholder="例: my_free_key",
                        value="default",
                        info="複数のAPIキーを管理する際の識別名です。"
                    )

                    onboarding_api_key = gr.Textbox(
                        label="Gemini API Key",
                        placeholder="AIzaSy...",
                        type="password"
                    )

                    gr.Markdown("※ APIキーは端末内にのみ保存され、外部に送信されることはありません。")

                    with gr.Row():
                        onboarding_back_btn1 = gr.Button("← 戻る", variant="secondary", size="sm")
                        onboarding_finish_btn = gr.Button("✨ 設定を保存して開始", variant="primary", size="lg")
                    onboarding_error_msg = gr.Textbox(visible=False, label="エラー")

                # --- Step 2b: マイグレーション ---
                with gr.Group(visible=False) as onboarding_step2_migrate:
                    gr.Markdown("<br>")
                    gr.Markdown("### 📦 旧バージョンからのデータ移行")
                    gr.Markdown("本体を終了し、ZIPを別の新しいフォルダーへ展開してから、その `ImportUserData.bat` で引き継ぎます。元のフォルダーはそのまま残ります。")

                    onboarding_migrate_path = gr.Textbox(
                        label="旧Nexus Arkフォルダのパス（この画面では使用しません）",
                        visible=False,
                        placeholder="例: C:\\Users\\username\\Documents\\NexusArk",
                        info="config.json があるフォルダを指定してください"
                    )

                    gr.Markdown("""
**移行されるデータ:**
- `config.json` (APIキー設定)
- `characters/` フォルダ (キャラクターデータ全て)
- `alarms.json` (アラーム設定)
- その他の設定ファイル
""")

                    with gr.Row():
                        onboarding_back_btn2 = gr.Button("← 戻る", variant="secondary", size="sm")
                        onboarding_migrate_exec_btn = gr.Button("📦 データの引き継ぎ手順を確認", variant="primary", size="lg")
                    onboarding_migrate_status = gr.Textbox(visible=False, label="ステータス", lines=4)

                # --- イベントハンドラ ---
                def show_new_install():
                    return gr.update(visible=False), gr.update(visible=True), gr.update(visible=False)

                def show_migrate():
                    return gr.update(visible=False), gr.update(visible=False), gr.update(visible=True)

                def go_back():
                    return gr.update(visible=True), gr.update(visible=False), gr.update(visible=False)

                onboarding_new_btn.click(
                    fn=show_new_install,
                    outputs=[onboarding_step1, onboarding_step2_new, onboarding_step2_migrate]
                )
                onboarding_migrate_btn.click(
                    fn=show_migrate,
                    outputs=[onboarding_step1, onboarding_step2_new, onboarding_step2_migrate]
                )
                onboarding_back_btn1.click(
                    fn=go_back,
                    outputs=[onboarding_step1, onboarding_step2_new, onboarding_step2_migrate]
                )
                onboarding_back_btn2.click(
                    fn=go_back,
                    outputs=[onboarding_step1, onboarding_step2_new, onboarding_step2_migrate]
                )

                def finish_onboarding(key_name, api_key):
                    if not api_key:
                        return gr.update(visible=True, value="APIキーを入力してください。"), gr.update(visible=True)

                    # キー名が空の場合はdefaultを使用
                    safe_key_name = key_name.strip() if key_name and key_name.strip() else "default"

                    try:
                        # gemini_api_keys 辞書形式で保存（システムが参照する正しい形式）
                        config_manager.add_or_update_gemini_key(safe_key_name, api_key)

                        # last_api_key_name も設定
                        config_manager.save_config_if_changed("last_api_key_name", safe_key_name)

                        # Mark as complete
                        onboarding_manager.mark_setup_completed()

                        # グローバル設定を再読み込み
                        config_manager.load_config()

                        return gr.update(visible=False), gr.update(visible=False) # Hide overlay
                    except Exception as e:
                        return gr.update(visible=True, value=f"保存に失敗しました: {e}"), gr.update(visible=True)

            def execute_migration(migrate_path):
                # コピー中の保存・自律行動を避け、停止中の専用ツールへ案内する。
                yield gr.update(visible=True, value=(
                    "データの引き継ぎは、本体を終了してから行います。"
                    "ZIPを別の新しいフォルダーへ展開し、その ImportUserData.bat を開いて、"
                    "現在使っている旧版（またはバックアップ）のフォルダーを選んでください。"
                    "コピーと照合の完了後、引き継ぎ先の Start.bat から起動します。"
                    "この画面ではデータを書き換えていません。"
                )), gr.update(visible=True)

            onboarding_finish_btn.click(
                fn=finish_onboarding,
                inputs=[onboarding_key_name, onboarding_api_key],
                outputs=[onboarding_error_msg, onboarding_group]
            ).then(
                fn=None,
                inputs=None,
                outputs=None,
                js="() => { setTimeout(() => { window.location.reload(); }, 500); }"
            )

            onboarding_migrate_exec_btn.click(
                fn=execute_migration,
                inputs=[onboarding_migrate_path],
                outputs=[onboarding_migrate_status, onboarding_group]
            ).then(
                fn=None,
                inputs=None,
                outputs=None,
                # ステータス欄のテキストに__SUCCESS__が含まれていたらリロード
                js="""() => {
                    setTimeout(() => {
                        const statusElements = document.querySelectorAll('#onboarding_overlay textarea, #onboarding_overlay input');
                        for (const el of statusElements) {
                            if (el.value && el.value.includes('__SUCCESS__')) {
                                window.location.reload();
                                return;
                            }
                        }
                        // フォールバック: オーバーレイが隠れているかチェック
                        const overlay = document.getElementById('onboarding_overlay');
                        if (overlay && !overlay.offsetParent) {
                            window.location.reload();
                        }
                    }, 500);
                }"""
            )

        # --- [Document Viewer Modal] ---
        with gr.Group(visible=False, elem_id="doc_viewer_overlay") as doc_viewer_overlay:
            with gr.Column(elem_id="doc_viewer_content"):
                with gr.Row():
                    gr.Markdown("## 📖 ドキュメントビューアー")
                    close_doc_btn = gr.Button("✕ 閉じる", variant="secondary", size="sm", min_width=80)

                with gr.Column(elem_id="doc_viewer_scroll_area"):
                    doc_viewer_display = gr.Markdown(value="読み込み中...")

        room_list_on_startup = room_manager.get_room_list_for_ui()
        if not room_list_on_startup:
            print("--- 有効なルームが見つからないため、'Default'ルームを作成します。 ---")
            room_manager.ensure_room_files("Default")
            room_list_on_startup = room_manager.get_room_list_for_ui()

        folder_names_on_startup = [folder for _display, folder in room_list_on_startup]
        effective_initial_room = config_manager.initial_room_global

        if not effective_initial_room or effective_initial_room not in folder_names_on_startup:
            new_room_folder = folder_names_on_startup[0] if folder_names_on_startup else "Default"
            print(f"警告: 最後に使用したルーム '{effective_initial_room}' が見つからないか無効です。'{new_room_folder}' で起動します。")
            effective_initial_room = new_room_folder
            config_manager.save_config_if_changed("last_room", new_room_folder)
            if new_room_folder == "Default" and "Default" not in folder_names_on_startup:
                room_manager.ensure_room_files("Default")
                room_list_on_startup = room_manager.get_room_list_for_ui()

        # --- Stateの定義 ---
        world_data_state = gr.State({})
        world_place_binding = gr.State({})
        current_room_name = gr.State(effective_initial_room)
        current_model_name = gr.State(config_manager.initial_model_global)
        current_api_key_name_state = gr.State(config_manager.initial_api_key_name_global)
        api_history_limit_state = gr.State(config_manager.initial_api_history_limit_option_global)

        # --- style_injector: 常に表示される場所に配置し、起動時からCSSが適用されるようにする ---
        # visible=TrueかつCSSで非表示にすることで、GradioがDOMを更新する
        try:
            initial_room_style_css = ui_handlers._generate_style_from_settings(
                effective_initial_room,
                config_manager.get_effective_settings(effective_initial_room)
            )
        except Exception as style_init_error:
            print(f"--- [Style Warning] 初期CSSの生成に失敗しました: {style_init_error} ---")
            initial_room_style_css = "<style>#style_injector_component { display: none !important; }</style>"
        style_injector = gr.HTML(value=initial_room_style_css, visible=True, elem_id="style_injector_component")
        initial_alarm_df_with_ids = ui_handlers.render_alarms_as_dataframe()
        alarm_dataframe_original_data = gr.State(initial_alarm_df_with_ids)
        selected_alarm_ids_state = gr.State([])
        editing_alarm_id_state = gr.State(None)
        selected_message_state = gr.State(None)
        message_delete_confirmed_state = gr.Textbox(visible=False) # delete_confirmed_state から改名
        current_log_map_state = gr.State([])
        room_delete_confirmed_state = gr.Textbox(visible=False) # ルーム削除専用
        active_participants_state = gr.State([]) # 現在アクティブなグループ会話の参加者リスト
        debug_console_state = gr.State("")
        chatgpt_thread_choices_state = gr.State([]) # ChatGPTインポート用のスレッド選択肢を保持
        claude_thread_choices_state = gr.State([]) # Claudeインポート用のスレッド選択肢を保持
        redaction_rules_state = gr.State(config_manager.load_redaction_rules())
        selected_redaction_rule_state = gr.State(None) # 編集中のルールのインデックスを保持
        active_attachments_state = gr.State([]) # アクティブな添付ファイルパスのリストを保持
        translation_cache_state = gr.State({}) # 翻訳キャッシュ (Key: absolute_index, Value: translated_text)
        show_translation_state = gr.State(False) # 現在翻訳を表示するかどうかのトグル
        selected_message_index_state = gr.State(None) # 選択されたメッセージの絶対インデックス
        selected_attachment_index_state = gr.State(None) # Dataframeで選択された行のインデックスを保持
        redaction_rule_color_state = gr.State("#62827e")
        user_common_closet_scope_state = gr.State("common")
        user_common_closet_room_state = gr.State("")
        user_room_closet_scope_state = gr.State("room")
        user_appearance_target_state = gr.State("user")
        persona_appearance_target_state = gr.State("persona")
        imported_theme_params_state = gr.State({}) # インポートされたテーマの詳細設定を一時保持
        last_sent_scenery_image_state = gr.State(None)  # 情景画像のAI送信用：最後に送信した画像パスを記憶
        is_switching_room = gr.State(False) # ルーム切り替え中フラグ
        # --- グローバル・左サイドバー (設定) ---
        with gr.Sidebar(label="設定", width=320, open=True, elem_id="left_sidebar"):
            with gr.Column(elem_classes=["sidebar-container"]):
                gr.HTML(
                    value=ui_handlers.build_desktop_launch_guide(api_host, api_gateway_port, launch_mode == "desktop"),
                    elem_id="desktop_launch_guide",
                )
                # [Fix] 初期化時にchoicesとvalueを設定してエラーを防ぐ
                room_dropdown = gr.Dropdown(
                    label="ルームを選択",
                    choices=room_list_on_startup,
                    value=effective_initial_room,
                    interactive=True, allow_custom_value=True)

                with gr.Accordion("⚙️ 設定", open=False):
                    with gr.Tabs() as settings_tabs:
                        # 初期選択肢の計算用ヘルパー
                        def _get_internal_initial_choices(cat, prof):
                            if cat == "google":
                                return config_manager.AVAILABLE_MODELS_GLOBAL
                            elif cat == "anthropic":
                                return ["claude-3-7-sonnet-20250219", "claude-3-5-sonnet-20241022", "claude-3-5-haiku-20241022", "claude-3-opus-20240229"]
                            elif cat == "openai":
                                _p = config_manager.get_openai_setting_by_name(prof) or {}
                                return _p.get("available_models", [])
                            elif cat == "openai_official":
                                return ["gpt-4o", "gpt-4o-mini", "gpt-4-turbo", "gpt-4", "gpt-3.5-turbo", "o1-preview", "o1-mini", "o3-mini"]
                            elif cat == "local":
                                return ["Local GGUF"]
                            return []

                        def _run_optimization_handler():
                            return utils.repair_and_optimize_logs()

                        def wire_system_optimization(run_system_optimization_button, system_optimization_result):
                            run_system_optimization_button.click(fn=_run_optimization_handler, outputs=[system_optimization_result])

                        settings_common_tab_components = build_settings_common_tab(_get_internal_initial_choices, wire_system_optimization)
                        common_settings_tab = settings_common_tab_components["common_settings_tab"]
                        common_settings_status = settings_common_tab_components["common_settings_status"]
                        refresh_common_settings_button = settings_common_tab_components["refresh_common_settings_button"]
                        gemini_key_name_input = settings_common_tab_components["gemini_key_name_input"]
                        gemini_key_value_input = settings_common_tab_components["gemini_key_value_input"]
                        save_gemini_key_button = settings_common_tab_components["save_gemini_key_button"]
                        gemini_delete_key_dropdown = settings_common_tab_components["gemini_delete_key_dropdown"]
                        delete_gemini_key_button = settings_common_tab_components["delete_gemini_key_button"]
                        paid_keys_checkbox_group = settings_common_tab_components["paid_keys_checkbox_group"]
                        vertex_key_management_panel = settings_common_tab_components["vertex_key_management_panel"]
                        openai_official_api_key_input = settings_common_tab_components["openai_official_api_key_input"]
                        save_openai_official_key_button = settings_common_tab_components["save_openai_official_key_button"]
                        anthropic_api_key_input_simple = settings_common_tab_components["anthropic_api_key_input_simple"]
                        save_anthropic_key_button = settings_common_tab_components["save_anthropic_key_button"]
                        zhipu_api_key_input = settings_common_tab_components["zhipu_api_key_input"]
                        save_zhipu_key_button = settings_common_tab_components["save_zhipu_key_button"]
                        groq_api_key_input = settings_common_tab_components["groq_api_key_input"]
                        save_groq_key_button = settings_common_tab_components["save_groq_key_button"]
                        moonshot_api_key_input = settings_common_tab_components["moonshot_api_key_input"]
                        save_moonshot_key_button = settings_common_tab_components["save_moonshot_key_button"]
                        nim_api_key_input = settings_common_tab_components["nim_api_key_input"]
                        save_nim_key_button = settings_common_tab_components["save_nim_key_button"]
                        xai_api_key_input = settings_common_tab_components["xai_api_key_input"]
                        save_xai_key_button = settings_common_tab_components["save_xai_key_button"]
                        elevenlabs_api_key_input = settings_common_tab_components["elevenlabs_api_key_input"]
                        save_elevenlabs_key_button = settings_common_tab_components["save_elevenlabs_key_button"]
                        huggingface_api_token_input_main = settings_common_tab_components["huggingface_api_token_input_main"]
                        save_huggingface_key_button_main = settings_common_tab_components["save_huggingface_key_button_main"]
                        add_hf_preset_button = settings_common_tab_components["add_hf_preset_button"]
                        pollinations_api_key_input_main = settings_common_tab_components["pollinations_api_key_input_main"]
                        save_pollinations_key_button_main = settings_common_tab_components["save_pollinations_key_button_main"]
                        add_pollinations_preset_button = settings_common_tab_components["add_pollinations_preset_button"]
                        custom_openai_name_input = settings_common_tab_components["custom_openai_name_input"]
                        custom_openai_url_input = settings_common_tab_components["custom_openai_url_input"]
                        custom_openai_key_input = settings_common_tab_components["custom_openai_key_input"]
                        add_custom_openai_button = settings_common_tab_components["add_custom_openai_button"]
                        pushover_user_key_input = settings_common_tab_components["pushover_user_key_input"]
                        pushover_app_token_input = settings_common_tab_components["pushover_app_token_input"]
                        save_pushover_config_button = settings_common_tab_components["save_pushover_config_button"]
                        discord_webhook_input = settings_common_tab_components["discord_webhook_input"]
                        save_discord_webhook_button = settings_common_tab_components["save_discord_webhook_button"]
                        open_local_llm_guide_btn = settings_common_tab_components["open_local_llm_guide_btn"]
                        add_ollama_profile_button = settings_common_tab_components["add_ollama_profile_button"]
                        local_model_path_input = settings_common_tab_components["local_model_path_input"]
                        save_local_model_path_button = settings_common_tab_components["save_local_model_path_button"]
                        tavily_api_key_input = settings_common_tab_components["tavily_api_key_input"]
                        save_tavily_key_button = settings_common_tab_components["save_tavily_key_button"]
                        usage_summary_markdown = settings_common_tab_components["usage_summary_markdown"]
                        open_usage_detail_button = settings_common_tab_components["open_usage_detail_button"]
                        refresh_usage_summary_button = settings_common_tab_components["refresh_usage_summary_button"]
                        common_provider_accordion = settings_common_tab_components["common_provider_accordion"]
                        provider_radio = settings_common_tab_components["provider_radio"]
                        google_settings_group = settings_common_tab_components["google_settings_group"]
                        model_dropdown = settings_common_tab_components["model_dropdown"]
                        thinking_level_dropdown = settings_common_tab_components["thinking_level_dropdown"]
                        fetch_gemini_models_button = settings_common_tab_components["fetch_gemini_models_button"]
                        global_ai_studio_settings = settings_common_tab_components["global_ai_studio_settings"]
                        api_key_dropdown = settings_common_tab_components["api_key_dropdown"]
                        api_test_button = settings_common_tab_components["api_test_button"]
                        settings_rotation_checkbox = settings_common_tab_components["settings_rotation_checkbox"]
                        global_gemini_connection_panel = settings_common_tab_components["global_gemini_connection_panel"]
                        openai_settings_group = settings_common_tab_components["openai_settings_group"]
                        openai_profile_dropdown = settings_common_tab_components["openai_profile_dropdown"]
                        openai_temperature_slider = settings_common_tab_components["openai_temperature_slider"]
                        openai_top_p_slider = settings_common_tab_components["openai_top_p_slider"]
                        openai_max_tokens_input = settings_common_tab_components["openai_max_tokens_input"]
                        openai_base_url_input = settings_common_tab_components["openai_base_url_input"]
                        openai_api_key_input = settings_common_tab_components["openai_api_key_input"]
                        openai_model_dropdown = settings_common_tab_components["openai_model_dropdown"]
                        fetch_models_button = settings_common_tab_components["fetch_models_button"]
                        openai_free_only_checkbox = settings_common_tab_components["openai_free_only_checkbox"]
                        toggle_favorite_button = settings_common_tab_components["toggle_favorite_button"]
                        openai_tool_use_checkbox = settings_common_tab_components["openai_tool_use_checkbox"]
                        save_openai_config_button = settings_common_tab_components["save_openai_config_button"]
                        anthropic_settings_group = settings_common_tab_components["anthropic_settings_group"]
                        anthropic_api_key_input = settings_common_tab_components["anthropic_api_key_input"]
                        anthropic_model_dropdown = settings_common_tab_components["anthropic_model_dropdown"]
                        fetch_anthropic_models_button = settings_common_tab_components["fetch_anthropic_models_button"]
                        save_anthropic_config_button = settings_common_tab_components["save_anthropic_config_button"]
                        claude_subscription_settings_group = settings_common_tab_components["claude_subscription_settings_group"]
                        claude_subscription_oauth_token_input = settings_common_tab_components["claude_subscription_oauth_token_input"]
                        claude_subscription_model_dropdown = settings_common_tab_components["claude_subscription_model_dropdown"]
                        fetch_claude_subscription_models_button = settings_common_tab_components["fetch_claude_subscription_models_button"]
                        save_claude_subscription_config_button = settings_common_tab_components["save_claude_subscription_config_button"]
                        test_claude_subscription_button = settings_common_tab_components["test_claude_subscription_button"]
                        claude_subscription_status = settings_common_tab_components["claude_subscription_status"]
                        common_local_settings_group = settings_common_tab_components["common_local_settings_group"]
                        common_local_model_path_input = settings_common_tab_components["common_local_model_path_input"]
                        common_local_n_ctx_input = settings_common_tab_components["common_local_n_ctx_input"]
                        save_common_local_config_button = settings_common_tab_components["save_common_local_config_button"]
                        global_reasoning_panel = settings_common_tab_components["global_reasoning_panel"]
                        internal_processing_category = settings_common_tab_components["internal_processing_category"]
                        internal_processing_profile = settings_common_tab_components["internal_processing_profile"]
                        internal_processing_model = settings_common_tab_components["internal_processing_model"]
                        fetch_processing_models_btn = settings_common_tab_components["fetch_processing_models_btn"]
                        internal_summarization_category = settings_common_tab_components["internal_summarization_category"]
                        internal_summarization_profile = settings_common_tab_components["internal_summarization_profile"]
                        internal_summarization_model = settings_common_tab_components["internal_summarization_model"]
                        fetch_summarization_models_btn = settings_common_tab_components["fetch_summarization_models_btn"]
                        internal_translation_category = settings_common_tab_components["internal_translation_category"]
                        internal_translation_profile = settings_common_tab_components["internal_translation_profile"]
                        internal_translation_model = settings_common_tab_components["internal_translation_model"]
                        fetch_translation_models_btn = settings_common_tab_components["fetch_translation_models_btn"]
                        internal_embedding_provider = settings_common_tab_components["internal_embedding_provider"]
                        internal_embedding_model = settings_common_tab_components["internal_embedding_model"]
                        internal_fallback_checkbox = settings_common_tab_components["internal_fallback_checkbox"]
                        reset_internal_model_button = settings_common_tab_components["reset_internal_model_button"]
                        save_internal_model_button = settings_common_tab_components["save_internal_model_button"]
                        internal_model_status = settings_common_tab_components["internal_model_status"]
                        image_gen_provider_radio = settings_common_tab_components["image_gen_provider_radio"]
                        image_gen_api_key_dropdown = settings_common_tab_components["image_gen_api_key_dropdown"]
                        gemini_model_section = settings_common_tab_components["gemini_model_section"]
                        gemini_image_model_dropdown = settings_common_tab_components["gemini_image_model_dropdown"]
                        openai_image_section = settings_common_tab_components["openai_image_section"]
                        openai_provider_names = settings_common_tab_components["openai_provider_names"]
                        openai_image_profile_dropdown = settings_common_tab_components["openai_image_profile_dropdown"]
                        openai_image_model_dropdown = settings_common_tab_components["openai_image_model_dropdown"]
                        pollinations_image_section = settings_common_tab_components["pollinations_image_section"]
                        pollinations_api_key_input = settings_common_tab_components["pollinations_api_key_input"]
                        pollinations_image_model_dropdown = settings_common_tab_components["pollinations_image_model_dropdown"]
                        huggingface_image_section = settings_common_tab_components["huggingface_image_section"]
                        huggingface_api_token_input = settings_common_tab_components["huggingface_api_token_input"]
                        huggingface_image_model_dropdown = settings_common_tab_components["huggingface_image_model_dropdown"]
                        fetch_image_models_button = settings_common_tab_components["fetch_image_models_button"]
                        save_image_gen_button = settings_common_tab_components["save_image_gen_button"]
                        search_provider_radio = settings_common_tab_components["search_provider_radio"]
                        search_model_dropdown = settings_common_tab_components["search_model_dropdown"]
                        fetch_search_models_button = settings_common_tab_components["fetch_search_models_button"]
                        test_search_model_button = settings_common_tab_components["test_search_model_button"]
                        alarm_notification_service_radio = settings_common_tab_components["alarm_notification_service_radio"]
                        user_notification_service_radio = settings_common_tab_components["user_notification_service_radio"]
                        backup_rotation_count_number = settings_common_tab_components["backup_rotation_count_number"]
                        log_backup_rotation_count_number = settings_common_tab_components["log_backup_rotation_count_number"]
                        periodic_backup_interval_dropdown = settings_common_tab_components["periodic_backup_interval_dropdown"]
                        open_backup_folder_button = settings_common_tab_components["open_backup_folder_button"]
                        allow_external_connection_checkbox = settings_common_tab_components["allow_external_connection_checkbox"]
                        weather_city_input = settings_common_tab_components["weather_city_input"]
                        weather_search_btn = settings_common_tab_components["weather_search_btn"]
                        weather_candidate_dropdown = settings_common_tab_components["weather_candidate_dropdown"]
                        weather_lat_display = settings_common_tab_components["weather_lat_display"]
                        weather_lon_display = settings_common_tab_components["weather_lon_display"]
                        enable_weather_context_cb = settings_common_tab_components["enable_weather_context_cb"]
                        enable_weather_scenery_cb = settings_common_tab_components["enable_weather_scenery_cb"]
                        weather_status_preview = settings_common_tab_components["weather_status_preview"]
                        weather_refresh_btn = settings_common_tab_components["weather_refresh_btn"]
                        weather_save_btn = settings_common_tab_components["weather_save_btn"]
                        open_gcal_guide_btn = settings_common_tab_components["open_gcal_guide_btn"]
                        gcal_enabled_cb = settings_common_tab_components["gcal_enabled_cb"]
                        gcal_status_md = settings_common_tab_components["gcal_status_md"]
                        gcal_client_id = settings_common_tab_components["gcal_client_id"]
                        gcal_client_secret = settings_common_tab_components["gcal_client_secret"]
                        gcal_generate_url_btn = settings_common_tab_components["gcal_generate_url_btn"]
                        gcal_auth_url_box = settings_common_tab_components["gcal_auth_url_box"]
                        gcal_code_input = settings_common_tab_components["gcal_code_input"]
                        gcal_auth_btn = settings_common_tab_components["gcal_auth_btn"]
                        gcal_revoke_btn = settings_common_tab_components["gcal_revoke_btn"]
                        gcal_calendar_select = settings_common_tab_components["gcal_calendar_select"]
                        gcal_refresh_calendars_btn = settings_common_tab_components["gcal_refresh_calendars_btn"]
                        gcal_sync_interval = settings_common_tab_components["gcal_sync_interval"]
                        gcal_exclude_keywords = settings_common_tab_components["gcal_exclude_keywords"]
                        gcal_mask_private_cb = settings_common_tab_components["gcal_mask_private_cb"]
                        gcal_reminder_sync_cb = settings_common_tab_components["gcal_reminder_sync_cb"]
                        gcal_save_btn = settings_common_tab_components["gcal_save_btn"]
                        debug_mode_checkbox = settings_common_tab_components["debug_mode_checkbox"]


                        settings_individual_tab_components = build_settings_individual_tab(effective_initial_room)
                        room_settings_info = settings_individual_tab_components["room_settings_info"]
                        room_settings_save_status = settings_individual_tab_components["room_settings_save_status"]
                        refresh_room_settings_button = settings_individual_tab_components["refresh_room_settings_button"]
                        room_provider_accordion = settings_individual_tab_components["room_provider_accordion"]
                        room_provider_radio = settings_individual_tab_components["room_provider_radio"]
                        room_google_settings_group = settings_individual_tab_components["room_google_settings_group"]
                        room_model_dropdown = settings_individual_tab_components["room_model_dropdown"]
                        room_fetch_gemini_models_button = settings_individual_tab_components["room_fetch_gemini_models_button"]
                        room_ai_studio_settings = settings_individual_tab_components["room_ai_studio_settings"]
                        room_api_key_dropdown = settings_individual_tab_components["room_api_key_dropdown"]
                        room_rotation_dropdown = settings_individual_tab_components["room_rotation_dropdown"]
                        room_thinking_level_dropdown = settings_individual_tab_components["room_thinking_level_dropdown"]
                        open_explicit_cache_guide_btn = settings_individual_tab_components["open_explicit_cache_guide_btn"]
                        room_gemini_explicit_cache_enabled_checkbox = settings_individual_tab_components["room_gemini_explicit_cache_enabled_checkbox"]
                        room_gemini_explicit_cache_pause_button = settings_individual_tab_components["room_gemini_explicit_cache_pause_button"]
                        room_gemini_explicit_cache_ttl_slider = settings_individual_tab_components["room_gemini_explicit_cache_ttl_slider"]
                        room_gemini_explicit_cache_tool_limit_slider = settings_individual_tab_components["room_gemini_explicit_cache_tool_limit_slider"]
                        room_gemini_explicit_cache_status = settings_individual_tab_components["room_gemini_explicit_cache_status"]
                        room_gemini_connection_panel = settings_individual_tab_components["room_gemini_connection_panel"]
                        room_openai_settings_group = settings_individual_tab_components["room_openai_settings_group"]
                        room_openai_profile_dropdown = settings_individual_tab_components["room_openai_profile_dropdown"]
                        room_openai_base_url_input = settings_individual_tab_components["room_openai_base_url_input"]
                        room_openai_api_key_input = settings_individual_tab_components["room_openai_api_key_input"]
                        room_openai_model_dropdown = settings_individual_tab_components["room_openai_model_dropdown"]
                        room_fetch_models_button = settings_individual_tab_components["room_fetch_models_button"]
                        room_openai_free_only_checkbox = settings_individual_tab_components["room_openai_free_only_checkbox"]
                        room_toggle_favorite_button = settings_individual_tab_components["room_toggle_favorite_button"]
                        room_openai_tool_use_checkbox = settings_individual_tab_components["room_openai_tool_use_checkbox"]
                        room_anthropic_settings_group = settings_individual_tab_components["room_anthropic_settings_group"]
                        room_anthropic_model_dropdown = settings_individual_tab_components["room_anthropic_model_dropdown"]
                        room_fetch_anthropic_models_button = settings_individual_tab_components["room_fetch_anthropic_models_button"]
                        room_claude_subscription_settings_group = settings_individual_tab_components["room_claude_subscription_settings_group"]
                        room_claude_subscription_delegation_warning = settings_individual_tab_components["room_claude_subscription_delegation_warning"]
                        room_claude_subscription_model_dropdown = settings_individual_tab_components["room_claude_subscription_model_dropdown"]
                        room_fetch_claude_subscription_models_button = settings_individual_tab_components["room_fetch_claude_subscription_models_button"]
                        room_claude_subscription_status = settings_individual_tab_components["room_claude_subscription_status"]
                        room_local_settings_group = settings_individual_tab_components["room_local_settings_group"]
                        room_reasoning_panel = settings_individual_tab_components["room_reasoning_panel"]
                        enable_scenery_system_checkbox = settings_individual_tab_components["enable_scenery_system_checkbox"]
                        room_gcal_inject_cb = settings_individual_tab_components["room_gcal_inject_cb"]
                        room_gcal_reminder_cb = settings_individual_tab_components["room_gcal_reminder_cb"]
                        room_gcal_read_mode = settings_individual_tab_components["room_gcal_read_mode"]
                        room_gcal_read_calendars = settings_individual_tab_components["room_gcal_read_calendars"]
                        room_gcal_write_dropdown = settings_individual_tab_components["room_gcal_write_dropdown"]
                        enable_typewriter_effect_checkbox = settings_individual_tab_components["enable_typewriter_effect_checkbox"]
                        streaming_speed_slider = settings_individual_tab_components["streaming_speed_slider"]
                        chat_style_radio = settings_individual_tab_components["chat_style_radio"]
                        font_size_slider = settings_individual_tab_components["font_size_slider"]
                        line_height_slider = settings_individual_tab_components["line_height_slider"]
                        room_tts_provider_dropdown = settings_individual_tab_components["room_tts_provider_dropdown"]
                        room_tts_profile_dropdown = settings_individual_tab_components["room_tts_profile_dropdown"]
                        room_tts_model_dropdown = settings_individual_tab_components["room_tts_model_dropdown"]
                        room_fetch_tts_models_button = settings_individual_tab_components["room_fetch_tts_models_button"]
                        room_voice_dropdown = settings_individual_tab_components["room_voice_dropdown"]
                        room_refresh_speakers_button = settings_individual_tab_components["room_refresh_speakers_button"]
                        room_voice_style_prompt_textbox = settings_individual_tab_components["room_voice_style_prompt_textbox"]
                        room_voice_speed_slider = settings_individual_tab_components["room_voice_speed_slider"]
                        room_voice_pitch_slider = settings_individual_tab_components["room_voice_pitch_slider"]
                        room_voice_intonation_slider = settings_individual_tab_components["room_voice_intonation_slider"]
                        room_voice_volume_slider = settings_individual_tab_components["room_voice_volume_slider"]
                        room_preview_text_textbox = settings_individual_tab_components["room_preview_text_textbox"]
                        room_preview_voice_button = settings_individual_tab_components["room_preview_voice_button"]
                        open_audio_folder_button = settings_individual_tab_components["open_audio_folder_button"]
                        room_temperature_slider = settings_individual_tab_components["room_temperature_slider"]
                        room_top_p_slider = settings_individual_tab_components["room_top_p_slider"]
                        room_safety_harassment_dropdown = settings_individual_tab_components["room_safety_harassment_dropdown"]
                        room_safety_hate_speech_dropdown = settings_individual_tab_components["room_safety_hate_speech_dropdown"]
                        room_safety_sexually_explicit_dropdown = settings_individual_tab_components["room_safety_sexually_explicit_dropdown"]
                        room_safety_dangerous_content_dropdown = settings_individual_tab_components["room_safety_dangerous_content_dropdown"]
                        room_api_history_limit_dropdown = settings_individual_tab_components["room_api_history_limit_dropdown"]
                        room_auto_summary_checkbox = settings_individual_tab_components["room_auto_summary_checkbox"]
                        room_auto_summary_threshold_slider = settings_individual_tab_components["room_auto_summary_threshold_slider"]
                        room_episode_memory_days_dropdown = settings_individual_tab_components["room_episode_memory_days_dropdown"]
                        room_enable_retrieval_checkbox = settings_individual_tab_components["room_enable_retrieval_checkbox"]
                        room_include_knowledge_retrieval_checkbox = settings_individual_tab_components["room_include_knowledge_retrieval_checkbox"]
                        room_display_thoughts_checkbox = settings_individual_tab_components["room_display_thoughts_checkbox"]
                        room_send_thoughts_checkbox = settings_individual_tab_components["room_send_thoughts_checkbox"]
                        room_add_timestamp_checkbox = settings_individual_tab_components["room_add_timestamp_checkbox"]
                        room_send_current_time_checkbox = settings_individual_tab_components["room_send_current_time_checkbox"]
                        room_send_notepad_checkbox = settings_individual_tab_components["room_send_notepad_checkbox"]
                        room_use_common_prompt_checkbox = settings_individual_tab_components["room_use_common_prompt_checkbox"]
                        room_send_core_memory_checkbox = settings_individual_tab_components["room_send_core_memory_checkbox"]
                        room_send_scenery_checkbox = settings_individual_tab_components["room_send_scenery_checkbox"]
                        room_scenery_send_mode_dropdown = settings_individual_tab_components["room_scenery_send_mode_dropdown"]
                        auto_memory_enabled_checkbox = settings_individual_tab_components["auto_memory_enabled_checkbox"]
                        room_enable_self_awareness_checkbox = settings_individual_tab_components["room_enable_self_awareness_checkbox"]

                        def wire_theme_background(theme_bg_src_mode, manual_bg_settings_group, sync_bg_settings_group):
                            theme_bg_src_mode.change(
                                fn=lambda x: (gr.update(visible=x=="画像を指定 (Manual)"), gr.update(visible=x=="現在地と連動 (Sync)")),
                                inputs=[theme_bg_src_mode],
                                outputs=[manual_bg_settings_group, sync_bg_settings_group]
                            )

                        design_tab_components = build_design_tab(wire_theme_background)
                        theme_tab = design_tab_components["theme_tab"]
                        room_theme_enabled_checkbox = design_tab_components["room_theme_enabled_checkbox"]
                        theme_primary_picker = design_tab_components["theme_primary_picker"]
                        theme_secondary_picker = design_tab_components["theme_secondary_picker"]
                        theme_accent_soft_picker = design_tab_components["theme_accent_soft_picker"]
                        theme_background_picker = design_tab_components["theme_background_picker"]
                        theme_text_picker = design_tab_components["theme_text_picker"]
                        theme_input_bg_picker = design_tab_components["theme_input_bg_picker"]
                        theme_input_border_picker = design_tab_components["theme_input_border_picker"]
                        theme_code_bg_picker = design_tab_components["theme_code_bg_picker"]
                        theme_subdued_text_picker = design_tab_components["theme_subdued_text_picker"]
                        theme_button_bg_picker = design_tab_components["theme_button_bg_picker"]
                        theme_button_hover_picker = design_tab_components["theme_button_hover_picker"]
                        theme_stop_button_bg_picker = design_tab_components["theme_stop_button_bg_picker"]
                        theme_stop_button_hover_picker = design_tab_components["theme_stop_button_hover_picker"]
                        theme_checkbox_off_picker = design_tab_components["theme_checkbox_off_picker"]
                        theme_table_bg_picker = design_tab_components["theme_table_bg_picker"]
                        theme_radio_label_picker = design_tab_components["theme_radio_label_picker"]
                        theme_dropdown_list_bg_picker = design_tab_components["theme_dropdown_list_bg_picker"]
                        theme_ui_opacity_slider = design_tab_components["theme_ui_opacity_slider"]
                        theme_bg_src_mode = design_tab_components["theme_bg_src_mode"]
                        theme_bg_image_picker = design_tab_components["theme_bg_image_picker"]
                        theme_bg_opacity_slider = design_tab_components["theme_bg_opacity_slider"]
                        theme_bg_blur_slider = design_tab_components["theme_bg_blur_slider"]
                        theme_bg_size_dropdown = design_tab_components["theme_bg_size_dropdown"]
                        theme_bg_position_dropdown = design_tab_components["theme_bg_position_dropdown"]
                        theme_bg_repeat_dropdown = design_tab_components["theme_bg_repeat_dropdown"]
                        theme_bg_custom_width = design_tab_components["theme_bg_custom_width"]
                        theme_bg_radius_slider = design_tab_components["theme_bg_radius_slider"]
                        theme_bg_mask_blur_slider = design_tab_components["theme_bg_mask_blur_slider"]
                        theme_bg_overlay_checkbox = design_tab_components["theme_bg_overlay_checkbox"]
                        theme_bg_sync_opacity_slider = design_tab_components["theme_bg_sync_opacity_slider"]
                        theme_bg_sync_blur_slider = design_tab_components["theme_bg_sync_blur_slider"]
                        theme_bg_sync_size_dropdown = design_tab_components["theme_bg_sync_size_dropdown"]
                        theme_bg_sync_position_dropdown = design_tab_components["theme_bg_sync_position_dropdown"]
                        theme_bg_sync_repeat_dropdown = design_tab_components["theme_bg_sync_repeat_dropdown"]
                        theme_bg_sync_custom_width = design_tab_components["theme_bg_sync_custom_width"]
                        theme_bg_sync_radius_slider = design_tab_components["theme_bg_sync_radius_slider"]
                        theme_bg_sync_mask_blur_slider = design_tab_components["theme_bg_sync_mask_blur_slider"]
                        theme_bg_sync_overlay_checkbox = design_tab_components["theme_bg_sync_overlay_checkbox"]
                        save_room_theme_button = design_tab_components["save_room_theme_button"]
                        theme_selector = design_tab_components["theme_selector"]
                        apply_theme_button = design_tab_components["apply_theme_button"]
                        theme_preview_light = design_tab_components["theme_preview_light"]
                        theme_preview_dark = design_tab_components["theme_preview_dark"]
                        primary_hue_picker = design_tab_components["primary_hue_picker"]
                        secondary_hue_picker = design_tab_components["secondary_hue_picker"]
                        neutral_hue_picker = design_tab_components["neutral_hue_picker"]
                        font_dropdown = design_tab_components["font_dropdown"]
                        custom_theme_name_input = design_tab_components["custom_theme_name_input"]
                        save_theme_button = design_tab_components["save_theme_button"]
                        export_theme_button = design_tab_components["export_theme_button"]

                with gr.Accordion("⏰ 時間管理", open=False):
                    with gr.Tabs():
                        time_tabs_components = build_time_tabs(effective_initial_room, initial_alarm_df_with_ids, room_list_on_startup)
                        alarm_dataframe = time_tabs_components["alarm_dataframe"]
                        selection_feedback_markdown = time_tabs_components["selection_feedback_markdown"]
                        enable_button = time_tabs_components["enable_button"]
                        disable_button = time_tabs_components["disable_button"]
                        delete_alarm_button = time_tabs_components["delete_alarm_button"]
                        alarm_hour_dropdown = time_tabs_components["alarm_hour_dropdown"]
                        alarm_minute_dropdown = time_tabs_components["alarm_minute_dropdown"]
                        alarm_room_dropdown = time_tabs_components["alarm_room_dropdown"]
                        alarm_context_input = time_tabs_components["alarm_context_input"]
                        alarm_emergency_checkbox = time_tabs_components["alarm_emergency_checkbox"]
                        alarm_days_checkboxgroup = time_tabs_components["alarm_days_checkboxgroup"]
                        alarm_add_button = time_tabs_components["alarm_add_button"]
                        cancel_edit_button = time_tabs_components["cancel_edit_button"]
                        timer_type_radio = time_tabs_components["timer_type_radio"]
                        normal_timer_ui = time_tabs_components["normal_timer_ui"]
                        timer_duration_number = time_tabs_components["timer_duration_number"]
                        normal_timer_theme_input = time_tabs_components["normal_timer_theme_input"]
                        pomo_timer_ui = time_tabs_components["pomo_timer_ui"]
                        pomo_work_number = time_tabs_components["pomo_work_number"]
                        pomo_break_number = time_tabs_components["pomo_break_number"]
                        pomo_cycles_number = time_tabs_components["pomo_cycles_number"]
                        timer_work_theme_input = time_tabs_components["timer_work_theme_input"]
                        timer_break_theme_input = time_tabs_components["timer_break_theme_input"]
                        timer_room_dropdown = time_tabs_components["timer_room_dropdown"]
                        timer_status_output = time_tabs_components["timer_status_output"]
                        timer_submit_button = time_tabs_components["timer_submit_button"]

                with gr.Accordion("🧑‍🤝‍🧑 グループ会話", open=False):
                    session_status_display = gr.Markdown("現在、1対1の会話モードです。")
                    participant_checkbox_group = gr.CheckboxGroup(
                        label="会話に招待するルーム",
                        choices=sorted([c for c in room_list_on_startup if c != effective_initial_room]),
                        interactive=True
                    )
                    group_hide_thoughts_checkbox = gr.Checkbox(
                        label="思考ログを非表示（セッション中のみ）",
                        value=False,
                        info="チェックすると、グループ会話中の全参加者の思考ログが非表示になります。"
                    )
                    enable_supervisor_cb = gr.Checkbox(
                        label="司会AIで次の発言者を選ぶ（Beta）",
                        value=False,
                        info="司会AIは発言本文を作らず、次に話すペルソナだけを選びます。OFFでは従来どおり参加者順に一巡します。"
                    )
                    group_supervisor_rounds_number = gr.Number(
                        label="司会AIモードの自動継続上限（巡）",
                        value=1,
                        minimum=1,
                        maximum=3,
                        step=1,
                        precision=0,
                        info="1巡=参加メンバー数ぶんまで。司会AIが十分と判断した場合は上限前に止まります。"
                    )
                    with gr.Row():
                        start_session_button = gr.Button("このメンバーで会話を開始 / 更新", variant="primary")
                        end_session_button = gr.Button("会話を終了 (1対1に戻る)", variant="secondary")

                with gr.Accordion("🏠 チャットルームの作成・管理", open=False) as manage_room_accordion:
                    with gr.Tabs() as room_management_tabs:
                        room_management_tabs_components = build_room_management_tabs(room_list_on_startup)
                        new_room_name = room_management_tabs_components["new_room_name"]
                        new_user_display_name = room_management_tabs_components["new_user_display_name"]
                        new_agent_display_name = room_management_tabs_components["new_agent_display_name"]
                        new_room_description = room_management_tabs_components["new_room_description"]
                        initial_system_prompt = room_management_tabs_components["initial_system_prompt"]
                        create_room_button = room_management_tabs_components["create_room_button"]
                        manage_room_selector = room_management_tabs_components["manage_room_selector"]
                        manage_room_details = room_management_tabs_components["manage_room_details"]
                        open_room_folder_button = room_management_tabs_components["open_room_folder_button"]
                        manage_room_name = room_management_tabs_components["manage_room_name"]
                        manage_user_display_name = room_management_tabs_components["manage_user_display_name"]
                        manage_agent_display_name = room_management_tabs_components["manage_agent_display_name"]
                        manage_room_description = room_management_tabs_components["manage_room_description"]
                        manage_folder_name_display = room_management_tabs_components["manage_folder_name_display"]
                        save_room_config_button = room_management_tabs_components["save_room_config_button"]
                        delete_room_button = room_management_tabs_components["delete_room_button"]
                        chatgpt_import_file = room_management_tabs_components["chatgpt_import_file"]
                        chatgpt_import_form = room_management_tabs_components["chatgpt_import_form"]
                        chatgpt_thread_dropdown = room_management_tabs_components["chatgpt_thread_dropdown"]
                        chatgpt_room_name_textbox = room_management_tabs_components["chatgpt_room_name_textbox"]
                        chatgpt_user_name_textbox = room_management_tabs_components["chatgpt_user_name_textbox"]
                        chatgpt_import_button = room_management_tabs_components["chatgpt_import_button"]
                        claude_import_file = room_management_tabs_components["claude_import_file"]
                        claude_import_form = room_management_tabs_components["claude_import_form"]
                        claude_thread_dropdown = room_management_tabs_components["claude_thread_dropdown"]
                        claude_room_name_textbox = room_management_tabs_components["claude_room_name_textbox"]
                        claude_user_name_textbox = room_management_tabs_components["claude_user_name_textbox"]
                        claude_import_button = room_management_tabs_components["claude_import_button"]
                        generic_import_file = room_management_tabs_components["generic_import_file"]
                        generic_import_form = room_management_tabs_components["generic_import_form"]
                        generic_room_name_textbox = room_management_tabs_components["generic_room_name_textbox"]
                        generic_user_name_textbox = room_management_tabs_components["generic_user_name_textbox"]
                        generic_user_header_textbox = room_management_tabs_components["generic_user_header_textbox"]
                        generic_agent_header_textbox = room_management_tabs_components["generic_agent_header_textbox"]
                        generic_import_button = room_management_tabs_components["generic_import_button"]



                with gr.Accordion("🛠️ チャット支援ツール", open=False):
                    with gr.Tabs():
                        chat_tools_tabs_components = build_chat_tools_tabs()
                        screenshot_mode_checkbox = chat_tools_tabs_components["screenshot_mode_checkbox"]
                        redaction_rules_df = chat_tools_tabs_components["redaction_rules_df"]
                        redaction_find_textbox = chat_tools_tabs_components["redaction_find_textbox"]
                        redaction_replace_textbox = chat_tools_tabs_components["redaction_replace_textbox"]
                        redaction_color_picker = chat_tools_tabs_components["redaction_color_picker"]
                        add_rule_button = chat_tools_tabs_components["add_rule_button"]
                        clear_rule_form_button = chat_tools_tabs_components["clear_rule_form_button"]
                        delete_rule_button = chat_tools_tabs_components["delete_rule_button"]
                        correct_punctuation_button = chat_tools_tabs_components["correct_punctuation_button"]
                        correction_confirmed_state = chat_tools_tabs_components["correction_confirmed_state"]

                # --- アップデート設定 ---
                with gr.Accordion("🔄 アップデート・再起動", open=False) as app_update_accordion:
                    gr.Markdown(f"**現在のバージョン:** v{constants.APP_VERSION}")
                    update_check_button = gr.Button("本体とスマホ版の更新を確認", variant="secondary")
                    update_status_markdown = gr.Markdown("ボタンを押すと最新バージョンを確認します。")
                    with gr.Group(visible=False) as app_update_host_group:
                        app_update_host_status = gr.Markdown("")
                        app_update_host_migration_button = gr.Button(
                            "新しい更新方式へ移行", variant="primary", interactive=False,
                        )
                    app_update_host_confirmed = gr.Textbox(visible=False, interactive=False)
                    with gr.Group(visible=False) as update_download_group:
                        update_apply_button = gr.Button("アップデートをダウンロードして適用", variant="primary")
                    with gr.Group(visible=True) as app_browser_runtime_group:
                        gr.Markdown("### ブラウザ機能の準備（Windows）")
                        app_browser_runtime_status = gr.Markdown(
                            "ブラウザ機能の状態を確認します。結果表示まで少しお待ちください。"
                        )
                        app_browser_runtime_check_button = gr.Button(
                            "ブラウザ機能の準備を確認", variant="secondary"
                        )
                        app_browser_runtime_apply_button = gr.Button(
                            "署名済みブラウザ用Nodeを準備",
                            variant="primary",
                            visible=False,
                            interactive=False,
                        )

                    with gr.Group(visible=False) as app_lite_update_group:
                        app_lite_update_status = gr.Markdown("")
                        app_lite_update_button = gr.Button(
                            "スマホ版Liteも更新", variant="secondary", interactive=False,
                        )
                        with gr.Group(visible=False) as app_lite_auth_recovery_group:
                            gr.Markdown(
                                "Cloudflare公式画面で、既存のLite用クラウドを管理するアカウントに"
                                "接続してください。接続後に更新先を確認します。"
                            )
                            app_lite_auth_recovery_button = gr.Button(
                                "Cloudflare管理認証を再接続", variant="primary",
                            )
                        gr.Markdown("本体にも更新がある場合は、先に本体を更新してください。スマホ側の再登録は不要です。")
                    app_lite_update_offer = gr.State({})
                    app_lite_update_confirmation = gr.Textbox(visible=False, interactive=False)
                    app_lite_update_confirmed = gr.Textbox(visible=False, interactive=False)
                    app_lite_auth_recovery_confirmation = gr.Textbox(visible=False, interactive=False)
                    app_lite_auth_recovery_confirmed = gr.Textbox(visible=False, interactive=False)

                    restart_app_button = gr.Button("🔁 アプリを再起動", variant="secondary")
                    # confirmの結果を受ける通信路（自己リセット式・gradio_notes.md #19）
                    restart_confirmed_state = gr.Textbox(visible=False, interactive=False)

                    with gr.Accordion("📜 更新履歴 (リリースノート)", open=False):
                        release_notes_markdown = gr.Markdown("リリースノートを読み込み中...")

                open_user_guide_btn = gr.Button("📖 使い方ガイド", variant="secondary")
                gr.Markdown(f"Nexus Ark {constants.APP_VERSION}", elem_id="app_version_display")



        # --- グローバル・右サイドバー (情景・プロフィール) ---
        with gr.Sidebar(label="情景・プロフィール", width=350, open=True, position="right", elem_id="right_sidebar"):
            with gr.Column(elem_classes=["sidebar-container"]):
                with gr.Accordion("🖼️ プロフィール・情景", open=True, elem_id="profile_scenery_accordion") as profile_scenery_accordion:
                    # --- プロフィール画像/アバター表示セクション ---
                    # gr.HTMLを使用して動画アバターまたは静止画を表示
                    # 動画がある場合はループ再生、ない場合は静止画にフォールバック
                    profile_image_display = gr.HTML(
                        value="",  # 初期値は空（handle_initial_loadで設定される）
                        elem_id="profile_avatar_container"
                    )

                    # 60秒後に待機表情に戻るためのタイマー (constants.AVATAR_IDLE_TIMEOUT = 60)
                    auto_idle_timer = gr.Timer(constants.AVATAR_IDLE_TIMEOUT, active=False)

                    with gr.Accordion("🖼️ アバター・表情を管理", open=False) as profile_image_accordion:
                        avatar_mode_radio = gr.Radio(
                            choices=[("静止画 (profile.png)", "static"), ("動画 (idle.mp4等)", "video")],
                            value="static",
                            label="アバターモード",
                            info="「静止画」は従来のプロフィール画像、「動画」はループ再生されるアニメーション"
                        )
                        staged_image_state = gr.State()

                        cropper_image_preview = gr.ImageEditor(
                            sources=["upload"], type="pil", interactive=True, show_label=False,
                            visible=False, transforms=["crop"], brush=None, eraser=None,
                        )
                        save_cropped_image_button = gr.Button("この範囲で保存", visible=False)

                        # ★★★ 新規: 表情差分管理 ★★★
                        with gr.Accordion("🎭 表情差分の管理", open=False) as expression_management_accordion:
                            gr.Markdown(
                                "AIとの会話中、感情やタグに応じてアバターが切り替わります。ここでは登録済みの表情を確認・管理できます。"
                            )

                            # 表情追加・編集・削除フォーム（操作ボタンを上に配置）
                            gr.Markdown("### 表情の管理")
                            with gr.Row():
                                # 登録済みの表情を選択（新規追加も兼用）
                                expressions_config = room_manager.get_expressions_config(effective_initial_room)
                                # 重複を除去: idle, thinking + expressions.json + DEFAULT_EXPRESSIONS
                                base_expressions = ["idle", "thinking"]
                                config_expressions = expressions_config.get("expressions", [])
                                # 統合リスト: base + config + DEFAULT（重複除去）
                                all_initial_choices = base_expressions.copy()
                                for e in config_expressions + constants.DEFAULT_EXPRESSIONS:
                                    if e not in all_initial_choices:
                                        all_initial_choices.append(e)
                                expression_target_dropdown = gr.Dropdown(
                                    choices=all_initial_choices,
                                    label="操作対象の表情を選択",
                                    allow_custom_value=True,
                                    info="既存の表情を更新するか、新しい表情名を入力してください。",
                                    scale=2
                                )
                                expression_file_upload = gr.UploadButton(
                                    "画像を紐付け / 更新",
                                    file_types=["image", ".mp4", ".webm", ".gif"],
                                    scale=1
                                )

                            with gr.Row():
                                add_expression_button = gr.Button("➕ リストに登録", variant="primary", scale=1)
                                delete_expression_button = gr.Button("🗑️ リストから削除", variant="stop", scale=1)

                            gr.Markdown("💡 **idle / thinking** は状態表示用のため削除できません。その他の表情（感情カテゴリ含む）は自由に編集・削除可能です。")

                            # 表情リスト表示 (カード形式) - 操作ボタンの下に配置
                            expressions_html = gr.HTML(
                                value=ui_handlers.refresh_expressions_ui(effective_initial_room),
                                label="登録済みの表情リスト"
                            )

                    # --- 情景エリア（タブ化: 仮想 / 一時的） ---
                    with gr.Tabs() as scenery_mode_tabs:
                        location_tabs_components = build_location_tabs(effective_initial_room)
                        virtual_location_tab = location_tabs_components["virtual_location_tab"]
                        scenery_image_display = location_tabs_components["scenery_image_display"]
                        current_scenery_display = location_tabs_components["current_scenery_display"]
                        location_dropdown = location_tabs_components["location_dropdown"]
                        time_mode_radio = location_tabs_components["time_mode_radio"]
                        fixed_time_controls = location_tabs_components["fixed_time_controls"]
                        fixed_season_dropdown = location_tabs_components["fixed_season_dropdown"]
                        fixed_time_of_day_dropdown = location_tabs_components["fixed_time_of_day_dropdown"]
                        save_time_settings_button = location_tabs_components["save_time_settings_button"]
                        scenery_style_radio = location_tabs_components["scenery_style_radio"]
                        generate_scenery_image_button = location_tabs_components["generate_scenery_image_button"]
                        refresh_scenery_button = location_tabs_components["refresh_scenery_button"]
                        scenery_prompt_output_textbox = location_tabs_components["scenery_prompt_output_textbox"]
                        generate_scenery_prompt_button = location_tabs_components["generate_scenery_prompt_button"]
                        copy_scenery_prompt_button = location_tabs_components["copy_scenery_prompt_button"]
                        custom_scenery_location_dropdown = location_tabs_components["custom_scenery_location_dropdown"]
                        custom_scenery_season_dropdown = location_tabs_components["custom_scenery_season_dropdown"]
                        custom_scenery_time_dropdown = location_tabs_components["custom_scenery_time_dropdown"]
                        custom_scenery_image_upload = location_tabs_components["custom_scenery_image_upload"]
                        register_custom_scenery_button = location_tabs_components["register_custom_scenery_button"]
                        temp_location_tab = location_tabs_components["temp_location_tab"]
                        temp_location_applied_status = location_tabs_components["temp_location_applied_status"]
                        temp_location_name_input = location_tabs_components["temp_location_name_input"]
                        temp_scenery_image_display = location_tabs_components["temp_scenery_image_display"]
                        temp_scenery_display = location_tabs_components["temp_scenery_display"]
                        temp_image_upload = location_tabs_components["temp_image_upload"]
                        temp_user_hint_textbox = location_tabs_components["temp_user_hint_textbox"]
                        generate_temp_scenery_button = location_tabs_components["generate_temp_scenery_button"]
                        temp_scenery_edit_textbox = location_tabs_components["temp_scenery_edit_textbox"]
                        apply_temp_scenery_button = location_tabs_components["apply_temp_scenery_button"]
                        saved_locations_dropdown = location_tabs_components["saved_locations_dropdown"]
                        load_location_button = location_tabs_components["load_location_button"]
                        delete_location_button = location_tabs_components["delete_location_button"]
                        save_location_name_input = location_tabs_components["save_location_name_input"]
                        save_location_button = location_tabs_components["save_location_button"]
                        temp_location_status = location_tabs_components["temp_location_status"]

        with gr.Tabs(selected="chat", elem_id="top_level_tabs", key="top_level_tabs") as top_level_tabs:
            with gr.TabItem("チャット", id="chat", key="top_tab_chat"):
                # サブタブ構造: 会話表示 / RAWログエディタ
                with gr.Tabs():
                    def wire_chat_mask(
                        toggle_chat_mask_button,
                        chat_mask_state,
                        chatbot_display,
                        saved_chat_history_state,
                    ):
                        toggle_chat_mask_button.click(
                            ui_handlers.toggle_chat_mask,
                            inputs=[chat_mask_state, chatbot_display, saved_chat_history_state],
                            outputs=[chat_mask_state, chatbot_display, saved_chat_history_state, toggle_chat_mask_button]
                        )

                    def wire_chess(
                        init_board_button,
                        free_move_mode_cb,
                        board_fen_state,
                        game_status_output,
                        user_move_input,
                        reset_game_button,
                        toggle_turn_button,
                        force_sync_button,
                    ):
                        # --- Python function to initialize with room-based persistence ---
                        def init_chess_board(room_name, free_mode):
                            """Initialize chess board with room-specific saved state."""
                            if room_name:
                                # Force reload from disk to ensure we have the latest state
                                game_instance.set_room(room_name, force_reload=True)

                            fen = game_instance.get_fen()
                            turn = "白番" if fen.split(' ')[1] == 'w' else "黒番"
                            msg = f"フリームーブ ON ({turn})" if free_mode else f"Loaded: {fen[:15]}... ({turn})"
                            return fen, msg

                        # --- JavaScript Definition ---
                        init_chess_js = """
                                async (fen) => {
                                    const ta = document.querySelector("#user_move_input textarea");
                                    const updateDebug = (msg) => {
                                        if(ta) {
                                          ta.value = JSON.stringify({error: msg});
                                          ta.dispatchEvent(new Event("input", { bubbles: true }));
                                        }
                                    };

                                    const loadScript = (src) => {
                                        return new Promise((resolve, reject) => {
                                            if(document.querySelector(`script[src="${src}"]`)) { resolve(); return; }
                                            const s = document.createElement('script');
                                            s.src = src;
                                            s.onload = () => resolve();
                                            s.onerror = () => reject(new Error(`Failed to load: ${src}`));
                                            document.head.appendChild(s);
                                        });
                                    };

                                    try {
                                        updateDebug("Loading...");
                                        await loadScript("https://code.jquery.com/jquery-3.6.0.min.js");
                                        await loadScript("https://unpkg.com/@chrisoakman/chessboardjs@1.0.0/dist/chessboard-1.0.0.min.js");

                                        const container = document.getElementById("chess_board_container");
                                        if(!container) throw new Error("Container not found");

                                        // If fen is null/empty (free move mode), preserve current board if it exists
                                        let currentPosition = null;
                                        if(window.chess_board_obj && (!fen || fen === "")) {
                                            try { currentPosition = window.chess_board_obj.position('fen'); } catch(e) {}
                                        }

                                        if(window.chess_board_obj) {
                                            try { window.chess_board_obj.destroy(); } catch(e) {}
                                        }
                                        container.innerHTML = "";

                                        // Prioritize FEN from Python if it's a valid position string.
                                        // This ensures that clicking "Set/Resume" actually loads the server state.
                                        const position = ((fen && fen.length > 10) ? fen : (currentPosition || 'start'));
                                        console.log("Initializing chess board with position:", position);

                                        window.chess_board_obj = Chessboard(container, {
                                            position: position,
                                            draggable: true,
                                            pieceTheme: 'https://chessboardjs.com/img/chesspieces/wikipedia/{piece}.png',
                                            onDragStart: function(source, piece, position, orientation) {
                                                window.isDragging = true;
                                            },
                                            onDrop: function(source, target, piece, newPos, oldPos, orient) {
                                                window.isDragging = false;
                                                if(source === target) return;
                                                // We will sync ONLY onSnapEnd to ensure animations are finished
                                                // and avoid dual-message race conditions.
                                                window.lastMove = {from: source, to: target};
                                            },
                                            onSnapEnd: function() {
                                                if(window.chess_board_obj && ta) {
                                                    const fen = window.chess_board_obj.position('fen');
                                                    const msg = {sync_fen: fen};
                                                    if(window.lastMove) {
                                                        msg.from = window.lastMove.from;
                                                        msg.to = window.lastMove.to;
                                                        window.lastMove = null;
                                                    }
                                                    ta.value = JSON.stringify(msg);
                                                    ta.dispatchEvent(new Event("input", { bubbles: true }));
                                                }
                                            }
                                        });

                                        window.updateBoardFromFen = (fen) => {
                                            if(!window.chess_board_obj) return;

                                            // Skip update if user is dragging a piece
                                            if(window.isDragging) {
                                                console.log("Skipping update since dragging");
                                                return;
                                            }

                                            const currentFen = window.chess_board_obj.position('fen');
                                            // Only update if FEN actually changed (ignoring move counts/en passant parts for visual board)
                                            // chess.Board.fen() includes full state, chessboardjs uses only placement
                                            // So we check if placement part is different
                                            const placement = fen.split(' ')[0];
                                            const currentPlacement = currentFen; // chessboardjs returns placement or object

                                            // Simple check: update position
                                            if (currentFen !== placement) {
                                                console.log("Updating board from server:", placement);
                                                window.chess_board_obj.position(placement);
                                            }
                                        };

                                        window.forceSyncBoard = () => {
                                             if(ta) {
                                                const fen = window.chess_board_obj.position('fen');
                                                ta.value = JSON.stringify({force: true, sync_fen: fen});
                                                ta.dispatchEvent(new Event("input", { bubbles: true }));
                                             }
                                        };

                                        updateDebug("Ready!");
                                    } catch(e) {
                                        console.error(e);
                                        updateDebug("Error: " + e.message);
                                    }
                                }
                                """

                        # Event Wiring for Chess - Python first (sets room & loads state), then JS
                        init_board_button.click(
                            fn=init_chess_board,
                            inputs=[current_room_name, free_move_mode_cb],
                            outputs=[board_fen_state, game_status_output]
                        ).then(
                            fn=None,
                            inputs=[board_fen_state],
                            outputs=[],
                            js=init_chess_js
                        )

                        def handle_debug_or_move(data_json, free_mode):
                            if not data_json: return game_instance.get_fen(), "No Data"
                            try:
                                print(f"  - [Chess DEBUG] Received: {data_json}")
                                data = json.loads(data_json)
                                if "error" in data:
                                    return game_instance.get_fen(), data['error']

                                # Handle Sync (either standalone or combined with move)
                                sync_successful = False
                                if "sync_fen" in data:
                                    sync_fen = data["sync_fen"]
                                    if free_mode and sync_fen:
                                        current_full_fen = game_instance.get_fen()
                                        fen_parts = current_full_fen.split(' ')
                                        # Use incoming placement, keep other markers (turn, castling, etc)
                                        new_full_fen = f"{sync_fen} {' '.join(fen_parts[1:])}"
                                        game_instance.set_position_free(new_full_fen)
                                        sync_successful = True
                                        print(f"  - [Chess DEBUG] Sync successful: {sync_fen}")

                                # Handle Move in Free Mode (Informational only, persistence is handled by sync_fen)
                                if free_mode and "from" in data:
                                    start_sq = data.get("from")
                                    end_sq = data.get("to")
                                    turn = get_turn_text()
                                    status = f"Free: {start_sq} → {end_sq} ({turn})"
                                    # Return current backend FEN to ensure UI is in sync with persistence
                                    return game_instance.get_fen(), status

                                # Handle Force Sync status
                                if data.get("force"):
                                    return None, f"盤面を強制同期しました ({get_turn_text()})"

                                # Normal Mode Move
                                if not free_mode and "from" in data:
                                    return handle_user_chess_move(data_json)

                                return None, gr.skip()
                            except Exception as e:
                                print(f"  - [Chess DEBUG] Error: {e}")
                                return game_instance.get_fen(), f"Error: {e}"

                        user_move_input.change(fn=handle_debug_or_move, inputs=[user_move_input, free_move_mode_cb], outputs=[board_fen_state, game_status_output])

                        # Only update UI board when fen is not None (skip in free move mode)
                        board_fen_state.change(fn=None, inputs=[board_fen_state], js="(fen) => { if(fen && window.updateBoardFromFen) window.updateBoardFromFen(fen); }")

                        def get_turn_text():
                            """Get current turn as readable text."""
                            fen = game_instance.get_fen()
                            turn = fen.split(' ')[1] if ' ' in fen else 'w'
                            return "白番" if turn == 'w' else "黒番"

                        def reset_chess_game_fn():
                            game_instance.reset_board()
                            return game_instance.get_fen(), f"リセット完了 ({get_turn_text()})"
                        reset_game_button.click(fn=reset_chess_game_fn, outputs=[board_fen_state, game_status_output])

                        def toggle_free_move_mode(enabled):
                            game_instance.set_free_move_mode(enabled)
                            turn = get_turn_text()
                            mode_text = f"フリームーブ ON ({turn})" if enabled else f"通常モード ({turn})"
                            # Show/hide toggle turn/force sync buttons based on free move mode
                            return mode_text, gr.update(visible=enabled), gr.update(visible=enabled)
                        free_move_mode_cb.input(fn=toggle_free_move_mode, inputs=[free_move_mode_cb], outputs=[game_status_output, toggle_turn_button, force_sync_button])

                        def handle_toggle_turn():
                            result = game_instance.toggle_turn()
                            if result:
                                turn_text = "黒番" if result == 'b' else "白番"
                                return f"手番切替: {turn_text}"
                            return "Error"
                        toggle_turn_button.click(fn=handle_toggle_turn, outputs=[game_status_output])

                        force_sync_button.click(fn=None, inputs=[], outputs=[], js="() => { if(window.forceSyncBoard) window.forceSyncBoard(); }")

                        # Polling timer to sync board state (only in normal mode)
                        board_sync_timer = gr.Timer(1.0, active=False)
                        def sync_board_if_normal(free_mode):
                            # Always return FEN.
                            # JS side will decide whether to apply it (e.g., skip if dragging).
                            return game_instance.get_fen()
                        board_sync_timer.tick(fn=sync_board_if_normal, inputs=[free_move_mode_cb], outputs=[board_fen_state])

                    chat_conversation_tab_components = build_chat_conversation_tab(wire_chat_mask, wire_chess)
                    onboarding_guide = chat_conversation_tab_components["onboarding_guide"]
                    room_transition_status = chat_conversation_tab_components["room_transition_status"]
                    chatbot_display = chat_conversation_tab_components["chatbot_display"]
                    audio_player = chat_conversation_tab_components["audio_player"]
                    action_button_group = chat_conversation_tab_components["action_button_group"]
                    rerun_button = chat_conversation_tab_components["rerun_button"]
                    play_audio_button = chat_conversation_tab_components["play_audio_button"]
                    tts_playback_mode_dropdown = chat_conversation_tab_components["tts_playback_mode_dropdown"]
                    tts_segment_dropdown = chat_conversation_tab_components["tts_segment_dropdown"]
                    play_tts_segment_button = chat_conversation_tab_components["play_tts_segment_button"]
                    tts_playlist_state = chat_conversation_tab_components["tts_playlist_state"]
                    tts_playlist_index_state = chat_conversation_tab_components["tts_playlist_index_state"]
                    auto_play_next_trigger_btn = chat_conversation_tab_components["auto_play_next_trigger_btn"]
                    translate_thought_button = chat_conversation_tab_components["translate_thought_button"]
                    delete_selection_button = chat_conversation_tab_components["delete_selection_button"]
                    cancel_selection_button = chat_conversation_tab_components["cancel_selection_button"]
                    chat_input_multimodal = chat_conversation_tab_components["chat_input_multimodal"]
                    gradio_voice_audio_input = chat_conversation_tab_components["gradio_voice_audio_input"]
                    gradio_voice_action_dropdown = chat_conversation_tab_components["gradio_voice_action_dropdown"]
                    gradio_voice_stt_provider_dropdown = chat_conversation_tab_components["gradio_voice_stt_provider_dropdown"]
                    gradio_voice_status = chat_conversation_tab_components["gradio_voice_status"]
                    gradio_voice_auto_submit_state = chat_conversation_tab_components["gradio_voice_auto_submit_state"]
                    token_count_display = chat_conversation_tab_components["token_count_display"]
                    stop_button = chat_conversation_tab_components["stop_button"]
                    chat_reload_button = chat_conversation_tab_components["chat_reload_button"]
                    add_log_to_memory_queue_button = chat_conversation_tab_components["add_log_to_memory_queue_button"]
                    user_gen_image_provider = chat_conversation_tab_components["user_gen_image_provider"]
                    user_gen_image_openai_profile = chat_conversation_tab_components["user_gen_image_openai_profile"]
                    user_gen_image_model = chat_conversation_tab_components["user_gen_image_model"]
                    user_gen_image_refresh_button = chat_conversation_tab_components["user_gen_image_refresh_button"]
                    user_gen_free_only_checkbox = chat_conversation_tab_components["user_gen_free_only_checkbox"]
                    user_gen_ai_instruction_dropdown = chat_conversation_tab_components["user_gen_ai_instruction_dropdown"]
                    user_gen_ai_instruction_name_textbox = chat_conversation_tab_components["user_gen_ai_instruction_name_textbox"]
                    user_gen_ai_instruction_delete_btn = chat_conversation_tab_components["user_gen_ai_instruction_delete_btn"]
                    user_gen_ai_instruction_editor = chat_conversation_tab_components["user_gen_ai_instruction_editor"]
                    user_gen_ai_instruction_save_btn = chat_conversation_tab_components["user_gen_ai_instruction_save_btn"]
                    user_gen_ai_prompt_generate_btn = chat_conversation_tab_components["user_gen_ai_prompt_generate_btn"]
                    user_gen_image_prompt = chat_conversation_tab_components["user_gen_image_prompt"]
                    user_gen_reference_status = chat_conversation_tab_components["user_gen_reference_status"]
                    user_gen_reference_files = chat_conversation_tab_components["user_gen_reference_files"]
                    user_gen_use_scene_reference = chat_conversation_tab_components["user_gen_use_scene_reference"]
                    user_gen_image_button = chat_conversation_tab_components["user_gen_image_button"]
                    user_gen_image_status = chat_conversation_tab_components["user_gen_image_status"]
                    user_gen_image_display = chat_conversation_tab_components["user_gen_image_display"]
                    user_gen_image_path_state = chat_conversation_tab_components["user_gen_image_path_state"]
                    user_gen_openai_profile_state = chat_conversation_tab_components["user_gen_openai_profile_state"]
                    user_gen_image_attach_button = chat_conversation_tab_components["user_gen_image_attach_button"]
                    user_memo_textbox = chat_conversation_tab_components["user_memo_textbox"]
                    save_user_memo_button = chat_conversation_tab_components["save_user_memo_button"]
                    clear_user_memo_button = chat_conversation_tab_components["clear_user_memo_button"]
                    letterbox_open_button = chat_conversation_tab_components["letterbox_open_button"]
                    letterbox_status = chat_conversation_tab_components["letterbox_status"]
                    letterbox_df = chat_conversation_tab_components["letterbox_df"]
                    letterbox_dropdown = chat_conversation_tab_components["letterbox_dropdown"]
                    letterbox_meta = chat_conversation_tab_components["letterbox_meta"]
                    letterbox_body = chat_conversation_tab_components["letterbox_body"]
                    letterbox_delete_button = chat_conversation_tab_components["letterbox_delete_button"]
                    letterbox_delete_confirmed_state = chat_conversation_tab_components["letterbox_delete_confirmed_state"]
                    food_use_item_dropdown = chat_conversation_tab_components["food_use_item_dropdown"]
                    food_use_refresh_button = chat_conversation_tab_components["food_use_refresh_button"]
                    item_operation_amount = chat_conversation_tab_components["item_operation_amount"]
                    placed_at_furniture = chat_conversation_tab_components["placed_at_furniture"]
                    food_use_item_image_preview = chat_conversation_tab_components["food_use_item_image_preview"]
                    food_attach_button = chat_conversation_tab_components["food_attach_button"]
                    food_consume_button = chat_conversation_tab_components["food_consume_button"]
                    place_item_button = chat_conversation_tab_components["place_item_button"]
                    copy_inventory_item_button = chat_conversation_tab_components["copy_inventory_item_button"]
                    delete_inventory_item_button = chat_conversation_tab_components["delete_inventory_item_button"]
                    item_details_markdown = chat_conversation_tab_components["item_details_markdown"]
                    location_item_dropdown = chat_conversation_tab_components["location_item_dropdown"]
                    location_item_operation_amount = chat_conversation_tab_components["location_item_operation_amount"]
                    location_item_image_preview = chat_conversation_tab_components["location_item_image_preview"]
                    refresh_location_items_button = chat_conversation_tab_components["refresh_location_items_button"]
                    pickup_item_button = chat_conversation_tab_components["pickup_item_button"]
                    consume_location_item_button = chat_conversation_tab_components["consume_location_item_button"]
                    location_item_details_markdown = chat_conversation_tab_components["location_item_details_markdown"]
                    item_op_confirm_state = chat_conversation_tab_components["item_op_confirm_state"]
                    food_use_status = chat_conversation_tab_components["food_use_status"]


                    chat_management_tabs_components = build_chat_management_tabs(effective_initial_room)
                    chat_log_month_dropdown = chat_management_tabs_components["chat_log_month_dropdown"]
                    refresh_chat_log_months_button = chat_management_tabs_components["refresh_chat_log_months_button"]
                    chat_log_search_textbox = chat_management_tabs_components["chat_log_search_textbox"]
                    chat_log_search_button = chat_management_tabs_components["chat_log_search_button"]
                    reload_chat_log_button = chat_management_tabs_components["reload_chat_log_button"]
                    chat_log_raw_editor = chat_management_tabs_components["chat_log_raw_editor"]
                    save_chat_log_button = chat_management_tabs_components["save_chat_log_button"]
                    chat_log_preview_chatbot = chat_management_tabs_components["chat_log_preview_chatbot"]
                    refresh_backup_list_button = chat_management_tabs_components["refresh_backup_list_button"]
                    restore_backup_dropdown = chat_management_tabs_components["restore_backup_dropdown"]
                    manual_backup_button = chat_management_tabs_components["manual_backup_button"]
                    restore_backup_button = chat_management_tabs_components["restore_backup_button"]
                    backup_status_markdown = chat_management_tabs_components["backup_status_markdown"]
                    refresh_attachments_button = chat_management_tabs_components["refresh_attachments_button"]
                    active_attachments_display = chat_management_tabs_components["active_attachments_display"]
                    attachments_df = chat_management_tabs_components["attachments_df"]
                    open_attachments_folder_button = chat_management_tabs_components["open_attachments_folder_button"]
                    delete_attachment_button = chat_management_tabs_components["delete_attachment_button"]
                    working_memory_cleanup_notice_state = chat_management_tabs_components["working_memory_cleanup_notice_state"]
                    working_memory_cleanup_notice_group = chat_management_tabs_components["working_memory_cleanup_notice_group"]
                    working_memory_cleanup_notice = chat_management_tabs_components["working_memory_cleanup_notice"]
                    working_memory_start_fresh_button = chat_management_tabs_components["working_memory_start_fresh_button"]
                    working_memory_keep_current_button = chat_management_tabs_components["working_memory_keep_current_button"]
                    active_working_memory_status = chat_management_tabs_components["active_working_memory_status"]
                    working_memory_slot_dropdown = chat_management_tabs_components["working_memory_slot_dropdown"]
                    working_memory_new_slot_button = chat_management_tabs_components["working_memory_new_slot_button"]
                    reload_working_memory_button = chat_management_tabs_components["reload_working_memory_button"]
                    working_memory_editor = chat_management_tabs_components["working_memory_editor"]
                    working_memory_edit_state = chat_management_tabs_components["working_memory_edit_state"]
                    save_working_memory_button = chat_management_tabs_components["save_working_memory_button"]
                    reload_working_memory_metadata_button = chat_management_tabs_components["reload_working_memory_metadata_button"]
                    working_memory_metadata_editor = chat_management_tabs_components["working_memory_metadata_editor"]
                    save_working_memory_metadata_button = chat_management_tabs_components["save_working_memory_metadata_button"]
                    working_memory_metadata_status = chat_management_tabs_components["working_memory_metadata_status"]
                    reload_notepad_button = chat_management_tabs_components["reload_notepad_button"]
                    notepad_editor = chat_management_tabs_components["notepad_editor"]
                    notepad_snapshot_state = chat_management_tabs_components["notepad_snapshot_state"]
                    notepad_status = chat_management_tabs_components["notepad_status"]
                    save_notepad_button = chat_management_tabs_components["save_notepad_button"]
                    clear_notepad_button = chat_management_tabs_components["clear_notepad_button"]
                    refresh_action_memory_button = chat_management_tabs_components["refresh_action_memory_button"]
                    action_memory_display = chat_management_tabs_components["action_memory_display"]
                        # ▲▲▲ 追加ここまで ▲▲▲

            knowledge_components = build_knowledge_tab()
            knowledge_refresh_button = knowledge_components["knowledge_refresh_button"]
            knowledge_file_list = knowledge_components["knowledge_file_list"]
            knowledge_file_dropdown = knowledge_components["knowledge_file_dropdown"]
            knowledge_upload_button = knowledge_components["knowledge_upload_button"]
            knowledge_delete_button = knowledge_components["knowledge_delete_button"]
            knowledge_reindex_button = knowledge_components["knowledge_reindex_button"]
            knowledge_status_output = knowledge_components["knowledge_status_output"]
            skill_refresh_button = knowledge_components["skill_refresh_button"]
            skill_list_html = knowledge_components["skill_list_html"]
            skill_selector = knowledge_components["skill_selector"]
            skill_new_button = knowledge_components["skill_new_button"]
            skill_save_button = knowledge_components["skill_save_button"]
            skill_delete_button = knowledge_components["skill_delete_button"]
            skill_scope = knowledge_components["skill_scope"]
            skill_id = knowledge_components["skill_id"]
            skill_editor = knowledge_components["skill_editor"]
            skill_status = knowledge_components["skill_status"]

            memory_notes_components = build_memory_notes_tab()
            system_prompt_editor_room = memory_notes_components["system_prompt_editor_room"]
            core_memory_editor_room = memory_notes_components["core_memory_editor_room"]
            reload_prompt_button = memory_notes_components["reload_prompt_button"]
            system_prompt_editor = memory_notes_components["system_prompt_editor"]
            save_prompt_button = memory_notes_components["save_prompt_button"]
            reload_core_memory_button = memory_notes_components["reload_core_memory_button"]
            core_memory_editor = memory_notes_components["core_memory_editor"]
            save_core_memory_button = memory_notes_components["save_core_memory_button"]
            init_purpose_profile_button = memory_notes_components["init_purpose_profile_button"]
            reload_purpose_profile_button = memory_notes_components["reload_purpose_profile_button"]
            purpose_profile_editor = memory_notes_components["purpose_profile_editor"]
            save_purpose_profile_button = memory_notes_components["save_purpose_profile_button"]
            purpose_proposal_id_input = memory_notes_components["purpose_proposal_id_input"]
            approve_purpose_change_button = memory_notes_components["approve_purpose_change_button"]
            discard_purpose_change_button = memory_notes_components["discard_purpose_change_button"]
            purpose_profile_status = memory_notes_components["purpose_profile_status"]
            reload_identity_button = memory_notes_components["reload_identity_button"]
            identity_editor = memory_notes_components["identity_editor"]
            save_identity_button = memory_notes_components["save_identity_button"]
            reflect_identity_to_core_button = memory_notes_components["reflect_identity_to_core_button"]
            identity_edit_request_id_state = memory_notes_components["identity_edit_request_id_state"]
            refresh_identity_edit_requests_button = memory_notes_components["refresh_identity_edit_requests_button"]
            identity_edit_requests_df = memory_notes_components["identity_edit_requests_df"]
            identity_edit_proposal_text = memory_notes_components["identity_edit_proposal_text"]
            identity_edit_request_detail = memory_notes_components["identity_edit_request_detail"]
            identity_edit_reject_reason = memory_notes_components["identity_edit_reject_reason"]
            approve_identity_edit_request_button = memory_notes_components["approve_identity_edit_request_button"]
            reject_identity_edit_request_button = memory_notes_components["reject_identity_edit_request_button"]
            refresh_diary_button = memory_notes_components["refresh_diary_button"]
            show_latest_diary_button = memory_notes_components["show_latest_diary_button"]
            core_memory_update_button = memory_notes_components["core_memory_update_button"]
            diary_year_filter = memory_notes_components["diary_year_filter"]
            diary_month_filter = memory_notes_components["diary_month_filter"]
            diary_entry_dropdown = memory_notes_components["diary_entry_dropdown"]
            reload_memory_button = memory_notes_components["reload_memory_button"]
            memory_txt_editor = memory_notes_components["memory_txt_editor"]
            save_memory_button = memory_notes_components["save_memory_button"]
            reload_diary_raw_button = memory_notes_components["reload_diary_raw_button"]
            diary_raw_editor = memory_notes_components["diary_raw_editor"]
            save_diary_raw_button = memory_notes_components["save_diary_raw_button"]
            memory_archive_accordion = memory_notes_components["memory_archive_accordion"]
            archive_date_dropdown = memory_notes_components["archive_date_dropdown"]
            archive_confirm_state = memory_notes_components["archive_confirm_state"]
            archive_memory_button = memory_notes_components["archive_memory_button"]
            episodic_memory_info_display = memory_notes_components["episodic_memory_info_display"]
            refresh_episodic_button = memory_notes_components["refresh_episodic_button"]
            show_latest_episodic_button = memory_notes_components["show_latest_episodic_button"]
            episodic_year_filter = memory_notes_components["episodic_year_filter"]
            episodic_month_filter = memory_notes_components["episodic_month_filter"]
            episodic_date_dropdown = memory_notes_components["episodic_date_dropdown"]
            episodic_detail_text = memory_notes_components["episodic_detail_text"]
            refresh_dream_button = memory_notes_components["refresh_dream_button"]
            show_latest_dream_button = memory_notes_components["show_latest_dream_button"]
            dream_year_filter = memory_notes_components["dream_year_filter"]
            dream_month_filter = memory_notes_components["dream_month_filter"]
            dream_date_dropdown = memory_notes_components["dream_date_dropdown"]
            dream_detail_text = memory_notes_components["dream_detail_text"]
            refresh_entity_button = memory_notes_components["refresh_entity_button"]
            entity_dropdown = memory_notes_components["entity_dropdown"]
            save_entity_button = memory_notes_components["save_entity_button"]
            delete_entity_button = memory_notes_components["delete_entity_button"]
            dormant_entity_button = memory_notes_components["dormant_entity_button"]
            restore_entity_button = memory_notes_components["restore_entity_button"]
            entity_content_editor = memory_notes_components["entity_content_editor"]
            merge_target_entity_dropdown = memory_notes_components["merge_target_entity_dropdown"]
            merge_entity_button = memory_notes_components["merge_entity_button"]
            entity_merge_candidate_status = memory_notes_components["entity_merge_candidate_status"]
            entity_merge_candidate_load_button = memory_notes_components["entity_merge_candidate_load_button"]
            entity_merge_candidate_df = memory_notes_components["entity_merge_candidate_df"]
            entity_merge_candidate_dropdown = memory_notes_components["entity_merge_candidate_dropdown"]
            entity_merge_candidate_note = memory_notes_components["entity_merge_candidate_note"]
            entity_merge_keep_preview = memory_notes_components["entity_merge_keep_preview"]
            entity_merge_source_preview = memory_notes_components["entity_merge_source_preview"]
            entity_merge_approve_button = memory_notes_components["entity_merge_approve_button"]
            entity_merge_dismiss_button = memory_notes_components["entity_merge_dismiss_button"]
            entity_metadata_editor = memory_notes_components["entity_metadata_editor"]
            entity_index_viewer = memory_notes_components["entity_index_viewer"]
            show_entity_index_button = memory_notes_components["show_entity_index_button"]
            refresh_goals_button = memory_notes_components["refresh_goals_button"]
            short_term_goals_display = memory_notes_components["short_term_goals_display"]
            long_term_goals_display = memory_notes_components["long_term_goals_display"]
            goals_meta_display = memory_notes_components["goals_meta_display"]
            refresh_internal_state_button = memory_notes_components["refresh_internal_state_button"]
            boredom_level_display = memory_notes_components["boredom_level_display"]
            curiosity_level_display = memory_notes_components["curiosity_level_display"]
            goal_achievement_level_display = memory_notes_components["goal_achievement_level_display"]
            devotion_level_display = memory_notes_components["devotion_level_display"]
            dominant_drive_display = memory_notes_components["dominant_drive_display"]
            open_questions_display = memory_notes_components["open_questions_display"]
            selected_question_topics_state = memory_notes_components["selected_question_topics_state"]
            resolve_selected_questions_button = memory_notes_components["resolve_selected_questions_button"]
            delete_selected_questions_button = memory_notes_components["delete_selected_questions_button"]
            clear_open_questions_button = memory_notes_components["clear_open_questions_button"]
            open_questions_status = memory_notes_components["open_questions_status"]
            emotion_panel = memory_notes_components["emotion_panel"]
            user_emotion_history_plot = memory_notes_components["user_emotion_history_plot"]
            internal_state_last_update = memory_notes_components["internal_state_last_update"]
            sleep_consolidation_episodic_cb = memory_notes_components["sleep_consolidation_episodic_cb"]
            sleep_consolidation_memory_index_cb = memory_notes_components["sleep_consolidation_memory_index_cb"]
            sleep_consolidation_current_log_cb = memory_notes_components["sleep_consolidation_current_log_cb"]
            sleep_consolidation_entity_memory_cb = memory_notes_components["sleep_consolidation_entity_memory_cb"]
            sleep_consolidation_compress_cb = memory_notes_components["sleep_consolidation_compress_cb"]
            sleep_consolidation_extract_questions_cb = memory_notes_components["sleep_consolidation_extract_questions_cb"]
            maintenance_accordion = memory_notes_components["maintenance_accordion"]
            manual_sleep_maintenance_button = memory_notes_components["manual_sleep_maintenance_button"]
            refresh_sleep_maintenance_status_button = memory_notes_components["refresh_sleep_maintenance_status_button"]
            sleep_maintenance_status_display = memory_notes_components["sleep_maintenance_status_display"]
            update_episodic_memory_button = memory_notes_components["update_episodic_memory_button"]
            episodic_update_status = memory_notes_components["episodic_update_status"]
            manual_dream_button = memory_notes_components["manual_dream_button"]
            manual_insight_button = memory_notes_components["manual_insight_button"]
            dream_status_display = memory_notes_components["dream_status_display"]
            memory_reindex_button = memory_notes_components["memory_reindex_button"]
            full_reindex_button = memory_notes_components["full_reindex_button"]
            memory_reindex_status = memory_notes_components["memory_reindex_status"]
            current_log_reindex_button = memory_notes_components["current_log_reindex_button"]
            current_log_reindex_status = memory_notes_components["current_log_reindex_status"]
            compress_episodes_button = memory_notes_components["compress_episodes_button"]
            compress_episodes_status = memory_notes_components["compress_episodes_status"]
            reset_internal_state_button = memory_notes_components["reset_internal_state_button"]
            reset_internal_state_status = memory_notes_components["reset_internal_state_status"]
            creative_note_kind = memory_notes_components["creative_note_kind"]
            creative_note_edit_state = memory_notes_components["creative_note_edit_state"]
            creative_note_raw_state = memory_notes_components["creative_note_raw_state"]
            creative_notes_summary = memory_notes_components["creative_notes_summary"]
            refresh_creative_notes_button = memory_notes_components["refresh_creative_notes_button"]
            show_latest_creative_button = memory_notes_components["show_latest_creative_button"]
            creative_year_filter = memory_notes_components["creative_year_filter"]
            creative_month_filter = memory_notes_components["creative_month_filter"]
            creative_entry_dropdown = memory_notes_components["creative_entry_dropdown"]
            reload_creative_notes_button = memory_notes_components["reload_creative_notes_button"]
            creative_notes_editor = memory_notes_components["creative_notes_editor"]
            save_creative_notes_button = memory_notes_components["save_creative_notes_button"]
            creative_notes_details = memory_notes_components["creative_notes_details"]
            creative_notes_file_dropdown = memory_notes_components["creative_notes_file_dropdown"]
            refresh_creative_file_list_button = memory_notes_components["refresh_creative_file_list_button"]
            reload_creative_raw_button = memory_notes_components["reload_creative_raw_button"]
            creative_notes_raw_editor = memory_notes_components["creative_notes_raw_editor"]
            save_creative_raw_button = memory_notes_components["save_creative_raw_button"]
            research_note_kind = memory_notes_components["research_note_kind"]
            research_note_edit_state = memory_notes_components["research_note_edit_state"]
            research_note_raw_state = memory_notes_components["research_note_raw_state"]
            research_notes_summary = memory_notes_components["research_notes_summary"]
            refresh_research_notes_button = memory_notes_components["refresh_research_notes_button"]
            show_latest_research_button = memory_notes_components["show_latest_research_button"]
            research_year_filter = memory_notes_components["research_year_filter"]
            research_month_filter = memory_notes_components["research_month_filter"]
            research_entry_dropdown = memory_notes_components["research_entry_dropdown"]
            reload_research_notes_button = memory_notes_components["reload_research_notes_button"]
            research_notes_editor = memory_notes_components["research_notes_editor"]
            save_research_notes_button = memory_notes_components["save_research_notes_button"]
            research_notes_details = memory_notes_components["research_notes_details"]
            research_notes_file_dropdown = memory_notes_components["research_notes_file_dropdown"]
            refresh_research_file_list_button = memory_notes_components["refresh_research_file_list_button"]
            reload_research_raw_button = memory_notes_components["reload_research_raw_button"]
            research_notes_raw_editor = memory_notes_components["research_notes_raw_editor"]
            save_research_raw_button = memory_notes_components["save_research_raw_button"]
            refresh_research_threads_button = memory_notes_components["refresh_research_threads_button"]
            research_thread_dropdown = memory_notes_components["research_thread_dropdown"]
            reload_research_thread_body_button = memory_notes_components["reload_research_thread_body_button"]
            research_thread_body_editor = memory_notes_components["research_thread_body_editor"]
            save_research_thread_body_button = memory_notes_components["save_research_thread_body_button"]
            research_threads_index_editor = memory_notes_components["research_threads_index_editor"]
            save_research_threads_index_button = memory_notes_components["save_research_threads_index_button"]
            research_threads_status = memory_notes_components["research_threads_status"]

            with gr.TabItem("自律行動", id="autonomy", key="top_tab_autonomy"):
                gr.Markdown("## 自律行動\n自律行動、ウォッチリスト、アトリエ、委任、プロジェクト探索をまとめて管理します。")
                with gr.Tabs():
                    autonomy_components = build_room_autonomy_tab()
                    room_enable_autonomous_checkbox = autonomy_components["room_enable_autonomous_checkbox"]
                    room_autonomous_inactivity_slider = autonomy_components["room_autonomous_inactivity_slider"]
                    room_autonomous_inactivity_preset = autonomy_components["room_autonomous_inactivity_preset"]
                    room_allow_schedule_tool_checkbox = autonomy_components["room_allow_schedule_tool_checkbox"]
                    room_schedule_cooldown_slider = autonomy_components["room_schedule_cooldown_slider"]
                    room_autonomous_guidelines_textbox = autonomy_components["room_autonomous_guidelines_textbox"]
                    room_quiet_hours_start = autonomy_components["room_quiet_hours_start"]
                    room_quiet_hours_end = autonomy_components["room_quiet_hours_end"]
                    watchlist_refresh_button = autonomy_components["watchlist_refresh_button"]
                    watchlist_url_input = autonomy_components["watchlist_url_input"]
                    watchlist_name_input = autonomy_components["watchlist_name_input"]
                    watchlist_interval_dropdown = autonomy_components["watchlist_interval_dropdown"]
                    watchlist_daily_time_row = autonomy_components["watchlist_daily_time_row"]
                    watchlist_daily_time = autonomy_components["watchlist_daily_time"]
                    watchlist_add_button = autonomy_components["watchlist_add_button"]
                    watchlist_check_button = autonomy_components["watchlist_check_button"]
                    watchlist_status = autonomy_components["watchlist_status"]
                    watchlist_dataframe = autonomy_components["watchlist_dataframe"]
                    watchlist_selected_id = autonomy_components["watchlist_selected_id"]
                    watchlist_move_group_dropdown = autonomy_components["watchlist_move_group_dropdown"]
                    watchlist_move_button = autonomy_components["watchlist_move_button"]
                    watchlist_delete_button = autonomy_components["watchlist_delete_button"]
                    group_name_input = autonomy_components["group_name_input"]
                    group_description_input = autonomy_components["group_description_input"]
                    group_interval_dropdown = autonomy_components["group_interval_dropdown"]
                    group_daily_time = autonomy_components["group_daily_time"]
                    group_create_button = autonomy_components["group_create_button"]
                    group_status = autonomy_components["group_status"]
                    group_dataframe = autonomy_components["group_dataframe"]
                    group_selected_id = autonomy_components["group_selected_id"]
                    group_new_interval_dropdown = autonomy_components["group_new_interval_dropdown"]
                    group_new_daily_time = autonomy_components["group_new_daily_time"]
                    group_update_interval_button = autonomy_components["group_update_interval_button"]
                    group_delete_button = autonomy_components["group_delete_button"]
                    ai_genre_input = autonomy_components["ai_genre_input"]
                    ai_generate_button = autonomy_components["ai_generate_button"]
                    ai_generate_status = autonomy_components["ai_generate_status"]
                    ai_candidates_checkboxgroup = autonomy_components["ai_candidates_checkboxgroup"]
                    ai_candidates_data = autonomy_components["ai_candidates_data"]
                    ai_add_row = autonomy_components["ai_add_row"]
                    ai_add_to_group_dropdown = autonomy_components["ai_add_to_group_dropdown"]
                    ai_add_button = autonomy_components["ai_add_button"]
                    research_sub_refresh_button = autonomy_components["research_sub_refresh_button"]
                    research_sub_topic_input = autonomy_components["research_sub_topic_input"]
                    research_sub_focus_input = autonomy_components["research_sub_focus_input"]
                    research_sub_frequency_dropdown = autonomy_components["research_sub_frequency_dropdown"]
                    research_sub_depth_dropdown = autonomy_components["research_sub_depth_dropdown"]
                    research_sub_runtime_input = autonomy_components["research_sub_runtime_input"]
                    research_sub_seed_urls_input = autonomy_components["research_sub_seed_urls_input"]
                    research_sub_import_watchlist_button = autonomy_components["research_sub_import_watchlist_button"]
                    research_sub_add_button = autonomy_components["research_sub_add_button"]
                    research_sub_status = autonomy_components["research_sub_status"]
                    research_sub_dataframe = autonomy_components["research_sub_dataframe"]
                    research_sub_selected_id = autonomy_components["research_sub_selected_id"]
                    research_sub_run_now_button = autonomy_components["research_sub_run_now_button"]
                    research_sub_toggle_button = autonomy_components["research_sub_toggle_button"]
                    research_sub_delete_button = autonomy_components["research_sub_delete_button"]
                    research_sub_preview = autonomy_components["research_sub_preview"]
                    research_sub_daily_cap_input = autonomy_components["research_sub_daily_cap_input"]
                    research_sub_daily_cap_save_button = autonomy_components["research_sub_daily_cap_save_button"]

                    with gr.TabItem("アトリエ・委任"):
                        atelier_delegation_tab_components = build_atelier_delegation_tab(effective_initial_room, _get_internal_initial_choices)
                        atelier_delegation_readiness = atelier_delegation_tab_components["atelier_delegation_readiness"]
                        prepare_atelier_delegation_button = atelier_delegation_tab_components["prepare_atelier_delegation_button"]
                        refresh_atelier_delegation_readiness_button = atelier_delegation_tab_components["refresh_atelier_delegation_readiness_button"]
                        atelier_delegation_setup_status = atelier_delegation_tab_components["atelier_delegation_setup_status"]
                        atelier_file_intro = atelier_delegation_tab_components["atelier_file_intro"]
                        room_persona_workspace_permission_tier_dropdown = atelier_delegation_tab_components["room_persona_workspace_permission_tier_dropdown"]
                        save_room_persona_workspace_settings_button = atelier_delegation_tab_components["save_room_persona_workspace_settings_button"]
                        room_persona_workspace_status = atelier_delegation_tab_components["room_persona_workspace_status"]
                        room_persona_workspace_enabled_state = atelier_delegation_tab_components["room_persona_workspace_enabled_state"]
                        refresh_atelier_assets_button = atelier_delegation_tab_components["refresh_atelier_assets_button"]
                        atelier_asset_status = atelier_delegation_tab_components["atelier_asset_status"]
                        atelier_view_state_radio = atelier_delegation_tab_components["atelier_view_state_radio"]
                        refresh_atelier_button = atelier_delegation_tab_components["refresh_atelier_button"]
                        delete_archived_atelier_button = atelier_delegation_tab_components["delete_archived_atelier_button"]
                        atelier_status = atelier_delegation_tab_components["atelier_status"]
                        atelier_works_df = atelier_delegation_tab_components["atelier_works_df"]
                        atelier_work_dropdown = atelier_delegation_tab_components["atelier_work_dropdown"]
                        atelier_work_detail_textbox = atelier_delegation_tab_components["atelier_work_detail_textbox"]
                        atelier_file_explorer = atelier_delegation_tab_components["atelier_file_explorer"]
                        atelier_download_button = atelier_delegation_tab_components["atelier_download_button"]
                        atelier_app_open_guide = atelier_delegation_tab_components["atelier_app_open_guide"]
                        enable_atelier_serve_for_apps_button = atelier_delegation_tab_components["enable_atelier_serve_for_apps_button"]
                        atelier_apps_df = atelier_delegation_tab_components["atelier_apps_df"]
                        atelier_app_dropdown = atelier_delegation_tab_components["atelier_app_dropdown"]
                        atelier_app_detail = atelier_delegation_tab_components["atelier_app_detail"]
                        atelier_app_qr_image = atelier_delegation_tab_components["atelier_app_qr_image"]
                        atelier_serve_enabled_checkbox = atelier_delegation_tab_components["atelier_serve_enabled_checkbox"]
                        atelier_serve_host_input = atelier_delegation_tab_components["atelier_serve_host_input"]
                        atelier_serve_port_input = atelier_delegation_tab_components["atelier_serve_port_input"]
                        atelier_serve_https_port_input = atelier_delegation_tab_components["atelier_serve_https_port_input"]
                        atelier_serve_auto_tailscale_checkbox = atelier_delegation_tab_components["atelier_serve_auto_tailscale_checkbox"]
                        atelier_api_enabled_checkbox = atelier_delegation_tab_components["atelier_api_enabled_checkbox"]
                        atelier_serve_save_button = atelier_delegation_tab_components["atelier_serve_save_button"]
                        atelier_serve_tailscale_button = atelier_delegation_tab_components["atelier_serve_tailscale_button"]
                        room_atelier_https_only_checkbox = atelier_delegation_tab_components["room_atelier_https_only_checkbox"]
                        atelier_serve_connection_help = atelier_delegation_tab_components["atelier_serve_connection_help"]
                        atelier_app_pending_selection_state = atelier_delegation_tab_components["atelier_app_pending_selection_state"]
                        atelier_app_active_grant_selection_state = atelier_delegation_tab_components["atelier_app_active_grant_selection_state"]
                        refresh_atelier_app_pending_button = atelier_delegation_tab_components["refresh_atelier_app_pending_button"]
                        refresh_atelier_app_active_button = atelier_delegation_tab_components["refresh_atelier_app_active_button"]
                        atelier_app_grants_status = atelier_delegation_tab_components["atelier_app_grants_status"]
                        atelier_app_pending_grants_df = atelier_delegation_tab_components["atelier_app_pending_grants_df"]
                        atelier_app_grant_warning = atelier_delegation_tab_components["atelier_app_grant_warning"]
                        atelier_app_write_confirm_checkbox = atelier_delegation_tab_components["atelier_app_write_confirm_checkbox"]
                        atelier_app_outward_confirm_checkbox = atelier_delegation_tab_components["atelier_app_outward_confirm_checkbox"]
                        grant_atelier_app_scope_button = atelier_delegation_tab_components["grant_atelier_app_scope_button"]
                        deny_atelier_app_scope_button = atelier_delegation_tab_components["deny_atelier_app_scope_button"]
                        atelier_app_active_grants_df = atelier_delegation_tab_components["atelier_app_active_grants_df"]
                        revoke_atelier_app_scope_button = atelier_delegation_tab_components["revoke_atelier_app_scope_button"]
                        atelier_app_icon_normal_upload = atelier_delegation_tab_components["atelier_app_icon_normal_upload"]
                        atelier_app_icon_maskable_upload = atelier_delegation_tab_components["atelier_app_icon_maskable_upload"]
                        atelier_app_icon_save_button = atelier_delegation_tab_components["atelier_app_icon_save_button"]
                        atelier_app_icon_status = atelier_delegation_tab_components["atelier_app_icon_status"]
                        room_project_root_input = atelier_delegation_tab_components["room_project_root_input"]
                        room_project_exclude_dirs_input = atelier_delegation_tab_components["room_project_exclude_dirs_input"]
                        room_project_exclude_files_input = atelier_delegation_tab_components["room_project_exclude_files_input"]
                        room_agent_delegation_backend_info = atelier_delegation_tab_components["room_agent_delegation_backend_info"]
                        room_agent_delegation_enabled_checkbox = atelier_delegation_tab_components["room_agent_delegation_enabled_checkbox"]
                        room_agent_delegation_permission_tier_dropdown = atelier_delegation_tab_components["room_agent_delegation_permission_tier_dropdown"]
                        room_agent_delegation_allow_web_checkbox = atelier_delegation_tab_components["room_agent_delegation_allow_web_checkbox"]
                        room_agent_delegation_wake_on_completion_checkbox = atelier_delegation_tab_components["room_agent_delegation_wake_on_completion_checkbox"]
                        room_agent_delegation_wake_respect_quiet_hours_checkbox = atelier_delegation_tab_components["room_agent_delegation_wake_respect_quiet_hours_checkbox"]
                        room_agent_delegation_exec_provider_dropdown = atelier_delegation_tab_components["room_agent_delegation_exec_provider_dropdown"]
                        room_agent_delegation_exec_profile_dropdown = atelier_delegation_tab_components["room_agent_delegation_exec_profile_dropdown"]
                        room_agent_delegation_exec_model_dropdown = atelier_delegation_tab_components["room_agent_delegation_exec_model_dropdown"]
                        fetch_room_agent_delegation_exec_models_button = atelier_delegation_tab_components["fetch_room_agent_delegation_exec_models_button"]
                        room_agent_delegation_review_iterations_number = atelier_delegation_tab_components["room_agent_delegation_review_iterations_number"]
                        room_agent_delegation_review_provider_dropdown = atelier_delegation_tab_components["room_agent_delegation_review_provider_dropdown"]
                        room_agent_delegation_review_profile_dropdown = atelier_delegation_tab_components["room_agent_delegation_review_profile_dropdown"]
                        room_agent_delegation_review_model_dropdown = atelier_delegation_tab_components["room_agent_delegation_review_model_dropdown"]
                        fetch_room_agent_delegation_review_models_button = atelier_delegation_tab_components["fetch_room_agent_delegation_review_models_button"]
                        room_persona_contract_enabled_checkbox = atelier_delegation_tab_components["room_persona_contract_enabled_checkbox"]
                        room_persona_contract_persona_name_input = atelier_delegation_tab_components["room_persona_contract_persona_name_input"]
                        room_persona_contract_user_name_input = atelier_delegation_tab_components["room_persona_contract_user_name_input"]
                        room_persona_contract_preferred_address_input = atelier_delegation_tab_components["room_persona_contract_preferred_address_input"]
                        room_persona_contract_forbidden_address_input = atelier_delegation_tab_components["room_persona_contract_forbidden_address_input"]
                        room_persona_contract_required_terms_input = atelier_delegation_tab_components["room_persona_contract_required_terms_input"]
                        room_persona_contract_forbidden_terms_input = atelier_delegation_tab_components["room_persona_contract_forbidden_terms_input"]
                        room_persona_contract_tone_rules_input = atelier_delegation_tab_components["room_persona_contract_tone_rules_input"]
                        room_persona_contract_forbidden_severity_dropdown = atelier_delegation_tab_components["room_persona_contract_forbidden_severity_dropdown"]
                        room_persona_contract_required_severity_dropdown = atelier_delegation_tab_components["room_persona_contract_required_severity_dropdown"]
                        room_persona_contract_address_severity_dropdown = atelier_delegation_tab_components["room_persona_contract_address_severity_dropdown"]
                        save_room_persona_contract_button = atelier_delegation_tab_components["save_room_persona_contract_button"]
                        room_persona_contract_status = atelier_delegation_tab_components["room_persona_contract_status"]
                        save_room_agent_delegation_settings_button = atelier_delegation_tab_components["save_room_agent_delegation_settings_button"]
                        room_agent_delegation_status = atelier_delegation_tab_components["room_agent_delegation_status"]
                        agent_delegation_max_concurrent_input = atelier_delegation_tab_components["agent_delegation_max_concurrent_input"]
                        agent_delegation_max_turns_input = atelier_delegation_tab_components["agent_delegation_max_turns_input"]
                        agent_delegation_timeout_input = atelier_delegation_tab_components["agent_delegation_timeout_input"]
                        agent_delegation_auto_tune_checkbox = atelier_delegation_tab_components["agent_delegation_auto_tune_checkbox"]
                        agent_delegation_exec_provider_dropdown = atelier_delegation_tab_components["agent_delegation_exec_provider_dropdown"]
                        agent_delegation_exec_profile_dropdown = atelier_delegation_tab_components["agent_delegation_exec_profile_dropdown"]
                        agent_delegation_exec_model_dropdown = atelier_delegation_tab_components["agent_delegation_exec_model_dropdown"]
                        fetch_agent_delegation_exec_models_button = atelier_delegation_tab_components["fetch_agent_delegation_exec_models_button"]
                        agent_delegation_tier_fast_provider_dropdown = atelier_delegation_tab_components["agent_delegation_tier_fast_provider_dropdown"]
                        agent_delegation_tier_fast_profile_dropdown = atelier_delegation_tab_components["agent_delegation_tier_fast_profile_dropdown"]
                        agent_delegation_tier_fast_model_dropdown = atelier_delegation_tab_components["agent_delegation_tier_fast_model_dropdown"]
                        fetch_agent_delegation_tier_fast_models_button = atelier_delegation_tab_components["fetch_agent_delegation_tier_fast_models_button"]
                        agent_delegation_tier_balanced_provider_dropdown = atelier_delegation_tab_components["agent_delegation_tier_balanced_provider_dropdown"]
                        agent_delegation_tier_balanced_profile_dropdown = atelier_delegation_tab_components["agent_delegation_tier_balanced_profile_dropdown"]
                        agent_delegation_tier_balanced_model_dropdown = atelier_delegation_tab_components["agent_delegation_tier_balanced_model_dropdown"]
                        fetch_agent_delegation_tier_balanced_models_button = atelier_delegation_tab_components["fetch_agent_delegation_tier_balanced_models_button"]
                        agent_delegation_tier_deep_provider_dropdown = atelier_delegation_tab_components["agent_delegation_tier_deep_provider_dropdown"]
                        agent_delegation_tier_deep_profile_dropdown = atelier_delegation_tab_components["agent_delegation_tier_deep_profile_dropdown"]
                        agent_delegation_tier_deep_model_dropdown = atelier_delegation_tab_components["agent_delegation_tier_deep_model_dropdown"]
                        fetch_agent_delegation_tier_deep_models_button = atelier_delegation_tab_components["fetch_agent_delegation_tier_deep_models_button"]
                        agent_delegation_task_tier_deep_research_dropdown = atelier_delegation_tab_components["agent_delegation_task_tier_deep_research_dropdown"]
                        agent_delegation_task_tier_anthology_dropdown = atelier_delegation_tab_components["agent_delegation_task_tier_anthology_dropdown"]
                        agent_delegation_task_tier_review_dropdown = atelier_delegation_tab_components["agent_delegation_task_tier_review_dropdown"]
                        agent_delegation_wake_chain_max_depth_input = atelier_delegation_tab_components["agent_delegation_wake_chain_max_depth_input"]
                        agent_delegation_wake_daily_cap_input = atelier_delegation_tab_components["agent_delegation_wake_daily_cap_input"]
                        agent_delegation_wake_min_interval_input = atelier_delegation_tab_components["agent_delegation_wake_min_interval_input"]
                        save_agent_delegation_settings_button = atelier_delegation_tab_components["save_agent_delegation_settings_button"]
                        agent_delegation_status = atelier_delegation_tab_components["agent_delegation_status"]
                        refresh_agent_delegation_tasks_button = atelier_delegation_tab_components["refresh_agent_delegation_tasks_button"]
                        resume_agent_delegation_task_button = atelier_delegation_tab_components["resume_agent_delegation_task_button"]
                        delete_agent_delegation_task_button = atelier_delegation_tab_components["delete_agent_delegation_task_button"]
                        clear_finished_agent_delegation_tasks_button = atelier_delegation_tab_components["clear_finished_agent_delegation_tasks_button"]
                        agent_delegation_tasks_df = atelier_delegation_tab_components["agent_delegation_tasks_df"]
                        agent_delegation_cost_summary = atelier_delegation_tab_components["agent_delegation_cost_summary"]
                        agent_delegation_task_dropdown = atelier_delegation_tab_components["agent_delegation_task_dropdown"]
                        agent_delegation_task_log_textbox = atelier_delegation_tab_components["agent_delegation_task_log_textbox"]
                        agent_delegation_steer_textbox = atelier_delegation_tab_components["agent_delegation_steer_textbox"]
                        steer_agent_delegation_task_button = atelier_delegation_tab_components["steer_agent_delegation_task_button"]
                        share_research_result_button = atelier_delegation_tab_components["share_research_result_button"]

                        with gr.Accordion("📚 プレイブック（委任エージェントのノウハウ）", open=False):
                            gr.Markdown(
                                "委任エージェント（依頼を実行する裏方）に渡す『進め方ノウハウ』を確認・編集できます。"
                                "**全ペルソナ・全環境で共通の設定**です（ルーム別ではありません）。\n"
                                "- 運営同梱（アプリ制作・調査・コード修正）は**閲覧のみ**。あなたが追加したものは編集・削除できます。\n"
                                "- 運営版を変えたいときは『運営版を複製して編集』で同じIDのユーザー版を作れます（**ユーザー版が優先**されます）。\n"
                                "- ここで追加したものはアプリ更新でも消えません（`characters/_shared/memory/agent_playbooks/`）。"
                            )
                            playbook_status = gr.Markdown("📚 『一覧を読み込む』を押すと、登録済みプレイブックを表示します。")
                            with gr.Row():
                                playbook_load_button = gr.Button("🔄 読み込む", variant="secondary")
                                playbook_new_button = gr.Button("➕ 新規作成", variant="secondary")
                            playbook_df = gr.Dataframe(
                                headers=ui_handlers.PLAYBOOK_COLUMNS,
                                value=pd.DataFrame(columns=ui_handlers.PLAYBOOK_COLUMNS),
                                label="プレイブック一覧",
                                interactive=False,
                                wrap=True,
                            )
                            playbook_dropdown = gr.Dropdown(
                                choices=[],
                                label="編集するプレイブックを選択",
                                interactive=True,
                                allow_custom_value=True,
                            )
                            with gr.Group():
                                playbook_id_textbox = gr.Textbox(
                                    label="ID（半角英数・ハイフン。保存後のファイル名になります）",
                                    interactive=True,
                                )
                                playbook_title_textbox = gr.Textbox(label="タイトル", interactive=True)
                                playbook_summary_textbox = gr.Textbox(
                                    label="用途（どんな依頼で役立つか・1行）",
                                    interactive=True,
                                )
                                playbook_apply_radio = gr.Radio(
                                    choices=ui_handlers._PLAYBOOK_APPLY_CHOICES,
                                    value="keyword",
                                    label="どんな委任のときに使うか",
                                    interactive=True,
                                )
                                playbook_keywords_textbox = gr.Textbox(
                                    label="キーワード（「キーワードに一致した委任」のとき。読点・カンマ区切り）",
                                    interactive=True,
                                )
                                playbook_priority_number = gr.Number(
                                    label="優先度（大きいほど優先）",
                                    value=50,
                                    precision=0,
                                    interactive=True,
                                )
                                playbook_body_code = gr.Code(
                                    label="本文（実行役エージェントに渡す進め方）",
                                    language="markdown",
                                    interactive=True,
                                )
                            with gr.Row():
                                playbook_save_button = gr.Button("💾 保存", variant="primary")
                                playbook_copy_button = gr.Button("📋 運営版を複製して編集", variant="secondary", visible=False)
                                playbook_delete_button = gr.Button("🗑️ 削除（選択中のユーザー分のみ）", variant="stop")
                            with gr.Row(visible=False) as playbook_delete_confirm_row:
                                gr.Markdown("本当に削除しますか？ 元に戻せません。")
                                playbook_delete_confirm_button = gr.Button("はい、削除する", variant="stop")
                                playbook_delete_cancel_button = gr.Button("キャンセル", variant="secondary")
                            playbook_selected_id_state = gr.State("")
                            playbook_selected_layer_state = gr.State("")

                            _playbook_form_outputs = [
                                playbook_id_textbox,
                                playbook_title_textbox,
                                playbook_summary_textbox,
                                playbook_apply_radio,
                                playbook_keywords_textbox,
                                playbook_priority_number,
                                playbook_body_code,
                                playbook_save_button,
                                playbook_copy_button,
                                playbook_delete_button,
                                playbook_delete_confirm_row,
                                playbook_selected_id_state,
                                playbook_selected_layer_state,
                                playbook_status,
                            ]
                            playbook_load_button.click(
                                ui_handlers.refresh_playbook_list,
                                outputs=[playbook_df, playbook_dropdown, playbook_status],
                            )
                            playbook_dropdown.input(
                                ui_handlers.select_playbook,
                                inputs=[playbook_dropdown],
                                outputs=_playbook_form_outputs,
                            )
                            playbook_new_button.click(
                                ui_handlers.new_playbook,
                                outputs=_playbook_form_outputs,
                            )
                            playbook_save_button.click(
                                ui_handlers.save_playbook,
                                inputs=[
                                    playbook_id_textbox,
                                    playbook_title_textbox,
                                    playbook_summary_textbox,
                                    playbook_apply_radio,
                                    playbook_keywords_textbox,
                                    playbook_priority_number,
                                    playbook_body_code,
                                ],
                                outputs=[playbook_df, playbook_dropdown] + _playbook_form_outputs,
                            )
                            playbook_copy_button.click(
                                ui_handlers.copy_operator_playbook_to_user,
                                inputs=[playbook_selected_id_state],
                                outputs=[playbook_df, playbook_dropdown] + _playbook_form_outputs,
                            )
                            playbook_delete_button.click(
                                ui_handlers.ask_delete_playbook,
                                inputs=[playbook_selected_id_state, playbook_selected_layer_state],
                                outputs=[playbook_delete_confirm_row, playbook_status],
                            )
                            playbook_delete_cancel_button.click(
                                ui_handlers.cancel_delete_playbook,
                                outputs=[playbook_delete_confirm_row, playbook_status],
                            )
                            playbook_delete_confirm_button.click(
                                ui_handlers.confirm_delete_playbook,
                                inputs=[playbook_selected_id_state],
                                outputs=[playbook_df, playbook_dropdown] + _playbook_form_outputs,
                            )

                            with gr.Accordion("🌱 育成（ペルソナからの改善案をレビュー）", open=False):
                                gr.Markdown(
                                    "委任を実行したペルソナが「こう進めると良かった」と気づいたノウハウを、"
                                    "プレイブックの**改善案**として提案できます（ツール `propose_playbook_update`）。"
                                    "ここで内容を確認し、**採用**するとユーザー層プレイブックに反映され、以後の委任に効きます。"
                                    "**採用するまでは反映されません**（AIは提案するだけ・採用はあなたが判断）。"
                                )
                                playbook_proposal_status = gr.Markdown(
                                    "🌱 『提案を読み込む』を押すと、レビュー待ちの改善案を表示します。"
                                )
                                playbook_proposal_load_button = gr.Button("🔄 読み込む", variant="secondary")
                                playbook_proposal_df = gr.Dataframe(
                                    headers=ui_handlers.PLAYBOOK_PROPOSAL_COLUMNS,
                                    value=pd.DataFrame(columns=ui_handlers.PLAYBOOK_PROPOSAL_COLUMNS),
                                    label="レビュー待ちの改善案",
                                    interactive=False,
                                    wrap=True,
                                )
                                playbook_proposal_dropdown = gr.Dropdown(
                                    choices=[],
                                    label="レビューする提案を選択",
                                    interactive=True,
                                    allow_custom_value=True,
                                )
                                playbook_proposal_preview = gr.Code(
                                    label="提案プレビュー（採用するとこの内容がプレイブックになります）",
                                    language="markdown",
                                    interactive=False,
                                )
                                with gr.Row():
                                    playbook_proposal_adopt_button = gr.Button("✅ 採用する", variant="primary")
                                    playbook_proposal_discard_button = gr.Button("🗑️ 却下する", variant="stop")

                            playbook_proposal_load_button.click(
                                ui_handlers.refresh_playbook_proposals,
                                outputs=[
                                    playbook_proposal_df,
                                    playbook_proposal_dropdown,
                                    playbook_proposal_status,
                                    playbook_proposal_preview,
                                ],
                            )
                            playbook_proposal_dropdown.input(
                                ui_handlers.select_playbook_proposal,
                                inputs=[playbook_proposal_dropdown],
                                outputs=[playbook_proposal_preview],
                            )
                            playbook_proposal_adopt_button.click(
                                ui_handlers.adopt_playbook_proposal,
                                inputs=[playbook_proposal_dropdown],
                                outputs=[
                                    playbook_proposal_df,
                                    playbook_proposal_dropdown,
                                    playbook_proposal_status,
                                    playbook_proposal_preview,
                                    playbook_df,
                                    playbook_dropdown,
                                ],
                            )
                            playbook_proposal_discard_button.click(
                                ui_handlers.discard_playbook_proposal,
                                inputs=[playbook_proposal_dropdown],
                                outputs=[
                                    playbook_proposal_df,
                                    playbook_proposal_dropdown,
                                    playbook_proposal_status,
                                    playbook_proposal_preview,
                                ],
                            )

                        with gr.Accordion("🎭 ロール（委任エージェントの役割＝装備一式）", open=False):
                            gr.Markdown(
                                "委任時に指定できる『役割（ロール）』を確認・編集できます。役割は権限・Web可否・"
                                "期待アウトプットの雛形・進め方をまとめた“装備一式”です。"
                                "**全ペルソナ・全環境で共通の設定**です（ルーム別ではありません）。\n"
                                "- 運営同梱（researcher / coder / designer / editor / critic）は**閲覧のみ**。あなたが追加したものは編集・削除できます。\n"
                                "- 運営版を変えたいときは『運営版を複製して編集』で同じIDのユーザー版を作れます（**ユーザー版が優先**されます）。\n"
                                "- ここで追加したものはアプリ更新でも消えません（`characters/_shared/memory/agent_roles/`）。"
                            )
                            role_status = gr.Markdown("🎭 『一覧を読み込む』を押すと、登録済みロールを表示します。")
                            with gr.Row():
                                role_load_button = gr.Button("🔄 読み込む", variant="secondary")
                                role_new_button = gr.Button("➕ 新規作成", variant="secondary")
                            role_df = gr.Dataframe(
                                headers=ui_handlers.ROLE_COLUMNS,
                                value=pd.DataFrame(columns=ui_handlers.ROLE_COLUMNS),
                                label="ロール一覧",
                                interactive=False,
                                wrap=True,
                            )
                            role_dropdown = gr.Dropdown(
                                choices=[],
                                label="編集するロールを選択",
                                interactive=True,
                                allow_custom_value=True,
                            )
                            with gr.Group():
                                role_id_textbox = gr.Textbox(
                                    label="ID（半角英数・ハイフン。保存後のファイル名になります）",
                                    interactive=True,
                                )
                                role_title_textbox = gr.Textbox(label="タイトル（役割名）", interactive=True)
                                role_summary_textbox = gr.Textbox(
                                    label="用途（どんな依頼に向くか・1行）",
                                    interactive=True,
                                )
                                with gr.Row():
                                    role_workspace_radio = gr.Radio(
                                        choices=ui_handlers._ROLE_WORKSPACE_CHOICES,
                                        value="",
                                        label="作業場所",
                                        interactive=True,
                                    )
                                    role_tier_radio = gr.Radio(
                                        choices=ui_handlers._ROLE_TIER_CHOICES,
                                        value="",
                                        label="権限ティア",
                                        interactive=True,
                                    )
                                    role_web_checkbox = gr.Checkbox(
                                        label="Web（検索・取得）を許可",
                                        value=False,
                                        interactive=True,
                                    )
                                role_task_kind_textbox = gr.Textbox(
                                    label="タスク種別（任意。例: deep_research）",
                                    interactive=True,
                                )
                                role_model_hint_dropdown = gr.Dropdown(
                                    choices=[("なし", ""), ("fast", "fast"), ("balanced", "balanced"), ("deep", "deep")],
                                    value="",
                                    label="モデルティア（任意）",
                                    info="指定するとタスク種別より優先して、このティアの委任モデルを使います。",
                                    interactive=True,
                                )
                                role_expected_output_textbox = gr.Textbox(
                                    label="期待アウトプットの雛形（任意・複数行可）",
                                    lines=3,
                                    interactive=True,
                                )
                                role_priority_number = gr.Number(
                                    label="優先度（大きいほど優先）",
                                    value=50,
                                    precision=0,
                                    interactive=True,
                                )
                                role_body_code = gr.Code(
                                    label="本文（実行役エージェントに渡す進め方）",
                                    language="markdown",
                                    interactive=True,
                                )
                            with gr.Row():
                                role_save_button = gr.Button("💾 保存", variant="primary")
                                role_copy_button = gr.Button("📋 運営版を複製して編集", variant="secondary", visible=False)
                                role_delete_button = gr.Button("🗑️ 削除（選択中のユーザー分のみ）", variant="stop")
                            with gr.Row(visible=False) as role_delete_confirm_row:
                                gr.Markdown("本当に削除しますか？ 元に戻せません。")
                                role_delete_confirm_button = gr.Button("はい、削除する", variant="stop")
                                role_delete_cancel_button = gr.Button("キャンセル", variant="secondary")
                            role_selected_id_state = gr.State("")
                            role_selected_layer_state = gr.State("")

                            _role_form_outputs = [
                                role_id_textbox,
                                role_title_textbox,
                                role_summary_textbox,
                                role_workspace_radio,
                                role_tier_radio,
                                role_web_checkbox,
                                role_task_kind_textbox,
                                role_model_hint_dropdown,
                                role_expected_output_textbox,
                                role_priority_number,
                                role_body_code,
                                role_save_button,
                                role_copy_button,
                                role_delete_button,
                                role_delete_confirm_row,
                                role_selected_id_state,
                                role_selected_layer_state,
                                role_status,
                            ]
                            role_load_button.click(
                                ui_handlers.refresh_role_list,
                                outputs=[role_df, role_dropdown, role_status],
                            )
                            role_dropdown.input(
                                ui_handlers.select_role,
                                inputs=[role_dropdown],
                                outputs=_role_form_outputs,
                            )
                            role_new_button.click(
                                ui_handlers.new_role,
                                outputs=_role_form_outputs,
                            )
                            role_save_button.click(
                                ui_handlers.save_role,
                                inputs=[
                                    role_id_textbox,
                                    role_title_textbox,
                                    role_summary_textbox,
                                    role_workspace_radio,
                                    role_tier_radio,
                                    role_web_checkbox,
                                    role_task_kind_textbox,
                                    role_model_hint_dropdown,
                                    role_expected_output_textbox,
                                    role_priority_number,
                                    role_body_code,
                                ],
                                outputs=[role_df, role_dropdown] + _role_form_outputs,
                            )
                            role_copy_button.click(
                                ui_handlers.copy_operator_role_to_user,
                                inputs=[role_selected_id_state],
                                outputs=[role_df, role_dropdown] + _role_form_outputs,
                            )
                            role_delete_button.click(
                                ui_handlers.ask_delete_role,
                                inputs=[role_selected_id_state, role_selected_layer_state],
                                outputs=[role_delete_confirm_row, role_status],
                            )
                            role_delete_cancel_button.click(
                                ui_handlers.cancel_delete_role,
                                outputs=[role_delete_confirm_row, role_status],
                            )
                            role_delete_confirm_button.click(
                                ui_handlers.confirm_delete_role,
                                inputs=[role_selected_id_state],
                                outputs=[role_df, role_dropdown] + _role_form_outputs,
                            )

            # ===== 外部接続タブ =====
            external_connections_components = build_external_connections_tab(effective_initial_room, room_list_on_startup)
            twitter_selected_draft_id_state = external_connections_components["twitter_selected_draft_id_state"]
            twitter_reply_url_state = external_connections_components["twitter_reply_url_state"]
            twitter_reply_id_state = external_connections_components["twitter_reply_id_state"]
            twitter_refresh_pending_button = external_connections_components["twitter_refresh_pending_button"]
            twitter_load_selected_draft_button = external_connections_components["twitter_load_selected_draft_button"]
            twitter_pending_df = external_connections_components["twitter_pending_df"]
            twitter_draft_warnings = external_connections_components["twitter_draft_warnings"]
            twitter_reply_preview = external_connections_components["twitter_reply_preview"]
            twitter_draft_editor = external_connections_components["twitter_draft_editor"]
            twitter_media_file = external_connections_components["twitter_media_file"]
            twitter_media_gallery = external_connections_components["twitter_media_gallery"]
            twitter_approve_button = external_connections_components["twitter_approve_button"]
            twitter_reject_button = external_connections_components["twitter_reject_button"]
            twitter_approval_detail = external_connections_components["twitter_approval_detail"]
            twitter_refresh_history_button = external_connections_components["twitter_refresh_history_button"]
            twitter_history_retry_button = external_connections_components["twitter_history_retry_button"]
            twitter_history_delete_button = external_connections_components["twitter_history_delete_button"]
            twitter_history_selected_id_state = external_connections_components["twitter_history_selected_id_state"]
            twitter_history_df = external_connections_components["twitter_history_df"]
            twitter_history_detail = external_connections_components["twitter_history_detail"]
            twitter_load_settings_button = external_connections_components["twitter_load_settings_button"]
            twitter_save_button = external_connections_components["twitter_save_button"]
            twitter_enabled_checkbox = external_connections_components["twitter_enabled_checkbox"]
            twitter_auth_mode_radio = external_connections_components["twitter_auth_mode_radio"]
            twitter_browser_auth_group = external_connections_components["twitter_browser_auth_group"]
            twitter_session_status = external_connections_components["twitter_session_status"]
            twitter_check_session_button = external_connections_components["twitter_check_session_button"]
            twitter_login_button = external_connections_components["twitter_login_button"]
            twitter_cookie_input = external_connections_components["twitter_cookie_input"]
            twitter_cookie_import_button = external_connections_components["twitter_cookie_import_button"]
            twitter_api_auth_group = external_connections_components["twitter_api_auth_group"]
            twitter_api_key_input = external_connections_components["twitter_api_key_input"]
            twitter_api_secret_input = external_connections_components["twitter_api_secret_input"]
            twitter_access_token_input = external_connections_components["twitter_access_token_input"]
            twitter_access_token_secret_input = external_connections_components["twitter_access_token_secret_input"]
            twitter_test_api_button = external_connections_components["twitter_test_api_button"]
            twitter_test_result = external_connections_components["twitter_test_result"]
            twitter_posting_summary_input = external_connections_components["twitter_posting_summary_input"]
            twitter_posting_guidelines_input = external_connections_components["twitter_posting_guidelines_input"]
            twitter_auto_post_checkbox = external_connections_components["twitter_auto_post_checkbox"]
            twitter_notify_on_approval_checkbox = external_connections_components["twitter_notify_on_approval_checkbox"]
            twitter_is_premium_checkbox = external_connections_components["twitter_is_premium_checkbox"]
            twitter_privacy_filter_checkbox = external_connections_components["twitter_privacy_filter_checkbox"]
            twitter_fetch_thread_checkbox = external_connections_components["twitter_fetch_thread_checkbox"]
            twitter_thread_fetch_count_number = external_connections_components["twitter_thread_fetch_count_number"]
            twitter_status = external_connections_components["twitter_status"]
            discord_bot_enabled_checkbox = external_connections_components["discord_bot_enabled_checkbox"]
            discord_bot_token_input = external_connections_components["discord_bot_token_input"]
            discord_bot_auth_ids_input = external_connections_components["discord_bot_auth_ids_input"]
            discord_bot_allowed_channels_input = external_connections_components["discord_bot_allowed_channels_input"]
            discord_bot_default_channel_input = external_connections_components["discord_bot_default_channel_input"]
            discord_bot_mention_only_checkbox = external_connections_components["discord_bot_mention_only_checkbox"]
            discord_bot_channel_modes_input = external_connections_components["discord_bot_channel_modes_input"]
            discord_bot_allow_autonomous_send_checkbox = external_connections_components["discord_bot_allow_autonomous_send_checkbox"]
            discord_bot_persona_webhook_input = external_connections_components["discord_bot_persona_webhook_input"]
            discord_bot_approval_ids_input = external_connections_components["discord_bot_approval_ids_input"]
            discord_bot_voice_input_enabled_checkbox = external_connections_components["discord_bot_voice_input_enabled_checkbox"]
            discord_bot_voice_confirm_checkbox = external_connections_components["discord_bot_voice_confirm_checkbox"]
            discord_bot_voice_timeout_input = external_connections_components["discord_bot_voice_timeout_input"]
            discord_bot_voice_stt_model_input = external_connections_components["discord_bot_voice_stt_model_input"]
            discord_bot_load_button = external_connections_components["discord_bot_load_button"]
            discord_bot_save_button = external_connections_components["discord_bot_save_button"]
            discord_bot_stop_button = external_connections_components["discord_bot_stop_button"]
            discord_bot_status = external_connections_components["discord_bot_status"]
            line_bot_enabled_checkbox = external_connections_components["line_bot_enabled_checkbox"]
            line_channel_access_token_input = external_connections_components["line_channel_access_token_input"]
            line_channel_secret_input = external_connections_components["line_channel_secret_input"]
            line_authorized_user_ids_input = external_connections_components["line_authorized_user_ids_input"]
            line_linked_room_dropdown = external_connections_components["line_linked_room_dropdown"]
            line_bot_save_button = external_connections_components["line_bot_save_button"]
            line_bot_stop_button = external_connections_components["line_bot_stop_button"]
            line_bot_status = external_connections_components["line_bot_status"]
            custom_tools_enabled_checkbox = external_connections_components["custom_tools_enabled_checkbox"]
            local_plugin_file_dropdown = external_connections_components["local_plugin_file_dropdown"]
            local_plugin_refresh_button = external_connections_components["local_plugin_refresh_button"]
            local_plugin_new_filename_input = external_connections_components["local_plugin_new_filename_input"]
            local_plugin_create_button = external_connections_components["local_plugin_create_button"]
            local_plugin_delete_button = external_connections_components["local_plugin_delete_button"]
            local_plugin_enabled_checkbox = external_connections_components["local_plugin_enabled_checkbox"]
            local_plugin_code_editor = external_connections_components["local_plugin_code_editor"]
            local_plugin_save_button = external_connections_components["local_plugin_save_button"]
            local_plugin_status = external_connections_components["local_plugin_status"]
            mcp_selected_server_state = external_connections_components["mcp_selected_server_state"]
            refresh_mcp_servers_button = external_connections_components["refresh_mcp_servers_button"]
            edit_mcp_server_button = external_connections_components["edit_mcp_server_button"]
            test_mcp_connection_button = external_connections_components["test_mcp_connection_button"]
            remove_mcp_server_button = external_connections_components["remove_mcp_server_button"]
            mcp_servers_df = external_connections_components["mcp_servers_df"]
            mcp_server_name_input = external_connections_components["mcp_server_name_input"]
            mcp_server_type_dropdown = external_connections_components["mcp_server_type_dropdown"]
            mcp_server_enabled_checkbox = external_connections_components["mcp_server_enabled_checkbox"]
            mcp_server_command_input = external_connections_components["mcp_server_command_input"]
            mcp_server_args_input = external_connections_components["mcp_server_args_input"]
            add_mcp_server_button = external_connections_components["add_mcp_server_button"]
            mcp_status = external_connections_components["mcp_status"]
            mcp_tools_df = external_connections_components["mcp_tools_df"]
            external_api_docs = external_connections_components["external_api_docs"]
            external_event_type_dropdown = external_connections_components["external_event_type_dropdown"]
            external_event_source_input = external_connections_components["external_event_source_input"]
            external_event_notify_checkbox = external_connections_components["external_event_notify_checkbox"]
            external_event_importance_dropdown = external_connections_components["external_event_importance_dropdown"]
            external_event_data_json = external_connections_components["external_event_data_json"]
            external_event_test_button = external_connections_components["external_event_test_button"]
            external_event_result = external_connections_components["external_event_result"]
            external_open_lite_outing = external_connections_components["external_open_lite_outing"]
            external_open_outing_export = external_connections_components["external_open_outing_export"]
            external_open_outing_import = external_connections_components["external_open_outing_import"]
            lite_daily_shortcut = external_connections_components["lite_daily_shortcut"]
            lite_return_shortcut = external_connections_components["lite_return_shortcut"]
            lite_management_shortcut = external_connections_components["lite_management_shortcut"]
            outing_lite_daily_group = external_connections_components["outing_lite_daily_group"]
            lite_outing_back_to_setup = external_connections_components["lite_outing_back_to_setup"]
            lite_outing_home_connection_shortcut = external_connections_components["lite_outing_home_connection_shortcut"]
            lite_travel_progress = external_connections_components["lite_travel_progress"]
            lite_travel_snapshot_state = external_connections_components["lite_travel_snapshot_state"]
            lite_travel_standby_snapshot_state = external_connections_components["lite_travel_standby_snapshot_state"]
            lite_travel_focus_persona = external_connections_components["lite_travel_focus_persona"]
            lite_travel_status = external_connections_components["lite_travel_status"]
            lite_travel_refresh_status = external_connections_components["lite_travel_refresh_status"]
            lite_travel_refresh_feedback = external_connections_components["lite_travel_refresh_feedback"]
            lite_travel_operation_result = external_connections_components["lite_travel_operation_result"]
            lite_travel_connection_group = external_connections_components["lite_travel_connection_group"]
            lite_travel_connectivity_card = external_connections_components["lite_travel_connectivity_card"]
            lite_travel_open_worker_settings = external_connections_components["lite_travel_open_worker_settings"]
            lite_travel_pair_button = external_connections_components["lite_travel_pair_button"]
            lite_travel_pairing_result = external_connections_components["lite_travel_pairing_result"]
            lite_travel_standby_group = external_connections_components["lite_travel_standby_group"]
            lite_travel_personas = external_connections_components["lite_travel_personas"]
            lite_travel_parallel_personas = external_connections_components["lite_travel_parallel_personas"]
            lite_daily_credential_profile_id = external_connections_components["lite_daily_credential_profile_id"]
            lite_daily_model_id = external_connections_components["lite_daily_model_id"]
            lite_daily_ai_status = external_connections_components["lite_daily_ai_status"]
            lite_daily_ai_save = external_connections_components["lite_daily_ai_save"]
            lite_travel_snapshot_preset = external_connections_components["lite_travel_snapshot_preset"]
            lite_travel_snapshot_preset_status = external_connections_components["lite_travel_snapshot_preset_status"]
            lite_travel_include_core_memory = external_connections_components["lite_travel_include_core_memory"]
            lite_travel_include_episodic_memory = external_connections_components["lite_travel_include_episodic_memory"]
            lite_travel_episodic_memory_days = external_connections_components["lite_travel_episodic_memory_days"]
            lite_travel_recent_message_limit = external_connections_components["lite_travel_recent_message_limit"]
            lite_travel_prepare_standby = external_connections_components["lite_travel_prepare_standby"]
            lite_travel_standby_preview = external_connections_components["lite_travel_standby_preview"]
            lite_travel_standby_snapshot_json = external_connections_components["lite_travel_standby_snapshot_json"]
            lite_travel_confirm_standby = external_connections_components["lite_travel_confirm_standby"]
            lite_travel_standby_status = external_connections_components["lite_travel_standby_status"]
            lite_travel_departure_group = external_connections_components["lite_travel_departure_group"]
            lite_travel_build_snapshot = external_connections_components["lite_travel_build_snapshot"]
            lite_travel_departure_summary = external_connections_components["lite_travel_departure_summary"]
            lite_travel_snapshot_json = external_connections_components["lite_travel_snapshot_json"]
            lite_travel_start_button = external_connections_components["lite_travel_start_button"]
            lite_travel_return_group = external_connections_components["lite_travel_return_group"]
            lite_travel_return_preview_button = external_connections_components["lite_travel_return_preview_button"]
            lite_travel_return_preview = external_connections_components["lite_travel_return_preview"]
            lite_travel_online_return_button = external_connections_components["lite_travel_online_return_button"]
            lite_travel_export_button = external_connections_components["lite_travel_export_button"]
            lite_travel_bundle_file = external_connections_components["lite_travel_bundle_file"]
            lite_travel_import_button = external_connections_components["lite_travel_import_button"]
            lite_travel_route_proposals = external_connections_components["lite_travel_route_proposals"]
            lite_travel_apply_routes = external_connections_components["lite_travel_apply_routes"]
            lite_travel_route_apply_status = external_connections_components["lite_travel_route_apply_status"]
            lite_travel_delete_content = external_connections_components["lite_travel_delete_content"]
            lite_travel_emergency_reason = external_connections_components["lite_travel_emergency_reason"]
            lite_travel_emergency_button = external_connections_components["lite_travel_emergency_button"]
            outing_lite_setup_group = external_connections_components["outing_lite_setup_group"]
            lite_start_connected_button = external_connections_components["lite_start_connected_button"]
            lite_start_independent_button = external_connections_components["lite_start_independent_button"]
            open_lite_cloud_quick_guide_btn = external_connections_components["open_lite_cloud_quick_guide_btn"]
            lite_connected_setup_accordion = external_connections_components["lite_connected_setup_accordion"]
            external_api_enabled_checkbox = external_connections_components["external_api_enabled_checkbox"]
            external_api_require_auth_checkbox = external_connections_components["external_api_require_auth_checkbox"]
            external_api_auth_token_input = external_connections_components["external_api_auth_token_input"]
            external_api_token_generate_button = external_connections_components["external_api_token_generate_button"]
            external_api_token_show_button = external_connections_components["external_api_token_show_button"]
            external_api_token_copy_output = external_connections_components["external_api_token_copy_output"]
            external_api_host_input = external_connections_components["external_api_host_input"]
            external_api_port_input = external_connections_components["external_api_port_input"]
            external_api_auto_tailscale_checkbox = external_connections_components["external_api_auto_tailscale_checkbox"]
            external_api_save_button = external_connections_components["external_api_save_button"]
            external_tailscale_button = external_connections_components["external_tailscale_button"]
            external_api_refresh_button = external_connections_components["external_api_refresh_button"]
            external_api_status = external_connections_components["external_api_status"]
            external_lite_connection_help = external_connections_components["external_lite_connection_help"]
            external_lite_qr_image = external_connections_components["external_lite_qr_image"]
            lite_independent_setup_accordion = external_connections_components["lite_independent_setup_accordion"]
            lite_cloud_setup_state = external_connections_components["lite_cloud_setup_state"]
            lite_runtime_status = external_connections_components["lite_runtime_status"]
            lite_runtime_status_button = external_connections_components["lite_runtime_status_button"]
            lite_runtime_details = external_connections_components["lite_runtime_details"]
            lite_runtime_repair_group = external_connections_components["lite_runtime_repair_group"]
            lite_runtime_repair_check_button = external_connections_components["lite_runtime_repair_check_button"]
            lite_runtime_repair_result = external_connections_components["lite_runtime_repair_result"]
            lite_runtime_repair_apply_button = external_connections_components["lite_runtime_repair_apply_button"]
            lite_cloud_setup_login_confirm = external_connections_components["lite_cloud_setup_login_confirm"]
            lite_cloud_setup_login_hint = external_connections_components["lite_cloud_setup_login_hint"]
            lite_cloud_setup_login_button = external_connections_components["lite_cloud_setup_login_button"]
            lite_cloud_setup_login_status = external_connections_components["lite_cloud_setup_login_status"]
            lite_cloud_setup_summary = external_connections_components["lite_cloud_setup_summary"]
            lite_cloud_setup_check_group = external_connections_components["lite_cloud_setup_check_group"]
            lite_cloud_setup_check_button = external_connections_components["lite_cloud_setup_check_button"]
            lite_cloud_setup_account_group = external_connections_components["lite_cloud_setup_account_group"]
            lite_cloud_setup_account = external_connections_components["lite_cloud_setup_account"]
            lite_cloud_setup_confirm_account_button = external_connections_components["lite_cloud_setup_confirm_account_button"]
            lite_cloud_setup_manual_account_group = external_connections_components["lite_cloud_setup_manual_account_group"]
            lite_cloud_setup_manual_account_name = external_connections_components["lite_cloud_setup_manual_account_name"]
            lite_cloud_setup_manual_account_id = external_connections_components["lite_cloud_setup_manual_account_id"]
            lite_cloud_setup_manual_account_confirm = external_connections_components["lite_cloud_setup_manual_account_confirm"]
            lite_cloud_setup_manual_account_button = external_connections_components["lite_cloud_setup_manual_account_button"]
            lite_cloud_setup_mode_group = external_connections_components["lite_cloud_setup_mode_group"]
            lite_cloud_setup_new_button = external_connections_components["lite_cloud_setup_new_button"]
            lite_cloud_setup_import_button = external_connections_components["lite_cloud_setup_import_button"]
            lite_cloud_setup_plan_group = external_connections_components["lite_cloud_setup_plan_group"]
            lite_cloud_setup_plan_summary = external_connections_components["lite_cloud_setup_plan_summary"]
            lite_cloud_setup_worker_url = external_connections_components["lite_cloud_setup_worker_url"]
            lite_cloud_setup_prepare_confirm = external_connections_components["lite_cloud_setup_prepare_confirm"]
            lite_cloud_setup_prepare_button = external_connections_components["lite_cloud_setup_prepare_button"]
            lite_cloud_setup_publish_group = external_connections_components["lite_cloud_setup_publish_group"]
            lite_cloud_setup_publish_summary = external_connections_components["lite_cloud_setup_publish_summary"]
            lite_cloud_setup_publish_confirm = external_connections_components["lite_cloud_setup_publish_confirm"]
            lite_cloud_setup_publish_button = external_connections_components["lite_cloud_setup_publish_button"]
            lite_cloud_setup_details = external_connections_components["lite_cloud_setup_details"]
            lite_travel_secret_provider = external_connections_components["lite_travel_secret_provider"]
            lite_travel_local_key_reference = external_connections_components["lite_travel_local_key_reference"]
            lite_travel_secret_registration_target = external_connections_components["lite_travel_secret_registration_target"]
            lite_travel_local_key_status = external_connections_components["lite_travel_local_key_status"]
            lite_travel_secret_binding = external_connections_components["lite_travel_secret_binding"]
            lite_travel_secret_profile_id = external_connections_components["lite_travel_secret_profile_id"]
            lite_travel_secret_display_name = external_connections_components["lite_travel_secret_display_name"]
            lite_travel_secret_confirm = external_connections_components["lite_travel_secret_confirm"]
            lite_travel_secret_register_button = external_connections_components["lite_travel_secret_register_button"]
            lite_travel_secret_status = external_connections_components["lite_travel_secret_status"]
            lite_travel_profile_label_confirm = external_connections_components["lite_travel_profile_label_confirm"]
            lite_travel_profile_label_button = external_connections_components["lite_travel_profile_label_button"]
            lite_travel_worker_url = external_connections_components["lite_travel_worker_url"]
            lite_travel_owner_token = external_connections_components["lite_travel_owner_token"]
            lite_travel_signing_key = external_connections_components["lite_travel_signing_key"]
            lite_travel_wrangler_config_path = external_connections_components["lite_travel_wrangler_config_path"]
            lite_travel_credential_profile_id = external_connections_components["lite_travel_credential_profile_id"]
            lite_travel_model_id = external_connections_components["lite_travel_model_id"]
            lite_travel_model_fetch_profile = external_connections_components["lite_travel_model_fetch_profile"]
            lite_travel_model_fetch_stage = external_connections_components["lite_travel_model_fetch_stage"]
            lite_travel_refresh_models_button = external_connections_components["lite_travel_refresh_models_button"]
            lite_travel_ai_connection_status = external_connections_components["lite_travel_ai_connection_status"]
            lite_travel_use_custom_model = external_connections_components["lite_travel_use_custom_model"]
            lite_travel_custom_model_id = external_connections_components["lite_travel_custom_model_id"]
            lite_travel_retention_days = external_connections_components["lite_travel_retention_days"]
            lite_travel_daily_budget = external_connections_components["lite_travel_daily_budget"]
            lite_travel_session_budget = external_connections_components["lite_travel_session_budget"]
            lite_travel_budget_warning_ratio = external_connections_components["lite_travel_budget_warning_ratio"]
            lite_travel_max_output_tokens = external_connections_components["lite_travel_max_output_tokens"]
            lite_travel_budget_timezone = external_connections_components["lite_travel_budget_timezone"]
            lite_travel_cache_policy = external_connections_components["lite_travel_cache_policy"]
            lite_travel_allow_unknown_price = external_connections_components["lite_travel_allow_unknown_price"]
            lite_travel_settings_save = external_connections_components["lite_travel_settings_save"]
            lite_travel_settings_status = external_connections_components["lite_travel_settings_status"]
            lite_phase5_diagnostics_button = external_connections_components["lite_phase5_diagnostics_button"]
            lite_phase5_diagnostic_export_button = external_connections_components["lite_phase5_diagnostic_export_button"]
            lite_phase5_diagnostics_status = external_connections_components["lite_phase5_diagnostics_status"]
            lite_phase5_devices_button = external_connections_components["lite_phase5_devices_button"]
            lite_phase5_revoke_all_confirm = external_connections_components["lite_phase5_revoke_all_confirm"]
            lite_phase5_revoke_all_button = external_connections_components["lite_phase5_revoke_all_button"]
            lite_phase5_devices_status = external_connections_components["lite_phase5_devices_status"]
            lite_phase5_device_id = external_connections_components["lite_phase5_device_id"]
            lite_phase5_revoke_device_confirm = external_connections_components["lite_phase5_revoke_device_confirm"]
            lite_phase5_revoke_device_button = external_connections_components["lite_phase5_revoke_device_button"]
            lite_phase5_retention_preview_button = external_connections_components["lite_phase5_retention_preview_button"]
            lite_phase5_retention_run_button = external_connections_components["lite_phase5_retention_run_button"]
            lite_phase5_retention_status = external_connections_components["lite_phase5_retention_status"]
            lite_independent_connectivity_accordion = external_connections_components["lite_independent_connectivity_accordion"]
            lite_connectivity_flow = external_connections_components["lite_connectivity_flow"]
            lite_connectivity_refresh_button = external_connections_components["lite_connectivity_refresh_button"]
            lite_connectivity_card = external_connections_components["lite_connectivity_card"]
            lite_worker_update_guide = external_connections_components["lite_worker_update_guide"]
            lite_phase5_database_name = external_connections_components["lite_phase5_database_name"]
            lite_phase5_plan_button = external_connections_components["lite_phase5_plan_button"]
            lite_phase5_operation = external_connections_components["lite_phase5_operation"]
            lite_phase5_update_confirm = external_connections_components["lite_phase5_update_confirm"]
            lite_phase5_run_button = external_connections_components["lite_phase5_run_button"]
            lite_phase5_update_status = external_connections_components["lite_phase5_update_status"]
            lite_connectivity_retention_group = external_connections_components["lite_connectivity_retention_group"]
            lite_connectivity_retention_prompt = external_connections_components["lite_connectivity_retention_prompt"]
            lite_connectivity_retention_delete_button = external_connections_components["lite_connectivity_retention_delete_button"]
            lite_connectivity_retention_dismiss_button = external_connections_components["lite_connectivity_retention_dismiss_button"]
            lite_pairing_code_ttl_minutes = external_connections_components["lite_pairing_code_ttl_minutes"]
            lite_connectivity_pair_button = external_connections_components["lite_connectivity_pair_button"]
            lite_connectivity_prepare_button = external_connections_components["lite_connectivity_prepare_button"]
            lite_connectivity_action_status = external_connections_components["lite_connectivity_action_status"]
            lite_connectivity_pairing_handoff = external_connections_components["lite_connectivity_pairing_handoff"]
            lite_connectivity_open_travel_button = external_connections_components["lite_connectivity_open_travel_button"]
            external_api_security_diagnostics = external_connections_components["external_api_security_diagnostics"]
            outing_export_group = external_connections_components["outing_export_group"]
            outing_load_button = external_connections_components["outing_load_button"]
            outing_total_char_count = external_connections_components["outing_total_char_count"]
            outing_system_prompt_text = external_connections_components["outing_system_prompt_text"]
            outing_system_prompt_chars = external_connections_components["outing_system_prompt_chars"]
            outing_system_prompt_reload = external_connections_components["outing_system_prompt_reload"]
            outing_system_prompt_compress = external_connections_components["outing_system_prompt_compress"]
            outing_permanent_text = external_connections_components["outing_permanent_text"]
            outing_permanent_chars = external_connections_components["outing_permanent_chars"]
            outing_permanent_reload = external_connections_components["outing_permanent_reload"]
            outing_permanent_compress = external_connections_components["outing_permanent_compress"]
            outing_diary_text = external_connections_components["outing_diary_text"]
            outing_diary_chars = external_connections_components["outing_diary_chars"]
            outing_diary_reload = external_connections_components["outing_diary_reload"]
            outing_diary_compress = external_connections_components["outing_diary_compress"]
            outing_episode_days_slider = external_connections_components["outing_episode_days_slider"]
            outing_episodic_text = external_connections_components["outing_episodic_text"]
            outing_episodic_chars = external_connections_components["outing_episodic_chars"]
            outing_episodic_reload = external_connections_components["outing_episodic_reload"]
            outing_episodic_compress = external_connections_components["outing_episodic_compress"]
            outing_log_mode = external_connections_components["outing_log_mode"]
            outing_log_count_slider = external_connections_components["outing_log_count_slider"]
            outing_log_today_options = external_connections_components["outing_log_today_options"]
            outing_auto_summary_checkbox = external_connections_components["outing_auto_summary_checkbox"]
            outing_log_summary_threshold = external_connections_components["outing_log_summary_threshold"]
            outing_logs_include_timestamp = external_connections_components["outing_logs_include_timestamp"]
            outing_logs_include_model = external_connections_components["outing_logs_include_model"]
            outing_logs_wrap_tags = external_connections_components["outing_logs_wrap_tags"]
            outing_logs_text = external_connections_components["outing_logs_text"]
            outing_logs_chars = external_connections_components["outing_logs_chars"]
            outing_logs_reload = external_connections_components["outing_logs_reload"]
            outing_logs_compress = external_connections_components["outing_logs_compress"]
            outing_system_prompt_enabled = external_connections_components["outing_system_prompt_enabled"]
            outing_permanent_enabled = external_connections_components["outing_permanent_enabled"]
            outing_diary_enabled = external_connections_components["outing_diary_enabled"]
            outing_episodic_enabled = external_connections_components["outing_episodic_enabled"]
            outing_logs_enabled = external_connections_components["outing_logs_enabled"]
            outing_preview_text = external_connections_components["outing_preview_text"]
            outing_copy_button = external_connections_components["outing_copy_button"]
            outing_export_button = external_connections_components["outing_export_button"]
            outing_open_folder_button = external_connections_components["outing_open_folder_button"]
            outing_download_file = external_connections_components["outing_download_file"]
            outing_import_group = external_connections_components["outing_import_group"]
            outing_import_file = external_connections_components["outing_import_file"]
            outing_import_source = external_connections_components["outing_import_source"]
            outing_import_user_header = external_connections_components["outing_import_user_header"]
            outing_import_agent_header = external_connections_components["outing_import_agent_header"]
            outing_import_include_marker = external_connections_components["outing_import_include_marker"]
            outing_import_load_button = external_connections_components["outing_import_load_button"]
            outing_import_preview_text = external_connections_components["outing_import_preview_text"]
            outing_import_execute_button = external_connections_components["outing_import_execute_button"]
            gemini_import_url = external_connections_components["gemini_import_url"]
            gemini_import_include_marker = external_connections_components["gemini_import_include_marker"]
            gemini_import_load_button = external_connections_components["gemini_import_load_button"]
            gemini_import_status = external_connections_components["gemini_import_status"]
            outing_import_status = external_connections_components["outing_import_status"]
            roblox_api_key_input = external_connections_components["roblox_api_key_input"]
            roblox_universe_id_input = external_connections_components["roblox_universe_id_input"]
            roblox_topic_input = external_connections_components["roblox_topic_input"]
            roblox_filtering_enabled_checkbox = external_connections_components["roblox_filtering_enabled_checkbox"]
            roblox_webhook_enabled_checkbox = external_connections_components["roblox_webhook_enabled_checkbox"]
            roblox_activation_mode_radio = external_connections_components["roblox_activation_mode_radio"]
            roblox_webhook_domain_input = external_connections_components["roblox_webhook_domain_input"]
            save_cloudflare_url_button = external_connections_components["save_cloudflare_url_button"]
            save_roblox_settings_button = external_connections_components["save_roblox_settings_button"]
            test_roblox_connection_button = external_connections_components["test_roblox_connection_button"]
            roblox_webhook_secret_input = external_connections_components["roblox_webhook_secret_input"]
            roblox_webhook_regenerate_button = external_connections_components["roblox_webhook_regenerate_button"]
            roblox_webhook_refresh_logs_button = external_connections_components["roblox_webhook_refresh_logs_button"]
            roblox_test_result_output = external_connections_components["roblox_test_result_output"]
            roblox_webhook_logs_display = external_connections_components["roblox_webhook_logs_display"]

            items_closet_tab_components = build_items_closet_tab(effective_initial_room)
            item_sub_tabs = items_closet_tab_components["item_sub_tabs"]
            item_creation_tabs = items_closet_tab_components["item_creation_tabs"]
            std_item_name_input = items_closet_tab_components["std_item_name_input"]
            std_item_category_input = items_closet_tab_components["std_item_category_input"]
            std_item_amount_input = items_closet_tab_components["std_item_amount_input"]
            std_item_base_info = items_closet_tab_components["std_item_base_info"]
            std_item_image_input = items_closet_tab_components["std_item_image_input"]
            std_item_image_gen_prompt = items_closet_tab_components["std_item_image_gen_prompt"]
            std_item_image_gen_refs = items_closet_tab_components["std_item_image_gen_refs"]
            std_item_image_gen_button = items_closet_tab_components["std_item_image_gen_button"]
            std_item_generate_button = items_closet_tab_components["std_item_generate_button"]
            std_item_status = items_closet_tab_components["std_item_status"]
            std_item_appearance_desc = items_closet_tab_components["std_item_appearance_desc"]
            std_item_appearance_color = items_closet_tab_components["std_item_appearance_color"]
            std_item_appearance_design = items_closet_tab_components["std_item_appearance_design"]
            std_item_texture = items_closet_tab_components["std_item_texture"]
            std_item_weight = items_closet_tab_components["std_item_weight"]
            std_item_temp = items_closet_tab_components["std_item_temp"]
            std_item_flavor_text = items_closet_tab_components["std_item_flavor_text"]
            std_item_raw_json_state = items_closet_tab_components["std_item_raw_json_state"]
            std_item_save_button = items_closet_tab_components["std_item_save_button"]
            std_item_save_as_new_button = items_closet_tab_components["std_item_save_as_new_button"]
            load_std_item_to_editor_button = items_closet_tab_components["load_std_item_to_editor_button"]
            food_item_name_input = items_closet_tab_components["food_item_name_input"]
            food_item_category_input = items_closet_tab_components["food_item_category_input"]
            food_item_amount_input = items_closet_tab_components["food_item_amount_input"]
            food_item_base_info = items_closet_tab_components["food_item_base_info"]
            food_item_image_input = items_closet_tab_components["food_item_image_input"]
            food_item_image_gen_prompt = items_closet_tab_components["food_item_image_gen_prompt"]
            food_item_image_gen_refs = items_closet_tab_components["food_item_image_gen_refs"]
            food_item_image_gen_button = items_closet_tab_components["food_item_image_gen_button"]
            food_item_generate_button = items_closet_tab_components["food_item_generate_button"]
            food_item_status = items_closet_tab_components["food_item_status"]
            food_sweetness = items_closet_tab_components["food_sweetness"]
            food_saltiness = items_closet_tab_components["food_saltiness"]
            food_sourness = items_closet_tab_components["food_sourness"]
            food_bitterness = items_closet_tab_components["food_bitterness"]
            food_umami = items_closet_tab_components["food_umami"]
            food_taste_description = items_closet_tab_components["food_taste_description"]
            food_temp = items_closet_tab_components["food_temp"]
            food_astringency = items_closet_tab_components["food_astringency"]
            food_viscosity = items_closet_tab_components["food_viscosity"]
            food_weight = items_closet_tab_components["food_weight"]
            food_phys_description = items_closet_tab_components["food_phys_description"]
            food_time_top = items_closet_tab_components["food_time_top"]
            food_time_middle = items_closet_tab_components["food_time_middle"]
            food_time_last = items_closet_tab_components["food_time_last"]
            food_syn_color = items_closet_tab_components["food_syn_color"]
            food_syn_emotion = items_closet_tab_components["food_syn_emotion"]
            food_syn_landscape = items_closet_tab_components["food_syn_landscape"]
            food_flavor_text = items_closet_tab_components["food_flavor_text"]
            food_raw_json_state = items_closet_tab_components["food_raw_json_state"]
            food_item_save_button = items_closet_tab_components["food_item_save_button"]
            food_item_save_as_new_button = items_closet_tab_components["food_item_save_as_new_button"]
            load_food_item_to_editor_button = items_closet_tab_components["load_food_item_to_editor_button"]
            inventory_target_radio = items_closet_tab_components["inventory_target_radio"]
            inventory_refresh_btn = items_closet_tab_components["inventory_refresh_btn"]
            unified_inventory_df = items_closet_tab_components["unified_inventory_df"]
            inventory_item_dropdown = items_closet_tab_components["inventory_item_dropdown"]
            inventory_status = items_closet_tab_components["inventory_status"]
            inventory_edit_btn = items_closet_tab_components["inventory_edit_btn"]
            inventory_copy_btn = items_closet_tab_components["inventory_copy_btn"]
            inventory_delete_btn = items_closet_tab_components["inventory_delete_btn"]
            inventory_transfer_btn = items_closet_tab_components["inventory_transfer_btn"]
            closet_bridge_part_dropdown = items_closet_tab_components["closet_bridge_part_dropdown"]
            closet_bridge_name_input = items_closet_tab_components["closet_bridge_name_input"]
            closet_bridge_description_input = items_closet_tab_components["closet_bridge_description_input"]
            closet_bridge_tags_input = items_closet_tab_components["closet_bridge_tags_input"]
            closet_bridge_prefill_button = items_closet_tab_components["closet_bridge_prefill_button"]
            closet_bridge_register_button = items_closet_tab_components["closet_bridge_register_button"]
            user_closet_bridge_register_button = items_closet_tab_components["user_closet_bridge_register_button"]
            inventory_selected_idx = items_closet_tab_components["inventory_selected_idx"]
            inventory_selected_item_id = items_closet_tab_components["inventory_selected_item_id"]
            closet_scope_radio = items_closet_tab_components["closet_scope_radio"]
            closet_user_group = items_closet_tab_components["closet_user_group"]
            user_appearance_preview = items_closet_tab_components["user_appearance_preview"]
            user_appearance_status = items_closet_tab_components["user_appearance_status"]
            user_appearance_extra_prompt = items_closet_tab_components["user_appearance_extra_prompt"]
            user_appearance_use_current_state = items_closet_tab_components["user_appearance_use_current_state"]
            user_appearance_reset_reference_state = items_closet_tab_components["user_appearance_reset_reference_state"]
            user_appearance_generate_button = items_closet_tab_components["user_appearance_generate_button"]
            user_appearance_reset_button = items_closet_tab_components["user_appearance_reset_button"]
            user_common_closet_enabled = items_closet_tab_components["user_common_closet_enabled"]
            user_common_closet_description = items_closet_tab_components["user_common_closet_description"]
            user_common_closet_save_button = items_closet_tab_components["user_common_closet_save_button"]
            user_common_closet_upload_button = items_closet_tab_components["user_common_closet_upload_button"]
            user_common_closet_gallery = items_closet_tab_components["user_common_closet_gallery"]
            user_common_closet_delete_ref_dropdown = items_closet_tab_components["user_common_closet_delete_ref_dropdown"]
            user_common_closet_delete_ref_button = items_closet_tab_components["user_common_closet_delete_ref_button"]
            user_common_current_note = items_closet_tab_components["user_common_current_note"]
            user_common_current_note_save_button = items_closet_tab_components["user_common_current_note_save_button"]
            user_common_current_outfit = items_closet_tab_components["user_common_current_outfit"]
            user_common_closet_status = items_closet_tab_components["user_common_closet_status"]
            user_room_use_common = items_closet_tab_components["user_room_use_common"]
            user_room_closet_enabled = items_closet_tab_components["user_room_closet_enabled"]
            user_room_closet_description = items_closet_tab_components["user_room_closet_description"]
            user_room_closet_save_button = items_closet_tab_components["user_room_closet_save_button"]
            user_room_closet_upload_button = items_closet_tab_components["user_room_closet_upload_button"]
            user_room_promote_to_common_button = items_closet_tab_components["user_room_promote_to_common_button"]
            user_room_closet_gallery = items_closet_tab_components["user_room_closet_gallery"]
            user_room_closet_delete_ref_dropdown = items_closet_tab_components["user_room_closet_delete_ref_dropdown"]
            user_room_closet_delete_ref_button = items_closet_tab_components["user_room_closet_delete_ref_button"]
            user_room_current_note = items_closet_tab_components["user_room_current_note"]
            user_room_current_note_save_button = items_closet_tab_components["user_room_current_note_save_button"]
            user_room_current_outfit = items_closet_tab_components["user_room_current_outfit"]
            user_room_closet_status = items_closet_tab_components["user_room_closet_status"]
            user_common_closet_html = items_closet_tab_components["user_common_closet_html"]
            user_common_closet_dropdown = items_closet_tab_components["user_common_closet_dropdown"]
            user_common_closet_selected_id = items_closet_tab_components["user_common_closet_selected_id"]
            user_common_closet_detail = items_closet_tab_components["user_common_closet_detail"]
            user_common_closet_wear_button = items_closet_tab_components["user_common_closet_wear_button"]
            user_common_closet_takeoff_button = items_closet_tab_components["user_common_closet_takeoff_button"]
            user_common_closet_delete_button = items_closet_tab_components["user_common_closet_delete_button"]
            user_common_real_image = items_closet_tab_components["user_common_real_image"]
            user_common_real_name = items_closet_tab_components["user_common_real_name"]
            user_common_real_part = items_closet_tab_components["user_common_real_part"]
            user_common_real_description = items_closet_tab_components["user_common_real_description"]
            user_common_real_tags = items_closet_tab_components["user_common_real_tags"]
            user_common_real_register_button = items_closet_tab_components["user_common_real_register_button"]
            user_room_closet_html = items_closet_tab_components["user_room_closet_html"]
            user_room_closet_dropdown = items_closet_tab_components["user_room_closet_dropdown"]
            user_room_closet_selected_id = items_closet_tab_components["user_room_closet_selected_id"]
            user_room_closet_detail = items_closet_tab_components["user_room_closet_detail"]
            user_room_closet_wear_button = items_closet_tab_components["user_room_closet_wear_button"]
            user_room_closet_takeoff_button = items_closet_tab_components["user_room_closet_takeoff_button"]
            user_room_closet_delete_button = items_closet_tab_components["user_room_closet_delete_button"]
            user_room_real_image = items_closet_tab_components["user_room_real_image"]
            user_room_real_name = items_closet_tab_components["user_room_real_name"]
            user_room_real_part = items_closet_tab_components["user_room_real_part"]
            user_room_real_description = items_closet_tab_components["user_room_real_description"]
            user_room_real_tags = items_closet_tab_components["user_room_real_tags"]
            user_room_real_register_button = items_closet_tab_components["user_room_real_register_button"]
            closet_persona_group = items_closet_tab_components["closet_persona_group"]
            persona_appearance_preview = items_closet_tab_components["persona_appearance_preview"]
            persona_appearance_status = items_closet_tab_components["persona_appearance_status"]
            persona_appearance_extra_prompt = items_closet_tab_components["persona_appearance_extra_prompt"]
            persona_appearance_use_current_state = items_closet_tab_components["persona_appearance_use_current_state"]
            persona_appearance_reset_reference_state = items_closet_tab_components["persona_appearance_reset_reference_state"]
            persona_appearance_generate_button = items_closet_tab_components["persona_appearance_generate_button"]
            persona_appearance_reset_button = items_closet_tab_components["persona_appearance_reset_button"]
            closet_enabled_checkbox = items_closet_tab_components["closet_enabled_checkbox"]
            closet_description_textbox = items_closet_tab_components["closet_description_textbox"]
            closet_save_button = items_closet_tab_components["closet_save_button"]
            closet_image_upload_button = items_closet_tab_components["closet_image_upload_button"]
            closet_reference_gallery = items_closet_tab_components["closet_reference_gallery"]
            closet_reference_delete_dropdown = items_closet_tab_components["closet_reference_delete_dropdown"]
            closet_reference_delete_button = items_closet_tab_components["closet_reference_delete_button"]
            closet_status_markdown = items_closet_tab_components["closet_status_markdown"]
            closet_catalog_refresh_button = items_closet_tab_components["closet_catalog_refresh_button"]
            closet_catalog_html = items_closet_tab_components["closet_catalog_html"]
            closet_catalog_dropdown = items_closet_tab_components["closet_catalog_dropdown"]
            closet_selected_item_id = items_closet_tab_components["closet_selected_item_id"]
            closet_catalog_detail = items_closet_tab_components["closet_catalog_detail"]
            closet_wear_button = items_closet_tab_components["closet_wear_button"]
            closet_take_off_button = items_closet_tab_components["closet_take_off_button"]
            closet_delete_button = items_closet_tab_components["closet_delete_button"]
            closet_current_note_textbox = items_closet_tab_components["closet_current_note_textbox"]
            closet_current_note_save_button = items_closet_tab_components["closet_current_note_save_button"]
            closet_current_outfit_markdown = items_closet_tab_components["closet_current_outfit_markdown"]
            closet_catalog_status = items_closet_tab_components["closet_catalog_status"]

            world_builder_tab_components = build_world_builder_tab()
            load_world_builder_button = world_builder_tab_components["load_world_builder_button"]
            area_selector = world_builder_tab_components["area_selector"]
            place_selector = world_builder_tab_components["place_selector"]
            add_area_button = world_builder_tab_components["add_area_button"]
            add_place_button = world_builder_tab_components["add_place_button"]
            new_item_form = world_builder_tab_components["new_item_form"]
            new_item_form_title = world_builder_tab_components["new_item_form_title"]
            new_item_type = world_builder_tab_components["new_item_type"]
            new_item_name = world_builder_tab_components["new_item_name"]
            confirm_add_button = world_builder_tab_components["confirm_add_button"]
            cancel_add_button = world_builder_tab_components["cancel_add_button"]
            content_editor = world_builder_tab_components["content_editor"]
            save_button_row = world_builder_tab_components["save_button_row"]
            save_button = world_builder_tab_components["save_button"]
            delete_place_button = world_builder_tab_components["delete_place_button"]
            reload_raw_button = world_builder_tab_components["reload_raw_button"]
            world_settings_raw_editor = world_builder_tab_components["world_settings_raw_editor"]
            save_raw_button = world_builder_tab_components["save_raw_button"]

            debug_console_tab_components = build_debug_console_tab()
            debug_console_output = debug_console_tab_components["debug_console_output"]
            clear_debug_console_button = debug_console_tab_components["clear_debug_console_button"]

        # --- イベントハンドラ定義 ---
        initial_load_chat_outputs = [
            current_room_name, chatbot_display, current_log_map_state,
            chat_input_multimodal,
            profile_image_display,
            identity_editor, memory_txt_editor, notepad_editor, creative_notes_editor, research_notes_editor, working_memory_slot_dropdown, working_memory_editor, system_prompt_editor,
            core_memory_editor,
            room_dropdown,
            alarm_room_dropdown, timer_room_dropdown, manage_room_selector,
            location_dropdown,
            current_scenery_display, room_tts_provider_dropdown, room_tts_profile_dropdown, room_tts_model_dropdown, room_voice_dropdown,
            room_voice_style_prompt_textbox,
            room_voice_speed_slider, room_voice_pitch_slider, room_voice_intonation_slider, room_voice_volume_slider,
            enable_typewriter_effect_checkbox,
            streaming_speed_slider,
            room_temperature_slider, room_top_p_slider,
            room_safety_harassment_dropdown, room_safety_hate_speech_dropdown,
            room_safety_sexually_explicit_dropdown, room_safety_dangerous_content_dropdown,
            room_display_thoughts_checkbox,
            room_send_thoughts_checkbox,
            room_enable_retrieval_checkbox,
            room_add_timestamp_checkbox,
            room_send_current_time_checkbox,
            room_send_notepad_checkbox,
            room_use_common_prompt_checkbox,
            room_send_core_memory_checkbox,
            room_send_scenery_checkbox,
            room_scenery_send_mode_dropdown,
            auto_memory_enabled_checkbox,
            room_enable_self_awareness_checkbox,
            room_settings_info,
            scenery_image_display,
            enable_scenery_system_checkbox,
            profile_scenery_accordion,
            room_api_history_limit_dropdown,
            room_thinking_level_dropdown,
            api_history_limit_state,
            room_episode_memory_days_dropdown,
            episodic_memory_info_display,
            room_enable_autonomous_checkbox,
            room_autonomous_inactivity_slider,
            room_allow_schedule_tool_checkbox,
            room_schedule_cooldown_slider,
            room_autonomous_guidelines_textbox,
            room_quiet_hours_start,
            room_quiet_hours_end,
            room_persona_workspace_permission_tier_dropdown,
            room_agent_delegation_enabled_checkbox,
            room_agent_delegation_permission_tier_dropdown,
            room_agent_delegation_allow_web_checkbox,
            room_agent_delegation_wake_on_completion_checkbox,
            room_agent_delegation_wake_respect_quiet_hours_checkbox,
            room_agent_delegation_exec_provider_dropdown,
            room_agent_delegation_exec_profile_dropdown,
            room_agent_delegation_exec_model_dropdown,
            room_agent_delegation_backend_info,
            room_model_dropdown,  # [追加] ルーム個別モデル設定 (Dropdown)
            # [Phase 3] 個別プロバイダ設定
            room_provider_radio,
            room_google_settings_group,
            room_openai_settings_group,
            room_api_key_dropdown,
            room_openai_profile_dropdown,  # 追加: プロファイル選択
            room_openai_base_url_input,
            room_openai_api_key_input,
            room_openai_model_dropdown,
            room_openai_tool_use_checkbox,  # 追加: ツール使用オンオフ
            room_rotation_dropdown, # [Phase 1.5]
            roblox_api_key_input,
            roblox_universe_id_input,
            roblox_topic_input,
            roblox_webhook_enabled_checkbox,
            roblox_activation_mode_radio,
            roblox_webhook_domain_input,
            roblox_webhook_secret_input,
            roblox_filtering_enabled_checkbox,  # Step 14: チャットフィルタリング
            # --- 睡眠時記憶整理 ---
            sleep_consolidation_episodic_cb,
            sleep_consolidation_memory_index_cb,
            sleep_consolidation_current_log_cb,
            sleep_consolidation_entity_memory_cb,
            sleep_consolidation_compress_cb,
            sleep_consolidation_extract_questions_cb,
            compress_episodes_status,
            # --- [v25] テーマ設定 ---
            room_theme_enabled_checkbox,  # 個別テーマのオンオフ
            chat_style_radio,
            font_size_slider,
            line_height_slider,
            theme_primary_picker,
            theme_secondary_picker,
            theme_background_picker,
            theme_text_picker,
            theme_accent_soft_picker,
            # --- 詳細設定 ---
            theme_input_bg_picker,
            theme_input_border_picker,
            theme_code_bg_picker,
            theme_subdued_text_picker,
            theme_button_bg_picker,
            theme_button_hover_picker,
            theme_stop_button_bg_picker,
            theme_stop_button_hover_picker,
            theme_checkbox_off_picker,
            theme_table_bg_picker,
            theme_radio_label_picker,
            theme_dropdown_list_bg_picker,
            theme_ui_opacity_slider,
            # 背景画像設定
            theme_bg_image_picker,
            theme_bg_opacity_slider,
            theme_bg_blur_slider,
            theme_bg_size_dropdown,
            theme_bg_position_dropdown,
            theme_bg_repeat_dropdown,
            theme_bg_custom_width,
            theme_bg_radius_slider,
            theme_bg_mask_blur_slider,
            theme_bg_overlay_checkbox,
            theme_bg_src_mode,
            # Sync設定
            theme_bg_sync_opacity_slider,
            theme_bg_sync_blur_slider,
            theme_bg_sync_size_dropdown,
            theme_bg_sync_position_dropdown,
            theme_bg_sync_repeat_dropdown,
            theme_bg_sync_custom_width,
            theme_bg_sync_radius_slider,
            theme_bg_sync_mask_blur_slider,
            theme_bg_sync_overlay_checkbox,
            # ---
            save_room_theme_button,
            style_injector,
            # --- [Phase 11/12] 夢日記対応 ---
            dream_date_dropdown,
            dream_detail_text,
            dream_year_filter,
            dream_month_filter,
            # --- [Phase 14] エピソード記憶閲覧 ---
            episodic_date_dropdown,
            episodic_detail_text,
            episodic_year_filter,
            episodic_month_filter,
            episodic_update_status, # [Phase 14 追加] エピソード更新ステータス
            entity_dropdown,
            entity_content_editor,
            internal_embedding_provider, # [Phase 16 → 統合] エンベディングプロバイダ同期用
            dream_status_display,  # [Phase 17 追加] 睡眠時記憶整理ステータス
            room_auto_summary_checkbox,
            room_auto_summary_threshold_slider,
            room_project_root_input,
            room_project_exclude_dirs_input,
            room_project_exclude_files_input,
            expressions_html,
            expression_target_dropdown,
            creative_notes_file_dropdown,
            research_notes_file_dropdown,
            temp_scenery_display,
            saved_locations_dropdown,
            temp_scenery_image_display,
            scenery_mode_tabs,
            room_include_knowledge_retrieval_checkbox,
            temp_location_applied_status,
            temp_location_name_input,
            creative_year_filter, creative_month_filter, creative_entry_dropdown,
            creative_notes_summary, creative_note_edit_state,
            creative_notes_raw_editor, creative_note_raw_state, creative_notes_details,
            research_year_filter, research_month_filter, research_entry_dropdown,
            research_notes_summary, research_note_edit_state,
            research_notes_raw_editor, research_note_raw_state, research_notes_details,
        ]

        initial_load_outputs = [
            alarm_dataframe, alarm_dataframe_original_data, selection_feedback_markdown
        ] + initial_load_chat_outputs + [
            redaction_rules_df, token_count_display, api_key_dropdown, gemini_delete_key_dropdown,
            world_data_state,
            time_mode_radio,
            fixed_season_dropdown,
            fixed_time_of_day_dropdown,
            fixed_time_controls,
            onboarding_guide,
            onboarding_group,  # オンボーディングモーダルを動的に制御
            model_dropdown,
            debug_mode_checkbox,
            alarm_notification_service_radio,
            user_notification_service_radio,
            backup_rotation_count_number,
            pushover_user_key_input,
            pushover_app_token_input,
            discord_webhook_input,
            image_gen_provider_radio,
            image_gen_api_key_dropdown,
            gemini_image_model_dropdown,
            openai_image_model_dropdown,
            # --- [追加] Pollinations / Hugging Face 画像生成設定 ---
            pollinations_api_key_input,
            pollinations_image_model_dropdown,
            huggingface_api_token_input,
            huggingface_image_model_dropdown,
            paid_keys_checkbox_group,
            allow_external_connection_checkbox,
            custom_scenery_location_dropdown,
            custom_scenery_season_dropdown,
            custom_scenery_time_dropdown,
            # --- [追加] OpenAI設定UIへの反映 ---
            openai_profile_dropdown,
            openai_base_url_input,
            openai_api_key_input,
            openai_model_dropdown,
            openai_tool_use_checkbox,
            # --- 索引ステータス欄（最終更新日時表示用）---
            memory_reindex_status,
            current_log_reindex_status,
            # --- [Phase 3] 内部モデル設定（混合編成対応） ---
            internal_processing_category,
            internal_processing_model,
            internal_summarization_category,
            internal_summarization_model,
            internal_translation_category,
            internal_translation_model,
            internal_embedding_model,
            internal_fallback_checkbox,
            groq_api_key_input, # [Phase 3b]
            local_model_path_input, # [Phase 3c]
            tavily_api_key_input, # [Phase 3]
            settings_rotation_checkbox, # [Phase 1.5]
            release_notes_markdown, # NEW: アップデートUI改善
            # [Added for working memory sync v3]
            working_memory_slot_dropdown,
            working_memory_editor,
            active_working_memory_status,
            system_prompt_editor_room,
            core_memory_editor_room,
        ]
        initial_load_output_count = gr.State(len(initial_load_outputs))

        refresh_common_settings_button.click(
            fn=ui_handlers.handle_initial_load,
            inputs=[current_room_name, initial_load_output_count],
            outputs=initial_load_outputs,
            show_progress="hidden",
        ).then(
            fn=lambda: "共通設定: 設定ファイルから最新状態を読み込みました",
            outputs=[common_settings_status],
            show_progress="hidden",
        ).then(
            fn=ui_handlers.sync_notepad_snapshot,
            inputs=[current_room_name, notepad_editor, room_dropdown],
            outputs=[notepad_snapshot_state, notepad_status],
            show_progress="hidden",
        )

        world_builder_outputs = [world_data_state, area_selector, world_settings_raw_editor, place_selector]
        session_management_outputs = [active_participants_state, session_status_display, participant_checkbox_group]

        # 【v5: 司令塔契約統一版】
        # ルームの変更や削除時に、UI全体をリフレッシュする全てのコンポーネントをここに集約する
        unified_full_room_refresh_outputs = initial_load_chat_outputs + world_builder_outputs + session_management_outputs + [
            redaction_rules_df,
            archive_date_dropdown,
            time_mode_radio,
            fixed_season_dropdown,
            fixed_time_of_day_dropdown,
            fixed_time_controls,
            attachments_df,
            active_attachments_display,
            custom_scenery_location_dropdown,
            custom_scenery_season_dropdown,
            custom_scenery_time_dropdown,
            # 司令塔間で戻り値の数を統一するための追加コンポーネント
            token_count_display,
            room_delete_confirmed_state, # handle_delete_room が返すリセット値用
            memory_reindex_status,
            current_log_reindex_status,
            # [Added for working memory sync v3]
            active_working_memory_status,
            working_memory_slot_dropdown,
            working_memory_editor,
            system_prompt_editor_room,
            core_memory_editor_room,
        ]
        full_refresh_output_count = gr.State(len(unified_full_room_refresh_outputs))

        refresh_room_settings_button.click(
            fn=lambda: (
                True,
                gr.update(value="設定ファイルから最新値を再取得中...", visible=True),
            ),
            outputs=[is_switching_room, room_transition_status],
            show_progress="hidden",
        ).then(
            fn=ui_handlers.handle_refresh_room_settings_from_disk,
            inputs=[current_room_name, full_refresh_output_count],
            outputs=unified_full_room_refresh_outputs,
            show_progress="hidden",
        ).then(
            fn=lambda room: (
                False,
                gr.update(value="", visible=False),
                f"{room}: 設定ファイルから最新状態を読み込みました",
            ),
            inputs=[current_room_name],
            outputs=[is_switching_room, room_transition_status, room_settings_save_status],
            show_progress="hidden",
        ).then(
            fn=ui_handlers.sync_notepad_snapshot,
            inputs=[current_room_name, notepad_editor, room_dropdown],
            outputs=[notepad_snapshot_state, notepad_status],
            show_progress="hidden",
        )

        initial_fast_load_outputs = [
            current_room_name,
            chatbot_display,
            current_log_map_state,
            chat_input_multimodal,
            profile_image_display,
            room_dropdown,
            location_dropdown,
            current_scenery_display,
            scenery_image_display,
            style_injector,
            token_count_display,
            api_key_dropdown,
            current_api_key_name_state,
            api_history_limit_state,
            model_dropdown,
            current_model_name,
            room_display_thoughts_checkbox,
            room_add_timestamp_checkbox,
            onboarding_guide,
            onboarding_group,
            room_tts_provider_dropdown,
            room_tts_model_dropdown,
            room_voice_dropdown,
            room_voice_style_prompt_textbox,
            room_voice_speed_slider,
            room_voice_pitch_slider,
            room_voice_intonation_slider,
            room_voice_volume_slider,
            room_temperature_slider,
            room_top_p_slider,
            room_safety_harassment_dropdown,
            room_safety_hate_speech_dropdown,
            room_safety_sexually_explicit_dropdown,
            room_safety_dangerous_content_dropdown,
            enable_typewriter_effect_checkbox,
            streaming_speed_slider,
            room_send_thoughts_checkbox,
            room_enable_retrieval_checkbox,
            room_send_current_time_checkbox,
            room_send_notepad_checkbox,
            room_use_common_prompt_checkbox,
            room_send_core_memory_checkbox,
            room_send_scenery_checkbox,
            room_scenery_send_mode_dropdown,
            enable_scenery_system_checkbox,
            auto_memory_enabled_checkbox,
            room_enable_self_awareness_checkbox,
            room_api_history_limit_dropdown,
            room_thinking_level_dropdown,
            room_episode_memory_days_dropdown,
            room_enable_autonomous_checkbox,
            room_autonomous_inactivity_slider,
            room_allow_schedule_tool_checkbox,
            room_schedule_cooldown_slider,
            room_autonomous_guidelines_textbox,
            room_quiet_hours_start,
            room_quiet_hours_end,
            room_persona_workspace_permission_tier_dropdown,
            room_agent_delegation_enabled_checkbox,
            room_agent_delegation_permission_tier_dropdown,
            room_agent_delegation_allow_web_checkbox,
            room_agent_delegation_wake_on_completion_checkbox,
            room_agent_delegation_wake_respect_quiet_hours_checkbox,
            room_agent_delegation_exec_provider_dropdown,
            room_agent_delegation_exec_profile_dropdown,
            room_agent_delegation_exec_model_dropdown,
            room_agent_delegation_backend_info,
            room_model_dropdown,
            room_provider_radio,
            room_google_settings_group,
            room_openai_settings_group,
            room_anthropic_settings_group,
            room_claude_subscription_settings_group,
            room_local_settings_group,
            room_claude_subscription_delegation_warning,
            room_api_key_dropdown,
            room_openai_profile_dropdown,
            room_openai_base_url_input,
            room_openai_api_key_input,
            room_openai_model_dropdown,
            room_openai_tool_use_checkbox,
            room_anthropic_model_dropdown,
            room_claude_subscription_model_dropdown,
            room_rotation_dropdown,
            sleep_consolidation_episodic_cb,
            sleep_consolidation_memory_index_cb,
            sleep_consolidation_current_log_cb,
            sleep_consolidation_entity_memory_cb,
            sleep_consolidation_compress_cb,
            sleep_consolidation_extract_questions_cb,
            room_auto_summary_checkbox,
            room_auto_summary_threshold_slider,
            room_project_root_input,
            room_project_exclude_dirs_input,
            room_project_exclude_files_input,
            room_include_knowledge_retrieval_checkbox,
            release_notes_markdown,
            active_working_memory_status,
            working_memory_slot_dropdown,
            working_memory_editor
        ]



        # 数が一致することを確認（デバッグ用）
        # print(f"DEBUG: initial_load_outputs len = {len(initial_load_outputs)}")
        initial_load_output_count = gr.State(len(initial_load_outputs))
        emotion_panel_outputs = [
            emotion_panel["states"], emotion_panel["selector"], emotion_panel["name"],
            emotion_panel["description"], emotion_panel["enabled"], emotion_panel["half_life"],
            emotion_panel["max_age"], emotion_panel["detail"], emotion_panel["save"],
            emotion_panel["status"], emotion_panel["session"],
        ]
        app_lite_update_outputs = [
            app_lite_update_status, app_lite_update_button, app_lite_update_offer,
            app_lite_update_confirmation, app_lite_update_confirmed,
            app_lite_update_group, app_update_accordion,
            app_lite_auth_recovery_group, app_lite_auth_recovery_confirmation,
            app_lite_auth_recovery_confirmed,
        ]
        app_update_host_outputs = [
            app_update_host_status, app_update_host_group, app_update_host_migration_button,
            app_update_host_confirmed, restart_app_button, app_update_accordion,
        ]
        app_browser_runtime_outputs = [
            app_browser_runtime_status, app_browser_runtime_group,
            app_browser_runtime_apply_button,
        ]
        demo.load(
            fn=ui_handlers.handle_initial_chat_load,
            inputs=[current_room_name],
            outputs=initial_fast_load_outputs,
            show_progress="hidden"
        ).then(
            # fastロード直後にstrict readを行い、補助設定の遅延に依存せず
            # UI sessionへ本文hashを渡す。
            fn=ui_handlers.load_notepad,
            inputs=[current_room_name, notepad_editor, room_dropdown],
            outputs=[notepad_editor, notepad_snapshot_state, notepad_status],
            show_progress="hidden",
        ).then(
            # 初期fast出力の設定契約を増やさず、一時状態だけ正本から軽量同期する。
            fn=ui_handlers.get_temp_location_ui_state,
            inputs=[current_room_name],
            outputs=[
                temp_scenery_display,
                saved_locations_dropdown,
                temp_scenery_image_display,
                scenery_mode_tabs,
                temp_location_applied_status,
                temp_location_name_input,
            ],
            show_progress="hidden",
        ).then(
            fn=ui_handlers.handle_load_emotion_panel,
            inputs=[room_dropdown],
            outputs=emotion_panel_outputs,
            show_progress="hidden",
            api_visibility="private",
            concurrency_id="emotion_panel", concurrency_limit=1,
        ).then(
            # 起動時もこのルームのカレンダー個別設定を反映（軽量・保存は初期化グレースで抑止）
            fn=ui_handlers.load_room_calendar_settings,
            inputs=[current_room_name],
            outputs=[room_gcal_inject_cb, room_gcal_reminder_cb, room_gcal_read_mode, room_gcal_read_calendars, room_gcal_write_dropdown],
            show_progress="hidden"
        ).then(
            # 起動時もこのルームの自動レビュー設定を反映（巨大出力は触らず自前の小さな出力で）
            fn=ui_handlers.load_room_review_settings,
            inputs=[current_room_name],
            outputs=[
                room_agent_delegation_review_iterations_number,
                room_agent_delegation_review_provider_dropdown,
                room_agent_delegation_review_profile_dropdown,
                room_agent_delegation_review_model_dropdown,
            ],
            show_progress="hidden"
        ).then(
            fn=ui_handlers.load_room_persona_contract_ui,
            inputs=[current_room_name],
            outputs=[
                room_persona_contract_enabled_checkbox,
                room_persona_contract_persona_name_input,
                room_persona_contract_user_name_input,
                room_persona_contract_preferred_address_input,
                room_persona_contract_forbidden_address_input,
                room_persona_contract_required_terms_input,
                room_persona_contract_forbidden_terms_input,
                room_persona_contract_tone_rules_input,
                room_persona_contract_forbidden_severity_dropdown,
                room_persona_contract_required_severity_dropdown,
                room_persona_contract_address_severity_dropdown,
            ],
            show_progress="hidden"
        ).then(
            fn=ui_handlers.load_room_gemini_explicit_cache_settings,
            inputs=[current_room_name],
            outputs=[
                room_gemini_explicit_cache_enabled_checkbox,
                room_gemini_explicit_cache_ttl_slider,
                room_gemini_explicit_cache_tool_limit_slider,
                room_gemini_explicit_cache_status,
            ],
            show_progress="hidden"
        ).then(
            fn=ui_handlers.load_closet_profile_ui,
            inputs=[current_room_name],
            outputs=[
                closet_enabled_checkbox,
                closet_description_textbox,
                closet_reference_gallery,
                closet_reference_delete_dropdown,
                closet_status_markdown,
            ],
            show_progress="hidden"
        ).then(
            fn=ui_handlers.load_closet_catalog_ui,
            inputs=[current_room_name],
            outputs=[
                closet_catalog_html,
                closet_catalog_dropdown,
                closet_catalog_detail,
                closet_current_note_textbox,
                closet_current_outfit_markdown,
                closet_catalog_status,
            ],
            show_progress="hidden"
        ).then(
            fn=ui_handlers.load_user_closet_room_ui,
            inputs=[current_room_name],
            outputs=[
                user_room_use_common,
                user_room_closet_enabled,
                user_room_closet_description,
                user_room_closet_gallery,
                user_room_closet_delete_ref_dropdown,
                user_room_closet_html,
                user_room_closet_dropdown,
                user_room_closet_detail,
                user_room_current_note,
                user_room_current_outfit,
                user_room_closet_status,
                user_room_closet_save_button,
            ],
            show_progress="hidden"
        ).then(
            # 起動時/リロード時もこのルームのアトリエAPI個別設定(https_only)を保存値から反映
            # （ページリロードで巻き戻るのを防ぐ。gcal個別設定と同じ対策）
            fn=ui_handlers.atelier_app_api_room_updates,
            inputs=[current_room_name],
            outputs=[room_atelier_https_only_checkbox],
            show_progress="hidden"
        ).then(
            # 共通カレンダー設定を保存値から復元（ブラウザのページリロードで巻き戻るのを防ぐ）。
            # .change を持つ gcal_enabled_cb は対象外（freeze対策）。
            fn=ui_handlers.refresh_gcal_settings_ui,
            inputs=None,
            outputs=[
                gcal_status_md, gcal_client_id, gcal_client_secret, gcal_calendar_select,
                gcal_sync_interval, gcal_exclude_keywords, gcal_mask_private_cb, gcal_reminder_sync_cb,
            ],
            show_progress="hidden"
        ).then(
            # ページリロード時も有料キー設定を正本から復元する（軽量ロードは共通設定全体を更新しないため）。
            fn=ui_handlers.load_paid_keys_display,
            inputs=None,
            outputs=[api_key_dropdown, paid_keys_checkbox_group],
            show_progress="hidden"
        ).then(
            # チャットと保存済み設定を先に表示したあと、接続済みLiteの版だけを照合する。
            fn=ui_handlers.handle_lite_update_check,
            inputs=[current_room_name], outputs=app_lite_update_outputs,
            show_progress="hidden", api_visibility="private",
            concurrency_id="lite-update-check", concurrency_limit=1,
        ).then(
            fn=ui_handlers.handle_app_update_host_check,
            inputs=None, outputs=app_update_host_outputs,
            show_progress="hidden", api_visibility="private",
        )
        # 本体の更新照会や管理系一覧は、該当タブ/ボタン操作時だけ実行する。

        start_session_button.click(
            fn=ui_handlers.handle_start_session,
            inputs=[current_room_name, participant_checkbox_group],
            outputs=[active_participants_state, session_status_display]
        )
        end_session_button.click(
            fn=ui_handlers.handle_end_session,
            inputs=[current_room_name, active_participants_state],
            outputs=[active_participants_state, session_status_display, participant_checkbox_group]
        )

        deferred_scenery_state = gr.State(
            value=ui_handlers.create_deferred_scenery_state(),
            delete_callback=ui_handlers.close_deferred_scenery_state,
        )
        deferred_scenery_timer = gr.Timer(1.0, active=False)
        deferred_scenery_timer.tick(
            fn=ui_handlers.handle_deferred_scenery_poll,
            inputs=[room_dropdown, current_room_name, deferred_scenery_state],
            outputs=[current_scenery_display, scenery_image_display, style_injector, deferred_scenery_timer],
            queue=False, show_progress="hidden", api_visibility="private",
        )
        room_dropdown.input(
            fn=ui_handlers.handle_cancel_deferred_scenery,
            inputs=[deferred_scenery_state], outputs=[deferred_scenery_timer],
            queue=False, show_progress="hidden", api_visibility="private",
        )
        stop_button.click(
            fn=ui_handlers.handle_cancel_deferred_scenery,
            inputs=[deferred_scenery_state], outputs=[deferred_scenery_timer],
            queue=False, show_progress="hidden", api_visibility="private",
        )
        refresh_scenery_button.click(
            fn=ui_handlers.handle_cancel_deferred_scenery,
            inputs=[deferred_scenery_state], outputs=[deferred_scenery_timer],
            queue=False, show_progress="hidden", api_visibility="private",
        )

        chat_inputs = [
            chat_input_multimodal,
            room_dropdown, # [Fix] StateではなくUIコンポーネントの値を直接使用して混線を防止
            current_api_key_name_state,
            api_history_limit_state,
            debug_mode_checkbox,
            debug_console_state,
            active_participants_state,
            group_hide_thoughts_checkbox,  # グループ会話 思考ログ非表示
            active_attachments_state,
            model_dropdown,
            enable_typewriter_effect_checkbox,
            streaming_speed_slider,
            current_scenery_display,
            screenshot_mode_checkbox,
            redaction_rules_state,
            enable_supervisor_cb, # [v18] Supervisorモード
            group_supervisor_rounds_number,
            translation_cache_state, # [v22] 翻訳不整合対策
            deferred_scenery_state,
        ]

        rerun_inputs = [
            selected_message_state,
            current_room_name,
            current_api_key_name_state,
            api_history_limit_state,
            debug_mode_checkbox,
            debug_console_state,
            active_participants_state,
            group_hide_thoughts_checkbox,  # グループ会話 思考ログ非表示
            active_attachments_state,
            model_dropdown,
            enable_typewriter_effect_checkbox,
            streaming_speed_slider,
            current_scenery_display,
            screenshot_mode_checkbox,
            redaction_rules_state,
            enable_supervisor_cb, # [v18] Supervisorモード
            group_supervisor_rounds_number,
            translation_cache_state, # [v22] 翻訳不整合対策
            selected_message_index_state,
            deferred_scenery_state,
        ]

        # 新規送信と再生成で、UI更新の対象（outputs）を完全に一致させる
        unified_streaming_outputs = [
            chatbot_display, current_log_map_state, chat_input_multimodal,
            token_count_display,
            location_dropdown,
            current_scenery_display,
            alarm_dataframe_original_data, alarm_dataframe, scenery_image_display,
            debug_console_state, debug_console_output,
            stop_button, chat_reload_button,
            action_button_group,
            profile_image_display, # [v19] Added for Thinking Animation
            style_injector, # [v21] Sync Background
            translation_cache_state # [v22] 翻訳キャッシュ追加
        ]

        rerun_event = rerun_button.click(
            fn=lambda: gr.update(active=False),
            outputs=[auto_idle_timer]
        ).then(
            fn=ui_handlers.handle_rerun_button_click,
            inputs=rerun_inputs,
            outputs=unified_streaming_outputs
        ).then(
            fn=ui_handlers.handle_after_chat_timers,
            inputs=[deferred_scenery_state],
            outputs=[auto_idle_timer, deferred_scenery_timer],
        )

        # 【v5: 堅牢化】ルーム変更イベントを2段階に分離
        # 1. まず、選択されたルーム名をconfig.jsonに即時保存するだけの小さな処理を実行
        room_dropdown.input(
            fn=lambda: (
                True,
                gr.update(value="ルームを切り替え中です...", visible=True)
            ),
            outputs=[is_switching_room, room_transition_status],
            show_progress="hidden"
        ).then(
            fn=ui_handlers.handle_save_last_room, # <<< lambdaから専用ハンドラに変更
            inputs=[room_dropdown],
            outputs=None,
            show_progress="hidden"
        ).then(
            fn=ui_handlers.handle_refresh_background_css,
            inputs=[room_dropdown],
            outputs=[style_injector],
            show_progress="hidden"
        ).then(
            fn=ui_handlers.handle_room_change_chat_fast,
            inputs=[room_dropdown, api_key_dropdown],
            outputs=[
                current_room_name,
                chatbot_display,
                current_log_map_state,
                chat_input_multimodal,
                token_count_display,
                room_transition_status
            ],
            show_progress="hidden"
        # 2. その後(.then)、UI全体を更新する重い処理を実行
        ).then(
            fn=ui_handlers.handle_room_change_for_all_tabs_preserve_chat,
            inputs=[room_dropdown, api_key_dropdown, full_refresh_output_count],
            outputs=unified_full_room_refresh_outputs,
            show_progress="hidden"
        # 3. 補助設定を1イベントで同期し、直列キュー往復を抑える。
        ).then(
            fn=ui_handlers.load_room_switch_supplemental_ui,
            inputs=[room_dropdown],
            outputs=[
                avatar_mode_radio,
                room_gcal_inject_cb,
                room_gcal_reminder_cb,
                room_gcal_read_mode,
                room_gcal_read_calendars,
                room_gcal_write_dropdown,
                room_agent_delegation_review_iterations_number,
                room_agent_delegation_review_provider_dropdown,
                room_agent_delegation_review_profile_dropdown,
                room_agent_delegation_review_model_dropdown,
                room_persona_contract_enabled_checkbox,
                room_persona_contract_persona_name_input,
                room_persona_contract_user_name_input,
                room_persona_contract_preferred_address_input,
                room_persona_contract_forbidden_address_input,
                room_persona_contract_required_terms_input,
                room_persona_contract_forbidden_terms_input,
                room_persona_contract_tone_rules_input,
                room_persona_contract_forbidden_severity_dropdown,
                room_persona_contract_required_severity_dropdown,
                room_persona_contract_address_severity_dropdown,
                room_gemini_explicit_cache_enabled_checkbox,
                room_gemini_explicit_cache_ttl_slider,
                room_gemini_explicit_cache_tool_limit_slider,
                room_gemini_explicit_cache_status,
                closet_enabled_checkbox,
                closet_description_textbox,
                closet_reference_gallery,
                closet_reference_delete_dropdown,
                closet_status_markdown,
                closet_catalog_html,
                closet_catalog_dropdown,
                closet_catalog_detail,
                closet_current_note_textbox,
                closet_current_outfit_markdown,
                closet_catalog_status,
                user_room_use_common,
                user_room_closet_enabled,
                user_room_closet_description,
                user_room_closet_gallery,
                user_room_closet_delete_ref_dropdown,
                user_room_closet_html,
                user_room_closet_dropdown,
                user_room_closet_detail,
                user_room_current_note,
                user_room_current_outfit,
                user_room_closet_status,
                user_room_closet_save_button,
                atelier_delegation_readiness,
                prepare_atelier_delegation_button,
            ],
            show_progress="hidden"
        ).then(
            fn=lambda: (
                False,
                gr.update(value="", visible=False)
            ),
            outputs=[is_switching_room, room_transition_status],
            show_progress="hidden"
        ).then(
            fn=ui_handlers.sync_notepad_snapshot,
            inputs=[current_room_name, notepad_editor, room_dropdown],
            outputs=[notepad_snapshot_state, notepad_status],
            show_progress="hidden",
        )

        chat_reload_button.click(
            fn=ui_handlers.reload_chat_log,
            inputs=[current_room_name, api_history_limit_state, room_add_timestamp_checkbox, room_display_thoughts_checkbox, screenshot_mode_checkbox, redaction_rules_state],
            outputs=[chatbot_display, current_log_map_state]
        ).then(
            fn=ui_handlers.load_user_memo,
            inputs=[current_room_name],
            outputs=[user_memo_textbox]
        ).then(
            # 高速再読込でも別端末からの一時的現在地変更を正本から反映する。
            fn=ui_handlers.get_temp_location_ui_state,
            inputs=[current_room_name],
            outputs=[
                temp_scenery_display,
                saved_locations_dropdown,
                temp_scenery_image_display,
                scenery_mode_tabs,
                temp_location_applied_status,
                temp_location_name_input,
            ],
            show_progress="hidden",
        )

        # --- 日記アーカイブ機能のイベント接続 ---

        # 「記憶をアーカイブする」アコーディオンが開かれた時に、日付ドロップダウンを更新
        memory_archive_accordion.expand(
            fn=ui_handlers.handle_archive_memory_tab_select,
            inputs=[current_room_name],
            outputs=[archive_date_dropdown]
        )

        # アーカイブ実行ボタンがクリックされたら、JavaScriptで確認ダイアログを表示し、
        # 結果を非表示のTextbox `archive_confirm_state` に書き込む
        archive_memory_button.click(
            fn=None,
            inputs=None,
            outputs=[archive_confirm_state],
            js="() => confirm('本当によろしいですか？ この操作はmemory_main.txtを直接変更します。')"
        )

        # 非表示Textboxの値が変更されたら（＝ユーザーがダイアログを操作したら）、
        # バックエンドの処理を実行する
        archive_confirm_state.change(
            fn=ui_handlers.handle_archive_memory_click,
            inputs=[archive_confirm_state, current_room_name, api_key_dropdown, archive_date_dropdown],
            outputs=[memory_txt_editor, archive_date_dropdown]
        )
        chatbot_display.select(
            fn=ui_handlers.handle_chatbot_selection,
            inputs=[current_room_name, api_history_limit_state, current_log_map_state, translation_cache_state, show_translation_state, selected_message_index_state],
            outputs=[selected_message_state, action_button_group, play_audio_button, translate_thought_button, selected_message_index_state],
            show_progress=False
        )

        translate_thought_button.click(
            fn=ui_handlers.handle_translate_thought,
            inputs=[
                selected_message_index_state, current_room_name, api_history_limit_state,
                room_add_timestamp_checkbox, screenshot_mode_checkbox, redaction_rules_state,
                room_display_thoughts_checkbox, translation_cache_state, show_translation_state,
                current_log_map_state
            ],
            outputs=[chatbot_display, current_log_map_state, translation_cache_state, show_translation_state, translate_thought_button]
        )
        chatbot_display.edit(
            fn=ui_handlers.handle_chatbot_edit,
            inputs=[
                chatbot_display,
                current_room_name,
                api_history_limit_state,
                current_log_map_state,
                room_add_timestamp_checkbox,
                room_display_thoughts_checkbox,
                translation_cache_state,
                show_translation_state
            ],
            outputs=[chatbot_display, current_log_map_state, translation_cache_state],
            show_progress="hidden"
        )

        delete_selection_button.click(
            fn=None,
            inputs=None,
            outputs=[message_delete_confirmed_state],
            js="() => confirm('本当にこのメッセージを削除しますか？この操作は元に戻せません。')"
        )
        message_delete_confirmed_state.change(
            fn=ui_handlers.handle_delete_button_click,
            inputs=[
                message_delete_confirmed_state,
                selected_message_state,
                current_room_name,
                api_history_limit_state,
                room_add_timestamp_checkbox,
                screenshot_mode_checkbox,
                redaction_rules_state,
                room_display_thoughts_checkbox,
                selected_message_index_state,
                translation_cache_state
            ],
            outputs=[chatbot_display, current_log_map_state, selected_message_state, action_button_group, message_delete_confirmed_state, selected_message_index_state, translation_cache_state]
        )

        room_api_history_limit_dropdown.change(
            fn=ui_handlers.update_api_history_limit_state_and_reload_chat,
            inputs=[
                room_api_history_limit_dropdown,
                current_room_name,
                room_add_timestamp_checkbox,
                room_display_thoughts_checkbox,
                screenshot_mode_checkbox,
                redaction_rules_state,
                is_switching_room
            ],
            outputs=[api_history_limit_state, chatbot_display, current_log_map_state],
            show_progress="hidden"
        )

        create_room_button.click(
            fn=ui_handlers.handle_create_room,
            inputs=[new_room_name, new_user_display_name, new_agent_display_name, new_room_description, initial_system_prompt],
            outputs=[
                room_dropdown,             # メインルーム選択
                manage_room_selector,      # 管理タブ
                alarm_room_dropdown,       # アラーム
                timer_room_dropdown,       # タイマー
                new_room_name,
                new_user_display_name,
                new_agent_display_name,
                new_room_description,
                initial_system_prompt
            ]
        )

        # 既存のイベントハンドラのoutputsを再利用しやすいように変数に格納
        manage_room_select_outputs = [
            manage_room_details,
            manage_room_name,
            manage_user_display_name,
            manage_agent_display_name,
            manage_room_description,
            manage_folder_name_display
        ]

        # 既存のイベント
        manage_room_selector.change(
            fn=ui_handlers.handle_manage_room_select,
            inputs=[manage_room_selector],
            outputs=manage_room_select_outputs
        )

        # Gradio 6ではアコーディオン開閉時の自動ロードが積み重なると固まりやすい。
        # 管理情報はルーム選択時だけ読み込む。

        save_room_config_button.click(
            fn=ui_handlers.handle_save_room_config,
            inputs=[
                manage_folder_name_display,
                manage_room_name,
                manage_user_display_name,
                manage_agent_display_name,
                manage_room_description
            ],
            outputs=[room_dropdown, manage_room_selector]
        )

        delete_room_button.click(
            fn=None,
            inputs=None,
            outputs=[room_delete_confirmed_state],
            js="() => confirm('本当にこのルームを削除しますか？この操作は取り消せません。')"
        )
        room_delete_confirmed_state.change(
            fn=ui_handlers.handle_delete_room,
            inputs=[room_delete_confirmed_state, manage_folder_name_display, api_key_dropdown, current_room_name, full_refresh_output_count],
            outputs=unified_full_room_refresh_outputs
        ).then(
            fn=ui_handlers.sync_notepad_snapshot,
            inputs=[current_room_name, notepad_editor, room_dropdown],
            outputs=[notepad_snapshot_state, notepad_status],
            show_progress="hidden",
        )

        # --- Screenshot Helper Event Handlers ---
        redaction_rules_df.select(
            fn=ui_handlers.handle_redaction_rule_select,
            inputs=[redaction_rules_df],
            outputs=[selected_redaction_rule_state, redaction_find_textbox, redaction_replace_textbox, redaction_color_picker]
        )
        redaction_color_picker.change(
            fn=lambda color: color,
            inputs=[redaction_color_picker],
            outputs=[redaction_rule_color_state]
        )
        add_rule_button.click(
            fn=ui_handlers.handle_add_or_update_redaction_rule,
            inputs=[redaction_rules_state, selected_redaction_rule_state, redaction_find_textbox, redaction_replace_textbox, redaction_rule_color_state],
            outputs=[redaction_rules_df, redaction_rules_state, selected_redaction_rule_state, redaction_find_textbox, redaction_replace_textbox, redaction_color_picker]
        ).then(
            # メインチャットの更新（reload_chat_log を強制的に呼ぶ必要があるが、現状のロジックでは自動更新されない仕様の可能性がある）
            # ここではプレビューの更新のみを追加する（要望範囲）
            fn=ui_handlers.handle_update_log_preview,
            inputs=[
                current_room_name,
                chat_log_month_dropdown,
                room_add_timestamp_checkbox,
                room_display_thoughts_checkbox,
                screenshot_mode_checkbox,
                redaction_rules_state
            ],
            outputs=[chat_log_preview_chatbot]
        )
        clear_rule_form_button.click(
            fn=lambda: (None, "", "", "#62827e", "#62827e"),
            outputs=[selected_redaction_rule_state, redaction_find_textbox, redaction_replace_textbox, redaction_color_picker, redaction_rule_color_state]
        )
        delete_rule_button.click(
            fn=ui_handlers.handle_delete_redaction_rule,
            inputs=[redaction_rules_state, selected_redaction_rule_state],
            outputs=[redaction_rules_df, redaction_rules_state, selected_redaction_rule_state, redaction_find_textbox, redaction_replace_textbox, redaction_color_picker]
        ).then(
            fn=ui_handlers.handle_update_log_preview,
            inputs=[
                current_room_name,
                chat_log_month_dropdown,
                room_add_timestamp_checkbox,
                room_display_thoughts_checkbox,
                screenshot_mode_checkbox,
                redaction_rules_state
            ],
            outputs=[chat_log_preview_chatbot]
        )
        screenshot_mode_checkbox.change(
            fn=ui_handlers.reload_chat_log,
            inputs=[current_room_name, api_history_limit_state, room_add_timestamp_checkbox, room_display_thoughts_checkbox, screenshot_mode_checkbox, redaction_rules_state],
            outputs=[chatbot_display, current_log_map_state]
        ).then(
            fn=ui_handlers.handle_update_log_preview,
            inputs=[
                current_room_name,
                chat_log_month_dropdown,
                room_add_timestamp_checkbox,
                room_display_thoughts_checkbox,
                screenshot_mode_checkbox,
                redaction_rules_state
            ],
            outputs=[chat_log_preview_chatbot]
        )

        correct_punctuation_button.click(
            fn=None,
            inputs=None,
            outputs=[correction_confirmed_state],
            # 確認ダイアログを表示するJavaScript
            js="() => confirm('選択した行以降のAI応答の読点を修正します。\\nこの操作はログファイルを直接変更し、元に戻せません。\\n（処理前にバックアップが作成されます）\\n\\n本当によろしいですか？')"
        )

        correction_confirmed_state.change(
            fn=ui_handlers.handle_log_punctuation_correction,
            inputs=[correction_confirmed_state, selected_message_state, current_room_name, current_api_key_name_state, api_history_limit_state, room_add_timestamp_checkbox],
            outputs=[chatbot_display, current_log_map_state, correct_punctuation_button, selected_message_state, action_button_group, correction_confirmed_state]
        )
        gen_settings_inputs = [
            room_temperature_slider, room_top_p_slider,
            room_safety_harassment_dropdown, room_safety_hate_speech_dropdown,
            room_safety_sexually_explicit_dropdown, room_safety_dangerous_content_dropdown
        ]
        # 個別設定の即時保存対応。
        # Gradio 6移行後のPC/スマホ併用で古いUI値が他項目を巻き戻さないよう、
        # 全項目一括保存ではなく、変更されたキーだけを差分保存する。
        def _bind_room_delta(component, field):
            component.input(
                fn=lambda room, value, switching, f=field: ui_handlers.handle_save_room_setting_delta(room, f, value, switching),
                inputs=[current_room_name, component, is_switching_room],
                outputs=[room_settings_save_status],
                show_progress="hidden",
                queue=False
            )

        def _bind_room_nested(component, parent_key, child_key, label, value_type="raw"):
            component.input(
                fn=lambda room, value, switching, p=parent_key, c=child_key, l=label, t=value_type: ui_handlers.handle_save_room_nested_setting_delta(room, p, c, value, l, t, switching),
                inputs=[current_room_name, component, is_switching_room],
                outputs=[room_settings_save_status],
                show_progress="hidden",
                queue=False
            )

        # 個別AI設定（モデル/キー/ローテーション）は、保存時に provider も相乗りさせて
        # 「モデルだけ保存され provider 欠落→個別モデルが無視される」不整合を防ぐ。
        def _bind_room_ai_field_delta(component, field):
            component.input(
                fn=lambda room, value, provider_value, switching, f=field: ui_handlers.handle_save_room_ai_field_delta(room, f, value, provider_value, switching),
                inputs=[current_room_name, component, room_provider_radio, is_switching_room],
                outputs=[room_settings_save_status],
                show_progress="hidden",
                queue=False
            )

        def _bind_room_gemini_explicit_cache(component, child_key, label, value_type="raw"):
            component.input(
                fn=lambda room, value, switching, c=child_key, l=label, t=value_type: ui_handlers.handle_save_room_gemini_explicit_cache_setting_delta(room, c, value, l, t, switching),
                inputs=[current_room_name, component, is_switching_room],
                outputs=[room_settings_save_status, room_gemini_explicit_cache_status, token_count_display],
                show_progress="hidden",
                queue=False
            )

        closet_save_button.click(
            fn=ui_handlers.handle_save_closet_profile,
            inputs=[current_room_name, closet_enabled_checkbox, closet_description_textbox],
            outputs=[closet_reference_gallery, closet_reference_delete_dropdown, closet_status_markdown],
            show_progress="hidden",
        )
        closet_image_upload_button.upload(
            fn=ui_handlers.handle_add_closet_reference_image,
            inputs=[closet_image_upload_button, current_room_name],
            outputs=[closet_reference_gallery, closet_reference_delete_dropdown, closet_status_markdown],
            show_progress="hidden",
        )
        closet_reference_delete_button.click(
            fn=ui_handlers.handle_remove_closet_reference_image,
            inputs=[current_room_name, closet_reference_delete_dropdown],
            outputs=[closet_reference_gallery, closet_reference_delete_dropdown, closet_status_markdown],
            show_progress="hidden",
        )

        for component, field in [
            (room_tts_provider_dropdown, "tts_provider"),
            (room_tts_profile_dropdown, "tts_profile_name"),
            (room_tts_model_dropdown, "tts_model"),
            (room_voice_dropdown, "tts_voice"),
            (room_voice_style_prompt_textbox, "voice_style_prompt"),
            (room_voice_speed_slider, "tts_voice_speed"),
            (room_voice_pitch_slider, "tts_voice_pitch"),
            (room_voice_intonation_slider, "tts_voice_intonation"),
            (room_voice_volume_slider, "tts_voice_volume"),
            (room_temperature_slider, "temperature"),
            (room_top_p_slider, "top_p"),
            (room_safety_harassment_dropdown, "safety_block_threshold_harassment"),
            (room_safety_hate_speech_dropdown, "safety_block_threshold_hate_speech"),
            (room_safety_sexually_explicit_dropdown, "safety_block_threshold_sexually_explicit"),
            (room_safety_dangerous_content_dropdown, "safety_block_threshold_dangerous_content"),
            (enable_typewriter_effect_checkbox, "enable_typewriter_effect"),
            (streaming_speed_slider, "streaming_speed"),
            (room_display_thoughts_checkbox, "display_thoughts"),
            (room_send_thoughts_checkbox, "send_thoughts"),
            (room_enable_retrieval_checkbox, "enable_auto_retrieval"),
            (room_include_knowledge_retrieval_checkbox, "include_knowledge_in_auto_retrieval"),
            (room_add_timestamp_checkbox, "add_timestamp"),
            (room_send_current_time_checkbox, "send_current_time"),
            (room_send_notepad_checkbox, "send_notepad"),
            (room_use_common_prompt_checkbox, "use_common_prompt"),
            (room_send_core_memory_checkbox, "send_core_memory"),
            (room_send_scenery_checkbox, "send_scenery"),
            (room_scenery_send_mode_dropdown, "scenery_send_mode"),
            (enable_scenery_system_checkbox, "enable_scenery_system"),
            (auto_memory_enabled_checkbox, "auto_memory_enabled"),
            (room_enable_self_awareness_checkbox, "enable_self_awareness"),
            (room_api_history_limit_dropdown, "api_history_limit"),
            (room_thinking_level_dropdown, "thinking_level"),
            (room_episode_memory_days_dropdown, "episode_memory_lookback_days"),
            (room_auto_summary_checkbox, "auto_summary_enabled"),
            (room_auto_summary_threshold_slider, "auto_summary_threshold"),
        ]:
            _bind_room_delta(component, field)

        # モデル/キー/ローテーションは provider 相乗り保存にする（不整合防止）
        for component, field in [
            (room_model_dropdown, "model_name"),
            (room_api_key_dropdown, "api_key_name"),
            (room_rotation_dropdown, "enable_api_key_rotation"),
        ]:
            _bind_room_ai_field_delta(component, field)

        _bind_room_gemini_explicit_cache(room_gemini_explicit_cache_enabled_checkbox, "enabled", "Gemini Explicitキャッシュ", "bool")
        _bind_room_gemini_explicit_cache(room_gemini_explicit_cache_ttl_slider, "ttl_minutes", "Gemini ExplicitキャッシュTTL", "int")
        _bind_room_gemini_explicit_cache(room_gemini_explicit_cache_tool_limit_slider, "tool_limit", "Gemini Explicitキャッシュツール上限", "int")
        room_gemini_explicit_cache_pause_button.click(
            fn=ui_handlers.handle_pause_room_gemini_explicit_cache,
            inputs=[current_room_name, is_switching_room],
            outputs=[
                room_settings_save_status,
                room_gemini_explicit_cache_enabled_checkbox,
                room_gemini_explicit_cache_status,
                token_count_display,
            ],
            show_progress="hidden",
            queue=False,
        )

        for component, child_key, label, value_type in [
            (room_enable_autonomous_checkbox, "enabled", "自律行動モード", "bool"),
            (room_autonomous_inactivity_slider, "inactivity_minutes", "無操作判定時間", "int"),
            (room_allow_schedule_tool_checkbox, "allow_schedule_tool", "次行動予約", "bool"),
            (room_schedule_cooldown_slider, "schedule_cooldown_minutes", "自律行動クールダウン", "int"),
            (room_autonomous_guidelines_textbox, "autonomous_guidelines", "自律行動の指針", "str"),
            (room_quiet_hours_start, "quiet_hours_start", "通知禁止時間帯", "raw"),
            (room_quiet_hours_end, "quiet_hours_end", "通知禁止時間帯", "raw"),
        ]:
            _bind_room_nested(component, "autonomous_settings", child_key, label, value_type)

        room_autonomous_inactivity_preset.input(
            fn=lambda room, value, switching: (
                gr.update(value=value),
                ui_handlers.handle_save_room_nested_setting_delta(
                    room,
                    "autonomous_settings",
                    "inactivity_minutes",
                    value,
                    "無操作判定時間",
                    "int",
                    switching,
                ),
            ) if value is not None else (gr.update(), gr.update()),
            inputs=[current_room_name, room_autonomous_inactivity_preset, is_switching_room],
            outputs=[room_autonomous_inactivity_slider, room_settings_save_status],
            show_progress="hidden",
            queue=False,
        )

        for component, child_key, label in [
            (sleep_consolidation_episodic_cb, "update_episodic_memory", "睡眠時記憶整理"),
            (sleep_consolidation_memory_index_cb, "update_memory_index", "睡眠時記憶整理"),
            (sleep_consolidation_current_log_cb, "update_current_log_index", "睡眠時記憶整理"),
            (sleep_consolidation_entity_memory_cb, "update_entity_memory", "睡眠時記憶整理"),
            (sleep_consolidation_compress_cb, "compress_old_episodes", "睡眠時記憶整理"),
            (sleep_consolidation_extract_questions_cb, "extract_open_questions", "睡眠時記憶整理"),
        ]:
            _bind_room_nested(component, "sleep_consolidation", child_key, label, "bool")

        for component, child_key, label, value_type in [
            (room_openai_profile_dropdown, "profile", "OpenAI互換プロファイル", "str"),
            (room_openai_base_url_input, "base_url", "OpenAI互換 Base URL", "str"),
            (room_openai_api_key_input, "api_key", "OpenAI互換 API Key", "str"),
            (room_openai_model_dropdown, "model", "OpenAI互換モデル", "str"),
            (room_openai_tool_use_checkbox, "tool_use_enabled", "ツール使用", "bool"),
        ]:
            _bind_room_nested(component, "openai_settings", child_key, label, value_type)

        _bind_room_nested(room_anthropic_model_dropdown, "anthropic_settings", "model", "Anthropicモデル", "str")
        _bind_room_nested(room_claude_subscription_model_dropdown, "claude_subscription_settings", "model", "Claudeサブスクモデル", "str")
        _bind_room_nested(room_project_root_input, "project_explorer", "root_path", "プロジェクトルート", "str")
        _bind_room_nested(room_project_exclude_dirs_input, "project_explorer", "exclude_dirs", "除外ディレクトリ", "csv_list")
        _bind_room_nested(room_project_exclude_files_input, "project_explorer", "exclude_files", "除外ファイル", "csv_list")

        # カレンダー個別設定（このルーム）の差分保存
        _bind_room_nested(room_gcal_inject_cb, "google_calendar", "inject_context", "予定サマリーの注入", "bool")
        _bind_room_nested(room_gcal_reminder_cb, "google_calendar", "reminder_enabled", "カレンダーのリマインダー", "bool")
        room_gcal_read_mode.input(
            fn=ui_handlers.handle_save_room_calendar_read_mode,
            inputs=[current_room_name, room_gcal_read_mode, room_gcal_read_calendars, is_switching_room],
            outputs=[room_settings_save_status, room_gcal_read_calendars],
            show_progress="hidden",
            queue=False,
        )
        _bind_room_nested(room_gcal_read_calendars, "google_calendar", "visible_calendars", "読み取り対象カレンダー", "raw")
        _bind_room_nested(room_gcal_write_dropdown, "google_calendar", "persona_write_calendar_id", "書き込み先カレンダー", "str")
        _bind_room_nested(room_atelier_https_only_checkbox, "atelier_app_api", "https_only", "アトリエ配信HTTPS限定", "bool")

        current_room_name.change(
            fn=ui_handlers.atelier_app_api_room_updates,
            inputs=[current_room_name],
            outputs=[room_atelier_https_only_checkbox],
            show_progress="hidden",
            queue=False
        )

        current_room_name.change(
            fn=ui_handlers.refresh_atelier_app_grants,
            inputs=[current_room_name],
            outputs=[
                atelier_app_pending_grants_df,
                atelier_app_active_grants_df,
                atelier_app_pending_selection_state,
                atelier_app_active_grant_selection_state,
                atelier_app_grants_status,
                atelier_app_grant_warning,
            ],
            show_progress="hidden",
            queue=False
        )

        current_room_name.change(
            fn=ui_handlers.atelier_file_room_change_hint,
            inputs=[current_room_name],
            outputs=[atelier_file_intro],
            show_progress="hidden",
            queue=False
        )

        preview_event = room_preview_voice_button.click(
            fn=ui_handlers.handle_voice_preview,
            inputs=[
                current_room_name, room_tts_provider_dropdown, room_tts_model_dropdown,
                room_voice_dropdown, room_voice_style_prompt_textbox, room_preview_text_textbox,
                api_key_dropdown,
                room_voice_speed_slider, room_voice_pitch_slider, room_voice_intonation_slider, room_voice_volume_slider,
                room_tts_profile_dropdown
            ],
            outputs=[audio_player, play_audio_button, room_preview_voice_button]
        )
        preview_event.failure(
            fn=ui_handlers._reset_preview_on_failure,
            inputs=None,
            outputs=[audio_player, play_audio_button, room_preview_voice_button]
        )

        room_tts_provider_dropdown.input(
            fn=ui_handlers.handle_tts_provider_change,
            inputs=[room_tts_provider_dropdown, current_room_name],
            outputs=[
                room_tts_model_dropdown,
                room_voice_dropdown,
                room_voice_style_prompt_textbox,
                room_voice_speed_slider,
                room_voice_pitch_slider,
                room_voice_intonation_slider,
                room_voice_volume_slider,
                room_tts_profile_dropdown
            ],
            show_progress="hidden",
            queue=False
        )

        room_tts_profile_dropdown.input(
            fn=ui_handlers.handle_tts_profile_change,
            inputs=[room_tts_profile_dropdown, current_room_name],
            outputs=[
                room_tts_model_dropdown,
                room_voice_dropdown,
                room_voice_style_prompt_textbox,
            ],
            show_progress="hidden",
            queue=False
        )

        room_tts_model_dropdown.input(
            fn=ui_handlers.handle_tts_model_change_for_voice_choices,
            inputs=[current_room_name, room_tts_provider_dropdown, room_tts_profile_dropdown, room_tts_model_dropdown],
            outputs=[room_voice_dropdown],
            show_progress="hidden",
            queue=False
        )

        room_fetch_tts_models_button.click(
            fn=ui_handlers.handle_fetch_openai_compatible_tts_models,
            inputs=[current_room_name, room_tts_provider_dropdown, room_tts_profile_dropdown],
            outputs=[room_tts_model_dropdown, room_voice_dropdown],
            show_progress="full",
            queue=True
        )

        room_refresh_speakers_button.click(
            fn=ui_handlers.handle_refresh_speakers,
            inputs=[current_room_name, room_tts_provider_dropdown, room_tts_model_dropdown],
            outputs=[room_voice_dropdown]
        )

        # --- [Phase 3] 個別プロバイダ切り替えイベント ---
        # --- [Phase 3] Anthropic用モデルリスト取得イベント ---
        room_fetch_anthropic_models_button.click(
            fn=ui_handlers.handle_fetch_anthropic_models,
            inputs=[anthropic_api_key_input],
            outputs=[room_anthropic_model_dropdown]
        )

        room_fetch_claude_subscription_models_button.click(
            fn=ui_handlers.handle_fetch_claude_subscription_models,
            inputs=[claude_subscription_oauth_token_input, room_claude_subscription_model_dropdown],
            outputs=[room_claude_subscription_model_dropdown, room_claude_subscription_status]
        )

        # --- [Phase 3] 個別プロファイル選択時の自動入力イベント ---
        def _load_room_openai_profile(profile_name):
            """プロファイル選択時に共通設定から設定を読み込んで自動入力"""
            if not profile_name:
                return "", "", gr.update(choices=[], value=None)
            settings_list = config_manager.get_openai_settings_list()
            target = next((s for s in settings_list if s["name"] == profile_name), None)
            if not target:
                return "", "", gr.update(choices=[], value=None)
            available_models = target.get("available_models", [])
            default_model = target.get("default_model", "")
            return (
                target.get("base_url", ""),
                target.get("api_key", ""),
                gr.update(choices=available_models, value=default_model)
            )

        room_openai_profile_dropdown.input(
            fn=_load_room_openai_profile,
            inputs=[room_openai_profile_dropdown],
            outputs=[room_openai_base_url_input, room_openai_api_key_input, room_openai_model_dropdown]
        )

        # [v25] Theme & Display Handlers
        theme_preview_inputs = [
            room_theme_enabled_checkbox,  # 個別テーマのオンオフ
            font_size_slider, line_height_slider, chat_style_radio,
            # 基本配色
            theme_primary_picker, theme_secondary_picker, theme_background_picker, theme_text_picker, theme_accent_soft_picker,
            # 詳細設定
            theme_input_bg_picker, theme_input_border_picker, theme_code_bg_picker, theme_subdued_text_picker,
            theme_button_bg_picker, theme_button_hover_picker, theme_stop_button_bg_picker, theme_stop_button_hover_picker,
            theme_checkbox_off_picker, theme_table_bg_picker, theme_radio_label_picker, theme_dropdown_list_bg_picker,
            theme_ui_opacity_slider,
            # 背景画像設定
            theme_bg_image_picker, theme_bg_opacity_slider, theme_bg_blur_slider,
            theme_bg_size_dropdown, theme_bg_position_dropdown, theme_bg_repeat_dropdown,
            theme_bg_custom_width, theme_bg_radius_slider, theme_bg_mask_blur_slider,
            theme_bg_overlay_checkbox,
            theme_bg_src_mode,
            # Sync設定 (追加)
            theme_bg_sync_opacity_slider, theme_bg_sync_blur_slider,
            theme_bg_sync_size_dropdown, theme_bg_sync_position_dropdown, theme_bg_sync_repeat_dropdown,
            theme_bg_sync_custom_width, theme_bg_sync_radius_slider, theme_bg_sync_mask_blur_slider,
            theme_bg_sync_overlay_checkbox
        ]

        for comp in theme_preview_inputs:
            comp.input(
                fn=ui_handlers.handle_theme_preview,
                inputs=[current_room_name] + theme_preview_inputs + [is_switching_room],
                outputs=[style_injector],
                show_progress="hidden",
                queue=False
            )

        save_room_theme_button.click(
            fn=lambda *args: ui_handlers.handle_save_theme_settings(*args, force_notify=True),
            inputs=[room_dropdown] + theme_preview_inputs,
            outputs=None
        )

        # ▼▼▼【ここからが新しいイベント定義です】▼▼▼
        # 思考表示チェックボックスの変更イベント
        room_display_thoughts_checkbox.input(
            fn=lambda is_checked: gr.update(interactive=is_checked) if is_checked else gr.update(interactive=False, value=False),
            inputs=[room_display_thoughts_checkbox],
            outputs=[room_send_thoughts_checkbox]
        )

        # 自動要約設定のイベント
        room_auto_summary_checkbox.change(
            fn=lambda is_checked: gr.update(visible=is_checked),
            inputs=[room_auto_summary_checkbox],
            outputs=[room_auto_summary_threshold_slider]
        )

        # --- [新規] アイテムシステム拡張のイベント接続 ---
        # 1. 所持品操作
        place_item_button.click(
            fn=ui_handlers.handle_place_item_button_click,
            inputs=[current_room_name, location_dropdown, food_use_item_dropdown, item_operation_amount, placed_at_furniture],
            outputs=[food_use_status, unified_inventory_df, food_use_item_dropdown, location_item_dropdown, placed_at_furniture]
        ).then(
            fn=lambda r, i: ui_handlers.handle_get_item_details(r, i, is_location=False),
            inputs=[current_room_name, food_use_item_dropdown],
            outputs=[item_details_markdown, food_use_item_image_preview]
        ).then(
            fn=lambda r, i: ui_handlers.handle_get_item_details(r, i, is_location=True),
            inputs=[current_room_name, location_item_dropdown],
            outputs=[location_item_details_markdown, location_item_image_preview]
        )

        # 2. 場所アイテム操作
        refresh_location_items_button.click(
            fn=ui_handlers.handle_refresh_location_items,
            inputs=[current_room_name, location_dropdown],
            outputs=[location_item_dropdown]
        ).then(
            fn=lambda r, i: ui_handlers.handle_get_item_details(r, i, is_location=True),
            inputs=[current_room_name, location_item_dropdown],
            outputs=[location_item_details_markdown, location_item_image_preview]
        )

        pickup_item_button.click(
            fn=ui_handlers.handle_pickup_item_button_click,
            inputs=[current_room_name, location_dropdown, location_item_dropdown, location_item_operation_amount],
            outputs=[food_use_status, unified_inventory_df, food_use_item_dropdown, location_item_dropdown]
        ).then(
            fn=lambda r, i: ui_handlers.handle_get_item_details(r, i, is_location=True),
            inputs=[current_room_name, location_item_dropdown],
            outputs=[location_item_details_markdown, location_item_image_preview]
        ).then(
            fn=lambda r, i: ui_handlers.handle_get_item_details(r, i, is_location=False),
            inputs=[current_room_name, food_use_item_dropdown],
            outputs=[item_details_markdown, food_use_item_image_preview]
        )

        consume_location_item_button.click(
            fn=ui_handlers.handle_consume_location_item_button_click,
            inputs=[current_room_name, location_dropdown, location_item_dropdown, location_item_operation_amount],
            outputs=[food_use_status, location_item_dropdown, unified_inventory_df, food_use_item_dropdown, chat_input_multimodal]
        ).then(
            fn=lambda r, i: ui_handlers.handle_get_item_details(r, i, is_location=True),
            inputs=[current_room_name, location_item_dropdown],
            outputs=[location_item_details_markdown, location_item_image_preview]
        ).then(
            fn=lambda r, i: ui_handlers.handle_get_item_details(r, i, is_location=False),
            inputs=[current_room_name, food_use_item_dropdown],
            outputs=[item_details_markdown, food_use_item_image_preview]
        )

        # 3. インベントリ管理（削除・コピー）
        copy_inventory_item_button.click(
            fn=ui_handlers.handle_copy_inventory_item,
            inputs=[current_room_name, food_use_item_dropdown],
            outputs=[food_use_status, unified_inventory_df, food_use_item_dropdown]
        ).then(
            fn=lambda r, i: ui_handlers.handle_get_item_details(r, i, is_location=False),
            inputs=[current_room_name, food_use_item_dropdown],
            outputs=[item_details_markdown, food_use_item_image_preview]
        )

        delete_inventory_item_button.click(
            fn=None,
            js="() => confirm('本当にこのアイテムを削除しますか？')",
            outputs=[item_op_confirm_state]
        )

        # 選択連動の詳細表示
        food_use_item_dropdown.change(
            fn=lambda r, i: ui_handlers.handle_get_item_details(r, i, is_location=False),
            inputs=[current_room_name, food_use_item_dropdown],
            outputs=[item_details_markdown, food_use_item_image_preview]
        )
        location_item_dropdown.change(
            fn=lambda r, i: ui_handlers.handle_get_item_details(r, i, is_location=True),
            inputs=[current_room_name, location_item_dropdown],
            outputs=[location_item_details_markdown, location_item_image_preview]
        )
        # 5. 所持品リストの更新
        food_use_refresh_button.click(
            fn=ui_handlers.handle_manual_refresh_inventory,
            inputs=[current_room_name],
            outputs=[food_use_status, unified_inventory_df, food_use_item_dropdown]
        )

        item_op_confirm_state.change(
            fn=lambda room, confirm_val, item_choice: ui_handlers.handle_delete_inventory_item(
                room, confirm_val, item_choice
            ),
            inputs=[current_room_name, item_op_confirm_state, food_use_item_dropdown],
            outputs=[food_use_status, unified_inventory_df, food_use_item_dropdown]
        )

        # 場所切り替え時に場所アイテム一覧も更新する
        location_dropdown.input(
            fn=ui_handlers.handle_refresh_location_items,
            inputs=[current_room_name, location_dropdown],
            outputs=[location_item_dropdown]
        )

        # model_dropdownのイベント
        model_dropdown.change(fn=ui_handlers.update_model_state, inputs=[model_dropdown], outputs=[current_model_name])
        thinking_level_dropdown.change(
            fn=lambda value: ui_handlers.handle_save_global_setting_delta(
                "thinking_level",
                next((k for k, v in constants.THINKING_LEVEL_OPTIONS.items() if v == value), constants.DEFAULT_THINKING_LEVEL),
                "Thinking レベル",
                skip_grace=True
            ),
            inputs=[thinking_level_dropdown],
            outputs=[common_settings_status]
        )

        api_key_dropdown.change(
            fn=ui_handlers.update_api_key_state,
            inputs=[api_key_dropdown],
            outputs=[current_api_key_name_state],
        )
        api_test_button.click(fn=ui_handlers.handle_api_connection_test, inputs=[api_key_dropdown], outputs=None)
        refresh_usage_summary_button.click(
            fn=ui_handlers.handle_refresh_usage_summary,
            inputs=None,
            outputs=[usage_summary_markdown],
            show_progress="hidden",
        )
        open_usage_detail_button.click(
            fn=ui_handlers.open_usage_detail,
            inputs=None,
            outputs=[doc_viewer_overlay, doc_viewer_display],
            show_progress="hidden",
            js="() => { const o = document.getElementById('doc_viewer_overlay'); if (o) o.style.removeProperty('display'); }"
        )
        open_user_guide_btn.click(
            fn=ui_handlers.handle_open_user_guide,
            inputs=None,
            outputs=[doc_viewer_overlay, doc_viewer_display],
            show_progress="hidden",
            js="() => { const o = document.getElementById('doc_viewer_overlay'); if (o) o.style.removeProperty('display'); }"
        )
        # chat_submit_outputs の定義を削除し、代わりに unified_streaming_outputs を使用
        submit_event = chat_input_multimodal.submit(
            fn=lambda: gr.update(active=False),
            outputs=[auto_idle_timer]
        ).then(
            fn=ui_handlers.handle_message_submission,
            inputs=chat_inputs,
            outputs=unified_streaming_outputs # ここを変更
        ).then(
            fn=ui_handlers.handle_after_chat_timers,
            inputs=[deferred_scenery_state],
            outputs=[auto_idle_timer, deferred_scenery_timer],
        )

        stop_button.click(
            fn=ui_handlers.handle_stop_button_click,
            inputs=[current_room_name, api_history_limit_state, room_add_timestamp_checkbox, room_display_thoughts_checkbox, screenshot_mode_checkbox, redaction_rules_state],
            outputs=unified_streaming_outputs,
            cancels=[submit_event, rerun_event]
        )

        # 実トークン数は応答完了時に token_count_display へ反映する。
        # 入力中の推定トークン再計算は、Gradio 6 でIME入力中も頻繁に発火し
        # Python側CPU使用率を押し上げるため接続しない。

        common_settings_tab.select(
            fn=ui_handlers.get_weather_status_preview_html,
            inputs=None,
            outputs=[weather_status_preview],
            show_progress="hidden",
        )

        gradio_voice_audio_input.change(
            fn=ui_handlers.handle_gradio_voice_transcription,
            inputs=[
                gradio_voice_audio_input,
                gradio_voice_stt_provider_dropdown,
                gradio_voice_action_dropdown,
                chat_input_multimodal,
                current_room_name,
                current_api_key_name_state,
            ],
            outputs=[chat_input_multimodal, gradio_voice_status, gradio_voice_auto_submit_state],
            show_progress="hidden",
        ).then(
            fn=ui_handlers.handle_gradio_voice_auto_submission,
            inputs=[gradio_voice_auto_submit_state] + chat_inputs,
            outputs=unified_streaming_outputs,
        ).then(
            fn=ui_handlers.handle_after_chat_timers,
            inputs=[deferred_scenery_state],
            outputs=[auto_idle_timer, deferred_scenery_timer],
        )

        refresh_scenery_button.click(
            fn=ui_handlers.handle_scenery_refresh,
            inputs=[current_room_name, api_key_dropdown],
            outputs=[location_dropdown, current_scenery_display, scenery_image_display, custom_scenery_location_dropdown, style_injector],
            show_progress="hidden"
        )
        location_dropdown.input(
            fn=ui_handlers.handle_location_change,
            inputs=[current_room_name, location_dropdown, api_key_dropdown],
            outputs=[location_dropdown, current_scenery_display, scenery_image_display, custom_scenery_location_dropdown, style_injector],
            show_progress="hidden"
        )

        # --- 一時的現在地システムのイベント配線 ---
        # タブ選択でモード切り替え
        # JSが渡す操作意図は通常inputにする（gr.Stateはサーバー値へ置換される）。
        temp_location_user_tab_intent = gr.Checkbox(value=False, visible=False, interactive=False)
        # 初期化や正本同期のselectは表示だけ。実際のタブ操作を一度だけ消費する。
        temp_location_tab_intent_js = r"""(room, unused) => {
            if (!window.nexusArkTemporaryLocationIntentInstalled) {
                window.nexusArkTemporaryLocationIntentInstalled = true;
                document.addEventListener('click', event => {
                    const tab = event.target.closest?.('[role="tab"]');
                    if (!event.isTrusted || !tab || tab.getAttribute('aria-selected') === 'true') return;
                    const label = tab.textContent.trim();
                    if (['🏠 仮想現在地', '📍 一時的現在地'].includes(label)) {
                        window.nexusArkTemporaryLocationIntent = {label, at: Date.now()};
                    }
                }, true);
            }
            const intent = window.nexusArkTemporaryLocationIntent;
            const explicit = Boolean(intent && intent.label === '__EXPECTED_TAB__' && Date.now() - intent.at < 2000);
            if (explicit) window.nexusArkTemporaryLocationIntent = null;
            return [room, explicit];
        }"""
        virtual_location_tab.select(
            fn=ui_handlers.handle_virtual_location_activate,
            inputs=[current_room_name, temp_location_user_tab_intent],
            outputs=None,
            js=temp_location_tab_intent_js.replace('__EXPECTED_TAB__', '🏠 仮想現在地'),
        ).then(
            fn=ui_handlers.get_temp_location_ui_state,
            inputs=[current_room_name],
            outputs=[
                temp_scenery_display,
                saved_locations_dropdown,
                temp_scenery_image_display,
                scenery_mode_tabs,
                temp_location_applied_status,
                temp_location_name_input,
            ],
            show_progress="hidden",
        )
        temp_location_tab.select(
            fn=ui_handlers.handle_temp_location_activate,
            inputs=[current_room_name, temp_location_user_tab_intent],
            outputs=None,
            js=temp_location_tab_intent_js.replace('__EXPECTED_TAB__', '📍 一時的現在地'),
        ).then(
            fn=ui_handlers.get_temp_location_ui_state,
            inputs=[current_room_name],
            outputs=[
                temp_scenery_display,
                saved_locations_dropdown,
                temp_scenery_image_display,
                scenery_mode_tabs,
                temp_location_applied_status,
                temp_location_name_input,
            ],
            show_progress="hidden",
        )
        # 画像から情景テキスト生成
        generate_temp_scenery_button.click(
            fn=ui_handlers.handle_generate_temp_scenery,
            inputs=[current_room_name, temp_image_upload, api_key_dropdown, temp_user_hint_textbox, temp_location_name_input],
            outputs=[temp_scenery_display, temp_scenery_edit_textbox, temp_scenery_image_display]
        ).then(
            fn=ui_handlers.handle_refresh_background_css,
            inputs=[current_room_name],
            outputs=[style_injector]
        ).then(
            fn=ui_handlers.get_temp_location_ui_state,
            inputs=[current_room_name],
            outputs=[
                temp_scenery_display,
                saved_locations_dropdown,
                temp_scenery_image_display,
                scenery_mode_tabs,
                temp_location_applied_status,
                temp_location_name_input,
            ],
            show_progress="hidden",
        )
        # テキスト適用
        apply_temp_scenery_button.click(
            fn=ui_handlers.handle_apply_temp_scenery,
            inputs=[current_room_name, temp_scenery_edit_textbox, temp_scenery_image_display, temp_location_name_input],
            outputs=[temp_scenery_display]
        ).then(
            fn=ui_handlers.handle_refresh_background_css,
            inputs=[current_room_name],
            outputs=[style_injector]
        ).then(
            fn=ui_handlers.get_temp_location_ui_state,
            inputs=[current_room_name],
            outputs=[
                temp_scenery_display,
                saved_locations_dropdown,
                temp_scenery_image_display,
                scenery_mode_tabs,
                temp_location_applied_status,
                temp_location_name_input,
            ],
            show_progress="hidden",
        )
        # 保存
        save_location_button.click(
            fn=ui_handlers.handle_save_temp_location,
            inputs=[current_room_name, save_location_name_input],
            outputs=[temp_location_status, saved_locations_dropdown]
        )
        # ロード
        load_location_button.click(
            fn=ui_handlers.handle_load_temp_location,
            inputs=[current_room_name, saved_locations_dropdown],
            outputs=[temp_scenery_display, temp_scenery_edit_textbox, temp_scenery_image_display]
        ).then(
            fn=ui_handlers.handle_refresh_background_css,
            inputs=[current_room_name],
            outputs=[style_injector]
        ).then(
            fn=ui_handlers.get_temp_location_ui_state,
            inputs=[current_room_name],
            outputs=[
                temp_scenery_display,
                saved_locations_dropdown,
                temp_scenery_image_display,
                scenery_mode_tabs,
                temp_location_applied_status,
                temp_location_name_input,
            ],
            show_progress="hidden",
        )
        # 削除
        delete_location_button.click(
            fn=ui_handlers.handle_delete_temp_location,
            inputs=[current_room_name, saved_locations_dropdown],
            outputs=[temp_location_status, saved_locations_dropdown, temp_scenery_image_display]
        ).then(
            fn=ui_handlers.handle_refresh_background_css,
            inputs=[current_room_name],
            outputs=[style_injector]
        ).then(
            fn=ui_handlers.get_temp_location_ui_state,
            inputs=[current_room_name],
            outputs=[
                temp_scenery_display,
                saved_locations_dropdown,
                temp_scenery_image_display,
                scenery_mode_tabs,
                temp_location_applied_status,
                temp_location_name_input,
            ],
            show_progress="hidden",
        )
        cancel_selection_button.click(fn=lambda: (None, gr.update(visible=False), None), inputs=None, outputs=[selected_message_state, action_button_group, selected_message_index_state])

        save_prompt_button.click(
            fn=ui_handlers.handle_save_system_prompt,
            inputs=[current_room_name, system_prompt_editor, room_dropdown, system_prompt_editor_room, is_switching_room],
            outputs=None,
        )
        reload_prompt_button.click(
            fn=ui_handlers.handle_reload_system_prompt_for_editor,
            inputs=[room_dropdown],
            outputs=[system_prompt_editor, system_prompt_editor_room],
        )

        # --- 永続記憶・属性 (Identity) のイベントハンドラ ---
        # 開くだけでは読み込まず、再読込ボタンで明示的に取得する。
        save_identity_button.click(fn=ui_handlers.handle_save_identity, inputs=[current_room_name, identity_editor], outputs=None)
        reload_identity_button.click(fn=ui_handlers.handle_load_identity, inputs=[current_room_name], outputs=[identity_editor])
        reflect_identity_to_core_button.click(
            fn=ui_handlers.handle_reflect_identity_to_core_for_editor,
            inputs=[current_room_name, room_dropdown, is_switching_room],
            outputs=[core_memory_editor, core_memory_editor_room]
        )
        refresh_identity_edit_requests_button.click(
            fn=ui_handlers.handle_refresh_identity_edit_requests,
            inputs=[current_room_name],
            outputs=[identity_edit_requests_df],
            show_progress="hidden",
        )
        identity_edit_requests_df.select(
            fn=ui_handlers.handle_load_selected_identity_edit_request,
            inputs=[identity_edit_requests_df, current_room_name],
            outputs=[
                identity_edit_request_id_state,
                identity_edit_proposal_text,
                identity_edit_request_detail,
                identity_edit_reject_reason,
            ],
            show_progress="hidden",
        )
        approve_identity_edit_request_button.click(
            fn=ui_handlers.handle_approve_identity_edit_request,
            inputs=[current_room_name, identity_edit_request_id_state],
            outputs=[
                identity_edit_requests_df,
                identity_editor,
                identity_edit_request_id_state,
                identity_edit_proposal_text,
                identity_edit_request_detail,
                identity_edit_reject_reason,
            ]
        )
        reject_identity_edit_request_button.click(
            fn=ui_handlers.handle_reject_identity_edit_request,
            inputs=[current_room_name, identity_edit_request_id_state, identity_edit_reject_reason],
            outputs=[
                identity_edit_requests_df,
                identity_edit_request_id_state,
                identity_edit_proposal_text,
                identity_edit_request_detail,
                identity_edit_reject_reason,
            ]
        )

        # --- 主観的記憶（日記）のイベントハンドラ ---
        # エントリ読み込み → 年・月フィルタと日付リストを更新
        refresh_diary_button.click(
            fn=ui_handlers.handle_load_diary_entries,
            inputs=[current_room_name],
            outputs=[diary_year_filter, diary_month_filter, diary_entry_dropdown, diary_raw_editor]
        )
        # 最新を表示ボタン
        show_latest_diary_button.click(
            fn=ui_handlers.handle_show_latest_diary,
            inputs=[current_room_name],
            outputs=[diary_year_filter, diary_month_filter, diary_entry_dropdown, memory_txt_editor, diary_raw_editor]
        )
        # フィルタ変更時 → ドロップダウン選択肢を更新
        diary_year_filter.change(
            fn=ui_handlers.handle_diary_filter_change,
            inputs=[current_room_name, diary_year_filter, diary_month_filter],
            outputs=[diary_entry_dropdown]
        )
        diary_month_filter.change(
            fn=ui_handlers.handle_diary_filter_change,
            inputs=[current_room_name, diary_year_filter, diary_month_filter],
            outputs=[diary_entry_dropdown]
        )
        # エントリ選択時 → 詳細表示
        diary_entry_dropdown.change(
            fn=ui_handlers.handle_diary_selection,
            inputs=[current_room_name, diary_entry_dropdown],
            outputs=[memory_txt_editor]
        )
        # 保存・再読込
        save_memory_button.click(fn=ui_handlers.handle_save_diary_entry, inputs=[current_room_name, diary_entry_dropdown, memory_txt_editor], outputs=[memory_txt_editor])
        reload_memory_button.click(fn=ui_handlers.handle_diary_selection, inputs=[current_room_name, diary_entry_dropdown], outputs=[memory_txt_editor])
        # RAW編集
        save_diary_raw_button.click(fn=ui_handlers.handle_save_diary_raw, inputs=[current_room_name, diary_raw_editor], outputs=[diary_raw_editor])
        reload_diary_raw_button.click(fn=ui_handlers.handle_reload_diary_raw, inputs=[current_room_name], outputs=[diary_raw_editor])
        save_notepad_button.click(
            fn=ui_handlers.handle_save_notepad_click,
            inputs=[current_room_name, notepad_editor, notepad_snapshot_state, room_dropdown],
            outputs=[notepad_editor, notepad_snapshot_state, notepad_status],
        )
        reload_notepad_button.click(
            fn=ui_handlers.load_notepad,
            inputs=[current_room_name, notepad_editor, room_dropdown],
            outputs=[notepad_editor, notepad_snapshot_state, notepad_status],
        )
        clear_notepad_button.click(
            fn=ui_handlers.handle_clear_notepad_click,
            inputs=[current_room_name, notepad_editor, notepad_snapshot_state, room_dropdown],
            outputs=[notepad_editor, notepad_snapshot_state, notepad_status],
        )
        # --- 創作ノート: 過去分を含む年月閲覧と、独立したファイル全文編集 ---
        refresh_creative_notes_button.click(
            fn=ui_handlers.handle_note_history_load,
            inputs=[current_room_name, creative_note_kind],
            outputs=[creative_year_filter, creative_month_filter, creative_entry_dropdown,
                     creative_notes_editor, creative_notes_summary, creative_note_edit_state],
        )
        show_latest_creative_button.click(
            fn=ui_handlers.handle_note_history_latest,
            inputs=[current_room_name, creative_note_kind],
            outputs=[creative_year_filter, creative_month_filter, creative_entry_dropdown,
                     creative_notes_editor, creative_notes_summary, creative_note_edit_state],
        )
        creative_year_filter.input(
            fn=ui_handlers.handle_note_history_filter,
            inputs=[current_room_name, creative_note_kind, creative_year_filter, creative_month_filter],
            outputs=[creative_month_filter, creative_entry_dropdown, creative_notes_editor,
                     creative_notes_summary, creative_note_edit_state],
        )
        creative_month_filter.input(
            fn=ui_handlers.handle_note_history_filter,
            inputs=[current_room_name, creative_note_kind, creative_year_filter, creative_month_filter],
            outputs=[creative_month_filter, creative_entry_dropdown, creative_notes_editor,
                     creative_notes_summary, creative_note_edit_state],
        )
        creative_entry_dropdown.input(
            fn=ui_handlers.handle_note_history_selection,
            inputs=[current_room_name, creative_note_kind, creative_entry_dropdown],
            outputs=[creative_notes_editor, creative_note_edit_state],
        )
        save_creative_notes_button.click(
            fn=ui_handlers.handle_note_history_save,
            inputs=[current_room_name, creative_note_kind, creative_entry_dropdown,
                    creative_notes_editor, creative_note_edit_state, creative_year_filter, creative_month_filter],
            outputs=[creative_month_filter, creative_entry_dropdown, creative_notes_editor,
                     creative_notes_summary, creative_note_edit_state],
        )
        reload_creative_notes_button.click(
            fn=ui_handlers.handle_note_history_selection,
            inputs=[current_room_name, creative_note_kind, creative_entry_dropdown],
            outputs=[creative_notes_editor, creative_note_edit_state],
        )
        refresh_creative_file_list_button.click(
            fn=lambda r: ui_handlers.handle_note_file_list_refresh(r, "creative"),
            inputs=[current_room_name], outputs=[creative_notes_file_dropdown],
        )
        creative_notes_file_dropdown.input(
            fn=ui_handlers.handle_note_raw_load,
            inputs=[current_room_name, creative_note_kind, creative_notes_file_dropdown],
            outputs=[creative_notes_raw_editor, creative_note_raw_state],
        )
        reload_creative_raw_button.click(
            fn=ui_handlers.handle_note_raw_load,
            inputs=[current_room_name, creative_note_kind, creative_notes_file_dropdown],
            outputs=[creative_notes_raw_editor, creative_note_raw_state],
        )
        save_creative_raw_button.click(
            fn=ui_handlers.handle_note_raw_save,
            inputs=[current_room_name, creative_note_kind, creative_notes_file_dropdown,
                    creative_notes_raw_editor, creative_note_raw_state],
            outputs=[creative_notes_raw_editor, creative_note_raw_state],
        )

        # --- 研究・分析ノート: 過去分を含む年月閲覧と、独立したファイル全文編集 ---
        refresh_research_notes_button.click(
            fn=ui_handlers.handle_note_history_load,
            inputs=[current_room_name, research_note_kind],
            outputs=[research_year_filter, research_month_filter, research_entry_dropdown,
                     research_notes_editor, research_notes_summary, research_note_edit_state],
        )
        show_latest_research_button.click(
            fn=ui_handlers.handle_note_history_latest,
            inputs=[current_room_name, research_note_kind],
            outputs=[research_year_filter, research_month_filter, research_entry_dropdown,
                     research_notes_editor, research_notes_summary, research_note_edit_state],
        )
        research_year_filter.input(
            fn=ui_handlers.handle_note_history_filter,
            inputs=[current_room_name, research_note_kind, research_year_filter, research_month_filter],
            outputs=[research_month_filter, research_entry_dropdown, research_notes_editor,
                     research_notes_summary, research_note_edit_state],
        )
        research_month_filter.input(
            fn=ui_handlers.handle_note_history_filter,
            inputs=[current_room_name, research_note_kind, research_year_filter, research_month_filter],
            outputs=[research_month_filter, research_entry_dropdown, research_notes_editor,
                     research_notes_summary, research_note_edit_state],
        )
        research_entry_dropdown.input(
            fn=ui_handlers.handle_note_history_selection,
            inputs=[current_room_name, research_note_kind, research_entry_dropdown],
            outputs=[research_notes_editor, research_note_edit_state],
        )
        save_research_notes_button.click(
            fn=ui_handlers.handle_note_history_save,
            inputs=[current_room_name, research_note_kind, research_entry_dropdown,
                    research_notes_editor, research_note_edit_state, research_year_filter, research_month_filter],
            outputs=[research_month_filter, research_entry_dropdown, research_notes_editor,
                     research_notes_summary, research_note_edit_state],
        )
        reload_research_notes_button.click(
            fn=ui_handlers.handle_note_history_selection,
            inputs=[current_room_name, research_note_kind, research_entry_dropdown],
            outputs=[research_notes_editor, research_note_edit_state],
        )
        refresh_research_file_list_button.click(
            fn=lambda r: ui_handlers.handle_note_file_list_refresh(r, "research"),
            inputs=[current_room_name], outputs=[research_notes_file_dropdown],
        )
        research_notes_file_dropdown.input(
            fn=ui_handlers.handle_note_raw_load,
            inputs=[current_room_name, research_note_kind, research_notes_file_dropdown],
            outputs=[research_notes_raw_editor, research_note_raw_state],
        )
        reload_research_raw_button.click(
            fn=ui_handlers.handle_note_raw_load,
            inputs=[current_room_name, research_note_kind, research_notes_file_dropdown],
            outputs=[research_notes_raw_editor, research_note_raw_state],
        )
        save_research_raw_button.click(
            fn=ui_handlers.handle_note_raw_save,
            inputs=[current_room_name, research_note_kind, research_notes_file_dropdown,
                    research_notes_raw_editor, research_note_raw_state],
            outputs=[research_notes_raw_editor, research_note_raw_state],
        )

        refresh_research_threads_button.click(
            fn=ui_handlers.handle_refresh_research_threads,
            inputs=[current_room_name],
            outputs=[research_thread_dropdown, research_thread_body_editor, research_threads_index_editor, research_threads_status]
        )
        research_thread_dropdown.change(
            fn=ui_handlers.handle_research_thread_selection,
            inputs=[current_room_name, research_thread_dropdown],
            outputs=[research_thread_body_editor, research_threads_status]
        )
        save_research_thread_body_button.click(
            fn=ui_handlers.handle_save_research_thread_body,
            inputs=[current_room_name, research_thread_dropdown, research_thread_body_editor],
            outputs=[research_thread_body_editor, research_threads_status]
        )
        reload_research_thread_body_button.click(
            fn=ui_handlers.handle_research_thread_selection,
            inputs=[current_room_name, research_thread_dropdown],
            outputs=[research_thread_body_editor, research_threads_status]
        )
        save_research_threads_index_button.click(
            fn=ui_handlers.handle_save_research_threads_index,
            inputs=[current_room_name, research_threads_index_editor],
            outputs=[research_thread_dropdown, research_thread_body_editor, research_threads_index_editor, research_threads_status]
        )

        # --- アクションメモリエベント ---
        refresh_action_memory_button.click(
            fn=ui_handlers.handle_action_memory_refresh,
            inputs=[current_room_name],
            outputs=[action_memory_display]
        )

        # --- ワーキングメモリエベント ---
        current_room_name.change(
            fn=ui_handlers.handle_working_memory_cleanup_notice,
            inputs=[current_room_name],
            outputs=[
                working_memory_cleanup_notice_group,
                working_memory_cleanup_notice,
                working_memory_cleanup_notice_state,
            ],
            queue=False,
            show_progress="hidden",
        )
        working_memory_start_fresh_button.click(
            fn=ui_handlers.handle_start_fresh_working_memory,
            inputs=[current_room_name],
            outputs=[
                working_memory_cleanup_notice_group,
                working_memory_slot_dropdown,
                working_memory_editor,
                active_working_memory_status,
                working_memory_edit_state,
                working_memory_metadata_editor,
                working_memory_metadata_status,
                working_memory_cleanup_notice_state,
            ],
        )
        working_memory_keep_current_button.click(
            fn=ui_handlers.handle_dismiss_working_memory_cleanup_notice,
            inputs=[current_room_name, working_memory_cleanup_notice_state],
            outputs=[
                working_memory_cleanup_notice_group,
                working_memory_cleanup_notice_state,
            ],
            queue=False,
            show_progress="hidden",
        )
        working_memory_slot_dropdown.input(
            fn=ui_handlers.handle_working_memory_slot_change,
            inputs=[current_room_name, working_memory_slot_dropdown],
            outputs=[working_memory_editor, active_working_memory_status, working_memory_edit_state]
        )
        working_memory_slot_dropdown.change(
            fn=ui_handlers.handle_get_working_memory_edit_state,
            inputs=[current_room_name, working_memory_slot_dropdown],
            outputs=[working_memory_edit_state],
            queue=False,
            show_progress="hidden",
        )
        working_memory_new_slot_button.click(
            fn=ui_handlers.handle_new_working_memory_slot,
            inputs=[current_room_name],
            outputs=[working_memory_slot_dropdown, working_memory_editor, active_working_memory_status, working_memory_edit_state]
        )
        working_memory_save_event = save_working_memory_button.click(
            fn=ui_handlers.handle_save_working_memory,
            inputs=[current_room_name, working_memory_editor, working_memory_slot_dropdown, working_memory_edit_state],
            outputs=[working_memory_editor, working_memory_edit_state, active_working_memory_status]
        )
        working_memory_reload_event = reload_working_memory_button.click(
            fn=ui_handlers.handle_reload_working_memory,
            inputs=[current_room_name, working_memory_slot_dropdown],
            outputs=[working_memory_slot_dropdown, working_memory_editor, active_working_memory_status, working_memory_edit_state]
        )
        reload_working_memory_metadata_button.click(
            fn=ui_handlers.handle_reload_working_memory_metadata,
            inputs=[current_room_name],
            outputs=[working_memory_metadata_editor, working_memory_metadata_status]
        )
        working_memory_metadata_save_event = save_working_memory_metadata_button.click(
            fn=ui_handlers.handle_save_working_memory_metadata,
            inputs=[current_room_name, working_memory_metadata_editor],
            outputs=[working_memory_metadata_editor, working_memory_metadata_status]
        )
        for working_memory_refresh_event in (
            working_memory_save_event,
            working_memory_reload_event,
            working_memory_metadata_save_event,
        ):
            working_memory_refresh_event.then(
                fn=ui_handlers.handle_working_memory_cleanup_notice,
                inputs=[current_room_name],
                outputs=[
                    working_memory_cleanup_notice_group,
                    working_memory_cleanup_notice,
                    working_memory_cleanup_notice_state,
                ],
                queue=False,
                show_progress="hidden",
            )

        alarm_dataframe.select(
            fn=ui_handlers.handle_alarm_selection_for_all_updates,
            inputs=[alarm_dataframe_original_data],
            outputs=[
                selected_alarm_ids_state, selection_feedback_markdown,
                alarm_add_button, alarm_context_input, alarm_room_dropdown,
                alarm_days_checkboxgroup, alarm_emergency_checkbox,
                alarm_hour_dropdown, alarm_minute_dropdown,
                editing_alarm_id_state, cancel_edit_button
            ],
            show_progress=False
        )
        enable_button.click(fn=lambda ids: ui_handlers.toggle_selected_alarms_status(ids, True), inputs=[selected_alarm_ids_state], outputs=[alarm_dataframe_original_data, alarm_dataframe])
        disable_button.click(fn=lambda ids: ui_handlers.toggle_selected_alarms_status(ids, False), inputs=[selected_alarm_ids_state], outputs=[alarm_dataframe_original_data, alarm_dataframe])
        delete_alarm_button.click(
            fn=ui_handlers.handle_delete_alarms_and_update_ui,
            inputs=[selected_alarm_ids_state],
            outputs=[
                alarm_dataframe_original_data, alarm_dataframe,
                selected_alarm_ids_state, selection_feedback_markdown
            ]
        )
        alarm_add_button.click(
            fn=ui_handlers.handle_add_or_update_alarm,
            inputs=[
                editing_alarm_id_state, alarm_hour_dropdown, alarm_minute_dropdown,
                alarm_room_dropdown, alarm_context_input, alarm_days_checkboxgroup,
                alarm_emergency_checkbox
            ],
            outputs=[
                alarm_dataframe_original_data, alarm_dataframe,
                alarm_add_button, alarm_context_input, alarm_room_dropdown,
                alarm_days_checkboxgroup, alarm_emergency_checkbox,
                alarm_hour_dropdown, alarm_minute_dropdown,
                editing_alarm_id_state, selected_alarm_ids_state,
                selection_feedback_markdown, cancel_edit_button
            ]
        )
        cancel_edit_button.click(
            fn=ui_handlers.handle_cancel_alarm_edit,
            inputs=None,
            outputs=[
                alarm_add_button, alarm_context_input, alarm_room_dropdown,
                alarm_days_checkboxgroup, alarm_emergency_checkbox,
                alarm_hour_dropdown, alarm_minute_dropdown,
                editing_alarm_id_state, selected_alarm_ids_state,
                selection_feedback_markdown, cancel_edit_button
            ]
        )
        timer_type_radio.change(fn=lambda t: (gr.update(visible=t=="通常タイマー"), gr.update(visible=t=="ポモドーロタイマー"), ""), inputs=[timer_type_radio], outputs=[normal_timer_ui, pomo_timer_ui, timer_status_output])
        timer_submit_button.click(
            fn=ui_handlers.handle_timer_submission,
            inputs=[
            timer_type_radio,
            timer_duration_number,
            pomo_work_number,
            pomo_break_number,
            pomo_cycles_number,
            timer_room_dropdown,
            timer_work_theme_input,
            timer_break_theme_input,
            current_api_key_name_state,
            normal_timer_theme_input
            ],
            outputs=[timer_status_output]
        )

        alarm_notification_service_radio.change(
            fn=ui_handlers.handle_alarm_notification_service_change,
            inputs=[alarm_notification_service_radio],
            outputs=[common_settings_status],
        )
        user_notification_service_radio.change(
            fn=ui_handlers.handle_user_notification_service_change,
            inputs=[user_notification_service_radio],
            outputs=[common_settings_status],
        )

        # Pushover保存ボタンのイベント
        save_pushover_config_button.click(
            fn=ui_handlers.handle_save_pushover_config,
            inputs=[pushover_user_key_input, pushover_app_token_input],
            outputs=None
        )

        # Discord保存ボタンのイベント
        save_discord_webhook_button.click(
            fn=ui_handlers.handle_save_discord_webhook,
            inputs=[discord_webhook_input],
            outputs=None
        )

        # 【v14: 責務分離アーキテクチャ】
        # 1. まず、キーの保存と、それに関連するUIのみを更新する
        save_key_event = save_gemini_key_button.click(
            fn=ui_handlers.handle_save_gemini_key,
            inputs=[gemini_key_name_input, gemini_key_value_input],
            outputs=[
                api_key_dropdown,
                gemini_delete_key_dropdown,
                paid_keys_checkbox_group,
                gemini_key_name_input,
                gemini_key_value_input,
            ]
        )
        # 2. その後(.then)、UI全体を初期化する司令塔を呼び出す
        save_key_event.then(
            fn=ui_handlers.handle_initial_load,
            inputs=None,
            outputs=initial_load_outputs,
            show_progress="hidden"
        ).then(
            fn=ui_handlers.sync_notepad_snapshot,
            inputs=[current_room_name, notepad_editor, room_dropdown],
            outputs=[notepad_snapshot_state, notepad_status],
            show_progress="hidden",
        )

        # Gemini APIキー削除
        delete_key_event = delete_gemini_key_button.click(
            fn=ui_handlers.handle_delete_gemini_key,
            inputs=[gemini_delete_key_dropdown],
            outputs=[
                api_key_dropdown,
                gemini_delete_key_dropdown,
                paid_keys_checkbox_group
            ]
        )
        delete_key_event.then(
            fn=ui_handlers.handle_initial_load,
            inputs=None,
            outputs=initial_load_outputs,
            show_progress="hidden"
        ).then(
            fn=ui_handlers.sync_notepad_snapshot,
            inputs=[current_room_name, notepad_editor, room_dropdown],
            outputs=[notepad_snapshot_state, notepad_status],
            show_progress="hidden",
        )


        add_log_to_memory_queue_button.click(
            fn=ui_handlers.handle_add_current_log_to_queue,
            inputs=[current_room_name, debug_console_state],
            # 成功/失敗を通知するだけなので、outputは無しで良い
            outputs=None
        )


        core_memory_update_button.click(
            fn=ui_handlers.handle_core_memory_update_for_editor,
            inputs=[current_room_name, current_api_key_name_state, room_dropdown, is_switching_room],
            outputs=[core_memory_editor, core_memory_editor_room]
        )

        update_episodic_memory_button.click(
            fn=ui_handlers.handle_update_episodic_memory,
            inputs=[current_room_name, current_api_key_name_state],
            outputs=[update_episodic_memory_button, chat_input_multimodal, episodic_update_status]
        )

        # --- Goals Events ---
        refresh_goals_button.click(
            fn=ui_handlers.handle_refresh_goals,
            inputs=[current_room_name],
            outputs=[short_term_goals_display, long_term_goals_display, goals_meta_display]
        )

        clear_open_questions_button.click(
            fn=ui_handlers.handle_clear_open_questions,
            inputs=[current_room_name],
            outputs=[open_questions_display, open_questions_status, selected_question_topics_state]
        )

        # selectイベント：選択された行の話題をStateに保存
        open_questions_display.select(
            fn=ui_handlers.handle_question_row_selection,
            inputs=[open_questions_display],
            outputs=[selected_question_topics_state, open_questions_status]
        )

        delete_selected_questions_button.click(
            fn=ui_handlers.handle_delete_selected_questions,
            inputs=[current_room_name, selected_question_topics_state],
            outputs=[open_questions_display, open_questions_status, selected_question_topics_state]
        )

        resolve_selected_questions_button.click(
            fn=ui_handlers.handle_resolve_selected_questions,
            inputs=[current_room_name, selected_question_topics_state],
            outputs=[open_questions_display, open_questions_status, selected_question_topics_state]
        )

        # --- Internal State Maintenance ---
        reset_internal_state_button.click(
            fn=ui_handlers.handle_reset_internal_state,
            inputs=[current_room_name],
            outputs=[reset_internal_state_status]
        )

        # --- Watchlist Events ---
        watchlist_refresh_button.click(
            fn=ui_handlers.handle_watchlist_refresh,
            inputs=[current_room_name],
            outputs=[watchlist_dataframe, watchlist_status]
        )

        # 監視頻度変更時に指定時刻入力欄の表示/非表示を切り替え
        def toggle_daily_time_visibility(interval):
            return gr.update(visible=(interval == "daily"))

        watchlist_interval_dropdown.change(
            fn=toggle_daily_time_visibility,
            inputs=[watchlist_interval_dropdown],
            outputs=[watchlist_daily_time_row]
        )

        watchlist_add_button.click(
            fn=ui_handlers.handle_watchlist_add,
            inputs=[current_room_name, watchlist_url_input, watchlist_name_input, watchlist_interval_dropdown, watchlist_daily_time],
            outputs=[watchlist_dataframe, watchlist_status]
        )

        watchlist_check_button.click(
            fn=ui_handlers.handle_watchlist_check_all,
            inputs=[current_room_name, api_key_dropdown],
            outputs=[watchlist_dataframe, watchlist_status]
        )

        # DataFrameの行選択イベント（Golden Contract準拠）
        def on_watchlist_select(df_data, evt: gr.SelectData):
            if evt is None or evt.index is None or df_data is None:
                return [""] * 5

            # evt.indexはタプル(row, col)または単一の整数の場合がある
            idx = evt.index
            row_idx = idx[0] if isinstance(idx, (tuple, list)) else idx

            if row_idx is not None:
                try:
                    # df_dataがDataFrameの場合
                    if hasattr(df_data, "iloc"):
                        row = df_data.iloc[row_idx]
                        selected_id = str(row.iloc[0])
                        name = str(row.iloc[1])
                        url = str(row.iloc[2])
                        interval_display = str(row.iloc[3])
                    else:
                        # リストの場合
                        row = df_data[row_idx]
                        selected_id = str(row[0])
                        name = str(row[1])
                        url = str(row[2])
                        interval_display = str(row[3])

                    # 頻度表示（"毎日 09:00" など）から内部値（"daily", "09:00"）を復元
                    interval_val = "manual"
                    daily_time_val = "09:00"

                    if "毎日" in interval_display:
                        interval_val = "daily"
                        if " " in interval_display:
                            daily_time_val = interval_display.split(" ")[1]
                    elif "1時間" in interval_display: interval_val = "hourly_1"
                    elif "3時間" in interval_display: interval_val = "hourly_3"
                    elif "6時間" in interval_display: interval_val = "hourly_6"
                    elif "12時間" in interval_display: interval_val = "hourly_12"

                    return selected_id, url, name, interval_val, daily_time_val
                except Exception as e:
                    print(f"Error in on_watchlist_select: {e}")

            return [""] * 5

        watchlist_dataframe.select(
            fn=on_watchlist_select,
            inputs=[watchlist_dataframe],
            outputs=[watchlist_selected_id, watchlist_url_input, watchlist_name_input, watchlist_interval_dropdown, watchlist_daily_time]
        )

        def delete_selected_wrapper(room_name, selected_id, df_data):
            if not selected_id:
                import gradio as gr
                gr.Warning("削除するエントリを選択してください")
                return gr.update(), "エントリを選択してください"

            # 選択されたIDを含む行を探す
            selected_row = None
            if df_data is not None:
                # df_dataがDataFrameの場合とリストの場合の両方に対応
                import pandas as pd
                if isinstance(df_data, pd.DataFrame):
                    for _, row in df_data.iterrows():
                        if str(row.iloc[0]) == selected_id:
                            # 後の処理(handle_watchlist_delete)がリストを期待しているため変換
                            selected_row = row.tolist()
                            break
                elif isinstance(df_data, list):
                    for row in df_data:
                        if str(row[0]) == selected_id:
                            selected_row = row
                            break

            return ui_handlers.handle_watchlist_delete(room_name, selected_row)

        watchlist_delete_button.click(
            fn=delete_selected_wrapper,
            inputs=[current_room_name, watchlist_selected_id, watchlist_dataframe],
            outputs=[watchlist_dataframe, watchlist_status]
        )

        # --- リサーチ・テーマ（継続調査）購読イベント（Phase 1b） ---
        def on_research_sub_select(df, evt: gr.SelectData):
            try:
                row = evt.index[0]
                import pandas as pd
                if isinstance(df, pd.DataFrame):
                    return str(df.iloc[row, 0])
                return str(df[row][0])
            except Exception:
                return ""

        research_sub_refresh_button.click(
            fn=ui_handlers.handle_research_subscription_refresh,
            inputs=[current_room_name],
            outputs=[research_sub_dataframe, research_sub_status]
        )
        research_sub_add_button.click(
            fn=ui_handlers.handle_research_subscription_add,
            inputs=[current_room_name, research_sub_topic_input, research_sub_focus_input,
                    research_sub_frequency_dropdown, research_sub_depth_dropdown,
                    research_sub_runtime_input, research_sub_seed_urls_input],
            outputs=[research_sub_dataframe, research_sub_status]
        )
        research_sub_dataframe.select(
            fn=on_research_sub_select,
            inputs=[research_sub_dataframe],
            outputs=[research_sub_selected_id]
        ).then(
            fn=ui_handlers.handle_research_subscription_preview,
            inputs=[current_room_name, research_sub_selected_id],
            outputs=[research_sub_preview]
        )
        research_sub_run_now_button.click(
            fn=ui_handlers.handle_research_subscription_run_now,
            inputs=[current_room_name, research_sub_selected_id],
            outputs=[research_sub_dataframe, research_sub_status]
        )
        research_sub_toggle_button.click(
            fn=ui_handlers.handle_research_subscription_toggle,
            inputs=[current_room_name, research_sub_selected_id],
            outputs=[research_sub_dataframe, research_sub_status]
        )
        research_sub_delete_button.click(
            fn=ui_handlers.handle_research_subscription_delete,
            inputs=[current_room_name, research_sub_selected_id],
            outputs=[research_sub_dataframe, research_sub_status]
        )
        research_sub_import_watchlist_button.click(
            fn=ui_handlers.handle_research_import_watchlist_urls,
            inputs=[current_room_name],
            outputs=[research_sub_seed_urls_input]
        )
        research_sub_daily_cap_save_button.click(
            fn=ui_handlers.handle_research_daily_cap_save,
            inputs=[research_sub_daily_cap_input],
            outputs=[research_sub_status]
        )
        # 注: 1日上限の現在値は demo.load では読み込まない。
        # Gradio 6 では demo.load の複数登録がタブ移動フリーズを誘発する
        # （docs/plans/gradio6_migration_recovery_plan.md 参照）。
        # 保存済み値は Number の初期 value（ビルド時に config から読込）で反映する。

        # ウォッチリストは開くだけでは読み込まず、一覧更新ボタンで明示的に取得する。
        def refresh_watchlist_and_groups(room_name):
            df, status = ui_handlers.handle_watchlist_refresh(room_name)
            group_df, _ = ui_handlers.handle_group_refresh(room_name)
            choices_update = ui_handlers.handle_get_group_choices(room_name)
            return df, status, group_df, choices_update

        # --- Group Management Events ---

        # グループ作成
        group_create_button.click(
            fn=ui_handlers.handle_group_add,
            inputs=[current_room_name, group_name_input, group_description_input, group_interval_dropdown, group_daily_time],
            outputs=[group_dataframe, group_status]
        ).then(
            fn=ui_handlers.handle_get_group_choices,
            inputs=[current_room_name],
            outputs=[watchlist_move_group_dropdown]
        )

        # グループ選択
        def on_group_select(df_data, evt: gr.SelectData):
            if evt is None or evt.index is None or df_data is None:
                return ""

            idx = evt.index
            row_idx = idx[0] if isinstance(idx, (tuple, list)) else idx

            if row_idx is not None:
                try:
                    if hasattr(df_data, "iloc"):
                        selected_id = str(df_data.iloc[row_idx].iloc[0])
                    else:
                        selected_id = str(df_data[row_idx][0])
                    return selected_id
                except:
                    pass
            return ""

        group_dataframe.select(
            fn=on_group_select,
            inputs=[group_dataframe],
            outputs=[group_selected_id]
        )

        # グループ削除
        group_delete_button.click(
            fn=ui_handlers.handle_group_delete,
            inputs=[current_room_name, group_selected_id],
            outputs=[group_dataframe, watchlist_dataframe, group_status]
        ).then(
            fn=ui_handlers.handle_get_group_choices,
            inputs=[current_room_name],
            outputs=[watchlist_move_group_dropdown]
        )

        # グループ時刻一括変更
        group_update_interval_button.click(
            fn=ui_handlers.handle_group_update_interval,
            inputs=[current_room_name, group_selected_id, group_new_interval_dropdown, group_new_daily_time],
            outputs=[group_dataframe, watchlist_dataframe, group_status]
        )

        # エントリーをグループに移動
        watchlist_move_button.click(
            fn=ui_handlers.handle_move_entry_to_group,
            inputs=[current_room_name, watchlist_selected_id, watchlist_move_group_dropdown],
            outputs=[watchlist_dataframe, watchlist_status]
        )

        # --- AI自動リスト作成イベント ---

        # 候補を検索
        ai_generate_button.click(
            fn=ui_handlers.handle_ai_generate_candidates,
            inputs=[current_room_name, ai_genre_input, api_key_dropdown],
            outputs=[ai_generate_status, ai_candidates_checkboxgroup, ai_candidates_data, ai_add_row, ai_add_to_group_dropdown]
        )

        # 選択したサイトを追加
        ai_add_button.click(
            fn=ui_handlers.handle_ai_add_selected,
            inputs=[current_room_name, ai_candidates_checkboxgroup, ai_candidates_data, ai_add_to_group_dropdown],
            outputs=[watchlist_dataframe, group_dataframe, ai_generate_status]
        )

        # --- Dream Journal Events ---
        refresh_dream_button.click(
            fn=ui_handlers.handle_refresh_dream_journal,
            inputs=[current_room_name],
            outputs=[dream_date_dropdown, dream_detail_text, dream_year_filter, dream_month_filter]
        )

        show_latest_dream_button.click(
            fn=ui_handlers.handle_show_latest_dream,
            inputs=[current_room_name],
            outputs=[dream_date_dropdown, dream_detail_text, dream_year_filter, dream_month_filter]
        )

        dream_year_filter.input(
            fn=ui_handlers.handle_dream_filter_change,
            inputs=[current_room_name, dream_year_filter, dream_month_filter],
            outputs=[dream_date_dropdown]
        )

        dream_month_filter.input(
            fn=ui_handlers.handle_dream_filter_change,
            inputs=[current_room_name, dream_year_filter, dream_month_filter],
            outputs=[dream_date_dropdown]
        )

        dream_date_dropdown.input(
            fn=ui_handlers.handle_dream_journal_selection_from_dropdown,
            inputs=[current_room_name, dream_date_dropdown],
            outputs=[dream_detail_text]
        )

        # --- [Phase 14] Episodic Memory Browser Events ---
        refresh_episodic_button.click(
            fn=ui_handlers.handle_refresh_episodic_entries,
            inputs=[current_room_name],
            outputs=[episodic_date_dropdown, episodic_detail_text, episodic_year_filter, episodic_month_filter]
        )

        show_latest_episodic_button.click(
            fn=ui_handlers.handle_show_latest_episodic,
            inputs=[current_room_name],
            outputs=[episodic_date_dropdown, episodic_detail_text, episodic_year_filter, episodic_month_filter]
        )

        episodic_year_filter.input(
            fn=ui_handlers.handle_episodic_filter_change,
            inputs=[current_room_name, episodic_year_filter, episodic_month_filter],
            outputs=[episodic_date_dropdown]
        )

        episodic_month_filter.input(
            fn=ui_handlers.handle_episodic_filter_change,
            inputs=[current_room_name, episodic_year_filter, episodic_month_filter],
            outputs=[episodic_date_dropdown]
        )

        # Twitter外部接続UIは退避中のため、認証方式切替/接続テストイベントは登録しない。

        episodic_date_dropdown.input(
            fn=ui_handlers.handle_episodic_selection_from_dropdown,
            inputs=[current_room_name, episodic_date_dropdown],
            outputs=[episodic_detail_text]
        )

        # --- 📌 Entity Memory Events ---
        refresh_entity_button.click(
            fn=ui_handlers.handle_refresh_entity_list,
            inputs=[current_room_name],
            outputs=[entity_dropdown, merge_target_entity_dropdown, entity_content_editor, entity_metadata_editor]
        )

        entity_dropdown.input(
            fn=ui_handlers.handle_entity_selection_change,
            inputs=[current_room_name, entity_dropdown],
            outputs=[entity_content_editor, entity_metadata_editor, merge_target_entity_dropdown]
        )

        save_entity_button.click(
            fn=ui_handlers.handle_save_entity_memory,
            inputs=[current_room_name, entity_dropdown, entity_content_editor],
            outputs=[entity_metadata_editor, entity_index_viewer]
        ).then(fn=lambda: gr.Info("保存しました"), outputs=None)

        delete_entity_button.click(
            fn=ui_handlers.handle_delete_entity_memory,
            inputs=[current_room_name, entity_dropdown],
            outputs=[entity_dropdown, merge_target_entity_dropdown, entity_content_editor, entity_metadata_editor, entity_index_viewer]
        )

        dormant_entity_button.click(
            fn=ui_handlers.handle_mark_entity_dormant,
            inputs=[current_room_name, entity_dropdown],
            outputs=[entity_metadata_editor, entity_index_viewer]
        )

        restore_entity_button.click(
            fn=ui_handlers.handle_restore_entity_memory,
            inputs=[current_room_name, entity_dropdown],
            outputs=[entity_metadata_editor, entity_index_viewer]
        )

        merge_entity_button.click(
            fn=ui_handlers.handle_merge_entity_into_target,
            inputs=[current_room_name, entity_dropdown, merge_target_entity_dropdown],
            outputs=[entity_dropdown, merge_target_entity_dropdown, entity_metadata_editor, entity_index_viewer]
        )

        entity_merge_candidate_load_button.click(
            fn=ui_handlers.refresh_entity_merge_candidates,
            inputs=[current_room_name],
            outputs=[
                entity_merge_candidate_df,
                entity_merge_candidate_dropdown,
                entity_merge_candidate_status,
                entity_merge_candidate_note,
                entity_merge_keep_preview,
                entity_merge_source_preview,
            ]
        )

        entity_merge_candidate_dropdown.input(
            fn=ui_handlers.select_entity_merge_candidate,
            inputs=[current_room_name, entity_merge_candidate_dropdown],
            outputs=[
                entity_merge_candidate_note,
                entity_merge_keep_preview,
                entity_merge_source_preview,
            ]
        )

        entity_merge_approve_button.click(
            fn=ui_handlers.approve_entity_merge_candidate,
            inputs=[current_room_name, entity_merge_candidate_dropdown],
            outputs=[
                entity_merge_candidate_df,
                entity_merge_candidate_dropdown,
                entity_merge_candidate_status,
                entity_merge_candidate_note,
                entity_merge_keep_preview,
                entity_merge_source_preview,
                entity_dropdown,
                merge_target_entity_dropdown,
                entity_content_editor,
                entity_metadata_editor,
                entity_index_viewer,
            ]
        )

        entity_merge_dismiss_button.click(
            fn=ui_handlers.dismiss_entity_merge_candidate,
            inputs=[current_room_name, entity_merge_candidate_dropdown],
            outputs=[
                entity_merge_candidate_df,
                entity_merge_candidate_dropdown,
                entity_merge_candidate_status,
                entity_merge_candidate_note,
                entity_merge_keep_preview,
                entity_merge_source_preview,
                entity_dropdown,
                merge_target_entity_dropdown,
                entity_content_editor,
                entity_metadata_editor,
                entity_index_viewer,
            ]
        )

        show_entity_index_button.click(
            fn=ui_handlers.handle_show_entity_index,
            inputs=[current_room_name],
            outputs=[entity_index_viewer]
        )

        # --- 手動圧縮ボタン ---
        compress_episodes_button.click(
            fn=ui_handlers.handle_compress_episodes,
            inputs=[current_room_name, current_api_key_name_state],
            outputs=[compress_episodes_status]
        )



        # --- エンベディングプロバイダ設定（統合後） ---
        internal_embedding_provider.input(
            fn=ui_handlers.handle_embedding_mode_change,
            inputs=[current_room_name, internal_embedding_provider],
            outputs=None
        )

        save_core_memory_button.click(
            fn=ui_handlers.handle_save_core_memory,
            inputs=[current_room_name, core_memory_editor, room_dropdown, core_memory_editor_room, is_switching_room],
            outputs=None,
        )
        reload_core_memory_button.click(
            fn=ui_handlers.handle_reload_core_memory_for_editor,
            inputs=[room_dropdown],
            outputs=[core_memory_editor, core_memory_editor_room]
        )
        init_purpose_profile_button.click(
            fn=ui_handlers.handle_init_purpose_profile,
            inputs=[current_room_name],
            outputs=[purpose_profile_editor, purpose_profile_status]
        )
        save_purpose_profile_button.click(
            fn=ui_handlers.handle_save_purpose_profile,
            inputs=[current_room_name, purpose_profile_editor],
            outputs=[purpose_profile_editor, purpose_profile_status]
        )
        reload_purpose_profile_button.click(
            fn=ui_handlers.handle_reload_purpose_profile,
            inputs=[current_room_name],
            outputs=[purpose_profile_editor, purpose_profile_status]
        )
        approve_purpose_change_button.click(
            fn=ui_handlers.handle_approve_purpose_change,
            inputs=[current_room_name, purpose_proposal_id_input],
            outputs=[purpose_profile_editor, purpose_profile_status]
        )
        discard_purpose_change_button.click(
            fn=ui_handlers.handle_discard_purpose_change,
            inputs=[current_room_name, purpose_proposal_id_input],
            outputs=[purpose_profile_editor, purpose_profile_status]
        )


        # [v21] 画像生成後に背景CSSも更新
        generate_scenery_image_button.click(
            fn=ui_handlers.handle_generate_or_regenerate_scenery_image,
            inputs=[current_room_name, api_key_dropdown, scenery_style_radio],
            outputs=[scenery_image_display]
        ).then(
            fn=ui_handlers.handle_refresh_background_css,
            inputs=[current_room_name],
            outputs=[style_injector]
        )
        # [v21] カスタム画像登録後に背景CSSも更新
        register_custom_scenery_button.click(
            fn=ui_handlers.handle_register_custom_scenery,
            inputs=[current_room_name, api_key_dropdown, custom_scenery_location_dropdown, custom_scenery_season_dropdown, custom_scenery_time_dropdown, custom_scenery_image_upload],
            outputs=[current_scenery_display, scenery_image_display]
        ).then(
            fn=ui_handlers.handle_refresh_background_css,
            inputs=[current_room_name],
            outputs=[style_injector]
        )
        # audio_player.stop(fn=lambda: gr.update(visible=False), inputs=None, outputs=[audio_player])
        # audio_player.pause(fn=lambda: gr.update(visible=True), inputs=None, outputs=[audio_player])

        # ワールドビルダーは world_settings.txt と Code editor の更新が重いため、
        # タブ選択時の自動ロードは行わない。必要時はRAWエディタの再読み込みボタンで更新する。
        load_world_builder_button.click(
            fn=ui_handlers.handle_world_builder_load,
            inputs=[current_room_name],
            outputs=[world_data_state, area_selector, world_settings_raw_editor, place_selector]
        ).then(
            # ボタンクリック後に content_editor を直接初期化（連鎖イベントの二重発火を回避）
            fn=ui_handlers.handle_wb_place_select,
            inputs=[world_data_state, area_selector, place_selector],
            outputs=[content_editor, save_button_row, delete_place_button, world_place_binding],
            show_progress="hidden"
        )
        area_selector.input(
            fn=ui_handlers.handle_wb_area_select,
            inputs=[world_data_state, area_selector],
            outputs=[place_selector],
            show_progress="hidden"  # 連鎖更新時のローディング表示を抑制
        ).then(
            # .input はプログラム更新で発火しないため、エリア選択の後続読込を明示する。
            fn=ui_handlers.handle_wb_place_select,
            inputs=[world_data_state, area_selector, place_selector],
            outputs=[content_editor, save_button_row, delete_place_button, world_place_binding],
            show_progress="hidden",
        )
        place_selector.input(
            fn=ui_handlers.handle_wb_place_select,
            inputs=[world_data_state, area_selector, place_selector],
            outputs=[content_editor, save_button_row, delete_place_button, world_place_binding],
            show_progress="hidden"  # 連鎖更新時のローディング表示を抑制
        )
        save_button.click(
            fn=ui_handlers.handle_wb_save,
            inputs=[current_room_name, world_data_state, area_selector, place_selector, content_editor, world_place_binding],
            outputs=[world_data_state, world_settings_raw_editor, location_dropdown, world_place_binding]
        )
        delete_place_button.click(
            fn=ui_handlers.handle_wb_delete_place,
            inputs=[current_room_name, world_data_state, area_selector, place_selector],
            outputs=[world_data_state, area_selector, place_selector, content_editor, save_button_row, delete_place_button, world_settings_raw_editor, location_dropdown, world_place_binding]
        )
        add_area_button.click(
            fn=lambda: ("area", gr.update(visible=True), "#### 新しいエリアの作成"),
            outputs=[new_item_type, new_item_form, new_item_form_title]
        )
        add_place_button.click(
            fn=ui_handlers.handle_wb_add_place_button_click,
            inputs=[area_selector],
            outputs=[new_item_type, new_item_form, new_item_form_title]
        )
        confirm_add_button.click(
            fn=ui_handlers.handle_wb_confirm_add,
            inputs=[current_room_name, world_data_state, area_selector, new_item_type, new_item_name],
            outputs=[world_data_state, area_selector, place_selector, new_item_form, new_item_name, world_settings_raw_editor, location_dropdown,
                     content_editor, save_button_row, delete_place_button, world_place_binding]
        )
        cancel_add_button.click(
            fn=lambda: (gr.update(visible=False), ""),
            outputs=[new_item_form, new_item_name]
        )

        # --- アバターアップロード機能のイベント接続 ---

        # 3. アバターモード切り替えイベント
        avatar_mode_radio.input(
            fn=ui_handlers.handle_avatar_mode_change,
            inputs=[current_room_name, avatar_mode_radio],
            outputs=[profile_image_display, expressions_html]
        )

        # 5. 表情差分管理イベント
        # アコーディオンが開かれたら表情リストを読み込む
        expression_management_accordion.expand(
            fn=ui_handlers.refresh_expressions_list,
            inputs=[current_room_name],
            outputs=[expressions_html]
        )

        # 表情追加ボタン
        add_expression_button.click(
            fn=ui_handlers.handle_add_expression,
            inputs=[current_room_name, expression_target_dropdown],
            outputs=[expressions_html, expression_target_dropdown]
        )

        # 表情ファイルアップロード
        expression_file_upload.upload(
            fn=ui_handlers.handle_expression_file_upload,
            inputs=[expression_file_upload, current_room_name, expression_target_dropdown],
            outputs=[expressions_html, expression_target_dropdown]
        )

        # 表情削除ボタン
        delete_expression_button.click(
            fn=ui_handlers.handle_delete_expression,
            inputs=[current_room_name, expression_target_dropdown],
            outputs=[expressions_html, expression_target_dropdown]
        )

        # 6. アバター自動待機化タイマー
        auto_idle_timer.tick(
            fn=lambda r: (ui_handlers.get_avatar_html(r, state="neutral"), gr.update(active=False)),
            inputs=[current_room_name],
            outputs=[profile_image_display, auto_idle_timer]
        )

        world_builder_raw_outputs = [
            world_data_state,
            area_selector,
            place_selector,
            world_settings_raw_editor,
            location_dropdown, content_editor, save_button_row, delete_place_button, world_place_binding
        ]

        save_raw_button.click(
            fn=ui_handlers.handle_save_world_settings_raw,
            inputs=[current_room_name, world_settings_raw_editor, world_data_state],
            outputs=world_builder_raw_outputs
        )
        reload_raw_button.click(
            fn=ui_handlers.handle_reload_world_settings_raw,
            inputs=[current_room_name],
            outputs=world_builder_raw_outputs
        )

        # --- 会話ログ管理のイベント接続 ---
        # Gradio 6ではログ管理タブを開いただけでRAWログ/プレビュー/バックアップ一覧を
        # 同時ロードすると固まりやすい。タブ選択時の自動ロードは行わず、
        # 「リスト更新」「再読込」「一覧を更新」ボタンに分離する。

        # 保存ボタン: ログを保存してチャット表示・プレビューを更新 → 最下部にスクロール
        save_chat_log_button.click(
            fn=ui_handlers.handle_save_chat_log_raw,
            inputs=[
                current_room_name,
                chat_log_raw_editor,
                api_history_limit_state,
                room_add_timestamp_checkbox,
                room_display_thoughts_checkbox,
                screenshot_mode_checkbox,
                redaction_rules_state,
                chat_log_month_dropdown
            ],
            outputs=[chat_log_raw_editor, chatbot_display, current_log_map_state, chat_log_preview_chatbot]
        ).then(
            fn=None,
            inputs=None,
            outputs=None,
            js="""
            () => {
                setTimeout(() => {
                    const editor = document.querySelector('#chat_log_raw_editor .cm-scroller');
                    if (editor) {
                        editor.scrollTop = editor.scrollHeight;
                    }
                }, 100);
            }
            """
        )

        # --- [NEW] バックアップ・復元のイベント配線 ---
        manual_backup_button.click(
            fn=ui_handlers.handle_manual_backup,
            inputs=[current_room_name],
            outputs=[restore_backup_dropdown, backup_status_markdown]
        )
        restore_backup_button.click(
            fn=ui_handlers.handle_restore_from_backup,
            inputs=[current_room_name, restore_backup_dropdown],
            outputs=[restore_backup_dropdown, backup_status_markdown]
        )
        refresh_backup_list_button.click(
            fn=ui_handlers.handle_refresh_backup_list,
            inputs=[current_room_name],
            outputs=[restore_backup_dropdown]
        )
        # 再読込ボタン: 最後に保存した内容を読み込む → 最下部にスクロール
        reload_chat_log_button.click(
            fn=ui_handlers.handle_reload_chat_log_raw,
            inputs=[
                current_room_name,
                chat_log_month_dropdown,
                room_add_timestamp_checkbox,
                room_display_thoughts_checkbox,
                screenshot_mode_checkbox,
                redaction_rules_state
            ],
            outputs=[chat_log_raw_editor, chat_log_preview_chatbot]
        ).then(
            fn=None,
            inputs=None,
            outputs=None,
            js="""
            () => {
                setTimeout(() => {
                    const editor = document.querySelector('#chat_log_raw_editor .cm-scroller');
                    if (editor) {
                        editor.scrollTop = editor.scrollHeight;
                    }
                }, 100);
            }
            """
        )

        # 月選択ドロップダウン変更時
        chat_log_month_dropdown.change(
            fn=ui_handlers.handle_load_chat_log_raw,
            inputs=[
                current_room_name,
                chat_log_month_dropdown,
                room_add_timestamp_checkbox,
                room_display_thoughts_checkbox,
                screenshot_mode_checkbox,
                redaction_rules_state
            ],
            outputs=[chat_log_raw_editor, chat_log_preview_chatbot]
        ).then(
            fn=None,
            inputs=None,
            outputs=None,
            js="""
            () => {
                setTimeout(() => {
                    const editor = document.querySelector('#chat_log_raw_editor .cm-scroller');
                    if (editor) {
                        editor.scrollTop = editor.scrollHeight;
                    }
                }, 100);
            }
            """
        )

        # リスト更新ボタン
        refresh_chat_log_months_button.click(
            fn=ui_handlers.handle_refresh_chat_log_months,
            inputs=[current_room_name],
            outputs=[chat_log_month_dropdown]
        )

        # 検索ボタン
        chat_log_search_button.click(
            fn=ui_handlers.handle_search_chat_log_keyword,
            inputs=[current_room_name, chat_log_search_textbox],
            outputs=[chat_log_month_dropdown]
        ).then(
            # 検索後に（もしヒットして選択値が変わっていれば）その月のログを読み込む
            fn=ui_handlers.handle_load_chat_log_raw,
            inputs=[
                current_room_name,
                chat_log_month_dropdown,
                room_add_timestamp_checkbox,
                room_display_thoughts_checkbox,
                screenshot_mode_checkbox,
                redaction_rules_state
            ],
            outputs=[chat_log_raw_editor, chat_log_preview_chatbot]
        ).then(
            fn=None,
            inputs=None,
            outputs=None,
            js="""
            () => {
                setTimeout(() => {
                    const editor = document.querySelector('#chat_log_raw_editor .cm-scroller');
                    if (editor) {
                        editor.scrollTop = editor.scrollHeight;
                    }
                }, 100);
            }
            """
        )

        # 検索ボックスでEnterキーを押した時も同様
        chat_log_search_textbox.submit(
            fn=ui_handlers.handle_search_chat_log_keyword,
            inputs=[current_room_name, chat_log_search_textbox],
            outputs=[chat_log_month_dropdown]
        ).then(
            fn=ui_handlers.handle_load_chat_log_raw,
            inputs=[
                current_room_name,
                chat_log_month_dropdown,
                room_add_timestamp_checkbox,
                room_display_thoughts_checkbox,
                screenshot_mode_checkbox,
                redaction_rules_state
            ],
            outputs=[chat_log_raw_editor, chat_log_preview_chatbot]
        )

        clear_debug_console_button.click(
            fn=lambda: ("", ""),
            outputs=[debug_console_state, debug_console_output]
        )
        # --- Attachment Management Event Handlers ---
        refresh_attachments_button.click(
            fn=ui_handlers.handle_attachment_tab_load,
            inputs=[current_room_name],
            outputs=[attachments_df, active_attachments_state, active_attachments_display]
        )

        attachments_df.select(
            fn=ui_handlers.handle_attachment_selection,
            inputs=[current_room_name, attachments_df, active_attachments_state],
            outputs=[active_attachments_state, active_attachments_display, selected_attachment_index_state],
            show_progress=False
        )

        delete_attachment_button.click(
            fn=ui_handlers.handle_delete_attachment,
            inputs=[current_room_name, selected_attachment_index_state, active_attachments_state],
            outputs=[attachments_df, selected_attachment_index_state, active_attachments_state, active_attachments_display]
        )

        open_attachments_folder_button.click(
            fn=ui_handlers.handle_open_attachments_folder,
            inputs=[current_room_name],
            outputs=None
        )

        # --- 書き置き機能 Event Handlers ---
        save_user_memo_button.click(
            fn=ui_handlers.handle_save_user_memo,
            inputs=[current_room_name, user_memo_textbox],
            outputs=None
        )
        clear_user_memo_button.click(
            fn=ui_handlers.handle_clear_user_memo,
            inputs=[current_room_name],
            outputs=[user_memo_textbox]
        )
        letterbox_open_button.click(
            fn=ui_handlers.refresh_letterbox,
            inputs=[current_room_name],
            outputs=[
                letterbox_df,
                letterbox_dropdown,
                letterbox_status,
                letterbox_meta,
                letterbox_body,
            ],
            show_progress="hidden",
        )
        letterbox_dropdown.change(
            fn=ui_handlers.select_letterbox_letter,
            inputs=[current_room_name, letterbox_dropdown],
            outputs=[
                letterbox_df,
                letterbox_dropdown,
                letterbox_status,
                letterbox_meta,
                letterbox_body,
            ],
            show_progress="hidden",
        )
        letterbox_delete_button.click(
            fn=None,
            inputs=None,
            outputs=[letterbox_delete_confirmed_state],
            js="() => confirm('選択中の手紙を削除しますか？この操作は元に戻せません。')"
        )
        letterbox_delete_confirmed_state.change(
            fn=ui_handlers.handle_delete_letterbox_letter,
            inputs=[letterbox_delete_confirmed_state, current_room_name, letterbox_dropdown],
            outputs=[
                letterbox_df,
                letterbox_dropdown,
                letterbox_status,
                letterbox_meta,
                letterbox_body,
                letterbox_delete_confirmed_state,
            ],
            show_progress="hidden",
        )

        # --- ChatGPT Importer Event Handlers ---
        chatgpt_import_file.upload(
            fn=ui_handlers.handle_chatgpt_file_upload,
            inputs=[chatgpt_import_file],
            outputs=[chatgpt_thread_dropdown, chatgpt_import_form, chatgpt_thread_choices_state]
        )

        chatgpt_thread_dropdown.change(
            fn=ui_handlers.handle_chatgpt_thread_selection,
            inputs=[chatgpt_thread_choices_state, chatgpt_thread_dropdown],
            outputs=[chatgpt_room_name_textbox]
        )


        chatgpt_import_button.click(
            fn=ui_handlers.handle_chatgpt_import_button_click,
            inputs=[
                chatgpt_import_file,
                chatgpt_thread_dropdown,
                chatgpt_room_name_textbox,
                chatgpt_user_name_textbox
            ],
            outputs=[
                chatgpt_import_file,
                chatgpt_import_form,
                room_dropdown,
                manage_room_selector,
                alarm_room_dropdown,
                timer_room_dropdown
            ]
        )

        # --- Claude Importer Event Handlers ---
        claude_import_file.upload(
            fn=ui_handlers.handle_claude_file_upload,
            inputs=[claude_import_file],
            outputs=[claude_thread_dropdown, claude_import_form, claude_thread_choices_state]
        )

        claude_thread_dropdown.change(
            fn=ui_handlers.handle_claude_thread_selection,
            inputs=[claude_thread_choices_state, claude_thread_dropdown],
            outputs=[claude_room_name_textbox]
        )

        claude_import_button.click(
            fn=ui_handlers.handle_claude_import_button_click,
            inputs=[
            claude_import_file,
            claude_thread_dropdown,
            claude_room_name_textbox,
            claude_user_name_textbox
            ],
            outputs=[
            claude_import_file,
            claude_import_form,
            room_dropdown,
            manage_room_selector,
            alarm_room_dropdown,
            timer_room_dropdown
            ]
        )

        # --- Generic Importer Event Handlers ---
        generic_import_file.upload(
            fn=ui_handlers.handle_generic_file_upload,
            inputs=[generic_import_file],
            outputs=[
            generic_import_form,
            generic_room_name_textbox,
            generic_user_name_textbox,
            generic_user_header_textbox,
            generic_agent_header_textbox
            ]
        )

        generic_import_button.click(
            fn=ui_handlers.handle_generic_import_button_click,
            inputs=[
            generic_import_file,
            generic_room_name_textbox,
            generic_user_name_textbox,
            generic_user_header_textbox,
            generic_agent_header_textbox
            ],
            outputs=[
            generic_import_file,
            generic_import_form,
            room_dropdown,
            manage_room_selector,
            alarm_room_dropdown,
            timer_room_dropdown
            ]
        )

        # --- Theme Management Event Handlers ---
        theme_tab.select(
            fn=ui_handlers.handle_theme_tab_load,
            inputs=None,
            outputs=[theme_selector, theme_preview_light, theme_preview_dark]
        ).then(
            fn=ui_handlers.handle_room_theme_reload,
            inputs=[room_dropdown],
            outputs=[
                room_theme_enabled_checkbox,  # 個別テーマのオンオフ
                chat_style_radio, font_size_slider, line_height_slider,
                # 基本配色
                theme_primary_picker, theme_secondary_picker, theme_background_picker,
                theme_text_picker, theme_accent_soft_picker,
                # 詳細設定
                theme_input_bg_picker, theme_input_border_picker, theme_code_bg_picker,
                theme_subdued_text_picker,
                theme_button_bg_picker, theme_button_hover_picker,
                theme_stop_button_bg_picker, theme_stop_button_hover_picker,
                theme_checkbox_off_picker, theme_table_bg_picker, theme_radio_label_picker, theme_dropdown_list_bg_picker,
                theme_ui_opacity_slider,
                # 背景画像設定
                theme_bg_image_picker, theme_bg_opacity_slider, theme_bg_blur_slider,
                theme_bg_size_dropdown, theme_bg_position_dropdown, theme_bg_repeat_dropdown,
                theme_bg_custom_width, theme_bg_radius_slider, theme_bg_mask_blur_slider,
                theme_bg_overlay_checkbox,
                theme_bg_src_mode,
                # Sync設定
                theme_bg_sync_opacity_slider, theme_bg_sync_blur_slider,
                theme_bg_sync_size_dropdown, theme_bg_sync_position_dropdown, theme_bg_sync_repeat_dropdown,
                theme_bg_sync_custom_width, theme_bg_sync_radius_slider, theme_bg_sync_mask_blur_slider,
                theme_bg_sync_overlay_checkbox,
                # CSS注入
                style_injector
            ]
        )

        theme_selector.change(
            fn=ui_handlers.handle_theme_selection,
            inputs=[theme_selector],
            outputs=[
                theme_preview_light, theme_preview_dark,
                primary_hue_picker, secondary_hue_picker, neutral_hue_picker,
                font_dropdown, save_theme_button, export_theme_button
            ]
        )

        save_theme_button.click(
            fn=ui_handlers.handle_save_custom_theme,
            inputs=[
                custom_theme_name_input, primary_hue_picker,
                secondary_hue_picker, neutral_hue_picker, font_dropdown
            ],
            outputs=[theme_selector, custom_theme_name_input]
        )

        export_theme_button.click(
            fn=ui_handlers.handle_export_theme_to_file,
            inputs=[
                custom_theme_name_input, primary_hue_picker,
                secondary_hue_picker, neutral_hue_picker, font_dropdown
            ],
            outputs=[custom_theme_name_input]
        )

        apply_theme_button.click(
            fn=ui_handlers.handle_apply_theme,
            inputs=[theme_selector],
            outputs=None
        )

        backup_rotation_count_number.change(
            fn=ui_handlers.handle_save_backup_rotation_count,
            inputs=[backup_rotation_count_number],
            outputs=[common_settings_status]
        )

        log_backup_rotation_count_number.change(
            fn=ui_handlers.handle_save_log_backup_rotation_count,
            inputs=[log_backup_rotation_count_number],
            outputs=[common_settings_status]
        )

        periodic_backup_interval_dropdown.change(
            fn=ui_handlers.handle_periodic_backup_interval_change,
            inputs=[periodic_backup_interval_dropdown],
            outputs=[common_settings_status]
        )

        open_backup_folder_button.click(
            fn=ui_handlers.handle_open_backup_folder,
            inputs=[current_room_name],
            outputs=None
        )

        # --- [v6: 時間連動情景更新イベント] ---
        # 時間設定UIのいずれかの値が変更されたら、新しい統合ハンドラを呼び出す
        time_setting_inputs = [
            current_room_name,
            current_api_key_name_state,
            time_mode_radio,
            fixed_season_dropdown,
            fixed_time_of_day_dropdown
        ]
        time_setting_outputs = [
            current_scenery_display,
            scenery_image_display
        ]

        # 1. モードが切り替わった時
        time_mode_radio.input(
            fn=ui_handlers.handle_time_settings_change_and_update_scenery,
            inputs=time_setting_inputs,
            outputs=time_setting_outputs,
            show_progress="hidden"
        ).then(
            # その後、UIの表示/非表示を切り替える
            fn=ui_handlers.handle_time_mode_change,
            inputs=[time_mode_radio],
            outputs=[fixed_time_controls]
        )

        # 2. 固定モードの季節が変更された時
        fixed_season_dropdown.input(
            fn=ui_handlers.handle_time_settings_change_and_update_scenery,
            inputs=time_setting_inputs,
            outputs=time_setting_outputs,
            show_progress="hidden"
        )

        # 3. 固定モードの時間帯が変更された時
        fixed_time_of_day_dropdown.input(
            fn=ui_handlers.handle_time_settings_change_and_update_scenery,
            inputs=time_setting_inputs,
            outputs=time_setting_outputs,
            show_progress="hidden"
        )

        # 4. 保存ボタンが押された時（念のため残すが、主役はchangeイベント）
        save_time_settings_button.click(
            fn=ui_handlers.handle_time_settings_change_and_update_scenery,
            inputs=time_setting_inputs,
            outputs=time_setting_outputs,
            show_progress="hidden"
        )

        # --- [v7: 情景システム ON/OFF イベント] ---
        enable_scenery_system_checkbox.input(
            fn=ui_handlers.handle_enable_scenery_system_change,
            inputs=[enable_scenery_system_checkbox],
            outputs=[profile_scenery_accordion, room_send_scenery_checkbox]
        )

        # フォルダを開くボタンのイベント
        open_room_folder_button.click(
            fn=ui_handlers.handle_open_room_folder,
            inputs=[manage_folder_name_display], # 管理タブで選択されているルームのフォルダ名
            outputs=None
        )
        open_audio_folder_button.click(
            fn=ui_handlers.handle_open_audio_folder,
            inputs=[current_room_name], # 現在チャット中のルーム名
            outputs=None
        )

        # --- Knowledge Tab Event Handlers ---
        knowledge_refresh_button.click(
            fn=ui_handlers.handle_knowledge_tab_load,
            inputs=[current_room_name],
            outputs=[knowledge_file_list, knowledge_file_dropdown, knowledge_status_output],
            show_progress="hidden",
            queue=False
        )

        knowledge_upload_button.upload(
            fn=ui_handlers.handle_knowledge_file_upload,
            inputs=[current_room_name, knowledge_upload_button],
            outputs=[knowledge_file_list, knowledge_file_dropdown, knowledge_status_output]
        )

        knowledge_delete_button.click(
            fn=ui_handlers.handle_knowledge_file_delete,
            inputs=[current_room_name, knowledge_file_dropdown],
            outputs=[knowledge_file_list, knowledge_file_dropdown, knowledge_status_output]
        )

        knowledge_reindex_button.click(
            fn=ui_handlers.handle_knowledge_reindex,
            inputs=[current_room_name, current_api_key_name_state],
            outputs=[knowledge_status_output, knowledge_reindex_button]
        )

        skill_refresh_button.click(
            fn=ui_handlers.handle_skills_refresh,
            inputs=[current_room_name],
            outputs=[skill_list_html, skill_selector, skill_status],
            show_progress="hidden",
            queue=False
        )
        skill_selector.change(
            fn=ui_handlers.handle_skill_select,
            inputs=[current_room_name, skill_selector],
            outputs=[skill_scope, skill_id, skill_editor, skill_status],
            show_progress="hidden",
            queue=False
        )
        skill_new_button.click(
            fn=ui_handlers.handle_skill_new_template,
            inputs=[skill_scope],
            outputs=[skill_scope, skill_id, skill_editor, skill_status],
            show_progress="hidden",
            queue=False
        )
        skill_save_button.click(
            fn=ui_handlers.handle_skill_save,
            inputs=[current_room_name, skill_selector, skill_scope, skill_id, skill_editor],
            outputs=[skill_list_html, skill_selector, skill_status],
            show_progress="hidden",
            queue=False
        )
        skill_delete_button.click(
            fn=ui_handlers.handle_skill_delete,
            inputs=[current_room_name, skill_selector],
            outputs=[skill_list_html, skill_selector, skill_scope, skill_id, skill_editor, skill_status],
            show_progress="hidden",
            queue=False
        )

        memory_reindex_button.click(
            fn=ui_handlers.handle_memory_reindex,
            inputs=[current_room_name, current_api_key_name_state],
            outputs=[memory_reindex_status, memory_reindex_button]
        )

        full_reindex_button.click(
            fn=ui_handlers.handle_full_reindex,
            inputs=[current_room_name, current_api_key_name_state],
            outputs=[memory_reindex_status, memory_reindex_button] # 既存のステータスとボタンを共有
        )

        current_log_reindex_button.click(
            fn=ui_handlers.handle_current_log_reindex,
            inputs=[current_room_name, current_api_key_name_state],
            outputs=[current_log_reindex_status, current_log_reindex_button]
        )

        # メンテナンスアコーディオン展開時に、保存済みの最終実行日時を遅延ロード
        maintenance_accordion.expand(
            fn=ui_handlers.handle_maintenance_accordion_load,
            inputs=[current_room_name, current_api_key_name_state],
            outputs=[episodic_update_status, dream_status_display,
                     memory_reindex_status, current_log_reindex_status,
                     compress_episodes_status, sleep_maintenance_status_display],
            show_progress="hidden"
        )

        manual_sleep_maintenance_button.click(
            fn=ui_handlers.handle_manual_sleep_maintenance,
            inputs=[current_room_name, current_api_key_name_state],
            outputs=[manual_sleep_maintenance_button, sleep_maintenance_status_display]
        )

        refresh_sleep_maintenance_status_button.click(
            fn=ui_handlers.handle_refresh_sleep_maintenance_status,
            inputs=[current_room_name],
            outputs=[sleep_maintenance_status_display],
            show_progress="hidden"
        )

        manual_dream_button.click(
            fn=ui_handlers.handle_manual_dreaming,
            inputs=[current_room_name, current_api_key_name_state],
            outputs=[manual_dream_button, dream_status_display]
        )

        manual_insight_button.click(
            fn=ui_handlers.handle_manual_insight_only,
            inputs=[current_room_name, current_api_key_name_state],
            outputs=[manual_insight_button, dream_status_display]
        )

        food_attach_button.click(
            fn=ui_handlers.handle_food_attach,
            inputs=[food_use_item_dropdown, current_room_name],
            outputs=[food_use_status, unified_inventory_df, food_use_item_dropdown]
        ).then(
            fn=ui_handlers.update_api_history_limit_state_and_reload_chat,
            inputs=[
                room_api_history_limit_dropdown,
                current_room_name,
                room_add_timestamp_checkbox,
                room_display_thoughts_checkbox,
                screenshot_mode_checkbox,
                redaction_rules_state,
                is_switching_room
            ],
            outputs=[api_history_limit_state, chatbot_display, current_log_map_state]
        )

        food_consume_button.click(
            fn=ui_handlers.handle_food_consume,
            inputs=[food_use_item_dropdown, current_room_name],
            outputs=[food_use_status, unified_inventory_df, food_use_item_dropdown, food_use_item_image_preview, chat_input_multimodal]
        ).then(
            fn=ui_handlers.update_api_history_limit_state_and_reload_chat,
            inputs=[
                room_api_history_limit_dropdown,
                current_room_name,
                room_add_timestamp_checkbox,
                room_display_thoughts_checkbox,
                screenshot_mode_checkbox,
                redaction_rules_state,
                is_switching_room
            ],
            outputs=[api_history_limit_state, chatbot_display, current_log_map_state]
        )

        # アイテム選択変更時のプレビュー更新
        food_use_item_dropdown.change(
            fn=ui_handlers.handle_food_item_select,
            inputs=[food_use_item_dropdown, current_room_name],
            outputs=[food_use_item_image_preview]
        )

        # --- 統合インベントリ イベントハンドラー ---
        inventory_item_dropdown.change(
            fn=ui_handlers.handle_inventory_item_selection,
            inputs=[inventory_item_dropdown],
            outputs=[inventory_selected_idx, inventory_selected_item_id, inventory_status],
            show_progress="hidden",
            queue=False
        )

        inventory_target_radio.change(
            fn=ui_handlers.handle_refresh_unified_inventory_with_selector,
            inputs=[current_room_name, inventory_target_radio],
            outputs=[unified_inventory_df, inventory_item_dropdown],
            show_progress="hidden",
            queue=False
        )

        inventory_refresh_btn.click(
            fn=ui_handlers.handle_refresh_unified_inventory_with_selector,
            inputs=[current_room_name, inventory_target_radio],
            outputs=[unified_inventory_df, inventory_item_dropdown],
            show_progress="hidden",
            queue=False
        )

        inventory_edit_btn.click(
            fn=ui_handlers.handle_inventory_edit_to_creation_form,
            inputs=[current_room_name, inventory_selected_item_id, inventory_target_radio],
            outputs=[
                item_sub_tabs, item_creation_tabs, inventory_status,
                std_item_name_input, std_item_image_input, std_item_category_input, std_item_amount_input, std_item_base_info,
                std_item_appearance_desc, std_item_appearance_color, std_item_appearance_design,
                std_item_texture, std_item_weight, std_item_temp,
                std_item_flavor_text, std_item_raw_json_state, std_item_status,
                food_item_name_input, food_item_image_input, food_item_category_input, food_item_amount_input, food_item_base_info,
                food_sweetness, food_saltiness, food_sourness, food_bitterness, food_umami, food_taste_description,
                food_temp, food_astringency, food_viscosity, food_weight, food_phys_description,
                food_time_top, food_time_middle, food_time_last,
                food_syn_color, food_syn_emotion, food_syn_landscape,
                food_flavor_text, food_raw_json_state, food_item_status
            ],
            show_progress="hidden",
            queue=False
        )

        inventory_copy_btn.click(
            fn=ui_handlers.handle_inventory_copy,
            inputs=[current_room_name, inventory_target_radio, inventory_selected_idx, inventory_item_dropdown, inventory_selected_item_id],
            outputs=[inventory_status, unified_inventory_df],
            show_progress="hidden",
            queue=False
        )

        inventory_delete_btn.click(
            fn=ui_handlers.handle_inventory_delete,
            inputs=[current_room_name, inventory_target_radio, inventory_selected_idx, inventory_item_dropdown, inventory_selected_item_id],
            outputs=[inventory_status, unified_inventory_df],
            show_progress="hidden",
            queue=False
        )

        inventory_transfer_btn.click(
            fn=ui_handlers.handle_inventory_transfer,
            inputs=[current_room_name, inventory_target_radio, inventory_selected_idx, inventory_item_dropdown, inventory_selected_item_id],
            outputs=[inventory_status, unified_inventory_df],
            show_progress="hidden",
            queue=False
        )

        closet_bridge_prefill_button.click(
            fn=ui_handlers.handle_prepare_closet_bridge,
            inputs=[current_room_name, inventory_target_radio, inventory_selected_item_id],
            outputs=[closet_bridge_name_input, closet_bridge_description_input, closet_bridge_tags_input, inventory_status],
            show_progress="hidden",
            queue=False
        )

        closet_scope_radio.change(
            fn=lambda scope: (
                gr.update(visible=scope == "ユーザー"),
                gr.update(visible=scope == "ペルソナ"),
            ),
            inputs=[closet_scope_radio],
            outputs=[closet_user_group, closet_persona_group],
            show_progress="hidden",
            queue=False,
        )

        user_appearance_generate_button.click(
            fn=ui_handlers.handle_generate_appearance_image,
            inputs=[
                user_appearance_target_state,
                current_room_name,
                current_api_key_name_state,
                user_appearance_extra_prompt,
                user_appearance_use_current_state,
            ],
            outputs=[user_appearance_preview, user_appearance_status],
            show_progress="hidden",
        )

        user_appearance_reset_button.click(
            fn=ui_handlers.handle_generate_appearance_image,
            inputs=[
                user_appearance_target_state,
                current_room_name,
                current_api_key_name_state,
                user_appearance_extra_prompt,
                user_appearance_reset_reference_state,
            ],
            outputs=[user_appearance_preview, user_appearance_status],
            show_progress="hidden",
        )

        persona_appearance_generate_button.click(
            fn=ui_handlers.handle_generate_appearance_image,
            inputs=[
                persona_appearance_target_state,
                current_room_name,
                current_api_key_name_state,
                persona_appearance_extra_prompt,
                persona_appearance_use_current_state,
            ],
            outputs=[persona_appearance_preview, persona_appearance_status],
            show_progress="hidden",
        )

        persona_appearance_reset_button.click(
            fn=ui_handlers.handle_generate_appearance_image,
            inputs=[
                persona_appearance_target_state,
                current_room_name,
                current_api_key_name_state,
                persona_appearance_extra_prompt,
                persona_appearance_reset_reference_state,
            ],
            outputs=[persona_appearance_preview, persona_appearance_status],
            show_progress="hidden",
        )

        current_room_name.change(
            fn=lambda room: (
                *ui_handlers.load_current_appearance_ui(room, "user"),
                *ui_handlers.load_current_appearance_ui(room, "persona"),
            ),
            inputs=[current_room_name],
            outputs=[
                user_appearance_preview,
                user_appearance_status,
                persona_appearance_preview,
                persona_appearance_status,
            ],
            show_progress="hidden",
            queue=False,
        )

        closet_bridge_register_button.click(
            fn=ui_handlers.handle_register_inventory_item_to_closet_ui,
            inputs=[
                current_room_name,
                inventory_target_radio,
                inventory_selected_item_id,
                closet_bridge_part_dropdown,
                closet_bridge_name_input,
                closet_bridge_description_input,
                closet_bridge_tags_input,
            ],
            outputs=[
                closet_catalog_html,
                closet_catalog_dropdown,
                closet_catalog_detail,
                closet_current_note_textbox,
                closet_current_outfit_markdown,
                closet_catalog_status,
            ],
            show_progress="hidden",
            queue=False
        )

        closet_catalog_refresh_button.click(
            fn=ui_handlers.load_closet_catalog_ui,
            inputs=[current_room_name],
            outputs=[
                closet_catalog_html,
                closet_catalog_dropdown,
                closet_catalog_detail,
                closet_current_note_textbox,
                closet_current_outfit_markdown,
                closet_catalog_status,
            ],
            show_progress="hidden",
            queue=False
        )

        closet_catalog_dropdown.change(
            fn=ui_handlers.handle_closet_catalog_selection,
            inputs=[current_room_name, closet_catalog_dropdown],
            outputs=[closet_selected_item_id, closet_catalog_detail],
            show_progress="hidden",
            queue=False
        )

        closet_wear_button.click(
            fn=ui_handlers.handle_wear_closet_item_ui,
            inputs=[current_room_name, closet_catalog_dropdown],
            outputs=[
                closet_catalog_html,
                closet_catalog_dropdown,
                closet_catalog_detail,
                closet_current_outfit_markdown,
                closet_catalog_status,
            ],
            show_progress="hidden",
            queue=False
        )

        closet_take_off_button.click(
            fn=ui_handlers.handle_take_off_closet_item_ui,
            inputs=[current_room_name, closet_catalog_dropdown],
            outputs=[
                closet_catalog_html,
                closet_catalog_dropdown,
                closet_catalog_detail,
                closet_current_outfit_markdown,
                closet_catalog_status,
            ],
            show_progress="hidden",
            queue=False
        )

        closet_delete_button.click(
            fn=ui_handlers.handle_delete_closet_item_ui,
            inputs=[current_room_name, closet_catalog_dropdown],
            outputs=[
                closet_catalog_html,
                closet_catalog_dropdown,
                closet_catalog_detail,
                closet_current_outfit_markdown,
                closet_catalog_status,
            ],
            show_progress="hidden",
            queue=False
        )

        closet_current_note_save_button.click(
            fn=ui_handlers.handle_save_closet_current_note_ui,
            inputs=[current_room_name, closet_current_note_textbox],
            outputs=[closet_current_outfit_markdown, closet_catalog_status],
            show_progress="hidden",
            queue=False
        )

        _user_common_outputs = [
            user_common_closet_enabled,
            user_common_closet_description,
            user_common_closet_gallery,
            user_common_closet_delete_ref_dropdown,
            user_common_closet_html,
            user_common_closet_dropdown,
            user_common_closet_detail,
            user_common_current_note,
            user_common_current_outfit,
            user_common_closet_status,
        ]
        _user_room_outputs = [
            user_room_closet_enabled,
            user_room_closet_description,
            user_room_closet_gallery,
            user_room_closet_delete_ref_dropdown,
            user_room_closet_html,
            user_room_closet_dropdown,
            user_room_closet_detail,
            user_room_current_note,
            user_room_current_outfit,
            user_room_closet_status,
        ]
        _user_room_load_outputs = [
            user_room_use_common,
            user_room_closet_enabled,
            user_room_closet_description,
            user_room_closet_gallery,
            user_room_closet_delete_ref_dropdown,
            user_room_closet_html,
            user_room_closet_dropdown,
            user_room_closet_detail,
            user_room_current_note,
            user_room_current_outfit,
            user_room_closet_status,
            user_room_closet_save_button,
        ]

        user_common_closet_save_button.click(
            fn=ui_handlers.handle_save_user_closet_profile,
            inputs=[user_common_closet_scope_state, user_common_closet_room_state, user_common_closet_enabled, user_common_closet_description],
            outputs=_user_common_outputs,
            show_progress="hidden",
            queue=False
        )
        user_common_closet_upload_button.upload(
            fn=ui_handlers.handle_add_user_reference_image,
            inputs=[user_common_closet_upload_button, user_common_closet_scope_state, user_common_closet_room_state],
            outputs=_user_common_outputs,
            show_progress="hidden",
            queue=False
        )
        user_common_closet_delete_ref_button.click(
            fn=ui_handlers.handle_remove_user_reference_image,
            inputs=[user_common_closet_scope_state, user_common_closet_room_state, user_common_closet_delete_ref_dropdown],
            outputs=_user_common_outputs,
            show_progress="hidden",
            queue=False
        )
        user_common_closet_dropdown.change(
            fn=ui_handlers.handle_user_closet_selection,
            inputs=[user_common_closet_scope_state, user_common_closet_room_state, user_common_closet_dropdown],
            outputs=[user_common_closet_selected_id, user_common_closet_detail],
            show_progress="hidden",
            queue=False
        )
        user_common_closet_wear_button.click(
            fn=ui_handlers.handle_wear_user_closet_item_ui,
            inputs=[user_common_closet_scope_state, user_common_closet_room_state, user_common_closet_dropdown],
            outputs=[user_common_closet_html, user_common_closet_dropdown, user_common_closet_detail, user_common_current_outfit, user_common_closet_status],
            show_progress="hidden",
            queue=False
        )
        user_common_closet_takeoff_button.click(
            fn=ui_handlers.handle_take_off_user_closet_item_ui,
            inputs=[user_common_closet_scope_state, user_common_closet_room_state, user_common_closet_dropdown],
            outputs=[user_common_closet_html, user_common_closet_dropdown, user_common_closet_detail, user_common_current_outfit, user_common_closet_status],
            show_progress="hidden",
            queue=False
        )
        user_common_closet_delete_button.click(
            fn=ui_handlers.handle_delete_user_closet_item_ui,
            inputs=[user_common_closet_scope_state, user_common_closet_room_state, user_common_closet_dropdown],
            outputs=[user_common_closet_html, user_common_closet_dropdown, user_common_closet_detail, user_common_current_outfit, user_common_closet_status],
            show_progress="hidden",
            queue=False
        )
        user_common_current_note_save_button.click(
            fn=ui_handlers.handle_save_user_current_note_ui,
            inputs=[user_common_closet_scope_state, user_common_closet_room_state, user_common_current_note],
            outputs=[user_common_current_outfit, user_common_closet_status],
            show_progress="hidden",
            queue=False
        )
        user_common_real_register_button.click(
            fn=ui_handlers.handle_add_user_real_closet_item,
            inputs=[user_common_closet_scope_state, user_common_closet_room_state, user_common_real_image, user_common_real_name, user_common_real_part, user_common_real_description, user_common_real_tags],
            outputs=_user_common_outputs,
            show_progress="hidden",
            queue=False
        )

        user_room_use_common.change(
            fn=ui_handlers.handle_set_user_closet_common,
            inputs=[current_room_name, user_room_use_common],
            outputs=_user_room_load_outputs,
            show_progress="hidden",
            queue=False
        )
        user_room_promote_to_common_button.click(
            fn=ui_handlers.handle_promote_user_room_to_common,
            inputs=[current_room_name],
            outputs=_user_common_outputs + _user_room_load_outputs,
            show_progress="hidden",
            queue=False
        )
        user_room_closet_save_button.click(
            fn=ui_handlers.handle_save_user_closet_profile,
            inputs=[user_room_closet_scope_state, current_room_name, user_room_closet_enabled, user_room_closet_description],
            outputs=_user_room_outputs,
            show_progress="hidden",
            queue=False
        )
        user_room_closet_upload_button.upload(
            fn=ui_handlers.handle_add_user_reference_image,
            inputs=[user_room_closet_upload_button, user_room_closet_scope_state, current_room_name],
            outputs=_user_room_outputs,
            show_progress="hidden",
            queue=False
        )
        user_room_closet_delete_ref_button.click(
            fn=ui_handlers.handle_remove_user_reference_image,
            inputs=[user_room_closet_scope_state, current_room_name, user_room_closet_delete_ref_dropdown],
            outputs=_user_room_outputs,
            show_progress="hidden",
            queue=False
        )
        user_room_closet_dropdown.change(
            fn=ui_handlers.handle_user_closet_selection,
            inputs=[user_room_closet_scope_state, current_room_name, user_room_closet_dropdown],
            outputs=[user_room_closet_selected_id, user_room_closet_detail],
            show_progress="hidden",
            queue=False
        )
        user_room_closet_wear_button.click(
            fn=ui_handlers.handle_wear_user_closet_item_ui,
            inputs=[user_room_closet_scope_state, current_room_name, user_room_closet_dropdown],
            outputs=[user_room_closet_html, user_room_closet_dropdown, user_room_closet_detail, user_room_current_outfit, user_room_closet_status],
            show_progress="hidden",
            queue=False
        )
        user_room_closet_takeoff_button.click(
            fn=ui_handlers.handle_take_off_user_closet_item_ui,
            inputs=[user_room_closet_scope_state, current_room_name, user_room_closet_dropdown],
            outputs=[user_room_closet_html, user_room_closet_dropdown, user_room_closet_detail, user_room_current_outfit, user_room_closet_status],
            show_progress="hidden",
            queue=False
        )
        user_room_closet_delete_button.click(
            fn=ui_handlers.handle_delete_user_closet_item_ui,
            inputs=[user_room_closet_scope_state, current_room_name, user_room_closet_dropdown],
            outputs=[user_room_closet_html, user_room_closet_dropdown, user_room_closet_detail, user_room_current_outfit, user_room_closet_status],
            show_progress="hidden",
            queue=False
        )
        user_room_current_note_save_button.click(
            fn=ui_handlers.handle_save_user_current_note_ui,
            inputs=[user_room_closet_scope_state, current_room_name, user_room_current_note],
            outputs=[user_room_current_outfit, user_room_closet_status],
            show_progress="hidden",
            queue=False
        )
        user_room_real_register_button.click(
            fn=ui_handlers.handle_add_user_real_closet_item,
            inputs=[user_room_closet_scope_state, current_room_name, user_room_real_image, user_room_real_name, user_room_real_part, user_room_real_description, user_room_real_tags],
            outputs=_user_room_outputs,
            show_progress="hidden",
            queue=False
        )

        user_closet_bridge_register_button.click(
            fn=ui_handlers.handle_register_inventory_item_to_user_closet_ui,
            inputs=[
                current_room_name,
                inventory_target_radio,
                inventory_selected_item_id,
                closet_bridge_part_dropdown,
                closet_bridge_name_input,
                closet_bridge_description_input,
                closet_bridge_tags_input,
            ],
            outputs=[
                user_room_closet_html,
                user_room_closet_dropdown,
                user_room_closet_detail,
                user_room_current_note,
                user_room_current_outfit,
                user_room_closet_status,
            ],
            show_progress="hidden",
            queue=False
        )

        std_item_image_gen_button.click(
            fn=ui_handlers.handle_generate_item_image,
            inputs=[std_item_image_gen_prompt, current_room_name, current_api_key_name_state, std_item_image_gen_refs],
            outputs=[std_item_image_input, std_item_status],
            show_progress="hidden"
        )

        std_item_generate_button.click(
            fn=ui_handlers.handle_std_item_generate,
            inputs=[std_item_name_input, std_item_category_input, std_item_base_info, std_item_image_input],
            outputs=[
                std_item_status, std_item_name_input, std_item_appearance_desc,
                std_item_appearance_color, std_item_appearance_design,
                std_item_texture, std_item_weight, std_item_temp, std_item_flavor_text,
                std_item_raw_json_state
            ]
        )

        std_item_save_button.click(
            fn=ui_handlers.handle_save_std_item,
            inputs=[
                current_room_name, std_item_name_input, std_item_category_input, std_item_amount_input,
                std_item_base_info, std_item_image_input,
                std_item_appearance_desc, std_item_appearance_color, std_item_appearance_design,
                std_item_texture, std_item_weight, std_item_temp, std_item_flavor_text,
                std_item_raw_json_state
            ],
            outputs=[
                std_item_status, unified_inventory_df, food_use_item_dropdown, inventory_status,
                std_item_name_input, std_item_category_input, std_item_amount_input,
                std_item_base_info, std_item_image_input,
                std_item_appearance_desc, std_item_appearance_color, std_item_appearance_design,
                std_item_texture, std_item_weight, std_item_temp, std_item_flavor_text,
                std_item_raw_json_state
            ],
            show_progress="hidden",
            queue=False
        )

        std_item_save_as_new_button.click(
            fn=ui_handlers.handle_save_std_item_as_new,
            inputs=[
                current_room_name, std_item_name_input, std_item_category_input, std_item_amount_input,
                std_item_base_info, std_item_image_input,
                std_item_appearance_desc, std_item_appearance_color, std_item_appearance_design,
                std_item_texture, std_item_weight, std_item_temp, std_item_flavor_text,
                std_item_raw_json_state
            ],
            outputs=[
                std_item_status, unified_inventory_df, food_use_item_dropdown, inventory_status,
                std_item_name_input, std_item_category_input, std_item_amount_input,
                std_item_base_info, std_item_image_input,
                std_item_appearance_desc, std_item_appearance_color, std_item_appearance_design,
                std_item_texture, std_item_weight, std_item_temp, std_item_flavor_text,
                std_item_raw_json_state
            ],
            show_progress="hidden",
            queue=False
        )

        load_std_item_to_editor_button.click(
            fn=ui_handlers.handle_load_std_item_to_editor_by_id,
            inputs=[current_room_name, inventory_selected_item_id, inventory_target_radio],
            outputs=[
                std_item_name_input, std_item_image_input, std_item_category_input, std_item_amount_input, std_item_base_info,
                std_item_appearance_desc, std_item_appearance_color, std_item_appearance_design,
                std_item_texture, std_item_weight, std_item_temp,
                std_item_flavor_text, std_item_raw_json_state, std_item_status
            ],
            show_progress="hidden",
            queue=False
        )

        food_item_image_gen_button.click(
            fn=ui_handlers.handle_generate_item_image,
            inputs=[food_item_image_gen_prompt, current_room_name, current_api_key_name_state, food_item_image_gen_refs],
            outputs=[food_item_image_input, food_item_status],
            show_progress="hidden"
        )

        food_item_generate_button.click(
            fn=ui_handlers.handle_generate_food_item,
            inputs=[food_item_name_input, food_item_category_input, food_item_base_info, food_item_amount_input, food_item_image_input],
            outputs=[
                food_item_status, food_sweetness, food_saltiness, food_sourness, food_bitterness, food_umami, food_taste_description,
                food_temp, food_astringency, food_viscosity, food_weight, food_phys_description,
                food_time_top, food_time_middle, food_time_last,
                food_syn_color, food_syn_emotion, food_syn_landscape,
                food_flavor_text, food_raw_json_state
            ]
        )

        food_item_save_button.click(
            fn=ui_handlers.handle_save_food_item,
            inputs=[
                current_room_name, food_item_name_input, food_item_category_input, food_item_amount_input, food_item_image_input,
                food_sweetness, food_saltiness, food_sourness, food_bitterness, food_umami, food_taste_description,
                food_temp, food_astringency, food_viscosity, food_weight, food_phys_description,
                food_time_top, food_time_middle, food_time_last,
                food_syn_color, food_syn_emotion, food_syn_landscape,
                food_flavor_text, food_raw_json_state
            ],
            outputs=[
                food_item_status, unified_inventory_df, food_use_item_dropdown, inventory_status,
                food_item_name_input, food_item_category_input, food_item_amount_input, food_item_image_input,
                food_sweetness, food_saltiness, food_sourness, food_bitterness, food_umami, food_taste_description,
                food_temp, food_astringency, food_viscosity, food_weight, food_phys_description,
                food_time_top, food_time_middle, food_time_last,
                food_syn_color, food_syn_emotion, food_syn_landscape,
                food_flavor_text, food_raw_json_state
            ],
            show_progress="hidden",
            queue=False
        )

        food_item_save_as_new_button.click(
            fn=ui_handlers.handle_save_food_item_as_new,
            inputs=[
                current_room_name, food_item_name_input, food_item_category_input, food_item_amount_input, food_item_image_input,
                food_sweetness, food_saltiness, food_sourness, food_bitterness, food_umami, food_taste_description,
                food_temp, food_astringency, food_viscosity, food_weight, food_phys_description,
                food_time_top, food_time_middle, food_time_last,
                food_syn_color, food_syn_emotion, food_syn_landscape,
                food_flavor_text, food_raw_json_state
            ],
            outputs=[
                food_item_status, unified_inventory_df, food_use_item_dropdown, inventory_status,
                food_item_name_input, food_item_category_input, food_item_amount_input, food_item_image_input,
                food_sweetness, food_saltiness, food_sourness, food_bitterness, food_umami, food_taste_description,
                food_temp, food_astringency, food_viscosity, food_weight, food_phys_description,
                food_time_top, food_time_middle, food_time_last,
                food_syn_color, food_syn_emotion, food_syn_landscape,
                food_flavor_text, food_raw_json_state
            ],
            show_progress="hidden",
            queue=False
        )

        load_food_item_to_editor_button.click(
            fn=ui_handlers.handle_load_food_item_to_editor_by_id,
            inputs=[current_room_name, inventory_selected_item_id, inventory_target_radio],
            outputs=[
                food_item_name_input, food_item_image_input, food_item_category_input, food_item_amount_input, food_item_base_info,
                food_sweetness, food_saltiness, food_sourness, food_bitterness, food_umami, food_taste_description,
                food_temp, food_astringency, food_viscosity, food_weight, food_phys_description,
                food_time_top, food_time_middle, food_time_last,
                food_syn_color, food_syn_emotion, food_syn_landscape,
                food_flavor_text, food_raw_json_state, food_item_status
            ],
            show_progress="hidden",
            queue=False
        )

        play_audio_event = play_audio_button.click(
            fn=ui_handlers.handle_play_audio_button_click,
            inputs=[selected_message_state, current_room_name, api_key_dropdown, tts_playback_mode_dropdown],
            outputs=[
                audio_player,
                play_audio_button,
                rerun_button,
                tts_segment_dropdown,
                play_tts_segment_button,
                tts_playlist_state,
                tts_playlist_index_state,
            ]
        )
        play_audio_event.failure(
            fn=ui_handlers._reset_play_audio_on_failure,
            inputs=None,
            outputs=[
                audio_player,
                play_audio_button,
                rerun_button,
                tts_segment_dropdown,
                play_tts_segment_button,
                tts_playlist_state,
                tts_playlist_index_state,
            ],
        )
        play_tts_segment_button.click(
            fn=ui_handlers.handle_play_tts_segment,
            inputs=[tts_segment_dropdown, tts_playlist_state],
            outputs=[audio_player, tts_playlist_index_state],
            show_progress="hidden",
        )
        auto_play_next_trigger_btn.click(
            fn=ui_handlers.handle_play_next_tts_segment,
            inputs=[tts_playlist_state, tts_playlist_index_state],
            outputs=[audio_player, tts_playlist_index_state],
            queue=False,
            show_progress="hidden",
        )
        audio_player.change(
            fn=None,
            inputs=None,
            outputs=None,
            js="""
            () => {
                const gradioApp = document.querySelector('gradio-app');
                if (!gradioApp) return;
                const root = gradioApp.shadowRoot || document;
                const audioEl = root.querySelector('#main_audio_player audio');
                if (!audioEl) return;
                if (audioEl.dataset.hasEndedListener) return;
                audioEl.dataset.hasEndedListener = "true";
                audioEl.addEventListener('ended', () => {
                    console.log("--- [JS:PlayAudio] Audio ended, triggering next segment...");
                    const btn = root.querySelector('#auto_play_next_trigger_btn');
                    if (btn) {
                        btn.click();
                    }
                });
            }
            """
        )
        audio_player.clear(
            fn=lambda: gr.update(visible=False),
            inputs=None,
            outputs=[audio_player]
        )
        copy_scenery_prompt_button.click(
            fn=None, inputs=[scenery_prompt_output_textbox], outputs=None,
            js="(text) => { navigator.clipboard.writeText(text); const toast = document.createElement('gradio-toast'); toast.setAttribute('description', 'プロンプトをコピーしました！'); document.querySelector('.gradio-toast-container-x-center').appendChild(toast); }"
        )

        generate_scenery_prompt_button.click(
            fn=ui_handlers.handle_show_scenery_prompt,
            inputs=[current_room_name, api_key_dropdown, scenery_style_radio],
            outputs=[scenery_prompt_output_textbox]
        )

        search_provider_radio.change(
            fn=ui_handlers.handle_search_provider_change,
            inputs=[search_provider_radio],
            outputs=[common_settings_status]  # 個別表示制御を廃止し、常時表示（アコーディオン）へ
        )

        search_model_dropdown.change(
            fn=ui_handlers.handle_search_model_change,
            inputs=[search_model_dropdown],
            outputs=[common_settings_status]
        )

        fetch_search_models_button.click(
            fn=ui_handlers.handle_fetch_search_models,
            inputs=[api_key_dropdown, search_model_dropdown],
            outputs=[search_model_dropdown]
        )

        test_search_model_button.click(
            fn=ui_handlers.handle_test_search_model,
            inputs=[search_model_dropdown, api_key_dropdown],
            outputs=[]
        )

        save_tavily_key_button.click(
            fn=ui_handlers.handle_save_tavily_key,
            inputs=[tavily_api_key_input],
            outputs=None
        )

        save_zhipu_key_button.click(
            fn=ui_handlers.handle_save_zhipu_key,
            inputs=[zhipu_api_key_input],
            outputs=None
        )

        save_groq_key_button.click(
            fn=ui_handlers.handle_save_groq_key,
            inputs=[groq_api_key_input],
            outputs=[groq_api_key_input]
        )

        save_moonshot_key_button.click(
            fn=ui_handlers.handle_save_moonshot_key,
            inputs=[moonshot_api_key_input],
            outputs=None
        )

        # --- [Phase 4] New Providers ---
        save_openai_official_key_button.click(
            fn=ui_handlers.handle_save_openai_official_key,
            inputs=[openai_official_api_key_input],
            outputs=[openai_official_api_key_input, openai_profile_dropdown]
        )

        save_anthropic_key_button.click(
            fn=ui_handlers.handle_save_anthropic_key,
            inputs=[anthropic_api_key_input_simple],
            outputs=[anthropic_api_key_input_simple]
        )

        fetch_anthropic_models_button.click(
            fn=ui_handlers.handle_fetch_anthropic_models,
            inputs=[anthropic_api_key_input],
            outputs=[anthropic_model_dropdown]
        )

        save_nim_key_button.click(
            fn=ui_handlers.handle_save_nim_key,
            inputs=[nim_api_key_input],
            outputs=[nim_api_key_input, openai_profile_dropdown]
        )

        save_xai_key_button.click(
            fn=ui_handlers.handle_save_xai_key,
            inputs=[xai_api_key_input],
            outputs=[xai_api_key_input, openai_profile_dropdown]
        )

        save_elevenlabs_key_button.click(
            fn=ui_handlers.handle_save_elevenlabs_key,
            inputs=[elevenlabs_api_key_input],
            outputs=[elevenlabs_api_key_input]
        )

        add_custom_openai_button.click(
            fn=ui_handlers.handle_add_custom_openai_provider,
            inputs=[custom_openai_name_input, custom_openai_url_input, custom_openai_key_input],
            outputs=[custom_openai_name_input, custom_openai_url_input, custom_openai_key_input, openai_profile_dropdown]
        )

        add_ollama_profile_button.click(
            fn=ui_handlers.handle_add_ollama_preset,
            inputs=None,
            outputs=[openai_profile_dropdown]
        )

        # --- [Doc Viewer Events] ---
        # 軽量な更新イベントは show_progress="hidden" を付けないと、Gradio6では
        # キューの進捗表示（"processing…"）が回り続ける（decisions/003 参照）。
        open_local_llm_guide_btn.click(
            fn=ui_handlers.handle_open_local_llm_guide,
            outputs=[doc_viewer_overlay, doc_viewer_display],
            show_progress="hidden",
            js="() => { const o = document.getElementById('doc_viewer_overlay'); if (o) o.style.removeProperty('display'); }"
        )
        open_explicit_cache_guide_btn.click(
            fn=ui_handlers.handle_open_explicit_cache_guide,
            outputs=[doc_viewer_overlay, doc_viewer_display],
            show_progress="hidden",
            js="() => { const o = document.getElementById('doc_viewer_overlay'); if (o) o.style.removeProperty('display'); }"
        )
        open_lite_cloud_quick_guide_btn.click(
            fn=ui_handlers.handle_open_lite_cloud_quick_guide,
            outputs=[doc_viewer_overlay, doc_viewer_display],
            show_progress="hidden",
            js="() => { const o = document.getElementById('doc_viewer_overlay'); if (o) o.style.removeProperty('display'); }"
        )
        lite_start_connected_button.click(
            fn=ui_handlers.handle_lite_start_connected,
            outputs=[
                lite_connected_setup_accordion,
                lite_independent_setup_accordion,
                lite_independent_connectivity_accordion,
            ],
            queue=False,
            show_progress="hidden",
            js="() => setTimeout(() => document.getElementById('lite_connected_setup_flow')?.scrollIntoView({behavior: 'smooth', block: 'start'}), 100)",
        )
        lite_start_independent_button.click(
            fn=ui_handlers.handle_lite_start_independent,
            outputs=[
                lite_connected_setup_accordion,
                lite_independent_setup_accordion,
                lite_independent_connectivity_accordion,
            ],
            queue=False,
            show_progress="hidden",
            js="() => setTimeout(() => document.getElementById('lite_independent_setup_flow')?.scrollIntoView({behavior: 'smooth', block: 'start'}), 100)",
        )
        # CSSのID指定(display:flex)がGradioの非表示クラスに詳細度で勝ち、閉じても
        # オーバーレイが残る。インラインstyle(!important)で確実に消す/戻す。
        close_doc_btn.click(
            fn=ui_handlers.handle_close_doc_viewer,
            outputs=[doc_viewer_overlay],
            show_progress="hidden",
            js="() => { const o = document.getElementById('doc_viewer_overlay'); if (o) o.style.setProperty('display', 'none', 'important'); }"
        )

        save_huggingface_key_button_main.click(
            fn=ui_handlers.handle_save_huggingface_key_main,
            inputs=[huggingface_api_token_input_main],
            outputs=[huggingface_api_token_input_main]
        )

        save_pollinations_key_button_main.click(
            fn=ui_handlers.handle_save_pollinations_key_main,
            inputs=[pollinations_api_key_input_main],
            outputs=[pollinations_api_key_input_main]
        )

        add_hf_preset_button.click(
            fn=ui_handlers.handle_add_huggingface_preset,
            inputs=None,
            outputs=[openai_profile_dropdown]
        )

        add_pollinations_preset_button.click(
            fn=ui_handlers.handle_add_pollinations_preset,
            inputs=None,
            outputs=[openai_profile_dropdown]
        )

        save_local_model_path_button.click(
            fn=ui_handlers.handle_save_local_model_path,
            inputs=[local_model_path_input],
            outputs=[local_model_path_input]
        )

        # --- 外部接続 / API Gateway ---
        external_api_token_generate_button.click(
            fn=ui_handlers.handle_generate_api_gateway_token,
            outputs=[external_api_auth_token_input, external_api_token_copy_output, external_api_status]
        )
        external_api_token_show_button.click(
            fn=ui_handlers.handle_show_saved_api_gateway_token,
            outputs=[external_api_token_copy_output]
        )
        external_api_save_button.click(
            fn=ui_handlers.handle_save_external_api_gateway_settings,
            inputs=[
                external_api_enabled_checkbox,
                external_api_host_input,
                external_api_port_input,
                external_api_require_auth_checkbox,
                external_api_auth_token_input,
                external_api_auto_tailscale_checkbox,
                current_room_name,
            ],
            outputs=[
                external_api_status,
                external_api_token_copy_output,
                external_api_security_diagnostics,
                external_lite_connection_help,
                external_lite_qr_image,
                external_api_docs,
            ]
        )
        external_api_refresh_button.click(
            fn=ui_handlers.handle_refresh_external_api_gateway_panel,
            inputs=[current_room_name],
            outputs=[
                external_api_security_diagnostics,
                external_lite_connection_help,
                external_lite_qr_image,
                external_api_docs,
            ]
        )
        external_tailscale_button.click(
            fn=ui_handlers.handle_configure_tailscale_lite_https,
            outputs=[
                external_api_security_diagnostics,
                external_lite_connection_help,
                external_lite_qr_image,
                external_api_status,
            ]
        )
        lite_connectivity_flow.change(
            fn=ui_handlers.handle_lite_connectivity_flow_change,
            inputs=[lite_connectivity_flow],
            outputs=[
                lite_connectivity_card,
                lite_connectivity_retention_group,
                lite_connectivity_retention_prompt,
                lite_worker_update_guide,
            ],
            queue=False,
            show_progress="hidden",
        )
        lite_connectivity_refresh_button.click(
            fn=ui_handlers.handle_lite_connectivity_refresh_with_notification,
            inputs=[lite_connectivity_flow, current_room_name],
            outputs=[
                lite_connectivity_card,
                lite_connectivity_retention_group,
                lite_connectivity_retention_prompt,
                lite_worker_update_guide,
                lite_phase5_database_name,
                lite_connectivity_open_travel_button,
            ],
        ).then(
            fn=ui_handlers.handle_lite_update_check,
            inputs=[current_room_name], outputs=app_lite_update_outputs,
            show_progress="hidden", api_visibility="private",
            concurrency_id="lite-update-check", concurrency_limit=1,
        )
        lite_connectivity_retention_delete_button.click(
            fn=ui_handlers.handle_lite_connectivity_retention_delete,
            inputs=[lite_connectivity_flow],
            outputs=[
                lite_connectivity_action_status,
                lite_connectivity_card,
                lite_connectivity_retention_group,
                lite_connectivity_retention_prompt,
                lite_worker_update_guide,
            ],
        )
        lite_connectivity_retention_dismiss_button.click(
            fn=ui_handlers.handle_lite_connectivity_retention_dismiss,
            outputs=[lite_connectivity_retention_group, lite_connectivity_action_status],
            queue=False,
            show_progress="hidden",
        )
        lite_connectivity_pair_button.click(
            fn=ui_handlers.handle_lite_connectivity_issue_pairing_code,
            inputs=[lite_connectivity_flow, current_room_name, lite_pairing_code_ttl_minutes],
            outputs=[
                lite_connectivity_action_status,
                lite_connectivity_pairing_handoff,
                lite_connectivity_card,
                lite_connectivity_retention_group,
                lite_connectivity_retention_prompt,
                lite_worker_update_guide,
                lite_phase5_database_name,
                lite_connectivity_open_travel_button,
            ],
        )
        lite_connectivity_prepare_button.click(
            fn=ui_handlers.handle_lite_connectivity_prepare_standby,
            inputs=[lite_connectivity_flow, current_room_name],
            outputs=[
                lite_connectivity_action_status,
                lite_connectivity_card,
                lite_connectivity_retention_group,
                lite_connectivity_retention_prompt,
                lite_worker_update_guide,
                lite_phase5_database_name,
                lite_connectivity_open_travel_button,
            ],
        )
        outing_mode_outputs = [
            outing_lite_setup_group,
            outing_lite_daily_group,
            outing_export_group,
            outing_import_group,
            external_open_lite_outing,
            external_open_outing_export,
            external_open_outing_import,
        ]
        lite_outing_home_connection_shortcut.click(
            fn=ui_handlers.handle_outing_show_lite,
            outputs=outing_mode_outputs,
            queue=False,
            show_progress="hidden",
            js=_outing_mode_visibility_js("setup"),
        ).then(
            fn=ui_handlers.handle_lite_start_connected,
            outputs=[
                lite_connected_setup_accordion,
                lite_independent_setup_accordion,
                lite_independent_connectivity_accordion,
            ],
            queue=False,
            show_progress="hidden",
        ).then(
            fn=None,
            js="() => setTimeout(() => document.getElementById('lite_connected_setup_flow')?.scrollIntoView({behavior: 'smooth', block: 'start'}), 100)",
            queue=False,
            show_progress="hidden",
        )
        lite_open_daily_event = lite_connectivity_open_travel_button.click(
            fn=ui_handlers.handle_outing_show_lite_independent,
            outputs=outing_mode_outputs,
            queue=False,
            show_progress="hidden",
            js=_outing_mode_visibility_js("independent"),
        )
        lite_entry_event = external_open_lite_outing.click(
            fn=ui_handlers.handle_outing_open_lite,
            inputs=[current_room_name],
            outputs=outing_mode_outputs,
            queue=False,
            show_progress="hidden",
            js="(room) => { window.clearInterval(window.__nexusOutingModeTimer); window.__nexusOutingModeRequest = null; document.querySelectorAll('#outing_tab .outing-mode-panel').forEach(p => p.style.removeProperty('display')); return [room]; }",
        )
        lite_shortcut_events = []
        for button in (lite_daily_shortcut, lite_return_shortcut):
            lite_shortcut_events.append(button.click(
                fn=ui_handlers.handle_outing_show_lite_independent,
                outputs=outing_mode_outputs,
                queue=False,
                show_progress="hidden",
                js=_outing_mode_visibility_js("independent"),
            ))
        for button, handler, immediate_mode in (
            (lite_outing_back_to_setup, ui_handlers.handle_outing_show_lite, "setup"),
            (external_open_outing_export, ui_handlers.handle_outing_show_export, "export"),
            (external_open_outing_import, ui_handlers.handle_outing_show_import, "import"),
        ):
            button.click(
                fn=handler,
                outputs=outing_mode_outputs,
                queue=False,
                show_progress="hidden",
                js=_outing_mode_visibility_js(immediate_mode),
            )
        def _start_lite_busy_button(button, busy_label):
            return button.click(
                fn=lambda: gr.update(value=busy_label, interactive=False),
                outputs=[button],
                queue=False,
                show_progress="hidden",
            )

        def _restore_lite_busy_button(event, button, idle_label):
            return event.then(
                fn=lambda: gr.update(value=idle_label, interactive=True),
                outputs=[button],
                queue=False,
                show_progress="hidden",
            )

        _lite_cloud_setup_outputs = [
            lite_cloud_setup_state,
            lite_cloud_setup_summary,
            lite_cloud_setup_details,
            lite_cloud_setup_check_button,
            lite_cloud_setup_account,
            lite_cloud_setup_confirm_account_button,
            lite_cloud_setup_new_button,
            lite_cloud_setup_import_button,
            lite_cloud_setup_plan_group,
            lite_cloud_setup_plan_summary,
            lite_cloud_setup_worker_url,
            lite_cloud_setup_prepare_confirm,
            lite_cloud_setup_prepare_button,
            lite_cloud_setup_publish_group,
            lite_cloud_setup_publish_summary,
            lite_cloud_setup_publish_confirm,
            lite_cloud_setup_publish_button,
            lite_cloud_setup_manual_account_group,
            lite_cloud_setup_account_group,
            lite_cloud_setup_mode_group,
            lite_cloud_setup_check_group,
        ]
        lite_cloud_setup_check_event = _start_lite_busy_button(
            lite_cloud_setup_check_button,
            "確認中…",
        )
        lite_cloud_setup_check_event.then(
            fn=ui_handlers.handle_lite_cloud_setup_check,
            inputs=[lite_cloud_setup_state],
            outputs=_lite_cloud_setup_outputs,
            queue=False,
            show_progress="hidden",
        )
        lite_runtime_status_event = _start_lite_busy_button(
            lite_runtime_status_button,
            "確認中…",
        ).then(
            fn=ui_handlers.handle_lite_runtime_status_check,
            outputs=[lite_runtime_status, lite_runtime_details, lite_runtime_repair_group],
            queue=False,
            show_progress="hidden",
        )
        _restore_lite_busy_button(
            lite_runtime_status_event,
            lite_runtime_status_button,
            "状態を確認",
        )
        lite_runtime_repair_check_event = _start_lite_busy_button(
            lite_runtime_repair_check_button,
            "確認中…",
        ).then(
            fn=ui_handlers.handle_lite_runtime_repair_check,
            outputs=[lite_runtime_repair_result, lite_runtime_repair_apply_button],
            trigger_mode="once",
            concurrency_limit=1,
            concurrency_id="lite-runtime-repair-check",
        )
        _restore_lite_busy_button(
            lite_runtime_repair_check_event,
            lite_runtime_repair_check_button,
            "次の手順を確認",
        )
        lite_cloud_setup_login_confirm.change(
            fn=ui_handlers.handle_lite_cloud_setup_login_consent_change,
            inputs=[lite_cloud_setup_login_confirm],
            outputs=[lite_cloud_setup_login_button, lite_cloud_setup_login_hint],
            queue=False,
            show_progress="hidden",
        )
        lite_cloud_setup_login_button.click(
            fn=ui_handlers.handle_lite_cloud_setup_login,
            inputs=[lite_cloud_setup_login_confirm, lite_cloud_setup_state],
            outputs=[lite_cloud_setup_login_status, *_lite_cloud_setup_outputs],
        )
        lite_cloud_setup_confirm_account_event = _start_lite_busy_button(
            lite_cloud_setup_confirm_account_button,
            "アカウントを確認中…",
        ).then(
            fn=ui_handlers.handle_lite_cloud_setup_confirm_account,
            inputs=[lite_cloud_setup_state, lite_cloud_setup_account],
            outputs=_lite_cloud_setup_outputs,
            trigger_mode="once",
            concurrency_limit=1,
            concurrency_id="lite-cloud-account-confirm",
        )
        _restore_lite_busy_button(
            lite_cloud_setup_confirm_account_event,
            lite_cloud_setup_confirm_account_button,
            "このアカウントで続ける",
        )
        lite_cloud_setup_manual_account_button.click(
            fn=ui_handlers.handle_lite_cloud_setup_confirm_manual_account,
            inputs=[
                lite_cloud_setup_state,
                lite_cloud_setup_manual_account_name,
                lite_cloud_setup_manual_account_id,
                lite_cloud_setup_manual_account_confirm,
            ],
            outputs=_lite_cloud_setup_outputs,
            queue=False,
            show_progress="hidden",
        )
        lite_cloud_setup_new_button.click(
            fn=ui_handlers.handle_lite_cloud_setup_select_new,
            inputs=[lite_cloud_setup_state],
            outputs=_lite_cloud_setup_outputs,
            queue=False,
            show_progress="hidden",
        )
        lite_cloud_setup_import_button.click(
            fn=ui_handlers.handle_lite_cloud_setup_select_import,
            inputs=[lite_cloud_setup_state],
            outputs=_lite_cloud_setup_outputs,
            queue=False,
            show_progress="hidden",
        )
        lite_cloud_setup_prepare_confirm.change(
            fn=ui_handlers.handle_lite_cloud_setup_confirmation_toggle,
            inputs=[lite_cloud_setup_prepare_confirm],
            outputs=[lite_cloud_setup_prepare_button],
            queue=False,
            show_progress="hidden",
        )
        lite_cloud_setup_prepare_event = _start_lite_busy_button(
            lite_cloud_setup_prepare_button,
            "Lite用クラウドを準備中…",
        ).then(
            fn=ui_handlers.handle_lite_cloud_setup_prepare,
            inputs=[
                lite_cloud_setup_state,
                lite_cloud_setup_worker_url,
                lite_cloud_setup_prepare_confirm,
            ],
            outputs=_lite_cloud_setup_outputs,
            trigger_mode="once",
            concurrency_limit=1,
            concurrency_id="app-update-mutation",
            show_progress="hidden",
        )
        _restore_lite_busy_button(
            lite_cloud_setup_prepare_event,
            lite_cloud_setup_prepare_button,
            "確認した内容で準備を開始",
        )
        lite_cloud_setup_publish_confirm.change(
            fn=ui_handlers.handle_lite_cloud_setup_confirmation_toggle,
            inputs=[lite_cloud_setup_publish_confirm],
            outputs=[lite_cloud_setup_publish_button],
            queue=False,
            show_progress="hidden",
        )
        lite_cloud_setup_publish_event = _start_lite_busy_button(
            lite_cloud_setup_publish_button,
            "Lite用クラウドを公開中…",
        )
        lite_cloud_setup_publish_result_event = lite_cloud_setup_publish_event.then(
            fn=ui_handlers.handle_lite_cloud_setup_publish,
            inputs=[lite_cloud_setup_state, lite_cloud_setup_publish_confirm],
            outputs=_lite_cloud_setup_outputs,
            trigger_mode="once",
            concurrency_limit=1,
            concurrency_id="app-update-mutation",
            show_progress="hidden",
        )
        lite_cloud_setup_publish_sync_event = lite_cloud_setup_publish_result_event.then(
            fn=ui_handlers.handle_lite_cloud_setup_sync_saved_connection_fields,
            inputs=[
                lite_cloud_setup_state,
                lite_travel_worker_url,
                lite_travel_owner_token,
                lite_travel_signing_key,
                lite_travel_wrangler_config_path,
            ],
            outputs=[
                lite_travel_worker_url,
                lite_travel_owner_token,
                lite_travel_signing_key,
                lite_travel_wrangler_config_path,
            ],
            queue=False,
            show_progress="hidden",
        )
        _restore_lite_busy_button(
            lite_cloud_setup_publish_sync_event,
            lite_cloud_setup_publish_button,
            "Lite用クラウドを公開して接続を確認",
        )
        lite_travel_settings_save_event = _start_lite_busy_button(
            lite_travel_settings_save,
            "設定を保存中…",
        ).then(
            fn=ui_handlers.handle_save_lite_travel_settings,
            inputs=[
                lite_travel_worker_url,
                lite_travel_owner_token,
                lite_travel_signing_key,
                lite_travel_credential_profile_id,
                lite_travel_model_id,
                lite_travel_retention_days,
                lite_travel_wrangler_config_path,
                lite_travel_daily_budget,
                lite_travel_session_budget,
                lite_travel_budget_warning_ratio,
                lite_travel_allow_unknown_price,
                lite_travel_max_output_tokens,
                lite_travel_budget_timezone,
                lite_travel_cache_policy,
                lite_travel_use_custom_model,
                lite_travel_custom_model_id,
            ],
            outputs=[lite_travel_settings_status],
        )
        _restore_lite_busy_button(
            lite_travel_settings_save_event,
            lite_travel_settings_save,
            "AIと独立お出かけ設定を保存",
        )
        lite_travel_settings_save_event.then(
            fn=ui_handlers.handle_lite_connectivity_flow_change,
            inputs=[lite_connectivity_flow],
            outputs=[
                lite_connectivity_card,
                lite_connectivity_retention_group,
                lite_connectivity_retention_prompt,
                lite_worker_update_guide,
            ],
            show_progress="hidden",
        )
        lite_travel_settings_save_event.then(
            fn=ui_handlers.handle_refresh_lite_daily_ai_route,
            outputs=[
                lite_daily_credential_profile_id,
                lite_daily_model_id,
                lite_daily_ai_status,
            ],
            queue=False,
            show_progress="hidden",
        )
        lite_travel_secret_provider_event = lite_travel_secret_provider.change(
            fn=ui_handlers.handle_lite_travel_secret_provider_change,
            inputs=[lite_travel_secret_provider],
            outputs=[
                lite_travel_local_key_reference,
                lite_travel_secret_binding,
                lite_travel_secret_profile_id,
                lite_travel_secret_display_name,
                lite_travel_local_key_status,
                lite_travel_secret_register_button,
            ],
        )
        lite_travel_secret_provider_event.then(
            fn=ui_handlers.handle_lite_travel_secret_registration_provider_change,
            inputs=[lite_travel_secret_provider],
            outputs=[
                lite_travel_secret_registration_target,
                lite_travel_secret_binding,
                lite_travel_secret_profile_id,
                lite_travel_secret_display_name,
                lite_travel_secret_confirm,
            ],
            queue=False,
            show_progress="hidden",
        )
        lite_travel_secret_key_event = lite_travel_local_key_reference.change(
            fn=ui_handlers.handle_lite_travel_secret_key_change,
            inputs=[lite_travel_local_key_reference],
            outputs=[lite_travel_secret_confirm],
            queue=False,
            show_progress="hidden",
        )
        lite_travel_secret_target_event = lite_travel_secret_registration_target.change(
            fn=ui_handlers.handle_lite_travel_secret_registration_target_change,
            inputs=[lite_travel_secret_provider, lite_travel_secret_registration_target],
            outputs=[
                lite_travel_secret_binding,
                lite_travel_secret_profile_id,
                lite_travel_secret_display_name,
                lite_travel_secret_confirm,
            ],
            queue=False,
            show_progress="hidden",
        )
        lite_travel_secret_profile_event = lite_travel_secret_profile_id.input(
            fn=ui_handlers.handle_lite_travel_secret_key_change,
            inputs=[lite_travel_secret_profile_id],
            outputs=[lite_travel_secret_confirm],
            queue=False,
            show_progress="hidden",
        )
        lite_travel_secret_display_event = lite_travel_secret_display_name.input(
            fn=ui_handlers.handle_lite_travel_secret_key_change,
            inputs=[lite_travel_secret_display_name],
            outputs=[lite_travel_secret_confirm],
            queue=False,
            show_progress="hidden",
        )
        lite_travel_ai_connection_change_event = lite_travel_credential_profile_id.input(
            fn=ui_handlers.handle_lite_ai_connection_change_with_fetch_state,
            inputs=[lite_travel_credential_profile_id, lite_travel_model_id],
            outputs=[
                lite_travel_model_id,
                lite_travel_ai_connection_status,
                lite_travel_model_fetch_profile,
            ],
            queue=False,
            show_progress="hidden",
        )
        # 接続先を明示的に選んだ後だけ、その接続に対応する最新候補を確認する。
        # 起動時には外部照会せず、取得失敗時も初回候補と現在値を保持する。
        lite_travel_ai_connection_change_event.then(
            fn=ui_handlers.handle_fetch_lite_travel_models_staged,
            inputs=[
                lite_travel_credential_profile_id,
                lite_travel_model_id,
                lite_travel_model_fetch_profile,
            ],
            outputs=[lite_travel_model_fetch_stage],
            # 取得中の接続変更は最後の1件を残す。onceでは古い結果を
            # 捨てた後、現在の接続の一覧が取得されないままになる。
            trigger_mode="always_last",
            concurrency_limit=1,
            concurrency_id="lite-model-list-fetch",
        ).then(
            fn=ui_handlers.handle_apply_lite_travel_model_fetch,
            inputs=[
                lite_travel_model_fetch_stage,
                lite_travel_credential_profile_id,
                lite_travel_model_id,
            ],
            outputs=[lite_travel_model_id, lite_travel_ai_connection_status],
            queue=False,
            show_progress="hidden",
        )
        lite_travel_refresh_models_event = _start_lite_busy_button(
            lite_travel_refresh_models_button,
            "モデル一覧を取得中…",
        ).then(
            fn=ui_handlers.handle_fetch_lite_travel_models_staged,
            inputs=[
                lite_travel_credential_profile_id,
                lite_travel_model_id,
                lite_travel_model_fetch_profile,
            ],
            outputs=[lite_travel_model_fetch_stage],
            trigger_mode="once",
            concurrency_limit=1,
            concurrency_id="lite-model-list-fetch",
        ).then(
            fn=ui_handlers.handle_apply_lite_travel_model_fetch,
            inputs=[
                lite_travel_model_fetch_stage,
                lite_travel_credential_profile_id,
                lite_travel_model_id,
            ],
            outputs=[lite_travel_model_id, lite_travel_ai_connection_status],
            queue=False,
            show_progress="hidden",
        )
        _restore_lite_busy_button(
            lite_travel_refresh_models_event,
            lite_travel_refresh_models_button,
            "最新のモデル一覧を取得",
        )
        lite_travel_secret_register_event = lite_travel_secret_register_button.click(
            fn=ui_handlers.handle_register_lite_travel_secret,
            inputs=[
                lite_travel_secret_provider,
                lite_travel_local_key_reference,
                lite_travel_secret_registration_target,
                lite_travel_secret_profile_id,
                lite_travel_secret_display_name,
                lite_travel_wrangler_config_path,
                lite_travel_secret_confirm,
                lite_travel_model_id,
            ],
            outputs=[
                lite_travel_secret_status,
                lite_travel_credential_profile_id,
                lite_travel_model_id,
            ],
        )
        lite_travel_secret_register_event.then(
            fn=ui_handlers.handle_refresh_lite_daily_ai_route,
            inputs=[lite_travel_credential_profile_id, lite_travel_model_id],
            outputs=[
                lite_daily_credential_profile_id,
                lite_daily_model_id,
                lite_daily_ai_status,
            ],
            queue=False,
            show_progress="hidden",
        )
        # 初回キー登録は利用者が明示的に押した操作なので、その完了後だけ
        # 登録したキーの最新モデル候補を確認する。外部照会を起動時には行わない。
        lite_travel_secret_register_profile_state_event = lite_travel_secret_register_event.then(
            fn=ui_handlers.handle_lite_model_fetch_profile_state,
            inputs=[lite_travel_credential_profile_id],
            outputs=[lite_travel_model_fetch_profile],
            queue=False,
            show_progress="hidden",
        )
        lite_travel_secret_register_profile_state_event.then(
            fn=ui_handlers.handle_fetch_lite_travel_models_staged,
            inputs=[
                lite_travel_credential_profile_id,
                lite_travel_model_id,
                lite_travel_model_fetch_profile,
                lite_travel_secret_status,
            ],
            outputs=[lite_travel_model_fetch_stage],
            trigger_mode="once",
            concurrency_limit=1,
            concurrency_id="lite-model-list-fetch",
        ).then(
            fn=ui_handlers.handle_apply_lite_travel_model_fetch,
            inputs=[
                lite_travel_model_fetch_stage,
                lite_travel_credential_profile_id,
                lite_travel_model_id,
            ],
            outputs=[lite_travel_model_id, lite_travel_ai_connection_status],
            queue=False,
            show_progress="hidden",
        )
        lite_travel_secret_provider_event.then(
            fn=ui_handlers.handle_lite_travel_secret_key_change,
            inputs=[lite_travel_secret_provider],
            outputs=[lite_travel_profile_label_confirm], queue=False, show_progress="hidden",
        )
        lite_travel_secret_key_event.then(
            fn=ui_handlers.handle_lite_travel_secret_key_change,
            inputs=[lite_travel_local_key_reference],
            outputs=[lite_travel_profile_label_confirm], queue=False, show_progress="hidden",
        )
        lite_travel_secret_target_event.then(
            fn=ui_handlers.handle_lite_travel_secret_key_change,
            inputs=[lite_travel_secret_registration_target],
            outputs=[lite_travel_profile_label_confirm], queue=False, show_progress="hidden",
        )
        lite_travel_secret_profile_event.then(
            fn=ui_handlers.handle_lite_travel_secret_key_change,
            inputs=[lite_travel_secret_profile_id],
            outputs=[lite_travel_profile_label_confirm], queue=False, show_progress="hidden",
        )
        lite_travel_secret_display_event.then(
            fn=ui_handlers.handle_lite_travel_secret_key_change,
            inputs=[lite_travel_secret_display_name],
            outputs=[lite_travel_profile_label_confirm], queue=False, show_progress="hidden",
        )
        lite_travel_profile_label_event = lite_travel_profile_label_button.click(
            fn=ui_handlers.handle_update_lite_travel_secret_display,
            inputs=[
                lite_travel_secret_provider, lite_travel_local_key_reference,
                lite_travel_secret_registration_target, lite_travel_secret_profile_id,
                lite_travel_secret_display_name, lite_travel_profile_label_confirm,
                lite_travel_credential_profile_id, lite_travel_model_id,
            ],
            outputs=[lite_travel_secret_status, lite_travel_credential_profile_id, lite_travel_model_id],
        )
        lite_travel_profile_label_event.then(
            fn=ui_handlers.handle_refresh_lite_daily_ai_route,
            inputs=[lite_daily_credential_profile_id, lite_daily_model_id],
            outputs=[lite_daily_credential_profile_id, lite_daily_model_id, lite_daily_ai_status],
            queue=False, show_progress="hidden",
        )
        lite_phase5_diagnostics_button.click(
            fn=ui_handlers.handle_lite_phase5_diagnostics,
            outputs=[lite_phase5_diagnostics_status],
        )
        lite_phase5_diagnostic_export_button.click(
            fn=ui_handlers.handle_lite_phase5_diagnostic_export,
            outputs=[lite_phase5_diagnostics_status],
        )
        lite_phase5_plan_button.click(
            fn=ui_handlers.handle_lite_phase5_plan_update,
            inputs=[lite_phase5_database_name],
            outputs=[lite_phase5_operation, lite_phase5_update_status, lite_phase5_run_button],
        )
        lite_phase5_run_button.click(
            fn=ui_handlers.handle_lite_phase5_run_update,
            inputs=[lite_phase5_operation, lite_phase5_update_confirm, lite_connectivity_flow],
            outputs=[
                lite_phase5_operation,
                lite_phase5_update_status,
                lite_connectivity_card,
                lite_worker_update_guide,
            ],
            trigger_mode="once", concurrency_limit=1,
            concurrency_id="app-update-mutation",
        )
        lite_phase5_devices_button.click(
            fn=ui_handlers.handle_lite_phase5_devices,
            outputs=[lite_phase5_devices_status],
        )
        lite_phase5_revoke_all_button.click(
            fn=ui_handlers.handle_lite_phase5_revoke_all_devices,
            inputs=[lite_phase5_revoke_all_confirm],
            outputs=[lite_phase5_devices_status],
        )
        lite_phase5_revoke_device_button.click(
            fn=ui_handlers.handle_lite_phase5_revoke_device,
            inputs=[lite_phase5_device_id, lite_phase5_revoke_device_confirm],
            outputs=[lite_phase5_devices_status],
        )
        lite_phase5_retention_preview_button.click(
            fn=lambda: ui_handlers.handle_lite_phase5_retention(True),
            outputs=[lite_phase5_retention_status],
        )
        lite_phase5_retention_run_button.click(
            fn=lambda: ui_handlers.handle_lite_phase5_retention(False),
            outputs=[lite_phase5_retention_status],
        )
        external_event_type_dropdown.change(
            fn=ui_handlers.handle_external_event_type_change,
            inputs=[external_event_type_dropdown],
            outputs=[external_event_data_json]
        )
        external_event_test_button.click(
            fn=ui_handlers.handle_test_external_event,
            inputs=[
                current_room_name,
                external_event_type_dropdown,
                external_event_source_input,
                external_event_notify_checkbox,
                external_event_importance_dropdown,
                external_event_data_json,
            ],
            outputs=[external_event_result]
        )

        # --- 外部接続 / Twitter ---
        twitter_auth_mode_radio.change(
            fn=ui_handlers.handle_twitter_auth_mode_change,
            inputs=[twitter_auth_mode_radio],
            outputs=[twitter_browser_auth_group, twitter_api_auth_group]
        )
        twitter_load_settings_button.click(
            fn=ui_handlers.handle_load_twitter_settings,
            inputs=[current_room_name],
            outputs=[
                twitter_enabled_checkbox,
                twitter_auth_mode_radio,
                twitter_posting_summary_input,
                twitter_posting_guidelines_input,
                twitter_auto_post_checkbox,
                twitter_notify_on_approval_checkbox,
                twitter_api_key_input,
                twitter_api_secret_input,
                twitter_access_token_input,
                twitter_access_token_secret_input,
                twitter_browser_auth_group,
                twitter_api_auth_group,
                twitter_is_premium_checkbox,
                twitter_privacy_filter_checkbox,
                twitter_fetch_thread_checkbox,
                twitter_thread_fetch_count_number,
            ]
        )
        twitter_check_session_button.click(
            fn=ui_handlers.handle_check_twitter_session,
            inputs=[current_room_name],
            outputs=[twitter_session_status]
        )
        twitter_login_button.click(
            fn=ui_handlers.handle_twitter_login,
            inputs=[current_room_name],
            outputs=[twitter_session_status]
        )
        twitter_cookie_import_button.click(
            fn=ui_handlers.handle_twitter_cookie_import,
            inputs=[twitter_cookie_input, current_room_name],
            outputs=[twitter_session_status]
        )
        twitter_test_api_button.click(
            fn=ui_handlers.handle_test_twitter_api,
            inputs=[
                twitter_api_key_input,
                twitter_api_secret_input,
                twitter_access_token_input,
                twitter_access_token_secret_input,
            ],
            outputs=[twitter_test_result]
        )
        twitter_save_button.click(
            fn=lambda *args: (ui_handlers.handle_save_twitter_settings(*args), "Twitter状態: 設定を保存しました。")[1],
            inputs=[
                current_room_name,
                twitter_enabled_checkbox,
                twitter_auth_mode_radio,
                twitter_api_key_input,
                twitter_api_secret_input,
                twitter_access_token_input,
                twitter_access_token_secret_input,
                twitter_posting_summary_input,
                twitter_posting_guidelines_input,
                twitter_auto_post_checkbox,
                twitter_notify_on_approval_checkbox,
                twitter_is_premium_checkbox,
                twitter_privacy_filter_checkbox,
                twitter_fetch_thread_checkbox,
                twitter_thread_fetch_count_number,
            ],
            outputs=[twitter_status]
        )
        twitter_refresh_pending_button.click(
            fn=ui_handlers.handle_refresh_twitter_pending,
            inputs=[current_room_name],
            outputs=[twitter_pending_df]
        )
        twitter_pending_df.select(
            fn=ui_handlers.handle_load_selected_twitter_draft,
            inputs=[twitter_pending_df],
            outputs=[
                twitter_selected_draft_id_state,
                twitter_draft_editor,
                twitter_draft_warnings,
                twitter_reply_preview,
                twitter_reply_url_state,
                twitter_reply_id_state,
                twitter_media_file,
                twitter_media_gallery,
            ]
        )
        twitter_load_selected_draft_button.click(
            fn=ui_handlers.handle_load_twitter_draft_by_button,
            inputs=[twitter_selected_draft_id_state],
            outputs=[
                twitter_selected_draft_id_state,
                twitter_draft_editor,
                twitter_draft_warnings,
                twitter_reply_preview,
                twitter_reply_url_state,
                twitter_reply_id_state,
                twitter_media_file,
                twitter_media_gallery,
            ]
        )
        twitter_media_file.change(
            fn=ui_handlers.handle_twitter_media_file_change,
            inputs=[twitter_media_file],
            outputs=[twitter_media_gallery],
            show_progress="hidden",
        )
        twitter_approve_button.click(
            fn=ui_handlers.handle_approve_twitter_tweet,
            inputs=[
                twitter_selected_draft_id_state,
                twitter_draft_editor,
                twitter_reply_url_state,
                twitter_media_file,
            ],
            outputs=[
                twitter_pending_df,
                twitter_history_df,
                twitter_selected_draft_id_state,
                twitter_draft_editor,
                twitter_approval_detail,
                twitter_media_file,
                twitter_media_gallery,
            ]
        )
        twitter_reject_button.click(
            fn=ui_handlers.handle_reject_twitter_tweet,
            inputs=[twitter_selected_draft_id_state],
            outputs=[
                twitter_pending_df,
                twitter_history_df,
                twitter_selected_draft_id_state,
                twitter_draft_editor,
                twitter_approval_detail,
                twitter_media_file,
                twitter_media_gallery,
            ]
        )
        twitter_refresh_history_button.click(
            fn=ui_handlers.handle_refresh_twitter_history,
            outputs=[twitter_history_df]
        )
        twitter_history_df.select(
            fn=ui_handlers.handle_twitter_history_select,
            inputs=[twitter_history_df],
            outputs=[twitter_history_selected_id_state, twitter_history_detail]
        )
        twitter_history_retry_button.click(
            fn=ui_handlers.handle_twitter_history_retry_lite,
            inputs=[twitter_history_selected_id_state],
            outputs=[twitter_pending_df, twitter_history_df, twitter_history_detail]
        )
        twitter_history_delete_button.click(
            fn=ui_handlers.handle_delete_twitter_history,
            inputs=[twitter_history_selected_id_state],
            outputs=[twitter_history_df]
        )

        # --- 外部接続 / Roblox ---
        save_cloudflare_url_button.click(
            fn=ui_handlers.handle_save_cloudflare_url,
            inputs=[current_room_name, roblox_webhook_domain_input],
            outputs=None
        )
        save_roblox_settings_button.click(
            fn=ui_handlers.handle_save_roblox_settings,
            inputs=[
                current_room_name,
                roblox_api_key_input,
                roblox_universe_id_input,
                roblox_topic_input,
                roblox_webhook_enabled_checkbox,
                roblox_activation_mode_radio,
                roblox_webhook_domain_input,
                roblox_filtering_enabled_checkbox,
            ],
            outputs=[roblox_webhook_secret_input]
        )
        test_roblox_connection_button.click(
            fn=ui_handlers.handle_test_roblox_connection,
            inputs=[
                current_room_name,
                roblox_api_key_input,
                roblox_universe_id_input,
                roblox_topic_input,
            ],
            outputs=[roblox_test_result_output]
        )
        roblox_webhook_regenerate_button.click(
            fn=ui_handlers.handle_regenerate_roblox_webhook_secret,
            inputs=[current_room_name],
            outputs=[roblox_webhook_secret_input]
        )
        roblox_webhook_refresh_logs_button.click(
            fn=ui_handlers.handle_refresh_roblox_webhook_logs,
            outputs=[roblox_webhook_logs_display]
        )

        # --- 外部接続 / 拡張ツール ---
        custom_tools_enabled_checkbox.change(
            fn=ui_handlers.handle_custom_tools_enabled_change,
            inputs=[custom_tools_enabled_checkbox],
            outputs=None
        )
        local_plugin_refresh_button.click(
            fn=ui_handlers.handle_refresh_local_plugin_files,
            outputs=[local_plugin_file_dropdown]
        )
        local_plugin_file_dropdown.change(
            fn=ui_handlers.handle_load_plugin_code,
            inputs=[local_plugin_file_dropdown],
            outputs=[local_plugin_code_editor, local_plugin_enabled_checkbox]
        )
        local_plugin_create_button.click(
            fn=ui_handlers.handle_create_new_plugin,
            inputs=[local_plugin_new_filename_input],
            outputs=[local_plugin_file_dropdown, local_plugin_status]
        )
        local_plugin_save_button.click(
            fn=ui_handlers.handle_save_plugin_code_lite,
            inputs=[local_plugin_file_dropdown, local_plugin_code_editor, local_plugin_enabled_checkbox],
            outputs=[local_plugin_status, local_plugin_file_dropdown]
        )
        local_plugin_delete_button.click(
            fn=ui_handlers.handle_delete_plugin,
            inputs=[local_plugin_file_dropdown],
            outputs=[local_plugin_file_dropdown, local_plugin_status]
        )
        refresh_mcp_servers_button.click(
            fn=ui_handlers.handle_refresh_mcp_servers_lite,
            outputs=[mcp_servers_df]
        )
        mcp_server_type_dropdown.change(
            fn=ui_handlers.handle_mcp_type_change,
            inputs=[mcp_server_type_dropdown],
            outputs=[mcp_server_command_input, mcp_server_args_input]
        )
        add_mcp_server_button.click(
            fn=ui_handlers.handle_add_mcp_server,
            inputs=[
                mcp_server_name_input,
                mcp_server_type_dropdown,
                mcp_server_command_input,
                mcp_server_args_input,
                mcp_server_enabled_checkbox,
            ],
            outputs=[mcp_servers_df, mcp_status]
        )
        mcp_servers_df.change(
            fn=ui_handlers.handle_mcp_servers_df_change,
            inputs=[mcp_servers_df],
            outputs=None
        )
        mcp_servers_df.select(
            fn=ui_handlers.handle_mcp_server_select,
            inputs=[mcp_servers_df],
            outputs=[mcp_selected_server_state]
        )
        edit_mcp_server_button.click(
            fn=ui_handlers.handle_edit_mcp_server,
            inputs=[mcp_selected_server_state],
            outputs=[
                mcp_server_name_input,
                mcp_server_type_dropdown,
                mcp_server_command_input,
                mcp_server_args_input,
                mcp_server_enabled_checkbox,
            ]
        )
        remove_mcp_server_button.click(
            fn=ui_handlers.handle_remove_mcp_server,
            inputs=[mcp_selected_server_state],
            outputs=[mcp_servers_df]
        )
        test_mcp_connection_button.click(
            fn=ui_handlers.handle_test_mcp_connection,
            inputs=[mcp_selected_server_state],
            outputs=[mcp_status, mcp_tools_df]
        )
        mcp_tools_df.change(
            fn=ui_handlers.handle_mcp_tools_config_change,
            inputs=[mcp_tools_df, mcp_selected_server_state],
            outputs=None
        )

# --- API Key / Webhook Events ---# --- API Key / Webhook Events ---
        settings_rotation_checkbox.change(
            fn=ui_handlers.handle_rotation_setting_change,
            inputs=[settings_rotation_checkbox],
            outputs=[common_settings_status]
        )

        paid_keys_checkbox_group.change(
            fn=ui_handlers.handle_paid_keys_change,
            inputs=[paid_keys_checkbox_group],
            outputs=[api_key_dropdown, paid_keys_checkbox_group]
        )

        allow_external_connection_checkbox.change(
            fn=ui_handlers.handle_allow_external_connection_change,
            inputs=[allow_external_connection_checkbox],
            outputs=[common_settings_status]
        )


        # --- 天気・環境連携イベント ---
        weather_search_btn.click(
            fn=ui_handlers.handle_weather_search,
            inputs=[weather_city_input],
            outputs=[weather_candidate_dropdown]
        )

        weather_candidate_dropdown.change(
            fn=ui_handlers.handle_weather_candidate_change,
            inputs=[weather_candidate_dropdown],
            outputs=[weather_lat_display, weather_lon_display]
        )

        weather_refresh_btn.click(
            fn=ui_handlers.handle_weather_manual_refresh,
            inputs=None,
            outputs=[weather_status_preview]
        )

        weather_save_btn.click(
            fn=ui_handlers.handle_save_weather_settings,
            inputs=[weather_city_input, weather_candidate_dropdown, enable_weather_context_cb, enable_weather_scenery_cb],
            outputs=[weather_status_preview, common_settings_status]
        )

        # --- Googleカレンダー連携設定の配線 ---
        open_gcal_guide_btn.click(
            fn=ui_handlers.handle_open_gcal_guide,
            outputs=[doc_viewer_overlay, doc_viewer_display],
            show_progress="hidden",
            js="() => { const o = document.getElementById('doc_viewer_overlay'); if (o) o.style.removeProperty('display'); }"
        )
        gcal_generate_url_btn.click(
            fn=ui_handlers.handle_gcal_generate_url,
            inputs=[gcal_client_id, gcal_client_secret],
            outputs=[gcal_auth_url_box]
        )
        gcal_auth_btn.click(
            fn=ui_handlers.handle_gcal_exchange_code,
            inputs=[gcal_client_id, gcal_client_secret, gcal_code_input],
            outputs=[gcal_status_md, gcal_calendar_select]
        )
        gcal_revoke_btn.click(
            fn=ui_handlers.handle_gcal_revoke,
            inputs=[],
            outputs=[gcal_status_md, gcal_enabled_cb]
        )
        gcal_refresh_calendars_btn.click(
            fn=ui_handlers.handle_gcal_refresh_calendars,
            inputs=[],
            outputs=[gcal_calendar_select]
        )
        gcal_save_btn.click(
            fn=ui_handlers.handle_save_gcal_settings,
            inputs=[gcal_enabled_cb, gcal_client_id, gcal_client_secret, gcal_calendar_select,
                    gcal_sync_interval, gcal_exclude_keywords, gcal_mask_private_cb, gcal_reminder_sync_cb],
            outputs=[gcal_status_md, common_settings_status]
        )
        # 有効化トグルは即時保存（保存ボタンを押さなくてもリロード/再起動で維持される）。
        # 冪等化済み（値が変わらなければ書き込まない）。ユーザー操作時のみ発火させるため、
        # demo.load等のプログラム的な値設定では .change を誘発しない（起動連鎖・固まり対策）。
        gcal_enabled_cb.change(
            fn=ui_handlers.handle_gcal_toggle_enabled,
            inputs=[gcal_enabled_cb],
            outputs=[gcal_status_md],
            show_progress="hidden"
        )

        debug_mode_checkbox.change(
            fn=lambda enabled: ui_handlers.handle_save_global_setting_delta("debug_mode", bool(enabled), "デバッグモード", skip_grace=True),
            inputs=[debug_mode_checkbox],
            outputs=[common_settings_status]
        )

        global_reasoning_inputs = [
            provider_radio, model_dropdown, openai_profile_dropdown, openai_model_dropdown,
            openai_base_url_input, anthropic_model_dropdown,
        ]
        room_reasoning_inputs = [
            room_dropdown, room_provider_radio, room_model_dropdown, room_openai_profile_dropdown,
            room_openai_model_dropdown, room_openai_base_url_input, room_anthropic_model_dropdown,
        ]
        wire_response_reasoning_events(
            demo, global_reasoning_panel, room_reasoning_panel,
            global_reasoning_inputs, room_reasoning_inputs,
        )
        from gemini_connection_ui import wire_gemini_connection_events
        from ui_handlers import response_reasoning as reasoning_handlers
        gemini_connection_events = wire_gemini_connection_events(
            demo, global_gemini_connection_panel, room_gemini_connection_panel,
            room_dropdown, provider_radio, room_provider_radio,
            vertex_key_panel=vertex_key_management_panel,
        )
        from gemini_connection_ui import wire_provider_connection_events
        gemini_connection_events.update(wire_provider_connection_events(
            provider_radio, room_provider_radio, room_dropdown, is_switching_room,
            global_gemini_connection_panel, room_gemini_connection_panel,
            [google_settings_group, openai_settings_group, anthropic_settings_group,
             claude_subscription_settings_group, common_local_settings_group],
            [room_google_settings_group, room_openai_settings_group, room_anthropic_settings_group,
             room_claude_subscription_settings_group, room_local_settings_group,
             room_claude_subscription_delegation_warning, room_model_dropdown,
             room_api_key_dropdown, room_rotation_dropdown],
            global_ai_studio_settings, room_ai_studio_settings, room_settings_save_status,
            gemini_connection_events,
            common_refresh=refresh_common_settings_button,
            room_refresh=refresh_room_settings_button,
            common_accordion=common_provider_accordion, room_accordion=room_provider_accordion,
        ))
        for connection_event in gemini_connection_events.values():
            # 同モデルでも接続を変えると別の推論設定になる。保存失敗時も実効値を再照合する。
            connection_event.then(
                fn=reasoning_handlers.load_global,
                inputs=global_reasoning_inputs, outputs=global_reasoning_panel["outputs"],
                show_progress="hidden", api_visibility="private",
            ).then(
                fn=reasoning_handlers.load_room,
                inputs=room_reasoning_inputs, outputs=room_reasoning_panel["outputs"],
                show_progress="hidden", api_visibility="private",
            ).then(
                fn=ui_handlers.refresh_chat_connection_input,
                inputs=[room_dropdown], outputs=[chat_input_multimodal],
                show_progress="hidden", api_visibility="private",
            )

# --- Multi-Provider Events ---

        openai_profile_dropdown.change(
            fn=ui_handlers.handle_openai_profile_select,
            inputs=[openai_profile_dropdown],
            outputs=[openai_base_url_input, openai_api_key_input, openai_model_dropdown, openai_temperature_slider, openai_top_p_slider, openai_max_tokens_input, openai_free_only_checkbox]
        )

        save_openai_config_button.click(
            fn=ui_handlers.handle_save_openai_config,
            inputs=[
                openai_profile_dropdown, openai_base_url_input, openai_api_key_input, openai_model_dropdown,
                openai_temperature_slider, openai_top_p_slider, openai_max_tokens_input, openai_tool_use_checkbox
            ],
            outputs=None
        )

        save_anthropic_config_button.click(
            fn=ui_handlers.handle_save_anthropic_config,
            inputs=[anthropic_api_key_input, anthropic_model_dropdown],
            outputs=None
        )

        save_claude_subscription_config_button.click(
            fn=ui_handlers.handle_save_claude_subscription_config,
            inputs=[claude_subscription_oauth_token_input, claude_subscription_model_dropdown],
            outputs=[claude_subscription_status]
        )

        test_claude_subscription_button.click(
            fn=ui_handlers.handle_test_claude_subscription_connection,
            inputs=[claude_subscription_oauth_token_input, claude_subscription_model_dropdown],
            outputs=[claude_subscription_status]
        )

        fetch_claude_subscription_models_button.click(
            fn=ui_handlers.handle_fetch_claude_subscription_models,
            inputs=[claude_subscription_oauth_token_input, claude_subscription_model_dropdown],
            outputs=[claude_subscription_model_dropdown, claude_subscription_status]
        )

        save_agent_delegation_settings_button.click(
            fn=ui_handlers.handle_save_agent_delegation_settings,
            inputs=[
                agent_delegation_max_concurrent_input,
                agent_delegation_max_turns_input,
                agent_delegation_timeout_input,
                agent_delegation_auto_tune_checkbox,
                agent_delegation_exec_provider_dropdown,
                agent_delegation_exec_profile_dropdown,
                agent_delegation_exec_model_dropdown,
                agent_delegation_wake_chain_max_depth_input,
                agent_delegation_wake_daily_cap_input,
                agent_delegation_wake_min_interval_input,
                agent_delegation_tier_fast_provider_dropdown,
                agent_delegation_tier_fast_profile_dropdown,
                agent_delegation_tier_fast_model_dropdown,
                agent_delegation_tier_balanced_provider_dropdown,
                agent_delegation_tier_balanced_profile_dropdown,
                agent_delegation_tier_balanced_model_dropdown,
                agent_delegation_tier_deep_provider_dropdown,
                agent_delegation_tier_deep_profile_dropdown,
                agent_delegation_tier_deep_model_dropdown,
                agent_delegation_task_tier_deep_research_dropdown,
                agent_delegation_task_tier_anthology_dropdown,
                agent_delegation_task_tier_review_dropdown,
            ],
            outputs=[agent_delegation_status]
        )

        fetch_agent_delegation_exec_models_button.click(
            fn=ui_handlers.handle_fetch_internal_models,
            inputs=[agent_delegation_exec_provider_dropdown, agent_delegation_exec_profile_dropdown, agent_delegation_exec_model_dropdown],
            outputs=[agent_delegation_exec_model_dropdown],
            show_progress="hidden",
        )

        agent_delegation_exec_provider_dropdown.change(
            fn=ui_handlers.handle_delegation_exec_provider_change,
            inputs=[agent_delegation_exec_provider_dropdown, agent_delegation_exec_profile_dropdown, agent_delegation_exec_model_dropdown],
            outputs=[agent_delegation_exec_profile_dropdown, agent_delegation_exec_model_dropdown],
            show_progress="hidden",
            queue=False,
        )

        fetch_agent_delegation_tier_fast_models_button.click(
            fn=ui_handlers.handle_fetch_internal_models,
            inputs=[agent_delegation_tier_fast_provider_dropdown, agent_delegation_tier_fast_profile_dropdown, agent_delegation_tier_fast_model_dropdown],
            outputs=[agent_delegation_tier_fast_model_dropdown],
            show_progress="hidden",
        )

        agent_delegation_tier_fast_provider_dropdown.change(
            fn=ui_handlers.handle_delegation_exec_provider_change,
            inputs=[agent_delegation_tier_fast_provider_dropdown, agent_delegation_tier_fast_profile_dropdown, agent_delegation_tier_fast_model_dropdown],
            outputs=[agent_delegation_tier_fast_profile_dropdown, agent_delegation_tier_fast_model_dropdown],
            show_progress="hidden",
            queue=False,
        )

        fetch_agent_delegation_tier_balanced_models_button.click(
            fn=ui_handlers.handle_fetch_internal_models,
            inputs=[agent_delegation_tier_balanced_provider_dropdown, agent_delegation_tier_balanced_profile_dropdown, agent_delegation_tier_balanced_model_dropdown],
            outputs=[agent_delegation_tier_balanced_model_dropdown],
            show_progress="hidden",
        )

        agent_delegation_tier_balanced_provider_dropdown.change(
            fn=ui_handlers.handle_delegation_exec_provider_change,
            inputs=[agent_delegation_tier_balanced_provider_dropdown, agent_delegation_tier_balanced_profile_dropdown, agent_delegation_tier_balanced_model_dropdown],
            outputs=[agent_delegation_tier_balanced_profile_dropdown, agent_delegation_tier_balanced_model_dropdown],
            show_progress="hidden",
            queue=False,
        )

        fetch_agent_delegation_tier_deep_models_button.click(
            fn=ui_handlers.handle_fetch_internal_models,
            inputs=[agent_delegation_tier_deep_provider_dropdown, agent_delegation_tier_deep_profile_dropdown, agent_delegation_tier_deep_model_dropdown],
            outputs=[agent_delegation_tier_deep_model_dropdown],
            show_progress="hidden",
        )

        agent_delegation_tier_deep_provider_dropdown.change(
            fn=ui_handlers.handle_delegation_exec_provider_change,
            inputs=[agent_delegation_tier_deep_provider_dropdown, agent_delegation_tier_deep_profile_dropdown, agent_delegation_tier_deep_model_dropdown],
            outputs=[agent_delegation_tier_deep_profile_dropdown, agent_delegation_tier_deep_model_dropdown],
            show_progress="hidden",
            queue=False,
        )

        fetch_room_agent_delegation_exec_models_button.click(
            fn=ui_handlers.handle_fetch_internal_models,
            inputs=[room_agent_delegation_exec_provider_dropdown, room_agent_delegation_exec_profile_dropdown, room_agent_delegation_exec_model_dropdown],
            outputs=[room_agent_delegation_exec_model_dropdown],
            show_progress="hidden",
        )

        room_agent_delegation_exec_provider_dropdown.change(
            fn=ui_handlers.handle_delegation_exec_provider_change,
            inputs=[room_agent_delegation_exec_provider_dropdown, room_agent_delegation_exec_profile_dropdown, room_agent_delegation_exec_model_dropdown],
            outputs=[room_agent_delegation_exec_profile_dropdown, room_agent_delegation_exec_model_dropdown],
            show_progress="hidden",
            queue=False,
        )

        fetch_room_agent_delegation_review_models_button.click(
            fn=ui_handlers.handle_fetch_internal_models,
            inputs=[room_agent_delegation_review_provider_dropdown, room_agent_delegation_review_profile_dropdown, room_agent_delegation_review_model_dropdown],
            outputs=[room_agent_delegation_review_model_dropdown],
            show_progress="hidden",
        )

        room_agent_delegation_review_provider_dropdown.change(
            fn=ui_handlers.handle_delegation_exec_provider_change,
            inputs=[room_agent_delegation_review_provider_dropdown, room_agent_delegation_review_profile_dropdown, room_agent_delegation_review_model_dropdown],
            outputs=[room_agent_delegation_review_profile_dropdown, room_agent_delegation_review_model_dropdown],
            show_progress="hidden",
            queue=False,
        )

        save_room_agent_delegation_event = save_room_agent_delegation_settings_button.click(
            fn=ui_handlers.handle_save_room_agent_delegation_settings,
            inputs=[
                current_room_name,
                room_agent_delegation_enabled_checkbox,
                room_agent_delegation_permission_tier_dropdown,
                room_agent_delegation_allow_web_checkbox,
                room_agent_delegation_wake_on_completion_checkbox,
                room_agent_delegation_wake_respect_quiet_hours_checkbox,
                room_agent_delegation_exec_provider_dropdown,
                room_agent_delegation_exec_profile_dropdown,
                room_agent_delegation_exec_model_dropdown,
                room_agent_delegation_review_iterations_number,
                room_agent_delegation_review_provider_dropdown,
                room_agent_delegation_review_profile_dropdown,
                room_agent_delegation_review_model_dropdown,
            ],
            outputs=[room_agent_delegation_status],
            show_progress="hidden",
            queue=False
        )
        save_room_agent_delegation_event.then(
            fn=ui_handlers.load_atelier_delegation_readiness,
            inputs=[current_room_name],
            outputs=[atelier_delegation_readiness, prepare_atelier_delegation_button],
            show_progress="hidden",
            queue=False,
        )

        prepare_atelier_delegation_button.click(
            fn=ui_handlers.handle_prepare_atelier_delegation,
            inputs=[current_room_name],
            outputs=[
                atelier_delegation_readiness,
                room_agent_delegation_enabled_checkbox,
                room_agent_delegation_wake_on_completion_checkbox,
                room_agent_delegation_wake_respect_quiet_hours_checkbox,
                room_persona_workspace_permission_tier_dropdown,
                atelier_serve_enabled_checkbox,
                atelier_delegation_setup_status,
                prepare_atelier_delegation_button,
            ],
            show_progress="hidden",
            queue=False,
        )

        refresh_atelier_delegation_readiness_button.click(
            fn=ui_handlers.load_atelier_delegation_readiness,
            inputs=[current_room_name],
            outputs=[atelier_delegation_readiness, prepare_atelier_delegation_button],
            show_progress="hidden",
            queue=False,
        )

        save_room_persona_contract_button.click(
            fn=ui_handlers.handle_save_room_persona_contract,
            inputs=[
                current_room_name,
                room_persona_contract_enabled_checkbox,
                room_persona_contract_persona_name_input,
                room_persona_contract_user_name_input,
                room_persona_contract_preferred_address_input,
                room_persona_contract_forbidden_address_input,
                room_persona_contract_required_terms_input,
                room_persona_contract_forbidden_terms_input,
                room_persona_contract_tone_rules_input,
                room_persona_contract_forbidden_severity_dropdown,
                room_persona_contract_required_severity_dropdown,
                room_persona_contract_address_severity_dropdown,
            ],
            outputs=[room_persona_contract_status],
            show_progress="hidden",
            queue=False
        )

        save_room_persona_workspace_event = save_room_persona_workspace_settings_button.click(
            fn=ui_handlers.handle_save_room_persona_workspace_settings,
            inputs=[
                current_room_name,
                room_persona_workspace_enabled_state,
                room_persona_workspace_permission_tier_dropdown,
            ],
            outputs=[room_persona_workspace_status],
            show_progress="hidden",
            queue=False
        )
        save_room_persona_workspace_event.then(
            fn=ui_handlers.load_atelier_delegation_readiness,
            inputs=[current_room_name],
            outputs=[atelier_delegation_readiness, prepare_atelier_delegation_button],
            show_progress="hidden",
            queue=False,
        )

        refresh_agent_delegation_tasks_button.click(
            fn=ui_handlers.refresh_agent_delegation_task_view,
            inputs=None,
            outputs=[
                agent_delegation_tasks_df,
                agent_delegation_task_dropdown,
                agent_delegation_cost_summary,
                agent_delegation_task_log_textbox,
            ],
            show_progress="hidden",
            queue=False
        )

        resume_agent_delegation_task_button.click(
            fn=ui_handlers.handle_resume_agent_delegation_task,
            inputs=[agent_delegation_task_dropdown],
            outputs=[
                agent_delegation_tasks_df,
                agent_delegation_task_dropdown,
                agent_delegation_cost_summary,
                agent_delegation_task_log_textbox,
            ],
            show_progress="hidden",
            queue=False
        )

        delete_agent_delegation_task_button.click(
            fn=ui_handlers.handle_delete_agent_delegation_task,
            inputs=[agent_delegation_task_dropdown],
            outputs=[
                agent_delegation_tasks_df,
                agent_delegation_task_dropdown,
                agent_delegation_cost_summary,
                agent_delegation_task_log_textbox,
            ],
            show_progress="hidden",
            queue=False
        )

        clear_finished_agent_delegation_tasks_button.click(
            fn=ui_handlers.handle_clear_finished_agent_delegation_tasks,
            inputs=None,
            outputs=[
                agent_delegation_tasks_df,
                agent_delegation_task_dropdown,
                agent_delegation_cost_summary,
                agent_delegation_task_log_textbox,
            ],
            show_progress="hidden",
            queue=False
        )

        agent_delegation_tasks_df.select(
            fn=ui_handlers.handle_agent_delegation_task_row_select,
            inputs=[agent_delegation_tasks_df],
            outputs=[
                agent_delegation_task_dropdown,
                agent_delegation_task_log_textbox,
            ],
            show_progress="hidden",
            queue=False
        )

        agent_delegation_task_dropdown.change(
            fn=ui_handlers.load_agent_delegation_task_log,
            inputs=[agent_delegation_task_dropdown],
            outputs=[agent_delegation_task_log_textbox],
            show_progress="hidden",
            queue=False
        )

        steer_agent_delegation_task_button.click(
            fn=ui_handlers.handle_steer_agent_delegation_task,
            inputs=[agent_delegation_task_dropdown, agent_delegation_steer_textbox],
            outputs=[
                agent_delegation_tasks_df,
                agent_delegation_task_dropdown,
                agent_delegation_cost_summary,
                agent_delegation_task_log_textbox,
                agent_delegation_steer_textbox,
            ],
            show_progress="hidden",
            queue=False
        )

        share_research_result_button.click(
            fn=ui_handlers.handle_share_research_result_from_ui,
            inputs=[agent_delegation_task_dropdown],
            outputs=[
                agent_delegation_tasks_df,
                agent_delegation_task_dropdown,
                agent_delegation_cost_summary,
                agent_delegation_task_log_textbox,
            ],
            show_progress="hidden",
            queue=False
        )

        refresh_atelier_button.click(
            fn=ui_handlers.refresh_atelier_view,
            inputs=[current_room_name, atelier_view_state_radio],
            outputs=[
                atelier_works_df,
                atelier_work_dropdown,
                atelier_work_detail_textbox,
                atelier_status,
            ],
            show_progress="hidden",
            queue=False
        )

        atelier_view_state_radio.change(
            fn=ui_handlers.refresh_atelier_view,
            inputs=[current_room_name, atelier_view_state_radio],
            outputs=[
                atelier_works_df,
                atelier_work_dropdown,
                atelier_work_detail_textbox,
                atelier_status,
            ],
            show_progress="hidden",
            queue=False
        )

        atelier_works_df.select(
            fn=ui_handlers.handle_atelier_work_row_select,
            inputs=[current_room_name, atelier_works_df],
            outputs=[
                atelier_work_dropdown,
                atelier_work_detail_textbox,
            ],
            show_progress="hidden",
            queue=False
        )

        atelier_work_dropdown.change(
            fn=ui_handlers.load_atelier_work_detail,
            inputs=[current_room_name, atelier_work_dropdown],
            outputs=[atelier_work_detail_textbox],
            show_progress="hidden",
            queue=False
        )

        delete_archived_atelier_button.click(
            fn=ui_handlers.handle_delete_archived_atelier_work,
            inputs=[current_room_name, atelier_work_dropdown, atelier_view_state_radio],
            outputs=[
                atelier_works_df,
                atelier_work_dropdown,
                atelier_work_detail_textbox,
                atelier_status,
            ],
            show_progress="hidden",
            queue=False
        )

        refresh_atelier_assets_button.click(
            fn=ui_handlers.refresh_atelier_file_and_app_view,
            inputs=[current_room_name],
            outputs=[
                atelier_file_explorer,
                atelier_download_button,
                atelier_apps_df,
                atelier_app_dropdown,
                atelier_app_detail,
                atelier_app_qr_image,
                atelier_app_open_guide,
                atelier_asset_status,
            ],
            show_progress="hidden",
            queue=False
        )

        atelier_file_explorer.change(
            fn=ui_handlers.handle_atelier_file_select,
            inputs=[current_room_name, atelier_file_explorer],
            outputs=[atelier_download_button, atelier_asset_status],
            show_progress="hidden",
            queue=False
        )

        atelier_apps_df.select(
            fn=ui_handlers.handle_atelier_app_row_select,
            inputs=[current_room_name, atelier_apps_df],
            outputs=[atelier_app_dropdown, atelier_app_detail, atelier_app_qr_image, atelier_app_open_guide],
            show_progress="hidden",
            queue=False
        )

        atelier_app_dropdown.change(
            fn=ui_handlers.handle_atelier_app_dropdown_change,
            inputs=[current_room_name, atelier_app_dropdown],
            outputs=[atelier_app_detail, atelier_app_qr_image, atelier_app_open_guide],
            show_progress="hidden",
            queue=False
        )

        atelier_app_icon_save_button.click(
            fn=ui_handlers.handle_set_atelier_app_icon,
            inputs=[
                current_room_name,
                atelier_app_dropdown,
                atelier_app_icon_normal_upload,
                atelier_app_icon_maskable_upload,
            ],
            outputs=[
                atelier_app_icon_status,
                atelier_app_icon_normal_upload,
                atelier_app_icon_maskable_upload,
            ],
            show_progress="hidden",
            queue=False
        )

        refresh_atelier_app_pending_button.click(
            fn=ui_handlers.refresh_atelier_app_grants,
            inputs=[current_room_name],
            outputs=[
                atelier_app_pending_grants_df,
                atelier_app_active_grants_df,
                atelier_app_pending_selection_state,
                atelier_app_active_grant_selection_state,
                atelier_app_grants_status,
                atelier_app_grant_warning,
            ],
            show_progress="hidden",
            queue=False
        )

        refresh_atelier_app_active_button.click(
            fn=ui_handlers.refresh_atelier_app_grants,
            inputs=[current_room_name],
            outputs=[
                atelier_app_pending_grants_df,
                atelier_app_active_grants_df,
                atelier_app_pending_selection_state,
                atelier_app_active_grant_selection_state,
                atelier_app_grants_status,
                atelier_app_grant_warning,
            ],
            show_progress="hidden",
            queue=False
        )

        atelier_app_pending_grants_df.select(
            fn=ui_handlers.handle_atelier_app_pending_select,
            inputs=[current_room_name, atelier_app_pending_grants_df],
            outputs=[atelier_app_pending_selection_state, atelier_app_grants_status, atelier_app_grant_warning],
            show_progress="hidden",
            queue=False
        )

        atelier_app_active_grants_df.select(
            fn=ui_handlers.handle_atelier_app_active_grant_select,
            inputs=[atelier_app_active_grants_df],
            outputs=[atelier_app_active_grant_selection_state, atelier_app_grants_status, atelier_app_grant_warning],
            show_progress="hidden",
            queue=False
        )

        grant_atelier_app_scope_button.click(
            fn=ui_handlers.handle_grant_atelier_app_scope,
            inputs=[
                current_room_name,
                atelier_app_pending_selection_state,
                atelier_app_write_confirm_checkbox,
                atelier_app_outward_confirm_checkbox,
            ],
            outputs=[
                atelier_app_pending_grants_df,
                atelier_app_active_grants_df,
                atelier_app_pending_selection_state,
                atelier_app_grants_status,
                atelier_app_grant_warning,
            ],
            show_progress="hidden",
            queue=False
        )

        deny_atelier_app_scope_button.click(
            fn=ui_handlers.handle_deny_atelier_app_scope,
            inputs=[current_room_name, atelier_app_pending_selection_state],
            outputs=[
                atelier_app_pending_grants_df,
                atelier_app_active_grants_df,
                atelier_app_pending_selection_state,
                atelier_app_grants_status,
                atelier_app_grant_warning,
            ],
            show_progress="hidden",
            queue=False
        )

        revoke_atelier_app_scope_button.click(
            fn=ui_handlers.handle_revoke_atelier_app_scope,
            inputs=[current_room_name, atelier_app_active_grant_selection_state],
            outputs=[
                atelier_app_pending_grants_df,
                atelier_app_active_grants_df,
                atelier_app_active_grant_selection_state,
                atelier_app_grants_status,
                atelier_app_grant_warning,
            ],
            show_progress="hidden",
            queue=False
        )

        atelier_serve_save_event = atelier_serve_save_button.click(
            fn=ui_handlers.handle_save_atelier_serve_settings,
            inputs=[
                atelier_serve_enabled_checkbox,
                atelier_serve_host_input,
                atelier_serve_port_input,
                atelier_serve_https_port_input,
                atelier_serve_auto_tailscale_checkbox,
                atelier_api_enabled_checkbox,
                current_room_name,
                atelier_app_dropdown,
            ],
            outputs=[atelier_asset_status, atelier_serve_connection_help],
            show_progress="hidden",
            queue=False
        )
        atelier_serve_save_event.then(
            fn=ui_handlers.load_atelier_delegation_readiness,
            inputs=[current_room_name],
            outputs=[atelier_delegation_readiness, prepare_atelier_delegation_button],
            show_progress="hidden",
            queue=False,
        )

        enable_atelier_serve_for_apps_button.click(
            fn=ui_handlers.handle_enable_atelier_serve_for_apps,
            inputs=[current_room_name, atelier_app_dropdown],
            outputs=[
                atelier_serve_enabled_checkbox,
                atelier_asset_status,
                atelier_serve_connection_help,
                atelier_app_open_guide,
                atelier_delegation_readiness,
                prepare_atelier_delegation_button,
            ],
            show_progress="hidden",
            queue=False,
        )

        atelier_serve_tailscale_button.click(
            fn=ui_handlers.handle_configure_tailscale_atelier_https,
            inputs=[current_room_name, atelier_app_dropdown],
            outputs=[atelier_serve_connection_help, atelier_asset_status],
            show_progress="hidden",
            queue=False
        )

        save_common_local_config_button.click(
            fn=ui_handlers.handle_save_common_local_config,
            inputs=[common_local_model_path_input, common_local_n_ctx_input],
            outputs=None
        )

        # 外部接続UIは退避中のため、Disclaimer/Twitterイベントは登録しない。

        # --- [Phase 3] 内部処理モデル設定ボタンのイベント ---


        # --- 内部処理モデル連動イベント ---
        for cat_comp, prof_comp, model_comp in [
            (internal_processing_category, internal_processing_profile, internal_processing_model),
            (internal_summarization_category, internal_summarization_profile, internal_summarization_model),
            (internal_translation_category, internal_translation_profile, internal_translation_model)
        ]:
            cat_comp.change(
                fn=ui_handlers.handle_internal_category_change,
                inputs=[cat_comp, prof_comp, model_comp],
                outputs=[prof_comp, model_comp]
            )
            prof_comp.change(
                fn=ui_handlers.handle_internal_profile_change,
                inputs=[prof_comp, model_comp],
                outputs=[model_comp]
            )

        # --- エンベディングプロバイダ連動 ---
        internal_embedding_provider.input(
            fn=ui_handlers.handle_internal_embedding_provider_change,
            inputs=[internal_embedding_provider],
            outputs=[internal_embedding_model]
        )

        # --- 内部処理モデル 取得ボタン連動 ---
        fetch_processing_models_btn.click(
            fn=ui_handlers.handle_fetch_internal_models,
            inputs=[internal_processing_category, internal_processing_profile, internal_processing_model],
            outputs=[internal_processing_model]
        )
        fetch_summarization_models_btn.click(
            fn=ui_handlers.handle_fetch_internal_models,
            inputs=[internal_summarization_category, internal_summarization_profile, internal_summarization_model],
            outputs=[internal_summarization_model]
        )
        fetch_translation_models_btn.click(
            fn=ui_handlers.handle_fetch_internal_models,
            inputs=[internal_translation_category, internal_translation_profile, internal_translation_model],
            outputs=[internal_translation_model]
        )

        save_internal_model_button.click(
            fn=ui_handlers.handle_save_internal_model_settings,
            inputs=[
                internal_processing_category, internal_processing_profile, internal_processing_model,
                internal_summarization_category, internal_summarization_profile, internal_summarization_model,
                internal_translation_category, internal_translation_profile, internal_translation_model,
                internal_embedding_provider, internal_embedding_model,
                internal_fallback_checkbox
            ],
            outputs=[internal_model_status]
        )

        reset_internal_model_button.click(
            fn=ui_handlers.handle_reset_internal_model_settings,
            inputs=None,
            outputs=[
                internal_processing_category, internal_processing_profile, internal_processing_model,
                internal_summarization_category, internal_summarization_profile, internal_summarization_model,
                internal_translation_category, internal_translation_profile, internal_translation_model,
                internal_embedding_provider, internal_embedding_model,
                internal_fallback_checkbox,
                internal_model_status
            ]
        )

        # --- アップデート・再起動関連のイベント ---
        # 再起動を旧タブ側で検知し、同一タブでリロードするポーリング。
        # サーバーが一度落ちてから復帰したことを条件にするため、
        # 更新ダウンロード中（サーバー稼働中）には誤発火しない。15分でタイムアウト。
        _restart_watch_js_body = """
            if (!window.__nexusRestartWatch) {
                window.__nexusRestartWatch = true;
                const started = Date.now();
                let wasDown = false;
                const timer = setInterval(async () => {
                    if (Date.now() - started > 15 * 60 * 1000) {
                        clearInterval(timer);
                        window.__nexusRestartWatch = false;
                        return;
                    }
                    try {
                        const res = await fetch(window.location.origin + "/?__nexus_ping=" + Date.now(), { cache: "no-store" });
                        if (res.ok) {
                            if (wasDown) {
                                clearInterval(timer);
                                window.location.reload();
                            }
                        } else if (res.status >= 500) {
                            wasDown = true;
                        }
                    } catch (e) {
                        wasDown = true;
                    }
                }, 3000);
            }
        """
        app_update_accordion.expand(
            fn=ui_handlers.handle_browser_runtime_status_check_with_progress,
            inputs=None,
            outputs=app_browser_runtime_outputs,
            show_progress="hidden",
            api_visibility="private",
            concurrency_id="app-update-mutation",
            concurrency_limit=1,
        )
        update_check_button.click(
            fn=ui_handlers.handle_check_update,
            outputs=[update_status_markdown, update_download_group, update_apply_button]
        ).then(
            fn=ui_handlers.handle_app_update_host_check,
            inputs=None, outputs=app_update_host_outputs,
            show_progress="hidden", api_visibility="private",
        ).then(
            fn=ui_handlers.handle_browser_runtime_status_check_with_progress,
            inputs=None, outputs=app_browser_runtime_outputs,
            show_progress="hidden", api_visibility="private",
            concurrency_id="app-update-mutation",
            concurrency_limit=1,
        ).then(
            fn=ui_handlers.handle_lite_update_check,
            inputs=[current_room_name], outputs=app_lite_update_outputs,
            show_progress="hidden", api_visibility="private",
            concurrency_id="lite-update-check", concurrency_limit=1,
        )
        app_update_host_migration_button.click(
            fn=None, inputs=None, outputs=[app_update_host_confirmed],
            js="""() => {
                return confirm('本体を新しい更新方式へ移行しますか？\\n現在の本体は変更せず、通常終了後に起動用ファイルを切り替えます。\\n別の移行状況ウィンドウで完了を確認してから、今までのStart.batで起動してください。') ? 'true' : '';
            }""",
            queue=False, api_visibility="private",
        )
        app_update_host_confirmed.change(
            fn=ui_handlers.handle_app_update_host_migration,
            inputs=[app_update_host_confirmed], outputs=app_update_host_outputs,
            trigger_mode="once", concurrency_limit=1,
            concurrency_id="app-update-mutation", api_visibility="private",
        )
        update_apply_button.click(
            fn=ui_handlers.handle_apply_update,
            outputs=[update_status_markdown],
            js="() => {" + _restart_watch_js_body + "}",
            trigger_mode="once", concurrency_limit=1,
            concurrency_id="app-update-mutation",
        )
        app_browser_runtime_check_button.click(
            fn=ui_handlers.handle_browser_runtime_status_check_with_progress,
            inputs=None,
            outputs=app_browser_runtime_outputs,
            show_progress="minimal",
            api_visibility="private",
            trigger_mode="once",
            concurrency_limit=1,
            concurrency_id="app-update-mutation",
        )
        app_browser_runtime_apply_button.click(
            fn=ui_handlers.handle_browser_runtime_apply,
            inputs=None,
            outputs=app_browser_runtime_outputs,
            trigger_mode="once",
            concurrency_limit=1,
            concurrency_id="app-update-mutation",
        )
        lite_runtime_repair_apply_button.click(
            fn=ui_handlers.handle_lite_runtime_repair_apply,
            outputs=[lite_runtime_repair_result],
            js="() => {" + _restart_watch_js_body + "}",
            trigger_mode="once",
            concurrency_limit=1,
            concurrency_id="app-update-mutation",
        )
        # 手動再起動: confirmの結果を隠しTextboxへ渡し、changeでハンドラを起動する
        # （確認キャンセルでfnが走らないようにするための既存パターン）。
        restart_app_button.click(
            fn=None,
            inputs=None,
            outputs=[restart_confirmed_state],
            js="""() => {
                if (!confirm('Nexus Arkを再起動しますか？\\n再起動後、このタブが自動でリロードされます。')) return '';
            """ + _restart_watch_js_body + """
                return 'true';
            }"""
        )
        restart_confirmed_state.change(
            fn=ui_handlers.handle_restart_app,
            inputs=[restart_confirmed_state],
            outputs=[update_status_markdown, restart_confirmed_state],
            trigger_mode="once", concurrency_limit=1,
            concurrency_id="app-update-mutation",
        )

        app_lite_update_button.click(
            fn=None, inputs=[app_lite_update_confirmation],
            outputs=[app_lite_update_confirmed],
            js="""(value) => {
                let proposal;
                try { proposal = JSON.parse(value); } catch { return ''; }
                return proposal.text && proposal.operation_id && confirm(proposal.text)
                    ? proposal.operation_id : '';
            }""",
            queue=False, api_visibility="private",
        )
        app_lite_update_confirmed.change(
            fn=ui_handlers.handle_lite_update_run,
            inputs=[app_lite_update_offer, app_lite_update_confirmed, current_room_name],
            outputs=app_lite_update_outputs,
            trigger_mode="once", concurrency_limit=1,
            concurrency_id="app-update-mutation", api_visibility="private",
        )
        app_lite_auth_recovery_button.click(
            fn=None, inputs=[app_lite_auth_recovery_confirmation],
            outputs=[app_lite_auth_recovery_confirmed],
            js="""(value) => {
                let proposal;
                try { proposal = JSON.parse(value); } catch { return ''; }
                return proposal.text && proposal.operation_id && confirm(proposal.text)
                    ? proposal.operation_id : '';
            }""",
            queue=False, api_visibility="private",
        )
        app_lite_auth_recovery_confirmed.change(
            fn=ui_handlers.handle_lite_update_auth_recovery,
            inputs=[app_lite_update_offer, app_lite_auth_recovery_confirmed, current_room_name],
            outputs=app_lite_update_outputs,
            trigger_mode="once", concurrency_limit=1,
            concurrency_id="app-update-mutation", api_visibility="private",
        )

        # --- 画像生成マルチプロバイダ設定のイベント ---
        image_gen_provider_radio.change(
            fn=ui_handlers.handle_image_gen_provider_change,
            inputs=[image_gen_provider_radio],
            outputs=[gemini_model_section, openai_image_section, pollinations_image_section, huggingface_image_section, image_gen_api_key_dropdown],
            show_progress="hidden"
        )

        save_image_gen_button.click(
            fn=ui_handlers.handle_save_image_generation_settings,
            inputs=[image_gen_provider_radio, image_gen_api_key_dropdown, gemini_image_model_dropdown, openai_image_profile_dropdown, openai_image_model_dropdown, pollinations_api_key_input, pollinations_image_model_dropdown, huggingface_api_token_input, huggingface_image_model_dropdown],
            outputs=None
        )

        fetch_image_models_button.click(
            fn=ui_handlers.handle_fetch_image_models,
            inputs=[image_gen_provider_radio, openai_image_profile_dropdown],
            outputs=[gemini_image_model_dropdown, openai_image_model_dropdown, pollinations_image_model_dropdown, huggingface_image_model_dropdown, user_gen_image_model]
        )

        # --- Geminiモデルリスト管理ボタンのイベント ---
        fetch_gemini_models_button.click(
            fn=ui_handlers.handle_fetch_gemini_models,
            inputs=[api_key_dropdown, model_dropdown],
            outputs=[model_dropdown]
        )

        # --- OpenAI互換モデルリスト管理ボタンのイベント ---
        fetch_models_button.click(
            fn=ui_handlers.handle_fetch_models,
            inputs=[openai_profile_dropdown, openai_base_url_input, openai_api_key_input, openai_free_only_checkbox],
            outputs=[openai_model_dropdown]
        )

        toggle_favorite_button.click(
            fn=ui_handlers.handle_toggle_favorite,
            inputs=[openai_profile_dropdown, openai_model_dropdown],
            outputs=[openai_model_dropdown]
        )

        # --- 個別設定のモデルリスト管理ボタンのイベント ---
        # Gemini個別設定
        room_fetch_gemini_models_button.click(
            fn=ui_handlers.handle_fetch_room_gemini_models,
            inputs=[room_api_key_dropdown, room_model_dropdown, room_dropdown],
            outputs=[room_model_dropdown]
        )

        # OpenAI互換個別設定
        room_fetch_models_button.click(
            fn=ui_handlers.handle_fetch_models,
            inputs=[room_openai_profile_dropdown, room_openai_base_url_input, room_openai_api_key_input, room_openai_free_only_checkbox],
            outputs=[room_openai_model_dropdown]
        )

        room_toggle_favorite_button.click(
            fn=ui_handlers.handle_toggle_favorite,
            inputs=[room_openai_profile_dropdown, room_openai_model_dropdown],
            outputs=[room_openai_model_dropdown]
        )

        # --- 「💼 お出かけ」専用タブのイベント接続 ---

        lite_travel_overview_outputs = [
            lite_travel_refresh_status,
            lite_travel_refresh_feedback,
            lite_travel_status,
            lite_travel_connectivity_card,
            lite_travel_progress,
            lite_travel_connection_group,
            lite_travel_standby_group,
            lite_travel_departure_group,
            lite_travel_return_group,
            lite_travel_build_snapshot,
            lite_travel_start_button,
            lite_travel_return_preview_button,
            lite_travel_online_return_button,
            lite_travel_departure_summary,
            lite_travel_snapshot_json,
            lite_travel_return_preview,
            lite_travel_snapshot_state,
        ]
        lite_open_daily_event.then(
            fn=ui_handlers.handle_lite_travel_overview_refresh,
            inputs=[lite_travel_focus_persona],
            outputs=lite_travel_overview_outputs,
        )
        lite_entry_event.then(
            fn=ui_handlers.handle_lite_entry_refresh,
            inputs=[lite_travel_focus_persona],
            outputs=lite_travel_overview_outputs,
        )
        for event in lite_shortcut_events:
            event.then(
                fn=ui_handlers.handle_lite_travel_overview_refresh,
                inputs=[lite_travel_focus_persona],
                outputs=lite_travel_overview_outputs,
            )
        lite_travel_refresh_status.click(
            fn=ui_handlers.handle_lite_travel_overview_refresh,
            inputs=[lite_travel_focus_persona],
            outputs=lite_travel_overview_outputs,
        )
        for component in (
            lite_travel_personas, lite_travel_parallel_personas, lite_travel_snapshot_preset,
            lite_travel_include_core_memory, lite_travel_include_episodic_memory,
            lite_travel_episodic_memory_days, lite_travel_recent_message_limit,
            lite_daily_credential_profile_id, lite_daily_model_id,
        ):
            component.change(
                fn=ui_handlers.handle_lite_travel_selection_changed,
                outputs=[
                    lite_travel_snapshot_state, lite_travel_standby_snapshot_state,
                    lite_travel_start_button, lite_travel_confirm_standby,
                    lite_travel_departure_summary, lite_travel_standby_preview,
                ],
                queue=False,
                show_progress="hidden",
            )
        lite_daily_credential_profile_id.input(
            fn=ui_handlers.handle_lite_ai_connection_change,
            inputs=[lite_daily_credential_profile_id, lite_daily_model_id],
            outputs=[lite_daily_model_id, lite_daily_ai_status],
            queue=False,
            show_progress="hidden",
        )
        lite_daily_ai_save_event = _start_lite_busy_button(
            lite_daily_ai_save,
            "今回使うAIを保存中…",
        ).then(
            fn=ui_handlers.handle_save_lite_daily_ai_route,
            inputs=[lite_daily_credential_profile_id, lite_daily_model_id],
            outputs=[
                lite_daily_ai_status,
                lite_travel_credential_profile_id,
                lite_travel_model_id,
                lite_travel_settings_status,
            ],
        )
        _restore_lite_busy_button(
            lite_daily_ai_save_event,
            lite_daily_ai_save,
            "今回使うAIを保存",
        )
        lite_travel_snapshot_preset.change(
            fn=ui_handlers.handle_lite_snapshot_preset_change,
            inputs=[
                lite_travel_snapshot_preset,
                lite_travel_include_core_memory,
                lite_travel_include_episodic_memory,
                lite_travel_episodic_memory_days,
                lite_travel_recent_message_limit,
            ],
            outputs=[
                lite_travel_include_core_memory,
                lite_travel_include_episodic_memory,
                lite_travel_episodic_memory_days,
                lite_travel_recent_message_limit,
                lite_travel_snapshot_preset_status,
            ],
            queue=False,
            show_progress="hidden",
        )
        lite_travel_include_episodic_memory.change(
            fn=ui_handlers.handle_lite_snapshot_episodic_toggle,
            inputs=[lite_travel_include_episodic_memory, lite_travel_snapshot_preset],
            outputs=[lite_travel_episodic_memory_days],
            queue=False,
            show_progress="hidden",
        )
        for button in (lite_travel_open_worker_settings, lite_management_shortcut):
            button.click(
                fn=ui_handlers.handle_outing_show_lite,
                outputs=outing_mode_outputs,
                queue=False,
                show_progress="hidden",
                js=_outing_mode_visibility_js("setup"),
            ).then(
                fn=ui_handlers.handle_lite_open_connection_management,
                outputs=[lite_connected_setup_accordion, lite_independent_setup_accordion, lite_independent_connectivity_accordion],
                queue=False,
                show_progress="hidden",
                js="() => { setTimeout(() => document.getElementById('lite_independent_connectivity_flow')?.scrollIntoView({behavior: 'smooth', block: 'start'}), 150); return []; }",
            )
        lite_travel_pair_button.click(
            fn=ui_handlers.handle_lite_travel_pairing_code,
            inputs=[lite_pairing_code_ttl_minutes],
            outputs=[lite_travel_pairing_result],
        )
        lite_travel_build_snapshot.click(
            fn=ui_handlers.handle_lite_travel_build_multi_snapshot,
            inputs=[
                lite_travel_personas,
                lite_travel_parallel_personas,
                lite_travel_focus_persona,
                lite_travel_include_core_memory,
                lite_travel_include_episodic_memory,
                lite_travel_episodic_memory_days,
                lite_travel_recent_message_limit,
            ],
            outputs=[
                lite_travel_departure_summary,
                lite_travel_snapshot_json,
                lite_travel_snapshot_state,
                lite_travel_operation_result,
                lite_travel_build_snapshot,
                lite_travel_start_button,
                lite_travel_progress,
            ],
        )
        lite_travel_prepare_event = lite_travel_prepare_standby.click(
            fn=ui_handlers.handle_lite_travel_preview_standby,
            inputs=[
                lite_travel_personas,
                lite_travel_parallel_personas,
                lite_travel_include_core_memory,
                lite_travel_include_episodic_memory,
                lite_travel_episodic_memory_days,
                lite_travel_recent_message_limit,
            ],
            outputs=[
                lite_travel_standby_preview,
                lite_travel_standby_snapshot_json,
                lite_travel_standby_snapshot_state,
                lite_travel_confirm_standby,
            ],
        )
        lite_travel_confirm_standby_event = lite_travel_confirm_standby.click(
            fn=ui_handlers.handle_lite_travel_confirm_standby,
            inputs=[lite_travel_standby_snapshot_state],
            outputs=[
                lite_travel_standby_status,
                lite_travel_standby_snapshot_state,
                lite_travel_confirm_standby,
            ],
        )
        lite_travel_confirm_standby_event.then(
            fn=ui_handlers.handle_lite_travel_after_operation,
            inputs=[lite_travel_focus_persona, lite_travel_standby_status],
            outputs=lite_travel_overview_outputs,
        )
        lite_travel_start_event = lite_travel_start_button.click(
            fn=ui_handlers.handle_lite_travel_start_for_ui,
            inputs=[lite_travel_snapshot_state, lite_travel_focus_persona],
            outputs=[lite_travel_operation_result, lite_travel_snapshot_state, lite_travel_focus_persona],
        )
        lite_travel_start_event.then(
            fn=ui_handlers.handle_lite_travel_after_operation,
            inputs=[lite_travel_focus_persona, lite_travel_operation_result],
            outputs=lite_travel_overview_outputs,
        )
        lite_travel_export_button.click(
            fn=ui_handlers.handle_lite_travel_export_bundle,
            inputs=[lite_travel_focus_persona],
            outputs=[lite_travel_bundle_file, lite_travel_operation_result],
        )
        lite_travel_online_return_event = lite_travel_online_return_button.click(
            fn=ui_handlers.handle_lite_travel_online_return,
            inputs=[lite_travel_focus_persona],
            outputs=[lite_travel_operation_result, lite_travel_route_proposals],
        )
        lite_travel_online_return_event.then(
            fn=ui_handlers.handle_lite_travel_after_operation,
            inputs=[lite_travel_focus_persona, lite_travel_operation_result],
            outputs=lite_travel_overview_outputs,
        )
        lite_travel_return_preview_button.click(
            fn=ui_handlers.handle_lite_travel_return_preview_ui,
            inputs=[lite_travel_focus_persona],
            outputs=[
                lite_travel_return_preview,
                lite_travel_return_preview_button,
                lite_travel_online_return_button,
                lite_travel_progress,
            ],
        )
        lite_travel_focus_persona.change(
            fn=ui_handlers.handle_lite_travel_room_change,
            inputs=[lite_travel_focus_persona],
            outputs=[
                lite_travel_departure_summary,
                lite_travel_snapshot_json,
                lite_travel_snapshot_state,
                lite_travel_standby_preview,
                lite_travel_standby_snapshot_json,
                lite_travel_standby_snapshot_state,
                lite_travel_confirm_standby,
                lite_travel_return_preview,
                lite_travel_start_button,
                lite_travel_online_return_button,
                lite_travel_status,
            ],
            queue=False,
            show_progress="hidden",
        ).then(
            fn=ui_handlers.handle_lite_travel_room_stage_change,
            inputs=[lite_travel_focus_persona],
            outputs=[lite_travel_progress, lite_travel_connection_group, lite_travel_standby_group, lite_travel_departure_group, lite_travel_return_group],
            queue=False,
            show_progress="hidden",
        )
        lite_travel_apply_routes.click(
            fn=ui_handlers.handle_lite_travel_apply_route_proposals,
            inputs=[lite_travel_route_proposals],
            outputs=[lite_travel_route_apply_status],
        )
        lite_travel_import_button.click(
            fn=ui_handlers.handle_lite_travel_import_bundle,
            inputs=[lite_travel_bundle_file, lite_travel_focus_persona],
            outputs=[lite_travel_status],
        )
        lite_travel_delete_content.click(
            fn=ui_handlers.handle_lite_travel_delete_remote_content,
            inputs=[lite_travel_focus_persona],
            outputs=[lite_travel_status],
        )
        lite_travel_emergency_button.click(
            fn=ui_handlers.handle_lite_travel_emergency_reclaim,
            inputs=[lite_travel_focus_persona, lite_travel_emergency_reason],
            outputs=[lite_travel_status],
        )

        # データ読み込み
        outing_load_button.click(
            fn=ui_handlers.handle_outing_load_all_sections,
            inputs=[
                current_room_name, outing_episode_days_slider,
                outing_log_mode, outing_log_count_slider,
                outing_auto_summary_checkbox, outing_log_summary_threshold,
                outing_logs_include_timestamp, outing_logs_include_model
            ],
            outputs=[
                outing_system_prompt_text, outing_system_prompt_chars,
                outing_permanent_text, outing_permanent_chars,
                outing_diary_text, outing_diary_chars,
                outing_episodic_text, outing_episodic_chars,
                outing_logs_text, outing_logs_chars,
                outing_preview_text,
                outing_total_char_count
            ]
        )

        # セクション別圧縮
        outing_system_prompt_compress.click(
            fn=lambda text, room: ui_handlers.handle_outing_compress_section(text, "システムプロンプト", room),
            inputs=[outing_system_prompt_text, current_room_name],
            outputs=[outing_system_prompt_text, outing_system_prompt_chars]
        )
        outing_permanent_compress.click(
            fn=lambda text, room: ui_handlers.handle_outing_compress_section(text, "永続記憶", room),
            inputs=[outing_permanent_text, current_room_name],
            outputs=[outing_permanent_text, outing_permanent_chars]
        )
        outing_diary_compress.click(
            fn=lambda text, room: ui_handlers.handle_outing_compress_section(text, "日記要約", room),
            inputs=[outing_diary_text, current_room_name],
            outputs=[outing_diary_text, outing_diary_chars]
        )
        outing_episodic_compress.click(
            fn=lambda text, room: ui_handlers.handle_outing_compress_section(text, "エピソード記憶", room),
            inputs=[outing_episodic_text, current_room_name],
            outputs=[outing_episodic_text, outing_episodic_chars]
        )
        outing_logs_compress.click(
            fn=lambda text, room: ui_handlers.handle_outing_compress_section(text, "会話ログ", room),
            inputs=[outing_logs_text, current_room_name],
            outputs=[outing_logs_text, outing_logs_chars]
        )

        # 文面コピー
        outing_copy_button.click(
            fn=None, inputs=[outing_preview_text], outputs=None,
            js="(text) => { navigator.clipboard.writeText(text); const toast = document.createElement('gradio-toast'); toast.setAttribute('description', '文面をコピーしました！'); document.querySelector('.gradio-toast-container-x-center').appendChild(toast); }"
        )

        # エクスポート
        outing_export_button.click(
            fn=ui_handlers.handle_outing_export_from_preview,
            inputs=[
                outing_preview_text,
                current_room_name
            ],
            outputs=[outing_download_file]
        )

        # フォルダを開く
        outing_open_folder_button.click(
            fn=ui_handlers.handle_open_outing_folder,
            inputs=[current_room_name],
            outputs=None
        )

        # 帰宅（インポート）- ステップ1: 読み込みとプレビュー
        outing_import_load_button.click(
            fn=ui_handlers.handle_outing_import_preview,
            inputs=[
                outing_import_file, outing_import_source,
                outing_import_user_header, outing_import_agent_header,
                outing_import_include_marker
            ],
            outputs=[outing_import_preview_text, outing_import_execute_button, outing_import_status]
        )

        # 帰宅（インポート）- ステップ2: 最終統合
        outing_import_execute_button.click(
            fn=ui_handlers.handle_outing_import_finalize,
            inputs=[
                outing_import_preview_text, current_room_name,
                outing_import_source, outing_import_include_marker,
                api_history_limit_state, room_add_timestamp_checkbox,
                room_display_thoughts_checkbox, screenshot_mode_checkbox, redaction_rules_state
            ],
            outputs=[chatbot_display, current_log_map_state, outing_import_status, outing_import_file, outing_import_preview_text, outing_import_execute_button]
        )

        # Gemini URLインポート - ステップ1: 読み込みとプレビュー
        gemini_import_load_button.click(
            fn=ui_handlers.handle_gemini_import_preview,
            inputs=[
                gemini_import_url, current_room_name,
                gemini_import_include_marker
            ],
            outputs=[outing_import_preview_text, outing_import_execute_button, gemini_import_status]
        )

        # プレビューと合計文字数のリアルタイム更新
        outing_update_inputs = [
            outing_system_prompt_text, outing_system_prompt_enabled,
            outing_permanent_text, outing_permanent_enabled,
            outing_diary_text, outing_diary_enabled,
            outing_episodic_text, outing_episodic_enabled,
            outing_logs_text, outing_logs_enabled,
            outing_logs_wrap_tags
        ]

        def update_outing_preview_and_chars(*args):
            # args[-1] は outing_logs_wrap_tags
            preview = ui_handlers.handle_outing_update_preview(*args)
            total_msg = ui_handlers.handle_outing_update_total_chars(*args[:-1])
            return preview, total_msg

        # 各入力の変更時にプレビューと合計文字数を更新
        for comp in outing_update_inputs:
            comp.change(
                fn=update_outing_preview_and_chars,
                inputs=outing_update_inputs,
                outputs=[outing_preview_text, outing_total_char_count]
            )

        # スライダー変更時にセクションを再読み込み
        outing_episode_days_slider.change(
            fn=ui_handlers.handle_outing_reload_episodic,
            inputs=[current_room_name, outing_episode_days_slider],
            outputs=[outing_episodic_text, outing_episodic_chars]
        )
        # 会話ログの構成モードによる表示切り替え
        def update_outing_log_visibility(mode):
            if mode == "最新N件":
                return gr.update(visible=True), gr.update(visible=False)
            else:
                return gr.update(visible=False), gr.update(visible=True)

        outing_log_mode.change(
            fn=update_outing_log_visibility,
            inputs=[outing_log_mode],
            outputs=[outing_log_count_slider, outing_log_today_options]
        )

        # 構成モードや閾値の変更時に再読み込み
        for comp in [outing_log_mode, outing_log_count_slider, outing_auto_summary_checkbox, outing_log_summary_threshold]:
            comp.change(
                fn=ui_handlers.handle_outing_reload_logs,
                inputs=[
                    current_room_name, outing_log_mode, outing_log_count_slider,
                    outing_auto_summary_checkbox, outing_log_summary_threshold,
                    outing_logs_include_timestamp, outing_logs_include_model
                ],
                outputs=[outing_logs_text, outing_logs_chars]
            )

        # ログ表示オプション変更時に再読み込み
        for opt in [outing_logs_include_timestamp, outing_logs_include_model]:
            opt.change(
                fn=ui_handlers.handle_outing_reload_logs,
                inputs=[
                    current_room_name, outing_log_mode, outing_log_count_slider,
                    outing_auto_summary_checkbox, outing_log_summary_threshold,
                    outing_logs_include_timestamp, outing_logs_include_model
                ],
                outputs=[outing_logs_text, outing_logs_chars]
            )

        # セクション別リセット（🔄）
        outing_system_prompt_reload.click(
            fn=ui_handlers.handle_outing_reload_system_prompt,
            inputs=[current_room_name],
            outputs=[outing_system_prompt_text, outing_system_prompt_chars]
        )

        # 永続記憶と日記要約は同じ core_memory.txt から読み込むため、同じ関数を呼び出してそれぞれの出力を更新
        outing_permanent_reload.click(
            fn=lambda room: ui_handlers.handle_outing_reload_core_memory(room)[:2],
            inputs=[current_room_name],
            outputs=[outing_permanent_text, outing_permanent_chars]
        )
        outing_diary_reload.click(
            fn=lambda room: ui_handlers.handle_outing_reload_core_memory(room)[2:],
            inputs=[current_room_name],
            outputs=[outing_diary_text, outing_diary_chars]
        )

        outing_episodic_reload.click(
            fn=ui_handlers.handle_outing_reload_episodic,
            inputs=[current_room_name, outing_episode_days_slider],
            outputs=[outing_episodic_text, outing_episodic_chars]
        )
        outing_logs_reload.click(
            fn=ui_handlers.handle_outing_reload_logs,
            inputs=[
                current_room_name, outing_log_mode, outing_log_count_slider,
                outing_auto_summary_checkbox, outing_log_summary_threshold,
                outing_logs_include_timestamp, outing_logs_include_model
            ],
            outputs=[outing_logs_text, outing_logs_chars]
        )

        # --- [Phase 2] 内的状態ダッシュボードの更新イベント ---
        refresh_internal_state_button.click(
            fn=ui_handlers.handle_refresh_internal_state,
            inputs=[current_room_name],
            outputs=[
                boredom_level_display, curiosity_level_display,
                goal_achievement_level_display, devotion_level_display,
                dominant_drive_display, open_questions_display,
                internal_state_last_update,
                user_emotion_history_plot
            ]
        )

        # 感情の設定は明示保存のみ。初期同期や選択の変更では保存しない。
        emotion_panel["refresh"].click(
            fn=ui_handlers.handle_load_emotion_panel,
            inputs=[room_dropdown], outputs=emotion_panel_outputs,
            show_progress="hidden", api_visibility="private",
            concurrency_id="emotion_panel", concurrency_limit=1,
        )
        room_dropdown.change(
            fn=ui_handlers.handle_load_emotion_panel,
            inputs=[room_dropdown], outputs=emotion_panel_outputs,
            show_progress="hidden", api_visibility="private",
            concurrency_id="emotion_panel", concurrency_limit=1,
        )
        emotion_panel["selector"].input(
            fn=ui_handlers.handle_select_emotion_definition,
            inputs=[room_dropdown, emotion_panel["selector"], emotion_panel["session"]],
            outputs=emotion_panel_outputs,
            show_progress="hidden", api_visibility="private",
            concurrency_id="emotion_panel", concurrency_limit=1,
        )
        emotion_panel["save"].click(
            fn=ui_handlers.handle_save_emotion_definition,
            inputs=[
                room_dropdown, emotion_panel["selector"], emotion_panel["name"],
                emotion_panel["description"], emotion_panel["enabled"],
                emotion_panel["half_life"], emotion_panel["max_age"], emotion_panel["session"],
            ],
            outputs=emotion_panel_outputs,
            show_progress="hidden", api_visibility="private",
            concurrency_id="emotion_panel", concurrency_limit=1,
        )

        # Room Provider Events [Phase 3]
        # （room_provider_radio.change は上で一本化済み。旧・重複配線は二重発火防止のため削除）

        # --- 外部接続 / Discord・LINE ---
        discord_bot_load_button.click(
            fn=ui_handlers.handle_load_discord_bot_settings,
            inputs=[current_room_name],
            outputs=[
                discord_bot_enabled_checkbox,
                discord_bot_token_input,
                discord_bot_auth_ids_input,
                discord_bot_allowed_channels_input,
                discord_bot_default_channel_input,
                discord_bot_mention_only_checkbox,
                discord_bot_channel_modes_input,
                discord_bot_allow_autonomous_send_checkbox,
                discord_bot_persona_webhook_input,
                discord_bot_approval_ids_input,
                discord_bot_voice_input_enabled_checkbox,
                discord_bot_voice_confirm_checkbox,
                discord_bot_voice_timeout_input,
                discord_bot_voice_stt_model_input,
                discord_bot_status,
            ]
        )
        discord_bot_save_button.click(
            fn=ui_handlers.handle_save_discord_bot_settings,
            inputs=[
                current_room_name,
                discord_bot_enabled_checkbox,
                discord_bot_token_input,
                discord_bot_auth_ids_input,
                discord_bot_allowed_channels_input,
                discord_bot_default_channel_input,
                discord_bot_mention_only_checkbox,
                discord_bot_channel_modes_input,
                discord_bot_allow_autonomous_send_checkbox,
                discord_bot_persona_webhook_input,
                discord_bot_approval_ids_input,
                discord_bot_voice_input_enabled_checkbox,
                discord_bot_voice_confirm_checkbox,
                discord_bot_voice_timeout_input,
                discord_bot_voice_stt_model_input,
            ],
            outputs=[discord_bot_status]
        )
        discord_bot_stop_button.click(
            fn=ui_handlers.handle_stop_discord_bot,
            inputs=[current_room_name],
            outputs=[discord_bot_status]
        )
        line_bot_save_button.click(
            fn=ui_handlers.handle_save_line_bot_settings,
            inputs=[
                line_bot_enabled_checkbox,
                line_channel_access_token_input,
                line_channel_secret_input,
                line_authorized_user_ids_input,
                line_linked_room_dropdown,
            ],
            outputs=[line_bot_status]
        )
        line_bot_stop_button.click(
            fn=ui_handlers.handle_stop_line_bot,
            outputs=[line_bot_status]
        )

        # --- [新規] ユーザー用画像生成機能イベント ---        # --- [新規] ユーザー用画像生成機能イベント ---
        user_gen_image_provider.change(
            fn=ui_handlers.update_user_gen_model_choices,
            inputs=[user_gen_image_provider, user_gen_image_openai_profile],
            outputs=[user_gen_image_model, user_gen_image_openai_profile, user_gen_free_only_checkbox, user_gen_openai_profile_state, user_gen_reference_status],
            show_progress="hidden"
        )

        user_gen_image_openai_profile.change(
            fn=ui_handlers.handle_user_gen_profile_change,
            inputs=[user_gen_image_openai_profile, user_gen_openai_profile_state],
            outputs=[user_gen_image_model, user_gen_free_only_checkbox, user_gen_openai_profile_state, user_gen_reference_status],
            show_progress="hidden"
        )

        user_gen_image_model.change(
            fn=ui_handlers.handle_user_gen_reference_status_change,
            inputs=[user_gen_image_provider, user_gen_image_model, user_gen_image_openai_profile],
            outputs=[user_gen_reference_status],
            show_progress="hidden"
        )

        user_gen_image_button.click(
            fn=ui_handlers.handle_user_generate_image,
            inputs=[
                user_gen_image_prompt, user_gen_image_provider,
                user_gen_image_model, user_gen_image_openai_profile,
                current_room_name, current_api_key_name_state,
                user_gen_reference_files, user_gen_use_scene_reference,
                last_sent_scenery_image_state
            ],
            outputs=[
                user_gen_image_path_state, user_gen_image_display,
                user_gen_image_attach_button, user_gen_image_status
            ],
            show_progress="hidden"
        )

        user_gen_image_attach_button.click(
            fn=ui_handlers.handle_attach_generated_image_to_chat,
            inputs=[user_gen_image_path_state, chat_input_multimodal],
            outputs=[chat_input_multimodal]
        )

        user_gen_image_refresh_button.click(
            fn=ui_handlers.handle_fetch_image_models,
            inputs=[user_gen_image_provider, user_gen_image_openai_profile, user_gen_free_only_checkbox],
            outputs=[gemini_image_model_dropdown, openai_image_model_dropdown, pollinations_image_model_dropdown, huggingface_image_model_dropdown, user_gen_image_model]
        ).then(
            fn=ui_handlers.handle_user_gen_reference_status_change,
            inputs=[user_gen_image_provider, user_gen_image_model, user_gen_image_openai_profile],
            outputs=[user_gen_reference_status],
            show_progress="hidden"
        )

        # --- AIプロンプト生成補助イベント ---
        user_gen_ai_instruction_dropdown.change(
            fn=ui_handlers.handle_user_gen_instruction_select,
            inputs=[user_gen_ai_instruction_dropdown],
            outputs=[user_gen_ai_instruction_editor, user_gen_ai_instruction_name_textbox]
        )

        user_gen_ai_instruction_save_btn.click(
            fn=ui_handlers.handle_user_gen_instruction_save,
            inputs=[user_gen_ai_instruction_name_textbox, user_gen_ai_instruction_editor],
            outputs=[user_gen_ai_instruction_dropdown, user_gen_ai_instruction_name_textbox, user_gen_image_status]
        )

        user_gen_ai_instruction_delete_btn.click(
            fn=ui_handlers.handle_user_gen_instruction_delete,
            inputs=[user_gen_ai_instruction_dropdown],
            outputs=[user_gen_ai_instruction_dropdown, user_gen_ai_instruction_name_textbox, user_gen_ai_instruction_editor, user_gen_image_status]
        )

        user_gen_ai_prompt_generate_btn.click(
            fn=ui_handlers.handle_generate_user_image_prompt_ai,
            inputs=[current_room_name, user_gen_ai_instruction_editor, current_api_key_name_state],
            outputs=[user_gen_image_prompt, user_gen_image_status]
        )

        # --- 外部接続設定に基づいてserver_nameを決定 ---
        allow_external = config_manager.CONFIG_GLOBAL.get("allow_external_connection", False)
        server_name_value = "0.0.0.0" if allow_external else "127.0.0.1"
        webhook_port = int(config_manager.CONFIG_GLOBAL.get("roblox_webhook_port", 7861))
        try:
            line_bot_port = int(config_manager.CONFIG_GLOBAL.get("line_bot_port", 7862))
        except (TypeError, ValueError):
            print("--- [Port Warning] line_bot_port設定が無効なため、7862を使用します ---")
            line_bot_port = 7862
        local_only = launch_mode == "desktop" and not api_gateway_settings.get("enabled")
        atelier_serve_settings = config_manager.CONFIG_GLOBAL.get("atelier_serve_settings", {}) or {}
        atelier_serve_port = int(os.getenv("NEXUS_ARK_ATELIER_SERVE_PORT") or atelier_serve_settings.get("port", 8765))
        try:
            preferred_gradio_port = int(os.getenv("NEXUS_ARK_PORT") or config_manager.CONFIG_GLOBAL.get("gradio_port", 7860))
        except (TypeError, ValueError):
            print("--- [Port Warning] gradio_port設定が無効なため、7860を使用します ---")
            preferred_gradio_port = 7860
        allow_port_fallback = _env_flag("NEXUS_ARK_ALLOW_PORT_FALLBACK", False)
        if os.environ.get("NEXUS_ARK_UPDATE_TRIAL") == "1":
            allow_external = False
            server_name_value = "127.0.0.1"
            allow_port_fallback = False
        gradio_port = _resolve_gradio_port(
            default_port=preferred_gradio_port,
            excluded_ports={webhook_port, line_bot_port, api_gateway_port, atelier_serve_port},
            allow_fallback=allow_port_fallback,
        )
        display_port = gradio_port if gradio_port is not None else "Gradioが自動選択"

        print("\n" + "="*60)
        print("アプリケーションを起動します...")
        print(f"起動後、以下のURLでアクセスしてください。")
        print(f"\n  【PCからアクセスする場合】")
        print(f"  http://127.0.0.1:{display_port}")
        print(f"  http://localhost:{display_port}")
        print(f"  独自UI: http://127.0.0.1:{api_gateway_port}/desktop/" if api_host else "  独自UI: 停止中")
        if gradio_port is None:
            print("  ※実際のポート番号は、起動直後にGradioが表示するURLを確認してください。")
        elif not allow_port_fallback:
            print(f"  ※スマホ用URLを固定するため、Gradioポートは {gradio_port} に固定されています。")
            print("    使用中の場合は既存プロセスを終了するか、NEXUS_ARK_PORT で固定ポートを変更してください。")
        else:
            print("  ※NEXUS_ARK_ALLOW_PORT_FALLBACK=1 のため、使用中なら別ポートへ自動変更します。")
        if allow_external:
            print(f"\n  【スマホからアクセスする場合（PCと同じWi-Fiに接続してください）】")
            print(f"  http://<お使いのPCのIPアドレス>:{display_port}")
            print("  (IPアドレスが分からない場合は、PCのコマンドプロンプトやターミナルで")
            print("   `ipconfig` (Windows) または `ifconfig` (Mac/Linux) と入力して確認できます)")
        else:
            print(f"\n  ※外部接続は無効です。共通設定で有効化できます。")
        if api_host:
            print(f"\n  【REST API】")
            print(f"  http://{api_host}:{api_gateway_port}/api/v1")
        if atelier_serve_settings.get("enabled") or os.getenv("NEXUS_ARK_ATELIER_SERVE_ENABLED") == "1":
            atelier_host = os.getenv("NEXUS_ARK_ATELIER_SERVE_HOST") or atelier_serve_settings.get("host", "0.0.0.0")
            print(f"\n  【アトリエアプリ配信】")
            print(f"  http://{atelier_host}:{atelier_serve_port}/atelier/<room>/<app>/")
        print("="*60 + "\n")

        # --- [Hotfix] v0.2.3.0 誤配布データのクリーンアップ ---
        # v0.2.3.0 で開発者の個人アイテムデータ (data/items/) が誤って配布された。
        # この処理はアプリ起動時に毎回チェックし、残留していれば削除する。
        _leaked_dir = os.path.join(script_dir, "data", "items")
        if os.path.exists(_leaked_dir):
            # items がすべて開発者のものかを判定するため、
            # 開発者固有のアイテムIDで存在チェック
            _leaked_ids = {"938c3c7a-1b64-473e-ae1d-11d9fa976112", "45876a65-c24f-436d-a846-c8a4a803c077"}
            _leaked_images_dir = os.path.join(_leaked_dir, "images")
            _is_leaked = False
            if os.path.isdir(_leaked_images_dir):
                for fname in os.listdir(_leaked_images_dir):
                    if fname.replace(".png", "") in _leaked_ids:
                        _is_leaked = True
                        break
            if _is_leaked:
                try:
                    import shutil
                    shutil.rmtree(_leaked_dir)
                    print("  [Cleanup] v0.2.3.0 誤配布データを削除しました。")
                    # 親の data/ ディレクトリも空なら削除
                    _data_dir = os.path.join(script_dir, "data")
                    if os.path.exists(_data_dir) and not os.listdir(_data_dir):
                        os.rmdir(_data_dir)
                except Exception as _e:
                    print(f"  [Cleanup Warning] クリーンアップに失敗: {_e}")

        # --- [Phase 2] Roblox Webhook Server ---
        try:
            from tools.roblox_webhook import start_webhook_server
            start_webhook_server(port=webhook_port, daemon=True)
            print(f"  [Roblox Webhook] ポート {webhook_port} で待機中。")
        except Exception as e:
            print(f"  [Roblox Webhook Error] 起動に失敗しました: {e}")

        # --- REST API Gateway ---
        desktop_port = None
        if api_host:
            try:
                from api.server import start_server as start_api_gateway_server
                start_api_gateway_server(port=api_gateway_port, host=api_host, daemon=True)
                if launch_mode == "desktop":
                    desktop_port = api_gateway_port
                print(f"  [API Gateway] ポート {api_gateway_port} で待機中。")

                # 起動時にTailscale HTTPSを自動設定する
                if not local_only and (api_gateway_settings.get("auto_start_tailscale_serve")
                                       or os.getenv("NEXUS_ARK_START_TAILSCALE_SERVE") == "1"):
                    import shutil
                    if shutil.which("tailscale"):
                        print("  [API Gateway] Tailscale HTTPS Serve の自動設定を非同期で開始します...")
                        import threading
                        threading.Thread(
                            target=ui_handlers.handle_configure_tailscale_lite_https,
                            daemon=True
                        ).start()
                    else:
                        print("  [API Gateway] Tailscale CLI が見つからないため、自動設定をスキップしました。")
            except Exception as e:
                print(f"  [API Gateway Error] 起動に失敗しました: {e}")

        # --- Atelier Static App Serve ---
        if atelier_serve_settings.get("enabled") or os.getenv("NEXUS_ARK_ATELIER_SERVE_ENABLED") == "1":
            try:
                from atelier_serve.server import start_server as start_atelier_serve_server
                atelier_host = os.getenv("NEXUS_ARK_ATELIER_SERVE_HOST") or atelier_serve_settings.get("host", "0.0.0.0")
                start_atelier_serve_server(port=atelier_serve_port, host=atelier_host, daemon=True)
                print(f"  [Atelier Serve] ポート {atelier_serve_port} で待機中。")

                if atelier_serve_settings.get("auto_start_tailscale_serve") or os.getenv("NEXUS_ARK_START_ATELIER_TAILSCALE_SERVE") == "1":
                    import shutil
                    if shutil.which("tailscale"):
                        print("  [Atelier Serve] Tailscale HTTPS Serve の自動設定を非同期で開始します...")
                        import threading
                        threading.Thread(
                            target=ui_handlers.handle_configure_tailscale_atelier_https,
                            daemon=True
                        ).start()
                    else:
                        print("  [Atelier Serve] Tailscale CLI が見つからないため、自動設定をスキップしました。")
            except Exception as e:
                print(f"  [Atelier Serve Error] 起動に失敗しました: {e}")

        # --- [Discord Bot] ---
        if discord_manager:
            try:
                discord_manager.start_bot()
            except Exception as e:
                print(f"  [Discord Bot Error] 起動に失敗しました: {e}")
        else:
            print("--- [Discord Bot] discord.py が未インストールのため、Discord Bot は無効です ---")

        # --- [LINE Bot] ---
        if line_manager:
            try:
                line_manager.start_bot(port=line_bot_port, daemon=True)
            except Exception as e:
                print(f"  [LINE Bot Error] 起動に失敗しました: {e}")
        else:
            print("--- [LINE Bot] line-bot-sdk が未インストールのため、LINE Bot は無効です ---")

        # 許可するパスを絶対パスで指定
        allowed_paths = [
            os.path.abspath("."),
            os.path.abspath(constants.ROOMS_DIR),
            os.path.abspath("data"),
            os.path.abspath(os.path.join(script_dir, "assets"))
        ]
        launch_kwargs = {
            "server_name": server_name_value,
            "server_port": gradio_port,
            "share": False,
            # SSRのPATH上Node起動を避け、通常のブラウザ描画を明示する。
            "ssr_mode": False,
            "allowed_paths": allowed_paths,
            "inbrowser": False,
            "quiet": True,
            "theme": active_theme_object,
            "css": effective_custom_css,
            "js": effective_custom_js,
            # Gradio 6 checks localhost with an internal HEAD request after
            # binding. In local/proxy/WSL environments this check can fail even
            # when the server is usable, causing a fatal startup error.
            "_frontend": False,
        }
        _ensure_localhost_no_proxy()
        queued_demo = demo.queue()
        ui_handlers.log_memory_diagnostics("app_launch:before_queue_launch")
        launch_hosts = [server_name_value]
        if server_name_value == "0.0.0.0":
            launch_hosts.append("127.0.0.1")

        base_port = gradio_port if gradio_port is not None else preferred_gradio_port
        launch_error = None
        launched = False
        port_candidates = (
            range(base_port, base_port + 20)
            if allow_port_fallback
            else [base_port]
        )
        import threading
        from api.desktop_system_extras import set_legacy_gradio_port
        open_browser = _should_open_local_browser()
        for host in launch_hosts:
            for port in port_candidates:
                launch_kwargs["server_name"] = host
                launch_kwargs["server_port"] = port
                cancelled = threading.Event()
                try:
                    print(f"--- [Launch] Gradio を http://{host}:{port} で起動します ---")
                    set_legacy_gradio_port(port)
                    print(f"  旧画面（Gradio）: http://127.0.0.1:{port}")
                    print(f"OPEN_URL=http://127.0.0.1:{desktop_port}/desktop/" if desktop_port
                          else f"OPEN_URL=http://127.0.0.1:{port}")
                    _start_update_trial_ready_monitor(port)
                    if open_browser:
                        _open_local_browser_later(port, desktop_port, cancelled)
                    queued_demo.launch(**launch_kwargs)
                    launched = True
                    break
                except OSError as err:
                    cancelled.set()
                    launch_error = err
                    if "Cannot find empty port" in str(err):
                        if allow_port_fallback:
                            print(f"--- [Launch Warning] ポート {port} が使用中のため、{port + 1} を試します ---")
                            continue
                        print(f"--- [Launch Error] 固定ポート {port} が使用中です。スマホ用URL維持のため自動変更しません ---")
                        print("--- [Launch Hint] 既存のNexus Arkを終了するか、NEXUS_ARK_PORT=別番号 を指定してください ---")
                        break
                    if host == "0.0.0.0":
                        print("--- [Launch Warning] 外部接続(0.0.0.0)で起動できないため、127.0.0.1で再試行します ---")
                        break
                    raise
            if launched:
                break
        if not launched and launch_error is not None:
            raise launch_error

except Exception as e:
    print("\n" + "X"*60); print("!!! [致命的エラー] アプリケーションの起動中に、予期せぬ例外が発生しました。"); print("X"*60); traceback.print_exc()

finally:
    # 起動中のエラーでクラッシュした場合でも、ゾンビ化したアラームスレッドが
    # メッセージを出し続けないよう確実に停止をリクエストする
    try:
        alarm_manager.stop_alarm_scheduler_thread()
    except Exception:
        pass
    try:
        import google_calendar_service
        google_calendar_service.stop_calendar_sync_thread()
    except Exception:
        pass
    try:
        import gemini_explicit_cache_manager
        gemini_explicit_cache_manager.delete_all_known_caches()
    except Exception as cleanup_error:
        print(f"--- [Gemini Explicit Cache] 終了時クリーンアップ失敗: {cleanup_error} ---")

    utils.release_lock()
    if os.name == "nt": os.system("pause")
    else: input("続行するにはEnterキーを押してください...")
