"""お出かけの経路検証と帰宅ログ整形。通信や保存は呼び出し側が担う。"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import re
from typing import Any, Dict, Optional


def _return_journal_result(result: Dict[str, Any]) -> Dict[str, Any]:
    """再開に必要な非本文・非ローカルパス項目だけをoperation journalへ残す。"""
    allowed = {
        "travel_session_id", "persona_id", "through_sequence", "payload_hash",
        "imported_event_count", "imported_receipt_count", "final_route", "ack",
    }
    return {key: value for key, value in result.items() if key in allowed}


def _event_import_marker(session_id: str, room_name: str, event_id: str) -> str:
    """payloadの再生成時にも変わらない、帰宅event単位のログjournal marker。"""
    canonical = "\x00".join((str(session_id), str(room_name), str(event_id)))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"<!-- Lite Travel Event: {digest} -->"


def _require_matching_presence_session(state: Optional[Dict[str, Any]], travel_session_id: str, *, error_type, locking_states) -> None:
    if (
        state
        and state.get("status") in locking_states
        and str(state.get("travel_session_id") or "") != str(travel_session_id or "")
    ):
        raise error_type(
            "別のお出かけの操作では現在の状態を変更できません。現在のお出かけの状態を確認してください。"
        )


def presence_locked(value, locking_states) -> bool:
    return bool(
        value
        and value.get("status") in locking_states
        and value.get("presence_mode", "exclusive") == "exclusive"
    )


def initial_routes(snapshot, multi_version, error_type):
    if not isinstance(snapshot, dict):
        raise error_type("初期経路を確認するsnapshotが不正です。")
    if snapshot.get("schema_version") == multi_version:
        personas = snapshot.get("personas")
        if not isinstance(personas, list) or not personas:
            raise error_type("初期経路を確認するペルソナ情報が不正です。")
        routes = [
            (
                str(persona.get("persona_display_name") or persona.get("persona_id") or "ペルソナ"),
                persona.get("initial_route"),
            )
            for persona in personas
            if isinstance(persona, dict)
        ]
        budget = snapshot.get("session_budget")
    else:
        routes = [
            (
                str(snapshot.get("persona_display_name") or snapshot.get("persona_id") or "ペルソナ"),
                snapshot.get("initial_route"),
            )
        ]
        budget = snapshot.get("budget")
    if not routes:
        raise error_type("初期経路を確認するペルソナ情報が不正です。")
    return routes


def _validate_v4_persona_payload(payload: Dict[str, Any], expected_room: Optional[str] = None, *, error_type, validate_room_name) -> tuple[str, str, int, int]:
    session = payload.get("session")
    persona = payload.get("persona")
    cursor = payload.get("cursor")
    events = payload.get("events")
    receipts = payload.get("receipts")
    if not all(isinstance(item, dict) for item in (session, persona, cursor)) or not isinstance(events, list) or not isinstance(receipts, list):
        raise error_type("帰宅差分の構造が不正です。")
    session_id = str(session.get("travel_session_id") or "")
    room_name = validate_room_name(str(persona.get("persona_id") or ""))
    if expected_room and room_name != expected_room:
        raise error_type("帰宅差分のペルソナ対応が一致しません。")
    after = cursor.get("after_sequence")
    through = cursor.get("through_sequence")
    if not session_id or not isinstance(after, int) or not isinstance(through, int) or after < 0 or through < after:
        raise error_type("帰宅差分のcursorが不正です。")
    expected_sequences = list(range(after + 1, through + 1))
    sequences: list[int] = []
    event_ids: set[str] = set()
    assistant_ids: set[str] = set()
    for event in events:
        if not isinstance(event, dict) or event.get("persona_id") != room_name or event.get("branch_id") != "travel":
            raise error_type("帰宅差分のevent対応が不正です。")
        sequence = event.get("sequence_no")
        event_id = str(event.get("event_id") or "")
        content = event.get("content")
        if not isinstance(sequence, int) or not event_id or event_id in event_ids or not isinstance(content, str):
            raise error_type("帰宅差分のevent契約が不正です。")
        expected_hash = __import__("base64").urlsafe_b64encode(hashlib.sha256(content.encode("utf-8")).digest()).decode("ascii").rstrip("=")
        if not hmac.compare_digest(expected_hash, str(event.get("content_hash") or "")):
            raise error_type("帰宅差分のevent本文hashが一致しません。")
        if event.get("type") not in {"user_message", "assistant_message", "route_changed"} or event.get("status") != "committed":
            raise error_type("帰宅差分のevent種別が不正です。")
        sequences.append(sequence)
        event_ids.add(event_id)
        if event.get("type") == "assistant_message":
            assistant_ids.add(event_id)
    if sequences != expected_sequences:
        raise error_type("帰宅差分のイベント順序に欠番があります。")
    receipt_events: set[str] = set()
    for receipt in receipts:
        if not isinstance(receipt, dict) or receipt.get("persona_id") != room_name:
            raise error_type("帰宅差分のreceipt対応が不正です。")
        event_id = str(receipt.get("event_id") or "")
        if not receipt.get("receipt_id") or event_id not in assistant_ids or event_id in receipt_events:
            raise error_type("帰宅差分のreceipt契約が不正です。")
        receipt_events.add(event_id)
    if receipt_events != assistant_ids:
        raise error_type("帰宅差分のAI応答とreceiptが一致しません。")
    return session_id, room_name, after, through


def _validate_bundle_route(value: Any, *, expected_epoch: Optional[int] = None, error_type, providers) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise error_type("帰宅bundleの経路情報が不正です。")
    if set(value) != {"credential_profile_id", "provider", "model_id", "route_epoch"}:
        raise error_type("帰宅bundleの経路情報が不正です。")
    profile_id = str(value.get("credential_profile_id") or "")
    provider = str(value.get("provider") or "")
    model_id = str(value.get("model_id") or "")
    route_epoch = value.get("route_epoch")
    if (
        not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,99}", profile_id)
        or provider not in providers
        or not model_id
        or len(model_id) > 200
        or not isinstance(route_epoch, int)
        or route_epoch < 0
        or (expected_epoch is not None and route_epoch != expected_epoch)
    ):
        raise error_type("帰宅bundleの経路情報が不正です。")
    return {
        "credential_profile_id": profile_id,
        "provider": provider,
        "model_id": model_id,
        "route_epoch": route_epoch,
    }


def _format_import_log(payload: Dict[str, Any], payload_hash: str, room_name: str, *, parse_datetime, event_marker_for) -> str:
    weekday_names = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

    def event_footer(value: Any) -> Optional[str]:
        timestamp = parse_datetime(value)
        if timestamp is None:
            return None
        return (
            f"{timestamp:%Y-%m-%d} ({weekday_names[timestamp.weekday()]}) "
            f"{timestamp:%H:%M:%S}"
        )

    session_id = payload["session"]["travel_session_id"]
    lines = [
        f"<!-- Lite Travel Import: {payload_hash} -->",
        "## SYSTEM:外出",
        f"Lite独立お出かけセッション {session_id} の会話を統合しました。",
        "",
    ]
    for event in payload["events"]:
        event_marker = event_marker_for(session_id, room_name, str(event["event_id"]))
        created_at = html.escape(str(event.get("created_at") or ""), quote=True)
        lines.extend([event_marker, f"<!-- Lite Travel Created At: {created_at} -->"])
        if event["type"] == "route_changed":
            route = json.loads(event["content"])
            provider_label = {
                "gemini": "Gemini", "openai": "OpenAI", "anthropic": "Anthropic",
                "xai": "xAI", "openrouter": "OpenRouter",
            }.get(route.get("provider"), str(route.get("provider") or "不明"))
            lines.extend([
                "## SYSTEM:外出",
                f"会話経路を {provider_label} / {route.get('model_id')} へ切り替えました（epoch {route.get('route_epoch')}）。",
                "",
            ])
            continue
        header = "## USER:user" if event["type"] == "user_message" else f"## AGENT:{room_name}"
        content = str(event["content"]).strip()
        footer = event_footer(event.get("created_at"))
        if footer is not None:
            content = f"{content}\n\n{footer}"
        lines.extend([header, content, ""])
    lines.extend(["## SYSTEM:外出", f"Lite独立お出かけセッション {session_id} の統合終了。", ""])
    return "\n".join(lines).rstrip() + "\n\n"
