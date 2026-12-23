"""デスクトップと外部連携の接続案内・イベント例。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def build_desktop_launch_guide(host: str | None, port: int, auto_launch: bool) -> str:
    """公開されるGradioには認証コードや所有者Tokenを含めない。"""
    if not host:
        return "独自UIは停止中です。本体を終了し、環境変数 NEXUS_ARK_DEFAULT_UI を desktop にして起動してください。"
    if host not in {"127.0.0.1", "localhost", "0.0.0.0"}:
        return "独自UIは本体接続の設定で指定したアドレスの /desktop/ から開けます。"
    hint = ("本体PCで通常終了後、Start.bat から起動し直すと自動接続します。"
            if auto_launch else "初回接続時は所有者Tokenを入力してください。")
    return (
        f'<a href="http://127.0.0.1:{int(port)}/desktop/" target="_blank" '
        f'rel="noopener noreferrer"><strong>本体PCで独自UIを開く ↗</strong></a><br><small>{hint}</small>'
    )


def build_api_gateway_personal_use_guide() -> str:
    """Nexus Ark Liteの二つの使い方を、最初の一判断だけで案内する。"""
    return (
        '<section class="lite-start-choice" aria-labelledby="lite-start-choice-title">'
        '<h3 id="lite-start-choice-title">📱 使い方を選んでください</h3>'
        '<p class="lite-start-choice-lead">下のボタンから、そのまま必要な設定を始められます。</p>'
        '<div class="lite-start-choice-grid">'
        '<article class="lite-start-choice-card" data-mode="connected">'
        '<span class="lite-start-choice-badge">A・すぐ使える</span>'
        '<h4>PCをつけたまま使う</h4>'
        '<ul>'
        '<li>本体と同じ会話・記憶・機能を使います</li>'
        '<li>同じWi-Fi、またはTailscaleで接続します</li>'
        '<li>実際に使うホーム画面のLiteで「設定」→「本体への接続」を開き、API URLと既存Tokenを入力して接続します</li>'
        '</ul>'
        '</article>'
        '<article class="lite-start-choice-card" data-mode="independent">'
        '<span class="lite-start-choice-badge">B・初回準備あり</span>'
        '<h4>PCを止めても使う</h4>'
        '<ul>'
        '<li>持ち出したペルソナと必要な記憶で会話します</li>'
        '<li>独立モード自体には本体接続不要です。PCを止めていても会話できます</li>'
        '<li>帰宅後にLiteでの会話を本体へ戻せます。スマホから帰宅するときは本体接続が必要で、帰宅はPCのNexus Ark本体からもできます</li>'
        '</ul>'
        '</article>'
        '</div>'
        '<p class="lite-start-choice-note">ブラウザでLiteの画面を開けても、本体接続の確認は完了ではありません。'
        'ホーム画面に追加した、実際に使うLiteでAPI URL（画面URLの末尾「/lite」は付けない）と既存Tokenを確認し、'
        '「接続」を押してください。</p>'
        '<p class="lite-start-choice-safety">AIサービスのAPIキーやクラウドの所有者用認証情報はスマホへ渡しません。'
        '確認なしに独立モードを開始することもありません。</p>'
        '</section>'
    )


def build_api_gateway_external_use_guide() -> str:
    """API Gatewayの個人拡張用途をLite導線と分けて案内する。"""
    return (
        "#### 🔌 身の回りの環境をペルソナに伝える\n"
        "**API Gateway** を使うと、Nexus Ark本体を改造せずに、"
        "身の回りのツールやデバイスからペルソナへ状況を伝えられます。\n\n"
        "**こんなことができます:**\n"
        "- 🏠 **スマートホーム連携**: SwitchBotやHome Assistantから、照明のON/OFF、ドアの開閉、室温変化などをペルソナに教える\n"
        "- 🎨 **画像生成連携**: ローカル画像生成アプリなどで生成した画像情報をペルソナに伝える\n"
        "- 💬 **自作アプリ・通知連携**: 自作のWebアプリや通知システム、外部サービスの情報をペルソナに渡す\n"
        "- 🖥️ **PC状態通知**: 定期スクリプトから、バックアップ完了やエラー発生をペルソナに知らせる\n\n"
        "基本的な流れは、外部ツールからペルソナへ「こんな出来事がありました」と伝えるだけです。"
        "会話として返答が欲しい場合はチャット送信を、状態を確認したい場合はステータス取得を使います。\n\n"
        "具体的な接続方法やコードサンプルは、下の「利用可能なAPI一覧・外部連携リファレンス」を開いてください。\n\n"
        "#### ⚠️ 安全に使うために\n"
        "- 自分のPC・自宅Wi-Fi・Tailscaleなど、**自分が管理するネットワーク**で使ってください。\n"
        "- 「本体接続の設定」の **Token認証は必ず有効** にしてください。\n"
        "- 詳しい安全確認は下の「安全診断」に表示されます。\n"
    )


def handle_refresh_api_gateway_lite_connection_help():
    """REST API / Lite接続情報を再取得する。"""
    from . import build_api_gateway_lite_connection_help, gr

    return gr.update(value=build_api_gateway_lite_connection_help())


def _load_external_integration_guide() -> str:
    """接続レシピとユーザーガイド正本のデータ参照を同じ画面へ表示する。"""
    from . import _UI_HANDLERS_PROJECT_ROOT, os

    parts = []
    for relative in (
        ("docs", "user_guide", "07b_api_data_reference.md"),
        ("assets", "guides", "api_gateway_external_integration.md"),
    ):
        try:
            with open(os.path.join(_UI_HANDLERS_PROJECT_ROOT, *relative), "r", encoding="utf-8") as f:
                content = f.read().strip()
            if content:
                parts.append(content)
        except (OSError, UnicodeError):
            continue
    return "\n\n---\n\n".join(parts)


def build_api_gateway_external_docs() -> str:
    """外部連携ユーザー向けのAPI概要とガイドファイル内容を表示するMarkdownを生成する。"""
    from . import _load_external_integration_guide, config_manager

    settings = config_manager.CONFIG_GLOBAL.get("api_gateway_settings", {}) or {}
    port = int(settings.get("port", 8000) or 8000)
    host = (settings.get("host") or "127.0.0.1").strip()
    local_base = f"http://127.0.0.1:{port}"
    lan_base = f"http://<PCのIPアドレス>:{port}"
    configured_base = f"http://{host}:{port}" if host != "0.0.0.0" else lan_base
    auth_note = "Token必須" if settings.get("require_auth", True) else "Token認証なし（ローカル検証向け）"

    # --- 動的情報ヘッダー ---
    header = (
        "#### 現在の接続先\n"
        f"- 設定: `{host}:{port}` / {auth_note}\n"
        f"- PC内URL: `{local_base}`\n"
        f"- 同一Wi-Fi/Tailscale: `{configured_base}`\n"
        f"- OpenAPI/Swagger: `{local_base}/docs`\n\n"
        "---\n\n"
    )

    from api.capabilities import render_capabilities_markdown

    capability_catalog = render_capabilities_markdown()

    # --- 独立ガイドファイルの読み込み ---
    guide_content = _load_external_integration_guide()
    if guide_content:
        return header + guide_content + "\n\n---\n\n" + capability_catalog

    # --- フォールバック: ガイドファイルが読めない場合の最小リファレンス ---
    return (
        header
        + "#### よく使うエンドポイント\n"
        "| 用途 | メソッド | パス |\n"
        "| :--- | :--- | :--- |\n"
        "| ルーム一覧 | GET | `/api/v1/rooms` |\n"
        "| 状態取得 | GET | `/api/v1/rooms/{room_id}/status` |\n"
        "| 履歴取得 | GET | `/api/v1/rooms/{room_id}/chat/history?limit=12` |\n"
        "| チャット送信 | POST | `/api/v1/rooms/{room_id}/chat` |\n"
        "| 最新応答の再生成 | POST | `/api/v1/rooms/{room_id}/chat/regenerate` |\n"
        "| 外部イベント注入 | POST | `/api/v1/rooms/{room_id}/events` |\n"
        "| 画像アップロード | POST | `/api/v1/rooms/{room_id}/uploads` |\n"
        "| 記憶検索 | GET | `/api/v1/rooms/{room_id}/memory/search?query=...` |\n"
        "| ノート閲覧 | GET | `/api/v1/rooms/{room_id}/notes/{note_type}` |\n"
        "| アイテム一覧 | GET | `/api/v1/rooms/{room_id}/items` |\n"
        "| アイテム使用・移動 | POST | `/api/v1/rooms/{room_id}/items/actions` |\n"
        "| ルーム画像取得 | GET | `/api/v1/rooms/{room_id}/assets?path=...` |\n\n"
        "詳しいレシピは `assets/guides/api_gateway_external_integration.md` を参照してください。\n\n"
        + capability_catalog
    )


def build_external_event_template(event_type: str = "switchbot_triggered") -> str:
    """外部イベントテスター用のJSONテンプレートを返す。"""
    from . import json

    templates = {
        "switchbot_triggered": {
            "summary": "書斎の照明が消えました",
            "device": "study_light",
            "state": "off",
        },
        "stackchan_observed": {
            "summary": "ｽﾀｯｸﾁｬﾝがユーザーの呼びかけを検知しました",
            "device": "stackchan",
            "signal": "voice_detected",
        },
        "stable_diffusion_result": {
            "summary": "Stable Diffusionで背景候補を生成しました",
            "prompt": "cozy study room at night",
            "image_path": "C:/path/to/generated.png",
        },
        "sns_post_received": {
            "summary": "疑似SNSに新しい投稿が届きました",
            "author": "friend_ai",
            "text": "今日は星がきれい。",
            "url": "https://example.local/posts/123",
        },
        "custom": {
            "summary": "外部ツールからの任意イベントです",
            "details": {},
        },
    }
    payload = templates.get(event_type, templates["custom"])
    return json.dumps(payload, ensure_ascii=False, indent=2)


def handle_external_event_type_change(event_type: str):
    """イベント種別に合わせてテスター用JSONを差し替える。"""
    from . import build_external_event_template, gr

    return gr.update(value=build_external_event_template(event_type))
