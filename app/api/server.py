from __future__ import annotations

import logging
import math
import secrets
import threading
import time
import datetime
import hashlib
import hmac
import json
import re
from collections import defaultdict, deque
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import quote, urlparse

import uvicorn
from fastapi import Depends, FastAPI, File, Header, HTTPException, Path as ApiPath, Query, Request, UploadFile
from fastapi.responses import StreamingResponse, FileResponse, RedirectResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from api import avatar_transfer
from api import avatar_expressions, desktop_conversation_extras, desktop_conversation_voice, desktop_integrations, desktop_memory_context, desktop_model_extras, desktop_provider_extras, desktop_system_extras
from api import avatar_blink, avatar_depth, avatar_models
from pydantic import BaseModel, Field, UUID4
from filelock import Timeout as SettingsLockTimeout

import config_manager
import constants
import atelier_app_grants
import lite_travel
from api import atelier_tokens
from api import capabilities as api_capabilities
from api import service
from api.record_notes import RecordNotesError, save_notepad as save_shared_notepad
from api import lite_features, lite_runtime_controls
from api import avatar_contact_options
from api import heartbeat_finale
from api import avatar_cheek_stroke, avatar_hand_offer, avatar_touch_journal, avatar_touch_settings, desktop_model_settings, lite_item_generation, lite_response_settings
from settings_snapshot import SettingsConflictError, read_settings_json
from api import lite_location_library, lite_location_generation
from api import lite_thought_translation
from api.schemas import (
    ApiCapabilitiesResponse,
    AutonomyPresetRequest,
    AutonomyPresetResponse,
    CalendarEventCreateRequest,
    CalendarEventCreateResponse,
    CalendarEventsResponse,
    AutonomyStatusResponse,
    ChatRecoveryActionRequest,
    ChatHistoryPageResponse,
    ChatHistoryResponse,
    ChatMessageMutationReadResponse,
    ChatMessageMutationRequest,
    ChatMessageMutationResponse,
    ChatMessageRegenerationRequest,
    ChatRegenerateRequest,
    ChatRequest,
    ChatResumeRequest,
    ChatResponse,
    ChatAttachmentCheckRequest,
    ChatAttachmentCheckResponse,
    EventNotificationSettingsRequest,
    EventNotificationSettingsResponse,
    EventRequest,
    EventResponse,
    LetterDetailResponse,
    LetterListResponse,
    ItemActionRequest,
    ItemActionResponse,
    ItemListResponse,
    LocationListResponse,
    LocationSetRequest,
    LocationSetResponse,
    LiteStandbyPrepareRequest,
    LiteTravelReturnRequest,
    MemorySearchResponse,
    NoteResponse,
    NoteUpdateRequest,
    SharedNotepadUpdateRequest,
    StoredRecordsResponse,
    AppearanceUpdateRequest,
    BackgroundSelectRequest,
    BackgroundClearRequest,
    PushPublicKeyResponse,
    PushSendResponse,
    PushStatusResponse,
    PushSubscriptionRequest,
    PushSubscriptionResponse,
    PushTestRequest,
    RoomStatus,
    RoomSummary,
    TranscriptionResponse,
    TtsRequest,
    TtsResponse,
    TwitterDraftActionRequest,
    TwitterDraftActionResponse,
    TwitterDraftListResponse,
    UploadResponse,
)

logger = logging.getLogger(__name__)
app = FastAPI(title="Nexus Ark API Gateway", version="0.1.0")
app.mount("/lite/static", StaticFiles(directory="mobile_app/static"), name="nexus_ark_lite_static")
_server: Optional[uvicorn.Server] = None
_server_thread: Optional[threading.Thread] = None
_rate_limit_lock = threading.Lock()
_rate_limit_buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)


_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
_ATELIER_FULL_EXACT_PATHS = {"chat/history", "chat/history/page", "memory/search"}


def _settings() -> dict:
    return config_manager.CONFIG_GLOBAL.get("api_gateway_settings", {}) or {}


_launch_lock = threading.Lock()
_launch_ticket: tuple[str, float, str] | None = None
_PROXY_HEADERS = ("x-forwarded-for", "forwarded", "cf-connecting-ip", "true-client-ip", "x-real-ip")


def desktop_gateway_ready(port: int) -> bool:
    # 他のプロセスが使用中のポートに引換コードを送らない。
    if not (_server and _server.started and not _server.should_exit
            and _server_thread and _server_thread.is_alive()):
        return False
    # localhost がIPv6だけに解決される場合も、IPv4の別サービスへ渡さない。
    return any(sock.getsockname() in (("127.0.0.1", port), ("0.0.0.0", port))
               for listener in _server.servers for sock in listener.sockets)


def issue_desktop_launch_code() -> str:
    global _launch_ticket
    with _launch_lock:
        token = _expected_token()
        if not token or not _settings().get("require_auth", True):
            raise RuntimeError("所有者認証が必要です")
        code = secrets.token_urlsafe(32)
        _launch_ticket = (code, time.monotonic() + 60, hashlib.sha256(token.encode()).hexdigest())
        return code


def _consume_launch_code(code: str) -> str:
    global _launch_ticket
    with _launch_lock:
        if not _launch_ticket:
            return ""
        expected, expires, fingerprint = _launch_ticket
        token = _expected_token()
        if (time.monotonic() >= expires or not _settings().get("require_auth", True)
                or hashlib.sha256(token.encode()).hexdigest() != fingerprint):
            _launch_ticket = None
            return ""
        if not code.isascii() or not secrets.compare_digest(expected, code):
            return ""
        _launch_ticket = None
        return token


def _expected_token() -> str:
    return str(_settings().get("auth_token") or "").strip()


def _atelier_settings() -> dict:
    return config_manager.CONFIG_GLOBAL.get("atelier_serve_settings", {}) or {}


def _atelier_api_enabled() -> bool:
    return bool(_atelier_settings().get("api_integration_enabled", False))


def _audit_enabled() -> bool:
    return bool(_settings().get("audit_enabled", True))


def _client_fingerprint(request: Optional[Request]) -> str:
    host = ""
    if request and request.client:
        host = request.client.host or ""
    if not host:
        host = "unknown"
    return hashlib.sha256(host.encode("utf-8")).hexdigest()[:12]


def _audit_log(event: str, request: Optional[Request] = None, status: str = "", detail: str = "") -> None:
    if not _audit_enabled():
        return
    try:
        audit_dir = Path(constants.METADATA_DIR) / "api_gateway" / "audit"
        audit_dir.mkdir(parents=True, exist_ok=True)
        now = datetime.datetime.now(datetime.timezone.utc)
        record = {
            "timestamp": now.isoformat(),
            "event": event,
            "status": status,
            "method": request.method if request else "",
            "path": request.url.path if request else "",
            "client": _client_fingerprint(request),
        }
        if detail:
            record["detail"] = str(detail)[:500]
        audit_path = audit_dir / f"api_gateway_audit_{now.strftime('%Y-%m-%d')}.jsonl"
        with audit_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as e:
        logger.debug("Failed to write API Gateway audit log: %s", e)


def _is_public_bind_host(host: str) -> bool:
    normalized = str(host or "").strip().lower()
    return normalized in {"0.0.0.0", "::"} or (normalized and normalized not in _LOCAL_HOSTS)


_CHAT_RECONCILIATION_PATH = re.compile(
    r"/api/v1/rooms/[^/]+/chat/(?:history/page|recovery-context|recovery|requests/[^/]+"
    r"|messages/[^/]+/(?:mutation|regeneration))"
)


def _rate_limit_settings_for_path(path: str, method: str = "GET") -> tuple[bool, int, int, str]:
    settings = _settings()
    if not bool(settings.get("rate_limit_enabled", True)):
        return False, 0, 60, "disabled"
    window = int(settings.get("rate_limit_window_seconds", 60) or 60)
    if method == "GET" and _CHAT_RECONCILIATION_PATH.fullmatch(path):
        return True, int(settings.get("rate_limit_general_per_minute", 240) or 240), window, "chat_reconciliation"
    if "/chat" in path or "/voice/transcribe" in path or "/tts" in path or "/uploads" in path:
        return True, int(settings.get("rate_limit_heavy_per_minute", 30) or 30), window, "heavy"
    if "/events" in path:
        return True, int(settings.get("rate_limit_events_per_minute", 60) or 60), window, "events"
    return True, int(settings.get("rate_limit_general_per_minute", 240) or 240), window, "general"


def _rate_limit_key(request: Request, bucket: str) -> tuple[str, str]:
    token = ""
    authorization = request.headers.get("authorization") or ""
    # 起動時の引換にはBearerを使わず、任意のヘッダーで制限枠を変えさせない。
    if request.url.path != "/api/v1/desktop/launch-exchange" and authorization.startswith("Bearer "):
        token = hashlib.sha256(authorization[len("Bearer "):].strip().encode("utf-8")).hexdigest()[:12]
    identity = token or _client_fingerprint(request)
    return identity, bucket


def _origin_allowed_for_atelier(origin: str) -> bool:
    if not _atelier_api_enabled():
        return False
    try:
        parsed = urlparse(origin)
    except Exception:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    settings = _atelier_settings()
    atelier_port = int(settings.get("port", 8765) or 8765)
    https_port = int(settings.get("tailscale_https_port", 8443) or 8443)
    origin_port = parsed.port
    if parsed.scheme == "http" and origin_port == atelier_port:
        return True
    if parsed.scheme == "https" and origin_port == https_port:
        return True
    return False


def _normalized_https_origin(value: str) -> str:
    """Pathやuserinfoを含まないHTTPS originだけを正規化する。"""

    try:
        parsed = urlparse(str(value or "").strip())
        port = parsed.port
    except (TypeError, ValueError):
        return ""
    if (
        parsed.scheme.lower() != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.params
        or parsed.query
        or parsed.fragment
    ):
        return ""
    host = parsed.hostname.lower()
    return f"https://{host}{f':{port}' if port not in {None, 443} else ''}"


def _origin_allowed_for_lite(origin: str) -> bool:
    """保存済みWorker URLと完全一致するLite PWA originだけを許可する。"""

    settings = config_manager.CONFIG_GLOBAL.get("lite_travel_settings", {}) or {}
    configured = _normalized_https_origin(str(settings.get("worker_url") or ""))
    requested = _normalized_https_origin(origin)
    return bool(configured and requested and secrets.compare_digest(configured, requested))


def _origin_allowed_for_browser_api(origin: str) -> bool:
    return _origin_allowed_for_atelier(origin) or _origin_allowed_for_lite(origin)


def _apply_browser_api_cors_headers(
    response: Response,
    origin: str,
    *,
    private_network_requested: bool = False,
) -> None:
    if origin and _origin_allowed_for_browser_api(origin):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, If-Match, X-Appearance-Revision"
        response.headers["Access-Control-Max-Age"] = "600"
        if private_network_requested and _origin_allowed_for_lite(origin):
            response.headers["Access-Control-Allow-Private-Network"] = "true"
            response.headers["Vary"] = "Origin, Access-Control-Request-Private-Network"


@app.middleware("http")
async def _browser_api_cors_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    _apply_browser_api_cors_headers(response, request.headers.get("origin", ""))
    return response


def _check_rate_limit(request: Request) -> tuple[bool, int, str]:
    enabled, limit, window, bucket = _rate_limit_settings_for_path(request.url.path, request.method)
    if not enabled or limit <= 0:
        return True, 0, bucket
    now = time.monotonic()
    key = _rate_limit_key(request, bucket)
    with _rate_limit_lock:
        hits = _rate_limit_buckets[key]
        while hits and now - hits[0] >= window:
            hits.popleft()
        if len(hits) >= limit:
            retry_after = max(1, math.ceil(window - (now - hits[0])))
            return False, retry_after, bucket
        hits.append(now)
    return True, 0, bucket


@app.post("/api/v1/desktop/launch-exchange")
async def desktop_launch_exchange(request: Request):
    headers = {"Cache-Control": "no-store"}

    def deny(status: int):
        _audit_log("desktop_launch_exchange", request, "blocked", str(status))
        return JSONResponse({"detail": "自動接続できませんでした"}, status_code=status, headers=headers)

    allowed, retry, _ = _check_rate_limit(request)
    if not allowed:
        headers["Retry-After"] = str(retry)
        return deny(429)
    if (not request.client or request.client.host not in ("127.0.0.1", "::1")
            or any(name in request.headers for name in _PROXY_HEADERS)
            or request.url.hostname not in ("127.0.0.1", "::1", "localhost")
            or ("origin" in request.headers and request.headers["origin"] != str(request.base_url).rstrip("/"))):
        return deny(403)

    # 入力値が検証エラーへ転載されないよう、小さなJSONだけをここで読む。
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 512:
            return deny(401)
        body.extend(chunk)
    try:
        payload = json.loads(body)
    except ValueError:
        return deny(401)
    code = payload.get("code") if isinstance(payload, dict) else None
    token = _consume_launch_code(code) if isinstance(code, str) else ""
    if not token:
        return deny(401)
    _audit_log("desktop_launch_exchange", request, "success")
    return JSONResponse({"token": token}, headers=headers)


def _audit_management_success(request: Request, action: str, detail: str = "") -> None:
    _audit_log(f"management:{action}", request, "success", detail)


def _atelier_api_path_tail(path: str, room_id: str) -> Optional[str]:
    prefix = f"/api/v1/rooms/{room_id}/"
    if not path.startswith(prefix):
        return None
    return path[len(prefix):].strip("/")


def _authorize_atelier_scope_token(request: Request, supplied: str) -> bool:
    if not _atelier_api_enabled():
        return False
    payload = atelier_tokens.verify_atelier_token(supplied)
    if not payload:
        return False

    room_id = str(payload.get("room_id") or "").strip()
    request_room = str(request.path_params.get("room_id") or "").strip()
    if not request_room or request_room != room_id:
        _audit_log("atelier_scope_room_denied", request, "blocked", f"room={room_id}")
        raise HTTPException(status_code=403, detail="Atelier token room mismatch")

    tail = _atelier_api_path_tail(request.url.path, room_id)
    if not tail:
        _audit_log("atelier_scope_path_denied", request, "blocked", f"scope={payload.get('scope')}")
        raise HTTPException(status_code=403, detail="Endpoint is not allowed for this token")

    app_id = str(payload.get("app_id") or "").strip()
    access, required_scope = api_capabilities.atelier_access_for(tail, request.method)
    if access == "safe":
        return True
    if (
        request.method == "GET"
        and not app_id
        and payload.get("scope") == atelier_tokens.ATELIER_SCOPE_FULL
        and tail in _ATELIER_FULL_EXACT_PATHS
    ):
        return True
    if access != "approval" or not app_id or not required_scope:
        _audit_log(
            "atelier_scope_path_denied",
            request,
            "blocked",
            f"scope={payload.get('scope')} method={request.method} tail={tail}",
        )
        raise HTTPException(status_code=403, detail="Endpoint is not allowed for this token")
    # アトリエアプリは同一オリジン配信なので、per-app 分離は path 由来の app_id を
    # 署名済みトークンに入れ、毎リクエストで台帳へ照合する軽い境界として扱う。
    if not atelier_app_grants.has_grant(room_id, app_id, required_scope):
        atelier_app_grants.record_audit(
            room_id,
            "authorize",
            app_id,
            required_scope,
            "blocked",
            request.url.path,
        )
        _audit_log("atelier_scope_grant_denied", request, "blocked", f"app_id={app_id} scope={required_scope}")
        raise HTTPException(status_code=403, detail="Atelier app grant is required")
    atelier_app_grants.record_audit(
        room_id,
        "authorize",
        app_id,
        required_scope,
        "allowed",
        request.url.path,
    )
    return True


def require_api_auth(request: Request, authorization: str = Header(default="")) -> None:
    allowed, retry_after, bucket = _check_rate_limit(request)
    if not allowed:
        _audit_log("rate_limited", request, "blocked", f"bucket={bucket} retry_after={retry_after}")
        raise HTTPException(
            status_code=429,
            detail="API rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
    settings = _settings()
    token = _expected_token()
    require_auth = bool(settings.get("require_auth", True))
    host = str(settings.get("host") or "127.0.0.1")
    if not require_auth and _is_public_bind_host(host):
        _audit_log("auth_public_without_token", request, "blocked", f"host={host}")
        raise HTTPException(status_code=403, detail="API auth cannot be disabled when API host is public")
    if not require_auth:
        return
    prefix = "Bearer "
    if not authorization.startswith(prefix):
        _audit_log("auth_missing", request, "blocked")
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    supplied = authorization[len(prefix):].strip()
    if token and secrets.compare_digest(supplied, token):
        return
    if _authorize_atelier_scope_token(request, supplied):
        return
    if not token:
        _audit_log("auth_token_missing_config", request, "blocked")
        raise HTTPException(status_code=403, detail="API auth token is not configured")
    else:
        _audit_log("auth_invalid", request, "blocked")
        raise HTTPException(status_code=403, detail="Invalid token")


def require_owner_api_auth(request: Request, authorization: str = Header(default="")) -> None:
    """所有者Tokenだけを許可するルート用の認証依存関係。"""

    require_api_auth(request, authorization)
    settings = _settings()
    local_without_auth = not settings.get("require_auth", True) and not _is_public_bind_host(
        str(settings.get("host") or "127.0.0.1")
    )
    if local_without_auth:
        return
    token = _expected_token()
    supplied = authorization[len("Bearer "):].strip() if authorization.startswith("Bearer ") else ""
    if not token or not secrets.compare_digest(supplied, token):
        _audit_log("owner_auth_denied", request, "blocked")
        raise HTTPException(status_code=403, detail="Owner token is required")


def _require_authenticated_desktop() -> None:
    if not _settings().get("require_auth", True):
        raise HTTPException(403, detail={"code": "desktop_owner_auth_required",
                                         "message": "独自UIを使うにはAPIの所有者認証を有効にしてください。"})


def _require_desktop_owner(_: None = Depends(require_owner_api_auth)) -> None:
    _require_authenticated_desktop()


from api import desktop_bots, desktop_external_tools, desktop_twitter
app.include_router(desktop_twitter.router, dependencies=[Depends(_require_desktop_owner)])
app.include_router(desktop_bots.router, dependencies=[Depends(_require_desktop_owner)])
app.include_router(desktop_external_tools.router, dependencies=[Depends(_require_desktop_owner)])

from api import desktop_chess, desktop_record_emotions, record_goals_questions

app.include_router(desktop_chess.router, dependencies=[Depends(_require_desktop_owner)])
app.include_router(desktop_record_emotions.router, dependencies=[Depends(_require_desktop_owner)])
app.include_router(record_goals_questions.create_router(_require_desktop_owner))

from api import desktop_dreaming, desktop_memory_search, desktop_monthly_log

app.include_router(desktop_monthly_log.router, dependencies=[Depends(_require_desktop_owner)])
from api.desktop_memory_operations import create_router as _desktop_memory_operations_router
app.include_router(desktop_dreaming.router, dependencies=[Depends(_require_desktop_owner)])
app.include_router(desktop_memory_search.router, dependencies=[Depends(_require_desktop_owner)])
app.include_router(_desktop_memory_operations_router(_require_desktop_owner))

from api import desktop_diary, desktop_entities, desktop_identity
app.include_router(desktop_diary.router, dependencies=[Depends(_require_desktop_owner)])
app.include_router(desktop_identity.router, dependencies=[Depends(_require_desktop_owner)])
app.include_router(desktop_entities.router, dependencies=[Depends(_require_desktop_owner)])

from api import desktop_lite_cloud, desktop_lite_setup, desktop_travel
app.include_router(desktop_lite_cloud.router, dependencies=[Depends(_require_desktop_owner)])
app.include_router(desktop_lite_setup.router, dependencies=[Depends(_require_desktop_owner)])
app.include_router(desktop_travel.router, dependencies=[Depends(_require_desktop_owner)])

from api.desktop_chat_backups import create_router as _desktop_chat_backups_router
app.include_router(_desktop_chat_backups_router(_require_desktop_owner))

from api.desktop_lite_updates import create_router as _desktop_lite_updates_router
app.include_router(_desktop_lite_updates_router(_require_desktop_owner))

from api.desktop_system import create_router as _desktop_system_router
app.include_router(_desktop_system_router(_require_desktop_owner))

from api.world_settings import create_router as _world_settings_router
app.include_router(_world_settings_router(_require_desktop_owner))


from api.desktop_room_import import create_router as _desktop_room_import_router
from api.desktop_room_management import create_router as _desktop_room_management_router
app.include_router(_desktop_room_import_router(_require_desktop_owner))
app.include_router(_desktop_room_management_router(_require_desktop_owner))

from api.desktop_atelier import create_router as _desktop_atelier_router
app.include_router(_desktop_atelier_router(_require_desktop_owner))

from api.desktop_delegation_settings import create_router as _desktop_delegation_settings_router
app.include_router(_desktop_delegation_settings_router(_require_desktop_owner))

from api.desktop_delegation import create_router as _desktop_delegation_router
from api.desktop_delegation_catalog import create_router as _desktop_delegation_catalog_router
app.include_router(_desktop_delegation_router(_require_desktop_owner))
app.include_router(_desktop_delegation_catalog_router(_require_desktop_owner))

from api.desktop_research_topics import create_router as _desktop_research_topics_router
app.include_router(_desktop_research_topics_router(_require_desktop_owner))

from api.desktop_skills import create_router as _desktop_skills_router
app.include_router(_desktop_skills_router(_require_desktop_owner))

from api.desktop_knowledge import create_router as _desktop_knowledge_router
app.include_router(_desktop_knowledge_router(_require_desktop_owner))

from api.desktop_autonomy import create_router as _desktop_autonomy_router
app.include_router(_desktop_autonomy_router(_require_desktop_owner))

from api.desktop_alarm import create_router as _desktop_alarm_router
from api.desktop_closet import create_router as _desktop_closet_router
from api.desktop_timers import create_router as _desktop_timers_router
app.include_router(_desktop_alarm_router(_require_desktop_owner))
app.include_router(_desktop_timers_router(_require_desktop_owner))
app.include_router(_desktop_closet_router(_require_desktop_owner))

from api.desktop_scenery_images import (
    create_router as _desktop_scenery_images_router,
    create_scenery_controls_router as _desktop_scenery_controls_router,
)
app.include_router(_desktop_scenery_images_router(_require_desktop_owner))
app.include_router(_desktop_scenery_controls_router(_require_desktop_owner))


def _chat_request_principal(request: Optional[Request], room_id: str) -> str:
    """Return the authenticated principal for durable chat operations.

    The body ``user_id`` is intentionally not used as an authorization identity.
    This helper runs after ``require_api_auth`` on the HTTP route and only derives
    a stable owner/app principal from the already authenticated bearer token.
    """

    settings = _settings()
    host = str(settings.get("host") or "127.0.0.1")
    local_without_auth = not settings.get("require_auth", True) and not _is_public_bind_host(host)
    if local_without_auth:
        return "owner"

    authorization = request.headers.get("authorization", "") if request is not None else ""
    supplied = authorization[len("Bearer "):].strip() if authorization.startswith("Bearer ") else ""
    token = _expected_token()
    if token and secrets.compare_digest(supplied, token):
        return "owner"

    payload = atelier_tokens.verify_atelier_token(supplied)
    payload_room = str(payload.get("room_id") or "").strip() if payload else ""
    app_id = str(payload.get("app_id") or "").strip() if payload else ""
    if payload and payload_room == str(room_id or "").strip() and app_id:
        return f"atelier:{app_id}"

    # The dependency normally rejects this before the endpoint runs.  Keep the
    # callback boundary fail-closed for direct invocation and future callers.
    raise HTTPException(status_code=403, detail="Authenticated chat principal is unavailable")


def _chat_execution_http_exception(exc: Exception) -> Optional[HTTPException]:
    """Translate durable-chat errors without changing legacy ValueError routes."""

    from api.chat_execution_log import ChatLogError
    from api.chat_execution_store import ChatExecutionError

    if not isinstance(exc, (ChatExecutionError, ChatLogError)):
        return None
    code = str(getattr(exc, "code", "chat_execution_error") or "chat_execution_error")
    message = str(exc) or code
    try:
        status_code = int(getattr(exc, "status_code", 409))
    except (TypeError, ValueError):
        status_code = 409
    if status_code < 400 or status_code > 599:
        status_code = 409
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _chat_execution_call(function, *args, **kwargs):
    """Call a durable-chat service function with its structured HTTP errors."""

    try:
        return function(*args, **kwargs)
    except ValueError as exc:
        mapped = _chat_execution_http_exception(exc)
        if mapped is not None:
            raise mapped from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _chat_execution_call_async(function, *args, **kwargs):
    """Await an async durable-chat service function with the same error mapping."""

    try:
        return await function(*args, **kwargs)
    except ValueError as exc:
        mapped = _chat_execution_http_exception(exc)
        if mapped is not None:
            raise mapped from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.options("/{requested_path:path}", include_in_schema=False)
def browser_api_cors_preflight(request: Request) -> Response:
    origin = request.headers.get("origin", "")
    if not _origin_allowed_for_browser_api(origin):
        raise HTTPException(status_code=404, detail="not found")
    response = Response(status_code=204)
    _apply_browser_api_cors_headers(
        response,
        origin,
        private_network_requested=(
            request.headers.get("access-control-request-private-network", "").lower() == "true"
        ),
    )
    return response


@app.get("/health")
def health_check() -> dict:
    return {"status": "ok"}


@app.get("/desktop", include_in_schema=False)
def desktop_redirect():
    return RedirectResponse(url="/desktop/", status_code=307)


@app.get("/desktop/", include_in_schema=False)
def desktop_app():
    from api.desktop_ui import asset_response
    return asset_response("index.html")


@app.get("/desktop/guide-content", include_in_schema=False)
def desktop_guide_content():
    from api.desktop_guide import load_public_guide

    try:
        guide = load_public_guide()
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "使い方ガイドを読み込めませんでした。") from exc
    return JSONResponse(guide, headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})


@app.get("/desktop/{asset}", include_in_schema=False)
def desktop_asset(asset: str):
    from api.desktop_ui import ASSETS, asset_response
    if asset not in ASSETS:
        raise HTTPException(404, "Not found")
    return asset_response(asset)


# 旧一括フラグの値に関係なく、今回提供する発言操作だけを許可する。
_DESKTOP_MESSAGE_ACTIONS = {"edit": True, "delete": True, "regenerate": True}


@app.get("/api/v1/desktop/session", dependencies=[Depends(_require_desktop_owner)])
def desktop_session():
    # 発言ごとの操作可否は message_actions と履歴の照合トークンで判定する。
    return JSONResponse({
        "context": "desktop-owner-v1",
        "message_writes": False,
        "message_actions": _DESKTOP_MESSAGE_ACTIONS,
    }, headers={"Cache-Control": "no-store"})


@app.get("/api/v1/desktop/mobile-connection", dependencies=[Depends(_require_desktop_owner)])
def desktop_mobile_connection(request: Request):
    from api.desktop_connection import connection_info

    # Uvicornのbind先を優先。ASGIのserverはHTTP Hostと独立した接続先。
    address = request.scope.get("server")
    host = _server.config.host if _server else (address[0] if address else "127.0.0.1")
    port = address[1] if address else (_server.config.port if _server else 8000)
    return JSONResponse(connection_info(host, port), headers={"Cache-Control": "no-store"})


@app.post("/api/v1/desktop/owner-token/rotate", dependencies=[Depends(_require_desktop_owner)])
def rotate_desktop_owner_token(authorization: str = Header(default="")):
    """所有者の明示操作で接続用Tokenだけを更新する。"""
    from settings_snapshot import SettingsConflictError, read_settings_json, value_revision

    key = "api_gateway_settings"
    try:
        config = read_settings_json(constants.CONFIG_FILE)
        settings = config.get(key) or {}
        current = str(settings.get("auth_token") or "").strip()
        if not current or not settings.get("require_auth", True) or not secrets.compare_digest(
            authorization.removeprefix("Bearer ").strip(), current
        ):
            raise HTTPException(409, "Gateway settings changed")
        token = secrets.token_urlsafe(32)
        saved = config_manager.update_config_keys(
            {key: {**settings, "auth_token": token}}, expected_value_hashes={key: value_revision(config, key)}
        )
        if saved is not True:
            raise HTTPException(503, "Token update failed")
    except SettingsConflictError:
        raise HTTPException(409, "Gateway settings changed") from None
    except (OSError, ValueError, SettingsLockTimeout):
        raise HTTPException(503, "Token update failed") from None
    return JSONResponse({"token": token}, headers={"Cache-Control": "no-store"})


_DESKTOP_GEMINI_KEYS = "/api/v1/desktop/gemini-keys"


def _gemini_key_rows(config: dict) -> Response:
    paid = config.get("paid_api_key_names")
    paid = paid if isinstance(paid, list) else []
    rows = [{"name": name, "registered": True, "paid": name in paid}
            for name in config_manager.get_registered_gemini_key_names(config)]
    return JSONResponse({"keys": rows}, headers={"Cache-Control": "no-store"})


def _gemini_key_config() -> dict:
    try:
        return read_settings_json(constants.CONFIG_FILE)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise HTTPException(503, "キーの登録状態を取得できませんでした。") from None


@app.get(_DESKTOP_GEMINI_KEYS, dependencies=[Depends(_require_desktop_owner)])
def desktop_gemini_keys() -> Response:
    return _gemini_key_rows(_gemini_key_config())


class GeminiKeyPaid(BaseModel):
    name: str
    paid: bool


@app.patch(_DESKTOP_GEMINI_KEYS, dependencies=[Depends(_require_desktop_owner)])
def desktop_set_gemini_key_paid(payload: GeminiKeyPaid) -> Response:
    try:
        config = config_manager.set_gemini_key_paid(payload.name, payload.paid)
    except SettingsConflictError:
        raise HTTPException(409, "キーの登録状態が変わりました。") from None
    except (OSError, ValueError, SettingsLockTimeout):
        raise HTTPException(503, "有料指定を保存できませんでした。") from None
    return _gemini_key_rows(config)


_GEMINI_KEY_DELETE_SECRET = secrets.token_bytes(32)


def _gemini_key_delete_preview(config: dict, name: str) -> dict:
    if name not in config_manager.get_registered_gemini_key_names(config):
        raise HTTPException(409, "キーの登録状態が変わりました。")
    try:
        usage = desktop_model_settings.gemini_key_usage(config, name)
    except (ValueError, OSError, RecordNotesError):
        raise HTTPException(503, "キーの接続先を確認できませんでした。") from None
    last = len(config_manager.get_registered_gemini_key_names(config)) == 1
    data = json.dumps([name, config["gemini_api_keys"][name], usage, last], sort_keys=True)
    return {"usage": usage, "last": last,
            "confirmation": hmac.digest(_GEMINI_KEY_DELETE_SECRET, data.encode(), "sha256").hex()}


@app.get(_DESKTOP_GEMINI_KEYS + "/deletion", dependencies=[Depends(_require_desktop_owner)])
def desktop_gemini_key_deletion_preview(name: str) -> Response:
    return JSONResponse(_gemini_key_delete_preview(_gemini_key_config(), name),
                        headers={"Cache-Control": "no-store"})


class GeminiKeyDeletion(BaseModel):
    name: str
    confirmation: str = Field(pattern=r"^[0-9a-f]{64}$")


@app.delete(_DESKTOP_GEMINI_KEYS, dependencies=[Depends(_require_desktop_owner)])
def desktop_delete_gemini_key(payload: GeminiKeyDeletion) -> Response:
    def check(config):
        expected = _gemini_key_delete_preview(config, payload.name)["confirmation"]
        if not secrets.compare_digest(expected, payload.confirmation):
            raise SettingsConflictError("削除の影響が変わりました。")

    try:
        config_manager.delete_gemini_key(payload.name, check=check)
    except SettingsConflictError:
        raise HTTPException(409, "キーまたは接続先が変わりました。削除の影響を確認し直してください。") from None
    except (OSError, ValueError, SettingsLockTimeout):
        raise HTTPException(503, "キーの削除を確認できませんでした。") from None
    return _gemini_key_rows(_gemini_key_config())


async def _desktop_credential_payload(request: Request) -> dict:
    # 既定の422レスポンスにリクエスト入力（キーの値）を引用させない。
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 16384:
            raise HTTPException(413, "入力が長すぎます。")
        body.extend(chunk)
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        payload = None
    if not isinstance(payload, dict):
        raise HTTPException(400, "接続設定の入力を確認してください。")
    return payload


@app.put(_DESKTOP_GEMINI_KEYS, dependencies=[Depends(_require_desktop_owner)])
async def desktop_save_gemini_key(request: Request) -> Response:
    from starlette.concurrency import run_in_threadpool

    payload = await _desktop_credential_payload(request)
    name, value, replace = (payload.get(field) for field in ("name", "value", "replace"))
    if (not isinstance(replace, bool) or not isinstance(name, str) or not name
            or (not replace and not re.fullmatch(r"[a-zA-Z0-9_]{1,100}", name))
            or not isinstance(value, str) or not re.fullmatch(r"[!-~]{1,4096}", value)
            or value.startswith("YOUR_API_KEY")):
        raise HTTPException(400, "キーの名前と値を確認してください。名前は半角英数字と _ が使えます。")
    try:
        await run_in_threadpool(config_manager.add_or_update_gemini_key, name, value, replace=replace)
    except SettingsConflictError:
        raise HTTPException(409, "キーの登録状態が変わりました。最新の状態を確認してください。") from None
    except (OSError, ValueError, SettingsLockTimeout):
        raise HTTPException(503, "キーの保存を確認できませんでした。") from None
    return _gemini_key_rows(_gemini_key_config())


@app.get("/api/v1/desktop/provider-connections", dependencies=[Depends(_require_desktop_owner)])
def desktop_provider_connections() -> Response:
    from api import desktop_provider_connections as connections

    try:
        data = connections.snapshot()
    except (OSError, ValueError):
        raise HTTPException(503, "接続設定を取得できませんでした。") from None
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@app.put("/api/v1/desktop/provider-connections", dependencies=[Depends(_require_desktop_owner)])
async def desktop_save_provider_connection(request: Request) -> Response:
    from api import desktop_provider_connections as connections
    from starlette.concurrency import run_in_threadpool

    payload = await _desktop_credential_payload(request)
    try:
        data = await run_in_threadpool(connections.save, payload)
    except SettingsConflictError:
        raise HTTPException(409, "接続設定が変更されたか、指定した名前が使われています。最新の設定を確認してください。") from None
    except connections.ConnectionInputError as exc:
        raise HTTPException(400, str(exc)) from None
    except (OSError, ValueError, SettingsLockTimeout):
        raise HTTPException(503, "接続設定を保存できませんでした。") from None
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@app.delete("/api/v1/desktop/provider-connections/custom/{profile_id}", dependencies=[Depends(_require_desktop_owner)])
async def desktop_delete_custom_provider_connection(profile_id: str) -> Response:
    from api import desktop_provider_connections as connections
    from starlette.concurrency import run_in_threadpool

    try:
        data = await run_in_threadpool(connections.delete_custom, profile_id)
    except SettingsConflictError:
        raise HTTPException(409, "接続設定が変更されました。最新の設定を確認してください。") from None
    except connections.ConnectionNotFoundError as exc:
        raise HTTPException(404, str(exc)) from None
    except connections.ConnectionInputError as exc:
        raise HTTPException(422, str(exc)) from None
    except (OSError, ValueError, SettingsLockTimeout):
        raise HTTPException(503, "接続先を削除できませんでした。") from None
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@app.get("/api/v1/desktop/vertex-connection", dependencies=[Depends(_require_desktop_owner)])
def desktop_get_vertex_connection(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_provider_extras.get_vertex_connection()
    except (OSError, ValueError) as exc:
        raise HTTPException(503, detail={"code": "vertex_connection_read_failed", "message": "Vertex AI接続設定を取得できませんでした。"}) from exc


@app.put("/api/v1/desktop/vertex-connection", dependencies=[Depends(_require_desktop_owner)])
def desktop_save_vertex_connection(payload: desktop_provider_extras.VertexConnectionUpdate, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_provider_extras.save_vertex_connection(payload)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, SettingsLockTimeout) as exc:
        raise HTTPException(503, detail={"code": "vertex_connection_save_failed", "message": "Vertex AI接続設定を保存できませんでした。"}) from exc


@app.get("/api/v1/desktop/service-keys", dependencies=[Depends(_require_desktop_owner)])
def desktop_get_service_keys(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_provider_extras.get_service_keys()
    except (OSError, ValueError) as exc:
        raise HTTPException(503, detail={"code": "service_keys_read_failed", "message": "サービスキー状態を取得できませんでした。"}) from exc


@app.put("/api/v1/desktop/service-keys", dependencies=[Depends(_require_desktop_owner)])
def desktop_save_service_key(payload: desktop_provider_extras.ServiceKeyUpdate, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_provider_extras.save_service_key(payload)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, SettingsLockTimeout) as exc:
        raise HTTPException(503, detail={"code": "service_keys_save_failed", "message": "サービスキーを保存できませんでした。"}) from exc


@app.get("/api/v1/desktop/api-usage", dependencies=[Depends(_require_desktop_owner)])
def desktop_get_api_usage(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_provider_extras.get_api_usage()
    except (OSError, ValueError) as exc:
        raise HTTPException(503, detail={"code": "api_usage_read_failed", "message": "API使用量を取得できませんでした。"}) from exc


@app.get("/api/v1/desktop/media-search-settings", dependencies=[Depends(_require_desktop_owner)])
def desktop_get_media_search_settings(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_model_extras.get_media_search_settings()
    except (OSError, ValueError) as exc:
        raise HTTPException(503, detail={"code": "media_search_read_failed", "message": "画像生成・検索設定を取得できませんでした。"}) from exc


@app.put("/api/v1/desktop/media-search-settings", dependencies=[Depends(_require_desktop_owner)])
def desktop_save_media_search_settings(payload: desktop_model_extras.MediaSearchSettingsUpdate, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_model_extras.save_media_search_settings(payload)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, SettingsLockTimeout) as exc:
        raise HTTPException(503, detail={"code": "media_search_save_failed", "message": "画像生成・検索設定を保存できませんでした。"}) from exc


@app.post("/api/v1/desktop/media-search-settings/fetch-image-models", dependencies=[Depends(_require_desktop_owner)])
def desktop_fetch_image_models(payload: desktop_model_extras.FetchImageModelsRequest, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_model_extras.fetch_image_models_action(payload)
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, detail={"code": "image_models_fetch_failed", "message": "画像モデル一覧を取得できませんでした。"}) from exc


@app.get("/api/v1/rooms/{room_id}/desktop-notifications", dependencies=[Depends(_require_desktop_owner)])
def room_get_desktop_notifications(room_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_integrations.get_desktop_notifications(room_id)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(503, detail={"code": "notifications_read_failed", "message": "通知設定を取得できませんでした。"}) from exc


@app.put("/api/v1/rooms/{room_id}/desktop-notifications", dependencies=[Depends(_require_desktop_owner)])
def room_save_desktop_notifications(
    room_id: str, payload: desktop_integrations.DesktopNotificationsUpdate, response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_integrations.save_desktop_notifications(room_id, payload)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, SettingsLockTimeout) as exc:
        raise HTTPException(503, detail={"code": "notifications_save_failed", "message": "通知設定を保存できませんでした。"}) from exc


@app.get("/api/v1/desktop/weather-settings", dependencies=[Depends(_require_desktop_owner)])
def desktop_get_weather_settings(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_integrations.get_weather_settings()
    except (OSError, ValueError) as exc:
        raise HTTPException(503, detail={"code": "weather_read_failed", "message": "天気設定を取得できませんでした。"}) from exc


@app.put("/api/v1/desktop/weather-settings", dependencies=[Depends(_require_desktop_owner)])
def desktop_save_weather_settings(payload: desktop_integrations.WeatherSettingsUpdate, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_integrations.save_weather_settings(payload)
    except (OSError, ValueError, SettingsLockTimeout) as exc:
        raise HTTPException(503, detail={"code": "weather_save_failed", "message": "天気設定を保存できませんでした。"}) from exc


@app.post("/api/v1/desktop/weather-settings/search", dependencies=[Depends(_require_desktop_owner)])
def desktop_search_weather_cities(payload: desktop_integrations.WeatherSearchRequest, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_integrations.search_weather_cities(payload)
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, detail={"code": "weather_search_failed", "message": "都市を検索できませんでした。"}) from exc


@app.post("/api/v1/desktop/weather-settings/refresh", dependencies=[Depends(_require_desktop_owner)])
def desktop_refresh_weather(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_integrations.refresh_weather()
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, detail={"code": "weather_refresh_failed", "message": "天気情報を取得できませんでした。"}) from exc


@app.get("/api/v1/rooms/{room_id}/google-calendar-settings", dependencies=[Depends(_require_desktop_owner)])
def room_get_google_calendar_settings(room_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_integrations.get_google_calendar_settings(room_id)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(503, detail={"code": "gcal_read_failed", "message": "Googleカレンダー設定を取得できませんでした。"}) from exc


@app.put("/api/v1/rooms/{room_id}/google-calendar-settings", dependencies=[Depends(_require_desktop_owner)])
def room_save_google_calendar_settings(
    room_id: str, payload: desktop_integrations.GoogleCalendarSettingsUpdate, response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_integrations.save_google_calendar_settings(room_id, payload)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, SettingsLockTimeout) as exc:
        raise HTTPException(503, detail={"code": "gcal_save_failed", "message": "Googleカレンダー設定を保存できませんでした。"}) from exc


@app.post("/api/v1/desktop/google-calendar/auth-url", dependencies=[Depends(_require_desktop_owner)])
def desktop_gcal_auth_url(payload: desktop_integrations.GoogleCalendarAuthUrlRequest, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_integrations.generate_google_calendar_auth_url(payload)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, detail={"code": "gcal_auth_url_failed", "message": "認証URLを生成できませんでした。"}) from exc


@app.post("/api/v1/desktop/google-calendar/exchange-code", dependencies=[Depends(_require_desktop_owner)])
def desktop_gcal_exchange_code(payload: desktop_integrations.GoogleCalendarExchangeRequest, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_integrations.exchange_google_calendar_code(payload)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, detail={"code": "gcal_exchange_failed", "message": "認可コードを交換できませんでした。"}) from exc


@app.post("/api/v1/desktop/google-calendar/refresh-calendars", dependencies=[Depends(_require_desktop_owner)])
def desktop_gcal_refresh_calendars(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_integrations.refresh_google_calendar_list()
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, detail={"code": "gcal_list_failed", "message": "カレンダー一覧を取得できませんでした。"}) from exc


@app.post("/api/v1/desktop/google-calendar/revoke", dependencies=[Depends(_require_desktop_owner)])
def desktop_gcal_revoke(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_integrations.revoke_google_calendar()
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, detail={"code": "gcal_revoke_failed", "message": "カレンダー連携を解除できませんでした。"}) from exc


@app.get("/api/v1/desktop/system-extras", dependencies=[Depends(_require_desktop_owner)])
def desktop_get_system_extras(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_system_extras.get_system_extras()
    except (OSError, ValueError) as exc:
        raise HTTPException(503, detail={"code": "system_extras_read_failed", "message": "システム詳細設定を取得できませんでした。"}) from exc


@app.put("/api/v1/desktop/system-extras", dependencies=[Depends(_require_desktop_owner)])
def desktop_save_system_extras(payload: desktop_system_extras.SystemExtrasUpdate, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_system_extras.save_system_extras(payload)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, SettingsLockTimeout) as exc:
        raise HTTPException(503, detail={"code": "system_extras_save_failed", "message": "システム詳細設定を保存できませんでした。"}) from exc


@app.post("/api/v1/desktop/system-extras/repair-logs", dependencies=[Depends(_require_desktop_owner)])
def desktop_repair_logs(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_system_extras.repair_logs()
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, detail={"code": "repair_logs_failed", "message": "ログ最適化を実行できませんでした。"}) from exc


@app.get("/api/v1/rooms/{room_id}/chat-display-settings", dependencies=[Depends(_require_desktop_owner)])
def room_get_chat_display_settings(room_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_system_extras.get_chat_display_settings(room_id)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(503, detail={"code": "chat_display_read_failed", "message": "チャット表示設定を取得できませんでした。"}) from exc


@app.put("/api/v1/rooms/{room_id}/chat-display-settings", dependencies=[Depends(_require_desktop_owner)])
def room_save_chat_display_settings(
    room_id: str, payload: desktop_system_extras.ChatDisplaySettingsUpdate, response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_system_extras.save_chat_display_settings(room_id, payload)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, SettingsLockTimeout) as exc:
        raise HTTPException(503, detail={"code": "chat_display_save_failed", "message": "チャット表示設定を保存できませんでした。"}) from exc


def _require_desktop_message_action(action: str) -> None:
    if not _DESKTOP_MESSAGE_ACTIONS[action]:
        raise HTTPException(409, detail={"code": "desktop_message_writes_disabled",
                                         "message": "この環境では独自UIの発言編集を保留しています。"})


@app.get("/lite/", include_in_schema=False)
def lite_app() -> FileResponse:
    return FileResponse("mobile_app/index.html")


@app.get("/lite", include_in_schema=False)
def lite_app_redirect() -> RedirectResponse:
    return RedirectResponse(url="/lite/", status_code=307)


@app.get("/lite/manifest.webmanifest", include_in_schema=False)
def lite_manifest() -> FileResponse:
    return FileResponse("mobile_app/manifest.webmanifest", media_type="application/manifest+json")


@app.get("/lite/service-worker.js", include_in_schema=False)
def lite_service_worker() -> FileResponse:
    return FileResponse("mobile_app/service-worker.js", media_type="application/javascript")


@app.get("/lite/icon.png", include_in_schema=False)
def lite_icon() -> FileResponse:
    return FileResponse("icon.png", media_type="image/png")


@app.get("/lite/icon-maskable.png", include_in_schema=False)
def lite_icon_maskable() -> FileResponse:
    return FileResponse("icon-maskable.png", media_type="image/png")


@app.get("/lite/badge.png", include_in_schema=False)
def lite_badge() -> FileResponse:
    return FileResponse("mobile_app/badge.png", media_type="image/png")


@app.post("/api/v1/lite-travel/standby", dependencies=[Depends(require_api_auth)])
def prepare_lite_travel_standby(body: LiteStandbyPrepareRequest) -> dict:
    try:
        return lite_travel.prepare_standby_snapshot(
            body.room_ids,
            parallel_rooms=body.parallel_room_ids,
            retention_days=body.retention_days,
            automatic=body.automatic,
            include_core_memory=body.include_core_memory,
            include_episodic_memory=body.include_episodic_memory,
            episodic_memory_days=body.episodic_memory_days,
            recent_message_limit=body.recent_message_limit,
        )
    except lite_travel.LiteTravelError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/v1/lite-travel/standby", dependencies=[Depends(require_api_auth)])
def get_lite_travel_standby() -> dict:
    return {"manifest": lite_travel.latest_standby_manifest()}


@app.get("/api/v1/lite-travel/diagnostics", dependencies=[Depends(require_api_auth)])
def get_lite_travel_diagnostics() -> dict:
    return lite_travel.diagnose_worker()


@app.post("/api/v1/lite-travel/return", dependencies=[Depends(require_api_auth)])
def return_lite_travel_home(body: LiteTravelReturnRequest) -> dict:
    try:
        return lite_travel.online_return(body.travel_session_id)
    except lite_travel.LiteTravelError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc



class DesktopTravelAction(BaseModel):
    action: Literal["prepare", "depart", "return"]
    preview_id: UUID4 | None = None


@app.get("/api/v1/rooms/{room_id}/desktop-travel", dependencies=[Depends(_require_desktop_owner)])
def desktop_travel_status(room_id: str) -> dict:
    from api import desktop_travel
    try:
        return desktop_travel.status(room_id)
    except lite_travel.LiteTravelError as exc:
        raise HTTPException(status_code=409, detail={"message": str(exc)}) from exc


@app.post("/api/v1/rooms/{room_id}/desktop-travel", dependencies=[Depends(_require_desktop_owner)])
def desktop_travel_action(room_id: str, body: DesktopTravelAction) -> dict:
    from api import desktop_travel
    try:
        return desktop_travel.action(room_id, body.action, str(body.preview_id) if body.preview_id else None)
    except lite_travel.LiteTravelError as exc:
        raise HTTPException(status_code=409, detail={"message": str(exc)}) from exc


@app.get("/api/v1/rooms", response_model=list[RoomSummary], dependencies=[Depends(require_api_auth)])
def rooms() -> list[RoomSummary]:
    return service.list_rooms()


@app.get("/api/v1/rooms/{room_id}/status", response_model=RoomStatus, dependencies=[Depends(require_api_auth)])
def room_status(room_id: str) -> RoomStatus:
    try:
        return service.get_room_status(room_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get(
    "/api/v1/rooms/{room_id}/capabilities",
    response_model=ApiCapabilitiesResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_capabilities(room_id: str) -> ApiCapabilitiesResponse:
    try:
        return service.get_api_capabilities(room_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/v1/rooms/{room_id}/chat/history", response_model=ChatHistoryResponse, dependencies=[Depends(require_api_auth)])
def room_chat_history(
    room_id: str,
    limit: int = Query(12, ge=1, le=50),
    include_thoughts: bool = False,
    request: Request = None,
) -> ChatHistoryResponse:
    if include_thoughts:
        # read_chat grants cover the ordinary transcript only. Thought text is
        # an explicit owner opt-in and still follows the room display setting.
        settings = _settings()
        local_without_auth = not settings.get("require_auth", True) and not _is_public_bind_host(
            str(settings.get("host") or "127.0.0.1")
        )
        authorization = request.headers.get("authorization", "") if request is not None else ""
        token = _expected_token()
        supplied = authorization[len("Bearer "):].strip() if authorization.startswith("Bearer ") else ""
        if not local_without_auth and not (token and secrets.compare_digest(supplied, token)):
            raise HTTPException(status_code=403, detail="Thought logs require the owner token")
    try:
        if include_thoughts:
            return service.get_recent_chat_history(room_id, limit, include_thoughts=True)
        return service.get_recent_chat_history(room_id, limit)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get(
    "/api/v1/rooms/{room_id}/chat/history/page",
    response_model=ChatHistoryPageResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_chat_history_page(
    room_id: str,
    limit: int = Query(50, ge=1, le=50),
    before_cursor: Optional[str] = Query(default=None, max_length=16 * 1024),
    after_cursor: Optional[str] = Query(default=None, max_length=16 * 1024),
    include_thoughts: bool = False,
    request: Request = None,
) -> ChatHistoryPageResponse:
    if include_thoughts:
        # 思考本文は既存historyと同じく所有者Tokenとroom設定を要する。
        settings = _settings()
        local_without_auth = not settings.get("require_auth", True) and not _is_public_bind_host(
            str(settings.get("host") or "127.0.0.1")
        )
        authorization = request.headers.get("authorization", "") if request is not None else ""
        token = _expected_token()
        supplied = authorization[len("Bearer "):].strip() if authorization.startswith("Bearer ") else ""
        if not local_without_auth and not (token and secrets.compare_digest(supplied, token)):
            raise HTTPException(status_code=403, detail="Thought logs require the owner token")
    try:
        return service.get_chat_history_page(
            room_id,
            limit=limit,
            before_cursor=before_cursor,
            after_cursor=after_cursor,
            include_thoughts=include_thoughts,
        )
    except ValueError as exc:
        from api.chat_history_pagination import HistoryCursorError

        if isinstance(exc, HistoryCursorError):
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": str(exc)},
            ) from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/rooms/{room_id}/chat/history/search", dependencies=[Depends(_require_desktop_owner)])
def room_chat_history_search(
    room_id: str,
    response: Response,
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(30, ge=1, le=100),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_conversation_voice.search_history(room_id, q, limit)
    except RecordNotesError as exc:
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message": str(exc)}) from None
    except (OSError, ValueError):
        raise HTTPException(503, detail={"message": "会話履歴を検索できませんでした。"}) from None


@app.get(
    "/api/v1/rooms/{room_id}/chat/recovery-context",
    dependencies=[Depends(require_api_auth)],
)
def room_chat_recovery_context(room_id: str) -> dict:
    return _chat_execution_call(service.get_chat_recovery_context, room_id)


@app.get(
    "/api/v1/rooms/{room_id}/chat/recovery",
    dependencies=[Depends(require_api_auth)],
)
def room_chat_recovery_summary(
    room_id: str,
    recovery_context: str = Query(..., min_length=1, max_length=128),
    http_request: Request = None,
) -> dict:
    if http_request is None:
        return _chat_execution_call(service.get_chat_recovery_summary, room_id, recovery_context)
    principal = _chat_request_principal(http_request, room_id)
    return _chat_execution_call(service.get_chat_recovery_summary, room_id, recovery_context,
                                include_reply_card=principal == "owner" and _settings().get("require_auth", True))


@app.get(
    "/api/v1/rooms/{room_id}/chat/requests/{client_message_id}",
    dependencies=[Depends(require_api_auth)],
)
def room_chat_request_state(
    room_id: str,
    client_message_id: str = ApiPath(
        ...,
        min_length=1,
        max_length=200,
        pattern=r"^[A-Za-z0-9_.:-]{1,200}$",
    ),
    recovery_context: str = Query(..., min_length=1, max_length=128),
) -> dict:
    return _chat_execution_call(
        service.get_chat_request_state,
        room_id,
        client_message_id,
        recovery_context,
    )


@app.post(
    "/api/v1/rooms/{room_id}/chat/thoughts/translate",
    response_model=lite_thought_translation.LiteThoughtTranslationResponse,
    dependencies=[Depends(require_owner_api_auth)],
)
def room_chat_thoughts_translate(
    room_id: str,
    request: lite_thought_translation.LiteThoughtTranslationRequest,
) -> lite_thought_translation.LiteThoughtTranslationResponse:
    try:
        translated = lite_thought_translation.translate_thought_log(room_id, request.text)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Room not found") from exc
    except lite_thought_translation.ThoughtTranslationDisabledError as exc:
        raise HTTPException(status_code=403, detail="Thought translation is disabled") from exc
    except lite_thought_translation.ThoughtTranslationFailedError as exc:
        raise HTTPException(status_code=502, detail="Thought translation failed") from exc
    return lite_thought_translation.LiteThoughtTranslationResponse(text=translated)


@app.post("/api/v1/rooms/{room_id}/chat", response_model=ChatResponse, dependencies=[Depends(require_api_auth)])
async def room_chat(
    room_id: str,
    request: ChatRequest,
    http_request: Request = None,
) -> ChatResponse:
    if request.group:
        raise HTTPException(403, "グループ会話は独自UIの所有者用の送信先を使用してください。")
    if request.stream:
        raise HTTPException(status_code=501, detail="Streaming responses are not implemented yet")
    try:
        if request.source == "desktop_ui":
            _require_authenticated_desktop()
        principal = _chat_request_principal(http_request, room_id) if http_request is not None or request.recovery_context else None
        request._owner_project_read = principal == "owner"
        if request.recovery_context is None:
            # Preserve the legacy two-argument call for existing callers and
            # tests that use the non-durable chat contract.
            return await service.chat(room_id, request)
        return await service.chat(room_id, request, principal=principal)
    except lite_runtime_controls.LiteRequestStopped as e:
        raise HTTPException(status_code=409, detail={"code": "response_stopped", "client_message_id": e.request_id}) from e
    except ValueError as e:
        mapped = _chat_execution_http_exception(e)
        if mapped is not None:
            raise mapped from e
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/v1/rooms/{room_id}/chat/group", response_model=ChatResponse, dependencies=[Depends(_require_desktop_owner)])
async def room_group_chat(room_id: str, request: ChatRequest) -> ChatResponse:
    if request.group is None:
        raise HTTPException(400, "招待するルームを選択してください。")
    return await _chat_execution_call_async(service.chat, room_id, request, principal="owner")


@app.post(
    "/api/v1/rooms/{room_id}/chat/requests/{client_message_id}/resume",
    dependencies=[Depends(_require_desktop_owner)],
)
def room_chat_request_resume(
    room_id: str,
    request: ChatResumeRequest,
    client_message_id: str = ApiPath(
        ...,
        min_length=1,
        max_length=200,
        pattern=r"^[A-Za-z0-9_.:-]{1,200}$",
    ),
) -> dict:
    return _chat_execution_call(
        service.resume_chat_request_projection,
        room_id,
        client_message_id,
        request,
        principal="owner",
    )


@app.post(
    "/api/v1/rooms/{room_id}/chat/requests/{client_message_id}/restart",
    dependencies=[Depends(_require_desktop_owner)],
)
async def room_chat_request_restart(
    room_id: str,
    request: ChatRecoveryActionRequest,
    client_message_id: str = ApiPath(
        ...,
        min_length=1,
        max_length=200,
        pattern=r"^[A-Za-z0-9_.:-]{1,200}$",
    ),
) -> dict:
    return await _chat_execution_call_async(
        service.restart_chat_request_generation,
        room_id,
        client_message_id,
        request,
        principal="owner",
    )


@app.post(
    "/api/v1/rooms/{room_id}/chat/requests/{client_message_id}/continue",
    dependencies=[Depends(_require_desktop_owner)],
)
def room_chat_request_continue(
    room_id: str,
    request: ChatRecoveryActionRequest,
    client_message_id: str = ApiPath(
        ...,
        min_length=1,
        max_length=200,
        pattern=r"^[A-Za-z0-9_.:-]{1,200}$",
    ),
) -> dict:
    return _chat_execution_call(
        service.continue_chat_after_request,
        room_id,
        client_message_id,
        request,
        principal="owner",
    )


@app.put(
    "/api/v1/rooms/{room_id}/chat/messages/{entry_id}",
    response_model=ChatMessageMutationResponse,
    dependencies=[Depends(_require_desktop_owner)],
)
def room_chat_message_edit(
    room_id: str,
    request: ChatMessageMutationRequest,
    entry_id: str = ApiPath(..., min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$"),
) -> ChatMessageMutationResponse:
    _require_desktop_message_action("edit")
    return _chat_execution_call(
        service.edit_chat_message,
        room_id,
        entry_id,
        request,
        principal="owner",
    )


@app.delete(
    "/api/v1/rooms/{room_id}/chat/messages/{entry_id}",
    response_model=ChatMessageMutationResponse,
    dependencies=[Depends(_require_desktop_owner)],
)
def room_chat_message_delete(
    room_id: str,
    request: ChatMessageMutationRequest,
    entry_id: str = ApiPath(..., min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$"),
) -> ChatMessageMutationResponse:
    _require_desktop_message_action("delete")
    return _chat_execution_call(
        service.delete_chat_message,
        room_id,
        entry_id,
        request,
        principal="owner",
    )


@app.get(
    "/api/v1/rooms/{room_id}/chat/messages/{entry_id}/mutation",
    response_model=ChatMessageMutationReadResponse,
    dependencies=[Depends(_require_desktop_owner)],
)
def room_chat_message_mutation(
    room_id: str,
    edit_token: str = Query(..., min_length=1, max_length=16 * 1024),
    action_id: str = Query(..., min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.:-]{1,200}$"),
    entry_id: str = ApiPath(..., min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$"),
) -> ChatMessageMutationReadResponse:
    return _chat_execution_call(
        service.read_chat_message_mutation,
        room_id,
        entry_id,
        edit_token,
        action_id,
        principal="owner",
    )


@app.post(
    "/api/v1/rooms/{room_id}/chat/messages/{entry_id}/regeneration",
    dependencies=[Depends(_require_desktop_owner)],
)
def room_chat_message_regeneration(
    room_id: str, request: ChatMessageRegenerationRequest,
    entry_id: str = ApiPath(..., min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$"),
) -> dict:
    _require_desktop_message_action("regenerate")
    return _chat_execution_call(service.regenerate_chat_message, room_id, entry_id, request, principal="owner")


@app.get(
    "/api/v1/rooms/{room_id}/chat/messages/{entry_id}/regeneration/preview",
    dependencies=[Depends(_require_desktop_owner)],
)
def room_chat_message_regeneration_preview(
    room_id: str, response: Response,
    edit_token: str = Query(..., min_length=1, max_length=16 * 1024),
    entry_id: str = ApiPath(..., min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$"),
) -> dict:
    from api.chat_message_regeneration import preview_history

    _require_desktop_message_action("regenerate")
    response.headers["Cache-Control"] = "no-store"
    return _chat_execution_call(preview_history, room_id, entry_id, edit_token)


@app.get(
    "/api/v1/rooms/{room_id}/chat/messages/{entry_id}/regeneration",
    dependencies=[Depends(_require_desktop_owner)],
)
def room_chat_message_regeneration_result(
    room_id: str,
    edit_token: str = Query(..., min_length=1, max_length=16 * 1024),
    action_id: str = Query(..., min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.:-]{1,200}$"),
    entry_id: str = ApiPath(..., min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$"),
) -> dict:
    return _chat_execution_call(service.read_chat_message_regeneration, room_id, entry_id, edit_token, action_id, principal="owner")


@app.post(
    "/api/v1/rooms/{room_id}/chat/regenerate",
    response_model=ChatResponse,
    dependencies=[Depends(require_api_auth)],
)
async def room_chat_regenerate(room_id: str, request: ChatRegenerateRequest) -> ChatResponse:
    try:
        return await service.regenerate_chat(room_id, request)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@app.post("/api/v1/rooms/{room_id}/chat/attachments/check",
            response_model=ChatAttachmentCheckResponse,
            dependencies=[Depends(require_api_auth)])
def room_chat_attachment_check(room_id: str, request: ChatAttachmentCheckRequest) -> ChatAttachmentCheckResponse:
    from api.chat_execution_service import ChatExecutionError, check_attachment_support
    try:
        return ChatAttachmentCheckResponse(**check_attachment_support(room_id, request.attachments))
    except ChatExecutionError as exc:
        raise HTTPException(status_code=exc.status_code,
                            detail={"code": exc.code, "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "invalid_attachment", "message": str(exc)}) from exc


@app.post("/api/v1/rooms/{room_id}/uploads", response_model=UploadResponse, dependencies=[Depends(require_api_auth)])
async def room_upload(
    room_id: str,
    file: UploadFile = File(...),
    static_image: bool = False,
    chat_attachment: bool = False,
) -> UploadResponse:
    try:
        from api.chat_attachment_limits import MAX_USER_ATTACHMENT_BYTES
        data = await file.read(MAX_USER_ATTACHMENT_BYTES + 1) if chat_attachment else await file.read()
        if static_image:
            return await service.save_static_chat_upload(room_id, file.filename or "upload", data)
        return await service.save_upload(
            room_id,
            file.filename or "upload",
            file.content_type or "",
            data,
            chat_attachment=chat_attachment,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/v1/rooms/{room_id}/voice/transcribe", response_model=TranscriptionResponse, dependencies=[Depends(require_api_auth)])
async def room_voice_transcribe(room_id: str, file: UploadFile = File(...)) -> TranscriptionResponse:
    try:
        data = await file.read()
        return await service.transcribe_voice(room_id, file.filename or "voice.webm", file.content_type or "", data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/v1/rooms/{room_id}/tts", response_model=TtsResponse, dependencies=[Depends(require_api_auth)])
async def room_tts(room_id: str, request: TtsRequest) -> TtsResponse:
    try:
        return await service.synthesize_speech(room_id, request)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/v1/audio", dependencies=[Depends(require_api_auth)])
def audio(path: str = Query(..., min_length=1)) -> FileResponse:
    try:
        audio_path = service.resolve_audio_path(path)
        return FileResponse(str(audio_path))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/v1/rooms/{room_id}/audio", dependencies=[Depends(require_api_auth)])
def room_audio(room_id: str, path: str = Query(..., min_length=1)) -> FileResponse:
    try:
        audio_path = service.resolve_room_audio_path(room_id, path)
        return FileResponse(str(audio_path))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/v1/assets", dependencies=[Depends(require_api_auth)])
def asset(path: str = Query(..., min_length=1)) -> FileResponse:
    try:
        asset_path = service.resolve_asset_path(path)
        return FileResponse(str(asset_path))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/v1/rooms/{room_id}/assets", dependencies=[Depends(require_api_auth)])
def room_asset(room_id: str, path: str = Query(..., min_length=1)) -> FileResponse:
    try:
        asset_path = service.resolve_room_asset_path(room_id, path, allow_chat_files=True)
        headers = {"X-Content-Type-Options": "nosniff"}
        if asset_path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
            headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(asset_path.name)}"
        return FileResponse(str(asset_path), headers=headers)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.post("/api/v1/rooms/{room_id}/events", response_model=EventResponse, dependencies=[Depends(require_api_auth)])
def room_events(room_id: str, request: EventRequest) -> EventResponse:
    try:
        return service.record_event(room_id, request)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get(
    "/api/v1/notifications/events/settings",
    response_model=EventNotificationSettingsResponse,
    dependencies=[Depends(require_api_auth)],
)
def event_notification_settings() -> EventNotificationSettingsResponse:
    return service.get_event_notification_settings()


@app.put(
    "/api/v1/notifications/events/settings",
    response_model=EventNotificationSettingsResponse,
    dependencies=[Depends(require_api_auth)],
)
def update_event_notification_settings(
    request: Request,
    settings_request: EventNotificationSettingsRequest,
) -> EventNotificationSettingsResponse:
    try:
        response = service.update_event_notification_settings(settings_request)
        _audit_management_success(request, "event_notification_settings")
        return response
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/v1/push/vapid-public-key", response_model=PushPublicKeyResponse, dependencies=[Depends(require_api_auth)])
def push_vapid_public_key() -> PushPublicKeyResponse:
    return service.get_push_public_key()


@app.post(
    "/api/v1/rooms/{room_id}/push/subscriptions",
    response_model=PushSubscriptionResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_push_subscribe(room_id: str, request: PushSubscriptionRequest) -> PushSubscriptionResponse:
    try:
        return service.subscribe_push(room_id, request)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get(
    "/api/v1/rooms/{room_id}/push/vapid-public-key",
    response_model=PushPublicKeyResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_push_vapid_public_key(room_id: str) -> PushPublicKeyResponse:
    try:
        return service.get_room_push_public_key(room_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.delete(
    "/api/v1/rooms/{room_id}/push/subscriptions/{subscription_id}",
    response_model=PushSubscriptionResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_push_unsubscribe(request: Request, room_id: str, subscription_id: str) -> PushSubscriptionResponse:
    try:
        response = service.unsubscribe_push(room_id, subscription_id)
        _audit_management_success(request, "push_unsubscribe", f"room={room_id} status={response.status}")
        return response
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get(
    "/api/v1/rooms/{room_id}/push/status",
    response_model=PushStatusResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_push_status(room_id: str) -> PushStatusResponse:
    try:
        return service.get_push_status(room_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post(
    "/api/v1/rooms/{room_id}/push/test",
    response_model=PushSendResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_push_test(room_id: str, request: PushTestRequest) -> PushSendResponse:
    try:
        return service.send_push_test(room_id, request)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/v1/rooms/{room_id}/memory/search", response_model=MemorySearchResponse, dependencies=[Depends(require_api_auth)])
def memory_search(
    room_id: str,
    query: str = Query(..., min_length=1),
    limit: int = Query(5, ge=1, le=20),
) -> MemorySearchResponse:
    try:
        return service.search_memory(room_id, query, limit)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/v1/rooms/{room_id}/letters", response_model=LetterListResponse, dependencies=[Depends(require_api_auth)])
def room_letters(
    room_id: str,
    limit: int = Query(100, ge=1, le=200, description="取得する最大件数（新しい順）"),
) -> LetterListResponse:
    try:
        return service.list_letters(room_id, limit=limit)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/v1/rooms/{room_id}/letters/{letter_id}", response_model=LetterDetailResponse, dependencies=[Depends(require_api_auth)])
def room_letter(
    room_id: str,
    letter_id: str,
) -> LetterDetailResponse:
    try:
        return service.get_letter(room_id, letter_id, mark_read=False)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.post("/api/v1/rooms/{room_id}/letters/{letter_id}/read", response_model=LetterDetailResponse,
          dependencies=[Depends(_require_desktop_owner)])
def room_mark_letter_read(room_id: str, letter_id: str) -> LetterDetailResponse:
    try:
        return service.get_letter(room_id, letter_id, mark_read=True)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.delete("/api/v1/rooms/{room_id}/letters/{letter_id}", dependencies=[Depends(_require_desktop_owner)])
def room_delete_letter(room_id: str, letter_id: str, confirmed: bool = Query(False)) -> dict:
    if not confirmed:
        raise HTTPException(400, "手紙の削除には確認が必要です。")
    try:
        service.delete_letter(room_id, letter_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"room_id": room_id, "id": letter_id, "deleted": True}


@app.post("/api/v1/rooms/{room_id}/avatar-touch-events", dependencies=[Depends(_require_desktop_owner)])
def save_avatar_touch_event(room_id: str, request: avatar_touch_journal.AvatarTouchEvent, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return avatar_touch_journal.save(room_id, request)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc


@app.get("/api/v1/rooms/{room_id}/avatar/contact-options", dependencies=[Depends(_require_desktop_owner)])
def get_avatar_contact_options(room_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return avatar_contact_options.get_options(room_id)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail={
            "code": "avatar_contact_options_read_failed", "message": "部位一覧を取得できません。",
        }) from exc


@app.put("/api/v1/rooms/{room_id}/avatar/contact-options", dependencies=[Depends(_require_desktop_owner)])
def put_avatar_contact_options(room_id: str, request: avatar_contact_options.ContactOptionsUpdate, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return avatar_contact_options.put_options(room_id, request)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail={
            "code": "avatar_contact_options_save_unconfirmed", "message": "部位一覧の保存結果を確認できません。",
        }) from exc


@app.get("/api/v1/rooms/{room_id}/avatar/touch-settings/{image_sha256}", dependencies=[Depends(_require_desktop_owner)])
def get_avatar_touch_settings(room_id: str, image_sha256: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return avatar_touch_settings.get_settings(room_id, image_sha256)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail={
            "code": "avatar_touch_settings_read_failed", "message": "タッチ設定を取得できません。",
        }) from exc


@app.put("/api/v1/rooms/{room_id}/avatar/touch-settings/{image_sha256}", dependencies=[Depends(_require_desktop_owner)])
def put_avatar_touch_settings(
    room_id: str, image_sha256: str, request: avatar_touch_settings.AvatarTouchSettingsUpdate,
    response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return avatar_touch_settings.put_settings(room_id, image_sha256, request)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail={
            "code": "avatar_touch_settings_save_unconfirmed", "message": "タッチ設定の保存結果を確認できません。",
        }) from exc


@app.post("/api/v1/rooms/{room_id}/avatar/cheek-strokes", dependencies=[Depends(_require_desktop_owner)])
async def create_avatar_cheek_stroke(room_id: str, request: avatar_touch_journal.AvatarTouchEvent, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return await avatar_cheek_stroke.stroke(room_id, request)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc


@app.get("/api/v1/rooms/{room_id}/avatar/cheek-strokes/{event_id}", dependencies=[Depends(_require_desktop_owner)])
def avatar_cheek_stroke_status(room_id: str, event_id: UUID4, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return avatar_cheek_stroke.status(room_id, event_id)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc


@app.post("/api/v1/rooms/{room_id}/heartbeat/finale", dependencies=[Depends(_require_desktop_owner)])
async def heartbeat_game_finale(room_id: str, request: heartbeat_finale.Round, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return await heartbeat_finale.finale(room_id, request)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc


@app.post("/api/v1/rooms/{room_id}/avatar/hand-offers", dependencies=[Depends(_require_desktop_owner)])
async def create_avatar_hand_offer(room_id: str, request: avatar_hand_offer.HandOffer, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return await avatar_hand_offer.offer(room_id, request)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc


@app.get("/api/v1/rooms/{room_id}/avatar/hand-offers/{operation_id}", dependencies=[Depends(_require_desktop_owner)])
def avatar_hand_offer_status(room_id: str, operation_id: UUID4, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return avatar_hand_offer.status(room_id, operation_id)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc


@app.get("/api/v1/rooms/{room_id}/memory-context", dependencies=[Depends(_require_desktop_owner)])
def room_memory_context(room_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _memory_context_call(desktop_memory_context.get, room_id)


@app.put("/api/v1/rooms/{room_id}/memory-context", dependencies=[Depends(_require_desktop_owner)])
def room_save_memory_context(room_id: str, payload: desktop_memory_context.MemoryContextUpdate, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _memory_context_call(desktop_memory_context.put, room_id, payload)


def _memory_context_call(operation, *args):
    try:
        return operation(*args)
    except RecordNotesError as exc:
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message": str(exc)}) from None
    except SettingsConflictError:
        raise HTTPException(409, detail={"code": "memory_context_conflict",
                                        "message": "別の画面で設定が更新されました。"}) from None
    except (OSError, ValueError, SettingsLockTimeout):
        raise HTTPException(503, detail={"message": "記憶・知識の設定を確認できませんでした。"}) from None


@app.get("/api/v1/rooms/{room_id}/conversation-voice", dependencies=[Depends(_require_desktop_owner)])
def room_conversation_voice(room_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _conversation_voice_call(desktop_conversation_voice.get, room_id)


@app.put("/api/v1/rooms/{room_id}/conversation-voice", dependencies=[Depends(_require_desktop_owner)])
def room_save_conversation_voice(
    room_id: str, payload: desktop_conversation_voice.ConversationVoiceUpdate, response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _conversation_voice_call(desktop_conversation_voice.put, room_id, payload)


@app.post("/api/v1/rooms/{room_id}/conversation-voice/gemini-tts-models", dependencies=[Depends(_require_desktop_owner)])
def room_refresh_gemini_tts_models(room_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _conversation_voice_call(desktop_conversation_voice.refresh_gemini_tts_models, room_id)


@app.get("/api/v1/rooms/{room_id}/chat/token-usage", dependencies=[Depends(_require_desktop_owner)])
def room_chat_token_usage(room_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _conversation_voice_call(desktop_conversation_extras.get_token_usage, room_id)


@app.get("/api/v1/rooms/{room_id}/chat/attachments/past", dependencies=[Depends(_require_desktop_owner)])
def room_past_attachments(
    room_id: str, response: Response, limit: int = Query(40, ge=1, le=100),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _conversation_voice_call(desktop_conversation_extras.list_past_attachments, room_id, limit)


@app.post("/api/v1/rooms/{room_id}/chat/attachments/activate", dependencies=[Depends(_require_desktop_owner)])
def room_activate_past_attachment(
    room_id: str, payload: desktop_conversation_extras.ActivatePastAttachmentRequest, response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _conversation_voice_call(desktop_conversation_extras.activate_past_attachment, room_id, payload)


@app.get("/api/v1/rooms/{room_id}/user-image-gen/options", dependencies=[Depends(_require_desktop_owner)])
def room_user_image_gen_options(room_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _conversation_voice_call(desktop_conversation_extras.get_user_image_gen_options, room_id)


@app.post("/api/v1/rooms/{room_id}/user-image-gen/templates", dependencies=[Depends(_require_desktop_owner)])
def room_user_image_gen_templates(
    room_id: str, payload: desktop_conversation_extras.UserImageTemplateRequest, response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _conversation_voice_call(desktop_conversation_extras.update_user_image_template, room_id, payload)


@app.post("/api/v1/rooms/{room_id}/user-image-gen/prompt", dependencies=[Depends(_require_desktop_owner)])
def room_user_image_gen_prompt(
    room_id: str, payload: desktop_conversation_extras.UserImagePromptRequest, response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _conversation_voice_call(desktop_conversation_extras.generate_user_image_prompt, room_id, payload)


@app.post("/api/v1/rooms/{room_id}/user-image-gen/generate", dependencies=[Depends(_require_desktop_owner)])
def room_user_image_gen_generate(
    room_id: str, payload: desktop_conversation_extras.UserImageGenerateRequest, response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _conversation_voice_call(desktop_conversation_extras.generate_user_image, room_id, payload)


def _conversation_voice_call(operation, *args):
    try:
        return operation(*args)
    except RecordNotesError as exc:
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message": str(exc)}) from None
    except SettingsConflictError:
        raise HTTPException(409, detail={"code": "conversation_voice_conflict",
                                        "message": "別の画面で会話・音声設定が更新されました。"}) from None
    except (OSError, ValueError, SettingsLockTimeout):
        raise HTTPException(503, detail={"message": "会話・音声設定を確認できませんでした。"}) from None


@app.get("/api/v1/rooms/{room_id}/model-settings", dependencies=[Depends(_require_desktop_owner)])
def room_model_settings(room_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_model_settings.get_settings(room_id)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail={
            "code": "model_settings_read_failed", "message": "モデル設定を取得できませんでした。",
        }) from exc


@app.put("/api/v1/rooms/{room_id}/model-settings", dependencies=[Depends(_require_desktop_owner)])
def room_save_model_settings(
    room_id: str, request: desktop_model_settings.ModelSettingsUpdate, response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_model_settings.put_settings(room_id, request)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except SettingsConflictError as exc:
        raise HTTPException(status_code=409, detail={
            "code": "model_settings_conflict", "message": "別の画面で設定が更新されました。最新の設定を確認してください。",
        }) from exc
    except (OSError, ValueError, RuntimeError, SettingsLockTimeout) as exc:
        raise HTTPException(status_code=503, detail={
            "code": "model_settings_save_unconfirmed", "message": "モデル設定の保存結果を確認できませんでした。",
        }) from exc


@app.post("/api/v1/rooms/{room_id}/model-settings/conversation-models", dependencies=[Depends(_require_desktop_owner)])
def room_refresh_conversation_models(
    room_id: str, request: desktop_model_settings.ConversationCatalogRefresh, response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_model_settings.refresh_conversation_catalog(room_id, request)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except SettingsConflictError as exc:
        raise HTTPException(status_code=409, detail={
            "code": "model_settings_conflict", "message": "別の画面で設定が更新されました。最新の設定を確認してください。",
        }) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail={
            "code": "model_catalog_unavailable", "message": "モデル一覧を取得できませんでした。以前の候補を保持しました。",
        }) from exc


@app.get("/api/v1/rooms/{room_id}/model-settings/extras", dependencies=[Depends(_require_desktop_owner)])
def room_get_model_extras(room_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_model_extras.get_model_extras(room_id)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail={"code": "model_extras_read_failed", "message": "推論・生成パラメータ設定を取得できませんでした。"}) from exc


@app.put("/api/v1/rooms/{room_id}/model-settings/reasoning", dependencies=[Depends(_require_desktop_owner)])
def room_save_reasoning_settings(
    room_id: str, payload: desktop_model_extras.ReasoningSettingsUpdate, response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_model_extras.save_reasoning_settings(room_id, payload)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, SettingsLockTimeout) as exc:
        raise HTTPException(status_code=503, detail={"code": "reasoning_save_failed", "message": "推論設定を保存できませんでした。"}) from exc


@app.put("/api/v1/rooms/{room_id}/model-settings/generation", dependencies=[Depends(_require_desktop_owner)])
def room_save_generation_settings(
    room_id: str, payload: desktop_model_extras.GenerationSettingsUpdate, response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_model_extras.save_generation_settings(room_id, payload)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, SettingsLockTimeout) as exc:
        raise HTTPException(status_code=503, detail={"code": "generation_save_failed", "message": "生成パラメータ設定を保存できませんでした。"}) from exc


@app.put("/api/v1/rooms/{room_id}/model-settings/explicit-cache", dependencies=[Depends(_require_desktop_owner)])
def room_save_explicit_cache_settings(
    room_id: str, payload: desktop_model_extras.ExplicitCacheUpdate, response: Response,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return desktop_model_extras.save_explicit_cache_settings(room_id, payload)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
    except (OSError, ValueError, SettingsLockTimeout) as exc:
        raise HTTPException(status_code=503, detail={"code": "explicit_cache_save_failed", "message": "Explicitキャッシュ設定を保存できませんでした。"}) from exc


@app.get("/api/v1/rooms/{room_id}/appearance", dependencies=[Depends(_require_desktop_owner)])
def room_appearance(room_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    from api.appearance_settings import get_appearance
    try:
        return get_appearance(room_id)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code":exc.code,"message":str(exc)}) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail={"code":"appearance_read_failed","message":"外観設定を取得できません。初期値で保存せず保留します。"}) from exc


@app.put("/api/v1/rooms/{room_id}/appearance", dependencies=[Depends(_require_desktop_owner)])
def room_save_appearance(room_id: str, request: AppearanceUpdateRequest, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    from api.appearance_settings import save_appearance
    try:
        return save_appearance(room_id, request.scope, request.base_revision, request.changes, inherit_all=request.inherit_all)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code":exc.code,"message":str(exc)}) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail={"code":"appearance_save_unconfirmed","message":"保存結果を確認できません。調整内容を保持し、最新の設定を確認してください。"}) from exc


def _background_error(exc):
    if isinstance(exc,RecordNotesError):
        return HTTPException(status_code=exc.status_code,detail={"code":exc.code,"message":str(exc)})
    return HTTPException(status_code=503,detail={"code":"background_unconfirmed","message":"背景の状態を確認できません。現在の背景と選択内容を保持してください。"})


@app.get("/api/v1/rooms/{room_id}/appearance/background", dependencies=[Depends(_require_desktop_owner)])
def room_background(room_id: str, response: Response) -> dict:
    from api.room_backgrounds import get_background
    response.headers["Cache-Control"]="no-store"
    try:return get_background(room_id)
    except (ValueError,OSError,RuntimeError) as exc:raise _background_error(exc) from exc


@app.post("/api/v1/rooms/{room_id}/appearance/background", dependencies=[Depends(_require_desktop_owner)])
async def room_background_upload(room_id: str, request: Request, response: Response,
    base_revision: str = Header(..., alias="If-Match", pattern=r"^[0-9a-f]{64}$"),
    appearance_revision: Optional[str] = Header(None,alias="X-Appearance-Revision",pattern=r"^[0-9a-f]{64}$"),
    source: str = Query("upload"), show: Optional[bool] = Query(None)) -> dict:
    from api.room_backgrounds import preflight,save_upload,MAX_IMAGE_BYTES
    response.headers["Cache-Control"]="no-store"
    try:
        preflight(room_id,base_revision,show=show,appearance_revision=appearance_revision)
        if source not in ("location","upload"):raise RecordNotesError("invalid_background_source","背景の選択を確認してください。",422)
        size=request.headers.get("Content-Length")
        if size and int(size)>MAX_IMAGE_BYTES:raise RecordNotesError("background_too_large","背景画像は20MiBまでです。",413)
        data=bytearray()
        async for chunk in request.stream():
            if len(data)+len(chunk)>MAX_IMAGE_BYTES:raise RecordNotesError("background_too_large","背景画像は20MiBまでです。",413)
            data.extend(chunk)
        return save_upload(room_id,bytes(data),base_revision,source,show=show,appearance_revision=appearance_revision)
    except (ValueError,OSError,RuntimeError) as exc:raise _background_error(exc) from exc


@app.put("/api/v1/rooms/{room_id}/appearance/background", dependencies=[Depends(_require_desktop_owner)])
def room_background_select(room_id: str, request: BackgroundSelectRequest, response: Response) -> dict:
    from api.room_backgrounds import select_source
    response.headers["Cache-Control"]="no-store"
    try:return select_source(room_id,request.base_revision,request.source,show=request.show,appearance_revision=request.appearance_revision)
    except (ValueError,OSError,RuntimeError) as exc:raise _background_error(exc) from exc


@app.delete("/api/v1/rooms/{room_id}/appearance/background", dependencies=[Depends(_require_desktop_owner)])
def room_background_clear(room_id: str, request: BackgroundClearRequest, response: Response) -> dict:
    from api.room_backgrounds import clear_background
    response.headers["Cache-Control"]="no-store"
    try:return clear_background(room_id,request.base_revision,request.confirmed)
    except (ValueError,OSError,RuntimeError) as exc:raise _background_error(exc) from exc


@app.get("/api/v1/rooms/{room_id}/appearance/background/image", dependencies=[Depends(_require_desktop_owner)])
def room_background_image(room_id: str, revision: str = Query(...,pattern=r"^[0-9a-f]{64}$")) -> Response:
    from api.room_backgrounds import read_background
    try:
        content,media_type=read_background(room_id,revision)
        return Response(content=content,media_type=media_type,headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
    except (ValueError,OSError,RuntimeError) as exc:raise _background_error(exc) from exc


def _animation_error(exc):
    if isinstance(exc, RecordNotesError):
        return HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)})
    return HTTPException(status_code=503, detail={
        "code": "animation_unconfirmed", "message": "アニメーションの保存状態を確認できません。",
    })


@app.get("/api/v1/rooms/{room_id}/avatar/animation", dependencies=[Depends(_require_desktop_owner)])
def room_avatar_animation(room_id: str, response: Response) -> dict:
    from api import avatar_animation
    response.headers["Cache-Control"] = "no-store"
    try:
        return avatar_animation.get(room_id)
    except (OSError, ValueError, RuntimeError) as exc:
        raise _animation_error(exc) from exc


@app.put("/api/v1/rooms/{room_id}/avatar/animation", dependencies=[Depends(_require_desktop_owner)])
async def save_room_avatar_animation(room_id: str, request: Request, response: Response) -> dict:
    from api import avatar_animation
    from pydantic import ValidationError
    from starlette.concurrency import run_in_threadpool

    response.headers["Cache-Control"] = "no-store"
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > avatar_animation.MAX_REQUEST_BYTES:
            raise HTTPException(status_code=413, detail={"message": "各画像は4 MiBまでです。"})
        body.extend(chunk)
    try:
        payload = avatar_animation.SaveAnimation.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail={"message": "画像と割り当てを確認してください。"}) from exc
    try:
        return await run_in_threadpool(avatar_animation.save, room_id, payload)
    except (OSError, ValueError, RuntimeError) as exc:
        raise _animation_error(exc) from exc


@app.get("/api/v1/rooms/{room_id}/avatar/animation/image/{slot}", dependencies=[Depends(_require_desktop_owner)])
def room_avatar_animation_image(room_id: str, slot: str, revision: str = Query(..., pattern=r"^[0-9a-f]{64}$")) -> Response:
    from api import avatar_animation
    if slot not in {"idle", "grip"}:
        raise HTTPException(status_code=404)
    try:
        data, media_type = avatar_animation.read_image(room_id, slot, revision)
        return Response(content=data, media_type=media_type, headers={
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        })
    except (OSError, ValueError, RuntimeError) as exc:
        raise _animation_error(exc) from exc



def _blink_error(exc):
    if isinstance(exc, RecordNotesError):
        return HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)})
    return HTTPException(status_code=503, detail={"code":"blink_unconfirmed", "message":"瞬きの処理結果を確認できません。"})


@app.get("/api/v1/rooms/{room_id}/avatar/blink", dependencies=[Depends(_require_desktop_owner)])
def room_avatar_blink(room_id: str, response: Response, target: avatar_blink.Target = "desktop",
                      slot: str | None = None) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return avatar_blink.get(room_id, target, slot)
    except (RuntimeError, OSError, ValueError) as exc:
        raise _blink_error(exc) from exc


@app.post("/api/v1/rooms/{room_id}/avatar/blink/detect", dependencies=[Depends(_require_desktop_owner)])
def detect_room_avatar_eyes(room_id: str, request: avatar_blink.DetectEyes, response: Response,
                            target: avatar_blink.Target = "desktop", slot: str | None = None) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return avatar_blink.detect(room_id, request, target, slot)
    except (RuntimeError, OSError, ValueError) as exc:
        raise _blink_error(exc) from exc


async def _blink_payload(request, schema, frame_count):
    from pydantic import ValidationError

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > frame_count * avatar_blink.MAX_ENCODED + 4096:
            raise HTTPException(status_code=413, detail={"message":"瞬きのPNGは1枚8 MiBまでです。"})
        body.extend(chunk)
    try:
        return schema.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail={"message":"画像と目元の指定を確認してください。"}) from exc


@app.post("/api/v1/rooms/{room_id}/avatar/blink/preview", dependencies=[Depends(_require_desktop_owner)])
async def generate_room_avatar_blink(room_id: str, request: Request, target: avatar_blink.Target = "desktop",
                                    slot: str | None = None) -> Response:
    from starlette.concurrency import run_in_threadpool

    payload = await _blink_payload(request, avatar_blink.GenerateBlink, 1)
    try:
        png = await run_in_threadpool(avatar_blink.generate, room_id, payload, target, slot)
        return Response(png, media_type="image/png",
                        headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
    except Exception as exc:
        raise _blink_error(exc) from exc


@app.put("/api/v1/rooms/{room_id}/avatar/blink", dependencies=[Depends(_require_desktop_owner)])
async def save_room_avatar_blink(room_id: str, request: Request, response: Response,
                                target: avatar_blink.Target = "desktop", slot: str | None = None) -> dict:
    from starlette.concurrency import run_in_threadpool

    payload = await _blink_payload(request, avatar_blink.SaveBlink, 2)
    try:
        response.headers["Cache-Control"] = "no-store"
        return await run_in_threadpool(avatar_blink.save, room_id, payload, target, slot)
    except (RuntimeError, OSError, ValueError) as exc:
        raise _blink_error(exc) from exc


@app.get("/api/v1/rooms/{room_id}/avatar/blink/image", dependencies=[Depends(_require_desktop_owner)])
def room_avatar_blink_image(room_id: str, revision: str = Query(..., pattern=avatar_blink.HASH),
                           frame: avatar_blink.Frame = Query("closed"), target: avatar_blink.Target = "desktop",
                           slot: str | None = None) -> Response:
    try:
        return Response(avatar_blink.read(room_id, revision, frame, target, slot), media_type="image/png",
                        headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
    except (RuntimeError, OSError, ValueError) as exc:
        raise _blink_error(exc) from exc


def _avatar_expressions_error(exc):
    if isinstance(exc, RecordNotesError):
        return _animation_error(exc)
    return HTTPException(status_code=503, detail={
        "code": "avatar_expressions_unconfirmed", "message": "アバター・表情の設定を確認できません。",
    })


@app.get("/api/v1/rooms/{room_id}/avatar/expressions", dependencies=[Depends(_require_desktop_owner)])
def room_avatar_expressions(room_id: str, response: Response) -> dict:
    from api import avatar_expressions
    response.headers["Cache-Control"] = "no-store"
    try:
        return avatar_expressions.get(room_id)
    except (OSError, ValueError, RuntimeError) as exc:
        raise _avatar_expressions_error(exc) from exc


@app.post("/api/v1/rooms/{room_id}/avatar/expressions/names", dependencies=[Depends(_require_desktop_owner)])
def edit_expression_name(room_id: str, request: avatar_transfer.EditName, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return avatar_transfer.edit_name(room_id, request)
    except (OSError, ValueError, RuntimeError) as exc:
        raise _avatar_expressions_error(exc) from exc


@app.post("/api/v1/rooms/{room_id}/avatar/apply-olivie", dependencies=[Depends(_require_desktop_owner)])
def apply_olivie_avatar(room_id: str, response: Response) -> dict:
    from api import olivie_avatar

    response.headers["Cache-Control"] = "no-store"
    try:
        return olivie_avatar.apply(room_id)
    except (OSError, ValueError, RuntimeError, TimeoutError) as exc:
        raise _avatar_expressions_error(exc) from exc


@app.post("/api/v1/rooms/{room_id}/avatar/transfer", dependencies=[Depends(_require_desktop_owner)])
def transfer_avatar(room_id: str, request: avatar_transfer.Transfer, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return avatar_transfer.transfer(room_id, request)
    except (OSError, ValueError, RuntimeError) as exc:
        raise _avatar_expressions_error(exc) from exc


@app.put("/api/v1/rooms/{room_id}/avatar/expressions", dependencies=[Depends(_require_desktop_owner)])
async def save_room_avatar_expressions(room_id: str, request: Request, response: Response) -> dict:
    from api import avatar_animation, avatar_expressions
    from pydantic import ValidationError
    from starlette.concurrency import run_in_threadpool

    response.headers["Cache-Control"] = "no-store"
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > avatar_animation.MAX_ENCODED * 2 + 32768:
            raise HTTPException(status_code=413, detail={"message": "各画像は4 MiBまでです。"})
        body.extend(chunk)
    try:
        payload = avatar_expressions.SaveExpressions.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail={"message": "画像と割り当てを確認してください。"}) from exc
    try:
        return await run_in_threadpool(avatar_expressions.save, room_id, payload)
    except (OSError, ValueError, RuntimeError) as exc:
        raise _avatar_expressions_error(exc) from exc


@app.post("/api/v1/rooms/{room_id}/avatar/expressions/background-preview",
          dependencies=[Depends(_require_desktop_owner)])
async def room_avatar_background_preview(room_id: str, request: Request, slot: str = Query(..., max_length=64),
                                         version: str | None = Query(None, max_length=80),
                                         engine: Literal["local", "ai"] = "local",
                                         model: str | None = Query(None, min_length=1, max_length=168)) -> Response:
    from api import avatar_animation, avatar_cutout, avatar_expressions
    from api.record_notes import room_root
    from starlette.concurrency import run_in_threadpool

    try:
        if slot == "profile" or slot not in avatar_expressions.expression_names(room_root(room_id)):
            raise RecordNotesError("avatar_slot_invalid", "処理する表情を確認してください。", 422)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > avatar_animation.MAX_IMAGE_BYTES:
                raise RecordNotesError("avatar_cutout_input", "透過する画像は4 MiBまでです。", 413)
            body.extend(chunk)
        if version is not None and not body:
            content, _ = await run_in_threadpool(avatar_expressions.read_image, room_id, slot, version)
        elif version is None and body:
            content = bytes(body)
        else:
            raise RecordNotesError("avatar_cutout_source", "表情に登録した画像か、新しい画像を選んでください。", 422)
        if engine == "ai":
            png = await run_in_threadpool(avatar_cutout.remove_background_with_ai, content, model)
        else:
            png = await run_in_threadpool(avatar_cutout.remove_background, content)
        return Response(content=png, media_type="image/png", headers={
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        })
    except RecordNotesError as exc:
        raise _avatar_expressions_error(exc) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail={
            "code": "avatar_cutout_failed", "message": "背景を透過できませんでした。",
        }) from exc


@app.get("/api/v1/rooms/{room_id}/avatar/expressions/image/{slot}", dependencies=[Depends(_require_desktop_owner)])
def room_avatar_expressions_image(room_id: str, slot: str, version: str = Query(..., max_length=80),
                                  original: bool = Query(False)) -> Response:
    from api import avatar_expressions
    try:
        data, media_type = avatar_expressions.read_image(room_id, slot, version, original=original)
        return Response(content=data, media_type=media_type, headers={
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        })
    except (OSError, ValueError, RuntimeError) as exc:
        raise _avatar_expressions_error(exc) from exc


@app.get("/api/v1/rooms/{room_id}/avatar/expressions/depth/{slot}", dependencies=[Depends(_require_desktop_owner)])
async def room_avatar_expressions_depth(
    room_id: str, slot: str, version: str = Query(..., max_length=80),
    blur: int = Query(-1, ge=-1, le=20), edge_extend: bool = Query(True),
) -> Response:
    from starlette.concurrency import run_in_threadpool

    try:
        data, _ = await run_in_threadpool(avatar_expressions.read_image, room_id, slot, version)
        result = await run_in_threadpool(
            avatar_depth.depth_map_with_source, room_id, data, blur_radius=blur, edge_extend=edge_extend,
        )
        if result is None:
            return Response(status_code=204, headers={"Cache-Control": "no-store"})
        png, source = result
        return Response(content=png, media_type="image/png", headers={
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-Nexus-Depth-Source": source,
        })
    except (OSError, ValueError, RuntimeError, RecordNotesError) as exc:
        raise _avatar_expressions_error(exc) from exc


@app.get("/api/v1/desktop/avatar-models", dependencies=[Depends(_require_desktop_owner)])
def desktop_avatar_models(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return avatar_models.status()


@app.post("/api/v1/desktop/avatar-models/download", dependencies=[Depends(_require_desktop_owner)])
def download_avatar_model(request: avatar_models.DownloadModel) -> dict:
    try:
        return avatar_models.download(request)
    except RecordNotesError as exc:
        raise _animation_error(exc) from exc


class GenerateAvatarDepth(BaseModel):
    model_config = {"extra": "forbid", "strict": True}
    version: str = Field(min_length=1, max_length=80)
    model: str | None = Field(default=None, min_length=1, max_length=168)


@app.post("/api/v1/rooms/{room_id}/avatar/expressions/depth/{slot}/generate", dependencies=[Depends(_require_desktop_owner)])
def generate_avatar_depth(room_id: str, slot: str, request: GenerateAvatarDepth) -> dict:
    try:
        data, _ = avatar_expressions.read_image(room_id, slot, request.version)
        model = avatar_depth.ai_model(request.model)
        avatar_depth.generate_ai_depth_map(room_id, data, model)
        return {"source": "ai", "model": model}
    except (OSError, ValueError, RuntimeError) as exc:
        raise _avatar_expressions_error(exc) from exc


@app.delete("/api/v1/rooms/{room_id}/avatar/expressions/depth/{slot}/ai", dependencies=[Depends(_require_desktop_owner)])
def delete_avatar_depth(room_id: str, slot: str, version: str = Query(..., min_length=1, max_length=80)) -> dict:
    try:
        data, _ = avatar_expressions.read_image(room_id, slot, version)
        deleted = avatar_depth.delete_ai_depth_map(room_id, data)
        try:
            available = avatar_depth.depth_map_for_image(room_id, data) is not None
        except (OSError, ValueError, RuntimeError):
            available = False
        return {"deleted": deleted, "fallback_available": available}
    except (OSError, ValueError, RuntimeError) as exc:
        raise _avatar_expressions_error(exc) from exc


@app.put("/api/v1/rooms/{room_id}/avatar/expressions/mode", dependencies=[Depends(_require_desktop_owner)])
def save_room_avatar_mode(room_id: str, request: avatar_expressions.SaveAvatarMode) -> dict:
    try:
        return avatar_expressions.save_mode(room_id, request)
    except (OSError, ValueError, RuntimeError) as exc:
        raise _avatar_expressions_error(exc) from exc


@app.get("/api/v1/rooms/{room_id}/avatar/expressions/video/{slot}", dependencies=[Depends(_require_desktop_owner)])
def room_avatar_video(room_id: str, slot: str, version: str = Query(..., min_length=1, max_length=80)):
    from starlette.background import BackgroundTask

    try:
        handle, media_type, size = avatar_expressions.open_video(room_id, slot, version)
        return StreamingResponse(iter(lambda: handle.read(256 * 1024), b""), media_type=media_type,
                                 headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                          "Content-Length": str(size)},
                                 background=BackgroundTask(handle.close))
    except (OSError, ValueError, RuntimeError) as exc:
        raise _avatar_expressions_error(exc) from exc


@app.put("/api/v1/rooms/{room_id}/avatar/expressions/video/{slot}", dependencies=[Depends(_require_desktop_owner)])
async def save_room_avatar_video(room_id: str, slot: str, request: Request,
                                 format: Literal["mp4", "webm", "gif"],
                                 revision: str = Header(..., alias="If-Match", min_length=1, max_length=80)) -> dict:
    from avatar_videos import MAX_UPLOAD_BYTES
    from starlette.concurrency import run_in_threadpool

    try:
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_UPLOAD_BYTES:
                raise RecordNotesError("avatar_video_capacity", "32 MiBまでの動画を選んでください。", 413)
            body.extend(chunk)
        return await run_in_threadpool(
            avatar_expressions.save_video, room_id, slot, "." + format,
            None if revision == "missing" else revision, bytes(body),
        )
    except (OSError, ValueError, RuntimeError) as exc:
        raise _avatar_expressions_error(exc) from exc


@app.get("/api/v1/rooms/{room_id}/appearance/images", dependencies=[Depends(_require_desktop_owner)])
def room_appearance_images(room_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    from api.appearance_images import get_images
    try:
        return get_images(room_id)
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code":exc.code,"message":str(exc)}) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail={"code":"appearance_image_unconfirmed","message":"既存画像の状態を確認できません。"}) from exc


@app.get("/api/v1/rooms/{room_id}/appearance/images/{kind}", dependencies=[Depends(_require_desktop_owner)])
def room_appearance_image(room_id: str, kind: str) -> Response:
    from api.appearance_images import read_image
    try:
        content, media_type = read_image(room_id, kind)
        return Response(content=content, media_type=media_type, headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
    except RecordNotesError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code":exc.code,"message":str(exc)}) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail={"code":"appearance_image_unconfirmed","message":"既存画像を取得できません。"}) from exc


@app.get("/api/v1/rooms/{room_id}/records/{record_type}", response_model=StoredRecordsResponse, dependencies=[Depends(_require_desktop_owner)])
def room_stored_records(
    room_id: str,
    record_type: str,
    limit: int = Query(200, ge=1, le=200),
) -> StoredRecordsResponse:
    from api.stored_records import read_records
    try:
        return read_records(room_id, record_type, limit=limit)
    except RecordNotesError as e:
        raise HTTPException(status_code=e.status_code, detail={"code":e.code,"message":str(e)}) from e
    except (OSError, RuntimeError) as e:
        raise HTTPException(status_code=503, detail={"code":"record_read_failed","message":"記録を取得できません。空として扱わず保留します。"}) from e


@app.get("/api/v1/rooms/{room_id}/notes/{note_type}", response_model=NoteResponse, dependencies=[Depends(require_api_auth)])
def room_note(
    room_id: str,
    note_type: str,
    headings_only: bool = Query(False, description="見出しリストだけを返す"),
    heading: str = Query("", description="特定の見出しセクションだけを返す"),
    latest: bool = Query(False, description="見出し取得なしで最新の一件を返す"),
    strict_read: bool = Query(False, description="読取失敗を空扱いせず、移行・修復なしで読む（G2）"),
) -> NoteResponse:
    try:
        options = {"headings_only": headings_only, "heading": heading, "latest": latest}
        if strict_read:
            options["strict_read"] = True
        return lite_features.get_memory_note(room_id, note_type, **options)
    except RecordNotesError as e:
        raise HTTPException(status_code=e.status_code, detail={"code": e.code, "message": str(e)}) from e
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.put("/api/v1/rooms/{room_id}/notes/notepad", response_model=NoteResponse, dependencies=[Depends(_require_desktop_owner)])
def room_shared_notepad_update(room_id: str, request: SharedNotepadUpdateRequest) -> NoteResponse:
    try:
        service._require_room(room_id)
        if service.lite_travel.is_presence_locked(room_id):
            raise RecordNotesError("presence_locked", "独立お出かけ中はメモ帳を保存できません。", 409)
        return save_shared_notepad(room_id, request.content, request.base_hash)
    except RecordNotesError as e:
        raise HTTPException(status_code=e.status_code, detail={"code": e.code, "message": str(e)}) from e
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except OSError as e:
        raise HTTPException(status_code=503, detail={"code":"notepad_save_unconfirmed","message":"保存結果を確認できません。編集内容を保持して照合してください。"}) from e


@app.put("/api/v1/rooms/{room_id}/notes/{note_type}", response_model=NoteResponse, dependencies=[Depends(require_api_auth)])
def room_note_update(
    room_id: str,
    note_type: str,
    request: NoteUpdateRequest,
) -> NoteResponse:
    try:
        return service.update_note(room_id, note_type, request)
    except service.NoteConflictError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/v1/rooms/{room_id}/items", response_model=ItemListResponse, dependencies=[Depends(require_api_auth)])
def room_items(
    room_id: str,
    target: str = Query("user"),
    location: str = Query(""),
) -> ItemListResponse:
    try:
        return service.list_items(room_id, target=target, location=location)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.post(
    "/api/v1/rooms/{room_id}/items/actions",
    response_model=ItemActionResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_item_action(
    http_request: Request,
    room_id: str,
    request: ItemActionRequest,
) -> ItemActionResponse:
    try:
        response = service.perform_item_action(room_id, request)
        _audit_management_success(
            http_request,
            "item_action",
            f"room={room_id} action={request.action} replayed={response.replayed}",
        )
        return response
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/v1/rooms/{room_id}/calendar/events", response_model=CalendarEventsResponse, dependencies=[Depends(require_api_auth)])
def room_calendar_events(
    room_id: str,
    days: int = Query(7, ge=1, le=31),
) -> CalendarEventsResponse:
    try:
        return service.get_calendar_events(room_id, days)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.post("/api/v1/rooms/{room_id}/calendar/events", response_model=CalendarEventCreateResponse, dependencies=[Depends(require_api_auth)])
def room_calendar_event_create(
    room_id: str,
    request: CalendarEventCreateRequest,
) -> CalendarEventCreateResponse:
    try:
        return service.create_calendar_event(room_id, request)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/v1/rooms/{room_id}/twitter/drafts", response_model=TwitterDraftListResponse, dependencies=[Depends(require_api_auth)])
def twitter_drafts(room_id: str) -> TwitterDraftListResponse:
    try:
        return service.list_twitter_drafts(room_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.post(
    "/api/v1/rooms/{room_id}/twitter/drafts/{draft_id}/approve",
    response_model=TwitterDraftActionResponse,
    dependencies=[Depends(require_api_auth)],
)
def twitter_draft_approve(
    http_request: Request,
    room_id: str,
    draft_id: str,
    request: TwitterDraftActionRequest,
) -> TwitterDraftActionResponse:
    try:
        response = service.approve_twitter_draft(room_id, draft_id, request)
        _audit_management_success(http_request, "twitter_draft_approve", f"room={room_id} posted={response.posted}")
        return response
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post(
    "/api/v1/rooms/{room_id}/twitter/drafts/{draft_id}/reject",
    response_model=TwitterDraftActionResponse,
    dependencies=[Depends(require_api_auth)],
)
def twitter_draft_reject(http_request: Request, room_id: str, draft_id: str) -> TwitterDraftActionResponse:
    try:
        response = service.reject_twitter_draft(room_id, draft_id)
        _audit_management_success(http_request, "twitter_draft_reject", f"room={room_id} status={response.status}")
        return response
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/v1/rooms/{room_id}/locations", response_model=LocationListResponse, dependencies=[Depends(require_api_auth)])
def room_locations(room_id: str) -> LocationListResponse:
    try:
        return service.list_locations(room_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/v1/rooms/{room_id}/scenery", dependencies=[Depends(require_owner_api_auth)])
def room_scenery(room_id: str):
    _lite_call(service._require_room, room_id)
    return _lite_call(service.get_current_scenery, room_id)


@app.post("/api/v1/rooms/{room_id}/location", response_model=LocationSetResponse, dependencies=[Depends(require_api_auth)])
def room_location_set(http_request: Request, room_id: str, request: LocationSetRequest) -> LocationSetResponse:
    try:
        response = service.set_location(room_id, request)
        _audit_management_success(http_request, "location_set", f"room={room_id}")
        return response
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/v1/rooms/{room_id}/autonomy", response_model=AutonomyStatusResponse, dependencies=[Depends(require_api_auth)])
def room_autonomy(room_id: str) -> AutonomyStatusResponse:
    try:
        return service.get_autonomy_status(room_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.post(
    "/api/v1/rooms/{room_id}/autonomy/preset",
    response_model=AutonomyPresetResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_autonomy_preset(
    http_request: Request,
    room_id: str,
    request: AutonomyPresetRequest,
) -> AutonomyPresetResponse:
    try:
        response = service.set_autonomy_preset(room_id, request)
        _audit_management_success(http_request, "autonomy_preset", f"room={room_id} preset={request.preset}")
        return response
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class LiteStopRequest(BaseModel):
    client_message_id: str = Field(..., min_length=1, max_length=200)


class LiteTemporaryLocationRequest(BaseModel):
    base_revision: Optional[str] = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    scenery_text: str = Field(default="", max_length=4000)
    location_name: Optional[str] = Field(default=None, max_length=120)
    source_description: Optional[str] = Field(default=None, max_length=500)
    active: bool = True
    # 既存room assetの参照。省略時は現在の画像を保持する。
    image_path: Optional[str] = Field(default=None, max_length=4096)
    # active=true の適用時だけ意味を持つ明示的な画像解除。
    clear_image: bool = False


def _lite_call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except lite_location_library.LiteLocationConflictError as e:
        raise HTTPException(status_code=409, detail={"code": e.code, "message": str(e)}) from e
    except lite_runtime_controls.TemporaryLocationRevisionConflict as e:
        raise HTTPException(status_code=409, detail={"code": "temporary_location_conflict", "message": str(e)}) from e
    except lite_response_settings.LiteResponseSettingsConflictError as e:
        raise HTTPException(status_code=409, detail={"code": e.code, "message": str(e)}) from e
    except lite_features.LiteMemoConflictError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


def _temporary_location_asset_reference(
    room_id: str,
    state: lite_runtime_controls.TemporaryLocationState,
) -> tuple[Optional[str], Optional[str]]:
    """同一roomで配信可能な場合だけ、安全な相対参照とURLを返す。"""

    if not state.image_path:
        return None, None
    try:
        asset_path = service.resolve_room_asset_path(room_id, state.image_path)
    except ValueError:
        # 本体UIの既存一時ファイルなど、room asset境界外の画像はhas_imageだけ公開する。
        return None, None
    try:
        room_root = (Path(constants.ROOMS_DIR) / room_id).resolve()
        relative_path = asset_path.resolve().relative_to(room_root).as_posix()
    except (OSError, ValueError):
        return None, None
    if not relative_path or relative_path == ".":
        return None, None
    encoded_room_id = quote(room_id, safe="")
    return relative_path, f"/api/v1/rooms/{encoded_room_id}/temporary-location/image"


def _temporary_location_response(
    room_id: str,
    state: lite_runtime_controls.TemporaryLocationState,
) -> dict:
    image_path, image_asset_url = _temporary_location_asset_reference(room_id, state)
    return state.as_dict(
        public_image_path=image_path,
        image_asset_url=image_asset_url,
    )


@app.get("/api/v1/rooms/{room_id}/api-key", response_model=lite_features.LiteApiKeyOptionsResponse, dependencies=[Depends(require_api_auth)])
def room_api_key(room_id: str):
    return _lite_call(lite_features.list_api_key_options, room_id)


@app.put("/api/v1/rooms/{room_id}/api-key", response_model=lite_features.LiteApiKeySelectionResponse, dependencies=[Depends(require_api_auth)])
def room_api_key_select(room_id: str, request: lite_features.LiteApiKeySelectionRequest):
    return _lite_call(lite_features.select_room_api_key, room_id, request)


@app.delete("/api/v1/rooms/{room_id}/api-key", response_model=lite_features.LiteApiKeySelectionResponse, dependencies=[Depends(require_api_auth)])
def room_api_key_reset(room_id: str):
    return _lite_call(lite_features.reset_room_api_key_to_common, room_id)


@app.get(
    "/api/v1/rooms/{room_id}/response-settings",
    response_model=lite_response_settings.LiteResponseSettingsResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_response_settings(room_id: str):
    return _lite_call(lite_response_settings.get_response_settings, room_id)


@app.put(
    "/api/v1/rooms/{room_id}/response-settings",
    response_model=lite_response_settings.LiteResponseSettingsResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_response_settings_update(room_id: str, request: lite_response_settings.LiteResponseSettingsUpdateRequest):
    return _lite_call(lite_response_settings.update_response_settings, room_id, request)


@app.delete(
    "/api/v1/rooms/{room_id}/response-settings",
    response_model=lite_response_settings.LiteResponseSettingsResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_response_settings_reset(room_id: str, request: lite_response_settings.LiteResponseSettingsDeleteRequest):
    return _lite_call(lite_response_settings.reset_response_settings, room_id, request)


@app.put("/api/v1/rooms/{room_id}/autonomy/settings", response_model=lite_features.LiteAutonomySettingsResponse, dependencies=[Depends(require_api_auth)])
def room_autonomy_settings(room_id: str, request: lite_features.LiteAutonomySettingsUpdateRequest):
    return _lite_call(lite_features.update_autonomy_settings, room_id, request)


@app.get("/api/v1/rooms/{room_id}/user-memo", response_model=lite_features.LiteUserMemoResponse, dependencies=[Depends(require_api_auth)])
def room_user_memo(room_id: str):
    return _lite_call(lite_features.get_user_memo, room_id)


@app.put("/api/v1/rooms/{room_id}/user-memo", response_model=lite_features.LiteUserMemoResponse, dependencies=[Depends(require_api_auth)])
def room_user_memo_save(room_id: str, request: lite_features.LiteUserMemoUpdateRequest):
    return _lite_call(lite_features.save_user_memo, room_id, request)


@app.post("/api/v1/rooms/{room_id}/items/food", response_model=lite_features.LiteFoodItemCreateResponse, dependencies=[Depends(require_api_auth)])
def room_food_create(room_id: str, request: lite_features.LiteFoodItemCreateRequest):
    return _lite_call(lite_features.create_food_item, room_id, request)


@app.post(
    "/api/v1/rooms/{room_id}/items/generate-profile",
    response_model=lite_item_generation.LiteItemGenerationResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_item_generate_profile(
    room_id: str,
    request: lite_item_generation.LiteItemProfileGenerateRequest,
):
    return _lite_call(lite_item_generation.generate_item_profile, room_id, request)


@app.post(
    "/api/v1/rooms/{room_id}/items/generate-image",
    response_model=lite_item_generation.LiteItemGenerationResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_item_generate_image(
    room_id: str,
    request: lite_item_generation.LiteItemImageGenerateRequest,
):
    return _lite_call(lite_item_generation.generate_item_image, room_id, request)


@app.post(
    "/api/v1/rooms/{room_id}/items/generated",
    response_model=lite_item_generation.LiteItemGenerationResponse,
    dependencies=[Depends(require_api_auth)],
)
def room_generated_item_save(
    room_id: str,
    request: lite_item_generation.LiteGeneratedItemSaveRequest,
):
    return _lite_call(lite_item_generation.save_generated_item, room_id, request)


@app.get("/api/v1/rooms/{room_id}/temporary-location", dependencies=[Depends(require_api_auth)])
def room_temporary_location(room_id: str):
    _lite_call(service._require_room, room_id)
    state = _lite_call(lite_runtime_controls.get_temporary_location, room_id)
    return _temporary_location_response(room_id, state)


@app.get("/api/v1/rooms/{room_id}/temporary-location/image", dependencies=[Depends(require_api_auth)])
def room_temporary_location_image(room_id: str) -> FileResponse:
    _lite_call(service._require_room, room_id)
    state = _lite_call(lite_runtime_controls.get_temporary_location, room_id)
    if not state.image_path:
        raise HTTPException(status_code=404, detail="temporary location image is not set")
    try:
        image_path = service.resolve_room_asset_path(room_id, state.image_path)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(str(image_path))


@app.put("/api/v1/rooms/{room_id}/temporary-location", dependencies=[Depends(require_api_auth)])
def room_temporary_location_apply(room_id: str, request: LiteTemporaryLocationRequest):
    _lite_call(service._require_room, room_id)
    if lite_travel.is_presence_locked(room_id):
        raise HTTPException(status_code=409, detail="独立モード利用中は本体の現在地を変更できません")
    function = lite_runtime_controls.apply_temporary_location_text if request.active else lite_runtime_controls.deactivate_temporary_location
    if request.active:
        state = _lite_call(
            function,
            room_id,
            request.scenery_text,
            image_path=request.image_path,
            clear_image=request.clear_image,
            location_name=request.location_name,
            source_description=request.source_description,
            base_revision=request.base_revision,
        )
        return _temporary_location_response(room_id, state)
    state = _lite_call(function, room_id, base_revision=request.base_revision)
    return _temporary_location_response(room_id, state)


@app.get("/api/v1/rooms/{room_id}/temporary-location/saved", dependencies=[Depends(require_api_auth)])
def room_temporary_saved_locations(room_id: str):
    return _lite_call(lite_location_library.list_saved_locations, room_id)


@app.get("/api/v1/rooms/{room_id}/temporary-location/saved-entry", dependencies=[Depends(require_api_auth)])
def room_temporary_saved_location(room_id: str, name: str = Query(..., min_length=1, max_length=120)):
    return _lite_call(lite_location_library.get_saved_location, room_id, name)


@app.get("/api/v1/rooms/{room_id}/temporary-location/saved-image", dependencies=[Depends(require_api_auth)])
def room_temporary_saved_location_image(room_id: str, name: str = Query(..., min_length=1, max_length=120)):
    entry = _lite_call(lite_location_library.get_saved_location, room_id, name)
    if not entry.image_path:
        raise HTTPException(status_code=404, detail="saved location image is unavailable")
    path = _lite_call(lite_runtime_controls._validated_room_image_path, room_id, entry.image_path)
    return FileResponse(path)


@app.post("/api/v1/rooms/{room_id}/temporary-location/saved", dependencies=[Depends(require_api_auth)])
def room_temporary_saved_location_save(room_id: str, request: lite_location_library.LiteLocationSaveRequest):
    return _lite_call(lite_location_library.save_location, room_id, request)


@app.delete("/api/v1/rooms/{room_id}/temporary-location/saved", dependencies=[Depends(require_api_auth)])
def room_temporary_saved_location_delete(room_id: str, name: str = Query(..., min_length=1, max_length=120)):
    return _lite_call(lite_location_library.delete_saved_location, room_id, name)


@app.post("/api/v1/rooms/{room_id}/temporary-location/generate", dependencies=[Depends(require_api_auth)])
def room_temporary_location_generate(room_id: str, request: lite_location_generation.LiteLocationGenerateRequest):
    return _lite_call(lite_location_generation.generate_location, room_id, request)


@app.get("/api/v1/rooms/{room_id}/chat/active", dependencies=[Depends(require_api_auth)])
def room_chat_active(room_id: str):
    _lite_call(service._require_room, room_id)
    return {"room_id": room_id, "requests": [item.as_dict() for item in lite_runtime_controls.get_active_lite_requests(room_id)]}


@app.post("/api/v1/rooms/{room_id}/chat/stop", dependencies=[Depends(require_api_auth)])
def room_chat_stop(room_id: str, request: LiteStopRequest):
    _lite_call(service._require_room, room_id)
    return lite_runtime_controls.stop_lite_request(room_id, request.client_message_id).as_dict()


def start_server(port: Optional[int] = None, host: Optional[str] = None, daemon: bool = True) -> None:
    global _server, _server_thread
    if _server_thread and _server_thread.is_alive():
        print("--- [API Gateway] 既に実行中です ---")
        return

    settings = _settings()
    host = host or settings.get("host") or "127.0.0.1"
    port = int(port or settings.get("port") or 8000)
    log_config = uvicorn.config.LOGGING_CONFIG
    log_config["formatters"]["access"]["fmt"] = "%(asctime)s - uvicorn.access - %(levelname)s - %(message)s"
    config = uvicorn.Config(app, host=host, port=port, log_level="info", log_config=log_config)
    _server = uvicorn.Server(config)

    def run_server() -> None:
        print(f"--- [API Gateway] http://{host}:{port} で開始しました ---")
        _server.run()

    _server_thread = threading.Thread(target=run_server, daemon=daemon)
    _server_thread.start()


def stop_server() -> None:
    global _server
    if _server:
        _server.should_exit = True
        print("--- [API Gateway] 停止しました ---")
