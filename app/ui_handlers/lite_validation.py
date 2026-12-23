"""Lite初回設定の入力正規化と接続先の比較。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _lite_cloud_setup_normalize_public_url(value, worker_name):
    """Cloudflareの公開名、または完全URLを確認済みWorker URLへ正規化する。"""

    from . import lite_cloud_setup, re

    entered = str(value or "").strip()
    if not entered:
        raise lite_cloud_setup.LiteCloudSetupError(
            "Cloudflareで登録した公開名を入力してください。",
            failure_code="workers_dev_subdomain_required",
        )
    if "://" in entered:
        return entered.rstrip("/")
    public_name = entered.lower()
    if public_name.endswith(".workers.dev"):
        public_name = public_name.removesuffix(".workers.dev")
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", public_name):
        raise lite_cloud_setup.LiteCloudSetupError(
            "CloudflareのSubdomain（例: my-subdomain.workers.dev）を入力してください。",
            failure_code="workers_dev_subdomain_invalid",
        )
    worker = str(worker_name or "").strip()
    if not worker:
        raise lite_cloud_setup.LiteCloudSetupError(
            "Lite用クラウドの名前を確認できません。計画を作り直してください。",
            failure_code="worker_url_confirmation_mismatch",
        )
    return f"https://{worker}.{public_name}.workers.dev"


def _lite_cloud_setup_normalize_connection_url(value):
    """接続先比較用に、秘密値を含まないWorker URLだけを正規化する。"""

    from . import urlsplit

    candidate = str(value or "").strip()
    parsed = urlsplit(candidate)
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        return ""
    return candidate.rstrip("/")


def _lite_cloud_setup_normalize_config_path(value):
    """初回準備の実運用設定パスを比較用に正規化する。"""

    from . import Path

    candidate = str(value or "").strip().replace("\\", "/")
    relative = Path(candidate)
    if (
        not candidate.startswith("cloud/lite-relay/")
        or relative.is_absolute()
        or ".." in relative.parts
        or relative.suffix not in {".json", ".jsonc"}
        or ".example." in relative.name
    ):
        return ""
    return candidate


def _lite_cloud_setup_connection_conflicts_with_operation(settings, operation):
    """既存の別接続や手動設定を、古いoperationで上書きしないためのguard。"""

    from . import (
        _LITE_CLOUD_SETUP_DEFAULT_WRANGLER_CONFIG_PATH,
        _lite_cloud_setup_normalize_config_path,
        _lite_cloud_setup_normalize_connection_url,
    )

    current = settings if isinstance(settings, dict) else {}
    current_url_raw = str(current.get("worker_url") or "").strip()
    current_path_raw = str(current.get("wrangler_config_path") or "").strip()
    operation_url = _lite_cloud_setup_normalize_connection_url(operation.get("worker_url"))
    operation_path = _lite_cloud_setup_normalize_config_path(operation.get("config_path"))
    current_url = _lite_cloud_setup_normalize_connection_url(current_url_raw)
    current_path = _lite_cloud_setup_normalize_config_path(current_path_raw)

    if current_url_raw and current_url != operation_url:
        return True
    if current_path_raw and current_path != _LITE_CLOUD_SETUP_DEFAULT_WRANGLER_CONFIG_PATH:
        if current_path != operation_path:
            return True
    return False


def _lite_cloud_setup_ui_connection_conflicts(current_values, saved_values):
    """未保存の手動入力を、成功した初回準備のUI同期で巻き戻さない。"""

    from . import (
        _LITE_CLOUD_SETUP_DEFAULT_WRANGLER_CONFIG_PATH,
        _lite_cloud_setup_normalize_config_path,
        _lite_cloud_setup_normalize_connection_url,
    )

    current_url, current_owner, current_signing, current_path = current_values
    saved_url, saved_owner, saved_signing, saved_path = saved_values
    current_url_raw = str(current_url or "").strip()
    current_path_raw = str(current_path or "").strip().replace("\\", "/")
    normalized_current_url = _lite_cloud_setup_normalize_connection_url(current_url_raw)
    normalized_current_path = _lite_cloud_setup_normalize_config_path(current_path_raw)
    if current_url_raw and normalized_current_url != saved_url:
        return True
    if str(current_owner or "").strip() and str(current_owner).strip() != saved_owner:
        return True
    if str(current_signing or "").strip() and str(current_signing).strip() != saved_signing:
        return True
    if current_path_raw and normalized_current_path != _LITE_CLOUD_SETUP_DEFAULT_WRANGLER_CONFIG_PATH:
        if normalized_current_path != saved_path:
            return True
    return False
