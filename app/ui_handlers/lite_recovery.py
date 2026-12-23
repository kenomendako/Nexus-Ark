"""Lite初回設定の復旧表示と、同梱ランタイムの診断・修復操作。"""

# パッケージ側で差し替えられる依存は、初期化後の呼び出し時に取得する。


def _lite_cloud_setup_worker_url_recovery_state(state):
    return str((state or {}).get("state") or "") == "worker_url_recovery_required"


def _lite_cloud_setup_worker_url_recovery_updates(state):
    """公開済みURLの不一致を保持し、自動の再準備・再公開を止める。"""
    from . import _lite_cloud_setup_updates

    preserved = dict(state or {})
    return _lite_cloud_setup_updates(
        preserved,
        "公開されたWorker URLを確認できない操作があります。",
        "Cloudflare Dashboardで公開先を確認してください。確認が終わるまで、同じ操作IDで準備や再公開を自動で繰り返しません。",
        check=False,
        plan=False,
        worker_url=str(preserved.get("worker_url") or ""),
        publish=False,
    )


def _lite_cloud_setup_failure_updates(exc, previous_state):
    from . import (
        _lite_cloud_setup_updates,
        _lite_cloud_setup_worker_url_recovery_state,
        _lite_cloud_setup_worker_url_recovery_updates,
        html,
        lite_cloud_setup,
    )

    resumed = {}
    operation_id = str((previous_state or {}).get("operation_id") or "").strip()
    if operation_id:
        try:
            resumed = lite_cloud_setup.load_setup_operation(operation_id)
        except lite_cloud_setup.LiteCloudSetupError:
            resumed = {}
    if not resumed:
        resumed = lite_cloud_setup.resume_latest_setup_operation() or dict(previous_state or {})
    failure_code = str(getattr(exc, "failure_code", "setup_failed") or "setup_failed")
    resumed["failure_code"] = failure_code
    worker_url = str(resumed.get("worker_url") or "")
    if _lite_cloud_setup_worker_url_recovery_state(resumed):
        return _lite_cloud_setup_worker_url_recovery_updates(resumed)
    if resumed.get("state") in {"deployed", "publish_reconciliation_required", "postflight_failed"}:
        return _lite_cloud_setup_updates(
            resumed,
            f"公開結果を確認できませんでした。記録を保持し、再公開せずに照合を再開できます。 {html.escape(str(exc))}",
            f"failure code: `{html.escape(failure_code)}`。deploymentは自動で繰り返しません。",
            check=True,
            check_label="前回の続きから確認",
            publish=True,
            publish_summary="公開済みの結果だけを再照合してください。",
            publish_confirm=True,
            publish_action=True,
            publish_label="公開済みの結果だけを照合",
        )
    return _lite_cloud_setup_updates(
        resumed,
        f"準備を完了できませんでした。記録は残っているため、同じ操作から再開できます。 {html.escape(str(exc))}",
        f"failure code: `{html.escape(failure_code)}`。外部操作は自動で繰り返しません。",
        check=True,
        check_label="前回の続きから確認",
        plan=True,
        plan_summary="前回の操作記録を確認し、原因を解消してから続けてください。",
        worker_url=worker_url,
        prepare_confirm=True,
        prepare=True,
    )


def _lite_cloud_setup_needs_initial_schedule_resume(operation) -> bool:
    """公開済みversionに初回Cron登録の完了記録がないか判定する。

    ``completed_steps`` がない旧記録は従来の照合経路へ渡し、記録を推測して
    Cron登録を始めない。初回versionの公開完了まで確認できる記録だけを対象に、
    UIで明示的な登録再開確認を要求する。
    """
    if not isinstance(operation, dict):
        return False
    steps = operation.get("completed_steps")
    if not isinstance(steps, list):
        return False
    return (
        "initial_version_deployed" in steps
        and "initial_schedules_deployed" not in steps
    )


def _lite_cloud_setup_initial_schedule_resume_updates(operation):
    """定期処理の登録再開前に、読み取り照合と外部変更の境界を表示する。"""
    from . import _lite_cloud_setup_updates, html

    prompted = dict(operation or {})
    prompted["initial_schedules_resume_confirmation_required"] = True
    prompted["external_changes_enabled"] = False
    worker_name = str((prompted.get("worker") or {}).get("name") or "")
    version_id = str(prompted.get("version_id") or "")
    return _lite_cloud_setup_updates(
        prompted,
        "Lite用クラウドは公開済みです。送信の期限切れ回収などに必要な定期処理の登録が未確認です。",
        "読み取り確認だけでは定期処理を登録しません。登録を再開すると、公開済みのLite用クラウドへ"
        "不足している定期処理だけを追加する可能性があります。内容を確認し、"
        "登録を再開してよい場合だけ、確認欄にもう一度チェックを入れて同じボタンを押してください。",
        publish=True,
        publish_summary=(
            "**定期処理の登録再開待ち**  \n"
            f"- 確認対象Worker: `{html.escape(worker_name)}`  \n"
            f"- 公開済みの版: `{html.escape(version_id)}`  \n"
            "- 登録する定期処理: 期限切れ送信の回収（5分ごと）・保持期限の確認（毎日）  \n"
            "新しい版の公開は行いません。読み取り確認で定期処理を勝手に登録しません。"
        ),
        publish_confirm=True,
        publish_action=True,
        publish_label="定期処理の登録を再開",
    )


def handle_lite_runtime_status_check():
    """同梱runtimeを変更せず、非秘密の状態表示だけを返す。"""

    from . import gr, lite_cloud_setup, logger

    try:
        result = lite_cloud_setup.bundled_runtime_status()
    except Exception as exc:
        logger.error("Lite runtime status check failed: %s", type(exc).__name__)
        return (
            "### ⚠️ Liteの準備ツール: 確認できません\n\n"
            "Nexus Arkを再起動して、もう一度お試しください。",
            "診断処理を完了できませんでした。秘密値やファイル内容は表示していません。",
            gr.update(visible=False),
        )
    if result.get("runtime_source") == "development":
        ready = (
            result.get("state") == "ready"
            and result.get("development_runtime_ready") is True
        )
        return (
            (
                "### ✅ Liteの準備ツール: 開発用環境は準備済み\n\n"
                "明示した開発用NodeとLite用Wranglerを確認しました。"
                if ready
                else "### ⚠️ Liteの準備ツール: 開発用環境の確認が必要\n\n"
                "この状態ではLite独立モードの外部操作を開始しません。"
            ),
            (
                "ソースcheckout、Nodeの版、Lite用Wranglerとlockの一致をローカルで確認しました。"
                "状態確認だけではCloudflareや設定、記憶を変更しません。"
                if ready
                else "開発用Nodeの指定、Nodeの版、Lite用Wranglerとlockの一致を確認してください。"
                "ユーザーガイドの「WSL・ソース版の開発用実行環境」に準備手順があります。"
            ),
            gr.update(visible=False),
        )
    if result.get("state") == "ready" and result.get("bundled_runtime_ready") is True:
        return (
            "### ✅ Liteの準備ツール: 準備済み\n\n"
            "Lite独立モードを始めるための実行環境を安全に確認しました。",
            "署名済みの同梱runtimeについて、全ファイル、互換性、Node／Wranglerの実versionを確認しました。"
            "Node.jsやnpmを別途導入する必要はありません。状態確認だけではCloudflareや設定、記憶を変更しません。",
            gr.update(visible=False),
        )
    if result.get("state") == "unsupported_platform":
        return (
            "### ℹ️ Liteの準備ツール: この環境は対象外です\n\n"
            "同梱runtimeの自動診断・修復はWindows x64版で利用できます。",
            "WSL・ソース版では、ユーザーガイドの「WSL・ソース版の開発用実行環境」に従って"
            "開発用Nodeを明示してください。この環境では修復用更新を開始しません。",
            gr.update(visible=False),
        )
    failure_codes = set(result.get("failure_codes") or [])
    if "legacy_update_host_migration_required" in failure_codes:
        return (
            "### ⚠️ Liteの準備ツール: 新しい更新方式への移行が必要\n\n"
            "古い版から本体だけが更新されています。自動更新を繰り返しても準備は完了しません。",
            "次に、下の「次の手順を確認」を押してください。"
            "続けて押す「新しい更新方式へ移行」ボタンが、そのすぐ下に表示されます。"
            "完全パッケージのダウンロードやruntimeの手動コピーは不要です。",
            gr.update(visible=True),
        )
    if "bundled_runtime_missing" in failure_codes:
        return (
            "### ℹ️ Liteの準備ツール: 初回導入が必要\n\n"
            "Nexus Ark本体は正常です。Lite用の署名済み準備ツールだけを、次の操作で安全に追加できます。",
            "「次の手順を確認」を押してください。現在版と組み合わせが確認された準備ツールだけを取得します。"
            "Cloudflare、AI、設定、記憶は変更しません。",
            gr.update(visible=True),
        )
    if "relay_resources_missing" in failure_codes:
        detail = "Lite用クラウドの配布ファイルが不足しています。署名済みのNexus Ark更新で一括修復します。"
    else:
        detail = "同梱runtimeの署名済み内容、互換性、または実versionを確認できませんでした。runtimeだけを直接置き換えず、Nexus Ark更新で一括修復します。"
    return (
        "### ⚠️ Liteの準備ツール: 修復が必要\n\n"
        "この状態ではLite独立モードの外部操作を開始しません。",
        detail,
        gr.update(visible=True),
    )


def handle_lite_runtime_repair_check(*, manager_factory=None):
    """runtimeを直接置換せず、署名済みapp更新の有無だけを確認する。"""

    from . import UpdateManager, gr, html, lite_cloud_setup, logger

    try:
        if lite_cloud_setup.bundled_runtime_status().get("runtime_source") == "development":
            return (
                "### ℹ️ 開発用環境はソース版の手順で確認してください\n\n"
                "署名済み配布版の修復は開始しません。開発用Nodeの指定とLite用Wranglerを確認してください。",
                gr.update(visible=False, interactive=False),
            )
        manager = (
            manager_factory()
            if manager_factory is not None
            else UpdateManager(cleanup_old_archives=False)
        )
        repair_mode = (
            manager.runtime_repair_mode()
            if hasattr(manager, "runtime_repair_mode")
            else "signed_update_required"
        )
        if repair_mode == "legacy_update_host_migration_required":
            return (
                "### 画面から新しい更新方式へ移行できます\n\n"
                "「新しい更新方式へ移行」を押したあと、Nexus Arkを通常どおり終了してください。"
                "終了後にランチャーが切り替わります。別の移行状況ウィンドウで完了を確認してから、同じStart.batで起動し、"
                "もう一度「状態を確認」を押します。完全パッケージのダウンロードは不要です。",
                gr.update(
                    value="新しい更新方式へ移行",
                    visible=True,
                    interactive=True,
                ),
            )
        if repair_mode == "runtime_bootstrap_required":
            return (
                "### 署名済みのLite準備ツールを導入できます\n\n"
                "現在のNexus Arkと組み合わせが確認されたNode／Wranglerだけを取得します。"
                "Cloudflare、AI、設定、記憶は変更しません。",
                gr.update(
                    value="署名済み準備ツールを導入",
                    visible=True,
                    interactive=True,
                ),
            )
        if repair_mode == "ready":
            return (
                "### ✅ Liteの準備ツールは導入済みです\n\n"
                "「状態を確認」を押して表示を更新してください。",
                gr.update(visible=False, interactive=False),
            )
        if not manager.is_configured():
            return (
                "### ⚠️ 修復用の更新情報を確認できません\n\n"
                "最新版の完全パッケージを別フォルダへ展開し、画面の移行案内を確認してください。",
                gr.update(visible=False, interactive=False),
            )
        if hasattr(manager, "check_for_updates_result"):
            result = manager.check_for_updates_result()
            state = str(result.get("state") or "check_failed")
            new_version = result.get("version")
            message = "最新バージョンを使用中です。"
        else:
            new_version, message = manager.check_for_updates()
            state = "available" if new_version else "no_update"
        if state in {"check_failed", "not_configured"}:
            return (
                "### ❌ 修復用の更新確認を完了できませんでした\n\n"
                "通信状態を確認して再試行してください。runtimeや設定は変更していません。",
                gr.update(visible=False, interactive=False),
            )
        if state == "no_update" or not new_version:
            return (
                "### ℹ️ 適用できる新しい署名済み更新はありません\n\n"
                f"{html.escape(str(message))}\n\n"
                "修復が必要なままの場合は、公式配布パッケージを同じ場所へ入れ直してください。"
                "同一versionの配布物は差し替えません。",
                gr.update(visible=False, interactive=False),
            )
        return (
            f"### ✨ 署名済み更新候補 v{html.escape(str(new_version))} があります\n\n"
            "適用時にruntime付き更新であることを再検証します。合格した場合だけ、"
            "app・Python環境・Liteの準備ツールを一括更新し、失敗時は旧世代へ戻ります。"
            "更新データの通信以外にCloudflare資源や会話APIを使わず、設定と記憶を引き継ぎます。",
            gr.update(visible=True, interactive=True),
        )
    except Exception as exc:
        logger.error("Lite runtime repair check failed: %s", type(exc).__name__)
        return (
            "### ❌ 修復用の更新確認に失敗しました\n\n"
            "通信状態を確認して、もう一度お試しください。runtimeや設定は変更していません。",
            gr.update(visible=False, interactive=False),
        )


def handle_lite_runtime_repair_apply(*, manager_factory=None):
    """runtime付き署名bundleだけを通常の原子更新hostへ渡す。"""

    from . import UpdateManager, lite_cloud_setup, logger

    try:
        if lite_cloud_setup.bundled_runtime_status().get("runtime_source") == "development":
            return (
                "### ℹ️ 開発用環境はソース版の手順で確認してください\n\n"
                "署名済み配布版の修復は開始しません。開発用Nodeの指定とLite用Wranglerを確認してください。"
            )
        manager = (
            manager_factory()
            if manager_factory is not None
            else UpdateManager(cleanup_old_archives=False)
        )
        repair_mode = (
            manager.runtime_repair_mode()
            if hasattr(manager, "runtime_repair_mode")
            else "signed_update_required"
        )
        if repair_mode == "legacy_update_host_migration_required":
            success, _message = manager.prepare_legacy_update_host_migration()
            if success:
                return (
                    "### ✅ 新しい更新方式への移行を準備しました\n\n"
                    "Nexus Arkを通常どおり終了してください。終了後に自動で切り替わります。"
                    "別の移行状況ウィンドウで完了を確認してから、同じStart.batで起動し、もう一度「状態を確認」を押してください。"
                )
            return (
                "### ❌ 移行の準備中にエラーが発生しました\n\n"
                "移行はまだ始まっていないため、Nexus Arkを終了する必要はありません。"
                "「状態を確認」からもう一度進めても同じ表示になる場合は、"
                "次のNexus Ark更新を確認してください。"
            )
        if repair_mode == "runtime_bootstrap_required":
            success, _message = manager.bootstrap_bound_runtime()
            if success:
                return (
                    "### ✅ 署名済みのLite準備ツールを導入しました\n\n"
                    "続けて「状態を確認」を押し、「準備済み」になったことを確認してください。"
                    "Cloudflare、AI、設定、記憶は変更していません。"
                )
            return (
                "### ❌ Lite準備ツールを安全に導入できませんでした\n\n"
                "現在の環境は変更していません。Nexus Arkを再起動してから、"
                "もう一度状態を確認してください。"
            )
        success, _message = manager.download_and_apply(require_runtime=True)
        if success:
            import platform as _platform

            if _platform.system() != "Windows":
                manager.trigger_restart()
            return (
                "### 🔁 署名済み修復データを準備しました\n\n"
                "app・Python環境・Liteの準備ツールを一括確認して再起動します。"
                "このタブは復帰後に自動で再読み込みされます。"
            )
        return (
            "### ❌ 修復を開始できませんでした\n\n"
            "runtime付きの署名済み更新を完全に準備できなかったため、現在の環境は変更していません。"
        )
    except Exception as exc:
        logger.error("Lite runtime repair apply failed: %s", type(exc).__name__)
        return (
            "### ❌ 修復を安全に完了できませんでした\n\n"
            "現在の環境を使い続け、Nexus Arkを再起動してから状態を確認してください。"
        )
