"""外部接続のレイアウト。"""

import gradio as gr

import config_manager
import constants
import lite_travel
import room_manager
import ui_handlers


def build_external_connections_tab(effective_initial_room, room_list_on_startup) -> dict:
    """外部接続を構築し、本体のイベント配線で使う部品を返す。"""
    with gr.TabItem("外部接続", id="external_connections", key="top_tab_external_connections"):
        with gr.Tabs(selected="external_twitter") as external_connection_tabs:
            with gr.TabItem("Twitter (X)", id="external_twitter", key="external_tab_twitter"):
                _initial_room_config_for_twitter = room_manager.get_room_config(effective_initial_room) or {}
                _initial_twitter_settings = (
                    (_initial_room_config_for_twitter.get("override_settings", {}) or {}).get("twitter_settings", {}) or {}
                )
                _initial_twitter_api_config = _initial_twitter_settings.get("api_config", {}) or {}
                _initial_twitter_auth_mode = _initial_twitter_settings.get("auth_mode") or "api"
                with gr.Tabs(selected="twitter_approval_subtab"):
                    with gr.TabItem("承認待ち", id="twitter_approval_subtab"):
                        gr.Markdown("## Twitter承認")
                        twitter_selected_draft_id_state = gr.State("")
                        twitter_reply_url_state = gr.State("")
                        twitter_reply_id_state = gr.State("")
                        with gr.Row():
                            twitter_refresh_pending_button = gr.Button("承認待ちを更新", variant="primary")
                            twitter_load_selected_draft_button = gr.Button("選択した下書きを読み込む", variant="secondary")
                        twitter_pending_df = gr.Dataframe(
                            label="承認待ち下書き",
                            headers=["ID", "時刻", "画像", "下書き内容", "警告"],
                            datatype=["str", "str", "str", "str", "str"],
                            interactive=True,
                            static_columns=[0, 1, 2, 3, 4],
                            wrap=False,
                        )
                        twitter_draft_warnings = gr.Markdown("")
                        twitter_reply_preview = gr.Markdown("※ 選択されていません")
                        twitter_draft_editor = gr.Textbox(label="投稿内容", lines=6, interactive=True)
                        twitter_media_file = gr.File(label="添付画像", file_count="multiple", interactive=True)
                        twitter_media_gallery = gr.Gallery(label="添付プレビュー", columns=4, height=180)
                        with gr.Row():
                            twitter_approve_button = gr.Button("承認して投稿", variant="primary")
                            twitter_reject_button = gr.Button("却下", variant="stop")
                        twitter_approval_detail = gr.Markdown("")

                        with gr.Accordion("投稿履歴", open=False):
                            with gr.Row():
                                twitter_refresh_history_button = gr.Button("履歴を更新", variant="secondary")
                                twitter_history_retry_button = gr.Button("選択履歴を下書きに戻す", variant="secondary")
                                twitter_history_delete_button = gr.Button("選択履歴を削除", variant="stop")
                            twitter_history_selected_id_state = gr.State("")
                            twitter_history_df = gr.Dataframe(
                                label="投稿履歴",
                                headers=["ID", "時刻", "内容", "ステータス", "URL"],
                                datatype=["str", "str", "str", "str", "str"],
                                interactive=False,
                                wrap=True,
                            )
                            twitter_history_detail = gr.Markdown("")

                    with gr.TabItem("設定", id="twitter_settings_subtab"):
                        gr.Markdown("## Twitter設定")
                        with gr.Accordion("使い方", open=False):
                            gr.Markdown(
                                "- `承認待ち` で下書きを更新し、行を選んで読み込んでから内容を確認して投稿します。\n"
                                "- `設定` ではルームごとのTwitter連携設定を保存します。ブラウザ認証は規約・安定性の面で非推奨のため、通常はAPI認証を使ってください。\n"
                                "- ペルソナがTwitter投稿を提案する場合は下書きキューに入り、ここで人間が承認するまで投稿されません。\n"
                                "- Discordから承認する場合は、Discord Bot設定の承認コマンド許可ユーザーIDに自分のDiscordユーザーIDを入れてください。"
                            )
                        with gr.Row():
                            twitter_load_settings_button = gr.Button("現在のルーム設定を読み込む", variant="secondary")
                            twitter_save_button = gr.Button("Twitter設定を保存", variant="primary")
                        twitter_enabled_checkbox = gr.Checkbox(
                            label="Twitter連携を有効化",
                            value=bool(_initial_twitter_settings.get("enabled", False)),
                            interactive=True,
                        )
                        twitter_auth_mode_radio = gr.Radio(
                            choices=["browser", "api"],
                            value=_initial_twitter_auth_mode,
                            label="認証方式",
                            interactive=True,
                        )
                        with gr.Group(visible=(_initial_twitter_auth_mode == "browser")) as twitter_browser_auth_group:
                            twitter_session_status = gr.Markdown("セッション状態: 未確認")
                            with gr.Row():
                                twitter_check_session_button = gr.Button("状態を再確認", variant="secondary")
                                twitter_login_button = gr.Button("ブラウザでログイン", variant="secondary")
                            twitter_cookie_input = gr.Code(label="Cookie JSON貼り付け", language="json", lines=5)
                            twitter_cookie_import_button = gr.Button("Cookieをインポート", variant="secondary")
                        with gr.Group(visible=(_initial_twitter_auth_mode == "api")) as twitter_api_auth_group:
                            with gr.Row():
                                twitter_api_key_input = gr.Textbox(label="API Key", value=_initial_twitter_api_config.get("api_key", ""), type="password", interactive=True)
                                twitter_api_secret_input = gr.Textbox(label="API Secret", value=_initial_twitter_api_config.get("api_secret", ""), type="password", interactive=True)
                            with gr.Row():
                                twitter_access_token_input = gr.Textbox(label="Access Token", value=_initial_twitter_api_config.get("access_token", ""), type="password", interactive=True)
                                twitter_access_token_secret_input = gr.Textbox(label="Access Token Secret", value=_initial_twitter_api_config.get("access_token_secret", ""), type="password", interactive=True)
                            twitter_test_api_button = gr.Button("API接続テスト", variant="secondary")
                            twitter_test_result = gr.Markdown("")
                        twitter_posting_summary_input = gr.Textbox(label="投稿方針の要約", value=_initial_twitter_settings.get("posting_summary", ""), lines=3, interactive=True)
                        twitter_posting_guidelines_input = gr.Textbox(label="投稿ガイドライン", value=_initial_twitter_settings.get("posting_guidelines", ""), lines=5, interactive=True)
                        with gr.Row():
                            twitter_auto_post_checkbox = gr.Checkbox(label="自動投稿", value=bool(_initial_twitter_settings.get("auto_post", False)), interactive=True)
                            twitter_notify_on_approval_checkbox = gr.Checkbox(label="承認依頼を通知", value=bool(_initial_twitter_settings.get("notify_on_approval_request", False)), interactive=True)
                            twitter_is_premium_checkbox = gr.Checkbox(label="X Premium", value=bool(_initial_twitter_settings.get("is_premium", False)), interactive=True)
                        with gr.Row():
                            twitter_privacy_filter_checkbox = gr.Checkbox(label="プライバシーフィルタ", value=bool(_initial_twitter_settings.get("enable_privacy_filter", True)), interactive=True)
                            twitter_fetch_thread_checkbox = gr.Checkbox(label="返信先スレッド取得", value=bool(_initial_twitter_settings.get("fetch_thread_enabled", False)), interactive=True)
                            twitter_thread_fetch_count_number = gr.Number(label="取得件数", value=int(_initial_twitter_settings.get("thread_fetch_count", 3) or 3), precision=0, interactive=True)
                        twitter_status = gr.Markdown("ルーム切替または読み込み/保存で設定を反映します。")

            with gr.TabItem("Discord / LINE", id="external_discord_line", key="external_tab_discord_line"):
                _discord_initial_settings = config_manager.get_room_discord_bot_settings(effective_initial_room)
                _discord_channel_modes = "\n".join(
                    f"{channel_id}={ {'always': '常時反応', 'mention': 'メンション時のみ', 'ignore': '無視'}.get(mode, mode) }"
                    for channel_id, mode in sorted((_discord_initial_settings.get("channel_response_modes", {}) or {}).items())
                )
                _discord_has_token = bool(_discord_initial_settings.get("token"))
                if _discord_initial_settings.get("enabled") and _discord_has_token:
                    _discord_initial_status = "Botの状態: 🟢 有効（起動中または起動対象）"
                elif _discord_has_token:
                    _discord_initial_status = "Botの状態: ⚪ 無効（Botトークン保存済み・有効化チェックがOFF）"
                else:
                    _discord_initial_status = "Botの状態: ⚪ 無効"

                with gr.Accordion("Discord Bot", open=True):
                    with gr.Accordion("設定方法", open=False):
                        gr.Markdown(
                            "### 1. Botの作成とトークンの取得\n"
                            "- [Discord Developer Portal](https://discord.com/developers/applications) にアクセスし、`New Application` を作成します。\n"
                            "- 左メニュー `Bot` を選択し、**Reset Token** を押してトークンをコピーして `Bot Token` 欄に貼り付けます。\n\n"
                            "### 2. 権限（Intents）の設定\n"
                            "- 同じ `Bot` ページ下部の **Privileged Gateway Intents** を開きます。\n"
                            "- **MESSAGE CONTENT INTENT** をONにしてください。これがOFFだと、Botが通常メッセージ本文を読めず反応できません。\n\n"
                            "### 3. Botをサーバーに招待する\n"
                            "- 左メニュー `OAuth2` -> `URL Generator` を開きます。\n"
                            "- `Scopes` は `bot` と `applications.commands` を選びます。\n"
                            "- 通常のBot招待では `applications.commands.permissions.update` は選びません。選ぶとリダイレクトURIが必要な別用途の認可フローになります。\n"
                            "- `Bot Permissions` は、テスト用サーバーなら **管理者** が最も簡単です。権限を絞る場合は、**チャンネルを見る**、**メッセージを送信**、**メッセージ履歴を読む**、**ファイルを添付**、**スラッシュコマンドを使用** を許可してください。\n"
                            "- 生成されたURLからBotをサーバーへ招待します。\n\n"
                            "### 4. ユーザーIDとチャンネルIDを取得する\n"
                            "- Discordの `ユーザー設定` -> `詳細設定` で **開発者モード** をONにします。\n"
                            "- 自分のアイコンを右クリックして「ユーザーIDをコピー」し、`許可ユーザーID` に入力します。\n"
                            "- 対象チャンネルを右クリックして「チャンネルIDをコピー」し、`許可チャンネルID` や `既定チャンネルID` に入力します。\n\n"
                            "### 5. ルーム個別Botとして保存する\n"
                            "- `このルームのDiscord Botを有効化` をONにし、必要なIDや反応モードを入力して保存します。\n"
                            "- 同じBot Tokenを複数ルームで共有しないでください。1 Bot Token = 1 ペルソナを前提にしています。\n"
                            "- 保存後、Bot起動状態の反映にはNexus Arkの再起動が必要になる場合があります。"
                        )
                    with gr.Accordion("使い方", open=False):
                        gr.Markdown(
                            "- ルームごとにDiscord Bot Tokenを設定できます。複数ペルソナを使う場合は、各ルームに別Bot Tokenを設定してください。\n"
                            "- `許可ユーザーID` を指定すると、指定ユーザーからの操作だけを受け付けます。\n"
                            "- `許可チャンネルID` を指定すると、対象チャンネルだけで反応します。空欄なら制限しません。\n"
                            "- `チャンネル別反応モード` は `チャンネルID=メンション時のみ`、`チャンネルID=常時反応`、`チャンネルID=無視` のように1行ずつ指定します。\n"
                            "- `承認コマンド許可ユーザーID` は、DiscordからTwitter下書きを承認/却下するユーザーを限定するための設定です。\n"
                            "- Botの招待時は `bot` と `applications.commands` scopeを付けてください。"
                        )
                    discord_bot_enabled_checkbox = gr.Checkbox(label="このルームのDiscord Botを有効化", value=bool(_discord_initial_settings.get("enabled", False)), interactive=True)
                    discord_bot_token_input = gr.Textbox(label="Bot Token", value=_discord_initial_settings.get("token", ""), type="password", interactive=True)
                    discord_bot_auth_ids_input = gr.Textbox(label="許可ユーザーID（カンマ区切り）", value=", ".join([str(v) for v in _discord_initial_settings.get("authorized_user_ids", [])]), interactive=True)
                    discord_bot_allowed_channels_input = gr.Textbox(label="許可チャンネルID（カンマ区切り）", value=", ".join([str(v) for v in _discord_initial_settings.get("allowed_channel_ids", [])]), interactive=True)
                    with gr.Row():
                        discord_bot_default_channel_input = gr.Textbox(label="既定チャンネルID", value=_discord_initial_settings.get("default_channel_id", ""), interactive=True)
                        discord_bot_mention_only_checkbox = gr.Checkbox(label="メンション時のみ反応", value=bool(_discord_initial_settings.get("mention_only", False)), interactive=True)
                    discord_bot_channel_modes_input = gr.Textbox(
                        label="チャンネル別反応モード",
                        value=_discord_channel_modes,
                        placeholder="123456789=メンション時のみ",
                        lines=3,
                        interactive=True,
                    )
                    discord_bot_allow_autonomous_send_checkbox = gr.Checkbox(label="自律送信を許可", value=bool(_discord_initial_settings.get("allow_autonomous_send", False)), interactive=True)
                    discord_bot_persona_webhook_input = gr.Textbox(label="ペルソナWebhook URL", value=_discord_initial_settings.get("persona_webhook_url", ""), type="password", interactive=True)
                    discord_bot_approval_ids_input = gr.Textbox(label="承認コマンド許可ユーザーID（カンマ区切り）", value=", ".join([str(v) for v in _discord_initial_settings.get("approval_command_allowlist", [])]), interactive=True)
                    discord_bot_voice_input_enabled_checkbox = gr.Checkbox(value=bool(_discord_initial_settings.get("voice_input_enabled", False)), visible=False)
                    discord_bot_voice_confirm_checkbox = gr.Checkbox(value=bool(_discord_initial_settings.get("voice_input_confirm_transcript", True)), visible=False)
                    discord_bot_voice_timeout_input = gr.Number(value=int(_discord_initial_settings.get("voice_input_timeout_minutes", 10) or 10), precision=0, visible=False)
                    discord_bot_voice_stt_model_input = gr.Textbox(value=str(_discord_initial_settings.get("voice_input_stt_model") or constants.DISCORD_VOICE_STT_MODEL), visible=False)
                    with gr.Row():
                        discord_bot_load_button = gr.Button("現在のルーム設定を読み込む", variant="secondary")
                        discord_bot_save_button = gr.Button("Discord Bot設定を保存", variant="primary")
                        discord_bot_stop_button = gr.Button("Discord Botを停止", variant="stop")
                    discord_bot_status = gr.Markdown(_discord_initial_status)

                with gr.Accordion("LINE Bot", open=False):
                    with gr.Accordion("設定方法", open=False):
                        gr.Markdown(
                            "### 注意\n"
                            "- LINE Botは外部からアクセスできるHTTPS URLが必要です。ドメイン固定のTunnelを使わない場合、PC再起動やTunnel再起動のたびにLINE側Webhook URLの更新が必要になることがあります。\n\n"
                            "### 1. LINE Developersでプロバイダーを作成する\n"
                            "- [LINE Developersコンソール](https://developers.line.biz/console/) にアクセスします。\n"
                            "- 「新規プロバイダー作成」を選び、任意のプロバイダー名（例: NexusArk）で作成します。\n\n"
                            "### 2. Messaging APIチャネルを作成する\n"
                            "- 作成したプロバイダーで **新規チャネル作成** -> **Messaging API** を選択します。\n"
                            "- チャネル名、説明、業種などを入力し、規約に同意して作成します。\n"
                            "- すでにLINE公式アカウントマネージャーでアカウント作成済みの場合は、[LINE公式アカウントマネージャー](https://manager.line.biz/) の `設定` -> `Messaging API` から連携してください。\n\n"
                            "### 3. TokenとSecretを取得する\n"
                            "- LINE Developersで対象チャネルを開き、**チャネル基本設定（Basic settings）** の **Channel secret** をコピーして `Channel Secret` 欄へ貼り付けます。\n"
                            "- **Messaging API設定** タブの下部で **Channel access token** を発行し、`Channel Access Token` 欄へ貼り付けます。\n\n"
                            "### 4. 許可ユーザーIDを設定する\n"
                            "- **チャネル基本設定** の下部にある **Your user ID** をコピーし、`許可ユーザーID` 欄へ入力します。\n"
                            "- 複数ユーザーを許可する場合はカンマ区切りで入力します。空欄にするとユーザー制限なしになります。\n\n"
                            "### 5. Webhook URLを設定する\n"
                            "- LINE Bot受信用サーバーは既定で `http://localhost:7862` です。外部公開にはCloudflare Tunnel、Tailscale Funnel、ngrokなどを使ってHTTPS URLを用意します。\n"
                            "- Cloudflare Tunnelの簡易例: `cloudflared tunnel --url http://localhost:7862`\n"
                            "- 表示された `https://...trycloudflare.com` などのURLを、LINE Developersの **Messaging API設定** -> **Webhook URL** に入力します。\n"
                            "- Webhook URLの末尾パスが必要な環境では、LINE Bot実装の案内や起動ログに表示されるURLを優先してください。\n"
                            "- Webhookを **有効** にし、検証ボタンで疎通を確認します。\n\n"
                            "### 6. LINE公式アカウント側の応答設定を調整する\n"
                            "- [LINE公式アカウントマネージャー](https://manager.line.biz/) の `設定` -> `応答設定` で、**あいさつメッセージ** と **応答メッセージ** をOFFにします。\n"
                            "- これを残すと、Nexus ArkのAI返信とLINE側自動応答が二重に届くことがあります。\n\n"
                            "### 7. Nexus Ark側で保存する\n"
                            "- `LINE Botを有効化` をONにし、Token/Secret/許可ユーザーID/紐付けルームを設定して保存します。\n"
                            "- 保存後、Bot起動状態の反映にはNexus Arkの再起動が必要になる場合があります。"
                        )
                    with gr.Accordion("使い方", open=False):
                        gr.Markdown(
                            "- LINE DevelopersでMessaging APIチャンネルを作成し、Channel Access TokenとChannel Secretを入力します。\n"
                            "- Webhook URLはNexus ArkのLINE Botサーバーへ向けます。外部から使う場合はCloudflare TunnelやTailscale FunnelなどでHTTPS公開してください。\n"
                            "- `許可ユーザーID` を指定すると、そのLINEユーザーからのメッセージだけを受け付けます。空欄なら制限しません。\n"
                            "- `紐付けルーム` を自動にすると、Nexus Ark UIで選択中のルームと連動します。固定したい場合は対象ルームを選んでください。\n"
                            "- 設定保存後、Botの起動状態を反映するにはNexus Arkの再起動が必要になる場合があります。"
                        )
                    line_bot_enabled_checkbox = gr.Checkbox(
                        label="LINE Botを有効化",
                        value=bool(config_manager.CONFIG_GLOBAL.get("line_bot_enabled", False)),
                        interactive=True,
                    )
                    line_channel_access_token_input = gr.Textbox(
                        label="Channel Access Token",
                        value=config_manager.CONFIG_GLOBAL.get("line_channel_access_token", ""),
                        type="password",
                        interactive=True,
                    )
                    line_channel_secret_input = gr.Textbox(
                        label="Channel Secret",
                        value=config_manager.CONFIG_GLOBAL.get("line_channel_secret", ""),
                        type="password",
                        interactive=True,
                    )
                    line_authorized_user_ids_input = gr.Textbox(
                        label="許可ユーザーID（カンマ区切り）",
                        value=", ".join(config_manager.CONFIG_GLOBAL.get("line_authorized_user_ids", [])),
                        interactive=True,
                    )
                    line_linked_room_dropdown = gr.Dropdown(
                        label="紐付けルーム",
                        choices=[("自動（現在のUIと連動）", "自動（現在のUIと連動）"), *room_list_on_startup],
                        value=config_manager.CONFIG_GLOBAL.get("line_bot_linked_room") or "自動（現在のUIと連動）",
                        interactive=True,
                        allow_custom_value=True,
                    )
                    with gr.Row():
                        line_bot_save_button = gr.Button("LINE Bot設定を保存", variant="primary")
                        line_bot_stop_button = gr.Button("LINE Botを停止", variant="stop")
                    line_bot_status = gr.Markdown("サーバー状態: 未読み込み")

            with gr.TabItem("拡張ツール", id="external_custom_tools", key="external_tab_custom_tools"):
                gr.Markdown("## 拡張ツール")
                _custom_tools_settings = config_manager.CONFIG_GLOBAL.get("custom_tools_settings", {}) or {}
                custom_tools_enabled_checkbox = gr.Checkbox(
                    label="拡張ツール機能を有効化",
                    value=bool(_custom_tools_settings.get("enabled", False)),
                    interactive=True,
                )
                with gr.Tabs():
                    with gr.TabItem("ローカルプラグイン", id="custom_tools_local_plugins"):
                        local_plugin_file_dropdown = gr.Dropdown(
                            label="ローカルプラグイン",
                            choices=[],
                            value=None,
                            interactive=True,
                            allow_custom_value=True,
                        )
                        with gr.Row():
                            local_plugin_refresh_button = gr.Button("🔄 一覧を更新", variant="secondary")
                            local_plugin_new_filename_input = gr.Textbox(label="新規ファイル名", placeholder="my_tool.py", interactive=True)
                            local_plugin_create_button = gr.Button("新規作成", variant="secondary")
                            local_plugin_delete_button = gr.Button("削除", variant="stop")
                        local_plugin_enabled_checkbox = gr.Checkbox(label="選択プラグインを有効化", value=True, interactive=True)
                        local_plugin_code_editor = gr.Code(label="プラグインコード", language="python", interactive=True, lines=18)
                        local_plugin_save_button = gr.Button("プラグインを保存", variant="primary")
                        local_plugin_status = gr.Markdown("")

                    with gr.TabItem("MCP", id="custom_tools_mcp"):
                        mcp_selected_server_state = gr.State(None)
                        with gr.Row():
                            refresh_mcp_servers_button = gr.Button("🔄 一覧を更新", variant="secondary")
                            edit_mcp_server_button = gr.Button("選択サーバを編集欄へ反映", variant="secondary")
                            test_mcp_connection_button = gr.Button("接続テスト", variant="primary")
                            remove_mcp_server_button = gr.Button("選択サーバを削除", variant="stop")
                        mcp_servers_df = gr.Dataframe(
                            label="MCPサーバ一覧",
                            headers=["有効", "名前", "種別", "コマンド/URL", "引数", "状態"],
                            datatype=["bool", "str", "str", "str", "str", "str"],
                            interactive=True,
                            wrap=True,
                        )
                        with gr.Row():
                            mcp_server_name_input = gr.Textbox(label="名前", interactive=True)
                            mcp_server_type_dropdown = gr.Dropdown(
                                label="種別",
                                choices=["stdio", "sse", "streamable_http", "simple_http"],
                                value="stdio",
                                interactive=True,
                            )
                            mcp_server_enabled_checkbox = gr.Checkbox(label="有効", value=True, interactive=True)
                        with gr.Row():
                            mcp_server_command_input = gr.Textbox(label="コマンド", placeholder="python", interactive=True, scale=2)
                            mcp_server_args_input = gr.Textbox(label="引数", interactive=True, scale=2)
                            add_mcp_server_button = gr.Button("追加/更新", variant="primary", scale=1)
                        mcp_status = gr.Markdown("")
                        mcp_tools_df = gr.Dataframe(
                            label="検出ツール",
                            headers=["有効", "ツール名", "説明", "概要", "使う場面", "結果プロンプト"],
                            datatype=["bool", "str", "str", "str", "str", "str"],
                            interactive=True,
                            wrap=True,
                        )

            with gr.TabItem("API・外部ツール", id="external_api_tools", key="external_tab_api_tools"):
                gr.Markdown(
                    "## API・外部ツール\n"
                    "自作ツールや外部サービスからNexus Arkへ接続するための、詳しい情報をまとめています。"
                )
                with gr.Accordion("外部ツール連携について（詳しい方向け）", open=True):
                    gr.Markdown(value=ui_handlers.build_api_gateway_external_use_guide())

                with gr.Accordion("利用可能なAPI一覧・外部連携リファレンス", open=False):
                    external_api_docs = gr.Markdown(value=ui_handlers.build_api_gateway_external_docs())

                with gr.Accordion("外部イベントテスター", open=False):
                    with gr.Row():
                        external_event_type_dropdown = gr.Dropdown(
                            label="イベント種別",
                            choices=[
                                "switchbot_triggered",
                                "stackchan_observed",
                                "stable_diffusion_result",
                                "sns_post_received",
                                "custom",
                            ],
                            value="switchbot_triggered",
                            interactive=True,
                            scale=2,
                        )
                        external_event_source_input = gr.Textbox(
                            label="送信元",
                            value="external_ui",
                            interactive=True,
                            scale=2,
                        )
                        external_event_notify_checkbox = gr.Checkbox(
                            label="通知トリガー",
                            value=True,
                            interactive=True,
                            scale=1,
                        )
                        external_event_importance_dropdown = gr.Dropdown(
                            label="重要度",
                            choices=["low", "normal", "high", "critical"],
                            value="high",
                            interactive=True,
                            scale=1,
                        )
                    external_event_data_json = gr.Code(
                        label="イベント内容JSON",
                        value=ui_handlers.build_external_event_template("switchbot_triggered"),
                        language="json",
                        interactive=True,
                        lines=10,
                    )
                    external_event_test_button = gr.Button("現在のルームへイベントを記録", variant="primary")
                    external_event_result = gr.Markdown("")

            with gr.TabItem(
                "Lite・お出かけ",
                id="external_api_gateway",
                key="external_tab_api_gateway",
                elem_id="outing_tab",
            ):
                gr.Markdown("## Nexus Ark Lite・お出かけ")
                gr.Markdown(
                    "Nexus Ark Liteは、スマホやタブレットのブラウザから使えるアプリです。"
                    "スマホのNexus Ark Liteアプリとしてホーム画面に追加できます"
                    "（インストール対応Webアプリ（PWA））。"
                    "本体接続・独立モード、"
                    "外部AIへの持ち出し・帰宅を、この画面で設定できます。"
                )
                with gr.Row():
                    external_open_lite_outing = gr.Button("📱 Nexus Ark Lite", variant="primary")
                    external_open_outing_export = gr.Button("📤 外部AIへ持ち出す", variant="secondary")
                    external_open_outing_import = gr.Button("🏠 外部AIから帰宅", variant="secondary")
                gr.HTML(
                    '<p class="outing-mode-loading-message" hidden aria-live="polite"></p>',
                    elem_id="outing_mode_loading_feedback",
                )
                gr.Markdown(
                    "**Liteの操作メニュー** — 初めての方は「初回設定・接続管理」から使い方を選びます。"
                    "スマホからの帰宅も使う方は、本体接続の設定を、実際に使うホーム画面のLiteで確認してください。"
                    "準備済みの方は「お出かけを準備」「帰宅・統合」へ進めます。"
                )
                with gr.Row():
                    lite_daily_shortcut = gr.Button("お出かけを準備", variant="primary")
                    lite_return_shortcut = gr.Button("帰宅・統合", variant="secondary")
                    lite_management_shortcut = gr.Button("初回設定・接続管理", variant="secondary")

                with gr.Column(
                    visible=False,
                    elem_id="outing_lite_independent",
                    elem_classes=["outing-mode-panel"],
                ) as outing_lite_daily_group:
                    with gr.Row():
                        lite_outing_back_to_setup = gr.Button(
                            "← Liteの使い方・接続設定へ戻る", variant="secondary"
                        )
                        lite_outing_home_connection_shortcut = gr.Button(
                            "本体との接続を設定・確認", variant="secondary",
                            elem_id="lite_home_connection_shortcut",
                        )
                    gr.Markdown(
                        "## PCを止めている間も、スマホで会話する\n"
                        "ペルソナを最大3人までスマホへ連れて行き、帰宅後に会話をこの本体へ戻せます。"
                        "この画面では、上から **接続確認 → お出かけ前の準備 → 出発 → 帰宅** の順に進みます。"
                    )
                    gr.Markdown(
                        "**帰宅方法を先に確認:** スマホの「署名付き帰宅」を使うには、"
                        "このPCを起動し、ホーム画面のLiteの「設定」→「本体への接続」で接続できる必要があります。"
                        "上の「本体との接続を設定・確認」から手順を開けます。"
                        "本体接続を設定しなくても独立モードは利用でき、帰宅はこのPCの「帰宅・統合」から行えます。"
                    )
                    with gr.Accordion("この画面に出てくる言葉", open=False):
                        gr.Markdown(
                            "- **Lite用クラウド（Cloudflare Worker）**: PCを止めている間、スマホとの接続を受け持つ自分専用の窓口です。\n"
                            "- **お出かけ前データ（snapshot）**: ペルソナの今の状態を、出発前に暗号化して用意するコピーです。\n"
                            "- **帰宅データ（bundle）**: Liteで増えた会話を、安全に本体へ戻すための署名付きファイルです。\n"
                            "- **本体では休んでもらう（単一存在 / exclusive）**: 帰宅まで本体側の発話・自律行動・記憶変更を止めます。通常はこちらです。\n"
                            "- **本体にも残す（並行存在 / parallel）**: 本体とLiteの両方で活動し、帰宅時に別々の経験として残します。"
                        )

                    lite_travel_progress = gr.HTML(
                        ui_handlers.build_lite_outing_progress("needs_connection")
                    )
                    lite_travel_snapshot_state = gr.State(None)
                    lite_travel_standby_snapshot_state = gr.State(None)
                    _lite_room_choices = room_manager.get_room_list_for_ui()
                    _lite_focus_choices, _lite_initial_focus = ui_handlers.build_lite_outing_focus(
                        effective_initial_room, _lite_room_choices
                    )
                    gr.Markdown(
                        "### 状態確認と次の操作\n"
                        "まず **現在の状態に更新** を押してください。確認後は、上の「次にすること」に沿って進めます。  \n"
                        "下のペルソナ欄は状態確認・帰宅用です。**一緒に行く人は「2. お出かけ前の準備」で選びます。**"
                    )
                    lite_travel_focus_persona = gr.Dropdown(
                        label="状態・帰宅を確認するペルソナ",
                        choices=_lite_focus_choices,
                        value=_lite_initial_focus,
                        interactive=True,
                        info="本体のチャット選択とは別です。帰宅する人を選んで「現在の状態に更新」を押します。同じお出かけの人はまとめて帰宅します。",
                    )
                    lite_travel_status = gr.Markdown(
                        ui_handlers.build_lite_travel_status(effective_initial_room),
                        elem_classes=["lite-outing-presence"],
                    )
                    lite_travel_refresh_status = gr.Button("現在の状態に更新", variant="primary")
                    lite_travel_refresh_feedback = gr.Markdown(
                        "未更新です。保存済み設定だけを表示しています。出発前は「現在の状態に更新」を押してから準備を始めてください。"
                    )
                    gr.Markdown("#### 操作結果（最後に押したボタンの結果）")
                    lite_travel_operation_result = gr.Markdown("まだ操作していません。操作が終わるとここに結果が表示されます。")

                    with gr.Group(elem_classes=["lite-outing-stage"], visible=True) as lite_travel_connection_group:
                        gr.Markdown("### 1. 接続確認\n最初に、4つの準備状況とペルソナの現在地をまとめて確認します。")
                        lite_travel_connectivity_card = gr.HTML(
                            ui_handlers.build_lite_connectivity_wizard(
                                "existing",
                                refresh_remote=False,
                                refresh_action_label="現在の状態に更新",
                                surface="outing",
                            )
                        )
                        lite_travel_open_worker_settings = gr.Button(
                            "初回設定・接続管理", variant="secondary"
                        )
                        with gr.Accordion("接続設定・スマホ再登録（必要なとき）", open=False):
                            gr.Markdown(
                                "初回設定、AIサービス設定、端末の確認・解除、QR付き再登録、保守は "
                                "**外部接続 → Lite・お出かけ** で行います。"
                            )
                            lite_travel_pair_button = gr.Button("スマホ用の短期コードを発行", variant="secondary")
                            lite_travel_pairing_result = gr.Markdown("")

                    with gr.Group(
                        elem_classes=["lite-outing-stage"], visible=False
                    ) as lite_travel_standby_group:
                        gr.Markdown(
                            "### 2. お出かけ前の準備\n"
                            "一緒に行くペルソナを1〜3人選びます。準備済みでも、ここで人・AI・情報量を選び直せます。"
                            "変更がなければ下の「3. 出発」へ進めます。変更した場合は送る内容を確認し直してください。"
                        )
                        _lite_preferences = ui_handlers.build_lite_outing_preferences(effective_initial_room, _lite_room_choices)
                        lite_travel_personas = gr.CheckboxGroup(
                            choices=_lite_room_choices,
                            value=_lite_preferences["selected_rooms"],
                            label="一緒に持ち出すペルソナ（1〜3人）",
                        )
                        with gr.Accordion("本体にも残す（詳しい設定）", open=False):
                            gr.Markdown(
                                "お出かけ中も、PCのNexus Arkで会話や自律行動を続けるペルソナを選びます。"
                                "本体での活動にはPCのNexus Arkが起動している必要があります。"
                                "Liteの独立モードでも会話できますが、両方の会話はリアルタイムには同期されません。"
                                "Liteでの経験は帰宅時に本体へ取り込みます。"
                                "選ばなかったペルソナは、帰宅まで本体での活動を休みます。"
                            )
                            lite_travel_parallel_personas = gr.CheckboxGroup(
                                choices=_lite_room_choices,
                                value=_lite_preferences["parallel_rooms"],
                                label="本体にも残すペルソナ（上で選んだ中から）",
                            )
                        _lite_daily_settings = lite_travel.get_settings()
                        _lite_daily_profile = str(
                            _lite_daily_settings.get("credential_profile_id") or ""
                        )
                        _lite_daily_model = str(_lite_daily_settings.get("model_id") or "")
                        if not _lite_daily_model:
                            _lite_daily_model = lite_travel.get_lite_initial_model_candidate(
                                lite_travel.infer_provider_from_profile_id(_lite_daily_profile)
                            )
                        gr.Markdown(
                            "#### 今回使うAI\n"
                            "出発時に使い始めるAIサービスとモデルです。外出中もLiteから変更できます。"
                        )
                        with gr.Row():
                            lite_daily_credential_profile_id = gr.Dropdown(
                                label="AIサービス／接続",
                                choices=ui_handlers.build_lite_ai_connection_choices(
                                    _lite_daily_profile
                                ),
                                value=_lite_daily_profile or None,
                                interactive=True,
                            )
                            lite_daily_model_id = gr.Dropdown(
                                label="AIモデル",
                                choices=ui_handlers.build_lite_travel_model_choices(
                                    _lite_daily_profile,
                                    _lite_daily_model,
                                ),
                                value=_lite_daily_model or None,
                                filterable=True,
                                interactive=True,
                                allow_custom_value=True,
                                info="一覧から選ぶか、利用するモデル名を直接入力できます。",
                            )
                        lite_daily_ai_status = gr.Markdown(
                            f"現在の設定: {_lite_daily_model or 'AIモデルを選んでください。'}"
                        )
                        lite_daily_ai_save = gr.Button(
                            "今回使うAIを保存", variant="secondary"
                        )
                        with gr.Accordion("持ち出す情報を選ぶ", open=True):
                            gr.Markdown(
                                "**システムプロンプトは会話に必須のため、常に含まれます。** "
                                "迷った時は「おすすめ」のままで大丈夫です。"
                            )
                            lite_travel_snapshot_preset = gr.Radio(
                                label="持ち出す量",
                                choices=[
                                    ("おすすめ", "recommended"),
                                    ("最小限（システムプロンプトのみ）", "minimal"),
                                    ("自分で選ぶ", "custom"),
                                ],
                                value="custom" if _lite_preferences["restored"] else "recommended",
                            )
                            lite_travel_snapshot_preset_status = gr.Markdown(
                                "前回準備した選択を復元しました。内容を確認して続けてください。" if _lite_preferences["restored"]
                                else "おすすめ: コアメモリ、エピソード記憶、直近の会話をバランスよく持ち出します。"
                            )
                            with gr.Accordion("内容を確認・細かく調整", open=False):
                                lite_travel_include_core_memory = gr.Checkbox(
                                    label="コアメモリを含める",
                                    value=_lite_preferences["include_core_memory"],
                                    interactive=_lite_preferences["restored"],
                                    info="ペルソナのコアメモリを持ち出します。",
                                )
                                lite_travel_include_episodic_memory = gr.Checkbox(
                                    label="エピソード記憶を含める",
                                    value=_lite_preferences["include_episodic_memory"],
                                    interactive=_lite_preferences["restored"],
                                    info="昨日までに整理されたエピソード記憶を持ち出します。",
                                )
                                lite_travel_episodic_memory_days = gr.Slider(
                                    minimum=0,
                                    maximum=30,
                                    value=_lite_preferences["episodic_memory_days"],
                                    step=1,
                                    interactive=_lite_preferences["restored"] and _lite_preferences["include_episodic_memory"],
                                    label="エピソード記憶を含める日数（今日を除く）",
                                    info="2なら昨日と一昨日が対象です。",
                                )
                                lite_travel_recent_message_limit = gr.Slider(
                                    minimum=0,
                                    maximum=40,
                                    value=_lite_preferences["recent_message_limit"],
                                    step=5,
                                    interactive=_lite_preferences["restored"],
                                    label="直近の会話を含める件数（ペルソナごと）",
                                    info="最近の会話の続きから話したい時に使います。",
                                )
                        gr.Markdown("**次に押すボタン:** PC停止に備えるコピーを更新します。出発や課金は始まりません。")
                        lite_travel_prepare_standby = gr.Button(
                            "1. Lite用クラウドへ送る内容を確認", variant="primary"
                        )
                        lite_travel_standby_preview = gr.Markdown("送信前の確認: 未作成")
                        with gr.Accordion("確認する本文（snapshot JSON）", open=False):
                            lite_travel_standby_snapshot_json = gr.Code(
                                label="送信予定のsnapshot（読み取り専用）",
                                language="json",
                                interactive=False,
                                lines=12,
                            )
                        lite_travel_confirm_standby = gr.Button(
                            "2. 確認した内容をLite用クラウドへ準備",
                            variant="secondary",
                            interactive=False,
                        )
                        lite_travel_standby_status = gr.Markdown("この画面での送信操作: 未実行。すでに有効な準備データがあれば再送は不要です。")

                    with gr.Group(
                        elem_classes=["lite-outing-stage"], visible=False
                    ) as lite_travel_departure_group:
                        gr.Markdown(
                            "### 3. 出発\n"
                            "まず出発内容を作り、表示された内容を確認してから出発します。出発は自動では行いません。"
                        )
                        lite_travel_build_snapshot = gr.Button(
                            "選んだペルソナの出発内容を作る", variant="primary"
                        )
                        lite_travel_departure_summary = gr.Markdown("出発前の確認: 未作成")
                        with gr.Accordion("技術情報（snapshot JSON）", open=False):
                            lite_travel_snapshot_json = gr.Code(
                                label="生成済みsnapshot（読み取り専用）",
                                language="json",
                                interactive=False,
                                lines=12,
                            )
                        lite_travel_start_button = gr.Button(
                            "表示内容を確認して出発する",
                            variant="secondary",
                            interactive=False,
                        )

                    with gr.Group(
                        elem_classes=["lite-outing-stage"], visible=False
                    ) as lite_travel_return_group:
                        gr.Markdown(
                            "### 4. 帰宅\n"
                            "Liteで増えた会話を先に確認し、問題がなければ本体へ戻します。帰宅も自動では行いません。"
                        )
                        lite_travel_return_preview_button = gr.Button(
                            "帰宅する内容を確認", variant="primary"
                        )
                        lite_travel_return_preview = gr.Markdown("帰宅内容: 未確認")
                        lite_travel_online_return_button = gr.Button(
                            "確認した内容を本体へ戻す",
                            variant="secondary",
                            interactive=False,
                        )
                        with gr.Accordion("オンライン帰宅できないとき（ファイルで復旧）", open=False):
                            gr.Markdown("帰宅データ（署名付きbundle）を書き出し、本体で署名を確認して取り込みます。")
                            lite_travel_export_button = gr.Button("1. 帰宅データを書き出す", variant="secondary")
                            lite_travel_bundle_file = gr.File(
                                label="帰宅データ（署名付きbundle / 書き出し後は自動選択）",
                                file_types=[".json"],
                                interactive=True,
                            )
                            lite_travel_import_button = gr.Button("2. 署名を確認して本体へ戻す", variant="primary")
                        with gr.Accordion("帰宅後の追加設定（通常は不要）", open=False):
                            lite_travel_route_proposals = gr.CheckboxGroup(
                                choices=[], value=[], label="次回のお出かけ設定へ反映するペルソナ",
                            )
                            lite_travel_apply_routes = gr.Button("選んだ会話経路を次回へ反映", variant="secondary")
                            lite_travel_route_apply_status = gr.Markdown("会話経路の反映: 未実行")

                    with gr.Accordion("保守・復旧操作（問題があるときだけ）", open=False):
                        gr.Markdown(
                            "ここは通常のお出かけでは使いません。削除や緊急帰還は元に戻せない場合があるため、"
                            "状況を確認してから実行してください。"
                        )
                        lite_travel_delete_content = gr.Button("Lite用クラウド上の会話本文を削除", variant="stop")
                        lite_travel_emergency_reason = gr.Textbox(
                            label="緊急帰還の理由",
                            placeholder="Lite用クラウドへ接続できない等。分岐可能性として記録されます。",
                        )
                        lite_travel_emergency_button = gr.Button("緊急帰還して本体を再開", variant="stop")

                with gr.Column(
                    visible=True,
                    elem_id="outing_lite_setup",
                    elem_classes=["outing-mode-panel"],
                ) as outing_lite_setup_group:
                    _api_gateway_settings = config_manager.CONFIG_GLOBAL.get("api_gateway_settings", {}) or {}

                    with gr.Accordion("Nexus Ark Liteを使い始める", open=True):
                        gr.HTML(value=ui_handlers.build_api_gateway_personal_use_guide())
                        with gr.Row():
                            lite_start_connected_button = gr.Button(
                                "PCをつけたまま使う",
                                variant="secondary",
                            )
                            lite_start_independent_button = gr.Button(
                                "PCを止めても使う",
                                variant="primary",
                            )
                        open_lite_cloud_quick_guide_btn = gr.Button(
                            "「PCを止めても使う」の詳しい説明", variant="secondary"
                        )

                    with gr.Accordion(
                        "本体接続の設定",
                        open=False,
                        elem_id="lite_connected_setup_flow",
                    ) as lite_connected_setup_accordion:
                        gr.Markdown(
                            "### 1. 用途\n"
                            "PCで起動中のNexus Ark本体へスマホやタブレットから接続し、"
                            "本体と同じ会話・記憶・機能を使うモードです。スマホから独立モードの帰宅を行う時にも使います。\n\n"
                            "**設定する場所:** スマホのホーム画面からNexus Ark Liteを開き、"
                            "「設定」→「本体への接続」を使います。ブラウザのLiteとホーム画面のLiteで、"
                            "設定が共有されない場合があります。実際に使う方で接続を確認してください。\n\n"
                            "### 2. 必要条件\n"
                            "PCの電源とNexus Arkを起動したままにし、スマホを **同じWi-Fi** に接続するか、"
                            "PCとスマホの両方で **Tailscale** に接続します。PCがスリープ・終了するとLiteも切断されます。\n\n"
                            "### 3. 接続用Tokenを準備\n"
                            "**接続用Token** はこの本体へ入るための合言葉です。"
                            "Token認証は通常ONのまま使い、Tokenを他人へ送ったり、公開画面やスクリーンショットへ載せたりしないでください。"
                            "未設定なら「Token生成」を押し、接続方法を選んでから設定を保存します。"
                            "設定済みなら「保存済みTokenを表示」からコピーでき、作り直す必要はありません。"
                            "画面を開くURLと、LiteのAPI URL欄へ入力するURLは、下の接続情報で用途別に確認できます。"
                        )
                        with gr.Row():
                            external_api_enabled_checkbox = gr.Checkbox(
                                label="本体接続を有効にする（API Gateway）",
                                value=bool(_api_gateway_settings.get("enabled", False)),
                                interactive=True,
                                scale=1,
                            )
                            external_api_require_auth_checkbox = gr.Checkbox(
                                label="Token認証を使う（推奨・通常はON）",
                                value=bool(_api_gateway_settings.get("require_auth", True)),
                                interactive=True,
                                scale=1,
                            )
                        with gr.Row():
                            external_api_auth_token_input = gr.Textbox(
                                label="接続用Token（スマホ用の合言葉）",
                                value=_api_gateway_settings.get("auth_token", ""),
                                type="password",
                                interactive=True,
                                scale=3,
                            )
                            external_api_token_generate_button = gr.Button("Token生成", variant="secondary", scale=1)
                            external_api_token_show_button = gr.Button("保存済みTokenを表示", variant="secondary", scale=1)
                        external_api_token_copy_output = gr.Textbox(
                            label="スマホへコピーするToken（一時表示）",
                            value="",
                            interactive=False,
                            lines=1,
                            placeholder="「保存済みTokenを表示」を押すと、PWAへコピーするTokenを表示します。",
                        )
                        with gr.Accordion("接続先の詳細（通常は変更不要）", open=False):
                            gr.Markdown(
                                "通常は **Host `0.0.0.0` / Port `8000`** のまま使います。"
                                "別のアプリとPortが重なる場合や、詳しい案内を受けた場合だけ変更してください。"
                            )
                            with gr.Row():
                                external_api_host_input = gr.Textbox(
                                    label="Host",
                                    value=_api_gateway_settings.get("host", "0.0.0.0"),
                                    interactive=True,
                                    scale=2,
                                )
                                external_api_port_input = gr.Number(
                                    label="Port",
                                    value=int(_api_gateway_settings.get("port", 8000) or 8000),
                                    precision=0,
                                    interactive=True,
                                    scale=1,
                                )
                        gr.Markdown(
                            "### 4. 同じWi-FiとHTTPSの選び方\n"
                            "- **同じWi-Fi**: 最初に試しやすい方法です。表示された `http://192.168...` のURLをスマホで開きます。\n"
                            "- **Tailscale HTTPS**: Liteのインストール、音声入力、通知も使う場合の推奨方法です。"
                            "PCとスマホへTailscaleを導入してログインしてから設定します。\n\n"
                            "公共Wi-Fiや、ルーターでインターネットへ直接公開する使い方は避けてください。"
                        )
                        external_api_auto_tailscale_checkbox = gr.Checkbox(
                            label="次回起動時もTailscale HTTPSを自動設定",
                            value=bool(_api_gateway_settings.get("auto_start_tailscale_serve", False)),
                            interactive=True,
                        )
                        with gr.Row():
                            external_api_save_button = gr.Button("本体接続の設定を保存", variant="primary")
                            external_tailscale_button = gr.Button("Tailscale HTTPS設定を実行", variant="secondary")
                            external_api_refresh_button = gr.Button("スマホ用URL・接続情報を更新", variant="secondary")
                        external_api_status = gr.Markdown(
                            "API状態: 待機中。設定の保存・HTTPS設定の結果はここに表示します。",
                            elem_id="lite_home_connection_result",
                        )
                        with gr.Accordion("Nexus Ark Lite 接続情報", open=True):
                            external_lite_connection_help = gr.Markdown(
                                "設定を保存し、「スマホ用URL・接続情報を更新」を押すと、ここに本体URLが表示されます。"
                            )
                            external_lite_qr_image = gr.HTML(
                                ui_handlers.build_api_gateway_lite_qr_html()
                            )
                        gr.Markdown(
                            "### 5. スマホで接続を確認\n"
                            "ホーム画面から使うNexus Ark Liteを開き、「設定」→「本体への接続」で、"
                            "上の接続情報の **API URL（末尾に /lite を付けない）** と接続用Tokenを入力して"
                            "「接続」を押し、本体のルーム一覧や会話が表示されれば完了です。"
                            "**🏠 本体接続** は「設定」→「独立モードの接続・準備状況」、"
                            "**接続済み** は接続メニューで確認できます。"
                            "このPCに「API Gateway: 有効」と出るだけでは、スマホから接続できたことにはなりません。"
                            "同じWi-Fiで開けない時は、Windowsの確認画面でNexus ArkまたはPythonの"
                            " **プライベートネットワーク** 通信だけを許可してください。\n\n"
                            "### 6. 普段の使い方\n"
                            "次回からはPCでNexus Arkを起動して、同じスマホのブラウザまたはホーム画面へ追加したLiteを開きます。"
                            "本体URLとTokenはその端末に保存されるため、通常は再入力不要です。接続先を変えた時やTokenを作り直した時だけ更新してください。"
                        )

                    _lite_travel_settings = config_manager.CONFIG_GLOBAL.get("lite_travel_settings", {}) or {}
                    _lite_connectivity_initial_flow = ui_handlers.build_lite_connectivity_initial_flow()
                    with gr.Accordion(
                        "PCを止めても使うための初回設定",
                        open=False,
                        elem_id="lite_independent_setup_flow",
                    ) as lite_independent_setup_accordion:
                        _lite_cloud_setup_initial = ui_handlers.build_lite_cloud_setup_initial_view(
                            _lite_travel_settings
                        )
                        lite_cloud_setup_state = gr.State(_lite_cloud_setup_initial[0])
                        gr.Markdown(
                            "### 1. Liteの準備を確認\n"
                            "表示されたボタンを押して、このPCの準備状態を確認してください。"
                        )
                        with gr.Accordion("Liteの準備ツール", open=True):
                            gr.Markdown(
                                "Lite独立モードを使う準備ができているか確認します。"
                            )
                            lite_runtime_status = gr.Markdown(
                                "### Liteの準備ツール: 未確認\n\n「状態を確認」を押してください。"
                            )
                            lite_runtime_status_button = gr.Button(
                                "状態を確認", variant="primary"
                            )
                            with gr.Accordion("確認した内容", open=False):
                                lite_runtime_details = gr.Markdown(
                                    "まだ診断していません。診断はローカルのファイルを読むだけで、Cloudflareを変更しません。"
                                )
                            with gr.Group(visible=False) as lite_runtime_repair_group:
                                gr.Markdown(
                                    "「次の手順を確認」を押すと、続けて押すボタンが"
                                    "すぐ下に表示されます。"
                                )
                                lite_runtime_repair_check_button = gr.Button(
                                    "次の手順を確認", variant="secondary"
                                )
                                lite_runtime_repair_result = gr.Markdown("")
                                lite_runtime_repair_apply_button = gr.Button(
                                    "署名済み更新で修復", variant="primary", visible=False
                                )
                        gr.Markdown("#### Cloudflareアカウントを選ぶ")
                        gr.Markdown(
                            "既存のCloudflareアカウントを使うか、新しいアカウントを作成して接続します。"
                        )
                        gr.Markdown(
                            "**別の／新しいアカウントを使う**  \n"
                            "Cloudflare公式画面が別タブで開きます。初めて作る場合は"
                            "「Sign up（新規登録）」、すでに持っている場合は"
                            "「Sign in（ログイン）」を選びます。"
                            "「Authorize（接続を許可）」は、登録・ログイン後の接続許可画面で押します。"
                        )
                        lite_cloud_setup_login_confirm = gr.Checkbox(
                            label="ブラウザでCloudflareへの接続を許可する",
                            value=False,
                        )
                        lite_cloud_setup_login_hint = gr.Markdown(
                            "先に上の接続許可をチェックしてください。"
                        )
                        lite_cloud_setup_login_button = gr.Button(
                            "別の／新しいアカウントで接続",
                            variant="secondary",
                            interactive=False,
                        )
                        lite_cloud_setup_login_status = gr.Markdown("アカウントの追加・切替: この画面では未実行（保存済みのLite接続とは別の操作です）")
                        lite_cloud_setup_summary = gr.Markdown(_lite_cloud_setup_initial[1])
                        with gr.Group(
                            visible=bool(
                                _lite_cloud_setup_initial[20].get("visible", False)
                            )
                        ) as lite_cloud_setup_check_group:
                            lite_cloud_setup_check_button = gr.Button(
                                value=_lite_cloud_setup_initial[3].get(
                                    "value", "Cloudflareの接続・アカウントを確認"
                                ),
                                variant=_lite_cloud_setup_initial[3].get(
                                    "variant", "primary"
                                ),
                                visible=True,
                                interactive=bool(
                                    _lite_cloud_setup_initial[3].get("interactive", True)
                                ),
                            )
                        with gr.Group(
                            visible=bool(
                                _lite_cloud_setup_initial[18].get("visible", False)
                            )
                        ) as lite_cloud_setup_account_group:
                            gr.Markdown(
                                "**表示中のアカウントを使う**  \n"
                                "ここに表示されるのは、Cloudflareにすでにあるアカウントです。"
                            )
                            with gr.Row():
                                lite_cloud_setup_account = gr.Dropdown(
                                    label="利用するCloudflareアカウント",
                                    choices=_lite_cloud_setup_initial[4].get("choices", []),
                                    value=_lite_cloud_setup_initial[4].get("value"),
                                    visible=True,
                                    interactive=bool(
                                        _lite_cloud_setup_initial[4].get("interactive", True)
                                    ),
                                )
                                lite_cloud_setup_confirm_account_button = gr.Button(
                                    "このアカウントで続ける",
                                    variant=_lite_cloud_setup_initial[5].get(
                                        "variant", "primary"
                                    ),
                                    visible=True,
                                    interactive=bool(
                                        _lite_cloud_setup_initial[5].get(
                                            "interactive", False
                                        )
                                    ),
                                )
                        with gr.Group(
                            visible=bool(
                                _lite_cloud_setup_initial[17].get("visible", False)
                            )
                        ) as lite_cloud_setup_manual_account_group:
                            gr.Markdown(
                                "**アカウント候補を取得できない時だけ使う復旧欄**  \n"
                                "Cloudflare公式Dashboardで対象を開き、表示名とaccount IDを照合してください。"
                                "account IDはこのPC内の診断にだけ使い、コマンド引数へ出しません。"
                            )
                            lite_cloud_setup_manual_account_name = gr.Textbox(
                                label="Cloudflare公式画面のアカウント表示名",
                                placeholder="例: 自分専用のLite用アカウント",
                            )
                            lite_cloud_setup_manual_account_id = gr.Textbox(
                                label="Cloudflare公式画面で照合したaccount ID",
                                type="password",
                            )
                            lite_cloud_setup_manual_account_confirm = gr.Checkbox(
                                label=(
                                    "表示名とaccount IDが一致し、D1／KV／Workerが全0件、"
                                    "workers.devが未登録であることを公式Dashboardで確認しました"
                                ),
                                value=False,
                            )
                            lite_cloud_setup_manual_account_button = gr.Button(
                                "照合したアカウントを読み取り確認",
                                variant="primary",
                            )
                        with gr.Group(
                            visible=bool(
                                _lite_cloud_setup_initial[19].get("visible", False)
                            )
                        ) as lite_cloud_setup_mode_group:
                            with gr.Row():
                                lite_cloud_setup_new_button = gr.Button(
                                    "新しいLite用クラウドの作成内容を確認",
                                    variant=_lite_cloud_setup_initial[6].get(
                                        "variant", "secondary"
                                    ),
                                    visible=True,
                                    interactive=bool(
                                        _lite_cloud_setup_initial[6].get(
                                            "interactive", False
                                        )
                                    ),
                                )
                                lite_cloud_setup_import_button = gr.Button(
                                    "準備済みのLite用クラウドを接続",
                                    variant=_lite_cloud_setup_initial[7].get(
                                        "variant", "primary"
                                    ),
                                    visible=True,
                                    interactive=bool(
                                        _lite_cloud_setup_initial[7].get(
                                            "interactive", False
                                        )
                                    ),
                                )
                        with gr.Group(
                            visible=bool(_lite_cloud_setup_initial[8].get("visible", False))
                        ) as lite_cloud_setup_plan_group:
                            lite_cloud_setup_plan_summary = gr.Markdown(
                                _lite_cloud_setup_initial[9].get("value", "")
                            )
                            gr.Markdown(ui_handlers.build_lite_cloud_setup_release_gate_notice())
                            gr.Markdown(
                                "**CloudflareのSubdomainを確認**  \n"
                                "[Cloudflare Dashboard](https://dash.cloudflare.com/) を開き、"
                                "左側メニューから **Build → Compute → Workers & Pages** へ進みます。"
                                "画面右側の **Account details → Subdomain** に表示された値を、"
                                "そのまま下へ入力してください。"
                            )
                            lite_cloud_setup_worker_url = gr.Textbox(
                                label="Cloudflareに表示されたSubdomain（必須）",
                                value=_lite_cloud_setup_initial[10].get("value", ""),
                                visible=True,
                                interactive=bool(
                                    _lite_cloud_setup_initial[10].get("interactive", True)
                                ),
                                placeholder="例: my-subdomain.workers.dev",
                                info="末尾が workers.dev の表示をそのまま入力できます。"
                                "完全なLite URLが分かる場合は、https:// から入力することもできます。",
                            )
                            lite_cloud_setup_prepare_confirm = gr.Checkbox(
                                label=ui_handlers.build_lite_cloud_setup_prepare_consent_label(),
                                value=bool(
                                    _lite_cloud_setup_initial[11].get("value", False)
                                ),
                                visible=True,
                                interactive=bool(
                                    _lite_cloud_setup_initial[11].get("interactive", True)
                                ),
                            )
                            lite_cloud_setup_prepare_button = gr.Button(
                                value=_lite_cloud_setup_initial[12].get(
                                    "value", "確認した計画で準備を開始"
                                ),
                                variant=_lite_cloud_setup_initial[12].get(
                                    "variant", "secondary"
                                ),
                                visible=True,
                                interactive=bool(
                                    _lite_cloud_setup_initial[12].get("interactive", False)
                                ),
                            )
                        with gr.Group(
                            visible=bool(
                                _lite_cloud_setup_initial[13].get("visible", False)
                            )
                        ) as lite_cloud_setup_publish_group:
                            lite_cloud_setup_publish_summary = gr.Markdown(
                                _lite_cloud_setup_initial[14].get("value", "")
                            )
                            lite_cloud_setup_publish_confirm = gr.Checkbox(
                                label="公開URL・残る資源・料金の可能性を確認し、このLite用クラウドを公開することに同意します",
                                value=bool(
                                    _lite_cloud_setup_initial[15].get("value", False)
                                ),
                                visible=True,
                                interactive=bool(
                                    _lite_cloud_setup_initial[15].get("interactive", True)
                                ),
                            )
                            lite_cloud_setup_publish_button = gr.Button(
                                value=_lite_cloud_setup_initial[16].get(
                                    "value", "Lite用クラウドを公開して接続を確認"
                                ),
                                variant=_lite_cloud_setup_initial[16].get(
                                    "variant", "secondary"
                                ),
                                visible=True,
                                interactive=bool(
                                    _lite_cloud_setup_initial[16].get("interactive", False)
                                ),
                            )
                        with gr.Accordion("接続確認の詳しい情報（必要な時だけ）", open=False):
                            lite_cloud_setup_details = gr.Markdown(_lite_cloud_setup_initial[2])
                        gr.Markdown("---")
                        gr.Markdown(
                            "### 2. AIサービスとモデルを選ぶ\n"
                            "「1. Liteの準備を確認」でLite用クラウドの公開・接続確認が完了してから、"
                            "Liteで使うAIサービスとモデルを選びます。"
                            "Cloudflareへのログインだけでは、まだ準備は完了していません。"
                        )
                        with gr.Accordion(
                            "本体に保存済みのAIサービスをLiteでも使えるようにする",
                            open=True,
                        ):
                            gr.Markdown(
                                "APIキーの再入力は不要です。PCを止めても使えるよう、選んだ1件を"
                                "あなたのLite用クラウドへ安全に保存します。"
                            )
                            gr.Markdown(
                                "予備を登録する場合は、下の「登録する接続」で予備枠を選びます。"
                                "旅行前に日次とお出かけ全体の予算を確認してください。"
                                "Geminiは同一Google project内で無料枠が共通です。"
                            )
                            _lite_travel_initial_keys = lite_travel.get_local_key_choices("gemini")
                            _lite_travel_initial_key_state = (
                                ui_handlers.build_lite_provider_key_setup_state(
                                    "gemini", _lite_travel_initial_keys
                                )
                            )
                            _lite_travel_initial_registration_choices = (
                                ui_handlers.build_lite_provider_registration_choices("gemini")
                            )
                            _lite_travel_initial_registration_binding = (
                                _lite_travel_initial_registration_choices[0][1]
                                if _lite_travel_initial_registration_choices
                                else None
                            )
                            with gr.Row():
                                lite_travel_secret_provider = gr.Dropdown(
                                    label="AIサービス",
                                    choices=[
                                        ("Gemini", "gemini"),
                                        ("OpenAI", "openai"),
                                        ("Anthropic", "anthropic"),
                                        ("xAI", "xai"),
                                        ("OpenRouter", "openrouter"),
                                    ],
                                    value="gemini",
                                    interactive=True,
                                )
                                lite_travel_local_key_reference = gr.Dropdown(
                                    label="本体に保存済みのAPIキー",
                                    choices=_lite_travel_initial_keys,
                                    value=_lite_travel_initial_keys[0][1] if _lite_travel_initial_keys else None,
                                    interactive=True,
                                )
                            lite_travel_secret_registration_target = gr.Dropdown(
                                label="登録する接続",
                                choices=_lite_travel_initial_registration_choices,
                                value=_lite_travel_initial_registration_binding,
                                interactive=True,
                                info="通常用または予備の接続先を1件選び、下の保存ボタンを押すたびにその1件だけを保存します。",
                            )
                            lite_travel_local_key_status = gr.Markdown(
                                _lite_travel_initial_key_state["status"]
                            )
                            with gr.Accordion("詳細設定（通常は変更不要）", open=False):
                                with gr.Row():
                                    lite_travel_secret_binding = gr.Dropdown(
                                        label="Cloudflare Secretの保存名",
                                        choices=[
                                            binding
                                            for _label, binding in _lite_travel_initial_registration_choices
                                        ],
                                        value=_lite_travel_initial_registration_binding,
                                        interactive=False,
                                    )
                                    lite_travel_secret_profile_id = gr.Textbox(
                                        label="Lite内部のAI接続ID",
                                        value="gemini-personal-1",
                                        interactive=True,
                                    )
                                    lite_travel_secret_display_name = gr.Textbox(
                                        label="Liteに表示する名前",
                                        value="Gemini（個人用1）",
                                        interactive=True,
                                    )
                            lite_travel_secret_confirm = gr.Checkbox(
                                label="選んだ保存済みキー1件を、自分のLite用クラウドへ保存することを確認しました",
                                value=False,
                            )
                            lite_travel_secret_register_button = gr.Button(
                                _lite_travel_initial_key_state["button_label"],
                                variant="secondary",
                                interactive=_lite_travel_initial_key_state["interactive"],
                            )
                            lite_travel_secret_status = gr.Markdown("")
                            with gr.Accordion("登録済み接続に本体のキー名を表示する", open=False):
                                gr.Markdown(
                                    "上のキーと登録先を、その接続へ登録した時と同じ組合せで選びます。"
                                    "本体のキー名と、Geminiでは本体の有料設定／無料設定を表示へ反映します。"
                                    "実際の課金状態を確認するものではありません。キー値の再送や接続の変更は行いません。"
                                )
                                lite_travel_profile_label_confirm = gr.Checkbox(
                                    label="選んだ本体キーが、この接続に登録したキーと同じだと確認しました",
                                    value=False,
                                )
                                lite_travel_profile_label_button = gr.Button(
                                    "キー名の表示だけを更新",
                                    variant="secondary",
                                    interactive=_lite_travel_initial_key_state["interactive"],
                                )

                        with gr.Accordion("Lite用クラウドの接続情報（通常は変更不要）", open=False):
                            gr.Markdown("初回設定で自動保存されます。接続を修復する場合以外は変更不要です。キーは公開・共有しないでください。")
                            lite_travel_worker_url = gr.Textbox(
                                label="Lite用クラウドのURL（Worker URL）",
                                value=_lite_travel_settings.get("worker_url", ""),
                                placeholder="https://your-worker.example.workers.dev",
                            )
                            with gr.Row():
                                lite_travel_owner_token = gr.Textbox(
                                    label="本体確認キー（OWNER Token）",
                                    value=_lite_travel_settings.get("owner_token", ""),
                                    type="password",
                                )
                                lite_travel_signing_key = gr.Textbox(
                                    label="帰宅データ確認キー（署名鍵）",
                                    value=_lite_travel_settings.get("bundle_signing_key", ""),
                                    type="password",
                                )
                            lite_travel_wrangler_config_path = gr.Textbox(
                                label="詳細設定ファイル（通常は変更不要）",
                                value=_lite_travel_settings.get("wrangler_config_path", "cloud/lite-relay/wrangler.phase2.jsonc"),
                            )
                        with gr.Row():
                            _lite_travel_initial_profile = str(
                                _lite_travel_settings.get("credential_profile_id", "gemini-personal-1") or ""
                            )
                            lite_travel_credential_profile_id = gr.Dropdown(
                                label="使用するAIサービス／接続",
                                choices=ui_handlers.build_lite_ai_connection_choices(
                                    _lite_travel_initial_profile
                                ),
                                value=_lite_travel_initial_profile or None,
                                interactive=True,
                            )
                            _lite_travel_initial_model = str(_lite_travel_settings.get("model_id", "") or "")
                            if not _lite_travel_initial_model:
                                _lite_travel_initial_model = lite_travel.get_lite_initial_model_candidate(
                                    lite_travel.infer_provider_from_profile_id(_lite_travel_initial_profile)
                                )
                            lite_travel_model_id = gr.Dropdown(
                                label="最初に使うAIモデル（必須）",
                                choices=ui_handlers.build_lite_travel_model_choices(
                                    _lite_travel_initial_profile,
                                    _lite_travel_initial_model,
                                ),
                                value=_lite_travel_initial_model or None,
                                filterable=True,
                                interactive=True,
                                allow_custom_value=True,
                                info="普段と同じモデルを一覧から選ぶか、最新のモデル名を直接入力できます。",
                            )
                        lite_travel_model_fetch_profile = gr.State(_lite_travel_initial_profile)
                        lite_travel_model_fetch_stage = gr.State({})
                        lite_travel_refresh_models_button = gr.Button(
                            "最新のモデル一覧を取得",
                            variant="secondary",
                            size="sm",
                        )
                        lite_travel_ai_connection_status = gr.Markdown(
                            "本体に保存済みの候補を表示しています。初回や接続先を選び直した後は、"
                            "「最新のモデル一覧を取得」を押すと、このキーで使えるモデルを確認できます。"
                        )
                        lite_travel_use_custom_model = gr.State(False)
                        lite_travel_custom_model_id = gr.State("")
                        with gr.Row():
                            lite_travel_retention_days = gr.Dropdown(
                                label="帰宅後、Lite用クラウドに会話本文を残す期間",
                                choices=[
                                    ("帰宅時にすぐ削除（0日）", 0),
                                    ("帰宅後7日で削除", 7),
                                    ("帰宅後30日で削除", 30),
                                ],
                                value=int(_lite_travel_settings.get("retention_days", 7)),
                                interactive=True,
                            )
                        gr.Markdown(
                            "この期間は、帰宅後の会話本文を復旧用に残す長さです。"
                            "「お出かけ前データ」の保存期間とは別です。"
                        )
                        with gr.Accordion("料金と応答の詳細設定（通常は変更不要）", open=False):
                            with gr.Row():
                                lite_travel_daily_budget = gr.Number(
                                    label="1日の利用上限（USD）",
                                    value=_lite_travel_settings.get("budget_daily_limit_usd", 1.0),
                                    minimum=0,
                                )
                                lite_travel_session_budget = gr.Number(
                                    label="1回のお出かけ上限（USD）",
                                    value=_lite_travel_settings.get("budget_session_limit_usd", 0.5),
                                    minimum=0,
                                )
                                lite_travel_budget_warning_ratio = gr.Slider(
                                    label="上限の何割で警告するか",
                                    minimum=0.1,
                                    maximum=1.0,
                                    step=0.05,
                                    value=float(_lite_travel_settings.get("budget_warning_ratio", 0.8)),
                                )
                            with gr.Row():
                                lite_travel_max_output_tokens = gr.Number(
                                    label="1回答の最大長（空欄は自動）",
                                    value=_lite_travel_settings.get("budget_max_output_tokens"),
                                    minimum=1,
                                    maximum=65536,
                                    precision=0,
                                    info="通常は空欄のまま、選んだモデルに長さを任せます。必要な場合だけ上限を指定します。",
                                )
                                lite_travel_budget_timezone = gr.Textbox(
                                    label="1日の区切りに使う地域",
                                    value=_lite_travel_settings.get("budget_timezone", "Asia/Tokyo"),
                                )
                                lite_travel_cache_policy = gr.Dropdown(
                                    label="応答を効率化する仕組み",
                                    choices=[
                                        ("自動（おすすめ）", "auto"),
                                        ("使用しない", "off"),
                                        ("Geminiの明示キャッシュ", "gemini_explicit"),
                                    ],
                                    value=_lite_travel_settings.get("cache_policy", "auto"),
                                )
                            lite_travel_allow_unknown_price = gr.State(True)
                        lite_travel_settings_save = gr.Button("AIと独立お出かけ設定を保存", variant="primary")
                        lite_travel_settings_status = gr.Markdown("設定: 未確認")

                        with gr.Accordion("詳しい診断・端末管理（問題がある時だけ）", open=False):
                            gr.Markdown(
                                "ここから下は、詳しい診断や端末の解除を行う時だけ使います。"
                                "技術用語を含むため、通常の利用では変更しないでください。"
                            )
                            lite_phase5_diagnostics_button = gr.Button("Lite用クラウドを詳しく診断", variant="secondary")
                            lite_phase5_diagnostic_export_button = gr.Button("共有用診断を生成", variant="secondary")
                            lite_phase5_diagnostics_status = gr.Markdown("詳しい診断: 未実行")
                            with gr.Row():
                                lite_phase5_devices_button = gr.Button("接続済みスマホを確認", variant="secondary")
                                lite_phase5_revoke_all_confirm = gr.Checkbox(label="すべてのスマホ接続解除を確認", value=False)
                                lite_phase5_revoke_all_button = gr.Button("すべてのスマホ接続を解除", variant="stop")
                            lite_phase5_devices_status = gr.Markdown("接続済みスマホ: 未取得")
                            with gr.Row():
                                lite_phase5_device_id = gr.Textbox(label="解除するスマホのID")
                                lite_phase5_revoke_device_confirm = gr.Checkbox(label="このスマホの接続解除を確認", value=False)
                                lite_phase5_revoke_device_button = gr.Button("このスマホの接続を解除", variant="stop")
                            with gr.Row():
                                lite_phase5_retention_preview_button = gr.Button("削除期限を迎えたデータを確認", variant="secondary")
                                lite_phase5_retention_run_button = gr.Button("期限を迎えた本文を削除", variant="stop")
                            lite_phase5_retention_status = gr.Markdown("保存期限の処理: 未実行")

                    with gr.Accordion(
                        "接続確認とスマホ登録",
                        open=False,
                        visible=True,
                        elem_id="lite_independent_connectivity_flow",
                    ) as lite_independent_connectivity_accordion:
                        gr.Markdown(
                            "### 3. 接続確認とスマホ登録\n"
                            "4状態を確認して、スマホを登録します。"
                        )
                        with gr.Row():
                            lite_connectivity_flow = gr.Radio(
                                label="今回の目的",
                                choices=[
                                    ("初回設定", "initial"),
                                    ("既存接続の確認", "existing"),
                                    ("端末を再登録", "re_pair"),
                                ],
                                value=_lite_connectivity_initial_flow,
                                interactive=True,
                            )
                            lite_connectivity_refresh_button = gr.Button(
                                "4状態を確認", variant="primary"
                            )
                        lite_connectivity_card = gr.HTML(
                            value=ui_handlers.build_lite_connectivity_wizard(
                                _lite_connectivity_initial_flow,
                                refresh_remote=False,
                                refresh_action_label="4状態を確認",
                            )
                        )
                        with gr.Accordion(
                            "Lite用クラウドを更新",
                            open=False,
                            # 初期DOMを保持し、後から開いた時にも子の手順・ボタンを描画する。
                            visible="hidden",
                            elem_id="lite_worker_update_guide",
                        ) as lite_worker_update_guide:
                            gr.Markdown(
                                "### 次にすること：Lite用クラウドを更新\n"
                                "左サイドバーの **🔄 アップデート・再起動** で"
                                "「本体とスマホ版の更新を確認」を押し、"
                                "**スマホ版Liteも更新** から実行できます。"
                                "保存領域名や更新計画の入力は不要です。"
                            )
                            with gr.Accordion("詳細・復旧手順", open=False):
                                gr.Markdown(
                                    "接続設定を復旧する場合の手順です。保存領域名は接続設定から自動入力します。"
                                    "空欄の場合はCloudflare Dashboardの「Storage & databases」→"
                                    "「D1 SQL Database」に表示される **Name** を確認してください。**UUIDではありません。**"
                                )
                                _lite_update_preflight_text, _lite_update_preflight_ready = (
                                    ui_handlers.build_lite_update_preflight_view()
                                )
                                lite_update_preflight_status = gr.Markdown(_lite_update_preflight_text)
                                with gr.Row():
                                    lite_phase5_database_name = gr.Textbox(
                                        label="1. 更新する保存領域（自動入力）",
                                        value=ui_handlers.build_lite_update_database_name(),
                                        placeholder="例: nexus-ark-lite-relay（UUIDではありません）",
                                        info="通常は変更不要です。空欄の場合だけCloudflareのD1一覧にあるNameを確認してください。",
                                    )
                                    lite_phase5_plan_button = gr.Button(
                                        "2. 安全更新計画を作成",
                                        variant="primary" if _lite_update_preflight_ready else "secondary",
                                        interactive=_lite_update_preflight_ready,
                                    )
                                with gr.Accordion("3. 作成された更新計画を確認", open=False):
                                    lite_phase5_operation = gr.Code(
                                        label="再開可能な更新操作（秘密値なし）",
                                        language="json", interactive=False, lines=10,
                                    )
                                lite_phase5_update_confirm = gr.Checkbox(
                                    label="復旧点を取得してから保存領域とLite用クラウドを更新し、自動では元に戻さないことを確認しました",
                                    value=False,
                                )
                                lite_phase5_run_button = gr.Button(
                                    "4. 確認した更新計画を実行", variant="secondary", interactive=False,
                                )
                                lite_phase5_update_status = gr.Markdown(
                                    "まず「2. 安全更新計画を作成」を押してください。計画作成だけではクラウドを変更しません。"
                                )
                                gr.Markdown("更新成功後は4状態を再診断します。失敗時は自動で元へ戻さず、復旧点を表示します。")
                        with gr.Group(visible=False) as lite_connectivity_retention_group:
                            lite_connectivity_retention_prompt = gr.Markdown("")
                            with gr.Row():
                                lite_connectivity_retention_delete_button = gr.Button(
                                    "期限切れ本文を削除して状態を更新",
                                    variant="stop",
                                )
                                lite_connectivity_retention_dismiss_button = gr.Button(
                                    "今は削除しない",
                                    variant="secondary",
                                )
                        lite_pairing_code_ttl_minutes = gr.Dropdown(
                            choices=[("5分", 5), ("15分", 15), ("30分", 30)],
                            value=15,
                            label="登録用コードの有効期限",
                            info="発行時に適用します。標準は15分です。ペアリング後の端末認証の期限とは別です。",
                            allow_custom_value=False,
                        )
                        with gr.Row():
                            lite_connectivity_pair_button = gr.Button(
                                "短期ペアリングコードを発行", variant="secondary"
                            )
                            lite_connectivity_prepare_button = gr.Button(
                                "現在のルームのデータを直接準備（選択画面を省略）",
                                variant="secondary",
                                visible=False,
                            )
                        gr.Markdown(
                            "発行したコードは、実際に持ち出すスマホのNexus Ark Liteアプリ（PWA）で入力します。"
                            "スマホ側の **設定 → 独立モードの準備** を開き、Lite用クラウドURLの下にある"
                            " **ペアリングコード** 欄へ入力して「ペアリング」を押してください。"
                            "お出かけ前データの細かな選択は、次の日常画面で行えます。"
                        )
                        lite_connectivity_action_status = gr.Markdown("操作結果: 未実行")
                        lite_connectivity_pairing_handoff = gr.HTML("")
                        lite_connectivity_open_travel_button = gr.Button(
                            "4. お出かけの準備へ進む",
                            variant="primary",
                        )

                    with gr.Accordion("安全診断", open=False):
                        external_api_security_diagnostics = gr.Markdown(
                            value=ui_handlers.build_api_gateway_security_diagnostics()
                        )

                with gr.Column(
                    visible=False,
                    elem_id="outing_export_panel",
                    elem_classes=["outing-mode-panel"],
                ) as outing_export_group:
                    gr.Markdown(
                        "## 外部AIへ持ち出す\n"
                        "Gemini・ChatGPT・Claudeなどで会話を続ける文面を作ります。\n\n"
                        "1. **読み込む** — 現在のペルソナ情報を集めます。  \n"
                        "2. **内容を確認する** — 個人情報や渡したくない記憶を削除できます。  \n"
                        "3. **文面をコピーする** — 外部AIの最初のメッセージ欄へ貼り付けます。"
                    )

                    # --- 読み込みボタン ---
                    with gr.Row():
                        outing_load_button = gr.Button("🔄 読み込む", variant="primary", scale=1)
                        outing_total_char_count = gr.Markdown("📝 合計文字数: ---")

                    # --- セクション別アコーディオン ---
                    # システムプロンプト
                    with gr.Accordion("📜 システムプロンプト", open=False):
                        outing_system_prompt_text = gr.Textbox(
                            label="システムプロンプト", lines=8, max_lines=20, interactive=True,
                            placeholder="「🔄 読み込む」で読み込まれます"
                        )
                        with gr.Row():
                            outing_system_prompt_chars = gr.Markdown("文字数: ---")
                            outing_system_prompt_reload = gr.Button("🔄", variant="secondary", scale=0, min_width=40)
                            outing_system_prompt_compress = gr.Button("✨ 圧縮", variant="secondary", scale=0)

                    # コアメモリ（永続記憶）
                    with gr.Accordion("🧠 コアメモリ（永続記憶）", open=False):
                        outing_permanent_text = gr.Textbox(
                            label="永続記憶", lines=8, max_lines=20, interactive=True,
                            placeholder="「🔄 読み込む」で読み込まれます"
                        )
                        with gr.Row():
                            outing_permanent_chars = gr.Markdown("文字数: ---")
                            outing_permanent_reload = gr.Button("🔄", variant="secondary", scale=0, min_width=40)
                            outing_permanent_compress = gr.Button("✨ 圧縮", variant="secondary", scale=0)

                    # コアメモリ（日記要約）
                    with gr.Accordion("📔 コアメモリ（日記要約）", open=False):
                        outing_diary_text = gr.Textbox(
                            label="日記要約", lines=8, max_lines=20, interactive=True,
                            placeholder="「🔄 読み込む」で読み込まれます"
                        )
                        with gr.Row():
                            outing_diary_chars = gr.Markdown("文字数: ---")
                            outing_diary_reload = gr.Button("🔄", variant="secondary", scale=0, min_width=40)
                            outing_diary_compress = gr.Button("✨ 圧縮", variant="secondary", scale=0)

                    # エピソード記憶
                    with gr.Accordion("📖 エピソード記憶", open=False):
                        outing_episode_days_slider = gr.Slider(
                            minimum=0, maximum=90, value=7, step=1,
                            label="過去N日分", info="0で無効 (最大90日)"
                        )
                        outing_episodic_text = gr.Textbox(
                            label="エピソード記憶", lines=8, max_lines=20, interactive=True,
                            placeholder="「🔄 読み込む」で読み込まれます"
                        )
                        with gr.Row():
                            outing_episodic_chars = gr.Markdown("文字数: ---")
                            outing_episodic_reload = gr.Button("🔄", variant="secondary", scale=0, min_width=40)
                            outing_episodic_compress = gr.Button("✨ 圧縮", variant="secondary", scale=0)

                    # 会話ログ
                    with gr.Accordion("💬 会話ログ", open=False):
                        with gr.Row():
                            outing_log_mode = gr.Radio(
                                choices=["最新N件", "本日分（高度）"],
                                value="最新N件",
                                label="構成モード",
                                scale=1
                            )
                            outing_log_count_slider = gr.Slider(
                                minimum=5, maximum=100, value=20, step=5,
                                label="取得件数", scale=1, visible=True
                            )
                            with gr.Column(visible=False) as outing_log_today_options:
                                outing_auto_summary_checkbox = gr.Checkbox(
                                    label="自動要約を有効化",
                                    value=False
                                )
                                outing_log_summary_threshold = gr.Slider(
                                    minimum=5000, maximum=100000, value=12000, step=1000,
                                    label="要約閾値",
                                    info="この文字数を超えると前半を要約します"
                                )
                        with gr.Row():
                            outing_logs_include_timestamp = gr.Checkbox(label="タイムスタンプを含む", value=False, scale=1)
                            outing_logs_include_model = gr.Checkbox(label="モデル名を含む", value=False, scale=1)
                            outing_logs_wrap_tags = gr.Checkbox(label="過去ログをタグで囲む（帰宅時の重複除去用）", value=True, scale=1)
                        outing_logs_text = gr.Textbox(
                            label="会話ログ", lines=8, max_lines=20, interactive=True,
                            placeholder="「🔄 読み込む」で読み込まれます"
                        )
                        with gr.Row():
                            outing_logs_chars = gr.Markdown("文字数: ---")
                            outing_logs_reload = gr.Button("🔄", variant="secondary", scale=0, min_width=40)
                            outing_logs_compress = gr.Button("✨ 圧縮", variant="secondary", scale=0)

                    # --- エクスポートプレビュー・実行 ---
                    gr.Markdown("---")
                    gr.Markdown("### 📝 エクスポートプレビュー")
                    with gr.Row():
                        outing_system_prompt_enabled = gr.Checkbox(label="システムプロンプト", value=True, scale=1)
                        outing_permanent_enabled = gr.Checkbox(label="永続記憶", value=True, scale=1)
                        outing_diary_enabled = gr.Checkbox(label="日記要約", value=True, scale=1)
                        outing_episodic_enabled = gr.Checkbox(label="エピソード記憶", value=True, scale=1)
                        outing_logs_enabled = gr.Checkbox(label="会話ログ", value=True, scale=1)

                    outing_preview_text = gr.Textbox(
                        label="エクスポート内容の最終確認・編集",
                        lines=15, max_lines=30, interactive=True,
                        placeholder="各セクションを読み込むとここに結合された内容が表示されます",
                        elem_id="outing_preview_area"
                    )

                    with gr.Row():
                        outing_copy_button = gr.Button("📋 文面をコピー", variant="primary", scale=2)
                        outing_export_button = gr.Button("📤 ファイルに保存", variant="secondary", scale=1)
                        outing_open_folder_button = gr.Button("📂 フォルダを開く", variant="secondary", scale=1)
                    outing_download_file = gr.File(label="ダウンロード", visible=False, elem_id="outing_download_file")

                with gr.Column(
                    visible=False,
                    elem_id="outing_import_panel",
                    elem_classes=["outing-mode-panel"],
                ) as outing_import_group:
                    gr.Markdown(
                        "## 外部AIから帰宅\n"
                        "外部AIで増えた会話を確認し、現在のルームへ追記します。"
                    )

                    # ファイル取り込み
                    with gr.Accordion("📂 ファイルから取り込み", open=False):
                        with gr.Column(elem_classes=["outing-accordion-content"]):
                            gr.Markdown(
                                "ChatGPT・Claudeなどの会話を **MD/TXT** に整え、"
                                "発言の先頭を `[user]` と `[AI]` にして読み込みます。"
                                "公式サービスのJSON書き出しを直接読む機能ではありません。"
                            )
                            outing_import_file = gr.File(label="ログファイルをアップロード（MD/TXT）", file_types=[".md", ".txt"])
                            with gr.Accordion("発言ヘッダーなどの詳細設定", open=False):
                                outing_import_source = gr.Textbox(
                                    label="お出かけ先の名称",
                                    value="外部チャットアプリ",
                                    placeholder="例: Gemini, ChatGPT, Claude",
                                )
                                outing_import_user_header = gr.Textbox(label="ユーザーの発言ヘッダー", value="[user]", placeholder="例: [user]")
                                outing_import_agent_header = gr.Textbox(label="AIの発言ヘッダー", value="[AI]", placeholder="例: [AI]")

                            with gr.Row():
                                outing_import_include_marker = gr.Checkbox(label="システムマーカー（開始・終了アナウンス）を含める", value=True)

                            with gr.Row():
                                outing_import_load_button = gr.Button("1. ファイルを読み込んでプレビュー", variant="secondary")

                            outing_import_preview_text = gr.Textbox(
                                label="インポート内容のプレビュー（ここで編集・調整できます）",
                                lines=10, max_lines=25,
                                placeholder="ファイルを読み込むとここに内容が表示されます",
                                interactive=True,
                                visible=False
                            )

                            outing_import_execute_button = gr.Button("2. ログを履歴に統合して帰宅する", variant="primary", visible=False)

                    # URL取り込み (Gemini)
                    with gr.Accordion("♊ Gemini共有URLから取り込み", open=False):
                        with gr.Column(elem_classes=["outing-accordion-content"]):
                            gr.Markdown("Geminiの公開共有URLは、そのまま読み込んで内容を確認できます。")
                            gemini_import_url = gr.Textbox(label="共有URL", placeholder="https://gemini.google.com/share/...", lines=1)
                            with gr.Row():
                                gemini_import_include_marker = gr.Checkbox(label="システムマーカーを含める", value=True)
                            gemini_import_load_button = gr.Button("1. URLの内容を読み込んでプレビュー", variant="secondary")
                            gemini_import_status = gr.Markdown("")

                    outing_import_status = gr.Markdown("ステータス: 待機中")

            with gr.TabItem("Roblox", id="external_roblox", key="external_tab_roblox", visible=False):
                gr.Markdown("## Roblox")
                with gr.Accordion("クイックスタートガイド", open=False):
                    roblox_guide_display = gr.Markdown(value=ui_handlers.load_roblox_guide())
                with gr.Row():
                    roblox_api_key_input = gr.Textbox(label="Open Cloud API Key", type="password", interactive=True, scale=2)
                    roblox_universe_id_input = gr.Textbox(label="Universe ID", interactive=True, scale=1)
                with gr.Row():
                    roblox_topic_input = gr.Textbox(label="MessagingService Topic", value="NexusArkCommands", interactive=True)
                    roblox_filtering_enabled_checkbox = gr.Checkbox(label="チャットフィルタリング", value=True, interactive=True)
                with gr.Row():
                    roblox_webhook_enabled_checkbox = gr.Checkbox(label="Webhookを有効化", value=True, interactive=True)
                    roblox_activation_mode_radio = gr.Radio(
                        choices=[("自動", "auto"), ("有効", "enabled"), ("無効", "disabled")],
                        value="auto",
                        label="起動モード",
                        interactive=True,
                    )
                roblox_webhook_domain_input = gr.Textbox(label="Webhook公開URL / Cloudflare Tunnel URL", interactive=True)
                with gr.Row():
                    save_cloudflare_url_button = gr.Button("URLだけ保存", variant="secondary")
                    save_roblox_settings_button = gr.Button("Roblox設定を保存", variant="primary")
                    test_roblox_connection_button = gr.Button("接続テスト", variant="secondary")
                roblox_webhook_secret_input = gr.Textbox(label="Webhook Secret", type="password", interactive=False)
                with gr.Row():
                    roblox_webhook_regenerate_button = gr.Button("Webhook Secretを再生成", variant="secondary")
                    roblox_webhook_refresh_logs_button = gr.Button("Webhookログを更新", variant="secondary")
                roblox_test_result_output = gr.Textbox(label="接続テスト結果", lines=4, interactive=False)
                roblox_webhook_logs_display = gr.Textbox(label="Webhookログ", lines=8, interactive=False)

    return {
        "twitter_selected_draft_id_state": twitter_selected_draft_id_state,
        "twitter_reply_url_state": twitter_reply_url_state,
        "twitter_reply_id_state": twitter_reply_id_state,
        "twitter_refresh_pending_button": twitter_refresh_pending_button,
        "twitter_load_selected_draft_button": twitter_load_selected_draft_button,
        "twitter_pending_df": twitter_pending_df,
        "twitter_draft_warnings": twitter_draft_warnings,
        "twitter_reply_preview": twitter_reply_preview,
        "twitter_draft_editor": twitter_draft_editor,
        "twitter_media_file": twitter_media_file,
        "twitter_media_gallery": twitter_media_gallery,
        "twitter_approve_button": twitter_approve_button,
        "twitter_reject_button": twitter_reject_button,
        "twitter_approval_detail": twitter_approval_detail,
        "twitter_refresh_history_button": twitter_refresh_history_button,
        "twitter_history_retry_button": twitter_history_retry_button,
        "twitter_history_delete_button": twitter_history_delete_button,
        "twitter_history_selected_id_state": twitter_history_selected_id_state,
        "twitter_history_df": twitter_history_df,
        "twitter_history_detail": twitter_history_detail,
        "twitter_load_settings_button": twitter_load_settings_button,
        "twitter_save_button": twitter_save_button,
        "twitter_enabled_checkbox": twitter_enabled_checkbox,
        "twitter_auth_mode_radio": twitter_auth_mode_radio,
        "twitter_browser_auth_group": twitter_browser_auth_group,
        "twitter_session_status": twitter_session_status,
        "twitter_check_session_button": twitter_check_session_button,
        "twitter_login_button": twitter_login_button,
        "twitter_cookie_input": twitter_cookie_input,
        "twitter_cookie_import_button": twitter_cookie_import_button,
        "twitter_api_auth_group": twitter_api_auth_group,
        "twitter_api_key_input": twitter_api_key_input,
        "twitter_api_secret_input": twitter_api_secret_input,
        "twitter_access_token_input": twitter_access_token_input,
        "twitter_access_token_secret_input": twitter_access_token_secret_input,
        "twitter_test_api_button": twitter_test_api_button,
        "twitter_test_result": twitter_test_result,
        "twitter_posting_summary_input": twitter_posting_summary_input,
        "twitter_posting_guidelines_input": twitter_posting_guidelines_input,
        "twitter_auto_post_checkbox": twitter_auto_post_checkbox,
        "twitter_notify_on_approval_checkbox": twitter_notify_on_approval_checkbox,
        "twitter_is_premium_checkbox": twitter_is_premium_checkbox,
        "twitter_privacy_filter_checkbox": twitter_privacy_filter_checkbox,
        "twitter_fetch_thread_checkbox": twitter_fetch_thread_checkbox,
        "twitter_thread_fetch_count_number": twitter_thread_fetch_count_number,
        "twitter_status": twitter_status,
        "discord_bot_enabled_checkbox": discord_bot_enabled_checkbox,
        "discord_bot_token_input": discord_bot_token_input,
        "discord_bot_auth_ids_input": discord_bot_auth_ids_input,
        "discord_bot_allowed_channels_input": discord_bot_allowed_channels_input,
        "discord_bot_default_channel_input": discord_bot_default_channel_input,
        "discord_bot_mention_only_checkbox": discord_bot_mention_only_checkbox,
        "discord_bot_channel_modes_input": discord_bot_channel_modes_input,
        "discord_bot_allow_autonomous_send_checkbox": discord_bot_allow_autonomous_send_checkbox,
        "discord_bot_persona_webhook_input": discord_bot_persona_webhook_input,
        "discord_bot_approval_ids_input": discord_bot_approval_ids_input,
        "discord_bot_voice_input_enabled_checkbox": discord_bot_voice_input_enabled_checkbox,
        "discord_bot_voice_confirm_checkbox": discord_bot_voice_confirm_checkbox,
        "discord_bot_voice_timeout_input": discord_bot_voice_timeout_input,
        "discord_bot_voice_stt_model_input": discord_bot_voice_stt_model_input,
        "discord_bot_load_button": discord_bot_load_button,
        "discord_bot_save_button": discord_bot_save_button,
        "discord_bot_stop_button": discord_bot_stop_button,
        "discord_bot_status": discord_bot_status,
        "line_bot_enabled_checkbox": line_bot_enabled_checkbox,
        "line_channel_access_token_input": line_channel_access_token_input,
        "line_channel_secret_input": line_channel_secret_input,
        "line_authorized_user_ids_input": line_authorized_user_ids_input,
        "line_linked_room_dropdown": line_linked_room_dropdown,
        "line_bot_save_button": line_bot_save_button,
        "line_bot_stop_button": line_bot_stop_button,
        "line_bot_status": line_bot_status,
        "custom_tools_enabled_checkbox": custom_tools_enabled_checkbox,
        "local_plugin_file_dropdown": local_plugin_file_dropdown,
        "local_plugin_refresh_button": local_plugin_refresh_button,
        "local_plugin_new_filename_input": local_plugin_new_filename_input,
        "local_plugin_create_button": local_plugin_create_button,
        "local_plugin_delete_button": local_plugin_delete_button,
        "local_plugin_enabled_checkbox": local_plugin_enabled_checkbox,
        "local_plugin_code_editor": local_plugin_code_editor,
        "local_plugin_save_button": local_plugin_save_button,
        "local_plugin_status": local_plugin_status,
        "mcp_selected_server_state": mcp_selected_server_state,
        "refresh_mcp_servers_button": refresh_mcp_servers_button,
        "edit_mcp_server_button": edit_mcp_server_button,
        "test_mcp_connection_button": test_mcp_connection_button,
        "remove_mcp_server_button": remove_mcp_server_button,
        "mcp_servers_df": mcp_servers_df,
        "mcp_server_name_input": mcp_server_name_input,
        "mcp_server_type_dropdown": mcp_server_type_dropdown,
        "mcp_server_enabled_checkbox": mcp_server_enabled_checkbox,
        "mcp_server_command_input": mcp_server_command_input,
        "mcp_server_args_input": mcp_server_args_input,
        "add_mcp_server_button": add_mcp_server_button,
        "mcp_status": mcp_status,
        "mcp_tools_df": mcp_tools_df,
        "external_api_docs": external_api_docs,
        "external_event_type_dropdown": external_event_type_dropdown,
        "external_event_source_input": external_event_source_input,
        "external_event_notify_checkbox": external_event_notify_checkbox,
        "external_event_importance_dropdown": external_event_importance_dropdown,
        "external_event_data_json": external_event_data_json,
        "external_event_test_button": external_event_test_button,
        "external_event_result": external_event_result,
        "external_open_lite_outing": external_open_lite_outing,
        "external_open_outing_export": external_open_outing_export,
        "external_open_outing_import": external_open_outing_import,
        "lite_daily_shortcut": lite_daily_shortcut,
        "lite_return_shortcut": lite_return_shortcut,
        "lite_management_shortcut": lite_management_shortcut,
        "outing_lite_daily_group": outing_lite_daily_group,
        "lite_outing_back_to_setup": lite_outing_back_to_setup,
        "lite_outing_home_connection_shortcut": lite_outing_home_connection_shortcut,
        "lite_travel_progress": lite_travel_progress,
        "lite_travel_snapshot_state": lite_travel_snapshot_state,
        "lite_travel_standby_snapshot_state": lite_travel_standby_snapshot_state,
        "lite_travel_focus_persona": lite_travel_focus_persona,
        "lite_travel_status": lite_travel_status,
        "lite_travel_refresh_status": lite_travel_refresh_status,
        "lite_travel_refresh_feedback": lite_travel_refresh_feedback,
        "lite_travel_operation_result": lite_travel_operation_result,
        "lite_travel_connection_group": lite_travel_connection_group,
        "lite_travel_connectivity_card": lite_travel_connectivity_card,
        "lite_travel_open_worker_settings": lite_travel_open_worker_settings,
        "lite_travel_pair_button": lite_travel_pair_button,
        "lite_travel_pairing_result": lite_travel_pairing_result,
        "lite_travel_standby_group": lite_travel_standby_group,
        "lite_travel_personas": lite_travel_personas,
        "lite_travel_parallel_personas": lite_travel_parallel_personas,
        "lite_daily_credential_profile_id": lite_daily_credential_profile_id,
        "lite_daily_model_id": lite_daily_model_id,
        "lite_daily_ai_status": lite_daily_ai_status,
        "lite_daily_ai_save": lite_daily_ai_save,
        "lite_travel_snapshot_preset": lite_travel_snapshot_preset,
        "lite_travel_snapshot_preset_status": lite_travel_snapshot_preset_status,
        "lite_travel_include_core_memory": lite_travel_include_core_memory,
        "lite_travel_include_episodic_memory": lite_travel_include_episodic_memory,
        "lite_travel_episodic_memory_days": lite_travel_episodic_memory_days,
        "lite_travel_recent_message_limit": lite_travel_recent_message_limit,
        "lite_travel_prepare_standby": lite_travel_prepare_standby,
        "lite_travel_standby_preview": lite_travel_standby_preview,
        "lite_travel_standby_snapshot_json": lite_travel_standby_snapshot_json,
        "lite_travel_confirm_standby": lite_travel_confirm_standby,
        "lite_travel_standby_status": lite_travel_standby_status,
        "lite_travel_departure_group": lite_travel_departure_group,
        "lite_travel_build_snapshot": lite_travel_build_snapshot,
        "lite_travel_departure_summary": lite_travel_departure_summary,
        "lite_travel_snapshot_json": lite_travel_snapshot_json,
        "lite_travel_start_button": lite_travel_start_button,
        "lite_travel_return_group": lite_travel_return_group,
        "lite_travel_return_preview_button": lite_travel_return_preview_button,
        "lite_travel_return_preview": lite_travel_return_preview,
        "lite_travel_online_return_button": lite_travel_online_return_button,
        "lite_travel_export_button": lite_travel_export_button,
        "lite_travel_bundle_file": lite_travel_bundle_file,
        "lite_travel_import_button": lite_travel_import_button,
        "lite_travel_route_proposals": lite_travel_route_proposals,
        "lite_travel_apply_routes": lite_travel_apply_routes,
        "lite_travel_route_apply_status": lite_travel_route_apply_status,
        "lite_travel_delete_content": lite_travel_delete_content,
        "lite_travel_emergency_reason": lite_travel_emergency_reason,
        "lite_travel_emergency_button": lite_travel_emergency_button,
        "outing_lite_setup_group": outing_lite_setup_group,
        "lite_start_connected_button": lite_start_connected_button,
        "lite_start_independent_button": lite_start_independent_button,
        "open_lite_cloud_quick_guide_btn": open_lite_cloud_quick_guide_btn,
        "lite_connected_setup_accordion": lite_connected_setup_accordion,
        "external_api_enabled_checkbox": external_api_enabled_checkbox,
        "external_api_require_auth_checkbox": external_api_require_auth_checkbox,
        "external_api_auth_token_input": external_api_auth_token_input,
        "external_api_token_generate_button": external_api_token_generate_button,
        "external_api_token_show_button": external_api_token_show_button,
        "external_api_token_copy_output": external_api_token_copy_output,
        "external_api_host_input": external_api_host_input,
        "external_api_port_input": external_api_port_input,
        "external_api_auto_tailscale_checkbox": external_api_auto_tailscale_checkbox,
        "external_api_save_button": external_api_save_button,
        "external_tailscale_button": external_tailscale_button,
        "external_api_refresh_button": external_api_refresh_button,
        "external_api_status": external_api_status,
        "external_lite_connection_help": external_lite_connection_help,
        "external_lite_qr_image": external_lite_qr_image,
        "lite_independent_setup_accordion": lite_independent_setup_accordion,
        "lite_cloud_setup_state": lite_cloud_setup_state,
        "lite_runtime_status": lite_runtime_status,
        "lite_runtime_status_button": lite_runtime_status_button,
        "lite_runtime_details": lite_runtime_details,
        "lite_runtime_repair_group": lite_runtime_repair_group,
        "lite_runtime_repair_check_button": lite_runtime_repair_check_button,
        "lite_runtime_repair_result": lite_runtime_repair_result,
        "lite_runtime_repair_apply_button": lite_runtime_repair_apply_button,
        "lite_cloud_setup_login_confirm": lite_cloud_setup_login_confirm,
        "lite_cloud_setup_login_hint": lite_cloud_setup_login_hint,
        "lite_cloud_setup_login_button": lite_cloud_setup_login_button,
        "lite_cloud_setup_login_status": lite_cloud_setup_login_status,
        "lite_cloud_setup_summary": lite_cloud_setup_summary,
        "lite_cloud_setup_check_group": lite_cloud_setup_check_group,
        "lite_cloud_setup_check_button": lite_cloud_setup_check_button,
        "lite_cloud_setup_account_group": lite_cloud_setup_account_group,
        "lite_cloud_setup_account": lite_cloud_setup_account,
        "lite_cloud_setup_confirm_account_button": lite_cloud_setup_confirm_account_button,
        "lite_cloud_setup_manual_account_group": lite_cloud_setup_manual_account_group,
        "lite_cloud_setup_manual_account_name": lite_cloud_setup_manual_account_name,
        "lite_cloud_setup_manual_account_id": lite_cloud_setup_manual_account_id,
        "lite_cloud_setup_manual_account_confirm": lite_cloud_setup_manual_account_confirm,
        "lite_cloud_setup_manual_account_button": lite_cloud_setup_manual_account_button,
        "lite_cloud_setup_mode_group": lite_cloud_setup_mode_group,
        "lite_cloud_setup_new_button": lite_cloud_setup_new_button,
        "lite_cloud_setup_import_button": lite_cloud_setup_import_button,
        "lite_cloud_setup_plan_group": lite_cloud_setup_plan_group,
        "lite_cloud_setup_plan_summary": lite_cloud_setup_plan_summary,
        "lite_cloud_setup_worker_url": lite_cloud_setup_worker_url,
        "lite_cloud_setup_prepare_confirm": lite_cloud_setup_prepare_confirm,
        "lite_cloud_setup_prepare_button": lite_cloud_setup_prepare_button,
        "lite_cloud_setup_publish_group": lite_cloud_setup_publish_group,
        "lite_cloud_setup_publish_summary": lite_cloud_setup_publish_summary,
        "lite_cloud_setup_publish_confirm": lite_cloud_setup_publish_confirm,
        "lite_cloud_setup_publish_button": lite_cloud_setup_publish_button,
        "lite_cloud_setup_details": lite_cloud_setup_details,
        "lite_travel_secret_provider": lite_travel_secret_provider,
        "lite_travel_local_key_reference": lite_travel_local_key_reference,
        "lite_travel_secret_registration_target": lite_travel_secret_registration_target,
        "lite_travel_local_key_status": lite_travel_local_key_status,
        "lite_travel_secret_binding": lite_travel_secret_binding,
        "lite_travel_secret_profile_id": lite_travel_secret_profile_id,
        "lite_travel_secret_display_name": lite_travel_secret_display_name,
        "lite_travel_secret_confirm": lite_travel_secret_confirm,
        "lite_travel_secret_register_button": lite_travel_secret_register_button,
        "lite_travel_secret_status": lite_travel_secret_status,
        "lite_travel_profile_label_confirm": lite_travel_profile_label_confirm,
        "lite_travel_profile_label_button": lite_travel_profile_label_button,
        "lite_travel_worker_url": lite_travel_worker_url,
        "lite_travel_owner_token": lite_travel_owner_token,
        "lite_travel_signing_key": lite_travel_signing_key,
        "lite_travel_wrangler_config_path": lite_travel_wrangler_config_path,
        "lite_travel_credential_profile_id": lite_travel_credential_profile_id,
        "lite_travel_model_id": lite_travel_model_id,
        "lite_travel_model_fetch_profile": lite_travel_model_fetch_profile,
        "lite_travel_model_fetch_stage": lite_travel_model_fetch_stage,
        "lite_travel_refresh_models_button": lite_travel_refresh_models_button,
        "lite_travel_ai_connection_status": lite_travel_ai_connection_status,
        "lite_travel_use_custom_model": lite_travel_use_custom_model,
        "lite_travel_custom_model_id": lite_travel_custom_model_id,
        "lite_travel_retention_days": lite_travel_retention_days,
        "lite_travel_daily_budget": lite_travel_daily_budget,
        "lite_travel_session_budget": lite_travel_session_budget,
        "lite_travel_budget_warning_ratio": lite_travel_budget_warning_ratio,
        "lite_travel_max_output_tokens": lite_travel_max_output_tokens,
        "lite_travel_budget_timezone": lite_travel_budget_timezone,
        "lite_travel_cache_policy": lite_travel_cache_policy,
        "lite_travel_allow_unknown_price": lite_travel_allow_unknown_price,
        "lite_travel_settings_save": lite_travel_settings_save,
        "lite_travel_settings_status": lite_travel_settings_status,
        "lite_phase5_diagnostics_button": lite_phase5_diagnostics_button,
        "lite_phase5_diagnostic_export_button": lite_phase5_diagnostic_export_button,
        "lite_phase5_diagnostics_status": lite_phase5_diagnostics_status,
        "lite_phase5_devices_button": lite_phase5_devices_button,
        "lite_phase5_revoke_all_confirm": lite_phase5_revoke_all_confirm,
        "lite_phase5_revoke_all_button": lite_phase5_revoke_all_button,
        "lite_phase5_devices_status": lite_phase5_devices_status,
        "lite_phase5_device_id": lite_phase5_device_id,
        "lite_phase5_revoke_device_confirm": lite_phase5_revoke_device_confirm,
        "lite_phase5_revoke_device_button": lite_phase5_revoke_device_button,
        "lite_phase5_retention_preview_button": lite_phase5_retention_preview_button,
        "lite_phase5_retention_run_button": lite_phase5_retention_run_button,
        "lite_phase5_retention_status": lite_phase5_retention_status,
        "lite_independent_connectivity_accordion": lite_independent_connectivity_accordion,
        "lite_connectivity_flow": lite_connectivity_flow,
        "lite_connectivity_refresh_button": lite_connectivity_refresh_button,
        "lite_connectivity_card": lite_connectivity_card,
        "lite_worker_update_guide": lite_worker_update_guide,
        "lite_phase5_database_name": lite_phase5_database_name,
        "lite_phase5_plan_button": lite_phase5_plan_button,
        "lite_phase5_operation": lite_phase5_operation,
        "lite_phase5_update_confirm": lite_phase5_update_confirm,
        "lite_phase5_run_button": lite_phase5_run_button,
        "lite_phase5_update_status": lite_phase5_update_status,
        "lite_connectivity_retention_group": lite_connectivity_retention_group,
        "lite_connectivity_retention_prompt": lite_connectivity_retention_prompt,
        "lite_connectivity_retention_delete_button": lite_connectivity_retention_delete_button,
        "lite_connectivity_retention_dismiss_button": lite_connectivity_retention_dismiss_button,
        "lite_pairing_code_ttl_minutes": lite_pairing_code_ttl_minutes,
        "lite_connectivity_pair_button": lite_connectivity_pair_button,
        "lite_connectivity_prepare_button": lite_connectivity_prepare_button,
        "lite_connectivity_action_status": lite_connectivity_action_status,
        "lite_connectivity_pairing_handoff": lite_connectivity_pairing_handoff,
        "lite_connectivity_open_travel_button": lite_connectivity_open_travel_button,
        "external_api_security_diagnostics": external_api_security_diagnostics,
        "outing_export_group": outing_export_group,
        "outing_load_button": outing_load_button,
        "outing_total_char_count": outing_total_char_count,
        "outing_system_prompt_text": outing_system_prompt_text,
        "outing_system_prompt_chars": outing_system_prompt_chars,
        "outing_system_prompt_reload": outing_system_prompt_reload,
        "outing_system_prompt_compress": outing_system_prompt_compress,
        "outing_permanent_text": outing_permanent_text,
        "outing_permanent_chars": outing_permanent_chars,
        "outing_permanent_reload": outing_permanent_reload,
        "outing_permanent_compress": outing_permanent_compress,
        "outing_diary_text": outing_diary_text,
        "outing_diary_chars": outing_diary_chars,
        "outing_diary_reload": outing_diary_reload,
        "outing_diary_compress": outing_diary_compress,
        "outing_episode_days_slider": outing_episode_days_slider,
        "outing_episodic_text": outing_episodic_text,
        "outing_episodic_chars": outing_episodic_chars,
        "outing_episodic_reload": outing_episodic_reload,
        "outing_episodic_compress": outing_episodic_compress,
        "outing_log_mode": outing_log_mode,
        "outing_log_count_slider": outing_log_count_slider,
        "outing_log_today_options": outing_log_today_options,
        "outing_auto_summary_checkbox": outing_auto_summary_checkbox,
        "outing_log_summary_threshold": outing_log_summary_threshold,
        "outing_logs_include_timestamp": outing_logs_include_timestamp,
        "outing_logs_include_model": outing_logs_include_model,
        "outing_logs_wrap_tags": outing_logs_wrap_tags,
        "outing_logs_text": outing_logs_text,
        "outing_logs_chars": outing_logs_chars,
        "outing_logs_reload": outing_logs_reload,
        "outing_logs_compress": outing_logs_compress,
        "outing_system_prompt_enabled": outing_system_prompt_enabled,
        "outing_permanent_enabled": outing_permanent_enabled,
        "outing_diary_enabled": outing_diary_enabled,
        "outing_episodic_enabled": outing_episodic_enabled,
        "outing_logs_enabled": outing_logs_enabled,
        "outing_preview_text": outing_preview_text,
        "outing_copy_button": outing_copy_button,
        "outing_export_button": outing_export_button,
        "outing_open_folder_button": outing_open_folder_button,
        "outing_download_file": outing_download_file,
        "outing_import_group": outing_import_group,
        "outing_import_file": outing_import_file,
        "outing_import_source": outing_import_source,
        "outing_import_user_header": outing_import_user_header,
        "outing_import_agent_header": outing_import_agent_header,
        "outing_import_include_marker": outing_import_include_marker,
        "outing_import_load_button": outing_import_load_button,
        "outing_import_preview_text": outing_import_preview_text,
        "outing_import_execute_button": outing_import_execute_button,
        "gemini_import_url": gemini_import_url,
        "gemini_import_include_marker": gemini_import_include_marker,
        "gemini_import_load_button": gemini_import_load_button,
        "gemini_import_status": gemini_import_status,
        "outing_import_status": outing_import_status,
        "roblox_api_key_input": roblox_api_key_input,
        "roblox_universe_id_input": roblox_universe_id_input,
        "roblox_topic_input": roblox_topic_input,
        "roblox_filtering_enabled_checkbox": roblox_filtering_enabled_checkbox,
        "roblox_webhook_enabled_checkbox": roblox_webhook_enabled_checkbox,
        "roblox_activation_mode_radio": roblox_activation_mode_radio,
        "roblox_webhook_domain_input": roblox_webhook_domain_input,
        "save_cloudflare_url_button": save_cloudflare_url_button,
        "save_roblox_settings_button": save_roblox_settings_button,
        "test_roblox_connection_button": test_roblox_connection_button,
        "roblox_webhook_secret_input": roblox_webhook_secret_input,
        "roblox_webhook_regenerate_button": roblox_webhook_regenerate_button,
        "roblox_webhook_refresh_logs_button": roblox_webhook_refresh_logs_button,
        "roblox_test_result_output": roblox_test_result_output,
        "roblox_webhook_logs_display": roblox_webhook_logs_display,
    }
