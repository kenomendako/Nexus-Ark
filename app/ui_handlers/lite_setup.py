"""Lite初回セットアップの表示状態とフォーム更新。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def build_lite_cloud_setup_release_gate_notice() -> str:
    """新規作成gateの状態と外部変更境界を一般向けに表示する。"""

    from . import (
        LITE_CLOUD_NEW_SETUP_RELEASE_CHANNEL,
        LITE_CLOUD_NEW_SETUP_RELEASE_ENABLED,
        version_manager,
    )

    if not LITE_CLOUD_NEW_SETUP_RELEASE_ENABLED:
        return (
            "⚠️ **最終安全確認前**：作成計画と公開URLは確認できますが、"
            "実CloudflareでのE2E確認と開放承認が完了するまで実行ボタンは無効です。"
        )
    if (
        LITE_CLOUD_NEW_SETUP_RELEASE_CHANNEL
        == version_manager.LITE_CLOUD_RELEASE_CHANNEL_LIMITED_BETA
    ):
        return (
            "🧪 **Lite用クラウド限定ベータ**  \n"
            "Windows版で先行提供中です。CloudflareとAIサービスはご自身のアカウントを使います。"
            "契約や利用量によって料金が発生する場合があります。"
            "作成したLite用クラウドと保存データは、ほかの利用者とは共有されません。"
        )
    return (
        "⚠️ **Stage 2外部変更検証版です**：表示された資源・料金・保持を確認した後だけ非公開の準備を行い、"
        "公開は別の最終確認後に実行します。チェック前はCloudflareを変更しません。"
    )


def build_lite_cloud_setup_prepare_consent_label() -> str:
    """配布区分に対応する第1確認の同意文を返す。"""

    from . import LITE_CLOUD_NEW_SETUP_RELEASE_CHANNEL, version_manager

    if (
        LITE_CLOUD_NEW_SETUP_RELEASE_CHANNEL
        == version_manager.LITE_CLOUD_RELEASE_CHANNEL_LIMITED_BETA
    ):
        return (
            "限定ベータの利用条件と、表示された資源・料金の可能性・中断時の保持を確認し、"
            "自分のCloudflareアカウントで非公開の準備を行うことに同意します"
        )
    return (
        "表示された資源・料金の可能性・中断時の保持を確認し、"
        "非公開の準備を行うことに同意します"
    )


def _lite_cloud_setup_updates(
    state,
    summary,
    details,
    *,
    check=False,
    check_label="Cloudflareの接続・アカウントを確認",
    accounts=None,
    confirm=False,
    new=False,
    import_existing=False,
    plan=False,
    plan_summary="",
    worker_url="",
    prepare_confirm=False,
    prepare=False,
    prepare_label="確認した計画で準備を開始",
    publish=False,
    publish_summary="",
    publish_confirm=False,
    publish_action=False,
    publish_label="Lite用クラウドを公開して接続を確認",
    manual_account=False,
):
    from . import _LITE_CLOUD_SETUP_OUTPUT_COUNT, gr

    choices = []
    for item in accounts or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        account_id = str(item.get("id") or "")
        choices.append(
            (
                f"{item.get('name') or '名称なし'}（…{account_id[-4:]}）",
                account_id,
            )
        )
    value = choices[0][1] if len(choices) == 1 else None
    result = (
        state,
        summary,
        details,
        gr.update(
            value=check_label,
            visible=True,
            interactive=check,
            variant="primary" if check else "secondary",
        ),
        # DropdownとButton自体は親Group内で常に描画可能にする。Gradio 6実機で
        # hidden子部品のvisible更新だけが反映されない場合があるため、表示境界は
        # 末尾のaccount Group一つへ集約する。
        gr.update(choices=choices, value=value, visible=True, interactive=bool(choices)),
        gr.update(visible=True, interactive=confirm, variant="primary" if confirm else "secondary"),
        gr.update(visible=True, interactive=new, variant="primary" if new else "secondary"),
        gr.update(
            visible=True,
            interactive=import_existing,
            variant="primary" if import_existing else "secondary",
        ),
        gr.update(visible=plan),
        gr.update(value=plan_summary),
        gr.update(value=worker_url, visible=True, interactive=plan),
        gr.update(value=False, visible=True, interactive=prepare_confirm),
        gr.update(
            value=prepare_label,
            visible=True,
            interactive=False,
            variant="secondary",
        ),
        gr.update(visible=publish),
        gr.update(value=publish_summary),
        gr.update(value=False, visible=True, interactive=publish_confirm),
        gr.update(
            value=publish_label,
            visible=True,
            interactive=False,
            variant="secondary",
        ),
        gr.update(visible=manual_account),
        gr.update(visible=bool(choices) and confirm),
        gr.update(visible=new or import_existing),
        gr.update(visible=check),
    )
    assert len(result) == _LITE_CLOUD_SETUP_OUTPUT_COUNT
    return result


def build_lite_cloud_setup_initial_view(settings=None):
    """外部照会なしで初回セットアップの初期表示を作る。"""

    from . import (
        _lite_cloud_setup_updates,
        _lite_cloud_setup_worker_url_recovery_updates,
        html,
        lite_cloud_setup,
        lite_travel,
    )

    local = settings if isinstance(settings, dict) else lite_travel.get_settings()
    resumed_raw = lite_cloud_setup.resume_latest_setup_operation()
    resumed = (
        lite_cloud_setup.sanitize_setup_operation(resumed_raw)
        if isinstance(resumed_raw, dict) and resumed_raw.get("operation_id")
        else resumed_raw
    )
    incomplete_operation = resumed and resumed.get("state") not in {
        "verified",
        "connected",
        "provider_ready",
        "paired",
        "standby_ready",
    }
    connected = all(
        str(local.get(key) or "").strip()
        for key in ("worker_url", "owner_token", "bundle_signing_key")
    )
    if connected and not incomplete_operation:
        return _lite_cloud_setup_updates(
            {"state": "connected", "external_changes_enabled": False},
            "✅ Lite用クラウドは本体へ接続済みです。初回準備をやり直す必要はありません。",
            "接続情報の変更や4状態の診断は、この下の既存メニューを使ってください。",
        )
    state = resumed or {"state": "not_started", "external_changes_enabled": False}
    if resumed:
        resumed_state = str(resumed.get("state") or "")
        if resumed_state == "mode_selected":
            account = resumed.get("account") or {}
            account_id = str(account.get("id") or "")
            account_name = html.escape(str(account.get("name") or "名称なし"))
            diagnostic = {
                "state": "mode_selected",
                "classification": "unset",
                "failure_code": None,
                "account": account,
                "resource_name": lite_cloud_setup.DEFAULT_RESOURCE_NAME,
                "resources": {"d1": None, "kv": None, "worker": None},
                "external_changes_enabled": False,
            }
            state = {
                **resumed,
                "diagnostic": diagnostic,
                "external_changes_enabled": False,
            }
            return _lite_cloud_setup_updates(
                state,
                f"アカウント {account_name}（`…{html.escape(account_id[-4:])}`）には、"
                "まだLite用クラウドがありません。",
                "前回確認した空の資源状態から、作成計画の確認を再開できます。"
                "確認するだけではCloudflareを変更しません。",
                new=True,
            )
        if resumed_state == "worker_url_recovery_required":
            return _lite_cloud_setup_worker_url_recovery_updates(resumed)
        prepare_states = {
            "resource_plan_ready",
            "resources_creating",
            "partial_resources",
            "resources_ready",
            "local_config_ready",
            "bootstrap_secrets_ready",
            "migrated",
            "version_ready",
        }
        if resumed_state in prepare_states:
            try:
                resumed = lite_cloud_setup.restore_uncreated_worker_plan_name(resumed)
                state = resumed
            except lite_cloud_setup.LiteCloudSetupError as exc:
                return _lite_cloud_setup_updates(
                    resumed,
                    "保存済みのWorker計画名を確認できないため、安全のため停止しました。",
                    f"failure code: `{html.escape(exc.failure_code)}`。Cloudflareは変更しません。",
                    plan=True,
                    plan_summary="前回の計画と現在の操作記録が一致するか確認してください。",
                    worker_url=str(resumed.get("worker_url") or ""),
                    prepare_confirm=True,
                    prepare=True,
                )
            worker = resumed.get("worker") or {}
            plan_summary = (
                "**前回の準備を再開します**  \n"
                f"- Lite用クラウド: `{html.escape(str(worker.get('name') or ''))}`  \n"
                f"- 公開URL: `{html.escape(str(resumed.get('worker_url') or ''))}`  \n"
                "同じ操作IDと確認済み計画を使い、完了済みの工程を照合して続けます。"
            )
            return _lite_cloud_setup_updates(
                state,
                "前回の初回セットアップ記録があります。準備の続きから再開できます。",
                "内容を確認し、準備の確認欄へチェックしてください。外部操作は自動で始まりません。",
                plan=True,
                plan_summary=plan_summary,
                worker_url=str(resumed.get("worker_url") or ""),
                prepare_confirm=True,
                prepare=True,
            )
        if resumed_state == "version_reconciliation_required":
            return _lite_cloud_setup_updates(
                state,
                "未公開versionの作成結果を確認できない操作があります。",
                "同じversionを再送せず、Cloudflare上の結果だけを照合します。明示確認後に進んでください。",
                plan=True,
                plan_summary="**version照合待ち**：再uploadやキー再生成は行いません。",
                worker_url=str(resumed.get("worker_url") or ""),
                prepare_confirm=True,
                prepare=True,
                prepare_label="未公開versionの結果だけを照合",
            )
        if resumed_state == "publish_confirmation_required":
            try:
                confirmation = lite_cloud_setup.build_initial_publish_confirmation(resumed)
                version_id = str(confirmation.get("version_id") or resumed.get("version_id") or "")
            except lite_cloud_setup.LiteCloudSetupError:
                version_id = str(resumed.get("version_id") or "")
            publish_summary = (
                "**公開前の最終確認を再開します**  \n"
                f"- 公開URL: `{html.escape(str(resumed.get('worker_url') or ''))}`  \n"
                f"- 公開する版: `{html.escape(version_id)}`  \n"
                "まだ公開操作は始まりません。"
            )
            return _lite_cloud_setup_updates(
                state,
                "未公開の準備済みversionがあります。公開前の最終確認から再開できます。",
                "公開URLと版を確認し、公開してよい場合だけ最終確認へチェックしてください。",
                publish=True,
                publish_summary=publish_summary,
                publish_confirm=True,
                publish_action=True,
            )
        if resumed_state in {"deployed", "publish_reconciliation_required", "postflight_failed"}:
            return _lite_cloud_setup_updates(
                state,
                "公開後の完了状態を照合し、続きから再開できます。",
                "deploymentを再送せず、公開状態と接続状態だけを照合します。明示確認後に進んでください。",
                publish=True,
                publish_summary="**公開結果の照合待ち**：再公開や自動rollbackは行いません。",
                publish_confirm=True,
                publish_action=True,
                publish_label="公開済みの結果だけを照合",
            )
        summary = "前回の操作は追加確認が必要な状態です。自動で再実行せず、確認して続きから再開します。"
        return _lite_cloud_setup_updates(
            state,
            summary,
            "「前回の続きから確認」を押してください。残った資源を自動削除したり、公開を繰り返したりしません。",
            check=True,
            check_label="前回の続きから確認",
        )
    else:
        summary = (
            "ここからLite用クラウドを新しく準備するか、すでにあるものをこのPCへ接続できます。"
            "画面の案内に沿って、一つずつ確認してください。"
        )
    return _lite_cloud_setup_updates(
        state,
        summary,
        "初期表示ではCloudflareへ接続しません。ログイン後、または「Cloudflareの接続・アカウントを確認」を押した時に状態を読み取ります。",
        check=True,
    )


def _lite_cloud_setup_diagnostic_failure_state(previous_state, exc):
    state = dict(previous_state or {})
    if not state.get("state"):
        state["state"] = "cancelled"
    state["failure_code"] = str(getattr(exc, "failure_code", "setup_failed") or "setup_failed")
    state["external_changes_enabled"] = False
    return state


def handle_lite_cloud_setup_confirmation_toggle(confirmed):
    """確認チェックに応じて、破壊的な次ボタンだけを有効化する。"""

    from . import LITE_CLOUD_NEW_SETUP_RELEASE_ENABLED, gr

    enabled = bool(confirmed) and LITE_CLOUD_NEW_SETUP_RELEASE_ENABLED
    return gr.update(interactive=enabled, variant="primary" if enabled else "secondary")


def _lite_cloud_setup_confirmation_fields(operation):
    return {
        "confirmed_operation_id": str(operation.get("operation_id") or ""),
        "confirmed_resource_plan_digest": str(operation.get("resource_plan_digest") or ""),
        "confirmed_account_id": str((operation.get("account") or {}).get("id") or ""),
    }


def _lite_cloud_setup_preserve_connection_fields():
    from . import gr

    return (gr.update(), gr.update(), gr.update(), gr.update())


def handle_lite_cloud_setup_login_consent_change(confirmed):
    """接続許可の選択を、別／新規アカウント接続ボタンへ即時反映する。"""
    from . import gr

    allowed = bool(confirmed)
    return (
        gr.update(interactive=allowed, variant="primary" if allowed else "secondary"),
        gr.update(
            value=(
                'ボタンを押すとCloudflare公式画面が別タブで開きます。\n\n- 初めて作る場合: **Sign up（新規登録）** を選び'
                '、登録とメール確認を済ませます。\n- すでに持っている場合: **Sign in（ログイン）** を選びます。\n\n登録・ログイン後'
                '、接続許可画面が表示されたら、内容を確認して **Authorize（接続を許可）** を押してください。登録画面にはまだ表示され'
                'ません。認証完了画面へ移ったら、その画面を閉じてNexus Arkへ戻れます。\n\n登録後にダッシュボードへ移って接続許可画面が出な'
                'い場合や、Nexus Arkで接続待ちが終了した場合は、登録・ログインを済ませた状態で、Nexus Arkの接続処理が終わってから'
                '「別の／新しいアカウントで接続」をもう一度押してください。'
                if allowed
                else "先に上の接続許可をチェックしてください。"
            )
        ),
    )
