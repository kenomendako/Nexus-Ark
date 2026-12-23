"""ルームの状態閲覧。修復や設定更新は行わず、旧サービスの読取処理を呼出時に参照する。"""
import math
from pathlib import Path
from typing import Any, Dict, List, Optional

from api.schemas import PersistentEmotionStatus, RoomStatus


def _status_unit_float(value: Any) -> Optional[float]:
    """状態APIへ出す0〜1の有限値だけを許可する。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) and 0.0 <= value <= 1.0 else None


def _status_drive_float(value: Any) -> float:
    """壊れた内部値で状態GET全体を失敗させず、従来の0.0へ戻す。"""
    if isinstance(value, bool):
        return 0.0
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return value if math.isfinite(value) else 0.0


def _read_status_json_dict(path: Path) -> Dict[str, Any]:
    """状態表示用のJSONを修復せず読み取る。"""
    from api import service

    try:
        value = service.safe_json_read(str(path), default={})
    except Exception as exc:
        service.logger.warning("Failed to read status JSON %s: %s", path, exc)
        return {}
    return value if isinstance(value, dict) else {}


def _read_room_config_for_status(room_id: str) -> Dict[str, Any]:
    """ルーム設定を自己修復なしで読み取る。"""
    from api import service

    config_path = service.Path(service.constants.ROOMS_DIR) / room_id / "room_config.json"
    return service._read_status_json_dict(config_path) if config_path.exists() else {}


def _read_motivation_status_snapshot(room_id: str) -> tuple[Dict[str, Any], float]:
    """内部状態を読み取り専用でスナップショット化する。"""
    from api import service

    from motivation_manager import MotivationManager

    state_path = service.Path(service.constants.ROOMS_DIR) / room_id / "memory" / "internal_state.json"
    state = service._read_status_json_dict(state_path)
    drives = state.get("drives", {})
    drives = drives if isinstance(drives, dict) else {}
    relatedness = drives.get("relatedness", {})
    relatedness = relatedness if isinstance(relatedness, dict) else {}
    intentions = relatedness.get("intentions", [])
    relatedness_level = MotivationManager._relationship_level(intentions)
    return (
        {
            "boredom": service._status_drive_float((drives.get("boredom") or {}).get("level", 0.0)
                                            if isinstance(drives.get("boredom"), dict) else 0.0),
            "curiosity": service._status_drive_float((drives.get("curiosity") or {}).get("level", 0.0)
                                              if isinstance(drives.get("curiosity"), dict) else 0.0),
            "goal_achievement": service._status_drive_float(
                (drives.get("goal_achievement") or {}).get("level", 0.0)
                if isinstance(drives.get("goal_achievement"), dict) else 0.0
            ),
            "persona_emotion": relatedness.get("persona_emotion", "neutral"),
        },
        relatedness_level,
    )


def _read_active_plan_status(room_id: str) -> int:
    """行動計画を作成せず、既存ファイルだけを読む。"""
    from api import service

    plan_path = service.Path(service.constants.ROOMS_DIR) / room_id / "memory" / "action_plan.json"
    plan = service._read_status_json_dict(plan_path)
    return 1 if plan.get("status") == "scheduled" else 0


def _persistent_emotion_presentation_status(entry: Dict[str, Any], status: str) -> str:
    """内部カタログの詳細をLite向けの表示状態へ要約する。"""
    from api import service

    if status == "unsupported":
        return "unsupported"
    if status == "invalid" or entry.get("definition_valid") is False:
        return "invalid"
    if entry.get("enabled") is not True:
        return "disabled"
    if status == "unreported":
        return "unreported"
    if status == "settled":
        return "settled"
    if status != "active":
        return "invalid"

    current = service._status_unit_float(entry.get("current_intensity"))
    elapsed = entry.get("elapsed_hours")
    if current is None or isinstance(elapsed, bool) or not isinstance(elapsed, (int, float)):
        return "invalid"
    try:
        elapsed = float(elapsed)
    except (TypeError, ValueError, OverflowError):
        return "invalid"
    if not math.isfinite(elapsed) or elapsed < 0:
        return "invalid"

    policy = entry.get("decay_policy")
    max_age = policy.get("max_age_hours") if isinstance(policy, dict) else None
    if isinstance(max_age, bool) or not isinstance(max_age, (int, float)):
        return "invalid"
    try:
        max_age = float(max_age)
    except (TypeError, ValueError, OverflowError):
        return "invalid"
    if not math.isfinite(max_age) or max_age <= 0:
        return "invalid"
    if elapsed >= max_age:
        return "expired"
    from motivation_manager import MotivationManager

    if current < MotivationManager.EMOTION_MIN_CONTEXT_INTENSITY:
        return "below_threshold"
    return "active"


def _persistent_emotion_status_from_catalog(entry: Dict[str, Any]) -> PersistentEmotionStatus:
    from api import service

    category = entry.get("category")
    category = category if isinstance(category, str) else ""
    status = entry.get("status")
    if status not in {"active", "settled", "unreported", "invalid", "unsupported"}:
        status = "invalid"
    name = entry.get("name")
    name = name if isinstance(name, str) and name else category
    enabled = entry.get("enabled") is True
    started_at = entry.get("started_at")
    started_at = started_at if isinstance(started_at, str) and started_at else None
    return service.PersistentEmotionStatus(
        category=category,
        name=name,
        enabled=enabled,
        status=status,
        presentation_status=service._persistent_emotion_presentation_status(entry, status),
        intensity=service._status_unit_float(entry.get("intensity")),
        started_at=started_at,
        current_intensity=service._status_unit_float(entry.get("current_intensity")),
    )


def _read_persistent_emotion_status(room_id: str, body_settings: dict) -> tuple[bool, List[PersistentEmotionStatus], Optional[dict]]:
    """感情カタログを自動修復なしで読み、公開項目だけに整形する。"""
    from api import service

    try:
        from motivation_manager import MotivationManager

        state_path = service.Path(service.constants.ROOMS_DIR) / room_id / "memory" / "internal_state.json"
        if state_path.exists():
            if not state_path.is_file() or state_path.stat().st_size == 0:
                return False, [], None
            state = service.safe_json_read(str(state_path), default={})
            if not isinstance(state, dict):
                return False, [], None
            drives = state.get("drives")
            if "drives" in state and not isinstance(drives, dict):
                return False, [], None
            if isinstance(drives, dict):
                relatedness = drives.get("relatedness")
                if "relatedness" in drives and not isinstance(relatedness, dict):
                    return False, [], None

        catalog = MotivationManager(room_id, initialize=False).get_emotion_catalog()
        if not isinstance(catalog, list) or any(not isinstance(row, dict) for row in catalog):
            return False, [], None
        current = [service._persistent_emotion_status_from_catalog(row) for row in catalog]
        output = None
        if body_settings["heartbeat_enabled"]:
            from api.avatar_touch_feedback import effective_rows
            from emotion_body_response import calculate_body_response
            rows = [{**row, "presentation_status": view.presentation_status} for row, view in zip(catalog, current)]
            response = calculate_body_response(effective_rows(room_id, rows, body_settings, "heartbeat_enabled"))
            output = {key: response[key] for key in ("bpm_delta", "beat_multiplier")}
        return True, current, output
    except Exception as exc:
        service.logger.warning("Failed to read persistent emotions for %s: %s", room_id, exc)
        return False, [], None


def _daily_arousal(room_id: str):
    from api import service

    today = service.datetime.datetime.now().strftime("%Y-%m-%d")
    arousal_sample_count: Optional[int] = None
    arousal_date: Optional[str] = None
    arousal = 0.5
    try:
        import session_arousal_manager

        summary = session_arousal_manager.get_daily_summary(room_id, date_str=today)
        if isinstance(summary, dict):
            candidate = service._status_unit_float(summary.get("average"))
            if candidate is not None:
                arousal = candidate
            count = summary.get("sample_count")
            if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
                arousal_sample_count = count
            date_value = summary.get("date")
            if isinstance(date_value, str):
                arousal_date = date_value
    except Exception as exc:
        service.logger.warning("Failed to read arousal summary for %s: %s", room_id, exc)

    return arousal, arousal_sample_count, arousal_date


def get_room_status(room_id: str) -> RoomStatus:
    from api import service

    service._require_room(room_id)
    config = service._read_room_config_for_status(room_id)
    try:
        snapshot, relatedness_level = service._read_motivation_status_snapshot(room_id)
    except Exception as exc:
        service.logger.warning("Failed to read motivation snapshot for %s: %s", room_id, exc)
        snapshot, relatedness_level = {}, 0.0

    try:
        active_goals_count = service._read_active_plan_status(room_id)
    except Exception as exc:
        service.logger.warning("Failed to read action plan for %s: %s", room_id, exc)
        active_goals_count = 0

    arousal, arousal_sample_count, arousal_date = service._daily_arousal(room_id)

    from emotion_definition_manager import EmotionDefinitionManager
    persistent_emotions_available, persistent_emotions, body_response = service._read_persistent_emotion_status(
        room_id, EmotionDefinitionManager.body_settings(config)
    )

    profile_image_path = None
    candidate = service.Path(service.constants.ROOMS_DIR) / room_id / service.constants.PROFILE_IMAGE_FILENAME
    if candidate.is_file():
        profile_image_path = str(candidate)

    display_name = config.get("room_name") or room_id

    return service.RoomStatus(
        room_id=room_id,
        display_name=display_name,
        current_location=service.utils.get_current_location(room_id) or "",
        drives={
            "boredom": service._status_drive_float(snapshot.get("boredom", 0.0)),
            "curiosity": service._status_drive_float(snapshot.get("curiosity", 0.0)),
            "goal_drive": service._status_drive_float(snapshot.get("goal_achievement", 0.0)),
            "relatedness": float(relatedness_level),
        },
        current_expression=str(snapshot.get("persona_emotion", "neutral") or "neutral"),
        arousal=float(arousal),
        persistent_emotions_available=persistent_emotions_available,
        persistent_emotions=persistent_emotions,
        body_response=body_response,
        arousal_sample_count=arousal_sample_count,
        arousal_date=arousal_date,
        active_goals_count=active_goals_count,
        profile_image_path=profile_image_path,
        updated_at=service.datetime.datetime.now(service.datetime.timezone.utc),
    )
