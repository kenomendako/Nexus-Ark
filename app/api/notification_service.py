"""外部イベントの記録、通知の重複抑制、配信結果の監査。"""
import datetime
from typing import Any

from api.schemas import EventRequest, EventResponse


def record_event(
    room_id: str, request: EventRequest, *,
    require_room, room_manager, utils, handle_notification,
) -> EventResponse:
    require_room(room_id)
    log_file, _, _, _, _, _, _ = room_manager.get_room_files_paths(room_id)
    if not log_file:
        raise ValueError(f"Room log path is not available: {room_id}")

    timestamp_text = datetime.datetime.now().strftime("%Y-%m-%d (%a) %H:%M:%S")
    summary_line = f"- summary: {request.summary}\n" if request.summary else ""
    attachments_line = f"- attachments: {request.attachments}\n" if request.attachments else ""
    event_text = (
        f"外部イベントを受信しました。\n"
        f"- type: {request.event_type}\n"
        f"- source: {request.source}\n"
        f"- importance: {request.importance}\n"
        f"{summary_line}"
        f"{attachments_line}"
        f"- data: {request.event_data}\n\n"
        f"{timestamp_text} | API:event"
    )
    utils.save_message_to_log(log_file, "## SYSTEM:external_event", event_text)

    notification_status = "not_requested"
    notification_text = None
    if request.trigger_notification:
        notification_status, notification_text = handle_notification(room_id, request, log_file)

    return EventResponse(
        status="success",
        should_interact=bool(request.trigger_notification),
        notification_text=notification_text,
        notification_status=notification_status,
    )


def _event_notification_candidate(
    request: EventRequest, *,
    get_settings, importance_order,
) -> bool:
    settings = get_settings()
    if not settings.enabled:
        return False
    minimum = importance_order.get(settings.minimum_importance, importance_order["high"])
    importance = importance_order.get(request.importance, 0)
    return bool(request.trigger_notification and importance >= minimum)


def _coerce_event_notification_cooldown(value: Any, fallback: int) -> int:
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        return fallback
    return max(0, min(seconds, 24 * 60 * 60))


def _get_event_notification_cooldown_seconds(
    source: str, *,
    config_manager, coerce, default_cooldown,
) -> int:
    settings = config_manager.CONFIG_GLOBAL.get("api_gateway_settings", {}) or {}
    default_seconds = coerce(
        settings.get("event_notification_default_cooldown_seconds", default_cooldown),
        default_cooldown,
    )
    cooldowns = settings.get("event_notification_cooldowns") or {}
    if not isinstance(cooldowns, dict):
        return default_seconds

    source_key = (source or "").strip()
    raw_value = None
    for candidate in (source_key, source_key.lower(), "*"):
        if candidate and candidate in cooldowns:
            raw_value = cooldowns[candidate]
            break
    if raw_value is None:
        return default_seconds
    return coerce(raw_value, default_seconds)


def _build_event_notification_text(room_id: str, request: EventRequest) -> str:
    summary = (request.summary or "").strip() or f"外部イベント「{request.event_type}」を受信しました。"
    metadata = f"source={request.source} / importance={request.importance} / room={room_id}"
    return f"{summary}\n\n{metadata}"


def _build_event_push_body(request: EventRequest) -> str:
    return (request.summary or "").strip() or f"外部イベント「{request.event_type}」を受信しました。"


def _save_event_notification_audit(
    log_file: str, request: EventRequest, status: str, detail: str = "", *,
    utils,
) -> None:
    timestamp_text = datetime.datetime.now().strftime("%Y-%m-%d (%a) %H:%M:%S")
    detail_line = f"- detail: {detail}\n" if detail else ""
    audit_text = (
        f"外部イベント通知判定。\n"
        f"- type: {request.event_type}\n"
        f"- source: {request.source}\n"
        f"- importance: {request.importance}\n"
        f"- notification_status: {status}\n"
        f"{detail_line}\n"
        f"{timestamp_text} | API:event_notification"
    )
    utils.save_message_to_log(log_file, "## SYSTEM:external_event_notification", audit_text)


def _handle_event_notification(
    room_id: str, request: EventRequest, log_file: str, *,
    get_settings, candidate, audit, last_sent_by_key, cooldown, build_text, room_manager, logger,
    send_push, push_body,
) -> tuple[str, str]:
    settings = get_settings()
    if not settings.enabled:
        status = "skipped_disabled"
        detail = "外部イベント通知設定がOFFのため通知しません。"
        audit(log_file, request, status, detail)
        return status, detail

    if not candidate(request):
        status = "skipped_importance"
        detail = f"trigger_notification=true ですが importance が {settings.minimum_importance} 以上ではないため通知しません。"
        audit(log_file, request, status, detail)
        return status, detail

    now = datetime.datetime.now(datetime.timezone.utc)
    dedupe_key = (room_id, request.source, request.event_type)
    last_sent = last_sent_by_key.get(dedupe_key)
    cooldown_seconds = cooldown(request.source)
    if cooldown_seconds > 0 and last_sent and (now - last_sent).total_seconds() < cooldown_seconds:
        status = "suppressed_duplicate"
        detail = f"{cooldown_seconds}秒以内の重複イベントのため通知を抑制しました。"
        audit(log_file, request, status, detail)
        return status, detail

    notification_text = build_text(room_id, request)
    delivery_details: list[str] = []
    delivered = False
    failure_details: list[str] = []

    try:
        import alarm_manager

        result = alarm_manager.send_notification(
            room_manager.get_character_name(room_id),
            notification_text,
            {"source": "api_event", "importance": request.importance, "event_type": request.event_type},
            notification_kind="notification",
        )
        success = bool(result.get("success")) if isinstance(result, dict) else bool(result)
        if success:
            delivered = True
            delivery_details.append("notification_service=sent")
        else:
            failure_details.append(f"notification_service={result}")
    except Exception as e:
        logger.warning("API event notification failed for %s/%s: %s", room_id, request.event_type, e)
        failure_details.append(f"notification_service={e}")

    try:
        push_result = send_push(
            room_id,
            "Nexus Ark Lite",
            push_body(request),
            url="/lite/",
        )
        if push_result.sent > 0:
            delivered = True
            delivery_details.append(f"web_push={push_result.status} sent={push_result.sent} failed={push_result.failed}")
        elif push_result.status != "no_subscriptions":
            failure_details.append(f"web_push={push_result.status} {push_result.detail}".strip())
        else:
            delivery_details.append("web_push=no_subscriptions")
    except Exception as e:
        logger.warning("API event web push failed for %s/%s: %s", room_id, request.event_type, e)
        failure_details.append(f"web_push={e}")

    if delivered:
        last_sent_by_key[dedupe_key] = now
        status = "sent"
        detail = "; ".join(delivery_details + failure_details)
        audit(log_file, request, status, detail)
        return status, notification_text

    status = "failed"
    detail = "; ".join(failure_details) or "no notification delivery succeeded"
    audit(log_file, request, status, detail)
    return status, f"通知送信に失敗しました: {detail}"
