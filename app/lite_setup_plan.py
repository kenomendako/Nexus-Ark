"""Liteの資源候補・取込条件とWrangler設定の組み立て。通信やファイル操作は行わない。"""
import copy
import hashlib
import json
import re
from typing import Any, Mapping, Optional
from urllib.parse import urlsplit

from lite_cloud_schedules import LiteCloudSetupError


def _safe_accounts(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    accounts: list[dict[str, str]] = []
    for item in value:
        if not isinstance(item, Mapping):
            continue
        account_id = str(item.get("id") or "").strip()
        if not account_id:
            continue
        accounts.append({"id": account_id, "name": str(item.get("name") or "").strip()})
    return accounts


def _safe_d1(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    return [
        {"id": str(item.get("uuid") or item.get("id") or "").strip(), "name": str(item.get("name") or "").strip()}
        for item in value
        if isinstance(item, Mapping) and (item.get("uuid") or item.get("id"))
    ]


def _safe_kv(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    return [
        {"id": str(item.get("id") or "").strip(), "name": str(item.get("title") or item.get("name") or "").strip()}
        for item in value
        if isinstance(item, Mapping) and item.get("id")
    ]


def _validated_worker_url(value: str, worker_name: str) -> str:
    url = str(value or "").strip().rstrip("/")
    parsed = urlsplit(url)
    host = str(parsed.hostname or "").lower()
    expected_prefix = f"{str(worker_name or '').strip().lower()}."
    if (
        parsed.scheme != "https"
        or not host
        or parsed.username
        or parsed.password
        or parsed.port is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or not expected_prefix.strip(".")
        or not host.startswith(expected_prefix)
        or not host.endswith(".workers.dev")
    ):
        raise LiteCloudSetupError(
            "Lite公開URLは確認したWorker名で始まるhttps://…workers.dev形式を入力してください。",
            failure_code="worker_url_invalid",
        )
    return url


def _safe_manually_confirmed_account(value: Any, *, account_pattern) -> Optional[dict[str, str]]:
    """公式Dashboardで照合済みのaccountだけを手動復旧候補として受け付ける。"""

    if not isinstance(value, Mapping):
        return None
    account_id = str(value.get("id") or "").strip().lower()
    name = str(value.get("name") or "").strip()
    if not account_pattern.fullmatch(account_id):
        return None
    if not name or len(name) > 100:
        return None
    return {"id": account_id, "name": name}


def classify_resource_inventory(
    *,
    account: Mapping[str, Any],
    d1_databases: list[Mapping[str, Any]],
    kv_namespaces: list[Mapping[str, Any]],
    workers: list[Mapping[str, Any]],
    resource_name: str,
    expected: Optional[Mapping[str, Any]] = None,
    name_pattern,
) -> dict[str, Any]:
    """account内の候補資源を、名前だけで暗黙採用せず4分類する。"""

    if not name_pattern.fullmatch(str(resource_name or "")):
        raise LiteCloudSetupError(
            "Lite用クラウドの資源名が不正です。",
            failure_code="resource_name_invalid",
        )
    expected = expected if isinstance(expected, Mapping) else {}
    expected_d1_id = str(expected.get("d1_id") or "")
    expected_kv_id = str(expected.get("kv_id") or "")
    d1_name_matches = [
        dict(item) for item in d1_databases if str(item.get("name") or "") == resource_name
    ]
    kv_name_matches = [
        dict(item) for item in kv_namespaces if str(item.get("name") or "") == resource_name
    ]
    # 新規候補の衝突診断は名前、既存取込は保存済みresource IDを正本にする。
    # D1／KVの実資源名がWorker名と異なっていても、IDが一致すれば暗黙推測せず
    # 選択済み資源として扱える。
    d1_matches = (
        [dict(item) for item in d1_databases if str(item.get("id") or "") == expected_d1_id]
        if expected_d1_id
        else d1_name_matches
    )
    kv_matches = (
        [dict(item) for item in kv_namespaces if str(item.get("id") or "") == expected_kv_id]
        if expected_kv_id
        else kv_name_matches
    )
    worker_matches = [dict(item) for item in workers if str(item.get("name") or "") == resource_name]
    matches = {"d1": d1_matches, "kv": kv_matches, "worker": worker_matches}

    duplicate = any(len(items) > 1 for items in matches.values())
    mismatch = False
    expected_account_id = str(expected.get("account_id") or "")
    if expected_account_id and expected_account_id != str(account.get("id") or ""):
        mismatch = True
    if expected_d1_id and not d1_matches and d1_name_matches:
        mismatch = True
    if expected_kv_id and not kv_matches and kv_name_matches:
        mismatch = True
    expected_deployment_id = str(expected.get("worker_deployment_id") or "")
    if (
        expected_deployment_id
        and worker_matches
        and expected_deployment_id != str(worker_matches[0].get("deployment_id") or "")
    ):
        mismatch = True

    present_count = sum(bool(items) for items in matches.values())
    if duplicate or mismatch:
        classification = "resource_collision"
        state = "resource_collision"
        failure_code = "resource_collision_detected"
    elif present_count == 0:
        classification = "unset"
        state = "mode_selected"
        failure_code = None
    elif present_count == 3:
        classification = "existing"
        state = "resource_plan_ready"
        failure_code = None
    else:
        classification = "partial_resources"
        state = "partial_resources"
        failure_code = "partial_resources_detected"

    return {
        "state": state,
        "classification": classification,
        "failure_code": failure_code,
        "account": {"id": str(account.get("id") or ""), "name": str(account.get("name") or "")},
        "resource_name": resource_name,
        "resources": {
            key: (items[0] if len(items) == 1 else None) for key, items in matches.items()
        },
        "match_counts": {key: len(items) for key, items in matches.items()},
        "external_changes_enabled": False,
        "secret_gate_state": "ready",
    }


def build_resource_plan(*, mode: str, diagnostic: Mapping[str, Any], modes, default_name, d1_binding, kv_binding, digest) -> dict[str, Any]:
    """読み取り結果から新規／取込計画を作る。外部変更は常に無効のまま。"""

    if mode not in modes:
        raise LiteCloudSetupError("方式を選んでください。", failure_code="operation_record_schema_invalid")
    classification = str(diagnostic.get("classification") or "")
    if mode == "new" and classification != "unset":
        raise LiteCloudSetupError(
            "既存または部分的な資源があるため、新規作成計画には進めません。",
            failure_code="new_plan_requires_unset_resources",
        )
    if mode == "import" and classification != "existing":
        raise LiteCloudSetupError(
            "3種類の既存資源を確認できないため、取込計画には進めません。",
            failure_code="import_plan_requires_existing_resources",
        )
    account = diagnostic.get("account") if isinstance(diagnostic.get("account"), Mapping) else {}
    resources = diagnostic.get("resources") if isinstance(diagnostic.get("resources"), Mapping) else {}
    resource_name = str(diagnostic.get("resource_name") or default_name)
    plan = {
        "state": "resource_plan_ready",
        "mode": mode,
        "account": {"id": str(account.get("id") or ""), "name": str(account.get("name") or "")},
        "worker": resources.get("worker") if mode == "import" else {"name": resource_name},
        "d1": resources.get("d1") if mode == "import" else {"name": resource_name},
        "kv": resources.get("kv") if mode == "import" else {"name": resource_name},
        "bindings": {"d1": d1_binding, "kv": kv_binding},
        "failure_code": None,
        "external_changes_enabled": False,
        "commands": [],
        "notice": "この計画は確認用です。Cloudflare資源は変更されません。",
    }
    plan["plan_digest"] = digest(plan)
    return plan


def _resource_plan_contract(plan: Mapping[str, Any], *, default_name) -> dict[str, Any]:
    """実行中も変化しない資源計画の識別項目だけを正規化する。"""
    account = plan.get("account") if isinstance(plan.get("account"), Mapping) else {}
    worker = plan.get("worker") if isinstance(plan.get("worker"), Mapping) else {}
    d1 = plan.get("d1") if isinstance(plan.get("d1"), Mapping) else {}
    kv = plan.get("kv") if isinstance(plan.get("kv"), Mapping) else {}
    bindings = plan.get("bindings") if isinstance(plan.get("bindings"), Mapping) else {}
    return {
        "mode": str(plan.get("mode") or ""),
        "account_id": str(account.get("id") or "").strip(),
        "worker_name": str(worker.get("name") or default_name).strip(),
        "d1_name": str(d1.get("name") or default_name).strip(),
        "kv_name": str(kv.get("name") or default_name).strip(),
        "d1_binding": str(bindings.get("d1") or ""),
        "kv_binding": str(bindings.get("kv") or ""),
        "worker_url": str(plan.get("worker_url") or "").strip().rstrip("/"),
    }


def resource_plan_digest(plan: Mapping[str, Any], *, contract_for) -> str:
    contract = contract_for(plan)
    canonical = json.dumps(contract, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_existing_resource_import(
    *,
    diagnostic: Mapping[str, Any],
    selected_d1_id: str,
    selected_kv_id: str,
    worker_bindings: Mapping[str, Any],
    d1_schema_version: Optional[int],
    d1_binding, kv_binding, schema_version,
) -> dict[str, Any]:
    """既存資源をaccount／ID／binding／schemaの組で検証する。"""

    if diagnostic.get("classification") != "existing":
        raise LiteCloudSetupError(
            "既存資源3種類が揃っていません。", failure_code="existing_resource_mismatch"
        )
    resources = diagnostic.get("resources") if isinstance(diagnostic.get("resources"), Mapping) else {}
    d1 = resources.get("d1") if isinstance(resources.get("d1"), Mapping) else {}
    kv = resources.get("kv") if isinstance(resources.get("kv"), Mapping) else {}
    worker = resources.get("worker") if isinstance(resources.get("worker"), Mapping) else {}
    if (
        str(d1.get("id") or "") != str(selected_d1_id or "")
        or str(kv.get("id") or "") != str(selected_kv_id or "")
        or str(worker.get("name") or "") != str(diagnostic.get("resource_name") or "")
    ):
        raise LiteCloudSetupError(
            "選択した既存資源IDが診断結果と一致しません。",
            failure_code="existing_resource_mismatch",
        )
    expected_bindings = {
        d1_binding: ("d1", str(selected_d1_id)),
        kv_binding: ("kv", str(selected_kv_id)),
    }
    for binding, (resource_type, resource_id) in expected_bindings.items():
        value = worker_bindings.get(binding)
        if not isinstance(value, Mapping) or (
            str(value.get("type") or "") != resource_type
            or str(value.get("id") or "") != resource_id
        ):
            raise LiteCloudSetupError(
                "既存Workerの必須bindingが一致しません。",
                failure_code="existing_binding_mismatch",
            )
    if not isinstance(d1_schema_version, int):
        raise LiteCloudSetupError(
            "既存D1のschemaを確認できません。", failure_code="existing_schema_unknown"
        )
    if d1_schema_version > schema_version:
        raise LiteCloudSetupError(
            "既存D1はこの本体より新しいschemaです。", failure_code="existing_schema_newer"
        )
    return {
        "state": "resources_ready",
        "mode": "import",
        "account": dict(diagnostic.get("account") or {}),
        "worker": dict(worker),
        "d1": dict(d1),
        "kv": dict(kv),
        "bindings": {
            "d1": d1_binding,
            "kv": kv_binding,
        },
        "d1_schema_version": d1_schema_version,
        "schema_state": (
            "ready" if d1_schema_version == schema_version else "migration_required"
        ),
        "failure_code": None,
        "external_changes_enabled": False,
    }


def render_wrangler_config(
    plan, template, *, allowed_origin, build_id, assets_directory, default_name,
    name_pattern, d1_binding, kv_binding, required_secrets,
) -> tuple[dict, str]:
    """入力値と固定bindingを検証し、テンプレートのコピーと保存用JSONを返す。"""
    resources = {
        key: plan.get(key) if isinstance(plan.get(key), Mapping) else {}
        for key in ("worker", "d1", "kv")
    }
    worker_name = str(resources["worker"].get("name") or default_name)
    d1_name = str(resources["d1"].get("name") or "")
    d1_id = str(resources["d1"].get("id") or "")
    kv_id = str(resources["kv"].get("id") or "")
    parsed_origin = urlsplit(str(allowed_origin or ""))
    normalized_assets_directory = str(assets_directory or "").replace("\\", "/")
    if (
        not template
        or not name_pattern.fullmatch(worker_name)
        or not d1_name
        or not d1_id
        or not kv_id
        or parsed_origin.scheme != "https"
        or not parsed_origin.netloc
        or parsed_origin.path not in {"", "/"}
        or parsed_origin.query
        or parsed_origin.fragment
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,99}", str(build_id or ""))
        or not (
            normalized_assets_directory == "./public"
            or re.fullmatch(
                r"\.\./\.\./cache/lite_cloud_setup/"
                r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/public",
                normalized_assets_directory,
            )
        )
    ):
        raise LiteCloudSetupError(
            "実運用設定の入力値が不正です。", failure_code="runtime_config_invalid"
        )
    config = copy.deepcopy(template)
    config["name"] = worker_name
    d1_bindings = config.get("d1_databases")
    kv_bindings = config.get("kv_namespaces")
    config_vars = config.get("vars")
    secret_contract = config.get("secrets")
    if (
        not isinstance(d1_bindings, list)
        or len(d1_bindings) != 1
        or not isinstance(d1_bindings[0], Mapping)
        or d1_bindings[0].get("binding") != d1_binding
        or not isinstance(kv_bindings, list)
        or len(kv_bindings) != 1
        or not isinstance(kv_bindings[0], Mapping)
        or kv_bindings[0].get("binding") != kv_binding
        or not isinstance(config_vars, dict)
        or not isinstance(secret_contract, Mapping)
        or tuple(secret_contract.get("required") or ()) != required_secrets
        or not isinstance(config.get("assets"), Mapping)
        or not isinstance(config.get("triggers"), Mapping)
    ):
        raise LiteCloudSetupError(
            "example設定の固定bindingが不正です。", failure_code="runtime_config_invalid"
        )
    d1_bindings[0]["database_name"] = d1_name
    d1_bindings[0]["database_id"] = d1_id
    kv_bindings[0]["id"] = kv_id
    config_vars["LITE_ALLOWED_ORIGIN"] = str(allowed_origin).rstrip("/")
    config_vars["BUILD_ID"] = str(build_id)
    config["assets"]["directory"] = normalized_assets_directory
    content = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    if "REPLACE_WITH_" in content:
        raise LiteCloudSetupError(
            "実運用設定に未置換項目があります。", failure_code="runtime_config_invalid"
        )
    return config, content
