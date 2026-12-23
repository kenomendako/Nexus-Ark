"""Lite初回セットアップの保存項目、確認条件、未公開版の照合。"""
from pathlib import Path
import re
from typing import Any, Mapping, Optional

from lite_cloud_schedules import LiteCloudSetupError


def _safe_resource(value: Any, *, name_key: str, id_key: str) -> Optional[dict[str, str]]:
    if not isinstance(value, Mapping):
        return None
    name = str(value.get(name_key) or "").strip()
    resource_id = str(value.get(id_key) or "").strip()
    if not name and not resource_id:
        return None
    return {name_key: name, id_key: resource_id}


def _safe_worker(value: Any) -> Optional[dict[str, str]]:
    if not isinstance(value, Mapping):
        return None
    safe = {
        "name": str(value.get("name") or "").strip(),
        "deployment_id": str(value.get("deployment_id") or "").strip(),
        "version_id": str(value.get("version_id") or "").strip(),
    }
    return safe if any(safe.values()) else None


def sanitize_setup_operation(
    operation: Mapping[str, Any], *, now, safe_worker, safe_resource,
    operation_id_pattern, states, modes, failure_codes, schema_version, d1_binding, kv_binding,
) -> dict[str, Any]:
    """操作記録を明示allowlistへ縮退し、秘密や絶対パスを保存しない。"""

    operation_id = str(operation.get("operation_id") or "").lower()
    if not operation_id_pattern.fullmatch(operation_id):
        raise LiteCloudSetupError(
            "初回セットアップの操作IDが不正です。",
            failure_code="operation_record_schema_invalid",
        )
    state = str(operation.get("state") or "not_started")
    if state not in states:
        raise LiteCloudSetupError(
            "初回セットアップの状態が不正です。",
            failure_code="operation_record_state_invalid",
        )
    mode = str(operation.get("mode") or "")
    if mode and mode not in modes:
        raise LiteCloudSetupError(
            "初回セットアップの方式が不正です。",
            failure_code="operation_record_schema_invalid",
        )
    config_path = str(operation.get("config_path") or "").replace("\\", "/").strip()
    if config_path and (
        Path(config_path).is_absolute()
        or re.match(r"^[A-Za-z]:/", config_path)
        or ".." in Path(config_path).parts
    ):
        raise LiteCloudSetupError(
            "設定ファイルはプロジェクト相対パスで記録してください。",
            failure_code="operation_record_schema_invalid",
        )
    failure_code = str(operation.get("failure_code") or "")
    if failure_code and failure_code not in failure_codes:
        failure_code = "operation_record_schema_invalid"

    account = operation.get("account") if isinstance(operation.get("account"), Mapping) else {}
    bindings = operation.get("bindings") if isinstance(operation.get("bindings"), Mapping) else {}
    worker = safe_worker(operation.get("worker"))
    d1 = safe_resource(operation.get("d1"), name_key="name", id_key="id")
    kv = safe_resource(operation.get("kv"), name_key="name", id_key="id")
    setup_tag = str(operation.get("setup_tag") or "").strip()
    if setup_tag and not re.fullmatch(r"nexus-ark-setup-[a-f0-9]{12}", setup_tag):
        setup_tag = ""
    safe: dict[str, Any] = {
        "schema_version": schema_version,
        "operation_id": operation_id,
        "created_at": str(operation.get("created_at") or now()),
        "updated_at": str(operation.get("updated_at") or now()),
        "state": state,
        "mode": mode or None,
        "account": {
            "id": str(account.get("id") or "").strip(),
            "name": str(account.get("name") or "").strip(),
        },
        "worker": worker,
        "d1": d1,
        "kv": kv,
        "bindings": {
            "d1": d1_binding if bindings.get("d1") == d1_binding else "",
            "kv": kv_binding if bindings.get("kv") == kv_binding else "",
        },
        "d1_schema_version": (
            int(operation.get("d1_schema_version"))
            if isinstance(operation.get("d1_schema_version"), int)
            else None
        ),
        "worker_url": str(operation.get("worker_url") or "").strip(),
        "version_id": str(operation.get("version_id") or "").strip(),
        "completed_steps": [
            str(step) for step in operation.get("completed_steps", []) if isinstance(step, str)
        ],
        "failed_step": str(operation.get("failed_step") or ""),
        "failure_code": failure_code or None,
        "config_path": config_path or None,
        "last_remote_check_at": str(operation.get("last_remote_check_at") or "") or None,
        "can_rollback_worker": bool(operation.get("can_rollback_worker", False)),
        "credential_profile_id": str(operation.get("credential_profile_id") or "").strip(),
        "model_id": str(operation.get("model_id") or "").strip()[:200],
        "resource_plan_digest": str(operation.get("resource_plan_digest") or "").strip(),
        "setup_tag": setup_tag,
    }
    return safe


def _setup_version_tag(operation_id: str) -> str:
    compact = str(operation_id or "").lower().replace("-", "")
    if not re.fullmatch(r"[a-f0-9]{32}", compact):
        raise LiteCloudSetupError(
            "初回セットアップの操作IDから照合タグを作れません。",
            failure_code="operation_record_schema_invalid",
        )
    return f"nexus-ark-setup-{compact[:12]}"


def _uuid_identifier(value: Any) -> str:
    candidate = str(value or "").strip().lower()
    return candidate if re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
        candidate,
    ) else ""


def confirmed_external_operation(
    operation: Mapping[str, Any], *, confirmed_operation_id: str, confirmed_resource_plan_digest: str,
    confirmed_account_id: str, allow_external_changes: bool, sanitize, plan_digest,
) -> dict[str, Any]:
    if not allow_external_changes:
        raise LiteCloudSetupError(
            "Cloudflareへ変更を行う確認が必要です。",
            failure_code="external_changes_confirmation_required",
        )
    current = sanitize(operation)
    if str(confirmed_operation_id or "") != current["operation_id"]:
        raise LiteCloudSetupError(
            "確認した操作IDと実行対象が一致しません。",
            failure_code="operation_confirmation_mismatch",
        )
    saved_digest = str(current.get("resource_plan_digest") or "")
    actual_digest = plan_digest(current)
    if (
        not saved_digest
        or str(confirmed_resource_plan_digest or "") != saved_digest
        or actual_digest != saved_digest
    ):
        raise LiteCloudSetupError(
            "確認した資源計画と実行対象が一致しません。もう一度計画を確認してください。",
            failure_code="resource_plan_confirmation_mismatch",
        )
    account_id = str((current.get("account") or {}).get("id") or "")
    if not account_id or str(confirmed_account_id or "") != account_id:
        raise LiteCloudSetupError(
            "確認したCloudflareアカウントと実行対象が一致しません。",
            failure_code="account_confirmation_mismatch",
        )
    return current


def matching_version_ids(payload: Any, expected_tag: str, *, uuid_identifier) -> list[str]:
    """同じIDでも複数件の一致は曖昧なので、件数をそのまま呼び出し側へ返す。"""
    if not isinstance(payload, (list, Mapping)):
        raise LiteCloudSetupError(
            "Cloudflareの照合結果が不正です。外部変更は行っていません。",
            failure_code="version_reconciliation_required",
        )
    records = payload if isinstance(payload, list) else payload.get("versions", [])
    matches: list[str] = []
    if isinstance(records, list):
        for record in records:
            if not isinstance(record, Mapping):
                continue
            annotations = record.get("annotations")
            annotation_tag = (
                str(annotations.get("workers/tag") or "")
                if isinstance(annotations, Mapping)
                else ""
            )
            legacy_tag = str(record.get("tag") or "")
            if annotation_tag and legacy_tag and annotation_tag != legacy_tag:
                continue
            effective_tag = annotation_tag or legacy_tag
            if effective_tag != expected_tag:
                continue
            version_id = uuid_identifier(record.get("id") or record.get("version_id"))
            if version_id:
                matches.append(version_id)
    return matches
