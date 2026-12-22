"""会話送信の永続receiptと実行権をroom単位で管理する。

このモジュールは生成処理やログ投影を行わず、受理された送信IDの同一性、
fencing用のattempt、状態遷移のCASだけを所有する。読み書きは1つの台帳に
対する短いfile lock下で行い、ネットワークやLLMをlock内へ持ち込まない。
"""

from __future__ import annotations

import copy
import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import psutil
except ImportError:  # pragma: no cover - optional runtime dependency
    psutil = None  # type: ignore[assignment]

from file_lock_utils import _atomic_json_write, locked_file


SCHEMA_VERSION = 1
DEFAULT_MAX_RECEIPTS = 10_000
DEFAULT_MAX_BYTES = 16 * 1024 * 1024

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,200}$")
_FINGERPRINT_MAX_LENGTH = 512
_CONTEXT_MAX_LENGTH = 256
_NONTERMINAL_STATES = frozenset(
    {
        "accepted",
        "user_saved",
        "running",
        "response_ready",
        "postprocessing",
        "outcome_unknown",
    }
)
_STATES = frozenset(
    {
        "accepted",
        "user_saved",
        "running",
        "response_ready",
        "postprocessing",
        "completed",
        "interrupted",
        "outcome_unknown",
        "failed",
        "cancelled",
    }
)
_TERMINAL_STATES = frozenset({"completed", "interrupted", "outcome_unknown", "failed", "cancelled"})
_RECOVERY_ACTION_KINDS = frozenset({"restart", "continue", "projection"})
_CONTINUE_ACK_STATES = frozenset(
    {"accepted", "user_saved", "failed", "running", "postprocessing", "outcome_unknown"}
)
# 準備済み応答は継続の開始時だけ許可し、承認済みのまま投影可能な状態には残さない。
_CONTINUE_STATES = _CONTINUE_ACK_STATES | {"response_ready"}
_INSTRUMENTATION_VERSIONS = frozenset({"opaque-agent-v1", "opaque-agent-v2-prestart"})
_RESTART_INSTRUMENTATION = "opaque-agent-v2-prestart"
_OWNER_PRINCIPAL = "owner"
_IMMUTABLE_FIELDS = frozenset(
    {
        "request_id",
        "recovery_context",
        "fingerprint",
        "manifest",
        "attempt_id",
        "revision",
        "created_at",
        "accepted_at",
        "updated_at",
        "continuation_acknowledged",
        "continuation_action_id",
        "continuation_acknowledged_at",
        "continuation_principal",
    }
)
_CONTEXT_CACHE: dict[str, tuple[str, bool]] = {}
_CONTEXT_CACHE_GUARD = threading.RLock()
_OWNER_INSTANCE = uuid.uuid4().hex


class ChatExecutionError(ValueError):
    """台帳操作を安全側で停止したことを表すコード付きエラー。

    第2引数の数値はstore内部の簡潔なstatus指定として受け入れる。
    """

    def __init__(self, code: str, message: str | int | None = None, *, status_code: int = 409):
        if isinstance(message, int) and not isinstance(message, bool):
            status_code, message = message, None
        self.code = code
        self.status_code = int(status_code)
        super().__init__(message or code)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _json_clone(value: Any, *, code: str = "invalid_receipt_value") -> Any:
    """JSON値だけを受け入れ、入力と台帳の可変参照を分離する。"""
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        return json.loads(encoded)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ChatExecutionError(code, f"JSONで表現できないreceipt値です: {exc}", status_code=422) from exc


def _validate_id(value: Any, field: str = "request_id") -> str:
    if not isinstance(value, str) or not _REQUEST_ID_RE.fullmatch(value):
        raise ChatExecutionError("invalid_request_id" if field == "request_id" else "invalid_resume_action_id", 422)
    return value


def _validate_context(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > _CONTEXT_MAX_LENGTH:
        raise ChatExecutionError("invalid_recovery_context", 422)
    if any(char in value for char in ("/", "\\", "\x00")):
        raise ChatExecutionError("invalid_recovery_context", 422)
    return value


def _validate_fingerprint(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > _FINGERPRINT_MAX_LENGTH:
        raise ChatExecutionError("invalid_fingerprint", 422)
    return value


def _validate_timestamp(value: Any) -> None:
    if not isinstance(value, str) or not value or len(value) > 80:
        raise ChatExecutionError("chat_execution_store_corrupt", 500)


def _validate_owner(value: Any, *, corrupt: bool = False) -> dict[str, Any]:
    error_code = "chat_execution_store_corrupt" if corrupt else "invalid_owner"
    error_status = 500 if corrupt else 422
    if not isinstance(value, dict):
        raise ChatExecutionError(error_code, error_status)
    if set(value) - {"pid", "create_time", "instance"}:
        raise ChatExecutionError(error_code, error_status)
    pid = value.get("pid")
    create_time = value.get("create_time")
    instance = value.get("instance")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        raise ChatExecutionError(error_code, error_status)
    if create_time is not None:
        if isinstance(create_time, bool) or not isinstance(create_time, (int, float)):
            raise ChatExecutionError(error_code, error_status)
    if not isinstance(instance, str) or not instance or len(instance) > 256:
        raise ChatExecutionError(error_code, error_status)
    return _json_clone(value, code=error_code)


def _validate_principal(value: Any, *, corrupt: bool = False) -> str:
    """manifest/actionのprincipalを、曖昧なtruthy値へ丸めず検証する。"""
    error_code = "chat_execution_store_corrupt" if corrupt else "invalid_principal"
    error_status = 500 if corrupt else 422
    if not isinstance(value, str) or not value or len(value) > 256:
        raise ChatExecutionError(error_code, error_status)
    if "\x00" in value or any(char.isspace() for char in value):
        raise ChatExecutionError(error_code, error_status)
    return value


def _validate_bool_field(record: dict[str, Any], field: str) -> None:
    if field in record and not isinstance(record[field], bool):
        raise ChatExecutionError("chat_execution_store_corrupt", 500)


def _validate_action_record(action: Any) -> None:
    """永続actionの形を検証する。壊れたactionは再実行せず台帳全体を停止する。"""
    if not isinstance(action, dict):
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    required = {"request_id", "kind", "principal", "attempt_id", "revision", "created_at"}
    optional = {"updated_at"}
    if set(action) - required - optional or not required.issubset(action):
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    try:
        _validate_id(action["request_id"])
        if not isinstance(action["kind"], str) or action["kind"] not in _RECOVERY_ACTION_KINDS:
            raise ChatExecutionError("chat_execution_store_corrupt", 500)
        _validate_principal(action["principal"], corrupt=True)
    except ChatExecutionError as exc:
        if exc.code != "chat_execution_store_corrupt":
            raise ChatExecutionError("chat_execution_store_corrupt", 500) from exc
        raise
    if not isinstance(action["attempt_id"], str) or not action["attempt_id"] or len(action["attempt_id"]) > 256:
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    if isinstance(action["revision"], bool) or not isinstance(action["revision"], int) or action["revision"] < 1:
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    _validate_timestamp(action["created_at"])
    if "updated_at" in action:
        _validate_timestamp(action["updated_at"])


def _manifest(record: dict[str, Any], *, code: str = "chat_execution_recovery_not_proven") -> dict[str, Any]:
    manifest = record.get("manifest")
    if not isinstance(manifest, dict):
        raise ChatExecutionError(code, 409)
    return manifest


def _manifest_principal(manifest: dict[str, Any], *, code: str = "chat_execution_recovery_not_proven") -> str:
    principal = manifest.get("principal")
    try:
        return _validate_principal(principal)
    except ChatExecutionError as exc:
        raise ChatExecutionError(code, 409) from exc


def current_owner() -> dict[str, Any]:
    """現在processのPID、作成時刻、process内instanceを返す。"""
    create_time: float | None = None
    if psutil is not None:
        try:
            create_time = float(psutil.Process(os.getpid()).create_time())
        except (AttributeError, OSError, ValueError, psutil.Error):
            create_time = None
    return {"pid": os.getpid(), "create_time": create_time, "instance": _OWNER_INSTANCE}


def owner_alive(owner: Any) -> bool | None:
    """ownerのPIDと作成時刻を照合する。

    FalseはPID消失またはPID再利用、Noneはpsutil権限不足など照合不能を表す。
    照合不能を停止理由としてTrueへ丸めない。
    """
    if not isinstance(owner, dict):
        return None
    pid = owner.get("pid")
    expected_create_time = owner.get("create_time")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None
    if expected_create_time is None or isinstance(expected_create_time, bool):
        return None
    try:
        expected = float(expected_create_time)
    except (TypeError, ValueError):
        return None
    if psutil is None:
        return None
    try:
        process = psutil.Process(pid)
        actual = float(process.create_time())
        if abs(actual - expected) > 1e-3:
            return False
        is_running = getattr(process, "is_running", None)
        if callable(is_running) and not is_running():
            return False
        status = getattr(process, "status", None)
        if callable(status) and status() == getattr(psutil, "STATUS_ZOMBIE", "zombie"):
            return False
        return True
    except (psutil.NoSuchProcess, psutil.ZombieProcess):
        return False
    except (psutil.AccessDenied, PermissionError):
        return None
    except (OSError, ValueError, AttributeError):
        return None


def text_regeneration_owner_stopped(record: dict[str, Any]) -> bool:
    """限定再生成は、終了記録かPID消失を必要とする。

    作成時刻の不一致だけでは、生存中PIDを停止証拠にしない。
    PID再利用・照合不能は保留してよい狭い機能として扱う。
    """
    if record.get("owner_released") is True:
        return True
    if owner_alive(record.get("owner")) is not False or psutil is None:
        return False
    try:
        return not psutil.pid_exists(record["owner"]["pid"])
    except (KeyError, TypeError, AttributeError, OSError, psutil.Error):
        return False


def _serialized_size(document: dict[str, Any]) -> int:
    try:
        return len(json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ChatExecutionError("invalid_receipt_value", str(exc), status_code=422) from exc


def _validate_record(record: Any, expected_request_id: str, expected_context: str) -> None:
    if not isinstance(record, dict):
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    required = {
        "request_id",
        "recovery_context",
        "fingerprint",
        "manifest",
        "owner",
        "owner_released",
        "attempt_id",
        "revision",
        "state",
        "created_at",
        "accepted_at",
        "updated_at",
    }
    if not required.issubset(record):
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    if record["request_id"] != expected_request_id:
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    if record["recovery_context"] != expected_context:
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    try:
        _validate_fingerprint(record["fingerprint"])
        _validate_owner(record["owner"], corrupt=True)
    except ChatExecutionError as exc:
        if exc.code != "chat_execution_store_corrupt":
            raise ChatExecutionError("chat_execution_store_corrupt", 500) from exc
        raise
    if not isinstance(record["manifest"], (dict, list, str, int, float, bool, type(None))):
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    if not isinstance(record["owner_released"], bool):
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    if not isinstance(record["attempt_id"], str) or not record["attempt_id"]:
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    if isinstance(record["revision"], bool) or not isinstance(record["revision"], int) or record["revision"] < 1:
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    if not isinstance(record["state"], str) or record["state"] not in _STATES:
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    for name in ("created_at", "accepted_at", "updated_at"):
        _validate_timestamp(record[name])
    if "projection_started" in record and not isinstance(record["projection_started"], bool):
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    if "resume_action_id" in record and record["resume_action_id"] is not None:
        if not isinstance(record["resume_action_id"], str):
            raise ChatExecutionError("chat_execution_store_corrupt", 500)
        try:
            _validate_id(record["resume_action_id"], "resume_action_id")
        except ChatExecutionError as exc:
            raise ChatExecutionError("chat_execution_store_corrupt", 500) from exc
    for flag in ("user_write_started", "generation_started", "continuation_acknowledged"):
        _validate_bool_field(record, flag)
    if "continuation_action_id" in record and record["continuation_action_id"] is not None:
        if not isinstance(record["continuation_action_id"], str):
            raise ChatExecutionError("chat_execution_store_corrupt", 500)
        try:
            _validate_id(record["continuation_action_id"], "resume_action_id")
        except ChatExecutionError as exc:
            raise ChatExecutionError("chat_execution_store_corrupt", 500) from exc
    if "continuation_acknowledged_at" in record:
        _validate_timestamp(record["continuation_acknowledged_at"])
    if "continuation_principal" in record:
        try:
            _validate_principal(record["continuation_principal"], corrupt=True)
        except ChatExecutionError:
            raise ChatExecutionError("chat_execution_store_corrupt", 500)
    if record.get("continuation_acknowledged") is True:
        if record.get("continuation_action_id") is None or record.get("continuation_principal") != _OWNER_PRINCIPAL:
            raise ChatExecutionError("chat_execution_store_corrupt", 500)
        if "continuation_acknowledged_at" not in record:
            raise ChatExecutionError("chat_execution_store_corrupt", 500)
    try:
        _json_clone(record)
    except ChatExecutionError as exc:
        raise ChatExecutionError("chat_execution_store_corrupt", 500) from exc


def _validate_document(document: Any) -> dict[str, Any]:
    if not isinstance(document, dict):
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    allowed_keys = {"schema_version", "recovery_context", "receipts", "recovery_actions"}
    if set(document) - allowed_keys or not {"schema_version", "recovery_context", "receipts"}.issubset(document):
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    if document["schema_version"] != SCHEMA_VERSION:
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    context = document["recovery_context"]
    try:
        _validate_context(context)
    except ChatExecutionError as exc:
        raise ChatExecutionError("chat_execution_store_corrupt", 500) from exc
    receipts = document["receipts"]
    if not isinstance(receipts, dict):
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    for request_id, record in receipts.items():
        if not isinstance(request_id, str) or not _REQUEST_ID_RE.fullmatch(request_id):
            raise ChatExecutionError("chat_execution_store_corrupt", 500)
        _validate_record(record, request_id, context)
    actions = document.get("recovery_actions", {})
    if not isinstance(actions, dict):
        raise ChatExecutionError("chat_execution_store_corrupt", 500)
    for action_id, action in actions.items():
        if not isinstance(action_id, str):
            raise ChatExecutionError("chat_execution_store_corrupt", 500)
        try:
            _validate_id(action_id, "resume_action_id")
        except ChatExecutionError as exc:
            raise ChatExecutionError("chat_execution_store_corrupt", 500) from exc
        _validate_action_record(action)
        if action["request_id"] not in receipts:
            raise ChatExecutionError("chat_execution_store_corrupt", 500)
    # 継続ackは、action台帳との対応まで確認できて初めて「正当なack」とみなす。
    # fieldだけをtruthyにした破損や手編集でroomを解放しない。
    for request_id, record in receipts.items():
        if record.get("continuation_acknowledged") is True:
            action_id = record["continuation_action_id"]
            action = actions.get(action_id)
            manifest = record.get("manifest")
            manifest_principal = manifest.get("principal") if isinstance(manifest, dict) else None
            if (record["owner_released"] is not True or record["state"] not in _CONTINUE_ACK_STATES
                    or not isinstance(manifest, dict)
                    or manifest.get("instrumentation_version") not in _INSTRUMENTATION_VERSIONS
                    or (manifest_principal != _OWNER_PRINCIPAL
                        and not (isinstance(manifest_principal, str) and manifest_principal.startswith("atelier:")))
                    or action is None or action["kind"] != "continue" or action["request_id"] != request_id
                    or action["principal"] != _OWNER_PRINCIPAL or action["attempt_id"] != record["attempt_id"]):
                raise ChatExecutionError("chat_execution_store_corrupt", 500)
    try:
        _json_clone(document)
    except ChatExecutionError as exc:
        raise ChatExecutionError("chat_execution_store_corrupt", 500) from exc
    return document


class ChatExecutionStore:
    """room/metadata/chat_execution.jsonへの短時間RMW facade。"""

    def __init__(
        self,
        room_dir: str | os.PathLike[str],
        max_receipts: int = DEFAULT_MAX_RECEIPTS,
        max_bytes: int = DEFAULT_MAX_BYTES,
    ):
        if isinstance(max_receipts, bool) or not isinstance(max_receipts, int) or max_receipts < 1:
            raise ValueError("max_receipts must be a positive integer")
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 1:
            raise ValueError("max_bytes must be a positive integer")
        self.room_dir = Path(room_dir).expanduser().resolve()
        self.path = self.room_dir / "metadata" / "chat_execution.json"
        if self.path.parent.is_symlink() or self.path.is_symlink() or not self.path.resolve().is_relative_to(self.room_dir):
            raise ChatExecutionError("chat_execution_store_path_invalid", "台帳の保存先が不正です。", status_code=503)
        self.max_receipts = max_receipts
        self.max_bytes = max_bytes
        self._cache_key = str(self.path)

    def _cache_state(self) -> tuple[str, bool] | None:
        with _CONTEXT_CACHE_GUARD:
            return _CONTEXT_CACHE.get(self._cache_key)

    def _cache_set(self, context: str, persisted: bool) -> None:
        with _CONTEXT_CACHE_GUARD:
            _CONTEXT_CACHE[self._cache_key] = (context, persisted)

    def _read_document_locked(self) -> dict[str, Any]:
        try:
            text = self.path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise ChatExecutionError("chat_execution_store_corrupt", str(exc), status_code=500) from exc
        if not text.strip():
            raise ChatExecutionError("chat_execution_store_corrupt", 500)
        try:
            document = json.loads(text)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ChatExecutionError("chat_execution_store_corrupt", str(exc), status_code=500) from exc
        return _validate_document(document)

    def _check_document_context(self, document: dict[str, Any], supplied: str) -> None:
        actual = _validate_context(document["recovery_context"])
        state = self._cache_state()
        if state is not None and state[1] and state[0] != actual:
            raise ChatExecutionError("chat_execution_store_corrupt", 500)
        self._cache_set(actual, True)
        if actual != supplied:
            raise ChatExecutionError("recovery_context_mismatch", 409)

    def _missing_context_for_read(self, supplied: str) -> None:
        state = self._cache_state()
        if state is None:
            generated = str(uuid.uuid4())
            self._cache_set(generated, False)
            state = (generated, False)
        if state[1]:
            raise ChatExecutionError("chat_execution_store_missing", 409)
        if state[0] != supplied:
            raise ChatExecutionError("recovery_context_mismatch", 409)

    def _new_document_for_claim(self, supplied: str) -> dict[str, Any]:
        state = self._cache_state()
        if state is None:
            # Direct claim is allowed to establish the first server-issued context.
            self._cache_set(supplied, False)
        elif state[1]:
            raise ChatExecutionError("chat_execution_store_missing", 409)
        elif state[0] != supplied:
            raise ChatExecutionError("recovery_context_mismatch", 409)
        return {
            "schema_version": SCHEMA_VERSION,
            "recovery_context": supplied,
            "receipts": {},
            "recovery_actions": {},
        }

    def _raise_for_missing_request(self) -> None:
        state = self._cache_state()
        if state is not None and state[1]:
            raise ChatExecutionError("chat_execution_store_missing", 409)
        raise ChatExecutionError("chat_execution_request_not_found", 404)

    def _write_document_locked(self, document: dict[str, Any]) -> None:
        # 旧schema（action台帳導入前）の読み込みは許容し、次回の書込みでだけ
        # recovery_actionsを追加する。GET/contextだけではdomain fileを変更しない。
        candidate = copy.deepcopy(document)
        candidate.setdefault("recovery_actions", {})
        _validate_document(candidate)
        if len(candidate["receipts"]) > self.max_receipts:
            raise ChatExecutionError("chat_execution_store_quota_exceeded", 507)
        if _serialized_size(candidate) > self.max_bytes:
            raise ChatExecutionError("chat_execution_store_quota_exceeded", 507)
        _atomic_json_write(self.path, candidate, indent=2, durable=True)
        self._cache_set(candidate["recovery_context"], True)

    @staticmethod
    def _actions(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
        actions = document.get("recovery_actions", {})
        # _validate_documentが先に実行されているため、ここでのcastは安全。
        return actions  # type: ignore[return-value]

    def _find_replayed_action(
        self,
        document: dict[str, Any],
        request_id: str,
        action_id: str,
        kind: str,
        principal: str,
    ) -> dict[str, Any] | None:
        """同一actionの再送をstate/revision/owner検査より先に処理する。"""
        action = self._actions(document).get(action_id)
        if action is None:
            return None
        if (action["kind"] != kind or action["request_id"] != request_id
                or action["principal"] != principal):
            raise ChatExecutionError("recovery_action_collision", 409)
        record = document["receipts"].get(request_id)
        if record is None:
            raise ChatExecutionError("chat_execution_store_corrupt", 500)
        return record

    @staticmethod
    def _store_action(
        document: dict[str, Any],
        action_id: str,
        *,
        request_id: str,
        kind: str,
        principal: str,
        attempt_id: str,
        revision: int,
    ) -> None:
        actions = document.setdefault("recovery_actions", {})
        if action_id in actions:
            raise ChatExecutionError("recovery_action_collision", 409)
        now = _now()
        actions[action_id] = {
            "request_id": request_id,
            "kind": kind,
            "principal": principal,
            "attempt_id": attempt_id,
            "revision": revision,
            "created_at": now,
        }

    @staticmethod
    def _continuation_ack_valid(document: dict[str, Any], record: dict[str, Any]) -> bool:
        """新規送信のroom解放に使える、検証済みcontinue ackだけを返す。"""
        if record.get("continuation_acknowledged") is not True:
            return False
        if record.get("owner_released") is not True or record["state"] not in _CONTINUE_ACK_STATES:
            return False
        manifest = record.get("manifest")
        if not isinstance(manifest, dict):
            return False
        version = manifest.get("instrumentation_version")
        if version not in _INSTRUMENTATION_VERSIONS:
            return False
        principal = manifest.get("principal")
        if not isinstance(principal, str) or not principal:
            return False
        if principal != _OWNER_PRINCIPAL and not principal.startswith("atelier:"):
            return False
        if record.get("continuation_principal") != _OWNER_PRINCIPAL:
            return False
        action_id = record.get("continuation_action_id")
        if not isinstance(action_id, str):
            return False
        action = document.get("recovery_actions", {}).get(action_id)
        return bool(
            isinstance(action, dict)
            and action.get("kind") == "continue"
            and action.get("request_id") == record["request_id"]
            and action.get("principal") == _OWNER_PRINCIPAL
            and action.get("attempt_id") == record["attempt_id"]
        )

    def _unresolved_records(self, document: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            record
            for record in document["receipts"].values()
            if (
                (record["state"] in _NONTERMINAL_STATES
                 or (record["state"] == "failed"
                     and isinstance(record.get("manifest"), dict)
                     and record["manifest"].get("instrumentation_version") == _RESTART_INSTRUMENTATION))
                and not self._continuation_ack_valid(document, record)
            )
        ]

    @staticmethod
    def _ensure_owner_stopped(record: dict[str, Any], prefix: str) -> None:
        if record.get("owner_released") is True:
            return
        alive = owner_alive(record.get("owner"))
        if alive is True:
            raise ChatExecutionError(f"{prefix}_owner_active", 409)
        if alive is None:
            raise ChatExecutionError(f"{prefix}_owner_unknown", 409)

    @staticmethod
    def _validate_expected_revision(record: dict[str, Any], expected_revision: int) -> None:
        if record["revision"] != expected_revision:
            raise ChatExecutionError("chat_execution_revision_conflict", 409)

    def _document_locked_for_context(self, supplied: str) -> dict[str, Any] | None:
        if self.path.exists():
            document = self._read_document_locked()
            self._check_document_context(document, supplied)
            return document
        self._missing_context_for_read(supplied)
        return None

    def context(self) -> str:
        """永続contextを読む。未作成時はprocess内cacheだけにUUIDを置く。"""
        # 未作成時のcontext取得は読み取り専用に保ち、metadataディレクトリや
        # lock fileも作らない。存在を観測した場合だけlock下で再読する。
        if not self.path.exists():
            # 同processの初回GET同士にも1つの予約世代だけを返す。
            with _CONTEXT_CACHE_GUARD:
                state = self._cache_state()
                if state is not None and state[1]:
                    raise ChatExecutionError("chat_execution_store_missing", 409)
                if state is None:
                    state = (str(uuid.uuid4()), False)
                    self._cache_set(*state)
                return state[0]
        with locked_file(self.path):
            if self.path.exists():
                document = self._read_document_locked()
                actual = document["recovery_context"]
                state = self._cache_state()
                if state is not None and state[1] and state[0] != actual:
                    raise ChatExecutionError("chat_execution_store_corrupt", 500)
                self._cache_set(actual, True)
                return actual
            state = self._cache_state()
            if state is not None and state[1]:
                raise ChatExecutionError("chat_execution_store_missing", 409)
            if state is None:
                state = (str(uuid.uuid4()), False)
                self._cache_set(*state)
            return state[0]

    def get(self, request_id: str, recovery_context: str) -> dict[str, Any] | None:
        request_id = _validate_id(request_id)
        recovery_context = _validate_context(recovery_context)
        if not self.path.exists():
            self._missing_context_for_read(recovery_context)
            return None
        with locked_file(self.path):
            document = self._document_locked_for_context(recovery_context)
            if document is None:
                return None
            record = document["receipts"].get(request_id)
            return None if record is None else copy.deepcopy(record)

    def list_records(self, recovery_context: str) -> list[dict[str, Any]]:
        """room内receiptのsnapshotを返す。読み取りでは台帳を更新しない。"""
        recovery_context = _validate_context(recovery_context)
        if not self.path.exists():
            self._missing_context_for_read(recovery_context)
            return []
        with locked_file(self.path):
            document = self._document_locked_for_context(recovery_context)
            if document is None:
                return []
            return [copy.deepcopy(record) for record in document["receipts"].values()]

    def list_blocking_records(self, recovery_context: str) -> list[dict[str, Any]]:
        """受領claimと同じ、継続承認の証跡を含む排他判定を返す。"""
        recovery_context = _validate_context(recovery_context)
        if not self.path.exists():
            self._missing_context_for_read(recovery_context)
            return []
        with locked_file(self.path):
            document = self._document_locked_for_context(recovery_context)
            return copy.deepcopy(self._unresolved_records(document)) if document is not None else []

    def get_recovery_action(self, action_id: str, recovery_context: str) -> dict[str, Any] | None:
        """action台帳のsnapshotを読む。GETとしてdomain fileへ書き込まない。"""
        action_id = _validate_id(action_id, "resume_action_id")
        recovery_context = _validate_context(recovery_context)
        if not self.path.exists():
            self._missing_context_for_read(recovery_context)
            return None
        with locked_file(self.path):
            document = self._document_locked_for_context(recovery_context)
            if document is None:
                return None
            action = self._actions(document).get(action_id)
            return None if action is None else copy.deepcopy(action)

    def claim(
        self,
        request_id: str,
        recovery_context: str,
        fingerprint: str,
        manifest: Any,
        owner: dict[str, Any] | None,
    ) -> tuple[dict[str, Any], bool]:
        request_id = _validate_id(request_id)
        recovery_context = _validate_context(recovery_context)
        fingerprint = _validate_fingerprint(fingerprint)
        manifest = _json_clone(manifest)
        owner = current_owner() if owner is None else _validate_owner(owner)
        with locked_file(self.path):
            if self.path.exists():
                document = self._read_document_locked()
                self._check_document_context(document, recovery_context)
            else:
                document = self._new_document_for_claim(recovery_context)
            receipts = document["receipts"]

            # 同一IDの照合をroom内の未解決判定より先に行う。
            existing = receipts.get(request_id)
            if existing is not None:
                if existing["fingerprint"] == fingerprint:
                    return copy.deepcopy(existing), False
                raise ChatExecutionError("request_payload_conflict", 409)
            if self._unresolved_records(document):
                raise ChatExecutionError("room_request_unresolved", 409)

            now = _now()
            record = {
                "request_id": request_id,
                "recovery_context": recovery_context,
                "fingerprint": fingerprint,
                "manifest": manifest,
                "owner": owner,
                "owner_released": False,
                "attempt_id": str(uuid.uuid4()),
                "revision": 1,
                "state": "accepted",
                "created_at": now,
                "accepted_at": now,
                "updated_at": now,
                "projection_started": False,
                "resume_action_id": None,
            }
            candidate = copy.deepcopy(document)
            candidate["receipts"][request_id] = record
            self._write_document_locked(candidate)
            return copy.deepcopy(record), True

    def transition(self, request_id: str, attempt_id: str, state: str, **fields: Any) -> dict[str, Any]:
        request_id = _validate_id(request_id)
        if not isinstance(attempt_id, str) or not attempt_id:
            raise ChatExecutionError("invalid_attempt_id", 422)
        if state not in _STATES:
            raise ChatExecutionError("invalid_chat_execution_state", 422)
        supplied_expected_revision = fields.pop("expected_revision", None)
        if supplied_expected_revision is not None:
            if isinstance(supplied_expected_revision, bool) or not isinstance(supplied_expected_revision, int):
                raise ChatExecutionError("invalid_expected_revision", 422)
        cloned_fields = {name: _json_clone(value) for name, value in fields.items()}
        immutable = _IMMUTABLE_FIELDS.intersection(cloned_fields)
        if immutable:
            raise ChatExecutionError("immutable_receipt_field", 409)
        if "owner_released" in cloned_fields and not isinstance(cloned_fields["owner_released"], bool):
            raise ChatExecutionError("invalid_owner_released", 422)
        if "projection_started" in cloned_fields and not isinstance(cloned_fields["projection_started"], bool):
            raise ChatExecutionError("invalid_projection_started", 422)
        if "resume_action_id" in cloned_fields and cloned_fields["resume_action_id"] is not None:
            _validate_id(cloned_fields["resume_action_id"], "resume_action_id")
        for flag in ("user_write_started", "generation_started"):
            if flag in cloned_fields and not isinstance(cloned_fields[flag], bool):
                raise ChatExecutionError(f"invalid_{flag}", 422)
        with locked_file(self.path):
            if not self.path.exists():
                self._raise_for_missing_request()
            document = self._read_document_locked()
            record = document["receipts"].get(request_id)
            if record is None:
                raise ChatExecutionError("chat_execution_request_not_found", 404)
            if record["attempt_id"] != attempt_id:
                raise ChatExecutionError("chat_execution_attempt_mismatch", 409)
            if supplied_expected_revision is not None and record["revision"] != supplied_expected_revision:
                raise ChatExecutionError("chat_execution_revision_conflict", 409)
            if record["state"] in _TERMINAL_STATES and state != record["state"]:
                raise ChatExecutionError("chat_execution_terminal_state", 409)
            if (record.get("continuation_acknowledged") is True and state == "completed"
                    and record["state"] != "completed"):
                raise ChatExecutionError("chat_execution_continuation_acknowledged", 409)
            for flag in ("user_write_started", "generation_started", "continuation_acknowledged"):
                if record.get(flag) is True and cloned_fields.get(flag, True) is False:
                    raise ChatExecutionError("chat_execution_flag_regression", 409)
            manifest = record.get("manifest")
            if (state == "running" and isinstance(manifest, dict)
                    and manifest.get("instrumentation_version") == _RESTART_INSTRUMENTATION):
                if record["state"] != "running" and cloned_fields.get("generation_started") is not True:
                    raise ChatExecutionError("generation_start_required", 409)
                if record["state"] == "running" and record.get("generation_started") is not True:
                    if cloned_fields.get("generation_started") is not True:
                        raise ChatExecutionError("generation_start_required", 409)
            updated = copy.deepcopy(record)
            updated.update(cloned_fields)
            updated["state"] = state
            if state == "completed" and isinstance(updated.get("manifest"), dict):
                # 完了後のreceiptに本文・USER entryを重複保持しない。これはstore内部の
                # 完了時だけの縮約であり、途中状態のmanifest immutabilityは維持する。
                manifest = copy.deepcopy(updated["manifest"])
                manifest.pop("input", None)
                manifest.pop("user_entry", None)
                updated["manifest"] = manifest
                updated["payload_pruned"] = True
            updated["revision"] = record["revision"] + 1
            updated["updated_at"] = _now()
            candidate = copy.deepcopy(document)
            candidate["receipts"][request_id] = updated
            self._write_document_locked(candidate)
            return copy.deepcopy(updated)

    def claim_text_regeneration_projection(self, request_id: str, recovery_context: str) -> dict[str, Any]:
        """停止済みの専用テキスト再生成について、保存済み本文の反映権だけを取る。"""
        request_id = _validate_id(request_id)
        recovery_context = _validate_context(recovery_context)
        with locked_file(self.path):
            document = self._document_locked_for_context(recovery_context)
            record = document["receipts"].get(request_id) if document else None
            if record is None:
                raise ChatExecutionError("chat_execution_request_not_found", 404)
            if (not isinstance(record.get("manifest"), dict)
                    or record["manifest"].get("instrumentation_version") != "text-regeneration-v1"
                    or record["state"] not in {"response_ready", "postprocessing"}):
                raise ChatExecutionError("regeneration_projection_not_proven", 409)
            if not text_regeneration_owner_stopped(record):
                raise ChatExecutionError("regeneration_projection_owner_unproven", 409)
            updated = copy.deepcopy(record)
            updated.update(attempt_id=str(uuid.uuid4()), owner=current_owner(), owner_released=False,
                           state="postprocessing", revision=record["revision"] + 1, updated_at=_now())
            candidate = copy.deepcopy(document)
            candidate["receipts"][request_id] = updated
            self._write_document_locked(candidate)
            return copy.deepcopy(updated)

    def discard_text_regeneration(self, request_id: str, recovery_context: str) -> dict[str, Any]:
        """生成結果が未保存で、実行者の停止を証明できる場合だけ終了する。"""
        request_id = _validate_id(request_id)
        recovery_context = _validate_context(recovery_context)
        with locked_file(self.path):
            document = self._document_locked_for_context(recovery_context)
            record = document["receipts"].get(request_id) if document else None
            if record is None:
                raise ChatExecutionError("chat_execution_request_not_found", 404)
            if (not isinstance(record.get("manifest"), dict)
                    or record["manifest"].get("instrumentation_version") != "text-regeneration-v1"
                    or record["state"] not in {"accepted", "running", "cancelled"}):
                raise ChatExecutionError("regeneration_discard_not_proven", 409)
            if record["state"] == "cancelled":
                return copy.deepcopy(record)
            if not text_regeneration_owner_stopped(record):
                raise ChatExecutionError("regeneration_discard_owner_unproven", 409)
            updated = copy.deepcopy(record)
            updated.update(attempt_id=str(uuid.uuid4()), state="cancelled", owner_released=True,
                           revision=record["revision"] + 1, updated_at=_now())
            candidate = copy.deepcopy(document)
            candidate["receipts"][request_id] = updated
            self._write_document_locked(candidate)
            return copy.deepcopy(updated)

    def claim_projection(
        self,
        request_id: str,
        recovery_context: str,
        expected_revision: int,
        resume_action_id: str,
        owner: dict[str, Any] | None,
    ) -> tuple[dict[str, Any], bool]:
        request_id = _validate_id(request_id)
        recovery_context = _validate_context(recovery_context)
        if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 1:
            raise ChatExecutionError("invalid_expected_revision", 422)
        resume_action_id = _validate_id(resume_action_id, "resume_action_id")
        owner = current_owner() if owner is None else _validate_owner(owner)
        with locked_file(self.path):
            if not self.path.exists():
                self._raise_for_missing_request()
            document = self._read_document_locked()
            self._check_document_context(document, recovery_context)
            record = document["receipts"].get(request_id)
            if record is None:
                raise ChatExecutionError("chat_execution_request_not_found", 404)
            # 操作IDは冪等キー。再送は同じ実行権を返し、世代を増やさない。
            # 投影後のpostprocessing/completedでも同じactionの再送はGET相当で
            # 既存recordを返す。state検査より先に行い、再投影を始めない。
            replay = self._find_replayed_action(
                document, request_id, resume_action_id, "projection", _OWNER_PRINCIPAL
            )
            if replay is not None:
                return copy.deepcopy(replay), False
            if record.get("resume_action_id") == resume_action_id:
                # action台帳導入前のreceiptとの互換。新しい書込みでは台帳へ
                # projection actionを登録し、以後は上の分岐を使う。
                return copy.deepcopy(record), False
            if record.get("continuation_acknowledged") is True:
                raise ChatExecutionError("chat_execution_continuation_acknowledged", 409)
            if record["state"] != "response_ready":
                raise ChatExecutionError("chat_execution_projection_not_ready", 409)
            # projection_startedはserviceが投影直前のtransitionで永続化する。
            # 別actionからの横取りを許すと、同じoutboxを二重投影し得るため、
            # 既存actionの再送以外は明示的に停止する。
            if record.get("projection_started", False):
                raise ChatExecutionError("chat_execution_projection_already_started", status_code=409)
            if record["revision"] != expected_revision:
                raise ChatExecutionError("chat_execution_revision_conflict", 409)

            if not record.get("owner_released", False):
                alive = owner_alive(record.get("owner"))
                if alive is True:
                    raise ChatExecutionError("chat_execution_projection_owner_active", 409)
                if alive is None:
                    raise ChatExecutionError("chat_execution_projection_owner_unknown", 409)

            now = _now()
            updated = copy.deepcopy(record)
            updated.update(
                {
                    "owner": owner,
                    "owner_released": False,
                    "attempt_id": str(uuid.uuid4()),
                    "resume_action_id": resume_action_id,
                    "projection_claimed_at": now,
                    "revision": record["revision"] + 1,
                    "updated_at": now,
                }
            )
            candidate = copy.deepcopy(document)
            candidate["receipts"][request_id] = updated
            self._store_action(
                candidate,
                resume_action_id,
                request_id=request_id,
                kind="projection",
                principal=_OWNER_PRINCIPAL,
                attempt_id=updated["attempt_id"],
                revision=updated["revision"],
            )
            self._write_document_locked(candidate)
            return copy.deepcopy(updated), True

    def claim_restart(
        self,
        request_id: str,
        recovery_context: str,
        expected_revision: int,
        action_id: str,
        owner: dict[str, Any] | None,
        principal: str,
    ) -> tuple[dict[str, Any], bool]:
        """未開始証明が残るv2 receiptだけを、生成開始前の新attemptへ移す。"""
        request_id = _validate_id(request_id)
        recovery_context = _validate_context(recovery_context)
        if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 1:
            raise ChatExecutionError("invalid_expected_revision", 422)
        action_id = _validate_id(action_id, "resume_action_id")
        principal = _validate_principal(principal)
        owner = current_owner() if owner is None else _validate_owner(owner)
        with locked_file(self.path):
            if not self.path.exists():
                self._raise_for_missing_request()
            document = self._read_document_locked()
            self._check_document_context(document, recovery_context)
            replay = self._find_replayed_action(document, request_id, action_id, "restart", principal)
            if replay is not None:
                return copy.deepcopy(replay), False
            record = document["receipts"].get(request_id)
            if record is None:
                raise ChatExecutionError("chat_execution_request_not_found", 404)
            self._validate_expected_revision(record, expected_revision)

            manifest = _manifest(record)
            manifest_principal = _manifest_principal(manifest)
            # restartはowner-originのprestart証明に限定する。app-originは
            # continueで結果不明を保持するだけで、元生成を再開しない。
            if (manifest.get("instrumentation_version") != _RESTART_INSTRUMENTATION
                    or principal != _OWNER_PRINCIPAL or manifest_principal != _OWNER_PRINCIPAL):
                raise ChatExecutionError("chat_execution_restart_not_allowed", 409)
            if record["state"] not in {"accepted", "user_saved", "failed"}:
                raise ChatExecutionError("chat_execution_restart_not_allowed", 409)
            if record.get("generation_started") is True:
                raise ChatExecutionError("chat_execution_restart_not_allowed", 409)
            if record.get("continuation_acknowledged") is True:
                raise ChatExecutionError("chat_execution_continuation_acknowledged", 409)
            self._ensure_owner_stopped(record, "chat_execution_restart")

            now = _now()
            # failedは再開操作の前にacceptedへ戻す。failed→runningの直接逆遷移を
            # 許さず、親serviceが入力保存境界をもう一度確認できるようにする。
            next_state = "user_saved" if record["state"] == "user_saved" else "accepted"
            updated = copy.deepcopy(record)
            updated.update(
                {
                    "owner": owner,
                    "owner_released": False,
                    "attempt_id": str(uuid.uuid4()),
                    "resume_action_id": action_id,
                    "generation_started": False,
                    "state": next_state,
                    "revision": record["revision"] + 1,
                    "updated_at": now,
                    "restart_claimed_at": now,
                    "restart_principal": principal,
                }
            )
            candidate = copy.deepcopy(document)
            candidate["receipts"][request_id] = updated
            self._store_action(
                candidate,
                action_id,
                request_id=request_id,
                kind="restart",
                principal=principal,
                attempt_id=updated["attempt_id"],
                revision=updated["revision"],
            )
            self._write_document_locked(candidate)
            return copy.deepcopy(updated), True

    def acknowledge_continue(
        self,
        request_id: str,
        recovery_context: str,
        expected_revision: int,
        action_id: str,
        principal: str,
    ) -> tuple[dict[str, Any], bool]:
        """結果不明を保持し、旧executorをfenceして新規入力だけを許可する。"""
        request_id = _validate_id(request_id)
        recovery_context = _validate_context(recovery_context)
        if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 1:
            raise ChatExecutionError("invalid_expected_revision", 422)
        action_id = _validate_id(action_id, "resume_action_id")
        principal = _validate_principal(principal)
        if principal != _OWNER_PRINCIPAL:
            raise ChatExecutionError("owner_required", 403)
        with locked_file(self.path):
            if not self.path.exists():
                self._raise_for_missing_request()
            document = self._read_document_locked()
            self._check_document_context(document, recovery_context)
            replay = self._find_replayed_action(document, request_id, action_id, "continue", principal)
            if replay is not None:
                return copy.deepcopy(replay), False
            record = document["receipts"].get(request_id)
            if record is None:
                raise ChatExecutionError("chat_execution_request_not_found", 404)
            self._validate_expected_revision(record, expected_revision)
            manifest = _manifest(record)
            manifest_principal = _manifest_principal(manifest)
            if (manifest.get("instrumentation_version") not in _INSTRUMENTATION_VERSIONS
                    or (manifest_principal != _OWNER_PRINCIPAL and not manifest_principal.startswith("atelier:"))):
                raise ChatExecutionError("chat_execution_continue_not_allowed", 409)
            if record["state"] not in _CONTINUE_STATES:
                raise ChatExecutionError("chat_execution_continue_not_allowed", 409)
            if record.get("continuation_acknowledged") is True:
                raise ChatExecutionError("chat_execution_continuation_acknowledged", 409)
            # accepted/user_saved/failedでgeneration_started=Trueは不整合であり、
            # 結果不明としてroomを解放する根拠に使わない。
            if record["state"] in {"accepted", "user_saved", "failed"} and record.get("generation_started") is True:
                raise ChatExecutionError("chat_execution_continue_not_allowed", 409)
            self._ensure_owner_stopped(record, "chat_execution_continue")

            now = _now()
            next_state = record["state"]
            if next_state in {"running", "response_ready", "postprocessing"}:
                next_state = "outcome_unknown"
            updated = copy.deepcopy(record)
            updated.update(
                {
                    "attempt_id": str(uuid.uuid4()),
                    "owner_released": True,
                    "state": next_state,
                    "continuation_acknowledged": True,
                    "continuation_action_id": action_id,
                    "continuation_acknowledged_at": now,
                    "continuation_principal": principal,
                    "revision": record["revision"] + 1,
                    "updated_at": now,
                }
            )
            candidate = copy.deepcopy(document)
            candidate["receipts"][request_id] = updated
            self._store_action(
                candidate,
                action_id,
                request_id=request_id,
                kind="continue",
                principal=principal,
                attempt_id=updated["attempt_id"],
                revision=updated["revision"],
            )
            self._write_document_locked(candidate)
            return copy.deepcopy(updated), True


__all__ = [
    "ChatExecutionError",
    "ChatExecutionStore",
    "current_owner",
    "owner_alive",
    "text_regeneration_owner_stopped",
]
