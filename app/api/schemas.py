from __future__ import annotations

from datetime import datetime
import json
import re
from typing import Annotated, Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, UUID4, model_validator

from api.chat_attachment_limits import MAX_USER_ATTACHMENTS


class RoomSummary(BaseModel):
    room_id: str
    display_name: str
    description: str = ""
    current_location: str = ""
    user_display_name: str = ""
    agent_display_name: str = ""


class LiteStandbyPrepareRequest(BaseModel):
    room_ids: List[str] = Field(min_length=1, max_length=3)
    parallel_room_ids: List[str] = Field(default_factory=list, max_length=3)
    retention_days: int = Field(default=7, ge=1, le=30)
    automatic: bool = False
    include_core_memory: bool = True
    include_episodic_memory: bool = True
    episodic_memory_days: int = Field(default=2, ge=0, le=30)
    recent_message_limit: int = Field(default=40, ge=0, le=40)


class LiteTravelReturnRequest(BaseModel):
    travel_session_id: str = Field(min_length=1, max_length=100)


PersistentEmotionState = Literal["active", "settled", "unreported", "invalid", "unsupported"]
PersistentEmotionPresentationStatus = Literal[
    "active",
    "unreported",
    "settled",
    "expired",
    "below_threshold",
    "disabled",
    "invalid",
    "unsupported",
]


class PersistentEmotionStatus(BaseModel):
    category: str
    name: str
    enabled: bool = False
    status: PersistentEmotionState
    presentation_status: PersistentEmotionPresentationStatus
    intensity: Optional[float] = None
    started_at: Optional[str] = None
    current_intensity: Optional[float] = None


class HeartbeatResponse(BaseModel):
    bpm_delta: float = Field(ge=-25, le=25)
    beat_multiplier: float = Field(ge=0.8, le=1.2)


class RoomStatus(BaseModel):
    body_response: Optional[HeartbeatResponse] = Field(default=None, exclude_if=lambda value: value is None)
    room_id: str
    display_name: str
    current_location: str = ""
    drives: Dict[str, float] = Field(default_factory=dict)
    current_expression: str = "neutral"
    arousal: float = 0.5
    persistent_emotions_available: bool = False
    persistent_emotions: List[PersistentEmotionStatus] = Field(default_factory=list)
    arousal_sample_count: Optional[int] = None
    arousal_date: Optional[str] = None
    active_goals_count: int = 0
    profile_image_path: Optional[str] = None
    updated_at: datetime


class ApiCapabilitySummary(BaseModel):
    method: str
    path: str
    summary: str
    access: Literal["safe", "approval", "owner_only"]
    scope: Optional[str] = None


class ApiCapabilitiesResponse(BaseModel):
    room_id: str
    endpoints: List[ApiCapabilitySummary] = Field(default_factory=list)


AvatarTouchPart = Literal["cheek", "hand", "custom"]
AvatarTouchParticle = Literal["を", "に", "へ", ""]
AVATAR_TOUCH_PARTICLES = ("を", "に", "へ", "")

AVATAR_CONTACT_NAMES = {"fingertip": "指先", "palm": "手のひら", "lips": "唇"}
AVATAR_CONTACT_ID_PATTERN = r"^(?:fingertip|palm|lips|[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12})$"
AvatarContactId = Annotated[str, Field(pattern=AVATAR_CONTACT_ID_PATTERN)]


def valid_avatar_contact_name(name: str) -> bool:
    return 1 <= len(name) <= 24 and name.strip() == name and name.isprintable()


def validate_avatar_contact_snapshot(contact: str | None, name: str | None) -> None:
    if (name is not None and (contact is None or not valid_avatar_contact_name(name))
            or contact is not None and contact not in AVATAR_CONTACT_NAMES and name is None):
        raise ValueError("触れるときに使った部位名を1〜24文字で指定してください。")


def avatar_contact_name(touch: Any) -> str | None:
    return getattr(touch, "contact_name", None) or AVATAR_CONTACT_NAMES.get(touch.contact)


def validate_avatar_touch_region(part: AvatarTouchPart, region_id: UUID4 | None, region_name: str | None) -> None:
    if part == "custom" and (region_id is None or region_name is None):
        raise ValueError("追加した部位には範囲IDと部位名が必要です。")
    if part != "custom" and region_id is not None:
        raise ValueError("標準の部位には追加範囲のIDを指定できません。")
    if region_name is not None and (
        not 1 <= len(region_name) <= 24 or region_name.strip() != region_name or not region_name.isprintable()
    ):
        raise ValueError("部位名は1〜24文字で指定してください。")


def validate_avatar_touch_wording(wording: str | None) -> None:
    if wording is not None and (
        not 1 <= len(wording) <= 32 or not wording.isprintable()
        or wording.strip() != wording or not wording.rstrip("。").strip()
    ):
        raise ValueError("タッチの表現には1〜32文字の表示可能な文字を指定してください。")


class AvatarTouch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    part: AvatarTouchPart
    region_id: UUID4 | None = None
    region_name: str | None = None
    gesture: Literal["poke", "hold", "stroke"]
    wording: str | None = None
    particle: AvatarTouchParticle | None = None
    # 触れ方は当時の選択を保持する。省略された旧送信は不明のまま扱う。
    contact: AvatarContactId | None = None
    contact_name: str | None = None
    speed: Optional[Literal["slow", "normal", "fast"]] = None
    count: int = Field(strict=True, ge=1, le=99)
    duration_ms: int = Field(strict=True, ge=0, le=120000)
    seconds_ago: Optional[int] = Field(default=None, strict=True, ge=0, le=1800)

    @model_validator(mode="after")
    def _validate_touch(self) -> "AvatarTouch":
        validate_avatar_touch_region(self.part, self.region_id, self.region_name)
        validate_avatar_touch_wording(self.wording)
        validate_avatar_contact_snapshot(self.contact, self.contact_name)
        if self.speed is not None and self.gesture != "stroke":
            raise ValueError("撫でる速さは撫でる操作にだけ指定できます。")
        return self


def describe_avatar_touch(touch: Any) -> str:
    """タッチの保存値を会話補足向けの短い日本語へ変換する。

    contact/speed がない旧イベントは、既存の文面を保つ。値から感情や
    評価を推測せず、ペルソナが受け取り方を決められる事実だけを返す。
    """
    parts = {"cheek": "頬", "hand": "手"}
    speeds = {"slow": "ゆっくり", "fast": "素早く"}
    particle = getattr(touch, "particle", None)
    part = touch.region_name or parts.get(touch.part, "")
    if touch.part == "custom" and particle is None:
        part = json.dumps(part, ensure_ascii=False)
    name = avatar_contact_name(touch)
    contact = f"{name}で" if name else ""
    if touch.wording:
        action, default_particle = touch.wording.rstrip("。").rstrip(), "を"
    elif touch.gesture == "hold":
        action, default_particle = "長く触れられた", "に"
    elif touch.gesture == "stroke":
        action, default_particle = f"{speeds.get(touch.speed, '')}撫でられた", "を"
    elif touch.contact is not None and touch.contact != "fingertip":
        action, default_particle = "触れられた", "に"
    else:
        action, default_particle = "つつかれた", "を"
    return f"{contact}{part}{default_particle if particle is None else particle}{action}"


def format_avatar_touch_context(touches: list[AvatarTouch]) -> str:
    observations = []
    for touch in touches:
        duration = f"、合計約{touch.duration_ms / 1000:.1f}秒" if touch.duration_ms >= 100 else ""
        seconds = touch.seconds_ago
        if seconds is None:
            timing = "時刻不明、"
        elif seconds < 2:
            timing = "この発言の送信直前に、"
        else:
            minutes, remainder = divmod(seconds, 60)
            age = (f"{minutes}分" if minutes else "") + (f"{remainder}秒" if remainder else "")
            timing = f"この発言の送信の約{age}前までに、"
        observations.append(f"- {timing}{describe_avatar_touch(touch)}（{touch.count}回{duration}）。")
    return "\n".join([
        "【独自UIからの補足】以下はこの発言の送信時を基準にした、アバターへのタッチ記録です。",
        *observations,
        "話題に取り上げるか、どう応じるかはあなたに委ねます。",
    ])


class GroupChatOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    participants: List[str] = Field(min_length=1, max_length=8)
    director: bool = False
    rounds: int = Field(default=1, ge=1, le=3)
    hide_thoughts: bool = False


class ChatRequest(BaseModel):
    _owner_project_read: bool = PrivateAttr(default=False)
    user_id: str = "external_user"
    message: str
    stream: bool = False
    source: str = "api"
    attachments: List[str] = Field(default_factory=list)
    client_message_id: Optional[str] = None
    recovery_context: Optional[str] = Field(default=None, min_length=1, max_length=128)

    avatar_touches: List[AvatarTouch] = Field(default_factory=list, max_length=8)
    group: Optional[GroupChatOptions] = None

    @model_validator(mode="after")
    def _validate_recovery_request(self) -> "ChatRequest":
        if self.group and (self.source != "desktop_ui" or not self.recovery_context
                           or self.attachments or self.avatar_touches or self.stream):
            raise ValueError("グループ会話は独自UIからテキストで送信してください。")
        if self.avatar_touches and (self.source != "desktop_ui" or self.recovery_context is None):
            raise ValueError("アバターに触れた出来事は独自UIの正式な会話送信にだけ添えられます。")
        if self.recovery_context is None:
            return self
        if not str(self.recovery_context).strip():
            raise ValueError("recovery_context must not be blank")
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,200}", str(self.client_message_id or "")):
            raise ValueError(
                "client_message_id is required and must contain only letters, digits, '_', '.', ':' or '-'"
            )
        return self


class ChatResumeRequest(BaseModel):
    recovery_context: str = Field(..., min_length=1, max_length=128)
    expected_revision: int = Field(..., ge=1)
    resume_action_id: str = Field(
        ...,
        min_length=1,
        max_length=200,
        pattern=r"^[A-Za-z0-9_.:-]{1,200}$",
    )


class ChatRecoveryActionRequest(BaseModel):
    """生成再開・限定継続に必要な、所有者の明示確認付きaction。"""

    recovery_context: str = Field(..., min_length=1, max_length=128)
    expected_revision: int = Field(..., ge=1)
    action_id: str = Field(
        ...,
        min_length=1,
        max_length=200,
        pattern=r"^[A-Za-z0-9_.:-]{1,200}$",
    )
    confirmed: Literal[True]

    @model_validator(mode="after")
    def _validate_recovery_context(self) -> "ChatRecoveryActionRequest":
        if not self.recovery_context.strip():
            raise ValueError("recovery_context must not be blank")
        return self


class ChatResponse(BaseModel):
    room_id: str
    reply: str
    arousal: float
    expression: str
    timestamp: datetime
    suggested_actions: List[str] = Field(default_factory=list)
    model: Optional[str] = None
    client_message_id: Optional[str] = None
    attachments: List[str] = Field(default_factory=list)


class ChatHistoryMessage(BaseModel):
    role: str
    speaker: str = ""
    content: str
    thoughts: str = ""
    message_id: str = ""
    timestamp: Optional[datetime] = None
    model: Optional[str] = None
    client_message_id: Optional[str] = None
    attachments: List[str] = Field(default_factory=list)


class ChatHistoryResponse(BaseModel):
    room_id: str
    messages: List[ChatHistoryMessage]


class ChatHistoryPageMessage(ChatHistoryMessage):
    """追加読込でのみ公開する出現位置ID付きメッセージ。"""

    # 既存message_idは再生成等の既存契約のため維持する。
    entry_id: str = ""
    edit_token: Optional[str] = None
    delete_token: Optional[str] = None


class ChatHistoryPageResponse(BaseModel):
    """追加読込用の履歴ページ。既存chat/historyの契約は変更しない。"""

    room_id: str
    messages: List[ChatHistoryPageMessage]
    older_cursor: Optional[str] = None
    tail_cursor: Optional[str] = None
    has_older: bool = False
    has_newer: bool = False


class ChatMessageMutationRequest(BaseModel):
    """一発言の編集・削除に共通する所有者確認付きCAS要求。"""

    edit_token: str = Field(..., min_length=1, max_length=16 * 1024)
    action_id: str = Field(
        ...,
        min_length=1,
        max_length=200,
        pattern=r"^[A-Za-z0-9_.:-]{1,200}$",
    )
    content: Optional[str] = Field(default=None, max_length=100_000)
    confirmed: Literal[True]


class ChatMessageMutationResponse(BaseModel):
    """編集・削除後の現在の対象状態。"""

    room_id: str
    entry_id: str
    deleted: bool
    replayed: bool = False
    revision: int = Field(..., ge=0)
    content: Optional[str] = None


class ChatMessageMutationReadResponse(BaseModel):
    """再接続後に保存済みactionを照合する読取専用応答。"""

    room_id: str
    entry_id: str
    state: Literal["applied", "not_applied", "conflict", "unknown"]
    deleted: Optional[bool] = None
    revision: Optional[int] = Field(default=None, ge=0)
    content: Optional[str] = None


class ChatMessageRegenerationRequest(BaseModel):
    """生成開始と保存済み本文の反映・停止確認を区別した限定操作。"""
    edit_token: str = Field(..., min_length=1, max_length=16 * 1024)
    action_id: str = Field(..., min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.:-]{1,200}$")
    confirmed: Literal[True]
    operation: Literal["generate", "apply", "discard"]
    preview_revision: Optional[str] = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class ChatRegenerateRequest(BaseModel):
    target_message_id: str = Field(..., min_length=1)
    client_message_id: Optional[str] = None


class UploadResponse(BaseModel):
    attachment_id: str
    filename: str
    mime_type: str
    size: int


class ChatAttachmentCheckRequest(BaseModel):
    attachments: List[str] = Field(default_factory=list, max_length=MAX_USER_ATTACHMENTS)


class ChatAttachmentCheckResponse(BaseModel):
    ready: bool
    provider: str = ""
    model: str = ""
    attachments: List[Dict[str, Any]] = Field(default_factory=list)


class TranscriptionResponse(BaseModel):
    text: str
    provider: str
    model: Optional[str] = None
    uncertain: bool = False


class TtsRequest(BaseModel):
    text: str
    mode: str = "trim"
    max_chars: int = Field(default=1500, ge=400, le=3000)


class TtsResponse(BaseModel):
    audio_id: str
    audio_ids: List[str] = Field(default_factory=list)
    mime_type: str
    provider: str
    model: Optional[str] = None
    voice: Optional[str] = None
    mode: str = "trim"
    segment_count: int = 1
    truncated: bool = False
    notice: Optional[str] = None


EventImportance = Literal["low", "normal", "high", "critical"]


class EventRequest(BaseModel):
    event_type: str = Field(..., min_length=1)
    event_data: Dict[str, Any] = Field(default_factory=dict)
    trigger_notification: bool = False
    source: str = Field(default="api", min_length=1)
    summary: Optional[str] = Field(default=None, description="ペルソナへ伝える短い概要")
    details: Dict[str, Any] = Field(default_factory=dict, description="用途別の詳細データ")
    importance: EventImportance = Field(default="normal", description="イベント重要度")
    attachments: List[str] = Field(default_factory=list, description="添付IDまたは参照パス")

    @model_validator(mode="before")
    @classmethod
    def _promote_event_data_fields(cls, values: Any) -> Any:
        if not isinstance(values, dict):
            return values
        event_data = values.get("event_data") or {}
        if not isinstance(event_data, dict):
            return values
        for key in ("summary", "details", "importance", "attachments"):
            if key not in values and key in event_data:
                values[key] = event_data[key]
        return values

    @model_validator(mode="after")
    def _mirror_official_fields_to_event_data(self) -> "EventRequest":
        data = dict(self.event_data or {})
        if self.summary is not None:
            data.setdefault("summary", self.summary)
        if self.details:
            data.setdefault("details", self.details)
        if self.importance:
            data.setdefault("importance", self.importance)
        if self.attachments:
            data.setdefault("attachments", self.attachments)
        self.event_data = data
        return self


class EventResponse(BaseModel):
    status: str
    should_interact: bool = False
    notification_text: Optional[str] = None
    notification_status: Optional[str] = None


EventNotificationMinimumImportance = Literal["high", "critical"]


class EventNotificationSettingsRequest(BaseModel):
    enabled: bool = True
    minimum_importance: EventNotificationMinimumImportance = "high"
    default_cooldown_seconds: int = Field(default=300, ge=0, le=86400)
    source_cooldowns: Dict[str, int] = Field(default_factory=dict)
    response_preview_enabled: bool = True


class EventNotificationSettingsResponse(EventNotificationSettingsRequest):
    status: str = "ok"


class PushPublicKeyResponse(BaseModel):
    public_key: str


class PushSubscriptionRequest(BaseModel):
    endpoint: str = Field(..., min_length=1)
    keys: Dict[str, str] = Field(default_factory=dict)
    user_agent: Optional[str] = None


class PushSubscriptionResponse(BaseModel):
    status: str
    subscription_count: int = 0
    detail: str = ""


class PushSubscriptionSummary(BaseModel):
    id: str
    endpoint_host: str = ""
    user_agent: str = ""
    created_at: str = ""
    updated_at: str = ""
    last_success_at: str = ""
    last_failure_at: str = ""
    failure_count: int = 0


class PushStatusResponse(BaseModel):
    room_id: str
    has_vapid_keys: bool = False
    subscription_count: int = 0
    endpoints: list[str] = Field(default_factory=list)
    subscriptions: list[PushSubscriptionSummary] = Field(default_factory=list)
    cleaned_count: int = 0


class PushTestRequest(BaseModel):
    title: str = "Nexus Ark Lite"
    body: str = "Web Pushテストです。"


class PushSendResponse(BaseModel):
    status: str
    subscription_count: int = 0
    sent: int = 0
    failed: int = 0
    detail: str = ""


class MemorySearchResponse(BaseModel):
    query: str
    results: List[Dict[str, Any]]


NoteType = Literal["research", "creative", "diary", "notepad", "dream", "episodic"]


class NoteResponse(BaseModel):
    room_id: str
    note_type: NoteType
    title: str
    content: str
    content_hash: str = ""
    updated_at: Optional[datetime] = None
    size: int = 0
    headings: List[str] = Field(default_factory=list)
    editable: bool = False


class SharedNotepadUpdateRequest(BaseModel):
    content: str = Field(..., max_length=150_000)
    base_hash: str = Field(..., pattern=r"^[0-9a-f]{64}$")


class BackgroundSelectRequest(BaseModel):
    base_revision: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    source: Literal["location", "upload"]
    show: Optional[bool] = None
    appearance_revision: Optional[str] = Field(None, pattern=r"^[0-9a-f]{64}$")
    model_config = {"extra": "forbid"}


class BackgroundClearRequest(BaseModel):
    base_revision: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    confirmed: Literal[True]
    model_config = {"extra": "forbid"}


class AppearanceUpdateRequest(BaseModel):
    scope: Literal["common", "room"]
    base_revision: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    changes: Dict[str, Any] = Field(default_factory=dict)
    inherit_all: bool = False

    model_config = {"extra": "forbid"}


class StoredRecordsResponse(BaseModel):
    """目標・問い・活動・WMの、許可項目だけから作った閲覧snapshot。"""
    room_id: str
    record_type: Literal["goals", "questions", "actions", "working"]
    title: str
    content: str
    content_hash: str
    updated_at: Optional[datetime] = None
    size: int = 0
    count: int = 0
    has_more: bool = False
    notices: List[str] = Field(default_factory=list)


class NoteUpdateRequest(BaseModel):
    content: str = Field(..., max_length=150_000)
    base_hash: Optional[str] = None


class LetterSummary(BaseModel):
    id: str
    title: str
    created_at: str = ""
    read: bool = False


class LetterListResponse(BaseModel):
    room_id: str
    unread_count: int = 0
    letters: List[LetterSummary] = Field(default_factory=list)


class LetterDetailResponse(BaseModel):
    room_id: str
    id: str
    title: str
    body: str
    created_at: str = ""
    read_at: Optional[str] = None


class CalendarEventSummary(BaseModel):
    id: str = ""
    calendar_id: str = ""
    title: str = ""
    start: str = ""
    end: str = ""
    is_all_day: bool = False
    location: str = ""


class CalendarEventsResponse(BaseModel):
    room_id: str
    events: List[CalendarEventSummary] = Field(default_factory=list)


class CalendarEventCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    start: str = Field(..., min_length=1, description="ISO8601 datetime or YYYY-MM-DD")
    end: str = Field(..., min_length=1, description="ISO8601 datetime or YYYY-MM-DD")
    all_day: bool = False
    description: str = Field(default="", max_length=2000)


class CalendarEventCreateResponse(BaseModel):
    room_id: str
    calendar_id: str
    event_id: str = ""
    status: str = "created"
    event: Dict[str, Any] = Field(default_factory=dict)


class TwitterDraftSummary(BaseModel):
    id: str
    timestamp: str = ""
    room_name: str = ""
    content: str = ""
    warnings: List[str] = Field(default_factory=list)
    reply_to_url: Optional[str] = None
    reply_to_id: Optional[str] = None
    media_paths: List[str] = Field(default_factory=list)
    twitter_length: int = 0
    limit: int = 280


class TwitterDraftListResponse(BaseModel):
    room_id: str
    drafts: List[TwitterDraftSummary] = Field(default_factory=list)


class TwitterDraftActionRequest(BaseModel):
    content: str = Field(..., min_length=1)
    reply_to_url: Optional[str] = None
    media_paths: List[str] = Field(default_factory=list)


class TwitterDraftActionResponse(BaseModel):
    status: str
    detail: str = ""
    posted: bool = False
    post_url: Optional[str] = None
    error: Optional[str] = None


ItemTarget = Literal["user", "persona", "location"]
ItemAction = Literal["gift", "consume", "place", "pickup", "consume_location"]


class ItemSummary(BaseModel):
    id: str
    name: str = ""
    amount: int = 0
    category: str = ""
    item_type: str = "standard"
    description: str = ""
    image_path: Optional[str] = None
    target: ItemTarget = "user"
    location: str = ""
    furniture: str = ""


class ItemListResponse(BaseModel):
    room_id: str
    target: ItemTarget
    location: str = ""
    items: List[ItemSummary] = Field(default_factory=list)


class ItemActionRequest(BaseModel):
    action: ItemAction
    item_id: str = Field(..., min_length=1)
    amount: int = Field(default=1, ge=1, le=99)
    location: str = ""
    furniture: str = ""
    client_action_id: str = Field(..., min_length=1, max_length=120)


class ItemActionResponse(BaseModel):
    room_id: str
    status: str = "ok"
    detail: str = ""
    action: ItemAction
    item: Optional[ItemSummary] = None
    chat_context: str = ""
    client_action_id: str
    replayed: bool = False


class LocationSummary(BaseModel):
    id: str
    name: str
    area: str = ""


class LocationListResponse(BaseModel):
    room_id: str
    current_location: str = ""
    locations: List[LocationSummary] = Field(default_factory=list)


class LocationSetRequest(BaseModel):
    location_id: str = Field(..., min_length=1)


class LocationSetResponse(BaseModel):
    room_id: str
    current_location: str
    status: str


class AutonomyStatusResponse(BaseModel):
    room_id: str
    enabled: bool = False
    allow_schedule_tool: bool = True
    inactivity_minutes: int = 120
    schedule_cooldown_minutes: int = 60
    quiet_hours_start: str = "00:00"
    quiet_hours_end: str = "07:00"
    preset: str = "normal"


class AutonomyPresetRequest(BaseModel):
    preset: Literal["quiet", "normal"]


class AutonomyPresetResponse(AutonomyStatusResponse):
    status: str
