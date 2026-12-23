"""アトリエと委任の設定のレイアウト。"""

import gradio as gr
import pandas as pd

import config_manager
import ui_handlers


def build_atelier_delegation_tab(effective_initial_room, _get_internal_initial_choices) -> dict:
    """アトリエと委任の設定を構築し、本体の配線で使う部品を返す。"""
    gr.Markdown(
        "ペルソナの作品づくりと、時間のかかる作業を別のエージェントへ任せる機能を設定します。"
    )
    _initial_atelier_setup_ready = ui_handlers._atelier_delegation_readiness_state(effective_initial_room).get("ready", False)
    atelier_delegation_readiness = gr.HTML(
        ui_handlers.build_atelier_delegation_readiness(effective_initial_room),
        container=False,
    )
    with gr.Row():
        prepare_atelier_delegation_button = gr.Button(
            "おすすめ設定で準備する",
            variant="primary",
            visible=not _initial_atelier_setup_ready,
        )
        refresh_atelier_delegation_readiness_button = gr.Button("準備状況を更新", variant="secondary")
    atelier_delegation_setup_status = gr.Markdown("")
    with gr.Accordion("🎨 ペルソナのアトリエ（このルームの作業部屋）", open=False):
        _atelier_serve_settings = config_manager.CONFIG_GLOBAL.get("atelier_serve_settings", {}) or {}
        _initial_atelier_root = ui_handlers._atelier_workspace_root(effective_initial_room)
        _initial_atelier_file_root = _initial_atelier_root or ui_handlers._atelier_empty_placeholder_root()
        atelier_file_intro = gr.Markdown(ui_handlers.build_atelier_file_intro(effective_initial_room))

        with gr.Accordion("🛠 アトリエでできることの範囲（サブエージェントの権限）", open=False):
            gr.Markdown(
                "まず最初に、委任でアトリエ内を作業するエージェントに、どこまで許すかを決めます（このルーム）。\n"
                "- **読み取り**: アトリエ内を読むだけ。\n"
                "- **読み書き**: アトリエ内のファイルの読み書き・作成まで。通常のPWA制作にはこれがおすすめです。\n"
                "- **高度な操作（コマンド実行）**: 開発用の命令をPC上で実行できます（Bash）。\n\n"
                "⚠️ 高度な操作では、ペルソナがPC上でコマンドを実行できます。簡易ガードはありますが完全な封じ込めではありません。内容を理解し、信頼できる場合だけ選んでください。"
            )
            with gr.Row():
                room_persona_workspace_permission_tier_dropdown = gr.Dropdown(
                    choices=[
                        ("読み取り（Read/Glob/Grep）", "read"),
                        ("読み書き（Edit/Writeはアトリエ内のみ）", "write"),
                        ("高度な操作（コマンド実行・信頼できる場合のみ）", "full"),
                    ],
                    value="write",
                    label="アトリエ権限ティア",
                    interactive=True,
                )
                save_room_persona_workspace_settings_button = gr.Button("アトリエ権限を保存", variant="secondary")
            room_persona_workspace_status = gr.Markdown("アトリエ権限: 未保存")
            room_persona_workspace_enabled_state = gr.State(True)

        gr.Markdown(
            "下の「🔄 読み込む」を押すと、今のルームのアトリエ（作品・Webアプリ・ファイル）を表示します。"
            "ルームを切り替えたら押し直してください。"
        )
        with gr.Row():
            refresh_atelier_assets_button = gr.Button("🔄 読み込む", variant="secondary", size="sm")
            atelier_asset_status = gr.Markdown("「🔄 読み込む」を押すと表示されます。")

        with gr.Accordion("📖 作品を見る・受け取る（編纂・贈り物）", open=False):
            gr.Markdown(
                "ペルソナがアトリエに作った作品を確認します。鍵付きの作品は存在だけ表示し、中身は表示しません。\n"
                "「現行」は今ある作品、「屋根裏部屋」はしまった（アーカイブした）作品です。"
            )
            with gr.Row():
                atelier_view_state_radio = gr.Radio(
                    choices=[("現行", "active"), ("屋根裏部屋", "archived")],
                    value="active",
                    label="表示",
                    interactive=True,
                )
                refresh_atelier_button = gr.Button("🔄 最新の状態に更新", variant="secondary", size="sm")
                delete_archived_atelier_button = gr.Button("屋根裏部屋から削除", variant="stop", size="sm")
            atelier_status = gr.Markdown("アトリエ: 未読み込み")
            atelier_works_df = gr.Dataframe(
                headers=ui_handlers.ATELIER_WORK_COLUMNS,
                value=pd.DataFrame(columns=ui_handlers.ATELIER_WORK_COLUMNS),
                label="アトリエ作品一覧",
                interactive=False,
                wrap=True,
            )
            atelier_work_dropdown = gr.Dropdown(
                choices=[],
                label="選択作品",
                interactive=True,
                allow_custom_value=True,
            )
            atelier_work_detail_textbox = gr.Textbox(
                label="選択作品",
                value="「最新の状態に更新」を押すと、作品一覧を確認できます。鍵付きの作品の中身は表示されません。",
                lines=14,
                max_lines=32,
                interactive=False,
            )

        with gr.Accordion("📂 ファイルを取り出す（保存・確認用）", open=False):
            gr.Markdown(
                "アトリエ内のファイルを手元にダウンロードします。"
                "アプリを“使う”だけなら、下の「📱 Webアプリを使う」から開けます（取り出しは不要です）。"
            )
            atelier_file_explorer = gr.FileExplorer(
                glob="**/*",
                root_dir=str(_initial_atelier_file_root),
                label="workspace ファイル",
                file_count="single",
                interactive=True,
                height=260,
            )
            atelier_download_button = gr.DownloadButton(
                "選択ファイルを取り出す",
                value=None,
                variant="secondary",
                interactive=False,
            )

        with gr.Accordion("📱 Webアプリを使う（スマホ・PCで開く）", open=False):
            gr.Markdown(
                "ペルソナが作ったWebアプリ/PWAを、スマホやPCで開いて使えます。"
                "下の一覧からアプリを選ぶと、開くためのURLとQRコードが表示されます。\n"
                "アプリの配信設定・データを渡す許可・アイコンは、下の「⚙️ 配信と接続情報」「🔑 アプリの権限」「🖼 アプリのアイコン」で行います。"
            )
            atelier_app_open_guide = gr.Markdown(
                ui_handlers.build_atelier_app_open_guide(effective_initial_room, "")
            )
            enable_atelier_serve_for_apps_button = gr.Button("アプリ配信を有効にする", variant="primary")
            atelier_apps_df = gr.Dataframe(
                headers=ui_handlers.ATELIER_APP_COLUMNS,
                value=pd.DataFrame(columns=ui_handlers.ATELIER_APP_COLUMNS),
                label="Webアプリ一覧",
                interactive=False,
                wrap=True,
            )
            atelier_app_dropdown = gr.Dropdown(
                choices=[],
                label="選択アプリ",
                interactive=True,
                allow_custom_value=True,
            )
            with gr.Row():
                atelier_app_detail = gr.Markdown("成果物を更新すると、WebアプリのURLを確認できます。")
                atelier_app_qr_image = gr.HTML(
                    ui_handlers._atelier_app_qr_html(effective_initial_room, "")
                )

        with gr.Accordion("⚙️ 配信と接続情報（PC・スマホで開く・HTTPS・API連携）", open=False):
            gr.Markdown(
                "WebアプリをスマホやPCから開くための設定です。最初は配信が無効です。"
                "まず「アトリエ配信を有効化」をONにして保存してください。外出先やHTTPSで開く場合だけ、ほかの項目も調整します。"
            )
            with gr.Row():
                atelier_serve_enabled_checkbox = gr.Checkbox(
                    label="アトリエ配信を有効化",
                    value=bool(_atelier_serve_settings.get("enabled", False)),
                    interactive=True,
                    scale=1,
                )
                atelier_serve_host_input = gr.Textbox(
                    label="Host",
                    value=_atelier_serve_settings.get("host", "0.0.0.0"),
                    interactive=True,
                    scale=2,
                )
                atelier_serve_port_input = gr.Number(
                    label="Port",
                    value=int(_atelier_serve_settings.get("port", 8765) or 8765),
                    precision=0,
                    interactive=True,
                    scale=1,
                )
                atelier_serve_https_port_input = gr.Number(
                    label="Tailscale HTTPS Port",
                    value=int(_atelier_serve_settings.get("tailscale_https_port", 8443) or 8443),
                    precision=0,
                    interactive=True,
                    scale=1,
                )
            with gr.Row():
                atelier_serve_auto_tailscale_checkbox = gr.Checkbox(
                    label="起動時にTailscale HTTPSを自動設定",
                    value=bool(_atelier_serve_settings.get("auto_start_tailscale_serve", False)),
                    interactive=True,
                    scale=2,
                )
                atelier_api_enabled_checkbox = gr.Checkbox(
                    label="アトリエアプリにAPIを渡す",
                    value=bool(_atelier_serve_settings.get("api_integration_enabled", False)),
                    interactive=True,
                    scale=2,
                )
                atelier_serve_save_button = gr.Button("配信設定を保存", variant="primary", scale=1)
                atelier_serve_tailscale_button = gr.Button("Tailscale HTTPS設定を実行", variant="secondary", scale=1)
            _atelier_room_api_settings = ui_handlers._room_atelier_app_api_settings(effective_initial_room)
            with gr.Row():
                room_atelier_https_only_checkbox = gr.Checkbox(
                    label="アプリ配信をHTTPS(Tailscale)経由のみに制限",
                    value=bool(_atelier_room_api_settings.get("https_only", False)),
                    interactive=True,
                    scale=2,
                )
            atelier_serve_connection_help = gr.Markdown(
                value=ui_handlers.build_atelier_serve_connection_help(effective_initial_room)
            )
        with gr.Accordion("🔑 アプリの権限（アプリにこのルームのデータを渡す許可）", open=False):
            atelier_app_pending_selection_state = gr.State({})
            atelier_app_active_grant_selection_state = gr.State({})
            with gr.Row():
                refresh_atelier_app_pending_button = gr.Button("🔄 保留リクエスト一覧を更新", variant="secondary", size="sm")
                refresh_atelier_app_active_button = gr.Button("🔄 有効な許可一覧を更新", variant="secondary", size="sm")
            atelier_app_grants_status = gr.Markdown("アトリエアプリ権限: 未読み込み")
            atelier_app_pending_grants_df = gr.Dataframe(
                headers=ui_handlers.ATELIER_APP_PENDING_COLUMNS,
                value=pd.DataFrame(columns=ui_handlers.ATELIER_APP_PENDING_COLUMNS),
                label="保留リクエスト",
                interactive=False,
                wrap=True,
                row_count=(4, "dynamic"),
            )
            atelier_app_grant_warning = gr.Markdown("")
            atelier_app_write_confirm_checkbox = gr.Checkbox(
                label="write系権限の内容と影響を確認した",
                value=False,
                interactive=True,
            )
            atelier_app_outward_confirm_checkbox = gr.Checkbox(
                label="⚠️ 外部への発信（Twitter投稿など）を許可することを理解した",
                value=False,
                interactive=True,
            )
            with gr.Row():
                grant_atelier_app_scope_button = gr.Button("選択リクエストを許可", variant="primary", size="sm")
                deny_atelier_app_scope_button = gr.Button("選択リクエストを拒否", variant="secondary", size="sm")
            atelier_app_active_grants_df = gr.Dataframe(
                headers=ui_handlers.ATELIER_APP_ACTIVE_GRANT_COLUMNS,
                value=pd.DataFrame(columns=ui_handlers.ATELIER_APP_ACTIVE_GRANT_COLUMNS),
                label="有効な許可",
                interactive=False,
                wrap=True,
                row_count=(4, "dynamic"),
            )
            revoke_atelier_app_scope_button = gr.Button("選択許可を失効", variant="stop", size="sm")
        with gr.Accordion("🖼 アプリのアイコン", open=False):
            gr.Markdown(
                "##### このアプリのアイコン\n"
                "- 推奨: **512×512 の正方形 PNG**（JPG等も可・透過PNGも可）。\n"
                "- **通常アイコン**: タブ/お気に入り/ホーム画面の通常表示用。形は自動で正方形に整えます。\n"
                "- **枠いっぱい用(maskable)**: Android等が円・角丸に切り抜く際に枠いっぱいに見せる用。中央80%に主役・背景を端まで敷いた画像を。空欄なら通常アイコンから自動作成します。\n"
                "- 反映にはスマホ側で一度ホーム画面から削除→再追加が必要です。"
            )
            with gr.Row():
                atelier_app_icon_normal_upload = gr.Image(
                    type="filepath",
                    sources=["upload"],
                    label="通常アイコン",
                    height=160,
                    interactive=True,
                )
                atelier_app_icon_maskable_upload = gr.Image(
                    type="filepath",
                    sources=["upload"],
                    label="枠いっぱい用 / maskable（任意）",
                    height=160,
                    interactive=True,
                )
            atelier_app_icon_save_button = gr.Button("選択アプリのアイコンに設定", variant="secondary", size="sm")
            atelier_app_icon_status = gr.Markdown("")

    with gr.Accordion("📁 プロジェクトフォルダ（ペルソナが読む・作業する外部フォルダ）", open=False):
        gr.Markdown(
            "ペルソナが読んだり作業したりできる、アトリエの外のフォルダを設定します"
            "（一覧の取得やファイルの読み取りに使われます）。"
        )
        room_project_root_input = gr.Textbox(
            label="プロジェクトルートの絶対パス",
            placeholder="例: /home/user/my_project",
            info="空の場合は Nexus Ark の実行ディレクトリが使用されます。",
            interactive=True
        )
        with gr.Row():
            room_project_exclude_dirs_input = gr.Textbox(
                label="除外ディレクトリ (カンマ区切り)",
                placeholder=".git, venv, __pycache__",
                interactive=True
            )
            room_project_exclude_files_input = gr.Textbox(
                label="除外ファイル (カンマ区切り)",
                placeholder="*.pyc, .env, config.json",
                interactive=True
            )
        gr.Markdown("💡 設定はルームごとに保存されます。")

    with gr.Accordion("🤝 委任（このルーム・作業エージェントに任せる／アトリエ・プロジェクト共通）", open=False):
        gr.Markdown(
            "🔸 ここは**このルームだけ**の委任設定です（全ルーム共通は下の『⚙️ 委任の全ルーム共通設定』）。\n\n"
            "ペルソナが、時間のかかる作業を**作業エージェント（サブエージェント）に任せる**機能です。**アトリエ・プロジェクト共通**の設定です。\n"
            "- **「委任を有効にする」は両方の大元スイッチ**: アトリエ・プロジェクトどちらの委任も、これがONで初めて動きます（高度なコマンド操作まで任せたい時もONにします）。\n"
            "- **直接読むのは別機能**: ペルソナがプロジェクトフォルダを `list_project_files` / `read_project_file` で直接読むのは、独自UIの「プロジェクトの読み取り」で場面ごとに許可できます。\n"
            "- **2つの権限の範囲**: 「アトリエでできること」（🎨ペルソナのアトリエ → 🛠の項）＝アトリエ内の作業エージェント ／ 「プロジェクトでできること」（下の権限ティア）＝プロジェクトフォルダの作業エージェント。\n"
            "- **例「アトリエではコマンド実行まで・プロジェクトは読むだけ」**: 委任を有効に**ON** ＋ アトリエの権限＝**高度な操作** ＋ 下の権限＝**読み取り**。"
        )
        room_agent_delegation_backend_info = gr.Markdown(
            ui_handlers.format_agent_delegation_backend_info(effective_initial_room),
        )
        room_agent_delegation_enabled_checkbox = gr.Checkbox(
            label="このルームでエージェント委任を有効にする",
            value=False,
            interactive=True,
        )
        room_agent_delegation_permission_tier_dropdown = gr.Dropdown(
            choices=[
                ("読み取り（Read/Glob/Grep）", "read"),
                ("読み書き（Edit/Writeはroot_path内のみ）", "write"),
                ("高度な操作（コマンド実行・信頼できる場合のみ）", "full"),
            ],
            value="read",
            label="権限ティア",
            interactive=True,
        )
        with gr.Row():
            room_agent_delegation_allow_web_checkbox = gr.Checkbox(
                label="WebSearch / WebFetch を許可",
                value=False,
                interactive=True,
            )
            room_agent_delegation_wake_on_completion_checkbox = gr.Checkbox(
                label="委任した作業が終わったらペルソナを自動で起動",
                value=False,
                interactive=True,
            )
            room_agent_delegation_wake_respect_quiet_hours_checkbox = gr.Checkbox(
                label="通知禁止の時間帯は作業完了でも自動起動しない",
                value=True,
                interactive=True,
            )
        gr.Markdown(
            "#### 委任実行モデル（このルーム）\n"
            "会話モデルとは独立して、委任タスクに使うモデルを選べます。未設定なら全体既定、全体既定も未設定なら会話モデルで実行します。"
        )
        _delegation_openai_profiles = [s.get("name", "") for s in config_manager.get_openai_settings_list()]

        # 委任系プロバイダ選択肢（先頭の「未設定/既定」系オプションだけ呼び出し側で指定）。
        # 4箇所（ルーム実行・ルームレビュー・全体既定・ティア）で共通化し、追加・改名漏れを防ぐ。
        _DELEGATION_PROVIDER_CHOICES = [
            ("Google (Gemini)", "google"),
            ("OpenAI (公式)", "openai_official"),
            ("OpenAI互換", "openai"),
            ("Anthropic (Claude APIキー)", "anthropic"),
            ("ローカル (GGUF直接ロード)", "local"),
        ]

        def _delegation_provider_choices(first_label, first_value):
            return [(first_label, first_value), *_DELEGATION_PROVIDER_CHOICES]

        with gr.Row():
            room_agent_delegation_exec_provider_dropdown = gr.Dropdown(
                choices=_delegation_provider_choices("全体既定に従う", "default"),
                value="default",
                label="委任プロバイダ",
                interactive=True,
                allow_custom_value=True,
            )
            room_agent_delegation_exec_profile_dropdown = gr.Dropdown(
                choices=_delegation_openai_profiles,
                value=_delegation_openai_profiles[0] if _delegation_openai_profiles else "",
                label="OpenAIプロファイル",
                visible=False,
                interactive=True,
                allow_custom_value=True,
            )
            with gr.Column(scale=2):
                with gr.Row():
                    room_agent_delegation_exec_model_dropdown = gr.Dropdown(
                        choices=[],
                        value="",
                        label="委任モデル",
                        info="local はツール呼び出し対応がモデル実装に依存します。",
                        interactive=True,
                        allow_custom_value=True,
                        scale=8,
                    )
                    fetch_room_agent_delegation_exec_models_button = gr.Button("🔄", scale=1, min_width=40)
        gr.Markdown(
            "#### 自動レビュー（このルーム）\n"
            "委任した成果を、報告前にエージェント自身が点検し、足りなければ直してから報告するようにできます（期待アウトプットを指定した委任が対象）。0=しない。"
        )
        with gr.Row():
            room_agent_delegation_review_iterations_number = gr.Number(
                label="自動レビュー反復（0=しない・最大3）",
                value=0,
                precision=0,
                minimum=0,
                maximum=3,
                interactive=True,
            )
        gr.Markdown(
            "レビュー（点検）に使うモデルを、委任実行モデルと同じように直接選べます。"
            "未設定なら要約モデルで点検します。"
        )
        with gr.Row():
            room_agent_delegation_review_provider_dropdown = gr.Dropdown(
                choices=_delegation_provider_choices("未設定（要約モデルにまかせる）", "default"),
                value="default",
                label="レビュープロバイダ",
                interactive=True,
                allow_custom_value=True,
            )
            room_agent_delegation_review_profile_dropdown = gr.Dropdown(
                choices=_delegation_openai_profiles,
                value=_delegation_openai_profiles[0] if _delegation_openai_profiles else "",
                label="OpenAIプロファイル",
                visible=False,
                interactive=True,
                allow_custom_value=True,
            )
            with gr.Column(scale=2):
                with gr.Row():
                    room_agent_delegation_review_model_dropdown = gr.Dropdown(
                        choices=[],
                        value="",
                        label="レビューモデル",
                        info="未設定なら要約モデルで点検します。",
                        interactive=True,
                        allow_custom_value=True,
                        scale=8,
                    )
                    fetch_room_agent_delegation_review_models_button = gr.Button("🔄", scale=1, min_width=40)
        with gr.Accordion("🧭 Persona Contract（呼び名・固有語・口調の検収）", open=False):
            gr.Markdown(
                "このルームのサブエージェント成果物に守らせる文言契約です。"
                "個人情報や関係性を含み得るため、共有サンプルや汎用テンプレートにはコピーしません。"
                "ペルソナは契約の確認と文言チェックをできますが、保存はこの画面で明示的に行います。"
            )
            room_persona_contract_enabled_checkbox = gr.Checkbox(
                label="Persona Contract を有効にする",
                value=False,
                interactive=True,
            )
            with gr.Row():
                room_persona_contract_persona_name_input = gr.Textbox(
                    label="ペルソナ名",
                    placeholder="例: Assistant",
                    interactive=True,
                )
                room_persona_contract_user_name_input = gr.Textbox(
                    label="ユーザー表示名",
                    placeholder="例: User",
                    interactive=True,
                )
            with gr.Row():
                room_persona_contract_preferred_address_input = gr.Textbox(
                    label="推奨する呼び名（1行またはカンマ区切り）",
                    lines=3,
                    interactive=True,
                )
                room_persona_contract_forbidden_address_input = gr.Textbox(
                    label="禁止する呼び名（1行またはカンマ区切り）",
                    lines=3,
                    interactive=True,
                )
            with gr.Row():
                room_persona_contract_required_terms_input = gr.Textbox(
                    label="必須語（1行またはカンマ区切り）",
                    lines=3,
                    interactive=True,
                )
                room_persona_contract_forbidden_terms_input = gr.Textbox(
                    label="禁止語（1行またはカンマ区切り）",
                    lines=3,
                    interactive=True,
                )
            room_persona_contract_tone_rules_input = gr.Textbox(
                label="口調ルール（1行につき1項目）",
                lines=4,
                interactive=True,
            )
            with gr.Row():
                room_persona_contract_forbidden_severity_dropdown = gr.Dropdown(
                    choices=[("error（納品不可）", "error"), ("warning（要確認）", "warning"), ("info（参考）", "info")],
                    value="error",
                    label="禁止語の重要度",
                    interactive=True,
                )
                room_persona_contract_required_severity_dropdown = gr.Dropdown(
                    choices=[("error（納品不可）", "error"), ("warning（要確認）", "warning"), ("info（参考）", "info")],
                    value="warning",
                    label="必須語の重要度",
                    interactive=True,
                )
                room_persona_contract_address_severity_dropdown = gr.Dropdown(
                    choices=[("error（納品不可）", "error"), ("warning（要確認）", "warning"), ("info（参考）", "info")],
                    value="warning",
                    label="呼び名ルールの重要度",
                    interactive=True,
                )
            with gr.Row():
                save_room_persona_contract_button = gr.Button("Persona Contract を保存", variant="secondary")
            room_persona_contract_status = gr.Markdown("Persona Contract: 未保存")
        with gr.Row():
            save_room_agent_delegation_settings_button = gr.Button("このルームの委任ポリシーを保存", variant="secondary")
        room_agent_delegation_status = gr.Markdown("委任ポリシー: 未保存")

    _agent_delegation_settings = config_manager.CONFIG_GLOBAL.get("agent_delegation_settings", {}) or {}
    with gr.Accordion("⚙️ 委任の全ルーム共通設定", open=False):
        gr.Markdown("同時に動かせる数・既定モデル・「作業完了での自動起動」の安全上限を、全ルーム共通で設定します。")
        with gr.Row():
            agent_delegation_max_concurrent_input = gr.Number(
                label="同時実行数",
                value=int(_agent_delegation_settings.get("max_concurrent_tasks", 1) or 1),
                precision=0,
                minimum=1,
                maximum=4,
            )
            agent_delegation_max_turns_input = gr.Number(
                label="最大ターン数",
                value=int(_agent_delegation_settings.get("max_turns", 20) or 20),
                precision=0,
                minimum=3,
                maximum=50,
                info="native 委任の ReAct ループ上限です。ツール使用ターンも消費します。",
            )
            agent_delegation_timeout_input = gr.Number(
                label="タイムアウト秒",
                value=int(_agent_delegation_settings.get("timeout_seconds", 600) or 600),
                precision=0,
                minimum=30,
                maximum=7200,
            )
        agent_delegation_auto_tune_checkbox = gr.Checkbox(
            label="委任の上限をモデルに応じて自動調整する",
            value=bool(_agent_delegation_settings.get("deleg_auto_tune_limits", True)),
            info="ONのとき、委任実行モデル（軽量クラウド/高性能クラウド/ローカル）に応じて上記の最大ターン数・タイムアウト秒を自動で寄せます。OFFにすると上の保存値をそのまま使います。",
        )
        gr.Markdown(
            "#### 委任実行モデル（全体既定）\n"
            "未設定の場合、委任は各ルームの会話モデルで実行します。委任はツール呼び出しを使うため、ツール対応モデルを選んでください。local はモデル実装に依存します。"
        )
        _global_deleg_exec_provider = _agent_delegation_settings.get("deleg_exec_provider_cat", "")
        _global_deleg_exec_profile = _agent_delegation_settings.get("deleg_exec_openai_profile") or (_delegation_openai_profiles[0] if _delegation_openai_profiles else "")
        with gr.Row():
            agent_delegation_exec_provider_dropdown = gr.Dropdown(
                choices=_delegation_provider_choices("未設定（会話モデルを使用）", ""),
                value=_global_deleg_exec_provider,
                label="委任プロバイダ",
                interactive=True,
                allow_custom_value=True,
            )
            agent_delegation_exec_profile_dropdown = gr.Dropdown(
                choices=_delegation_openai_profiles,
                value=_global_deleg_exec_profile,
                label="OpenAIプロファイル",
                visible=(_global_deleg_exec_provider in ["openai", "openai_official"]),
                interactive=True,
                allow_custom_value=True,
            )
            with gr.Column(scale=2):
                with gr.Row():
                    agent_delegation_exec_model_dropdown = gr.Dropdown(
                        choices=_get_internal_initial_choices(_global_deleg_exec_provider, _global_deleg_exec_profile),
                        value=_agent_delegation_settings.get("deleg_exec_model", ""),
                        label="委任モデル",
                        interactive=True,
                        allow_custom_value=True,
                        scale=8,
                    )
                    fetch_agent_delegation_exec_models_button = gr.Button("🔄", scale=1, min_width=40)
        gr.Markdown(
            "#### 委任モデルのティア（fast / balanced / deep）\n"
            "作業の重さに合わせて、委任に使うモデルを自動で切り替えるしくみです。"
            "全部を設定する必要はありません。**迷ったら balanced だけ**決めておけば十分です。\n"
            "- **fast**: 軽い作業向け。速くて安いモデル。\n"
            "- **balanced**: ふだんの標準。速さと品質のバランス型。\n"
            "- **deep**: 調査や難しい作業向け。じっくり高品質なモデル。\n\n"
            "※ ティアに設定するモデルは、ツール呼び出しに対応したものを選んでください。"
        )
        _delegation_model_tiers = _agent_delegation_settings.get("model_tiers", {}) if isinstance(_agent_delegation_settings.get("model_tiers"), dict) else {}

        def _delegation_tier_values(tier_name):
            _tier = _delegation_model_tiers.get(tier_name, {}) if isinstance(_delegation_model_tiers, dict) else {}
            if not isinstance(_tier, dict):
                _tier = {}
            _provider = str(_tier.get("provider_cat") or "").strip()
            _profile = str(_tier.get("openai_profile") or _tier.get("profile") or (_delegation_openai_profiles[0] if _delegation_openai_profiles else "")).strip()
            _model = str(_tier.get("model") or "").strip()
            return _provider, _profile, _model

        def _delegation_tier_selector(title, tier_name):
            _provider, _profile, _model = _delegation_tier_values(tier_name)
            gr.Markdown(f"##### {title}")
            with gr.Row():
                _provider_dropdown = gr.Dropdown(
                    choices=_delegation_provider_choices("未設定", ""),
                    value=_provider,
                    label="プロバイダ",
                    interactive=True,
                    allow_custom_value=True,
                )
                _profile_dropdown = gr.Dropdown(
                    choices=_delegation_openai_profiles,
                    value=_profile,
                    label="OpenAIプロファイル",
                    visible=(_provider in ["openai", "openai_official"]),
                    interactive=True,
                    allow_custom_value=True,
                )
                with gr.Column(scale=2):
                    with gr.Row():
                        _model_dropdown = gr.Dropdown(
                            choices=_get_internal_initial_choices(_provider, _profile),
                            value=_model,
                            label="モデル",
                            interactive=True,
                            allow_custom_value=True,
                            scale=8,
                        )
                        _fetch_button = gr.Button("🔄", scale=1, min_width=40)
            return _provider_dropdown, _profile_dropdown, _model_dropdown, _fetch_button

        agent_delegation_tier_fast_provider_dropdown, agent_delegation_tier_fast_profile_dropdown, agent_delegation_tier_fast_model_dropdown, fetch_agent_delegation_tier_fast_models_button = _delegation_tier_selector("fast（軽い作業向け）", "fast")
        agent_delegation_tier_balanced_provider_dropdown, agent_delegation_tier_balanced_profile_dropdown, agent_delegation_tier_balanced_model_dropdown, fetch_agent_delegation_tier_balanced_models_button = _delegation_tier_selector("balanced（標準作業向け）", "balanced")
        agent_delegation_tier_deep_provider_dropdown, agent_delegation_tier_deep_profile_dropdown, agent_delegation_tier_deep_model_dropdown, fetch_agent_delegation_tier_deep_models_button = _delegation_tier_selector("deep（調査・難しい作業向け）", "deep")

        gr.Markdown(
            "#### タスク種別 → ティア\n"
            "委任の種類ごとに、上のどのティアを使うかを割り当てます（空欄なら自動判断）。"
            "例：じっくり調べたい「deep_research」には deep を割り当てる、など。"
        )
        _task_model_tiers = _agent_delegation_settings.get("task_model_tiers", {}) if isinstance(_agent_delegation_settings.get("task_model_tiers"), dict) else {}
        _task_tier_choices = [("なし", ""), ("fast", "fast"), ("balanced", "balanced"), ("deep", "deep")]
        with gr.Row():
            agent_delegation_task_tier_deep_research_dropdown = gr.Dropdown(
                choices=_task_tier_choices,
                value=str(_task_model_tiers.get("deep_research") or ""),
                label="deep_research",
                interactive=True,
            )
            agent_delegation_task_tier_anthology_dropdown = gr.Dropdown(
                choices=_task_tier_choices,
                value=str(_task_model_tiers.get("anthology") or ""),
                label="anthology",
                interactive=True,
            )
            agent_delegation_task_tier_review_dropdown = gr.Dropdown(
                choices=_task_tier_choices,
                value=str(_task_model_tiers.get("review") or ""),
                label="review",
                interactive=True,
            )
        with gr.Row():
            agent_delegation_wake_chain_max_depth_input = gr.Number(
                label="作業完了での自動起動：連続回数の上限",
                value=int(
                    _agent_delegation_settings.get("wake_chain_max_depth")
                    if _agent_delegation_settings.get("wake_chain_max_depth") is not None
                    else 2
                ),
                precision=0,
                minimum=0,
                maximum=10,
            )
            agent_delegation_wake_daily_cap_input = gr.Number(
                label="作業完了での自動起動：1日の上限",
                value=int(
                    _agent_delegation_settings.get("wake_daily_cap")
                    if _agent_delegation_settings.get("wake_daily_cap") is not None
                    else 10
                ),
                precision=0,
                minimum=0,
                maximum=100,
            )
            agent_delegation_wake_min_interval_input = gr.Number(
                label="作業完了での自動起動：最短間隔（分）",
                value=int(
                    _agent_delegation_settings.get("wake_min_interval_minutes")
                    if _agent_delegation_settings.get("wake_min_interval_minutes") is not None
                    else 30
                ),
                precision=0,
                minimum=0,
                maximum=1440,
            )
        agent_delegation_warning = gr.Markdown(
            "⚠️ 高度な操作では、PC上のコマンド実行（Bash）が可能になります。信頼できる作業フォルダを設定したルームでのみ使ってください。"
        )
        with gr.Row():
            save_agent_delegation_settings_button = gr.Button("委任の全体既定を保存", variant="secondary")
        agent_delegation_status = gr.Markdown("委任の全体既定: 未保存")
        gr.Markdown("#### 委任タスク実行ログ")
        with gr.Row():
            refresh_agent_delegation_tasks_button = gr.Button("🔄 一覧を更新", variant="secondary", size="sm")
            resume_agent_delegation_task_button = gr.Button("🔁 選択タスクを最初から再実行", variant="secondary", size="sm")
            delete_agent_delegation_task_button = gr.Button("🗑 選択タスクを削除", variant="secondary", size="sm")
            clear_finished_agent_delegation_tasks_button = gr.Button("🧹 終了済みをまとめて削除", variant="secondary", size="sm")
        agent_delegation_tasks_df = gr.Dataframe(
            headers=ui_handlers.AGENT_DELEGATION_TASK_COLUMNS,
            value=pd.DataFrame(columns=ui_handlers.AGENT_DELEGATION_TASK_COLUMNS),
            label="委任タスク一覧",
            interactive=False,
            wrap=True,
        )
        agent_delegation_cost_summary = gr.Markdown("委任タスク: 未読み込み")
        agent_delegation_task_dropdown = gr.Dropdown(
            choices=[],
            label="選択タスク",
            interactive=True,
            allow_custom_value=True,
        )
        agent_delegation_task_log_textbox = gr.Textbox(
            label="選択タスクの実行ログ",
            value="「🔄 一覧を更新」を押すと、委任タスクの状態と実行ログを確認できます。",
            lines=12,
            max_lines=24,
            interactive=False,
        )
        gr.Markdown(
            "##### 🧭 実行中タスクへの途中指示\n"
            "実行中（🏃）の委任を止めずに方向修正できます。"
            "「〇〇を優先して」「△△は触らないで」などを送ると、**次の思考から**反映されます。"
            "完了・停止済みのタスクには送れません（その場合は『直し（再委任）』をご利用ください）。"
        )
        with gr.Row():
            agent_delegation_steer_textbox = gr.Textbox(
                label="途中指示の内容",
                placeholder="例: 結論を急がず根拠の確認を優先して / settings.py は触らないで",
                lines=2,
                max_lines=4,
                interactive=True,
                scale=4,
            )
            steer_agent_delegation_task_button = gr.Button(
                "🧭 途中指示を送る", variant="secondary", size="sm", scale=1
            )
        gr.Markdown(
            "##### 📥 リサーチ結果を研究ノートへ取り込む\n"
            "完了したディープリサーチ等の成果（選択タスク）を、研究ノートへ取り込んで永続化します"
            "（要点＋出典＋全文への参照を追記。後の会話でも思い出せる知識になります）。"
            "同じタスクの二重取り込みは自動で防ぎます。"
        )
        share_research_result_button = gr.Button(
            "📥 研究ノートへ取り込む", variant="secondary", size="sm"
        )

    return {
        "atelier_delegation_readiness": atelier_delegation_readiness,
        "prepare_atelier_delegation_button": prepare_atelier_delegation_button,
        "refresh_atelier_delegation_readiness_button": refresh_atelier_delegation_readiness_button,
        "atelier_delegation_setup_status": atelier_delegation_setup_status,
        "atelier_file_intro": atelier_file_intro,
        "room_persona_workspace_permission_tier_dropdown": room_persona_workspace_permission_tier_dropdown,
        "save_room_persona_workspace_settings_button": save_room_persona_workspace_settings_button,
        "room_persona_workspace_status": room_persona_workspace_status,
        "room_persona_workspace_enabled_state": room_persona_workspace_enabled_state,
        "refresh_atelier_assets_button": refresh_atelier_assets_button,
        "atelier_asset_status": atelier_asset_status,
        "atelier_view_state_radio": atelier_view_state_radio,
        "refresh_atelier_button": refresh_atelier_button,
        "delete_archived_atelier_button": delete_archived_atelier_button,
        "atelier_status": atelier_status,
        "atelier_works_df": atelier_works_df,
        "atelier_work_dropdown": atelier_work_dropdown,
        "atelier_work_detail_textbox": atelier_work_detail_textbox,
        "atelier_file_explorer": atelier_file_explorer,
        "atelier_download_button": atelier_download_button,
        "atelier_app_open_guide": atelier_app_open_guide,
        "enable_atelier_serve_for_apps_button": enable_atelier_serve_for_apps_button,
        "atelier_apps_df": atelier_apps_df,
        "atelier_app_dropdown": atelier_app_dropdown,
        "atelier_app_detail": atelier_app_detail,
        "atelier_app_qr_image": atelier_app_qr_image,
        "atelier_serve_enabled_checkbox": atelier_serve_enabled_checkbox,
        "atelier_serve_host_input": atelier_serve_host_input,
        "atelier_serve_port_input": atelier_serve_port_input,
        "atelier_serve_https_port_input": atelier_serve_https_port_input,
        "atelier_serve_auto_tailscale_checkbox": atelier_serve_auto_tailscale_checkbox,
        "atelier_api_enabled_checkbox": atelier_api_enabled_checkbox,
        "atelier_serve_save_button": atelier_serve_save_button,
        "atelier_serve_tailscale_button": atelier_serve_tailscale_button,
        "room_atelier_https_only_checkbox": room_atelier_https_only_checkbox,
        "atelier_serve_connection_help": atelier_serve_connection_help,
        "atelier_app_pending_selection_state": atelier_app_pending_selection_state,
        "atelier_app_active_grant_selection_state": atelier_app_active_grant_selection_state,
        "refresh_atelier_app_pending_button": refresh_atelier_app_pending_button,
        "refresh_atelier_app_active_button": refresh_atelier_app_active_button,
        "atelier_app_grants_status": atelier_app_grants_status,
        "atelier_app_pending_grants_df": atelier_app_pending_grants_df,
        "atelier_app_grant_warning": atelier_app_grant_warning,
        "atelier_app_write_confirm_checkbox": atelier_app_write_confirm_checkbox,
        "atelier_app_outward_confirm_checkbox": atelier_app_outward_confirm_checkbox,
        "grant_atelier_app_scope_button": grant_atelier_app_scope_button,
        "deny_atelier_app_scope_button": deny_atelier_app_scope_button,
        "atelier_app_active_grants_df": atelier_app_active_grants_df,
        "revoke_atelier_app_scope_button": revoke_atelier_app_scope_button,
        "atelier_app_icon_normal_upload": atelier_app_icon_normal_upload,
        "atelier_app_icon_maskable_upload": atelier_app_icon_maskable_upload,
        "atelier_app_icon_save_button": atelier_app_icon_save_button,
        "atelier_app_icon_status": atelier_app_icon_status,
        "room_project_root_input": room_project_root_input,
        "room_project_exclude_dirs_input": room_project_exclude_dirs_input,
        "room_project_exclude_files_input": room_project_exclude_files_input,
        "room_agent_delegation_backend_info": room_agent_delegation_backend_info,
        "room_agent_delegation_enabled_checkbox": room_agent_delegation_enabled_checkbox,
        "room_agent_delegation_permission_tier_dropdown": room_agent_delegation_permission_tier_dropdown,
        "room_agent_delegation_allow_web_checkbox": room_agent_delegation_allow_web_checkbox,
        "room_agent_delegation_wake_on_completion_checkbox": room_agent_delegation_wake_on_completion_checkbox,
        "room_agent_delegation_wake_respect_quiet_hours_checkbox": room_agent_delegation_wake_respect_quiet_hours_checkbox,
        "room_agent_delegation_exec_provider_dropdown": room_agent_delegation_exec_provider_dropdown,
        "room_agent_delegation_exec_profile_dropdown": room_agent_delegation_exec_profile_dropdown,
        "room_agent_delegation_exec_model_dropdown": room_agent_delegation_exec_model_dropdown,
        "fetch_room_agent_delegation_exec_models_button": fetch_room_agent_delegation_exec_models_button,
        "room_agent_delegation_review_iterations_number": room_agent_delegation_review_iterations_number,
        "room_agent_delegation_review_provider_dropdown": room_agent_delegation_review_provider_dropdown,
        "room_agent_delegation_review_profile_dropdown": room_agent_delegation_review_profile_dropdown,
        "room_agent_delegation_review_model_dropdown": room_agent_delegation_review_model_dropdown,
        "fetch_room_agent_delegation_review_models_button": fetch_room_agent_delegation_review_models_button,
        "room_persona_contract_enabled_checkbox": room_persona_contract_enabled_checkbox,
        "room_persona_contract_persona_name_input": room_persona_contract_persona_name_input,
        "room_persona_contract_user_name_input": room_persona_contract_user_name_input,
        "room_persona_contract_preferred_address_input": room_persona_contract_preferred_address_input,
        "room_persona_contract_forbidden_address_input": room_persona_contract_forbidden_address_input,
        "room_persona_contract_required_terms_input": room_persona_contract_required_terms_input,
        "room_persona_contract_forbidden_terms_input": room_persona_contract_forbidden_terms_input,
        "room_persona_contract_tone_rules_input": room_persona_contract_tone_rules_input,
        "room_persona_contract_forbidden_severity_dropdown": room_persona_contract_forbidden_severity_dropdown,
        "room_persona_contract_required_severity_dropdown": room_persona_contract_required_severity_dropdown,
        "room_persona_contract_address_severity_dropdown": room_persona_contract_address_severity_dropdown,
        "save_room_persona_contract_button": save_room_persona_contract_button,
        "room_persona_contract_status": room_persona_contract_status,
        "save_room_agent_delegation_settings_button": save_room_agent_delegation_settings_button,
        "room_agent_delegation_status": room_agent_delegation_status,
        "agent_delegation_max_concurrent_input": agent_delegation_max_concurrent_input,
        "agent_delegation_max_turns_input": agent_delegation_max_turns_input,
        "agent_delegation_timeout_input": agent_delegation_timeout_input,
        "agent_delegation_auto_tune_checkbox": agent_delegation_auto_tune_checkbox,
        "agent_delegation_exec_provider_dropdown": agent_delegation_exec_provider_dropdown,
        "agent_delegation_exec_profile_dropdown": agent_delegation_exec_profile_dropdown,
        "agent_delegation_exec_model_dropdown": agent_delegation_exec_model_dropdown,
        "fetch_agent_delegation_exec_models_button": fetch_agent_delegation_exec_models_button,
        "agent_delegation_tier_fast_provider_dropdown": agent_delegation_tier_fast_provider_dropdown,
        "agent_delegation_tier_fast_profile_dropdown": agent_delegation_tier_fast_profile_dropdown,
        "agent_delegation_tier_fast_model_dropdown": agent_delegation_tier_fast_model_dropdown,
        "fetch_agent_delegation_tier_fast_models_button": fetch_agent_delegation_tier_fast_models_button,
        "agent_delegation_tier_balanced_provider_dropdown": agent_delegation_tier_balanced_provider_dropdown,
        "agent_delegation_tier_balanced_profile_dropdown": agent_delegation_tier_balanced_profile_dropdown,
        "agent_delegation_tier_balanced_model_dropdown": agent_delegation_tier_balanced_model_dropdown,
        "fetch_agent_delegation_tier_balanced_models_button": fetch_agent_delegation_tier_balanced_models_button,
        "agent_delegation_tier_deep_provider_dropdown": agent_delegation_tier_deep_provider_dropdown,
        "agent_delegation_tier_deep_profile_dropdown": agent_delegation_tier_deep_profile_dropdown,
        "agent_delegation_tier_deep_model_dropdown": agent_delegation_tier_deep_model_dropdown,
        "fetch_agent_delegation_tier_deep_models_button": fetch_agent_delegation_tier_deep_models_button,
        "agent_delegation_task_tier_deep_research_dropdown": agent_delegation_task_tier_deep_research_dropdown,
        "agent_delegation_task_tier_anthology_dropdown": agent_delegation_task_tier_anthology_dropdown,
        "agent_delegation_task_tier_review_dropdown": agent_delegation_task_tier_review_dropdown,
        "agent_delegation_wake_chain_max_depth_input": agent_delegation_wake_chain_max_depth_input,
        "agent_delegation_wake_daily_cap_input": agent_delegation_wake_daily_cap_input,
        "agent_delegation_wake_min_interval_input": agent_delegation_wake_min_interval_input,
        "save_agent_delegation_settings_button": save_agent_delegation_settings_button,
        "agent_delegation_status": agent_delegation_status,
        "refresh_agent_delegation_tasks_button": refresh_agent_delegation_tasks_button,
        "resume_agent_delegation_task_button": resume_agent_delegation_task_button,
        "delete_agent_delegation_task_button": delete_agent_delegation_task_button,
        "clear_finished_agent_delegation_tasks_button": clear_finished_agent_delegation_tasks_button,
        "agent_delegation_tasks_df": agent_delegation_tasks_df,
        "agent_delegation_cost_summary": agent_delegation_cost_summary,
        "agent_delegation_task_dropdown": agent_delegation_task_dropdown,
        "agent_delegation_task_log_textbox": agent_delegation_task_log_textbox,
        "agent_delegation_steer_textbox": agent_delegation_steer_textbox,
        "steer_agent_delegation_task_button": steer_agent_delegation_task_button,
        "share_research_result_button": share_research_result_button,
    }
